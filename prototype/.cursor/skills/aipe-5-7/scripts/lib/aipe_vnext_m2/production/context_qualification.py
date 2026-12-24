"""Implementation helpers for the existing provenance/workflow owners.

No independent authority or registry: authoritative locators are owned by the
original WorkingContext, evidence uses its original controlled roots, and only
role_authority issues process-local roles. Persisted assessments are audit facts.
"""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import secrets
import shlex
import sys
from contextvars import ContextVar
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from .role_authority import require, wire, _subject_files, _sign, _HANDOFFS
from .validation_evidence import read_ref, pin, subject, verify_platform

DELEGATION='AIPE_CONTEXT_DELEGATION_FACTS_V1'
ASSESSMENT='AIPE_CONTEXT_ASSESSMENT_FACTS_V1'
RELATION='AIPE_OWNER_ACCEPTED_EXECUTION_CONTEXT_V1'
_PUBLISHER_EMISSION=ContextVar('owner_publisher_emission',default=None)
_ASSESSMENT_EMISSION=ContextVar('owner_context_assessment_emission',default=None)
_CONTEXT_EMISSION=ContextVar('original_context_emission_image',default=None)
_ENROLLMENT_COMMIT=ContextVar('original_context_enrollment_commit',default=None)
PROPOSAL_FIELDS={'schema_version','context_facts','fixed_subject','requested_role',
    'delegation_ref','predecessor_ref','replacement_reason','producer_context',
    'evidence_refs','isolation_ref','owner_revision'}


def _working(owner):
    from .progression import WorkingContext
    require(type(owner) is WorkingContext,'ORIGINAL_WORKING_CONTEXT_OWNER_REQUIRED')
    return owner


def _save(owner,state):
    from .binding_continuity import _require_no_history_frame_effect
    _require_no_history_frame_effect()
    from .progression import _CONTROL_ISSUER
    owner.save(state,_control_issuer=_CONTROL_ISSUER)


def _expiry(value):
    expiry=datetime.fromisoformat(value)
    require(expiry.tzinfo is not None and expiry>datetime.now(timezone.utc),
        'QUALIFICATION_BLOCKED:STALE')
    return expiry


def assess_binding_continuity(proposal):
    """Call each original owner; no supplied accepted flags or restored live Role."""
    from . import binding_continuity as c
    from aipe_vnext_m2.governance.runtime_activation import assess_source_binding_continuity
    from aipe_vnext_m2.product.store import CandidateRepository
    from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
    from aipe_vnext_m2.gates.human_decision import HumanDecisionPort
    from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
    workspace, _ = c.paths(proposal)
    c.preserved(proposal)
    body=c.lineage(proposal)
    require(os.environ.get('CODEX_THREAD_ID') == proposal['publisher_context'],
            'CONTINUITY_UNAUTHORIZED_CONTEXT')
    require(proposal['fixed_subject'] == body['fixed_subject'], 'CONTINUITY_SUBJECT_MISMATCH')
    runtime=assess_source_binding_continuity(proposal)
    repository=CandidateRepository(Path(proposal['repository_root']),PathWritePolicy.create((workspace,),()),read_only=True)
    candidate=repository.assess_candidate_binding_consumption(proposal)
    human=HumanDecisionPort.assess_session_binding_consumption(proposal,repository.read(proposal['candidate_id']))
    formal=FormalProductGateRuntime.assess_formal_binding_consumption(proposal)
    return {'runtime':runtime,'Candidate':candidate,'Human':human,'formal':formal,
            'finding':proposal['finding_ref'],'retry_refs':proposal['retry_refs'],
            'usage_refs':proposal['usage_refs'],'current_source_identity':c.inventory(proposal['new_binding']['skill_root']),
            'authority_granted':False}


def _continuity_control_save(proposal,state):
    """Original WorkingContext control writer; only additive index fields differ."""
    from .binding_continuity import state_path
    from .progression import _save as save
    path=state_path(proposal);before=json.loads(path.read_text())
    for key,value in before.items():
        if key not in {'working_hash','e2_binding_continuities','e2_publisher_reentries'}:
            require(state.get(key)==value,'E2_CONTINUITY_CANONICAL_WRITE_DENIED')
    state={k:v for k,v in state.items() if k!='working_hash'}
    state['working_hash']=canonical_hash(state)
    save(path,state)


def register_binding_continuity(proposal, *, expected_revision):
    """Single winner under the original repository lock; audit relation, not admission."""
    from .validation_evidence import _require_current_authority_scope
    _require_current_authority_scope()
    from .validation_recovery import _require_no_action_scope
    _require_no_action_scope()
    from . import binding_continuity as c
    from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy,ShadowWriter
    with c.exclusive(proposal):
        state=json.loads(c.state_path(proposal).read_text())
        index=state.get('e2_binding_continuities',{'revision':0,'records':{}})
        require(index['revision']==expected_revision==proposal['expected_revision'], 'CONTINUITY_CAS_STALE')
        require(not any(value['new_binding_hash']==proposal['new_binding']['binding_hash']
                        for value in index['records'].values()),'CONTINUITY_DUPLICATE_PUBLICATION')
        assessments=assess_binding_continuity(proposal)
        root=Path(c.historical_delegation(proposal)[0]['source_facts']['domain_roots']['evidence'])/'.binding-continuity'
        relation={'schema_version':c.SCHEMA,'proposal':proposal,'assessments':assessments,
                  'generation':expected_revision+1,'issued_at':datetime.now(timezone.utc).isoformat(),
                  'valid_until':proposal['valid_until'],'authority_granted':False}
        text=wire(relation);path=root/(canonical_hash(relation)+'.continuity')
        require(not path.exists(),'CONTINUITY_DUPLICATE_PUBLICATION')
        # A partial record cannot be consumed until the owner index commit succeeds.
        def final_fence():
            require(assess_binding_continuity(proposal)==assessments,'CONTINUITY_CONFLICT')
            current=json.loads(c.state_path(proposal).read_text())
            require(current.get('e2_binding_continuities',{'revision':0})['revision']==expected_revision,
                    'CONTINUITY_CAS_STALE')
        ShadowWriter(root,PathWritePolicy.create((root,),())).write_text(
            Path(path.name),text,no_replace=True,before_commit=final_fence)
        ref=pin(path)
        state=json.loads(c.state_path(proposal).read_text())
        require(state.get('e2_binding_continuities',{'revision':0})['revision']==expected_revision,
                'CONTINUITY_CAS_STALE')
        state['e2_binding_continuities']={'revision':expected_revision+1,'records':{
            **index['records'],canonical_hash(ref):{'ref':ref,'new_binding_hash':proposal['new_binding']['binding_hash'],
            'generation':expected_revision+1,'active':True}}}
        _continuity_control_save(proposal,state)
        return ref


def verify_binding_continuity(workspace, ref, consumer_scope='facts'):
    from . import binding_continuity as c
    return c._run_historical_read(c.read(ref)['proposal'],_verify_binding_continuity_owner,
                                  workspace,ref,consumer_scope=consumer_scope)


def _verify_binding_continuity_owner(workspace, ref, consumer_scope='facts'):
    """Opt-in bounded fact consumption, always re-reading the original owners."""
    from . import binding_continuity as c
    relation=c.read(ref);proposal=relation['proposal'];root,_=c.paths(proposal)
    require(root==Path(workspace).resolve() and consumer_scope in proposal['consumer_scopes'],
            'CONTINUITY_CONSUMER_SCOPE_INVALID')
    state=json.loads(c.state_path(proposal).read_text())
    index=state.get('e2_binding_continuities',{'revision':0,'records':{}})
    record=index['records'].get(canonical_hash(ref))
    require(record is not None and record['ref']==ref and record['active'] and
            relation['generation']==record['generation']==index['revision'],'CONTINUITY_STALE')
    _expiry(relation['valid_until'])
    require(Path(ref['ref']).resolve().is_relative_to(root/'e2-owned/evidence/.binding-continuity')
            and not Path(ref['ref']).is_symlink(),'CONTINUITY_OWNER_PROOF_INVALID')
    # Receiver contexts are checked by their own AC-02 entry. The historical
    # publisher's current-context check is required only during publication.
    if consumer_scope=='publisher':
        require(os.environ.get('CODEX_THREAD_ID')==proposal['publisher_context'],
                'CONTINUITY_UNAUTHORIZED_CONTEXT')
    from aipe_vnext_m2.governance.runtime_activation import assess_source_binding_continuity
    from aipe_vnext_m2.product.store import CandidateRepository
    from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
    from aipe_vnext_m2.gates.human_decision import HumanDecisionPort
    from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
    c.preserved(proposal);c.lineage(proposal)
    runtime=assess_source_binding_continuity(proposal)
    repository=CandidateRepository(Path(proposal['repository_root']),PathWritePolicy.create((root,),()),read_only=True)
    candidate=repository.assess_candidate_binding_consumption(proposal)
    human=HumanDecisionPort.assess_session_binding_consumption(proposal,repository.read(proposal['candidate_id']))
    formal=FormalProductGateRuntime.assess_formal_binding_consumption(proposal)
    require(relation['assessments']['runtime']==runtime and
            relation['assessments']['Candidate']==candidate and relation['assessments']['Human']==human and
            relation['assessments']['formal']==formal,'CONTINUITY_OWNER_ASSESSMENT_STALE')
    return relation


