"""Bounded internal roles at existing owner entries, not a global sandbox."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import json
from pathlib import Path
import secrets

from aipe_vnext_m2.compatibility.m1_read import AuthorizedEnvelopeGuard
from aipe_vnext_m2.gates.contracts import canonical_hash

VERSION = 'AIPE_ROLE_AUTHORITY_V1'
_KEY = secrets.token_bytes(32)
from aipe_vnext_m2.kernel.authority_scope import ACTIVE as _ACTIVE, EVIDENCE_WRITE as _EVIDENCE_WRITE, SUBJECT_WRITE as _SUBJECT_WRITE
ROLES = ('REQUIREMENT', 'IMPLEMENTATION', 'VALIDATION', 'AUDIT', 'CORRECTIVE')
OPERATIONS = ('write_requirement', 'approve_requirement', 'write_production_code',
    'change_durable_decision', 'run_validation', 'mutate_validation_subject',
    'create_evidence', 'judge_evidence', 'close_finding', 'perform_corrective',
    'declare_independent_pass', 'request_human_decision', 'consume_convention',
    'supersede_human_decision')
_ALLOWED = {
    'REQUIREMENT': ('write_requirement',),
    'IMPLEMENTATION': ('write_production_code',),
    'VALIDATION': ('run_validation', 'judge_evidence'),
    'AUDIT': ('judge_evidence',),
    'CORRECTIVE': ('write_production_code', 'perform_corrective'),
}
_HANDOFFS = {'REQUIREMENT': ('IMPLEMENTATION',), 'IMPLEMENTATION': ('VALIDATION',),
    'VALIDATION': ('CORRECTIVE', 'AUDIT'), 'AUDIT': ('CORRECTIVE',),
    'CORRECTIVE': ('VALIDATION', 'AUDIT')}
_EVIDENCE = {'REQUIREMENT': 'REQUIREMENT_PROVENANCE', 'IMPLEMENTATION': 'IMPLEMENTATION_EVIDENCE',
    'VALIDATION': 'VALIDATION_RESULT', 'AUDIT': 'AUDIT_JUDGEMENT', 'CORRECTIVE': 'CORRECTIVE_EVIDENCE'}
_CONSUMER = {r: r if r in ROLES[:3] else 'VALIDATION' if r == 'AUDIT' else 'IMPLEMENTATION' for r in ROLES}


class AuthorityRejected(PermissionError):
    pass


def require(condition, reason):
    if not condition:
        raise AuthorityRejected(reason)


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _subject_files(root):
    from aipe_vnext_m2.kernel.protected_paths import prepared_temporary_write
    root = Path(root)
    require(not root.is_symlink(), 'SUBJECT_SYMLINK_UNSUPPORTED')
    result = {}
    if root.exists():
        for path in sorted(root.rglob('*')):
            require(not path.is_symlink(), 'SUBJECT_SYMLINK_UNSUPPORTED')
            if path==prepared_temporary_write():continue
            if path.is_file():
                result[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _sign(payload):
    return hmac.new(_KEY, payload.encode(), hashlib.sha256).hexdigest()


def role_contract(role):
    require(role in ROLES, 'UNKNOWN_ROLE')
    allowed = (*_ALLOWED[role], 'create_evidence', 'request_human_decision', 'consume_convention')
    value = {'contract_version': VERSION, 'role_id': role,
        'readable_domains': ['requirement', 'subject', 'decision_context', 'convention_context', 'evidence'],
        'writable_domains': ['requirement_draft'] if role == 'REQUIREMENT' else
            ['production'] if role in {'IMPLEMENTATION', 'CORRECTIVE'} else [],
        'decision_authority': ['bounded_local_choice', 'request_human'],
        'validation_authority': ['scoped_validation_result'] if role == 'VALIDATION' else
            ['scoped_audit_judgement'] if role == 'AUDIT' else [],
        'evidence_authority': [_EVIDENCE[role]], 'approval_authority': [],
        'forbidden_operations': sorted(set(OPERATIONS) - set(allowed)),
        'allowed_operations': list(allowed), 'allowed_handoffs': list(_HANDOFFS[role]),
        'required_provenance': ['workflow_entry', 'candidate_ref', 'assembly_generation_digest',
                                'decision_context_identity', 'source_role_handoff'],
        'operation_boundary': {op: 'HARD_BOUNDARY' for op in OPERATIONS},
        'coverage': 'selected_role_scope_and_owner_entries_only',
        'identity_bootstrap_boundary': 'SOFT_BOUNDARY_TRUSTED_IN_PROCESS_WORKFLOW'}
    return {**value, 'contract_identity': canonical_hash(value)}


def current_scope():
    return _ACTIVE.get()


@dataclass(frozen=True)
class RoleExecution:
    """Tamper-evident, process-local capability. Serialized copies are not authority."""
    payload_json: str
    seal: str
    _working: object

    def descriptor(self):
        require(hmac.compare_digest(self.seal, _sign(self.payload_json)), 'UNISSUED_OR_TAMPERED_ROLE')
        value = json.loads(self.payload_json)
        require(value['contract_identity'] == role_contract(value['role_id'])['contract_identity'], 'ROLE_CONTRACT_CHANGED')
        return value

    def require_operation(self, operation):
        value = self.descriptor()
        if value.get('publisher_admission'):
            require(operation == 'create_evidence','PUBLISHER_OPERATION_DENIED:'+operation)
        require(operation in role_contract(value['role_id'])['allowed_operations'], 'ROLE_OPERATION_DENIED:' + operation)

    def _fresh(self):
        from .validation_evidence import _require_current_authority_scope
        _require_current_authority_scope()
        from .validation_recovery import _check_action_role
        _check_action_role(self)
        ref=getattr(self._working.runtime,'binding_continuity_ref',None)
        if ref is None:return self._fresh_owner()
        from . import binding_continuity as c
        return c._run_historical_read(c.read(ref)['proposal'],self._fresh_owner)

    def _fresh_owner(self):
        from .validation_evidence import _require_current_authority_scope
        _require_current_authority_scope()
        from .validation_recovery import _check_action_role
        _check_action_role(self)
        value = self.descriptor()
        if value.get('publisher_admission'):
            from .context_qualification import verify_publisher_assessment
            assessment,record=verify_publisher_assessment(self._working,value['publisher_admission']['assessment_ref'],issued=True)
            require(record['admission_id']==value['publisher_admission']['admission_id'], 'PUBLISHER_ADMISSION_REPLAYED')
        if getattr(self._working.runtime,'binding_continuity_ref',None) is not None:
            from .context_qualification import verify_binding_continuity
            verify_binding_continuity(self._working.runtime.workspace,self._working.runtime.binding_continuity_ref,
                                      'publisher' if value.get('publisher_admission') else value['role_id'])
        if value.get('context_admission'):
            from .context_qualification import verify_assessment
            body,assessment,record=verify_assessment(self._working,value['context_admission']['assessment_ref'],current=True)
            require(value['role_id']==body['requested_role'] and
                record['admissions'].get(value['context_admission']['admission_id'],{}).get('assessment_ref')==value['context_admission']['assessment_ref'] and
                value['context_admission']['admission_id'] not in record['revoked_admissions'],
                'QUALIFICATION_BLOCKED:ROLE_REVOKED_OR_SUBSTITUTED')
        fresh = self._working.execution_snapshot(consumer=_CONSUMER[value['role_id']],
            applicable_artifacts=value['applicable_artifacts'])
        manifest = fresh['convention_context']['assembly_source_manifest']
        require(manifest['candidate_ref'] == value['candidate_ref'] and manifest['binding_hash'] == value['binding_hash'],
                'ROLE_SUBJECT_OR_BINDING_CHANGED')
        if value['role_id'] in {'VALIDATION', 'AUDIT'}:
            require(_subject_files(value['domain_roots']['production']) == value['subject_files'], 'VALIDATION_SUBJECT_CHANGED')
        if value.get('context_admission'):
            body,assessment,record=verify_assessment(self._working,value['context_admission']['assessment_ref'],current=True)
            require(value['context_admission']['admission_id'] not in record['revoked_admissions'],
                    'QUALIFICATION_BLOCKED:ROLE_REVOKED_OR_SUBSTITUTED')
        if value.get('publisher_admission'):
            verify_publisher_assessment(self._working,value['publisher_admission']['assessment_ref'],issued=True)
        return fresh

    @contextmanager
    def activate(self):
        require(current_scope() is None, 'NESTED_ROLE_SWITCH_DENIED')
        self._fresh()
        token = _ACTIVE.set(self)
        try:
            yield self
        finally:
            _ACTIVE.reset(token)
            value = self.descriptor()
            if value['role_id'] in {'VALIDATION', 'AUDIT'}:
                require(_subject_files(value['domain_roots']['production']) == value['subject_files'], 'VALIDATION_SUBJECT_CHANGED')

    def deny_canonical_mutation(self):
        self.descriptor()
        raise AuthorityRejected('ROLE_CANNOT_DIRECTLY_MUTATE_CANONICAL_CANDIDATE')

    def deny_human_submission(self):
        self.descriptor()
        raise AuthorityRejected('ROLE_CANNOT_ISSUE_HUMAN_AUTHORITY')

    def check_path_write(self, path):
        value = self.descriptor(); path = path.resolve()
        roots = {k: Path(v) for k, v in value['domain_roots'].items()}
        within = lambda root: path == root or root in path.parents
        require(not any(within(r) for r in map(Path, value['protected_roots'])), 'PROTECTED_AUTHORITY_WRITE_DENIED')
        if _EVIDENCE_WRITE.get() == self.seal and within(roots['evidence']):
            return
        require(_SUBJECT_WRITE.get() == self.seal, 'CLASSIFIED_ACTION_WRITE_REQUIRED')
        domains = role_contract(value['role_id'])['writable_domains']
        require(any(within(roots[d]) for d in domains), 'ROLE_PATH_WRITE_DENIED')
        if within(roots['production']):
            _validate_envelope(value['execution_envelope'], value)


    def write_text(self, domain, relative_path, content, *, decision_need=None, before_commit=None, no_replace=False):
        from .binding_continuity import _require_no_history_frame_effect
        _require_no_history_frame_effect()
        from .binding_continuity import writer_lock
        with writer_lock(self._working.runtime):
            return self._write_text(domain,relative_path,content,decision_need=decision_need,
                                    before_commit=before_commit,no_replace=no_replace)

    def _write_text(self, domain, relative_path, content, *, decision_need=None, before_commit=None, no_replace=False):
        require(not self.descriptor().get('publisher_admission'),'PUBLISHER_SOURCE_WRITE_DENIED')
        require(not (self.descriptor().get('binding_continuity_ref') and domain=='production'),
                'CONTINUITY_PROTECTED_ARTIFACT_WRITE_DENIED')
        from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter
        from .execution_admission import scoped_source_write_check,scoped_source_write_completed,_SCOPED_SOURCE_EFFECT
        scoped_source_write_check(self)
        value = self.descriptor()
        if value.get('context_admission'):
            from .context_qualification import effect_floor
            self._fresh();effect_floor(self)
        require(domain in {'production', 'requirement_draft'}, 'SUBJECT_DOMAIN_REQUIRED')
        require(domain in role_contract(value['role_id'])['writable_domains'], 'ROLE_PATH_WRITE_DENIED')
        require(decision_need is not None, 'DECISION_NEED_REQUIRED_BEFORE_WRITE')
        decision = self.classify(decision_need)
        require(decision['action'] in {'AI_MAY_DECIDE', 'INHERIT_DURABLE_DECISION', 'INHERIT_CONVENTION'},
                'HUMAN_DECISION_REQUIRED_BEFORE_WRITE')
        root = Path(value['domain_roots'][domain])
        policy = PathWritePolicy.create((root,), ())
        with self.activate():
            token = _SUBJECT_WRITE.set(self.seal)
            try:
                before=_subject_files(root) if value.get('context_admission') else None
                def final_write_check():
                    from .context_qualification import effect_floor
                    # Repository reads reuse path policy internally. The fixed
                    # read-only owner fence suspends active write scope only for
                    # fresh checks; checked_commit forbids reentrant mutation.
                    active=_ACTIVE.set(None)
                    try:
                        self._fresh()
                        if value.get('context_admission'):effect_floor(self)
                        scoped_source_write_check(self)
                        if before_commit is not None:before_commit()
                    finally:_ACTIVE.reset(active)
                target = ShadowWriter(root, policy).write_text(Path(relative_path), content,
                    before_commit=final_write_check if value.get('context_admission') or _SCOPED_SOURCE_EFFECT.get() is not None or before_commit is not None else None,
                    no_replace=no_replace)
                scoped_source_write_completed(self)
                if value.get('context_admission'):
                    from .context_qualification import acknowledge_producer_write
                    acknowledge_producer_write(self,relative_path,before)
            finally:
                _SUBJECT_WRITE.reset(token)
        self.emit(_EVIDENCE[value['role_id']], wire({'bounded_action': str(target), 'decision': decision}))
        return target

    def publish_successor(self, origin_runtime, definition, proposals):
        require(not self.descriptor().get('publisher_admission'),'PUBLISHER_SUCCESSOR_DENIED')
        from .successor import publish
        return publish(self, origin_runtime, definition, proposals)

    def consume_successor(self, origin_runtime, ref):
        from .successor import consume
        return consume(self, origin_runtime, ref)

    def scoped_continuation(self):
        from .execution_admission import scoped_continuation
        return scoped_continuation(self)

    def emit(self, kind, claim, *, evidence_refs=(), finding=False, interaction_commit=False):
        from .binding_continuity import writer_lock
        with writer_lock(self._working.runtime):
            return self._emit(kind,claim,evidence_refs=evidence_refs,finding=finding,
                              interaction_commit=interaction_commit)

    def _emit(self, kind, claim, *, evidence_refs=(), finding=False, interaction_commit=False):
        from .binding_continuity import _require_no_history_frame_effect
        _require_no_history_frame_effect()
        from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter
        from .validation_recovery import _check_action_emission
        _check_action_emission(self,kind,claim)
        value = self.descriptor(); self.require_operation('create_evidence')
        if value.get('publisher_admission'):
            from .context_qualification import _PUBLISHER_EMISSION
            require(_PUBLISHER_EMISSION.get()==self.seal and not finding and not interaction_commit and
                    json.loads(claim).get('schema_version')=='AIPE_CONTEXT_DELEGATION_FACTS_V1',
                    'PUBLISHER_ARBITRARY_EMISSION_DENIED')
        require(kind == _EVIDENCE[value['role_id']], 'EVIDENCE_ISSUER_KIND_MISMATCH')
        require(isinstance(claim, str) and bool(claim.strip()), 'EVIDENCE_CLAIM_REQUIRED')
        require(not finding or value['role_id'] in {'VALIDATION', 'AUDIT'}, 'FINDING_ISSUER_REQUIRED')
        # Claims are observations, never independent authority or generic PASS booleans.
        row,qualification_evidence,guarded,interaction_body,associated_evidence=self._run_emission_read(
            self._prepare_emission_row,kind,claim,evidence_refs,finding,interaction_commit)
        if interaction_body or associated_evidence:
            row.update(record_envelope_version='AIPE_ROLE_INTERACTION_ENVELOPE_V1',
                       current_interaction=guarded,
                       issued_root=str((Path(value['domain_roots']['evidence']) / value['role_id']).resolve()))
        def final_check():
            token=_ACTIVE.set(None)
            try:
                ref=getattr(self._working.runtime,'binding_continuity_ref',None)
                if ref is None:
                    self._verify_emission_image(text,row,context_emission,qualification_evidence,guarded)
                else:
                    from . import binding_continuity as c
                    c._run_historical_read(c.read(ref)['proposal'],self._verify_emission_image,
                        text,row,context_emission,qualification_evidence,guarded)
                # The emitted delegation may have a shorter window than its
                # parent assessment; no filesystem scan follows this check.
                if self.descriptor().get('publisher_admission'):
                    from .context_qualification import _expiry
                    _expiry(json.loads(json.loads(text)['claim'])['expires_at'])
            finally:_ACTIVE.reset(token)
        row['evidence_id'] = canonical_hash(row)
        row['issuer_seal'] = _sign(wire(row))
        root = Path(value['domain_roots']['evidence']) / value['role_id']
        target = root / (row['evidence_id'] + '.json')
        text = wire(row)
        context_emission=bool(value.get('context_admission') and value.get('binding_continuity_ref'))
        from .context_qualification import _CONTEXT_EMISSION,_record_context_emission
        image_ref={'ref':str(target),'sha256':hashlib.sha256(text.encode()).hexdigest()}
        require(not context_emission or not target.exists(),'DUPLICATE_CONTEXT_EMISSION')
        emission_token=_CONTEXT_EMISSION.set({'role':self,'ref':image_ref,'row':row}) if context_emission else None
        try:
            with self.activate():
                token = _EVIDENCE_WRITE.set(self.seal)
                try:
                    writer = ShadowWriter(root, PathWritePolicy.create((root,), ()))
                    require(not target.exists() or target.read_text() == text, 'EVIDENCE_HISTORY_CONFLICT')
                    writer.write_text(Path(target.name), text, before_commit=final_check if guarded or qualification_evidence or value.get('publisher_admission') or context_emission else None)
                finally:
                    _EVIDENCE_WRITE.reset(token)
            if context_emission:
                _record_context_emission(self)
            result={'ref': str(target), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(), **row}
            if value.get('context_admission') and value['role_id'] in {'IMPLEMENTATION','CORRECTIVE'}:
                from .context_qualification import record_producer_publication
                record_producer_publication(self,{k:result[k] for k in ('ref','sha256')})
            return result
        finally:
            if emission_token is not None:_CONTEXT_EMISSION.reset(emission_token)

    def _run_emission_read(self,operation,*args):
        require(type(self) is RoleExecution and getattr(operation,'__self__',None) is self and
            getattr(operation,'__func__',None) in (RoleExecution._prepare_validation_record,
                RoleExecution._prepare_emission_row,RoleExecution._context_emission_facts,
                RoleExecution._producer_publication_facts,RoleExecution._prepare_enrollment_save,
                RoleExecution._verify_enrollment_save_image),'HISTORY_FRAME_READ_OWNER_REQUIRED')
        ref=getattr(self._working.runtime,'binding_continuity_ref',None)
        if ref is None:return operation(*args)
        from . import binding_continuity as c
        token=_ACTIVE.set(None)
        try:return c._run_historical_read(c.read(ref)['proposal'],operation,*args)
        finally:_ACTIVE.reset(token)

    def _prepare_enrollment_save(self,value):
        from .context_qualification import _verify_enrollment_source
        from .progression import _CONTROL_ISSUER
        _verify_enrollment_source(self,value)
        return self._working._prepare_save(value,_control_issuer=_CONTROL_ISSUER)

    def _verify_enrollment_save_image(self,text):
        from .context_qualification import _ENROLLMENT_COMMIT
        from aipe_vnext_m2.kernel.protected_paths import _PREPARED_TEMPORARY
        pending=_ENROLLMENT_COMMIT.get();temporary=_PREPARED_TEMPORARY.get()
        require(pending is not None and pending['role'] is self and temporary is not None and
            temporary.parent==self._working.path.parent and not temporary.is_symlink(),
            'ORIGINAL_ENROLLMENT_IMAGE_REQUIRED')
        require(temporary.read_text()==text==pending['prepared_text'],
            'ORIGINAL_ENROLLMENT_IMAGE_CHANGED')
        prepared=self._prepare_enrollment_save(json.loads(pending['delta_text']))
        require(json.dumps(prepared,ensure_ascii=False,sort_keys=True)+'\n'==text,
            'ORIGINAL_ENROLLMENT_DELTA_CHANGED')

    def _prepare_validation_record(self,kind,payload,inputs,finding,provenance):
        from .validation_evidence import _prepare_record
        return _prepare_record(self,kind,payload,inputs,finding,provenance)

    def _context_emission_facts(self):
        from .context_qualification import _context_emission_facts
        return _context_emission_facts(self)

    def _producer_publication_facts(self,ref):
        from .context_qualification import _producer_publication_facts
        return _producer_publication_facts(self,ref)

    def _prepare_emission_row(self,kind,claim,evidence_refs,finding,interaction_commit):
        """Original prewrite row and provenance checks; no effect or authority cache."""
        value=self.descriptor()
        row = {'kind': kind, 'claim': claim, 'issuer': value['role_id'], 'subject_identity': value['candidate_ref'],
            'scope': value['authority_scope'], 'artifact_identity': canonical_hash(_subject_files(value['domain_roots']['production'])), 'evidence_refs': list(evidence_refs), 'finding': finding,
            'decision_context_identity': value['decision_context_identity'], 'corrective_of': value['corrective_of'],
            'ownership_contract_refs': value.get('ownership_contract_refs', []),
            'independent_final_authority': False}
        if value['role_id'] in {'IMPLEMENTATION', 'CORRECTIVE'} or (value.get('context_admission') and value.get('binding_continuity_ref')):
            from .validation_evidence import platform_provenance
            try:row['execution_provenance'] = platform_provenance(self)
            except (AttributeError, PermissionError, OSError, ValueError, KeyError, TypeError):
                if value.get('context_admission') and value.get('binding_continuity_ref'):raise
                row['execution_provenance'] = None
        # A signed observation is not by itself an admitted current interaction.
        # The owner, not a caller callback/token, chooses the final validator.
        try:
            parsed_claim = json.loads(claim)
        except (ValueError, TypeError):
            parsed_claim = None
        validation_body = isinstance(parsed_claim, dict) and parsed_claim.get('schema_version') == 'AIPE_VALIDATION_EVIDENCE_V1'
        proof = parsed_claim.get('provenance') if validation_body else None
        from .context_qualification import RELATION
        qualification_evidence = validation_body and (bool(value.get('context_admission')) or
            isinstance(proof,dict) and proof.get('source')==RELATION)
        if qualification_evidence:
            from .validation_evidence import verify_emission_provenance
            verify_emission_provenance(self,parsed_claim)
        interaction_body = isinstance(parsed_claim, dict) and parsed_claim.get('schema_version') == 'AIPE_INTERACTION_ARTIFACT_V2'
        associated_evidence = (isinstance(parsed_claim, dict) and parsed_claim.get('schema_version') == 'AIPE_VALIDATION_EVIDENCE_V1'
            and isinstance(parsed_claim.get('payload', {}).get('request', {}).get('e3_interaction'), dict))
        require(type(interaction_commit) is bool, 'INTERACTION_COMMIT_FLAG_INVALID')
        require(not interaction_commit or interaction_body, 'INTERACTION_BODY_REQUIRED')
        guarded = interaction_commit or associated_evidence
        return row,qualification_evidence,guarded,interaction_body,associated_evidence

    def _verify_emission_image(self,text,row,context_emission,qualification_evidence,guarded):
        """Only the original fixed-image predicates; no write or enrollment."""
        from aipe_vnext_m2.interaction.records import validate_owner_commit
        value=self.descriptor()
        # Validate the exact serialized image that will be replaced,
        # not mutable reference dictionaries supplied by the caller.
        commit_row = json.loads(text)
        try:commit_claim = json.loads(commit_row['claim'])
        except (ValueError,TypeError):commit_claim = None
        from .context_qualification import RELATION
        validation_body=(isinstance(commit_claim,dict) and
            commit_claim.get('schema_version')=='AIPE_VALIDATION_EVIDENCE_V1')
        proof=commit_claim.get('provenance') if validation_body else None
        require(type(context_emission) is bool and type(qualification_evidence) is bool and type(guarded) is bool and
            context_emission==bool(value.get('context_admission') and value.get('binding_continuity_ref')) and
            qualification_evidence==bool(validation_body and (value.get('context_admission') or
                isinstance(proof,dict) and proof.get('source')==RELATION)) and
            guarded==bool(commit_row.get('current_interaction',False)),
            'ORIGINAL_EMISSION_PREDICATE_FLAGS_CHANGED')
        require(commit_row==row,'ORIGINAL_EMISSION_IMAGE_CHANGED')
        if context_emission:
            self._fresh()
            from .context_qualification import execution_relation,verify_evidence_relation
            proof=commit_row['execution_provenance'];actual=execution_relation(self)
            require(all(proof[key]==actual[key] for key in (
                'source','thread_id','actual_origin','path','synthetic','assessment_ref',
                'admission_id','requested_role')),'EVIDENCE_CURRENT_ROLE_PROVENANCE_REQUIRED')
            verify_evidence_relation(proof,self._working,producer=value['role_id'],
                scope=commit_row['scope'],evidence_subject={
                    'project_ref':value['authority_scope']['project_ref'],
                    'candidate_ref':commit_row['subject_identity'],
                    'artifact_identity':commit_row['artifact_identity']})
        if value.get('publisher_admission'):
            from .context_qualification import _PUBLISHER_EMISSION
            require(_PUBLISHER_EMISSION.get() == self.seal,
                    'PUBLISHER_RESERVATION_REQUIRED')
            self._fresh()
            from .context_qualification import _expiry, verify_publisher_assessment
            _expiry(commit_claim['expires_at'])
            assessment,_ = verify_publisher_assessment(
                self._working,value['publisher_admission']['assessment_ref'],issued=True)
            from datetime import datetime
            require(datetime.fromisoformat(commit_claim['expires_at']) <=
                    datetime.fromisoformat(assessment['expires_at']),
                    'PUBLISHER_EXPIRY_EXCEEDS_VALID_WINDOW')
            expected_facts = {key:value[key] for key in (
                'domain_roots','protected_roots','candidate_ref','authority_scope',
                'subject_files','handoff','corrective_of','binding_hash','applicable_artifacts',
                'ownership_contract_refs','validation_workflow_refs','inherited_obligations',
                'binding_continuity_ref')}
            require(commit_claim.get('publisher_assessment_ref') ==
                    value['publisher_admission']['assessment_ref'] and
                    commit_claim.get('source_facts') == expected_facts and
                    commit_claim.get('schema_version') == 'AIPE_CONTEXT_DELEGATION_FACTS_V1',
                    'PUBLISHER_SERIALIZED_SCOPE_CHANGED')
        if qualification_evidence:
            from .validation_evidence import verify_emission_provenance
            self._fresh()
            verify_emission_provenance(self,commit_claim)
        if guarded:
            validate_owner_commit(self,commit_claim,commit_row)

    def validation_request(self, **kwargs):
        from .validation import request
        from .validation_evidence import context_consumption
        with context_consumption(self):return request(self, **kwargs)

    def validation_stage(self, *, predecessor_ref, transition_id):
        """Enter a stage allowed by the pinned protected workflow contract."""
        from .validation_recovery import authorize_stage
        transition = authorize_stage(self, predecessor_ref, transition_id)
        value = self.descriptor()
        handoff = {**value['handoff'], 'validation_stage': transition}
        return _issue(self._working, self._fresh(), value['role_id'], value['domain_roots'],
                      value['protected_roots'], handoff, value['corrective_of'], value['execution_envelope'],
                      context_admission=value.get('context_admission'))

    def validate(self, request, provider):
        from .binding_continuity import _require_no_history_frame_effect
        _require_no_history_frame_effect()
        require(not self.descriptor().get('publisher_admission'),'PUBLISHER_VALIDATION_DENIED')
        from .validation import execute
        from .validation_evidence import context_consumption
        with context_consumption(self):return execute(self, request, provider)

    def audit_evidence(self, refs, **kwargs):
        from .binding_continuity import _require_no_history_frame_effect
        _require_no_history_frame_effect()
        require(not self.descriptor().get('publisher_admission'),'PUBLISHER_AUDIT_DENIED')
        from .validation import audit
        from .validation_evidence import context_consumption
        with context_consumption(self):return audit(self, refs, **kwargs)

    def refreshed(self):
        value = self.descriptor()
        require(not value.get('publisher_admission'),'PUBLISHER_REISSUE_DENIED')
        return _issue(self._working, self._fresh(), value['role_id'], value['domain_roots'],
                      value['protected_roots'], value['handoff'], value['corrective_of'], value['execution_envelope'],
                      context_admission=value.get('context_admission'))

    def classify(self, need):
        require(not self.descriptor().get('publisher_admission'),'PUBLISHER_CLASSIFY_DENIED')
        from .decision_question import classify
        fresh = self._fresh()
        value = self.descriptor()
        current = _issue(self._working, fresh, value['role_id'], value['domain_roots'],
                         value['protected_roots'], value['handoff'], value['corrective_of'], value['execution_envelope'],
                         context_admission=value.get('context_admission'))
        return classify(current, fresh, need)

    def handoff(self, target, *, evidence_refs, findings=(), open_questions=(), envelope=None, context_proposal=None):
        from .binding_continuity import _require_no_history_frame_effect
        _require_no_history_frame_effect()
        from .validation_recovery import _require_no_action_scope
        _require_no_action_scope()
        require(not self.descriptor().get('publisher_admission'),'PUBLISHER_HANDOFF_DENIED')
        current = self.refreshed()
        value = current.descriptor()
        require(target in _HANDOFFS[value['role_id']], 'ROLE_HANDOFF_DENIED')
        require(not value.get('context_admission') or context_proposal is not None,
            'OPT_IN_HANDOFF_REQUIRES_NEW_EXACT_ROLE_DELEGATION')
        require(bool(evidence_refs), 'HANDOFF_EVIDENCE_REQUIRED')
        verified = []
        for ref in evidence_refs:
            path = Path(ref['ref']); require(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == ref['sha256'], 'HANDOFF_EVIDENCE_INVALID')
            row = json.loads(path.read_text())
            signed = {k:v for k,v in row.items() if k != 'issuer_seal'}
            require(hmac.compare_digest(row.get('issuer_seal', ''), _sign(wire(signed))), 'UNISSUED_HANDOFF_EVIDENCE')
            require(row['artifact_identity'] == canonical_hash(_subject_files(value['domain_roots']['production'])), 'HANDOFF_ARTIFACT_CHANGED')
            verified.append(row)
            require(row['issuer'] == value['role_id'] and row['subject_identity'] == value['candidate_ref'] and row['scope'] == value['authority_scope'], 'HANDOFF_EVIDENCE_SUBJECT_OR_ISSUER')
        if target in {'IMPLEMENTATION', 'CORRECTIVE'}:
            _validate_envelope(envelope, value)
        if target == 'CORRECTIVE':
            issued = {r['evidence_id'] for r in verified if r.get('finding')}
            require(bool(findings) and set(findings) <= issued, 'CORRECTIVE_FINDING_LINEAGE_REQUIRED')
        producer_ref = ({k:evidence_refs[-1][k] for k in ('ref','sha256')} if value['role_id'] in {'IMPLEMENTATION', 'CORRECTIVE'}
                        else (value['handoff'] or {}).get('subject_producer_ref'))
        handoff = {'subject_producer_ref': producer_ref, 'source_role': value['role_id'], 'target_role': target,
            'subject_identity': value['candidate_ref'], 'candidate_identity': value['candidate_ref'],
            'artifact_identity': canonical_hash(_subject_files(value['domain_roots']['production'])),
            'authority_scope': value['authority_scope'], 'evidence_refs': list(evidence_refs),
            'findings': list(findings), 'open_questions': list({canonical_hash(q):q for q in [
                *value.get('inherited_obligations',[]), *(value.get('handoff') or {}).get('open_questions',[]), *open_questions]}.values()),
            'decision_context_identity': value['decision_context_identity'],
            'convention_refs': value['convention_refs'],
            'target_writable_domains': role_contract(target)['writable_domains'],
            'execution_envelope_identity': canonical_hash(envelope) if envelope is not None else None,
            'independence': 'NOT_ESTABLISHED_BY_HANDOFF',
            'ownership_contract_refs': value.get('ownership_contract_refs', []),
            'validation_workflow_refs': value.get('validation_workflow_refs', []),
            'successor_contract_refs': value.get('successor_contract_refs', [])}
        target_view = self._working.execution_snapshot(consumer=_CONSUMER[target],
            applicable_artifacts=value['applicable_artifacts'])
        require(target_view['convention_context']['assembly_generation_digest'] == value['assembly_generation_digest'], 'HANDOFF_CONTEXT_CHANGED')
        admission=None
        if context_proposal is not None:
            from .context_qualification import accept_proposal,verify_assessment
            from uuid import uuid4
            assessment_ref=accept_proposal(self._working,context_proposal)
            body,_,_=verify_assessment(self._working,assessment_ref,current=True)
            require(body['requested_role']==target and body['source_facts']['authority_scope']==value['authority_scope']
                and all({k:r[k] for k in ('ref','sha256')} in body['evidence_refs'] for r in evidence_refs),
                'QUALIFICATION_BLOCKED:HANDOFF_DELEGATION_SCOPE')
            admission={'assessment_ref':assessment_ref,'admission_id':uuid4().hex}
        return _issue(self._working, target_view, target, value['domain_roots'], value['protected_roots'],
                      handoff, list(findings) if target == 'CORRECTIVE' else [], envelope,context_admission=admission)


def _validate_envelope(envelope, value):
    # Reuse the existing owner, including its expiry <= now boundary semantics.
    try:
        decision = AuthorizedEnvelopeGuard().validate('AUTHORIZED_EXECUTION_ENVELOPE', envelope,
            expected_baseline_hash=value['candidate_ref']['candidate_hash'],
            requested_scope={'file_scope': [value['domain_roots']['production']]},
            requested_deltas=('LOCAL_CODE_CHANGE',))
    except (TypeError, ValueError, AttributeError) as exc:
        raise AuthorityRejected('INVALID_AUTHORIZED_EXECUTION_ENVELOPE') from exc
    require(decision.allowed, decision.reason)


def _issue(working, snapshot, role, roots, protected, handoff, corrective_of, envelope=None, *, context_admission=None, publisher_admission=None):
    from .binding_continuity import _require_no_history_frame_effect
    _require_no_history_frame_effect()
    from .validation_evidence import _require_current_authority_scope
    _require_current_authority_scope()
    from .validation_recovery import _require_no_action_scope
    _require_no_action_scope()
    c = snapshot['convention_context']; manifest = c['assembly_source_manifest']
    value = {'role_id': role, 'contract_identity': role_contract(role)['contract_identity'],
        'workflow_entry': 'WorkingContext.requirement_authority' if handoff is None else 'validated_role_handoff',
        'candidate_ref': manifest['candidate_ref'], 'binding_hash': manifest['binding_hash'], 'assembly_generation_digest': c['assembly_generation_digest'],
        'decision_context_identity': canonical_hash(snapshot['decision_context']),
        'convention_refs': [r['convention_id'] for r in c['conventions']],
        'execution_envelope': envelope, 'applicable_artifacts': c['execution_context']['applicable_artifacts'],
        'authority_scope': {'applicable_artifacts': c['execution_context']['applicable_artifacts'],
                            'project_ref': manifest['project_ref'], 'candidate_ref': manifest['candidate_ref'],
                            'production_root': roots['production'], 'requirement_draft_root': roots['requirement_draft']},
        'domain_roots': roots, 'subject_files': _subject_files(roots['production']), 'protected_roots': protected, 'handoff': handoff, 'corrective_of': corrective_of}
    # Only the trusted workflow's protected roots may supply completeness authority.
    from .validation_evidence import pin
    value['ownership_contract_refs'] = (handoff or {}).get('ownership_contract_refs', []) if handoff else [
        pin(Path(root)/'validation-ownership.json') for root in protected
        if (Path(root)/'validation-ownership.json').is_file()]
    value['validation_workflow_refs'] = (handoff or {}).get('validation_workflow_refs', []) if handoff else [
        pin(Path(root)/'validation-workflow.json') for root in protected
        if (Path(root)/'validation-workflow.json').is_file()]
    value['successor_contract_refs'] = (handoff or {}).get('successor_contract_refs', []) if handoff else [
        pin(Path(root)/'successor-ownership.json') for root in protected
        if (Path(root)/'successor-ownership.json').is_file()]
    if getattr(working.runtime,'binding_continuity_ref',None) is not None:
        value['binding_continuity_ref']=working.runtime.binding_continuity_ref
    if publisher_admission is not None:
        from .context_qualification import verify_publisher_assessment
        assessment,_=verify_publisher_assessment(working,publisher_admission['assessment_ref'])
        require(role=='CORRECTIVE' and assessment['source_facts']['domain_roots']==roots,
                'PUBLISHER_ISSUER_SCOPE_INVALID')
        value['publisher_admission']=publisher_admission
        value['workflow_entry']='AC01_fresh_bounded_publisher_reentry'
    previous=getattr(working.runtime,'_e2_live_roles',{}).get(roots['production'])
    previous=previous.descriptor() if previous is not None else None
    value['inherited_obligations']=(list({canonical_hash(q):q for q in [
        *previous.get('inherited_obligations',[]), *(previous.get('handoff') or {}).get('open_questions',[])]}.values())
        if previous and previous['candidate_ref']==value['candidate_ref'] and previous['authority_scope']==value['authority_scope'] else [])
    if context_admission is not None:
        from .context_qualification import verify_assessment
        body,assessment,record=verify_assessment(working,context_admission['assessment_ref'],current=True)
        require(body['requested_role']==role and body['source_facts']['domain_roots']==roots,
            'QUALIFICATION_BLOCKED:ISSUER_SCOPE')
        value['context_admission']=context_admission
    payload = wire(value)
    role = RoleExecution(payload, _sign(payload), working)
    from .execution_admission import retain_role
    if publisher_admission is not None:
        from .context_qualification import _save
        state=working.load();key=canonical_hash(assessment['relation_ref'])
        record=state['e2_publisher_reentries'][key]
        require(record['status']=='ASSESSED' and record['admission_id'] is None,'PUBLISHER_ADMISSION_REPLAYED')
        record.update(admission_id=publisher_admission['admission_id'],status='ADMITTED')
        _save(working,state)
    retain_role(role)
    if context_admission is not None:
        from .context_qualification import _register_issued_admission
        _register_issued_admission(role)
    return role


def fresh_publisher_entry(working, relation_ref, *, envelope):
    """AC-01 original issuer; this Role has only one bounded publication operation."""
    from .binding_continuity import writer_lock
    with writer_lock(working.runtime):
        return _fresh_publisher_entry_locked(working,relation_ref,envelope=envelope)


def _fresh_publisher_entry_locked(working, relation_ref, *, envelope):
    from uuid import uuid4
    from .context_qualification import assess_publisher_reentry,verify_publisher_assessment
    assessment_ref=assess_publisher_reentry(working,relation_ref,envelope=envelope)
    assessment,_=verify_publisher_assessment(working,assessment_ref)
    facts=assessment['source_facts']
    snapshot=working.execution_snapshot(consumer='IMPLEMENTATION',applicable_artifacts=facts['applicable_artifacts'])
    return _issue(working,snapshot,'CORRECTIVE',facts['domain_roots'],facts['protected_roots'],
                  facts['handoff'],facts['corrective_of'],envelope,
                  publisher_admission={'assessment_ref':assessment_ref,'admission_id':uuid4().hex})


def fresh_context_entry(working, proposal, *, envelope=None):
    """AC-01 original issuer entry: facts recognition, never capability replay."""
    from uuid import uuid4
    from .context_qualification import (accept_proposal, verify_assessment, effect_floor)
    from .progression import WorkingContext
    require(type(working) is WorkingContext,'WORKING_CONTEXT_OWNER_REQUIRED')
    require(current_scope() is None,'NESTED_ROLE_SWITCH_DENIED')
    assessment_ref=accept_proposal(working,proposal)
    body,assessment,record=verify_assessment(working,assessment_ref,current=True)
    facts=body['source_facts'];target=body['requested_role']
    previous=getattr(working.runtime,'_e2_live_roles',{}).get(facts['domain_roots']['production'])
    if previous is not None:
        prior=previous.descriptor()
        admission=prior.get('context_admission')
        if admission and prior['role_id']==target:
            prior_body,prior_assessment,_=verify_assessment(working,admission['assessment_ref'],current=True)
            require(prior_body['context_id']==body['context_id'] and
                prior_body['source_facts']['authority_scope']==facts['authority_scope'],
                'QUALIFICATION_BLOCKED:LIVE_ROLE_CONTEXT_OR_SCOPE')
            previous._fresh();effect_floor(previous)
            return previous
        require(previous is None,'QUALIFICATION_BLOCKED:EXISTING_OTHER_LIVE_ROLE')
    if target in {'IMPLEMENTATION','CORRECTIVE'}:
        _validate_envelope(envelope,facts)
        require(canonical_hash(envelope)==body['envelope_identity'],'QUALIFICATION_BLOCKED:ENVELOPE_SCOPE_CHANGED')
    else:require(envelope is None,'REVIEWER_CANNOT_IMPORT_PRODUCER_ENVELOPE')
    # A temporary read-only view carries facts to the original attempt owner;
    # it has no activate/write/emit/descriptor seal and is never returned.
    from types import SimpleNamespace
    view=SimpleNamespace(descriptor=lambda:facts,_working=working)
    effect_floor(view)
    snapshot=working.execution_snapshot(consumer=_CONSUMER[target],applicable_artifacts=facts['applicable_artifacts'])
    admission={'assessment_ref':assessment_ref,'admission_id':uuid4().hex}
    return _issue(working,snapshot,target,facts['domain_roots'],facts['protected_roots'],
        facts['handoff'],facts['corrective_of'],envelope,context_admission=admission)


def requirement_entry(working, *, production_root, draft_root, evidence_root, protected_roots, applicable_artifacts=()):
    """Trusted workflow supplies ownership roots; never an Agent-selected role."""
    from .validation_evidence import _require_current_authority_scope
    _require_current_authority_scope()
    from .validation_recovery import _require_no_action_scope
    _require_no_action_scope()
    from .progression import WorkingContext
    require(type(working) is WorkingContext, 'WORKING_CONTEXT_OWNER_REQUIRED')
    roots = dict(zip(('production', 'requirement_draft', 'evidence'),
                     map(lambda p: str(Path(p).resolve()), (production_root, draft_root, evidence_root))))
    paths = [Path(p) for p in roots.values()]
    require(all(a != b and a not in b.parents and b not in a.parents for i,a in enumerate(paths) for b in paths[i+1:]), 'DOMAIN_ROOT_OVERLAP')
    protected = [str(Path(p).resolve()) for p in protected_roots]
    protected += [str(working.runtime.repository.root.resolve()),
                  str(working.runtime.human_decision_port.root.resolve()),
                  str((Path(working.runtime.workspace) / 'accepted-decisions').resolve())]
    require(bool(protected), 'APPROVED_AUTHORITY_ROOTS_REQUIRED')
    from .execution_admission import bind_workflow
    # Reject invalid context before persisting an execution scope without a Role.
    applicable_artifacts=tuple(applicable_artifacts)
    snapshot = working.execution_snapshot(applicable_artifacts=applicable_artifacts)
    if bind_workflow(working,roots,protected):
        snapshot = working.execution_snapshot(applicable_artifacts=applicable_artifacts)
    return _issue(working, snapshot, 'REQUIREMENT', roots, protected, None, [])


def read_issued_interaction_envelope(ref):
    """Verify complete current envelope with the original role owner's seal.

    As with RoleExecution, current issuance is process-local. Historical bytes
    remain readable through read_ref after restart, without granting authority.
    """
    from .validation_evidence import read_ref
    data = read_ref(ref)
    row = json.loads(data)
    fields = {'kind', 'claim', 'issuer', 'subject_identity', 'scope', 'artifact_identity',
              'evidence_refs', 'finding', 'decision_context_identity', 'corrective_of',
              'ownership_contract_refs', 'independent_final_authority', 'evidence_id',
              'issuer_seal', 'record_envelope_version', 'current_interaction', 'issued_root'}
    if row.get('issuer') in {'IMPLEMENTATION', 'CORRECTIVE'}:
        fields.add('execution_provenance')
    require(set(row) == fields and wire(row).encode() == data, 'NONCANONICAL_OWNER_ENVELOPE')
    require(row['record_envelope_version'] == 'AIPE_ROLE_INTERACTION_ENVELOPE_V1'
            and row['current_interaction'] is True and row['independent_final_authority'] is False,
            'CURRENT_OWNER_ISSUANCE_REQUIRED')
    require(row['issuer'] in _EVIDENCE and row['kind'] == _EVIDENCE[row['issuer']], 'EVIDENCE_ISSUER_KIND_MISMATCH')
    require(canonical_hash({k:v for k,v in row.items() if k not in {'evidence_id','issuer_seal'}}) == row['evidence_id'],
            'OWNER_ENVELOPE_IDENTITY_INVALID')
    require(isinstance(row['issuer_seal'], str) and hmac.compare_digest(row['issuer_seal'],
            _sign(wire({k:v for k,v in row.items() if k != 'issuer_seal'}))), 'OWNER_ENVELOPE_SEAL_INVALID')
    path = Path(ref['ref'])
    require(path == Path(row['issued_root']) / (row['evidence_id'] + '.json')
            and path.parent.name == row['issuer'], 'OWNER_ENVELOPE_LOCATION_INVALID')
    require(row['scope']['candidate_ref'] == row['subject_identity'], 'OWNER_ENVELOPE_SUBJECT_INVALID')
    return row
