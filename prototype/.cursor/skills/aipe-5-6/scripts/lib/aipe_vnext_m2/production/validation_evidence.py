"""Immutable role evidence references and stable, non-voting derived bundles."""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
from uuid import uuid4
from contextlib import contextmanager
from contextvars import ContextVar

from aipe_vnext_m2.gates.contracts import canonical_hash
from .role_authority import AuthorityRejected, require, wire, _subject_files
from .validation_semantics import derived

SCHEMA = 'AIPE_VALIDATION_EVIDENCE_V1'
_CONTEXT_OWNER=ContextVar('original_opt_in_context_consumer',default=None)
_HISTORICAL_FACTS=ContextVar('original_continuity_emission_history',default=None)


@contextmanager
def _historical_fact_reads(proposal):
    """Continuity history reconstruction only; no current action predicates."""
    token=_HISTORICAL_FACTS.set(proposal)
    try:yield
    finally:_HISTORICAL_FACTS.reset(token)


def _require_current_authority_scope():
    require(_HISTORICAL_FACTS.get() is None,'HISTORICAL_FACT_SCOPE_CANNOT_AUTHORIZE')


def _historical_relation(value, *, ref):
    from .context_qualification import _registered_emission_fact
    proposal=_HISTORICAL_FACTS.get()
    require(proposal is not None,'ORIGINAL_HISTORICAL_FACT_SCOPE_REQUIRED')
    _,proof=_registered_emission_fact(proposal,ref)
    require(proof==value,'REGISTERED_EMISSION_PROVENANCE_INVALID')
    return value


@contextmanager
def context_consumption(role):
    """Original owner entry explicitly opts its nested readers into the new type."""
    role._fresh()
    token=_CONTEXT_OWNER.set(role._working if role.descriptor().get('context_admission') else None)
    try:yield
    finally:_CONTEXT_OWNER.reset(token)


@contextmanager
def owner_context_read(owner):
    from .progression import WorkingContext
    require(type(owner) is WorkingContext,'ORIGINAL_WORKING_CONTEXT_OWNER_REQUIRED')
    token=_CONTEXT_OWNER.set(owner)
    try:yield
    finally:_CONTEXT_OWNER.reset(token)


def pin(path):
    path = Path(path).resolve(strict=True)
    require(path.is_file(), 'EVIDENCE_FILE_REQUIRED')
    return {'ref': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def read_ref(ref):
    require(isinstance(ref, dict) and set(ref) == {'ref', 'sha256'}, 'EVIDENCE_REFERENCE_REQUIRED')
    path = Path(ref['ref'])
    require(path.is_absolute() and not path.is_symlink(), 'EVIDENCE_PATH_INVALID')
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == ref['sha256'], 'EVIDENCE_HASH_MISMATCH')
    return data


def platform_provenance(role):
    if role.descriptor().get('context_admission'):
        from .context_qualification import execution_relation
        return execution_relation(role)
    from .codex_decision import CodexHumanDecisionAdapter
    adapter = role._working.runtime._codex_decision_adapter
    require(type(adapter) is CodexHumanDecisionAdapter, 'CODEX_PROVENANCE_OWNER_REQUIRED')
    raw, _ = adapter._read()
    return {'thread_id': adapter.thread_id, 'path': str(adapter.path), 'prefix_bytes': len(raw),
        'prefix_sha256': hashlib.sha256(raw).hexdigest(), 'synthetic': adapter.test,
        'source': 'CodexHumanDecisionAdapter._read'}