def _final_historical_read_currentness(proposal, relation_ref, scope, *, actor=None):
    """Final currentness fence after full assessment and the last byte scan."""
    from . import binding_continuity as c
    root,_=c.paths(proposal)
    relation=c.read(relation_ref)
    require(relation['proposal']==proposal and scope in proposal['consumer_scopes'],
            'CONTINUITY_CONSUMER_SCOPE_INVALID')
    state=json.loads(c.state_path(proposal).read_text())
    require(state.get('working_hash')==canonical_hash({k:v for k,v in state.items() if k!='working_hash'}),
            'CONTINUITY_HISTORY_CHANGED')
    index=state.get('e2_binding_continuities',{'revision':0,'records':{}})
    record=index['records'].get(canonical_hash(relation_ref))
    require(record is not None and record['ref']==relation_ref and record['active'] and
            relation['generation']==record['generation']==index['revision'], 'CONTINUITY_STALE')
    require(Path(relation_ref['ref']).resolve().is_relative_to(root/'e2-owned/evidence/.binding-continuity')
            and not Path(relation_ref['ref']).is_symlink(),'CONTINUITY_OWNER_PROOF_INVALID')
    expiries=[proposal['valid_until'],relation['valid_until']]
    if scope=='publisher':
        require(os.environ.get('CODEX_THREAD_ID')==proposal['publisher_context'],
                'CONTINUITY_UNAUTHORIZED_CONTEXT')
    if actor is not None:
        d=actor.descriptor()
        require(getattr(actor._working.runtime,'_e2_live_roles',{}).get(d['domain_roots']['production']) is actor,
                'ORIGINAL_LIVE_ISSUER_ASSOCIATION_REQUIRED')
        require(d['candidate_ref']==proposal['fixed_subject']['candidate_ref'] and
                d['binding_hash']==proposal['new_binding']['binding_hash'] and
                scope==('publisher' if d.get('publisher_admission') else d['role_id']),
                'ROLE_SUBJECT_OR_BINDING_CHANGED')
        admission=d.get('context_admission')
        if admission:
            assessment=c.read(admission['assessment_ref'])
            row=c.read(assessment['delegation_ref']);body=json.loads(row['claim'])
            delegation=state.get('e2_context_delegations',{}).get(canonical_hash(assessment['delegation_ref']))
            require(delegation is not None and delegation['ref']==assessment['delegation_ref'] and
                    delegation['active'] and admission['assessment_ref'] in delegation['assessments'] and
                    assessment['owner_revision']==delegation['revision'] and
                    admission['admission_id'] not in delegation['revoked_admissions'],
                    'QUALIFICATION_BLOCKED:ROLE_REVOKED_OR_SUBSTITUTED')
            expected={'assessment_ref':admission['assessment_ref'],'role_id':d['role_id'],
                      'contract_identity':d['contract_identity'],'authority_scope':d['authority_scope'],
                      'context_id':assessment['context_facts']['context_id']}
            require(delegation['admissions'].get(admission['admission_id'])==expected and
                    assessment['fixed_subject']==body['fixed_subject']==proposal['fixed_subject'] and
                    assessment['requested_role']==body['requested_role']==d['role_id'] and
                    assessment['context_facts']['context_id']==body['context_id'],
                    'QUALIFICATION_BLOCKED:ROLE_REVOKED_OR_SUBSTITUTED')
            _context(assessment['context_facts'],current=True)
            expiries.append(body['expires_at'])
            # Existing assessments derive their validity from the delegation.
            if 'expires_at' in assessment:expiries.append(assessment['expires_at'])
        publisher=d.get('publisher_admission')
        if publisher:
            value=c.read(publisher['assessment_ref'])
            entry=state.get('e2_publisher_reentries',{}).get(canonical_hash(relation_ref))
            require(entry is not None and entry['assessment_ref']==publisher['assessment_ref'] and
                    entry['admission_id']==publisher['admission_id'] and entry['status'] in {'ADMITTED','RESERVED'} and
                    value['relation_ref']==relation_ref and value['generation']==relation['generation'] and
                    value['context_id']==os.environ.get('CODEX_THREAD_ID'),
                    'PUBLISHER_ASSESSMENT_STALE_OR_REPLAYED')
            expiries.append(value['expires_at'])
    # No potentially lengthy filesystem or Native proof work follows this point.
    for expiry in expiries:_expiry(expiry)


def assess_publisher_reentry(owner, relation_ref, *, envelope):
    """AC-01 current publisher request, not the historical delegation's permission."""
    from .validation_evidence import _require_current_authority_scope
    _require_current_authority_scope()
    from .validation_recovery import _require_no_action_scope
    _require_no_action_scope()
    owner=_working(owner)
    relation=verify_binding_continuity(owner.runtime.workspace,relation_ref,'publisher')
    proposal=relation['proposal']
    from .binding_continuity import historical_delegation,exclusive
    from .role_authority import current_scope,_validate_envelope
    require(current_scope() is None and not getattr(owner.runtime,'_e2_live_roles',{}),
            'PUBLISHER_OLD_OR_INHERITED_ROLE')
    body,_=historical_delegation(proposal)
    facts={**body['source_facts'],'binding_hash':proposal['new_binding']['binding_hash']}
    _validate_envelope(envelope,facts)
    require(canonical_hash(envelope)==body['envelope_identity'],'PUBLISHER_ENVELOPE_SCOPE_CHANGED')
    snapshot=owner.execution_snapshot(consumer='IMPLEMENTATION',applicable_artifacts=facts['applicable_artifacts'])
    require(snapshot['decision_context']['status']=='COMPLETE' and
            not snapshot['decision_context']['unresolved_decisions'],'PUBLISHER_CURRENT_AUTHORITY_UNPROVEN')
    from types import SimpleNamespace
    effect_floor(SimpleNamespace(descriptor=lambda:facts,_working=owner))
    with exclusive(proposal):
        verify_binding_continuity(owner.runtime.workspace,relation_ref,'publisher')
        state=owner.load();key=canonical_hash(relation_ref)
        prior=state.get('e2_publisher_reentries',{}).get(key)
        require(prior is None,'PUBLISHER_DUPLICATE_OR_UNRESOLVED')
        assessment={'schema_version':'AIPE_FRESH_PUBLISHER_ASSESSMENT_V1',
            'relation_ref':relation_ref,'context_id':os.environ['CODEX_THREAD_ID'],
            'generation':relation['generation'],'owner_revision':relation['generation'],
            'fixed_subject':proposal['fixed_subject'],'source_facts':facts,
            'issued_at':datetime.now(timezone.utc).isoformat(),'expires_at':relation['valid_until'],
            'nonce':secrets.token_hex(24),'publisher_only':True,'authority_granted':False}
        from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy,ShadowWriter
        root=Path(facts['domain_roots']['evidence'])/'.publisher-assessments'
        name=canonical_hash(assessment)+'.assessment'
        ShadowWriter(root,PathWritePolicy.create((root,),())).write_text(Path(name),wire(assessment),no_replace=True)
        ref=pin(root/name)
        state['e2_publisher_reentries']={**state.get('e2_publisher_reentries',{}),key:{
            'assessment_ref':ref,'admission_id':None,'status':'ASSESSED','publication_ref':None}}
        _continuity_control_save(proposal,state)
        return ref


def verify_publisher_assessment(owner, ref, *, issued=False):
    value=json.loads(read_ref(ref))
    require(value['schema_version']=='AIPE_FRESH_PUBLISHER_ASSESSMENT_V1','PUBLISHER_ASSESSMENT_TYPE_INVALID')
    relation=verify_binding_continuity(owner.runtime.workspace,value['relation_ref'],'publisher')
    record=owner.load().get('e2_publisher_reentries',{}).get(canonical_hash(value['relation_ref']))
    require(record is not None and record['assessment_ref']==ref and
            record['status'] in ({'ADMITTED','RESERVED'} if issued else {'ASSESSED'}) and
            value['generation']==relation['generation'] and value['context_id']==os.environ.get('CODEX_THREAD_ID'),
            'PUBLISHER_ASSESSMENT_STALE_OR_REPLAYED')
    _expiry(value['expires_at'])
    from types import SimpleNamespace
    effect_floor(SimpleNamespace(descriptor=lambda:value['source_facts'],_working=owner))
    return value,record


