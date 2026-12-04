"""Role-scoped validation entry over existing Inspection, Host and evidence owners."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Callable, Optional

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.inspection.runtime import inspect_runtime_authority
from .role_authority import AuthorityRejected, require, _subject_files
from .validation_semantics import FAILURES, AUDIT_OUTCOME_PRIORITY, classify_observation, derived, outcome
from .validation_evidence import (aggregate, emit_record, pin, platform_provenance,
                                  read_ref, subject, producer_provenance)

PROVIDERS = {'DETERMINISTIC_TESTS', 'SAME_MODEL_VALIDATION', 'INDEPENDENT_REVIEW_REFERENCE', 'HUMAN_VALIDATION_REFERENCE'}


@dataclass(frozen=True)
class ValidatorProvider:
    provider_id: str
    provider_type: str
    executor: Optional[Callable] = None
    capabilities: tuple = ('structured_observation',)
    source_ref: Optional[dict] = None

    def descriptor(self, provenance, producer_context, producer=None, producer_ref=None):
        require(self.provider_type in PROVIDERS and bool(self.provider_id), 'VALIDATOR_PROVIDER_REQUIRED')
        level = ('NOT_ESTABLISHED' if producer is None else
                 'DETERMINISTIC' if self.provider_type == 'DETERMINISTIC_TESTS' else
                 'INDEPENDENT_CONTEXT' if self.provider_type == 'SAME_MODEL_VALIDATION'
                 and provenance.get('thread_id') != producer['thread_id'] else 'SAME_CONTEXT')
        return {'provider_id':self.provider_id,'provider_type':self.provider_type,
            'independence_level':level,'context_id':provenance.get('thread_id'),
            'subject_producer_context':producer_context,'producer_context_authority':'DIAGNOSTIC_ONLY',
            'producer_provenance':producer,'producer_provenance_ref':producer_ref,'can_modify_subject':False,
            'mutability':'READ_ONLY_SUBJECT','final_authority':False,'source_ref':self.source_ref}

    def consume(self, *, expected_subject):
        require(self.provider_type in {'INDEPENDENT_REVIEW_REFERENCE','HUMAN_VALIDATION_REFERENCE'}, 'REFERENCE_PROVIDER_REQUIRED')
        require(self.provider_type != 'HUMAN_VALIDATION_REFERENCE' or self.source_ref is None,
                'HUMAN_VALIDATION_REFERENCE_REQUIRES_HUMAN_OWNER_ADAPTER')
        return aggregate([self.source_ref] if self.source_ref else [], expected_subject=expected_subject,
                         require_independent=True)


def request(role, *, claim_id, contract_ref, finding_id, severity, producer_context,
            required_capabilities=('structured_observation',), domain='VALIDATION',
            validation_kind='ORIGINAL', parent_validation_ref=None, retry_authorization_id=None, replaces_invalid_refs=()):
    require(role.descriptor()['role_id'] == 'VALIDATION', 'VALIDATION_ROLE_REQUIRED')
    require(all(isinstance(v,str) and v.strip() for v in (claim_id,finding_id,producer_context)), 'VALIDATION_REQUEST_IDENTITY_REQUIRED')
    require(severity in {'P1','P2','P3'}, 'EXISTING_SEVERITY_REQUIRED')
    require(domain in {'VALIDATION','QUALIFICATION'}, 'VALIDATION_DOMAIN_REQUIRED')
    role._fresh()
    from .revalidation_scope import scope_for_role
    revalidation_scope=scope_for_role(role)
    runtime = role._working.runtime
    return derived({'schema_version':'AIPE_VALIDATION_REQUEST_V1','claim_id':claim_id,
        'subject':subject(role),'contract_ref':contract_ref,'finding_id':finding_id,'severity':severity,
        'producer_context':producer_context,
        'producer_provenance_ref':(role.descriptor()['handoff'] or {}).get('subject_producer_ref'),'required_capabilities':list(required_capabilities),
        'domain':domain,'revalidation_scope':revalidation_scope,
        'validation_kind':validation_kind,'parent_validation_ref':parent_validation_ref,
        'retry_authorization_id':retry_authorization_id,'replaces_invalid_refs':list(replaces_invalid_refs),'expected_binding':runtime.production_binding.descriptor(),
        'requested_by_role':'VALIDATION'})


def preconditions(role, request_value, provider, *, audit_mode=False):
    """Before any executor call. Missing live sources are never inferred by Inspection."""
    d=role.descriptor();runtime=role._working.runtime;checks=[];inspected={};provenance={};contract=None
    def check(name, ready, source, diagnostic, status='NOT_READY'):
        checks.append({'check':name,'status':'READY' if ready else status,'source':source,
            'required':True,'blocking':not ready,'diagnostic':'' if ready else diagnostic})
    try:
        inspected=inspect_runtime_authority(workspace_root=runtime.workspace,candidate_id=runtime.candidate_id,
            production_binding=runtime.production_binding,expected_candidate_ref=request_value['subject']['candidate_ref'],runtime=runtime).to_dict()
    except Exception as exc:
        inspected={'checks':{},'diagnostics':[{'diagnostic':type(exc).__name__}]}
    observed=inspected.get('checks',{})
    check('authority_integrity',inspected.get('authority_data_integrity')=='COMPLETE','RuntimeAuthorityInspection','AUTHORITY_NOT_COMPLETE','INVALID')
    check('project_identity',d['authority_scope']['project_ref']==request_value['subject']['project_ref']
          and canonical_hash(str(runtime.workspace.resolve()))==request_value['subject']['project_ref'].get('workspace_identity'),
          'WorkingContext.project_ref','PROJECT_MISMATCH','INVALID')
    check('candidate_identity',observed.get('candidate')=='COMPLETE' and d['candidate_ref']==request_value['subject']['candidate_ref'],
          'RuntimeAuthorityInspection.candidate','CANDIDATE_MISMATCH','INVALID')
    check('production_binding',observed.get('binding')=='COMPLETE' and runtime.production_binding.descriptor()==request_value['expected_binding'],
          'RuntimeAuthorityInspection.binding','BINDING_MISMATCH','INVALID')
    check('runtime_identity',observed.get('runtime_observation')=='COMPLETE','RuntimeAuthorityInspection.runtime_observation','RUNTIME_IDENTITY_INVALID','INVALID')
    check('loaded_skill_identity',Path(runtime.production_binding.skill_root).resolve()==Path(__file__).resolve().parents[4],
          'RuntimeAuthorityInspection.validated_binding + loaded module path','LOADED_SKILL_MISMATCH','INVALID')
    try:
        provenance=platform_provenance(role)
        check('thread_task_provenance',True,'CodexHumanDecisionAdapter._read','')
        check('platform_provenance',True,'CodexHumanDecisionAdapter._read','')
    except Exception as exc:
        check('thread_task_provenance',False,'CodexHumanDecisionAdapter._read',type(exc).__name__,'INVALID')
        check('platform_provenance',False,'CodexHumanDecisionAdapter._read','PLATFORM_NOT_VERIFIED','INVALID')
    check('host_capability',callable(provider.executor) and provider.provider_type in {'DETERMINISTIC_TESTS','SAME_MODEL_VALIDATION'}
          and set(request_value['required_capabilities'])<=set(provider.capabilities),
          'Bound ValidatorProvider adapter','UNVERIFIABLE_IN_CURRENT_ENVIRONMENT','UNSUPPORTED')
    evidence_root=Path(d['domain_roots']['evidence']);parent=evidence_root
    while not parent.exists():parent=parent.parent
    check('evidence_store_readiness',parent.is_dir() and os.access(parent,os.W_OK),
          'Existing Role evidence root','EVIDENCE_ROOT_NOT_WRITABLE')
    try:
        fresh=role._fresh()
        from .decision_question import unresolved_obligations
        check('human_obligations',not unresolved_obligations(role,fresh),
            'Signed Role handoff + current Durable Decision','UNRESOLVED_MUST_ASK_HUMAN','BLOCKED')
        check('relevant_authority_readiness',fresh['decision_context']['status']=='COMPLETE'
            and subject(role)==request_value['subject'],'WorkingContext + Role subject','SUBJECT_OR_AUTHORITY_CHANGED','INVALID')
    except Exception as exc:
        check('relevant_authority_readiness',False,'WorkingContext + Role subject',type(exc).__name__,'INVALID')
    if not audit_mode:
        try:
            anchor=(d['handoff'] or {}).get('subject_producer_ref')
            require(anchor is not None and request_value.get('producer_provenance_ref')==anchor,
                    'PRODUCER_HANDOFF_BINDING_INVALID')
            producer_provenance(anchor,request_value['subject'])
            check('producer_provenance',True,'Verified Role handoff + producer execution evidence','')
        except (AuthorityRejected,OSError,ValueError,KeyError,TypeError) as exc:
            check('producer_provenance',False,'Verified Role handoff + producer execution evidence',str(exc),'INVALID')
        try:
            contract=json.loads(read_ref(request_value['contract_ref']))
            require(contract['subject']==request_value['subject'] and contract['claim_id']==request_value['claim_id']
                and contract['authority_kind'] in {'APPROVED_REQUIREMENT','VERSIONED_CONTRACT'}
                and 'expected' in contract, 'EXPECTED_CONTRACT_BINDING_INVALID')
            for ref in contract['source_refs']:read_ref(ref)
            require(bool(contract['source_refs']), 'EXPECTED_CONTRACT_SOURCE_REQUIRED')
            check('expected_contract',True,'Pinned versioned/approved contract and source refs','')
        except Exception as exc:
            check('expected_contract',False,'Pinned versioned/approved contract',str(exc),'INVALID')
    ready=all(not c['blocking'] for c in checks)
    result=derived({'schema_version':'AIPE_VALIDATION_PRECONDITION_RESULT_V1','status':'READY' if ready else 'NOT_READY',
        'checks':checks,'inspection':inspected,'provenance':provenance,'validation_started':False})
    return result,contract


def execute(role, request_value, provider):
    import fcntl
    from .validation_recovery import _require_no_action_scope
    _require_no_action_scope()
    from .role_authority import current_scope
    require(current_scope() is None,'NESTED_VALIDATION_DENIED')
    require(role.descriptor()['role_id']=='VALIDATION','VALIDATION_ROLE_REQUIRED')
    root=Path(role.descriptor()['domain_roots']['evidence']);root.mkdir(parents=True,exist_ok=True)
    from .binding_continuity import writer_lock
    from .validation_recovery import _action_window
    with writer_lock(role._working.runtime):
        with (root/'.validation.lock').open('a') as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
            if role.descriptor().get('context_admission') and role.descriptor().get('binding_continuity_ref'):
                with _action_window(role,request_value.to_dict()):
                    return _execute_locked(role,request_value,provider)
            return _execute_locked(role,request_value,provider)


def _execute_locked(role, request_value, provider):
    require(role.descriptor()['role_id']=='VALIDATION','VALIDATION_ROLE_REQUIRED')
    role.require_operation('run_validation')
    if role.descriptor().get('context_admission'):
        from .context_qualification import effect_floor
        role._fresh();effect_floor(role)
    r=request_value.to_dict();pre,contract=preconditions(role,r,provider);p=pre.to_dict()
    provenance=p['provenance']
    producer=producer_provenance(r['producer_provenance_ref'],r['subject']) if p['status']=='READY' else None
    descriptor=provider.descriptor(provenance,r['producer_context'],producer,r.get('producer_provenance_ref'))
    from .validation_recovery import (admission, reserve_attempt, commit_attempt,
        check_attempt_lineage, local_persistence_observation, MAX_AUTOMATIC_VALIDATION_ATTEMPTS)
    from .revalidation_scope import scope_for_role
    require(r['revalidation_scope']==scope_for_role(role),'REVALIDATION_SCOPE_REQUEST_TAMPERED')
    attempt=admission(role,r,p,provider,contract)
    continuity=(contract or {}).get('governance',{}).get('continuity',False)
    require(type(continuity) is bool,'CONTINUITY_OPT_IN_INVALID')
    require(not role.descriptor().get('binding_continuity_ref') or continuity,
            'CURRENT_BINDING_ACTION_REQUIRES_ORIGINAL_RESERVATION')
    if contract:check_attempt_lineage(role.descriptor()['domain_roots']['evidence'],attempt,r,contract)
    history_path=Path(role.descriptor()['domain_roots']['evidence'])/'.continuity-attempts'/attempt['operation_identity']
    require(continuity or not history_path.exists(),'CONTINUITY_HISTORY_REQUIRES_OWNER_OPT_IN')
    reservation=None
    observation=None;classification=None;diagnostics=[];started=False;callback_returned=False
    if p['status']!='READY':
        failed={c['check'] for c in p['checks'] if c['blocking']}
        classification=('EVIDENCE_INTEGRITY_FAILURE' if 'expected_contract' in failed else
            'AUTHORITY_PRECONDITION_FAILURE' if failed-{'host_capability','evidence_store_readiness'} else
            'ENVIRONMENT_TOOL_CAPABILITY_LIMITATION')
    elif not attempt['recovery_disposition']['retry_permitted']:
        classification='UNCLASSIFIED';diagnostics.append(attempt['recovery_disposition']['reason'])
    else:
        try:
            if continuity:
                # Admission is recomputed immediately before effect, under the
                # existing owner lock. A reservation is consumed, not permission.
                from .validation_evidence import completion_view
                for prior_ref in reversed(attempt['prior_attempt_refs']):
                    prior=read_record_for_continuity(prior_ref)
                    if prior['payload']['unified_outcome']['outcome_code']=='SUCCESS':
                        complete=completion_view(role,prior_ref,request_value=r,input_identity=attempt['input_identity'])
                        if complete['reusable']:
                            return derived({**prior['payload'],'evidence_ref':prior_ref,
                                'completion':complete,'reused_completed_action':True})
                    break
                role._fresh()
                role.require_operation('run_validation')
                final_pre,final_contract=preconditions(role,r,provider)
                require(final_pre.to_dict()['status']=='READY' and final_contract==contract,
                        'CONTINUITY_FINAL_PRECONDITION_CHANGED')
                final_attempt=admission(role,r,final_pre.to_dict(),provider,final_contract)
                require(final_attempt['recovery_disposition']['retry_permitted'] and
                    final_attempt['input_identity']==attempt['input_identity'] and
                    final_attempt['source_generation']==attempt['source_generation'],
                    'CONTINUITY_FINAL_ADMISSION_CHANGED')
                legacy=[ref for ref in attempt['prior_attempt_refs']
                    if not read_record_for_continuity(ref)['payload']['attempt'].get('reservation_ref')]
                before_reservation=_subject_files(role.descriptor()['domain_roots']['evidence'])
                require(canonical_hash(before_reservation)==attempt['source_generation'],
                        'CONTINUITY_EVIDENCE_CHANGED_BEFORE_RESERVATION')
                reservation=reserve_attempt(root=role.descriptor()['domain_roots']['evidence'],
                    attempt=attempt,request=r,legacy_refs=legacy,owner_limit=MAX_AUTOMATIC_VALIDATION_ATTEMPTS)
                attempt['reservation_ref']=reservation
                # Recheck sources after durable publication too. Failure leaves
                # the reservation consumed and the callback unstarted.
                role._fresh();role.require_operation('run_validation')
                read_ref(r['contract_ref'])
                for source in contract['source_refs']:read_ref(source)
                if attempt['environment'].get('ref'):read_ref(attempt['environment']['ref'])
                require(subject(role)==r['subject'],'CONTINUITY_FINAL_SUBJECT_CHANGED')
                expected_history={**before_reservation,
                    str(Path(reservation['ref']).relative_to(Path(role.descriptor()['domain_roots']['evidence']))):reservation['sha256']}
                require(_subject_files(role.descriptor()['domain_roots']['evidence'])==expected_history,
                        'CONTINUITY_EVIDENCE_CHANGED_AFTER_RESERVATION')
                effect_pre,effect_contract=preconditions(role,r,provider)
                require(effect_pre.to_dict()['status']=='READY' and effect_contract==contract,
                        'CONTINUITY_EFFECT_PRECONDITION_CHANGED')
                effect_attempt=admission(role,r,effect_pre.to_dict(),provider,effect_contract)
                require(effect_attempt['recovery_disposition']['retry_permitted'] and
                    effect_attempt['input_identity']==attempt['input_identity'] and
                    effect_attempt['source_generation']==canonical_hash(expected_history),
                    'CONTINUITY_EFFECT_ADMISSION_CHANGED')
                require(local_persistence_observation(role.descriptor()['domain_roots']['evidence'])==
                    json.loads(read_ref(reservation))['persistence_observation'],
                    'CONTINUITY_FILESYSTEM_CHANGED_BEFORE_EFFECT')
            if role.descriptor().get('context_admission'):
                from .context_qualification import effect_floor
                role._fresh();effect_floor(role,allow_own_reservation=reservation)
            started=True
            with role.activate():
                from .validation_recovery import _ACTION
                window=_ACTION.get()
                if window is not None:window['phase']='CALLBACK'
                try:observation=provider.executor(json.loads(json.dumps({'request':r,'contract':contract})))
                finally:
                    if window is not None:window['phase']='RESULT'

            callback_returned=True
            # Inputs must still be exact after execution; changing a fixture cannot earn PASS.
            producer_provenance(r['producer_provenance_ref'],r['subject'])
            read_ref(r['contract_ref'])
            for ref in contract['source_refs']:read_ref(ref)
            classification=classify_observation(observation,contract)
            scope=r['revalidation_scope']
            if scope is not None and classification is None:
                coverage=observation.get('validation_sets',{})
                if not scope['definition_complete'] or not isinstance(coverage,dict) or any(coverage.get(s)!='PASS' for s in scope['required_validation_sets']):
                    classification='EVIDENCE_INTEGRITY_FAILURE';diagnostics.append('REVALIDATION_SCOPE_INSUFFICIENT')
            for replacement in attempt['invalid_source_replacements']:read_ref(replacement['observed_invalid_ref'])
        except AuthorityRejected as exc:
            classification='EVIDENCE_INTEGRITY_FAILURE';diagnostics.append(str(exc))
        except Exception as exc:
            # An exception alone does not distinguish a product defect from a runner defect.
            classification='UNCLASSIFIED';diagnostics.append('RUNNER_EXCEPTION:'+type(exc).__name__)
        if subject(role)!=r['subject']:
            classification='EVIDENCE_INTEGRITY_FAILURE';diagnostics.append('VALIDATOR_MUTATED_SUBJECT')
    code=FAILURES[classification][0] if classification else 'SUCCESS'
    owner=FAILURES[classification][1] if classification else None
    issues=[r['finding_id']] if owner else []
    out=outcome(code,domain=r['domain'],subject=r['subject'],evidence_refs=[r['contract_ref']],
        classification=classification,issue_refs=issues,provenance=provenance,role='VALIDATION',
        provider=provider.provider_id,diagnostics=diagnostics)
    value={'schema_version':'AIPE_VALIDATION_RESULT_V1','subject':r['subject'],'claim_id':r['claim_id'],
        'validator_provider':descriptor,'precondition_result':p,'evidence_bundle':None,
        'failure_classification':classification,'unified_outcome':out,'issue_refs':issues,
        'finding_id':r['finding_id'],'severity':r['severity'],'issue_owner':owner,
        'next_required_role':out['next_required_role'],'provenance':provenance,
        'validation_started':started,'observation':observation,'request':r,
        'attempt':attempt,'revalidation_scope':r['revalidation_scope']}
    if reservation:
        from .role_authority import wire
        import hashlib
        output=wire(observation)
        effect=attempt['environment'].get('external_effect','UNKNOWN')
        if (observation or {}).get('action_result',{}).get('effect')=='UNKNOWN':effect='UNKNOWN'
        value['action_completion']={'method':'VALIDATION_OWNER_CALLBACK_RETURN',
            'callback_returned':callback_returned,
            'completed':callback_returned and (observation or {}).get('runner_status')=='COMPLETE',
            'output':output,'output_sha256':hashlib.sha256(output.encode()).hexdigest(),'effect':effect}
    from .validation_recovery import _ACTION
    from copy import deepcopy
    window=_ACTION.get()
    if window is not None:
        window['phase']='FINALIZE';window['raw_payload']=deepcopy(value)
    ref=None
    try:
        require(subject(role)==r['subject'],'SUBJECT_CHANGED_BEFORE_EVIDENCE_COMMIT')
        ref=emit_record(role,'VALIDATION_RESULT',value,inputs=[r['contract_ref']],finding=bool(owner),provenance=provenance)
    except Exception as exc:
        # A blocked precondition can also prevent the authority owner from persisting.
        value['persistence_diagnostic']=type(exc).__name__+':'+str(exc)
        if code=='SUCCESS':
            value['failure_classification']='EVIDENCE_INTEGRITY_FAILURE'
            value['unified_outcome']=outcome('INVALID_EVIDENCE',domain=r['domain'],subject=r['subject'],evidence_refs=[],
                classification='EVIDENCE_INTEGRITY_FAILURE',provenance=provenance,role='VALIDATION',provider=provider.provider_id,
                diagnostics=['RESULT_NOT_PERSISTED'])
            value['next_required_role']='AUDIT'
    value['evidence_ref']=ref
    if ref:
        value['evidence_bundle']=aggregate([ref],expected_subject=r['subject']).to_dict()
        if reservation:
            try:value['terminal_ref']=commit_attempt(reservation,ref)
            except (AuthorityRejected,OSError,ValueError,KeyError,TypeError) as exc:
                value['continuity_diagnostic']=str(exc)
                value['completion']={'completeness':'INCOMPLETE','reusable':False,
                    'execution_authorization':False,'reason':'TERMINAL_NOT_COMMITTED'}
            else:
                from .validation_evidence import completion_view
                value['completion']=completion_view(role,ref,request_value=r,input_identity=attempt['input_identity'])
    return derived(value)


def read_record_for_continuity(ref):
    from .validation_evidence import read_record
    return read_record(ref)


def audit(role, refs, *, required_providers=(), require_independent=False):
    require(role.descriptor()['role_id']=='AUDIT','AUDIT_ROLE_REQUIRED')
    role.require_operation('judge_evidence')
    if role.descriptor().get('context_admission'):
        from .context_qualification import effect_floor
        role._fresh();effect_floor(role)
    runtime=role._working.runtime
    pre,_=preconditions(role,{'subject':subject(role),'expected_binding':runtime.production_binding.descriptor(),
        'required_capabilities':['evidence_judgement']},
        ValidatorProvider('EXISTING_AUDIT_ROLE','DETERMINISTIC_TESTS',lambda _:None,('evidence_judgement',)),audit_mode=True)
    pre=pre.to_dict();provenance=pre['provenance']
    if pre['status']!='READY':
        return derived({'precondition_result':pre,'evidence_ref':None,'claim_supported':False,
            'unified_outcome':outcome('BLOCKED',domain='AUDIT',subject=subject(role),evidence_refs=refs,
                classification='AUTHORITY_PRECONDITION_FAILURE',provenance=provenance,role='AUDIT',provider='EXISTING_AUDIT_ROLE')})
    bundle=aggregate(refs,expected_subject=subject(role),required_providers=required_providers,require_independent=require_independent).to_dict()
    if bundle['status']=='INVALID_EVIDENCE':code,classification='INVALID_EVIDENCE','EVIDENCE_INTEGRITY_FAILURE'
    elif bundle['status']=='CONFLICTING_EVIDENCE':code,classification='NEEDS_HUMAN_DECISION',None
    elif bundle['status']!='ALL_CONSISTENT':code,classification='BLOCKED',None
    else:
        outcomes=[r['payload']['unified_outcome'] for r in bundle['provider_evidence']]
        chosen=min(outcomes,key=lambda o:AUDIT_OUTCOME_PRIORITY.index(o['outcome_code']))
        code,classification=chosen['outcome_code'],chosen['failure_classification']
    value={'schema_version':'AIPE_AUDIT_EVIDENCE_JUDGEMENT_V1','evidence_bundle':bundle,
        'unified_outcome':outcome(code,domain='AUDIT',subject=subject(role),evidence_refs=refs,
            classification=classification,provenance=provenance,role='AUDIT',provider='EXISTING_AUDIT_ROLE'),
        'precondition_result':pre,'claim_supported':code=='SUCCESS'}
    # Missing/corrupt evidence stays visible in the returned judgement; never manufacture it.
    try:value['evidence_ref']=emit_record(role,'AUDIT_JUDGEMENT',value,inputs=refs,provenance=provenance)
    except (AuthorityRejected,OSError,ValueError,KeyError,TypeError):value['evidence_ref']=None
    return derived(value)