def verify_platform(value):
    from .codex_decision import _records, normalize_platform_provenance
    require(isinstance(value, dict) and type(value.get('synthetic')) is bool, 'PLATFORM_PROVENANCE_REQUIRED')
    path = Path(value['path']).resolve(strict=True)
    if value['synthetic']:
        root = os.environ.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT')
        require(os.environ.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE') == '1' and root
                and path.is_relative_to(Path(root).resolve().parent), 'SYNTHETIC_PROVENANCE_NOT_REAL')
    else:
        require(path.is_relative_to((Path.home()/'.codex/sessions').resolve()), 'PLATFORM_SOURCE_OUTSIDE_OWNER')
    raw, records = _records(path)
    size = value['prefix_bytes']
    require(type(size) is int and size > 0 and len(raw) >= size and
        hashlib.sha256(raw[:size]).hexdigest() == value['prefix_sha256'], 'PLATFORM_PREFIX_CHANGED')
    meta = records[0]['payload']
    require(meta.get('id') == meta.get('session_id') == value['thread_id']
            and meta.get('thread_source') == 'user'
            and normalize_platform_provenance(meta.get('originator')) is not None,
            'PLATFORM_CONTEXT_NOT_VERIFIED')
    return value


def verify_execution_provenance(value, *, context_owner=None):
    """Explicit owner opt-in; default user verifier semantics remain unchanged."""
    from .context_qualification import RELATION, verify_relation
    _require_current_authority_scope()
    if isinstance(value,dict) and value.get('source')==RELATION:
        context_owner=context_owner or _CONTEXT_OWNER.get()
        require(context_owner is not None,'OPT_IN_CONTEXT_OWNER_REQUIRED')
        return verify_relation(value,context_owner)
    return verify_platform(value)


def accept_context_qualification(working,proposal):
    from .context_qualification import accept_proposal
    return accept_proposal(working,proposal)


def subject(role):
    d = role.descriptor()
    return {'project_ref': d['authority_scope']['project_ref'], 'candidate_ref': d['candidate_ref'],
        'artifact_identity': canonical_hash(_subject_files(d['domain_roots']['production']))}


def completion_view(role, ref, *, request_value, input_identity):
    """Six-condition recognition by the original owner, distinct from test PASS."""
    role._fresh()
    root=Path(role.descriptor()['domain_roots']['evidence']).resolve()
    path=Path(ref['ref'])
    require(path.resolve().is_relative_to(root) and not path.is_symlink(),
            'COMPLETION_OUTSIDE_ORIGINAL_OWNER')
    record=read_record(ref,context_owner=role._working if role.descriptor().get('context_admission') else None);p=record['payload']
    raw=json.loads(read_ref(ref))
    from .role_authority import _sign
    require(hmac.compare_digest(raw.get('issuer_seal',''),
        _sign(wire({k:v for k,v in raw.items() if k!='issuer_seal'}))),
        'COMPLETION_ORIGINAL_ISSUER_NOT_CURRENT')
    action=p.get('action_completion') or {}
    require(record['kind']=='VALIDATION_RESULT' and record['original_producer']=='VALIDATION',
            'ORIGINAL_ACTION_OWNER_PROOF_REQUIRED')
    require(path.stem==record['evidence_id'],'COMPLETION_OWNER_LOCATOR_INVALID')
    exact=record['subject']==request_value['subject']==subject(role)
    action_complete=(p.get('validation_started') is True and action.get('method')=='VALIDATION_OWNER_CALLBACK_RETURN'
        and action.get('completed') is True and action.get('callback_returned') is True)
    result_known=('output' in action and isinstance(action['output'],str)
        and action.get('output_sha256')==hashlib.sha256(action['output'].encode()).hexdigest())
    effect_known=action.get('effect') in {'NONE','RESOLVED'}
    recognized=(p.get('attempt',{}).get('input_identity')==input_identity
        and p['request']['claim_id']==request_value['claim_id']
        and json.loads(read_ref(p['request']['contract_ref']))==json.loads(read_ref(request_value['contract_ref']))
        and action.get('output')==wire(p.get('observation')))
    conditions={'exact_subject_known':exact,'action_fully_completed':action_complete,
        'result_output_known':result_known,'effect_known':effect_known,
        'evidence_available':True,'current_owner_recognizes_result':recognized}
    return {'completeness':'COMPLETE' if all(conditions.values()) else 'INCOMPLETE',
        'conditions':conditions,'effect':action.get('effect','UNKNOWN'),
        'reusable':all(conditions.values()),'evidence_ref':ref,
        'execution_authorization':False,'finding_closure':False}