def publish_fresh_publisher_delegation(role, *, expires_at, publication_controller):
    """One original-owner publication reservation; no retry of an uncertain emission."""
    d=role.descriptor();admission=d.get('publisher_admission')
    require(admission is not None,'FRESH_PUBLISHER_ADMISSION_REQUIRED')
    from .binding_continuity import exclusive,historical_delegation
    assessment,record=verify_publisher_assessment(role._working,admission['assessment_ref'],issued=True)
    relation=verify_binding_continuity(role._working.runtime.workspace,assessment['relation_ref'],'publisher')
    proposal=relation['proposal'];_expiry(expires_at)
    require(datetime.fromisoformat(expires_at)<=datetime.fromisoformat(assessment['expires_at']),
            'PUBLISHER_EXPIRY_EXCEEDS_VALID_WINDOW')
    require(publication_controller==proposal['publisher_controller'],'PUBLISHER_CONTROLLER_SCOPE_CHANGED')
    with exclusive(proposal):
        # Early refusal is not an admission: uncertain/used reservations cannot retry.
        from .binding_continuity import state_path
        current=json.loads(state_path(proposal).read_text())
        require(current.get('working_hash')==canonical_hash({k:v for k,v in current.items() if k!='working_hash'}),
                'CONTINUITY_HISTORY_CHANGED')
        require(current['e2_publisher_reentries'][canonical_hash(assessment['relation_ref'])]['status']=='ADMITTED',
                'PUBLISHER_DUPLICATE_OR_UNRESOLVED')
        role._fresh()
        state=role._working.load();key=canonical_hash(assessment['relation_ref'])
        require(state['e2_publisher_reentries'][key]['status']=='ADMITTED','PUBLISHER_DUPLICATE_OR_UNRESOLVED')
        state['e2_publisher_reentries'][key]['status']='RESERVED';_save(role._working,state)
        body,_=historical_delegation(proposal)
        token=_PUBLISHER_EMISSION.set(role.seal)
        try:
            ref=register_delegation(role,context_id=body['context_id'],requested_role='CORRECTIVE',
                creation_ref=body['creation_ref'],predecessor_ref=body['predecessor_ref'],
                evidence_refs=body['evidence_refs'],replacement_reason='Fresh original-owner publisher reentry; prior expiry immutable',
                expires_at=expires_at,publication_controller=publication_controller)
            receipt=delegation_publication_receipt(role,ref)
        finally:_PUBLISHER_EMISSION.reset(token)
        state=role._working.load();state['e2_publisher_reentries'][key].update(status='COMMITTED',publication_ref=ref)
        _save(role._working,state)
        return ref,receipt


def _platform_creation(proof, context):
    """Actual completed, unforked platform create event, never a receipt label."""
    from .codex_decision import _records
    verify_platform(proof)
    raw,_=_records(Path(proof['path']))
    prefix=raw[:proof['prefix_bytes']]
    records=[json.loads(line) for line in prefix.splitlines()]
    matches=[]
    for row in records:
        item=row.get('payload',{}).get('item',{})
        if not (row.get('type')=='event_msg' and item.get('type')=='McpToolCall'
            and item.get('server')=='codex_app' and item.get('tool')=='create_thread'
            and item.get('status')=='completed'):continue
        result=item.get('result',{})
        if result.get('isError') is not False:continue
        replies=[]
        for block in result.get('content',[]):
            if block.get('type')=='text':
                try:replies.append(json.loads(block['text']))
                except (ValueError,TypeError,KeyError):continue
        if not any(r.get('threadId')==context and r.get('hostId')=='local' for r in replies):continue
        args=item.get('arguments',{});target=args.get('target',{})
        require(target.get('type') in {'project','projectless'} and
            (target.get('type')=='projectless' or target.get('environment')=={'type':'local'})
            and set(args)<={'target','title','prompt','model','thinking'} and
            not any(k in target for k in ('startingState','threadId','fork')),
            'INDEPENDENCE_NOT_PROVEN:CREATION_BOUNDARY')
        matches.append(row['ordinal'])
    require(len(matches)==1,'INDEPENDENCE_NOT_PROVEN:PLATFORM_CREATION_RECEIPT')
    return {'creation_ordinal':matches[0],'actual_origin':'agent_created_thread',
        'creation_source':proof,'scope':'THIS_PRODUCER_REVIEWER_SUBJECT_CHAIN_ONLY'}


def _owner_record(role,ref, *, recognized_artifact=None):
    d=role.descriptor();path=Path(ref['ref'])
    require(not path.is_symlink() and path.resolve().is_relative_to(Path(d['domain_roots']['evidence'])),
        'QUALIFICATION_BLOCKED:EVIDENCE_OUTSIDE_ORIGINAL_OWNER')
    row=json.loads(read_ref(ref))
    issued=hmac.compare_digest(row.get('issuer_seal',''),_sign(wire({k:v for k,v in row.items() if k!='issuer_seal'})))
    if not issued and d.get('context_admission'):
        # AC-01 recognizes exact facts already checked by the previous original
        # publisher; the historical signature is never restored as a capability.
        body,_,_=verify_assessment(role._working,d['context_admission']['assessment_ref'],current=True)
        issued=ref in body['evidence_refs']
    if not issued and d.get('publisher_admission'):
        value,_=verify_publisher_assessment(role._working,d['publisher_admission']['assessment_ref'],issued=True)
        relation=verify_binding_continuity(role._working.runtime.workspace,value['relation_ref'],'publisher')
        from .binding_continuity import historical_delegation
        body,_=historical_delegation(relation['proposal'])
        issued=ref in body['evidence_refs']
    require(issued,'QUALIFICATION_BLOCKED:UNISSUED_OWNER_INPUT')
    require(row['subject_identity']==d['candidate_ref'] and row['scope']==d['authority_scope'],
        'SUBJECT_MISMATCH')
    require(row['artifact_identity'] in {canonical_hash(_subject_files(d['domain_roots']['production'])),recognized_artifact},
        'QUALIFICATION_BLOCKED:PREDECESSOR_ARTIFACT')
    return row


def retry_facts(root):
    """Original attempt files only: no second usage counter and no reservations."""
    from .validation_recovery import attempt_history
    namespace=Path(root)/'.continuity-attempts'
    require(not namespace.is_symlink(),'ATTEMPT_HISTORY_PATH_INVALID')
    if not namespace.exists():return []
    directories=list(namespace.iterdir())
    require(len(directories)<=4096,'ATTEMPT_HISTORY_BOUNDED_INPUT_REQUIRED')
    refs=[]
    for directory in sorted(directories):
        require(directory.is_dir() and not directory.is_symlink(),'ATTEMPT_HISTORY_PATH_INVALID')
        for row in attempt_history(root,directory.name):
            refs.append(row['ref'])
            terminal=Path(row['ref']['ref']).with_suffix('.terminal')
            if terminal.exists():refs.append(pin(terminal))
    return refs


def _publication_controller(facts,controller, *, historical_proposal=None):
    """Fixed invocation registered by the original protected workflow contract."""
    require(isinstance(controller,dict) and set(controller)=={'source_ref','command','cwd'},
        'ORIGINAL_PUBLICATION_CONTROLLER_REQUIRED')
    source=Path(controller['source_ref']['ref']).resolve()
    reader=read_ref
    if historical_proposal is not None:
        from .binding_continuity import historical_source
        reader=lambda ref:historical_source(ref,historical_proposal)
    reader(controller['source_ref'])
    source_allowed=source.is_relative_to(Path(__file__).resolve().parents[4].parents[1])
    if facts.get('binding_continuity_ref') and historical_proposal is None:
        relation=json.loads(read_ref(facts['binding_continuity_ref']));proposal=relation['proposal']
        from .binding_continuity import state_path
        state=json.loads(state_path(proposal).read_text())
        enrolled=state.get('e2_binding_continuities',{}).get('records',{}).get(canonical_hash(facts['binding_continuity_ref']))
        require(enrolled is not None and enrolled['ref']==facts['binding_continuity_ref'],
                'ORIGINAL_PROTECTED_PUBLICATION_CONTRACT_REQUIRED')
        if controller==proposal['publisher_controller']:
            source_allowed=(source==Path(proposal['new_binding']['skill_root'])/
                            'scripts/lib/aipe_vnext_m2/production/publisher_reentry.py')
    require(source_allowed and
        controller['cwd']==str(source.parent) and
        isinstance(controller['command'],list) and len(controller['command'])==3 and
        controller['command'][:2]==['/bin/zsh','-lc'], 'ORIGINAL_PUBLICATION_INVOCATION_REQUIRED')
    invocation=shlex.split(controller['command'][2])
    require(len(invocation)==4 and invocation[:3]==[sys.executable,'-B',str(source)] and
        invocation[3] in {'start-owner','p2-producer','r2-validation','publisher-reentry'},
        'ORIGINAL_PUBLICATION_INVOCATION_REQUIRED')
    registered=[]
    for ref in facts['ownership_contract_refs']:
        contract=json.loads(reader(ref))
        if contract.get('schema_version')=='AIPE_VALIDATION_OWNERSHIP_V1':
            registered.extend(contract.get('context_publication_controllers',[]))
    if facts.get('binding_continuity_ref') and historical_proposal is None:
        # Verify original owner registration, not current permission. Current
        # qualification/Role checks remain at the actual action boundary.
        relation=json.loads(read_ref(facts['binding_continuity_ref']))
        proposal=relation['proposal']
        from .binding_continuity import state_path
        state=json.loads(state_path(proposal).read_text())
        enrolled=state.get('e2_binding_continuities',{}).get('records',{}).get(canonical_hash(facts['binding_continuity_ref']))
        require(enrolled is not None and enrolled['ref']==facts['binding_continuity_ref'],
                'ORIGINAL_PROTECTED_PUBLICATION_CONTRACT_REQUIRED')
        registered.extend([proposal['publisher_controller'],*proposal['receiver_controllers']])
    require(controller in registered,'ORIGINAL_PROTECTED_PUBLICATION_CONTRACT_REQUIRED')
    return controller


def register_delegation(role, *, context_id, requested_role, creation_ref,
        predecessor_ref, evidence_refs, replacement_reason, expires_at, publication_controller=None,
        producer_delegation_ref=None):
    """Called by the original live workflow owner before a process boundary."""
    role._fresh();d=role.descriptor();owner=_working(role._working)
    effect_floor(role)
    require(requested_role in {d['role_id'],*_HANDOFFS[d['role_id']]} and
        requested_role in {'IMPLEMENTATION','CORRECTIVE','VALIDATION','AUDIT'},
        'QUALIFICATION_BLOCKED:OWNER_ROLE_SCOPE')
    require(d['role_id'] in {'IMPLEMENTATION','CORRECTIVE'} if requested_role in
        {'IMPLEMENTATION','CORRECTIVE'} else d['role_id'] in {'VALIDATION','AUDIT'} or
        (producer_delegation_ref is not None and requested_role in _HANDOFFS[d['role_id']]),
        'QUALIFICATION_BLOCKED:PRODUCER_REVIEWER_SEPARATION')
    _expiry(expires_at)
    from .validation_evidence import platform_provenance, verify_execution_provenance
    origin=platform_provenance(role)
    verify_execution_provenance(origin,context_owner=owner)
    _platform_creation(creation_ref,context_id)
    adopted=None;recognized_artifact=None
    if producer_delegation_ref is not None:
        producer_body,producer_record=_delegation(owner,producer_delegation_ref)
        require(producer_body['requested_role'] in {'IMPLEMENTATION','CORRECTIVE'} and
            producer_body['source_facts']['authority_scope']==d['authority_scope'],
            'QUALIFICATION_BLOCKED:PRODUCER_WORKFLOW_LINEAGE')
        adopted=producer_record.get('producer_evidence_ref')
        require(adopted is not None,'QUALIFICATION_BLOCKED:ORIGINAL_PRODUCER_PUBLICATION')
        produced=json.loads(read_ref(adopted));produced_body=json.loads(produced['claim'])
        require(produced['subject_identity']==d['candidate_ref'] and
            produced['scope']==d['authority_scope'] and
            produced['artifact_identity']==subject(role)['artifact_identity'], 'SUBJECT_MISMATCH')
        if produced_body.get('kind')=='CORRECTIVE_LINK':
            require(produced_body['payload']['finding_ref']==predecessor_ref and
                produced_body['payload']['target_subject']==subject(role) and
                produced['corrective_of']==d['corrective_of'],
                'QUALIFICATION_BLOCKED:CORRECTIVE_DESCENDANT')
            original=json.loads(read_ref(predecessor_ref))
            recognized_artifact=original['artifact_identity']
    predecessor=_owner_record(role,predecessor_ref,recognized_artifact=recognized_artifact)
    require(predecessor['issuer']==(d['role_id'] if requested_role in {'IMPLEMENTATION','CORRECTIVE'}
        else 'VALIDATION' if requested_role=='VALIDATION' else d['role_id']),
        'QUALIFICATION_BLOCKED:PREDECESSOR_ROLE')
    require(isinstance(replacement_reason,str) and replacement_reason.strip(),
        'QUALIFICATION_BLOCKED:REPLACEMENT_LINEAGE')
    refs=list(evidence_refs)
    require(predecessor_ref in refs and bool(refs),'QUALIFICATION_BLOCKED:EVIDENCE_PACKAGE')
    for ref in refs:
        if ref!=adopted:_owner_record(role,ref,recognized_artifact=recognized_artifact)
    producer_ref=(d['handoff'] or {}).get('subject_producer_ref')
    if adopted is not None:producer_ref=adopted
    producer_context=origin['thread_id']
    if requested_role in {'VALIDATION','AUDIT'}:
        require(producer_ref is not None,'QUALIFICATION_BLOCKED:PRODUCER_LINEAGE')
        producer=json.loads(read_ref(producer_ref));proof=producer['execution_provenance']
        verify_execution_provenance(proof,context_owner=owner)
        producer_context=proof['thread_id']
        require(context_id!=producer_context,'INDEPENDENCE_NOT_PROVEN:SAME_PRODUCER_CONTEXT')
    facts={key:d[key] for key in ('domain_roots','protected_roots','candidate_ref',
        'authority_scope','subject_files','handoff','corrective_of','binding_hash',
        'applicable_artifacts','ownership_contract_refs','validation_workflow_refs','inherited_obligations')}
    facts['subject_files']=_subject_files(d['domain_roots']['production'])
    if d.get('binding_continuity_ref'):
        facts['binding_continuity_ref']=d['binding_continuity_ref']
    if adopted is not None:
        require(adopted in refs,'QUALIFICATION_BLOCKED:PRODUCER_PACKAGE_REQUIRED')
        facts['handoff']={**(facts['handoff'] or {}),'subject_producer_ref':adopted,
            'source_role':producer_body['requested_role'],'target_role':requested_role,
            'evidence_refs':[adopted],'independence':'NOT_ESTABLISHED_BY_HANDOFF'}
        facts['corrective_of']=[]
    elif requested_role=='AUDIT' and d['role_id']=='VALIDATION':
        facts['handoff']={**(facts['handoff'] or {}),'source_role':'VALIDATION','target_role':'AUDIT',
            'evidence_refs':[predecessor_ref],'independence':'NOT_ESTABLISHED_BY_HANDOFF'}
    body={'schema_version':DELEGATION,'source_facts':facts,'fixed_subject':subject(role),
        'requested_role':requested_role,'context_id':context_id,'creation_ref':creation_ref,
        'predecessor_ref':predecessor_ref,'replacement_reason':replacement_reason,
        'producer_context':producer_context,'source_provenance':origin,
        'evidence_refs':refs,'retry_refs':retry_facts(d['domain_roots']['evidence']),
        'expires_at':expires_at,'source_role':d['role_id'],
        'issued_at':datetime.now(timezone.utc).isoformat(),
        'envelope_identity':canonical_hash(d['execution_envelope']),
        'bootstrap_is_real_Human_approval':False,'publication_id':secrets.token_hex(24),
        'producer_delegation_ref':producer_delegation_ref,
        'publication_controller':publication_controller,
        'owner_source_refs':[pin(Path(__file__).with_name(name)) for name in
            ('context_qualification.py','role_authority.py','progression.py','host_context.py',
             'validation_evidence.py','validation.py','validation_recovery.py','execution_admission.py')]+
            [pin(Path(__file__).parent.parent/'kernel/protected_paths.py')]}
    if d.get('publisher_admission'):
        body['publisher_assessment_ref']=d['publisher_admission']['assessment_ref']
    if not origin['synthetic']:_publication_controller(facts,publication_controller)
    ref=role.emit({'IMPLEMENTATION':'IMPLEMENTATION_EVIDENCE','CORRECTIVE':'CORRECTIVE_EVIDENCE',
        'VALIDATION':'VALIDATION_RESULT','AUDIT':'AUDIT_JUDGEMENT'}[d['role_id']],wire(body),evidence_refs=refs)
    ref={k:ref[k] for k in ('ref','sha256')}
    state=owner.load();delegations=state.get('e2_context_delegations',{})
    key=canonical_hash(ref)
    require(key not in delegations,'QUALIFICATION_HISTORY_CONFLICT')
    state['e2_context_delegations']={**delegations,key:{'ref':ref,'revision':1,
        'active':True,'assessments':[],'admissions':{},'revoked_admissions':[]}}
    _save(owner,state)
    return ref