def _producer_provenance_row(ref, expected_subject):
    row=json.loads(read_ref(ref))
    raw={k:v for k,v in row.items() if k not in {'evidence_id','issuer_seal'}}
    require(canonical_hash(raw)==row['evidence_id'] and bool(row.get('issuer_seal')),
            'PRODUCER_LINEAGE_INVALID')
    require(row['issuer'] in {'IMPLEMENTATION','CORRECTIVE'}
        and row['kind']=={'IMPLEMENTATION':'IMPLEMENTATION_EVIDENCE','CORRECTIVE':'CORRECTIVE_EVIDENCE'}[row['issuer']],
        'PRODUCER_ROLE_INVALID')
    require(row['subject_identity']==expected_subject['candidate_ref']
        and row['scope']['project_ref']==expected_subject['project_ref']
        and row['artifact_identity']==expected_subject['artifact_identity'], 'PRODUCER_SUBJECT_MISMATCH')
    return row


def producer_provenance(ref, expected_subject, *, context_owner=None):
    """Read the producer reference admitted by the sealed, verified Role handoff."""
    _require_current_authority_scope()
    row=_producer_provenance_row(ref,expected_subject)
    return verify_execution_provenance(row['execution_provenance'],context_owner=context_owner)


def _historical_independence(provider, provenance, expected_subject, producer_ref, record_ref):
    from .context_qualification import RELATION
    row=_producer_provenance_row(producer_ref,expected_subject)
    value=row['execution_provenance']
    producer=(_historical_relation(value,ref=producer_ref) if value.get('source')==RELATION
              else verify_platform(value))
    if provenance.get('source')==RELATION:
        _historical_relation(provenance,ref=record_ref)
    else:verify_platform(provenance)
    return _independence_facts(provider,provenance,producer,producer_ref)


def verified_independence(provider, provenance, expected_subject, producer_ref, *, context_owner=None):
    producer=producer_provenance(producer_ref,expected_subject,context_owner=context_owner)
    verify_execution_provenance(provenance,context_owner=context_owner)
    return _independence_facts(provider,provenance,producer,producer_ref)


def _independence_facts(provider,provenance,producer,producer_ref):
    require(provider['producer_provenance_ref']==producer_ref
        and provider['producer_provenance']==producer
        and provider['context_id']==provenance['thread_id'], 'PROVIDER_PROVENANCE_MISMATCH')
    require(producer['synthetic']==provenance['synthetic'], 'SYNTHETIC_REAL_EVIDENCE_MIXED')
    level=('DETERMINISTIC' if provider['provider_type']=='DETERMINISTIC_TESTS' else
        'INDEPENDENT_CONTEXT' if provider['provider_type']=='SAME_MODEL_VALIDATION'
        and producer['thread_id']!=provenance['thread_id'] else 'SAME_CONTEXT')
    require(provider['independence_level']==level,'INDEPENDENCE_NOT_ESTABLISHED')
    return level=='INDEPENDENT_CONTEXT'


def verify_emission_provenance(role,body):
    """The original emitter binds typed claims to its actual issued actor."""
    from .context_qualification import RELATION,verify_evidence_relation
    d=role.descriptor();proof=body.get('provenance')
    require(isinstance(proof,dict),'EVIDENCE_PROVENANCE_REQUIRED')
    if not d.get('context_admission'):
        require(proof.get('source')!=RELATION,'LEGACY_EMITTER_CANNOT_USE_TYPED_PROVENANCE')
        return verify_platform(proof)
    require(body.get('original_producer')==d['role_id'] and body.get('subject')==subject(role),
        'EVIDENCE_CURRENT_ACTOR_SUBJECT_REQUIRED')
    own=platform_provenance(role)
    require(all(proof.get(key)==own[key] for key in
        ('source','thread_id','actual_origin','path','synthetic','assessment_ref','admission_id','requested_role')),
        'EVIDENCE_CURRENT_ROLE_PROVENANCE_REQUIRED')
    return verify_evidence_relation(proof,role._working,producer=d['role_id'],
        scope=d['authority_scope'],evidence_subject=body['subject'])