def _save_enrollment(role,kind,ref=None):
    """One original owner read/delta/save operation under its original writer lock."""
    from .binding_continuity import writer_lock,_require_no_history_frame_effect
    from .role_authority import RoleExecution
    _require_no_history_frame_effect()
    require(type(role) is RoleExecution and kind in {'context','producer'} and
        _ENROLLMENT_COMMIT.get() is None,'ORIGINAL_ENROLLMENT_OWNER_REQUIRED')
    with writer_lock(role._working.runtime):
        previous=pin(role._working.path)
        state=(role._run_emission_read(role._context_emission_facts) if kind=='context' else
            role._run_emission_read(role._producer_publication_facts,ref))
        if state is None:return
        require(pin(role._working.path)==previous,'ORIGINAL_ENROLLMENT_CAS_CHANGED')
        pending={'role':role,'owner':role._working,'kind':kind,'source_ref':ref,
            'previous_ref':previous,'delta_text':wire(state)}
        token=_ENROLLMENT_COMMIT.set(pending)
        try:_save(role._working,state)
        finally:_ENROLLMENT_COMMIT.reset(token)


def _verify_enrollment_source(role,state):
    """A local delta is not authority: reread exact original emission and fresh actor."""
    from .role_authority import RoleExecution
    pending=_ENROLLMENT_COMMIT.get()
    require(type(role) is RoleExecution and pending is not None and pending['role'] is role and
        pending['owner'] is role._working and pending['kind'] in {'context','producer'} and
        wire(state)==pending['delta_text'],
        'ORIGINAL_ENROLLMENT_DELTA_CHANGED')
    require(pin(role._working.path)==pending['previous_ref'],'ORIGINAL_ENROLLMENT_CAS_CHANGED')
    expected=(_context_emission_facts(role) if pending['kind']=='context' else
        _producer_publication_facts(role,pending['source_ref']))
    require(expected is not None and wire(expected)==pending['delta_text'],
        'ORIGINAL_ENROLLMENT_DELTA_CHANGED')


def record_producer_publication(role,ref):
    """Original producer enrollment; the original save stays outside readonly frame."""
    if getattr(role._working.runtime,'binding_continuity_ref',None) is None:
        state=_producer_publication_facts(role,ref)
        if state is not None:_save(role._working,state)
        return
    _save_enrollment(role,'producer',ref)


def _producer_publication_facts(role,ref):
    """Original signed writer enrolls its output as facts, not a transferable seal."""
    d=role.descriptor();require(d['role_id'] in {'IMPLEMENTATION','CORRECTIVE'},'PRODUCER_ROLE_REQUIRED')
    role._fresh();row=_owner_record(role,ref)
    try:claim=json.loads(row['claim'])
    except ValueError:claim={}
    if isinstance(claim,dict) and claim.get('schema_version')==DELEGATION:return
    require(row['issuer']==d['role_id'] and row['artifact_identity']==subject(role)['artifact_identity'],
        'ORIGINAL_PRODUCER_PUBLICATION_REQUIRED')
    assessment=json.loads(read_ref(d['context_admission']['assessment_ref']))
    state=role._working.load();live=state['e2_context_delegations'][canonical_hash(assessment['delegation_ref'])]
    require(d['context_admission']['admission_id'] not in live['revoked_admissions'],
        'QUALIFICATION_BLOCKED:ROLE_REVOKED')
    live['producer_evidence_ref']=ref
    return state


def delegation_publication_receipt(role,ref):
    """Audit receipt of actual original-owner publication; never a capability."""
    role._fresh();row=_owner_record(role,ref);body=json.loads(row['claim'])
    require(body['schema_version']==DELEGATION and body['source_role']==role.descriptor()['role_id'] and
        role._working.load().get('e2_context_delegations',{}).get(canonical_hash(ref),{}).get('ref')==ref,
        'ORIGINAL_DELEGATION_PUBLICATION_REQUIRED')
    return {'kind':'ORIGINAL_OWNER_DELEGATION_PUBLICATION','delegation_ref':ref,
        'publication_id':body['publication_id'],'owner_source_refs':body['owner_source_refs']}


def _verify_publication(body,ref, *, historical_proposal=None):
    """Recognize historical emission through trusted platform execution evidence."""
    from .codex_decision import _records
    proof=body['source_provenance'];raw,records=_records(Path(proof['path']))
    for source in body['owner_source_refs']:
        if historical_proposal is None:read_ref(source)
        else:
            from .binding_continuity import historical_source
            historical_source(source,historical_proposal)
    controller=body['publication_controller']
    if controller:_publication_controller(body['source_facts'],controller,historical_proposal=historical_proposal)
    expected={'kind':'ORIGINAL_OWNER_DELEGATION_PUBLICATION','delegation_ref':ref,
        'publication_id':body['publication_id'],'owner_source_refs':body['owner_source_refs']}
    accepted=0
    for row in records:
        item=row.get('payload',{}).get('item',{})
        if not (row.get('type')=='event_msg' and item.get('type')=='CommandExecution' and
            item.get('status')=='completed' and item.get('exit_code')==0):continue
        command=item.get('command',[])
        if proof['synthetic']:
            if command!=['SYNTHETIC_OWNER_PUBLICATION']:continue
        elif not (controller and command==controller['command'] and
            item.get('cwd') in {controller['cwd'],Path(controller['cwd']).as_uri()}):continue
        # The controlled SDK merges login-shell diagnostics into stdout. Only
        # complete JSON receipt lines from the exact fixed invocation qualify.
        for line in item.get('aggregated_output','').splitlines():
            try:receipt=json.loads(line)
            except (ValueError,TypeError):continue
            if receipt==expected:accepted+=1
    require(accepted==1,'QUALIFICATION_BLOCKED:ORIGINAL_PUBLICATION_NOT_PROVEN')


def _delegation(owner,ref):
    owner=_working(owner);state=owner.load()
    record=state.get('e2_context_delegations',{}).get(canonical_hash(ref))
    require(record is not None and record['ref']==ref,'QUALIFICATION_BLOCKED:UNREGISTERED_OWNER_DELEGATION')
    require(record['active'] is True,'QUALIFICATION_BLOCKED:REVOKED')
    row=json.loads(read_ref(ref));body=json.loads(row['claim'])
    require(body['schema_version']==DELEGATION,'QUALIFICATION_BLOCKED:DELEGATION_TYPE')
    roots=body['source_facts']['domain_roots']
    binding=state.get('e2_role_bindings',{}).get(roots['production'])
    require(binding is not None and binding['roots']==roots and
        binding['candidate_ref']==body['fixed_subject']['candidate_ref'],
        'QUALIFICATION_BLOCKED:ORIGINAL_WORKFLOW_BINDING')
    require(Path(ref['ref']).resolve().is_relative_to(Path(roots['evidence'])) and
        row['subject_identity']==body['fixed_subject']['candidate_ref'] and
        row['scope']==body['source_facts']['authority_scope'] and
        row['issuer']==body['source_role'] and
        canonical_hash({k:v for k,v in row.items() if k not in {'evidence_id','issuer_seal'}})==row['evidence_id'],
        'QUALIFICATION_BLOCKED:OWNER_DELEGATION_INTEGRITY')
    _expiry(body['expires_at'])
    from .validation_evidence import verify_execution_provenance
    verify_execution_provenance(body['source_provenance'],context_owner=owner)
    _verify_publication(body,ref)
    return body,record


def _context(facts, *, current):
    from .host_context import _metadata
    require(isinstance(facts,dict) and type(facts.get('synthetic')) is bool,
        'PLATFORM_CONTEXT_NOT_VERIFIED')
    fresh=_metadata(facts['source']['path'],facts['context_id'],synthetic=facts['synthetic'])
    require({k:v for k,v in fresh.items() if k!='current_execution_binding'}==
        {k:v for k,v in facts.items() if k!='current_execution_binding'},
        'PLATFORM_CONTEXT_NOT_VERIFIED:FACTS_CHANGED')
    if current:require(os.environ.get('CODEX_THREAD_ID')==fresh['context_id'],
        'PLATFORM_CURRENT_EXECUTION_CHANGED')
    return fresh