def _prepare_record(role,kind,payload,inputs,finding,provenance):
    """Exact original typed-record checks; the caller owns the later emission."""
    d = role.descriptor(); producer = d['role_id']
    require(producer in {'VALIDATION', 'AUDIT', 'CORRECTIVE'}, 'VALIDATION_EVIDENCE_ROLE_DENIED')
    allowed = {'VALIDATION': {'VALIDATION_RESULT'}, 'AUDIT': {'AUDIT_JUDGEMENT'}, 'CORRECTIVE': {'CORRECTIVE_LINK'}}
    require(kind in allowed[producer], 'VALIDATION_EVIDENCE_KIND_DENIED')
    for ref in inputs:read_ref(ref)
    body = {'schema_version': SCHEMA, 'kind': kind, 'subject': subject(role),
        'subject_manifest':_subject_files(d['domain_roots']['production']),
        'ownership_contract_refs':d.get('ownership_contract_refs', []),
        'original_producer': producer, 'provenance': provenance or platform_provenance(role),
        'created_at': datetime.now(timezone.utc).isoformat(), 'ordering_id': uuid4().hex,
        'input_evidence': list(inputs), 'payload': payload}
    verify_emission_provenance(role,body)
    return body


def emit_record(role, kind, payload, *, inputs=(), finding=False, provenance=None):
    d=role.descriptor();producer=d['role_id']
    body=role._run_emission_read(role._prepare_validation_record,kind,payload,inputs,finding,provenance)
    evidence_kind = {'VALIDATION':'VALIDATION_RESULT','AUDIT':'AUDIT_JUDGEMENT','CORRECTIVE':'CORRECTIVE_EVIDENCE'}[producer]
    row = role.emit(evidence_kind, wire(body), evidence_refs=inputs, finding=finding)
    return {'ref': row['ref'], 'sha256': row['sha256']}


def read_record(ref, *, context_owner=None):
    if context_owner is not None:_require_current_authority_scope()
    row = json.loads(read_ref(ref))
    body = json.loads(row['claim'])
    require(body['schema_version'] == SCHEMA, 'UNSUPPORTED_VALIDATION_EVIDENCE')
    raw = {k:v for k,v in row.items() if k not in {'evidence_id', 'issuer_seal'}}
    require(canonical_hash(raw) == row['evidence_id'], 'EVIDENCE_LINEAGE_IDENTITY_MISMATCH')
    require(row['issuer'] == body['original_producer'] and
        row['subject_identity'] == body['subject']['candidate_ref'] and
        row['artifact_identity'] == body['subject']['artifact_identity'], 'EVIDENCE_PRODUCER_OR_SUBJECT_MISMATCH')
    require(row.get('ownership_contract_refs', []) == body.get('ownership_contract_refs', []),
            'OWNERSHIP_PROVENANCE_MISMATCH')
    require(row['evidence_refs'] == body['input_evidence'], 'EVIDENCE_SOURCE_INPUT_MISMATCH')
    require(bool(row.get('issuer_seal')) and bool(body['ordering_id']), 'EVIDENCE_PROVENANCE_MISSING')
    require({'project_ref','candidate_ref','artifact_identity'} == set(body['subject']), 'EVIDENCE_TYPED_SUBJECT_REQUIRED')
    from .context_qualification import RELATION,verify_evidence_relation
    if body['provenance'].get('source')==RELATION:
        if _HISTORICAL_FACTS.get() is not None:
            _historical_relation(body['provenance'],ref=ref)
        else:
            original_owner=context_owner or _CONTEXT_OWNER.get()
            require(original_owner is not None,'OPT_IN_CONTEXT_OWNER_REQUIRED')
            verify_evidence_relation(body['provenance'],original_owner,producer=body['original_producer'],
                scope=row['scope'],evidence_subject=body['subject'])
    if 'subject_manifest' in body:
        require(canonical_hash(body['subject_manifest'])==body['subject']['artifact_identity'],'EVIDENCE_SUBJECT_MANIFEST_INVALID')
    if body['kind']=='VALIDATION_RESULT':
        from .validation_semantics import OUTCOMES, FAILURES, classify_observation
        p=body['payload'];o=p['unified_outcome'];provider=p['validator_provider']
        require(body['original_producer']=='VALIDATION' and row['kind']=='VALIDATION_RESULT'
            and p['subject']==body['subject']==o['subject'] and o['produced_by_role']=='VALIDATION'
            and o['produced_by_validator']==provider['provider_id']
            and o['outcome_code'] in OUTCOMES and o['independent_final_success'] is False
            and p['severity'] in {'P1','P2','P3'} and bool(p['finding_id']) and bool(p['claim_id']),
            'VALIDATION_RESULT_CONTRACT_INVALID')
        if p['precondition_result']['status']=='READY':
            if _HISTORICAL_FACTS.get() is not None:
                _historical_independence(provider,body['provenance'],body['subject'],
                    p['request']['producer_provenance_ref'],ref)
            else:
                verified_independence(provider,body['provenance'],body['subject'],
                    p['request']['producer_provenance_ref'],context_owner=context_owner)
        else:
            require(provider['independence_level']!='INDEPENDENT_CONTEXT', 'INDEPENDENCE_NOT_ESTABLISHED')
        classification=p['failure_classification']
        require(o['failure_classification']==classification and p['provenance']==body['provenance']
            and p['request']['subject']==body['subject'] and p['request']['claim_id']==p['claim_id']
            and p['request']['finding_id']==p['finding_id'], 'VALIDATION_SOURCE_BINDING_INVALID')
        require(classification is None or classification in FAILURES, 'FAILURE_CLASSIFICATION_INVALID')
        if classification:
            require(o['outcome_code']==FAILURES[classification][0] and p['issue_owner']==FAILURES[classification][1],
                    'FAILURE_MAPPING_INVALID')
        if o['outcome_code'] in {'SUCCESS','SUCCESS_WITH_CONCERNS','NEEDS_CORRECTIVE'} or classification=='VALIDATION_EXPECTATION_DEFECT':
            require(p['validation_started'] is True and p['precondition_result']['status']=='READY'
                and all(not c['blocking'] and c['status']=='READY' for c in p['precondition_result']['checks']),
                'VALIDATION_NOT_EXECUTED')
            contract=json.loads(read_ref(p['request']['contract_ref']))
            require(contract['subject']==body['subject'] and contract['claim_id']==p['claim_id']
                and contract['authority_kind'] in {'APPROVED_REQUIREMENT','VERSIONED_CONTRACT'}
                and bool(contract['source_refs']), 'EXPECTED_CONTRACT_BINDING_INVALID')
            for source in contract['source_refs']:read_ref(source)
            require(classify_observation(p['observation'],contract)==classification,'OBSERVATION_CLASSIFICATION_MISMATCH')
        require(provider['independence_level'] in {'SAME_CONTEXT','INDEPENDENT_CONTEXT','DETERMINISTIC','HUMAN','NOT_ESTABLISHED'},
                'PROVIDER_INDEPENDENCE_INVALID')
    created = datetime.fromisoformat(body['created_at'])
    require(created.tzinfo is not None and created <= datetime.now(timezone.utc), 'EVIDENCE_TIMESTAMP_INVALID')
    if _HISTORICAL_FACTS.get() is not None:
        if body['provenance'].get('source')==RELATION:
            _historical_relation(body['provenance'],ref=ref)
        else:verify_platform(body['provenance'])
    else:verify_execution_provenance(body['provenance'],context_owner=context_owner)
    for source in body['input_evidence']:read_ref(source)
    return {**body, 'evidence_id': row['evidence_id'], 'source_ref': ref,
        'corrective_of': row['corrective_of'], 'original_role_evidence_kind': row['kind']}