def _current_inputs(owner,body,record=None):
    from .progression import active_gate
    from .decision_question import unresolved_obligations
    from aipe_vnext_m2.inspection.runtime import inspect_runtime_authority
    facts=body['source_facts'];role_id=body['requested_role']
    snapshot=owner.execution_snapshot(consumer=role_id if role_id in {'IMPLEMENTATION','VALIDATION'}
        else 'IMPLEMENTATION' if role_id=='CORRECTIVE' else 'VALIDATION',
        applicable_artifacts=facts['applicable_artifacts'])
    manifest=snapshot['convention_context']['assembly_source_manifest']
    require(manifest['candidate_ref']==body['fixed_subject']['candidate_ref'] and
        manifest['project_ref']==body['fixed_subject']['project_ref'] and
        manifest['binding_hash']==facts['binding_hash'] and
        _subject_files(facts['domain_roots']['production'])==
        (record.get('producer_subject_files',facts['subject_files']) if record is not None else facts['subject_files']),
        'SUBJECT_MISMATCH')
    require(snapshot['decision_context']['status']=='COMPLETE' and
        not snapshot['decision_context']['unresolved_decisions'] and not active_gate(owner.runtime),
        'QUALIFICATION_BLOCKED:CURRENT_AUTHORITY')
    # Preserve questions without turning persisted role facts into a capability.
    from types import SimpleNamespace
    historical=SimpleNamespace(descriptor=lambda:facts)
    require(not unresolved_obligations(historical,snapshot),'QUALIFICATION_BLOCKED:HUMAN_OBLIGATION')
    inspection=inspect_runtime_authority(workspace_root=owner.runtime.workspace,
        candidate_id=owner.runtime.candidate_id,production_binding=owner.runtime.production_binding,
        expected_candidate_ref=body['fixed_subject']['candidate_ref'],runtime=owner.runtime).to_dict()
    require(inspection['authority_data_integrity']=='COMPLETE','QUALIFICATION_BLOCKED:CURRENT_INSPECTION')
    for ref in [*body['evidence_refs'],*body['retry_refs'],
        *facts['ownership_contract_refs'],*facts['validation_workflow_refs']]:read_ref(ref)
    if body.get('producer_delegation_ref'):
        producer_body,producer_record=_delegation(owner,body['producer_delegation_ref'])
        _current_inputs(owner,producer_body,producer_record)
        require(producer_record.get('producer_evidence_ref')==facts['handoff']['subject_producer_ref'],
            'QUALIFICATION_BLOCKED:PRODUCER_LINEAGE_CHANGED')
    current_retry=retry_facts(facts['domain_roots']['evidence'])
    require(all(ref in current_retry for ref in body['retry_refs']), 'QUALIFICATION_BLOCKED:RETRY_LINEAGE_CHANGED')
    return snapshot


def accept_proposal(owner,proposal):
    """Stage A suitability by the existing owner; this issues no role."""
    from .validation_evidence import _require_current_authority_scope
    _require_current_authority_scope()
    from .validation_recovery import _require_no_action_scope
    _require_no_action_scope()
    owner=_working(owner)
    from .binding_continuity import writer_lock
    with writer_lock(owner.runtime):
        return _accept_proposal_locked(owner,proposal)


def _accept_proposal_locked(owner,proposal):
    require(isinstance(proposal,dict) and set(proposal)==PROPOSAL_FIELDS and
        proposal['schema_version']=='AIPE_CONTEXT_QUALIFICATION_PROPOSAL_V1',
        'QUALIFICATION_BLOCKED:TYPED_PROPOSAL_REQUIRED')
    body,record=_delegation(owner,proposal['delegation_ref'])
    require(proposal['fixed_subject']==body['fixed_subject'],'SUBJECT_MISMATCH')
    require(proposal['requested_role']==body['requested_role'] and
        proposal['owner_revision']==record['revision'] and
        all(proposal[k]==body[k] for k in ('predecessor_ref','replacement_reason',
            'producer_context','evidence_refs')) and proposal['isolation_ref']==body['creation_ref'],
        'QUALIFICATION_BLOCKED:LINEAGE_OR_CURRENT_REVISION')
    facts=_context(proposal['context_facts'],current=True)
    require(facts['context_id']==body['context_id'],'PLATFORM_CONTEXT_NOT_VERIFIED')
    require(facts['actual_origin']=='agent_created_thread','QUALIFICATION_BLOCKED:EXPLICIT_NONUSER_PATH')
    require(facts['synthetic']==body['creation_ref']['synthetic'], 'SYNTHETIC_REAL_EVIDENCE_MIXED')
    isolation=_platform_creation(body['creation_ref'],facts['context_id'])
    from .role_authority import current_scope
    require(current_scope() is None,'INDEPENDENCE_NOT_PROVEN:ACTIVE_INHERITED_ROLE')
    for live in getattr(owner.runtime,'_e2_live_roles',{}).values():
        admission=live.descriptor().get('context_admission')
        require(admission is not None,'INDEPENDENCE_NOT_PROVEN:INHERITED_LIVE_ROLE')
        _,live_assessment,_=verify_assessment(owner,admission['assessment_ref'],current=True)
        require(live_assessment['context_facts']['context_id']==facts['context_id'],
            'INDEPENDENCE_NOT_PROVEN:INHERITED_LIVE_ROLE')
    if body['requested_role'] in {'VALIDATION','AUDIT'}:
        require(facts['context_id']!=body['producer_context'], 'INDEPENDENCE_NOT_PROVEN:SAME_PRODUCER_CONTEXT')
    snapshot=_current_inputs(owner,body,record)
    assessment={'schema_version':ASSESSMENT,'context_facts':facts,
        'delegation_ref':proposal['delegation_ref'],'owner_revision':record['revision'],
        'fixed_subject':body['fixed_subject'],'requested_role':body['requested_role'],
        'isolation':isolation,'assessment_sequence':len(record['assessments'])+1,
        'current_source_identity':snapshot['convention_context']['assembly_generation_digest'],
        'T1':True,'T2':True,'T3':True,'T4':True,'T5':True,
        'disposition':'QUALIFIED','execution_authorization':False,'Human_approval':False}
    from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter
    root=Path(body['source_facts']['domain_roots']['evidence'])/'.context-assessments'
    text=wire(assessment);path=root/(canonical_hash(assessment)+'.assessment')
    require(not path.exists() or path.read_text()==text,'QUALIFICATION_HISTORY_CONFLICT')
    marker={'path':str(path),'sha256':hashlib.sha256(text.encode()).hexdigest(),
            'delegation_ref':proposal['delegation_ref'],'assessment':assessment,
            'new_directories':[] if root.exists() else [str(root)]}
    token=_ASSESSMENT_EMISSION.set(marker)
    try:
        def final_fence():
            fresh_body,fresh_record=_delegation(owner,proposal['delegation_ref'])
            require(fresh_body==body and fresh_record==record,
                    'QUALIFICATION_BLOCKED:DELEGATION_CHANGED_DURING_ASSESSMENT')
            require(_context(proposal['context_facts'],current=True)==facts,
                    'QUALIFICATION_BLOCKED:CONTEXT_CHANGED_DURING_ASSESSMENT')
            require(_current_inputs(owner,body,record)==snapshot,
                    'QUALIFICATION_BLOCKED:SOURCE_CHANGED_DURING_ASSESSMENT')
            current=owner.load()['e2_context_delegations'][canonical_hash(proposal['delegation_ref'])]
            require(current==record,'QUALIFICATION_BLOCKED:OWNER_CHANGED_DURING_ASSESSMENT')
        if not path.exists():
            ShadowWriter(root,PathWritePolicy.create((root,),())).write_text(
                Path(path.name),text,no_replace=True,before_commit=final_fence)
        ref=pin(path)
        state=owner.load();live=state['e2_context_delegations'][canonical_hash(proposal['delegation_ref'])]
        require(live==record,'QUALIFICATION_BLOCKED:OWNER_CHANGED_DURING_ASSESSMENT')
        live['assessments']=[*live['assessments'],ref];_save(owner,state)
        return ref
    finally:_ASSESSMENT_EMISSION.reset(token)


def verify_assessment(owner,ref, *, current=False):
    from .validation_evidence import _require_current_authority_scope
    _require_current_authority_scope()
    assessment=json.loads(read_ref(ref))
    require(assessment['schema_version']==ASSESSMENT,'QUALIFICATION_BLOCKED:ASSESSMENT_TYPE')
    body,record=_delegation(owner,assessment['delegation_ref'])
    require(ref in record['assessments'] and assessment['owner_revision']==record['revision'],
        'QUALIFICATION_BLOCKED:UNREGISTERED_OR_STALE_ASSESSMENT')
    require(assessment['fixed_subject']==body['fixed_subject'] and
        assessment['requested_role']==body['requested_role'],'SUBJECT_MISMATCH')
    _context(assessment['context_facts'],current=current)
    require(assessment['context_facts']['context_id']==body['context_id'],
        'PLATFORM_CONTEXT_NOT_VERIFIED')
    _platform_creation(body['creation_ref'],body['context_id'])
    _current_inputs(owner,body,record)
    return body,assessment,record


def execution_relation(role):
    d=role.descriptor();admission=d['context_admission']
    body,assessment,record=verify_assessment(role._working,admission['assessment_ref'],current=True)
    require(admission['admission_id'] not in record['revoked_admissions'] and
        d['role_id']==body['requested_role'],'QUALIFICATION_BLOCKED:ROLE_REVOKED_OR_SUBSTITUTED')
    from .codex_decision import _records
    f=assessment['context_facts'];raw,_=_records(Path(f['source']['path']))
    return {'source':RELATION,'thread_id':f['context_id'],'actual_origin':f['actual_origin'],
        'path':f['source']['path'],'prefix_bytes':len(raw),'prefix_sha256':hashlib.sha256(raw).hexdigest(),
        'synthetic':f['synthetic'],'assessment_ref':admission['assessment_ref'],
        'admission_id':admission['admission_id'],'requested_role':d['role_id']}