def aggregate(refs, *, expected_subject, required_providers=(), require_independent=False, context_owner=None):
    records, invalid = [], []
    unique = {wire(r):r for r in refs}
    for ref in sorted(unique.values(), key=wire):
        try:
            row = read_record(ref,context_owner=context_owner)
            require(row['subject'] == expected_subject, 'EVIDENCE_SUBJECT_MISMATCH')
            require(row['kind'] == 'VALIDATION_RESULT' and row['original_producer'] == 'VALIDATION', 'VALIDATOR_EVIDENCE_REQUIRED')
            payload = row['payload'];provider = payload['validator_provider']
            require(provider['can_modify_subject'] is False and provider['final_authority'] is False,
                    'PROVIDER_AUTHORITY_INVALID')
            require(provider['context_id'] == row['provenance']['thread_id'], 'PROVIDER_CONTEXT_MISMATCH')
            require(payload['unified_outcome']['subject'] == row['subject'], 'OUTCOME_SUBJECT_MISMATCH')
            if provider['independence_level'] == 'INDEPENDENT_CONTEXT':
                verified_independence(provider,row['provenance'],row['subject'],payload['request']['producer_provenance_ref'],context_owner=context_owner)
            if provider['independence_level'] == 'HUMAN':
                # A generic report or provider label is never a HumanDecisionPort receipt.
                raise AuthorityRejected('HUMAN_VALIDATION_REFERENCE_REQUIRES_HUMAN_OWNER_ADAPTER')
            records.append(row)
        except (AuthorityRejected, OSError, ValueError, KeyError, TypeError) as exc:
            invalid.append({'ref': ref, 'diagnostic': str(exc)})
    # Recheck the caller's pinned set after collection to reject torn consumption.
    for ref in unique.values():
        try:read_ref(ref)
        except (AuthorityRejected,OSError,ValueError,KeyError,TypeError) as exc:
            invalid.append({'ref':ref,'diagnostic':str(exc)})
    providers = {r['payload']['validator_provider']['provider_id'] for r in records}
    missing = sorted(set(required_providers) - providers)
    independent = any(r['payload']['validator_provider']['independence_level'] == 'INDEPENDENT_CONTEXT' for r in records)
    claims = {}
    for r in records:
        p = r['payload'];claims.setdefault(p['claim_id'], set()).add(p['unified_outcome']['outcome_code'])
    conflicts = [{'claim_id': k, 'outcomes': sorted(v)} for k,v in sorted(claims.items()) if len(v)>1]
    absent = require_independent and not independent
    status = ('INVALID_EVIDENCE' if invalid else 'CONFLICTING_EVIDENCE' if conflicts else
              'MISSING_REQUIRED_EVIDENCE' if missing or not records else
              'INDEPENDENT_EVIDENCE_ABSENT' if absent else 'ALL_CONSISTENT')
    return derived({'schema_version':'AIPE_EVIDENCE_BUNDLE_V1','subject':expected_subject,'status':status,
        'provider_evidence':records,'source_refs':list(unique.values()),'conflicts':conflicts,
        'missing_evidence':missing,'invalid_evidence':invalid,'independent_evidence_absent':absent,
        'generation':canonical_hash(sorted(unique)), 'automatic_winner':False,
        'provenance':'ORIGINAL_PRODUCERS_RETAINED_NOT_REISSUED', 'final_authority':False})