def _register_issued_admission(role):
    from .role_authority import RoleExecution
    require(type(role) is RoleExecution,'ORIGINAL_ISSUED_ROLE_REQUIRED')
    d=role.descriptor();owner=role._working;admission=d['context_admission']
    require(getattr(owner.runtime,'_e2_live_roles',{}).get(d['domain_roots']['production']) is role,
        'ORIGINAL_LIVE_ISSUER_ASSOCIATION_REQUIRED')
    body,assessment,record=verify_assessment(owner,admission['assessment_ref'],current=True)
    state=owner.load();live=state['e2_context_delegations'][canonical_hash(assessment['delegation_ref'])]
    expected={'assessment_ref':admission['assessment_ref'],'role_id':d['role_id'],
        'contract_identity':d['contract_identity'],'authority_scope':d['authority_scope'],
        'context_id':assessment['context_facts']['context_id']}
    require(d['role_id']==body['requested_role'],'QUALIFICATION_BLOCKED:ISSUED_ROLE_SUBSTITUTED')
    require(admission['admission_id'] not in live['admissions'] or
        live['admissions'][admission['admission_id']]==expected,'ADMISSION_ID_REUSE')
    live['admissions']={**live['admissions'],admission['admission_id']:expected}
    _save(owner,state)


def _verify_relation_facts(value,owner):
    from .validation_evidence import _require_current_authority_scope
    _require_current_authority_scope()
    require(value.get('source')==RELATION,'QUALIFICATION_BLOCKED:TYPED_RELATION_REQUIRED')
    body,assessment,record=verify_assessment(owner,value['assessment_ref'])
    f=assessment['context_facts']
    require(value['thread_id']==f['context_id'] and value['actual_origin']==f['actual_origin'] and
        value['synthetic']==f['synthetic'] and value['path']==f['source']['path'] and
        value['requested_role']==body['requested_role'] and
        value['admission_id'] not in record['revoked_admissions'] and
        record['admissions'].get(value['admission_id'],{}).get('assessment_ref')==value['assessment_ref'] and
        record['admissions'][value['admission_id']]['role_id']==value['requested_role'] and
        record['admissions'][value['admission_id']]['context_id']==value['thread_id'],
        'QUALIFICATION_BLOCKED:EXECUTION_RELATION_MISMATCH')
    from .codex_decision import _records
    raw,_=_records(Path(value['path']));size=value['prefix_bytes']
    require(type(size) is int and size>=f['source']['prefix_bytes'] and len(raw)>=size and
        hashlib.sha256(raw[:size]).hexdigest()==value['prefix_sha256'],
        'PLATFORM_PREFIX_CHANGED')
    return body,assessment,record


def verify_relation(value,owner):
    _verify_relation_facts(value,owner)
    return value


def verify_evidence_relation(value,owner, *, producer,scope,evidence_subject):
    """Audit provenance identifies the actual originally admitted producer."""
    body,assessment,record=_verify_relation_facts(value,owner)
    from .binding_continuity import _fixed_emission_read_owner
    if not _fixed_emission_read_owner(owner):
        # General provenance readers still observe current owner facts after
        # reading the Native prefix; only the fully fenced composition reuses.
        body,assessment,record=verify_assessment(owner,value['assessment_ref'])
        require(value['admission_id'] not in record['revoked_admissions'] and
                record['admissions'].get(value['admission_id'],{}).get('assessment_ref')==value['assessment_ref'],
                'QUALIFICATION_BLOCKED:EXECUTION_RELATION_MISMATCH')
    issued=record['admissions'][value['admission_id']]
    require(value['requested_role']==producer and issued['role_id']==producer and
        issued['authority_scope']==scope,'EVIDENCE_CONTEXT_PRODUCER_MISMATCH')
    require(all(evidence_subject[key]==body['fixed_subject'][key] for key in
        ('project_ref','candidate_ref')),'EVIDENCE_CONTEXT_SUBJECT_MISMATCH')
    artifacts={body['fixed_subject']['artifact_identity']}
    if producer in {'IMPLEMENTATION','CORRECTIVE'}:
        artifacts.update(record.get('producer_artifact_history',[]))
        artifacts.add(canonical_hash(record.get('producer_subject_files',body['source_facts']['subject_files'])))
    require(evidence_subject['artifact_identity'] in artifacts,'EVIDENCE_CONTEXT_ARTIFACT_MISMATCH')
    return value


def _record_context_emission(role):
    """Original emitter; readonly facts precede the unchanged owner save."""
    if getattr(role._working.runtime,'binding_continuity_ref',None) is None:
        state=_context_emission_facts(role)
        _save(role._working,state)
        return
    _save_enrollment(role,'context')


def _context_emission_facts(role):
    """Original emitter enrolls its successful fixed image, not a caller ref."""
    from .role_authority import RoleExecution,_sign,wire
    import hmac
    pending=_CONTEXT_EMISSION.get()
    require(type(role) is RoleExecution and pending is not None and pending['role'] is role,
            'ORIGINAL_EMISSION_OWNER_REQUIRED')
    d=role.descriptor();admission=d['context_admission'];working=role._working
    require(getattr(working.runtime,'_e2_live_roles',{}).get(d['domain_roots']['production']) is role,
            'ORIGINAL_LIVE_ISSUER_ASSOCIATION_REQUIRED')
    role._fresh()
    row=json.loads(read_ref(pending['ref']))
    require(row==pending['row'] and hmac.compare_digest(row['issuer_seal'],
            _sign(wire({k:v for k,v in row.items() if k!='issuer_seal'}))),
            'ORIGINAL_EMISSION_IMAGE_CHANGED')
    body,assessment,record=verify_assessment(working,admission['assessment_ref'],current=True)
    relation=verify_binding_continuity(working.runtime.workspace,d['binding_continuity_ref'],d['role_id'])
    state=working.load();entry=state['e2_context_delegations'][canonical_hash(assessment['delegation_ref'])]
    facts={'schema_version':'AIPE_ORIGINAL_CONTEXT_EMISSION_FACT_V1','ref':pending['ref'],
        'delegation_ref':assessment['delegation_ref'],'owner_revision':record['revision'],
        'assessment_ref':admission['assessment_ref'],'assessment_sequence':assessment['assessment_sequence'],
        'admission_id':admission['admission_id'],'role_id':d['role_id'],'context_id':body['context_id'],
        'contract_identity':d['contract_identity'],'authority_scope':d['authority_scope'],
        'binding_continuity_ref':d['binding_continuity_ref'],'generation':relation['generation'],
        'binding_hash':d['binding_hash'],'evidence_id':row['evidence_id'],
        'artifact_identity':row['artifact_identity'],'input_refs':row['evidence_refs'],
        'ordinal':len(entry.get('emissions',{}))+1,'emitted_at':datetime.now(timezone.utc).isoformat()}
    pending_commit=_ENROLLMENT_COMMIT.get()
    if pending_commit is not None:
        require(pending_commit['role'] is role and pending_commit['owner'] is working and
            pending_commit['kind']=='context','ORIGINAL_ENROLLMENT_OWNER_REQUIRED')
        fixed=json.loads(pending_commit['delta_text'])['e2_context_delegations'][canonical_hash(assessment['delegation_ref'])]['emissions'][canonical_hash(pending['ref'])]
        emitted=datetime.fromisoformat(fixed['emitted_at'])
        require(emitted.tzinfo is not None and emitted<=datetime.now(timezone.utc),
            'ORIGINAL_ENROLLMENT_TIME_INVALID')
        facts['emitted_at']=fixed['emitted_at']
    enrolled=entry.setdefault('emissions',{})
    require(canonical_hash(pending['ref']) not in enrolled,'DUPLICATE_CONTEXT_EMISSION')
    enrolled[canonical_hash(pending['ref'])]=facts
    return state


def _registered_emission_fact(proposal, ref):
    """Immutable original emission facts only; no expiry/admission authority."""
    from . import binding_continuity as c
    workspace,_=c.paths(proposal,_historical=True)
    state=json.loads((workspace/'human-decisions/working.json').read_text())
    require(state.get('working_hash')==canonical_hash({k:v for k,v in state.items() if k!='working_hash'}),
            'CONTINUITY_HISTORY_CHANGED')
    matches=[(entry,fact) for entry in state.get('e2_context_delegations',{}).values()
             for fact in entry.get('emissions',{}).values() if fact['ref']==ref]
    require(len(matches)==1,'UNREGISTERED_CONTEXT_EMISSION')
    entry,fact=matches[0];row=json.loads(read_ref(ref));claim=json.loads(row['claim']) if row['claim'].startswith('{') else None
    assessment=json.loads(read_ref(fact['assessment_ref']));body=json.loads(json.loads(read_ref(entry['ref']))['claim'])
    admission=entry['admissions'].get(fact['admission_id'])
    index=state['e2_binding_continuities'];enrolled=index['records'].get(canonical_hash(fact['binding_continuity_ref']))
    relation=c.read(fact['binding_continuity_ref'])
    require(fact['schema_version']=='AIPE_ORIGINAL_CONTEXT_EMISSION_FACT_V1' and
            fact['delegation_ref']==entry['ref'] and 0<fact['owner_revision']<=entry['revision'] and
            fact['assessment_ref'] in entry['assessments'] and admission is not None and
            admission['assessment_ref']==fact['assessment_ref'] and
            admission['contract_identity']==fact['contract_identity'] and
            admission['role_id']==fact['role_id']==row['issuer']==body['requested_role'] and
            admission['context_id']==fact['context_id']==body['context_id'] and
            admission['authority_scope']==fact['authority_scope']==row['scope'] and
            assessment['assessment_sequence']==fact['assessment_sequence'] and
            assessment['delegation_ref']==entry['ref'] and assessment['owner_revision']==fact['owner_revision'] and
            enrolled is not None and enrolled['ref']==fact['binding_continuity_ref'] and
            relation['proposal']==proposal and relation['generation']==fact['generation']==enrolled['generation'] and
            body['fixed_subject']==proposal['fixed_subject'] and
            body['source_facts']['binding_continuity_ref']==fact['binding_continuity_ref'] and
            fact['binding_hash']==proposal['new_binding']['binding_hash'] and
            row['subject_identity']==proposal['fixed_subject']['candidate_ref'] and
            row['artifact_identity']==fact['artifact_identity']==proposal['fixed_subject']['artifact_identity'] and
            row['evidence_id']==fact['evidence_id']==canonical_hash({k:v for k,v in row.items()
                if k not in {'evidence_id','issuer_seal'}}) and
            row['evidence_refs']==fact['input_refs'] and
            Path(ref['ref'])==workspace/'e2-owned/evidence'/fact['role_id']/(row['evidence_id']+'.json'),
            'REGISTERED_EMISSION_FACT_INVALID')
    require(datetime.fromisoformat(fact['emitted_at']).tzinfo is not None and
            datetime.fromisoformat(body['issued_at']).tzinfo is not None and
            datetime.fromisoformat(body['issued_at'])<=datetime.fromisoformat(fact['emitted_at']) and
            datetime.fromisoformat(fact['emitted_at'])<=min(datetime.fromisoformat(body['expires_at']),
                datetime.fromisoformat(relation['valid_until'])),
            'REGISTERED_EMISSION_WINDOW_INVALID')
    _context(assessment['context_facts'],current=False)
    _platform_creation(body['creation_ref'],body['context_id'])
    proof=claim['provenance'] if isinstance(claim,dict) and claim.get('schema_version')=='AIPE_VALIDATION_EVIDENCE_V1' else row.get('execution_provenance')
    require(isinstance(proof,dict) and proof.get('source')==RELATION and
            proof['assessment_ref']==fact['assessment_ref'] and proof['admission_id']==fact['admission_id'] and
            proof['requested_role']==fact['role_id'] and proof['thread_id']==fact['context_id'] and
            all(proof[key]==assessment['context_facts'][source] for key,source in
                [('actual_origin','actual_origin'),('synthetic','synthetic')]) and
            proof['path']==assessment['context_facts']['source']['path'],
            'REGISTERED_EMISSION_PROVENANCE_INVALID')
    from .codex_decision import _records
    raw,_=_records(Path(proof['path']));size=proof['prefix_bytes']
    require(type(size) is int and size>=assessment['context_facts']['source']['prefix_bytes'] and
            len(raw)>=size and hashlib.sha256(raw[:size]).hexdigest()==proof['prefix_sha256'],
            'PLATFORM_PREFIX_CHANGED')
    for source in fact['input_refs']:read_ref(source)
    return row,proof


def revoke_delegation(role,ref):
    role._fresh();body,record=_delegation(role._working,ref)
    d=role.descriptor()
    require(d['authority_scope']==body['source_facts']['authority_scope'] and
        d['role_id']==body['source_role'],'QUALIFICATION_BLOCKED:REVOCATION_OWNER')
    from .validation_evidence import platform_provenance
    require(platform_provenance(role)['thread_id']==body['source_provenance']['thread_id'],
        'QUALIFICATION_BLOCKED:REVOCATION_CONTEXT')
    state=role._working.load();record=state['e2_context_delegations'][canonical_hash(ref)]
    record.update(active=False,revision=record['revision']+1);_save(role._working,state)


def revoke_admission(role):
    d=role.descriptor();role._fresh()
    admission=d.get('context_admission');require(admission is not None,'CONTEXT_ADMISSION_REQUIRED')
    body,assessment,record=verify_assessment(role._working,admission['assessment_ref'],current=True)
    state=role._working.load();live=state['e2_context_delegations'][canonical_hash(assessment['delegation_ref'])]
    live['revoked_admissions']=[*live['revoked_admissions'],admission['admission_id']]
    _save(role._working,state)


def acknowledge_producer_write(role, relative_path, before):
    """Only the original classified writer may acknowledge its exact local delta."""
    from .role_authority import _SUBJECT_WRITE, _ACTIVE
    require(_SUBJECT_WRITE.get()==role.seal,'CLASSIFIED_PRODUCER_WRITER_REQUIRED')
    token=_ACTIVE.set(None)
    try:return _acknowledge_producer_write(role,relative_path,before)
    finally:_ACTIVE.reset(token)


def _acknowledge_producer_write(role, relative_path, before):
    d=role.descriptor();admission=d['context_admission']
    assessment=json.loads(read_ref(admission['assessment_ref']))
    body,record=_delegation(role._working,assessment['delegation_ref'])
    require(d['role_id'] in {'IMPLEMENTATION','CORRECTIVE'} and
        d['role_id']==body['requested_role'] and admission['admission_id'] not in record['revoked_admissions'],
        'QUALIFICATION_BLOCKED:PRODUCER_ROLE')
    require(before==record.get('producer_subject_files',body['source_facts']['subject_files']),
        'SUBJECT_MISMATCH')
    after=_subject_files(d['domain_roots']['production']);name=Path(relative_path).as_posix()
    require({k:v for k,v in before.items() if k!=name}=={k:v for k,v in after.items() if k!=name},
        'UNEXPECTED_PRODUCER_EFFECT')
    state=role._working.load();live=state['e2_context_delegations'][canonical_hash(assessment['delegation_ref'])]
    require(live==record,'QUALIFICATION_BLOCKED:OWNER_CHANGED_DURING_WRITE')
    artifact=canonical_hash(after);history=live.get('producer_artifact_history',[])
    live['producer_artifact_history']=history if artifact in history else [*history,artifact]
    live['producer_subject_files']=after;_save(role._working,state)


def effect_floor(role, *, allow_own_reservation=None):
    """Sticky attempt/effect facts before dependent effects; qualification is read-only."""
    from .validation_evidence import stable_records,read_record
    from .validation_recovery import attempt_history,require_legacy_sequence
    root=role.descriptor()['domain_roots']['evidence']
    records,invalid,_=stable_records(root,context_owner=role._working)
    require(not invalid,'E2_INVALID_EVIDENCE')
    legacy={}
    for row in records:
        if row['kind']!='VALIDATION_RESULT':continue
        p=row['payload'];attempt=p.get('attempt',{})
        require(attempt.get('environment',{}).get('external_effect')!='UNKNOWN' and
            p.get('action_completion',{}).get('effect')!='UNKNOWN' and
            (p.get('observation') or {}).get('action_result',{}).get('effect')!='UNKNOWN',
            'E2_UNKNOWN_EXTERNAL_EFFECT')
        if not attempt.get('reservation_ref'):
            legacy.setdefault(attempt.get('operation_identity'),[]).append(p)
    for payloads in legacy.values():
        payloads.sort(key=lambda p:p.get('attempt',{}).get('attempt_number',0))
        require_legacy_sequence(payloads)
    refs=retry_facts(root)
    for ref in refs:
        if not ref['ref'].endswith('.attempt'):continue
        if ref==allow_own_reservation:continue
        terminal=Path(ref['ref']).with_suffix('.terminal')
        require(terminal.is_file(),'E2_RESERVED_ACTION_UNRESOLVED')
        value=json.loads(read_ref(pin(terminal)))
        require(value['reservation_ref']==ref,'ATTEMPT_TERMINAL_BINDING_INVALID')
        result=read_record(value['result_ref'],context_owner=role._working)
        require(result['payload']['attempt'].get('reservation_ref')==ref and
            result['payload'].get('action_completion',{}).get('effect') in {'NONE','RESOLVED'},
            'E2_UNKNOWN_EXTERNAL_EFFECT')
    return refs