def stable_records(root, *, context_owner=None):
    """Bounded stable read of existing role evidence; no new index or Issue Store."""
    root = Path(root)
    for _ in range(3):
        before = _subject_files(root);records=[];invalid=[]
        for name, digest in sorted(before.items()):
            path = root/name
            if path.suffix != '.json':continue
            ref = {'ref':str(path.resolve()),'sha256':digest}
            try:
                raw = json.loads(read_ref(ref));claim = raw.get('claim', '')
                require(isinstance(raw,dict) and raw.get('evidence_id')==path.stem
                    and bool(raw.get('issuer_seal')) and canonical_hash({k:v for k,v in raw.items()
                        if k not in {'evidence_id','issuer_seal'}})==raw.get('evidence_id'),
                    'ROLE_EVIDENCE_INTEGRITY_INVALID')
                if not isinstance(claim,str) or SCHEMA not in claim:continue
                records.append(read_record(ref,context_owner=context_owner))
            except (AuthorityRejected, OSError, ValueError, KeyError, TypeError) as exc:
                invalid.append({'ref':ref,'diagnostic':str(exc)})
        after = _subject_files(root)
        if before == after:
            return records, invalid, canonical_hash(before)
    raise AuthorityRejected('EVIDENCE_VIEW_UNSTABLE')


def resolve_validation_ancestry(contract, request):
    """Resolve pinned evidence anywhere in source wrappers; field placement is not authority."""
    active=set();cache={}
    def sources(value):
        if isinstance(value,dict):
            if 'ref' in value:
                require(set(value)=={'ref','sha256'},'ANCESTRY_UNPINNED_REFERENCE')
                return [value]
            return [ref for child in value.values() for ref in sources(child)]
        if isinstance(value,list):return [ref for child in value for ref in sources(child)]
        return []
    def resolve(ref):
        key=wire(ref);path=ref['ref']
        require(path not in active,'ANCESTRY_CYCLE')
        if key in cache:return cache[key]
        active.add(path)
        try:
            raw=json.loads(read_ref(ref))
            if isinstance(raw,dict) and 'claim' in raw and SCHEMA in str(raw['claim']):
                row=read_record(ref)
                require(row['kind']=='VALIDATION_RESULT','ANCESTRY_VALIDATION_PARENT_REQUIRED')
                p=row['payload'];formal=json.loads(read_ref(p['request']['contract_ref']))
                parents=walk(formal,p['request'])
                declared=p.get('attempt',{}).get('validation_depth')
                require(type(declared) is int and declared==parents['depth'],'ANCESTRY_DEPTH_MISMATCH')
                result={key:{'ref':ref,'depth':parents['depth'],'producer':row['provenance'],
                    'subject':row['subject']}}
            else:
                result={}
                for child in sources(raw):result.update(resolve(child))
            cache[key]=result
            return result
        except AuthorityRejected:
            raise
        except (OSError,ValueError,KeyError,TypeError) as exc:
            raise AuthorityRejected('ANCESTRY_SOURCE_UNAVAILABLE') from exc
        finally:active.remove(path)
    def walk(formal,r):
        semantic={}
        for ref in sources(formal.get('source_refs',[])):semantic.update(resolve(ref))
        explicit=formal.get('meta_validation_parent')
        if explicit:semantic.update(resolve(explicit))
        workflow={}
        if r.get('parent_validation_ref'):workflow=resolve(r['parent_validation_ref'])
        if r.get('validation_kind')=='META_VALIDATION':
            require(bool(workflow or semantic),'META_PARENT_REQUIRED')
            semantic.update(workflow)
        require(len(semantic)<=1 and len(workflow)<=1,'ANCESTRY_AMBIGUOUS')
        parents=semantic or workflow
        require(not r.get('parent_validation_ref') or bool(workflow),'ANCESTRY_PARENT_MISSING')
        for parent in parents.values():
            require(parent['subject']['project_ref']==r['subject']['project_ref'],'ANCESTRY_PROJECT_MISMATCH')
        depth=max([v['depth'] for v in parents.values()] or [0])+(1 if semantic else 0)
        return {'depth':depth,'parents':list(parents.values()),'meta':bool(semantic)}
    return walk(contract or {},request)
