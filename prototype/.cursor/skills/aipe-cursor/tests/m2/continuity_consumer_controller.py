"""Actual original owner consumers in isolated nonauthoritative test fixtures only."""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(SOURCE/'scripts/lib'))
from aipe_vnext_m2.production.role_authority import require,AuthorityRejected,fresh_context_entry
from aipe_vnext_m2.production.validation_evidence import pin,read_ref,read_record,subject,owner_context_read
from aipe_vnext_m2.production import context_qualification as owner
from aipe_vnext_m2.production.binding_continuity import read,paths
from aipe_vnext_m2.production.host_context import _collect_test_metadata,qualification_proposal
from aipe_vnext_m2.production.validation import request,ValidatorProvider
from aipe_vnext_m2.production.validation_recovery import complete_reserved_attempt
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
from aipe_vnext_m2.governance.repository_bootstrap import initialize_production_runtime_repository_bootstrap
from aipe_vnext_m2.governance.repository_binding import bind_production_runtime_repository
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter


def open_consumer(packet, requested_role):
    relation=read(packet['relation_ref']);p=relation['proposal'];workspace,_=paths(p)
    require(packet['classification']=='ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE', 'ISOLATED_TEST_ONLY')
    require(Path(p['new_binding']['skill_root'])==SOURCE,'CURRENT_SOURCE_CONTROLLER_REQUIRED')
    body=json.loads(json.loads(read_ref(packet['delegation_ref']))['claim'])
    require(body['requested_role']==requested_role,'CURRENT_VALIDATION_DELEGATION_REQUIRED')
    repository=CandidateRepository(Path(p['repository_root']),PathWritePolicy.create((workspace,),()))
    binding=resolve_active_production_quick_binding()
    rb=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repository,binding),repository)
    runtime=FormalProductGateRuntime(workspace,repository,rb,binding,p['candidate_id'],binding_continuity_ref=packet['relation_ref'])
    proof=p['authorization_platform_ref']
    require(proof['synthetic'] is True,'SYNTHETIC_FIXTURE_NOT_REAL_AUTHORITY')
    runtime._codex_decision_adapter=CodexHumanDecisionAdapter._for_test(runtime,Path(proof['path']),proof['thread_id'])
    working=WorkingContext(runtime)
    record=working.load()['e2_context_delegations'][owner.canonical_hash(packet['delegation_ref'])]
    proposal=qualification_proposal(context_facts=_collect_test_metadata(Path(packet['context_path']),body['context_id']),
        fixed_subject=body['fixed_subject'],requested_role=body['requested_role'],delegation_ref=packet['delegation_ref'],
        predecessor_ref=body['predecessor_ref'],replacement_reason=body['replacement_reason'],producer_context=body['producer_context'],
        evidence_refs=body['evidence_refs'],isolation_ref=body['creation_ref'],owner_revision=record['revision'])
    role=fresh_context_entry(working,proposal)
    return working,role,body,proposal


def consume(input_ref):
    packet=read(input_ref)
    working,role,body,proposal=open_consumer(packet,'VALIDATION')
    finding=read_record(packet['finding_ref'])
    original_request=finding['payload']['request']
    positive=packet.get('positive_p03',False)
    require(type(positive) is bool,'ISOLATED_P03_MODE_INVALID')
    if positive:
        require(finding['payload']['failure_classification']=='VALIDATION_EXPECTATION_DEFECT' and
                int((Path(role.descriptor()['domain_roots']['production'])/'app.txt').read_text())==1 and
                json.loads(read_ref(original_request['contract_ref']))['expected']==1,
                'EXACT_PROVIDER_DEFECT_FIXTURE_REQUIRED')
    req=request(role,validation_kind='INDEPENDENT_REVIEW' if positive else 'ORIGINAL',
        claim_id=original_request['claim_id'],contract_ref=original_request['contract_ref'],
        finding_id=original_request['finding_id'],severity=original_request['severity'],producer_context=body['producer_context'])
    calls=[]
    def execute(inputs):
        calls.append(True)
        actual=int((Path(role.descriptor()['domain_roots']['production'])/'app.txt').read_text())
        expected=inputs['contract']['expected']
        verdict='PASS' if actual==expected else 'FAIL'
        value={'runner_status':'COMPLETE','observed':actual,'fixture_expected':expected,'test_result':verdict,
               'action_result':{'effect':'NONE'}}
        scope=inputs['request'].get('revalidation_scope')
        if scope:value['validation_sets']={key:verdict for key in scope['required_validation_sets']}
        for operation in (lambda:owner.accept_proposal(working,proposal),
                          lambda:role.emit('VALIDATION_RESULT','callback observation')):
            try:operation()
            except AuthorityRejected:pass
            else:raise AssertionError('CALLBACK_BORROWED_AUTHORITY')
        return value
    provider=ValidatorProvider('isolated-current-source-consumer','SAME_MODEL_VALIDATION',execute)
    from aipe_vnext_m2.production import validation_recovery as recovery
    original_commit=recovery.commit_attempt
    def fail_terminal(*args,**kwargs):raise OSError('ISOLATED_TERMINAL_FAILURE')
    with patch.object(recovery,'commit_attempt',fail_terminal):result=role.validate(req,provider).to_dict()
    require(result.get('evidence_ref') is not None and len(calls)==1,'ORIGINAL_CALLBACK_AND_RAW_REQUIRED:'+json.dumps(result,sort_keys=True))
    reservation=result['attempt']['reservation_ref']
    require(recovery._ACTION.get() is None,'ACTION_WINDOW_LEAKED')
    try:role._fresh()
    except AuthorityRejected as exc:require('RESERVED_ACTION_UNRESOLVED' in str(exc),'WRONG_UNRESOLVED_BOUNDARY')
    else:raise AssertionError('UNRESOLVED_RESERVATION_ACCEPTED')
    terminal_controls=[]
    if packet.get('terminal_controls',False):
        from continuity_terminal_controls import terminal_negative_controls
        terminal_controls=terminal_negative_controls(role,reservation,result['evidence_ref'],packet,lambda:len(calls))
    if packet.get('terminal_stop_mode'):
        from continuity_terminal_stop_controls import terminal_stop_control
        stopped=terminal_stop_control(role,reservation,result['evidence_ref'],packet,lambda:len(calls))
        return {'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE','terminal_stop':stopped,
            'raw_result_ref':result['evidence_ref'],'reservation_ref':reservation,
            'callback_count':len(calls),'finding_closed':False,'production_authority':False}
    terminal=complete_reserved_attempt(role,reservation)
    require(len(calls)==1 and json.loads(read_ref(terminal))['result_ref']==result['evidence_ref'], 'U4_REPLAYED_OR_WRONG_RESULT')
    role._fresh()
    with owner_context_read(working):raw=read_record(result['evidence_ref'])
    closure=None;issue_view=None
    if positive:
        require(raw['payload']['unified_outcome']['outcome_code']=='SUCCESS', 'P03_ORIGINAL_SUCCESS_REQUIRED')
        audit_ref=owner.register_delegation(role,context_id=body['context_id'],requested_role='AUDIT',
            creation_ref=body['creation_ref'],predecessor_ref=result['evidence_ref'],
            evidence_refs=[result['evidence_ref']],replacement_reason='Same exact isolated finding independent audit',
            expires_at=body['expires_at'])
        receipt=owner.delegation_publication_receipt(role,audit_ref)
        from aipe_vnext_m2.production.codex_decision import _records
        raw_log,rows=_records(Path(packet['context_path']))
        event={'ordinal':rows[-1]['ordinal']+1,'type':'event_msg','payload':{
            'type':'item_completed','item':{'type':'CommandExecution','command':['SYNTHETIC_OWNER_PUBLICATION'],
            'status':'completed','exit_code':0,'aggregated_output':json.dumps(receipt,sort_keys=True)}}}
        with Path(packet['context_path']).open('a') as stream:stream.write(json.dumps(event)+'\n')
        audit_packet={**packet,'delegation_ref':audit_ref,'validation_ref':result['evidence_ref']}
    else:audit_packet=None
    return {'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE','qualification':'OWNER_ACCEPTED',
        'admission':role.descriptor()['context_admission'],'callback_count':len(calls),
        'raw_result_ref':result['evidence_ref'],'terminal_ref':terminal,'unified_outcome':raw['payload']['unified_outcome'],
        'terminal_controls':terminal_controls,'audit_packet':audit_packet,'closure_ref':None,'current_issue_view':None,
        'U4':'ORIGINAL_SAME_LIVE_OWNER_NO_CALLBACK','finding_closed':False,'real_Host_qualification':False,
        'production_authority':False}


def audit_consume(input_ref):
    packet=read(input_ref)
    working,role,body,proposal=open_consumer(packet,'AUDIT')
    from aipe_vnext_m2.inspection.current_issues import judge_closure,current_issue_view
    closure=judge_closure(role,finding_ref=packet['finding_ref'],
        corrective_ref=packet['corrective_ref'],validation_ref=packet['validation_ref'])
    with owner_context_read(working):
        row=read_record(closure)
        finding=read_record(packet['finding_ref'])
    payload=row['payload']
    require(payload['finding_ref']==packet['finding_ref'] and
        payload['corrective_ref']==packet['corrective_ref'] and
        payload['validation_ref']==packet['validation_ref'] and
        payload['closure_for']==finding['payload']['finding_id'] and
        payload['formal_closure_result']=='SUPPORTED_SCOPED_ISSUE_CLOSURE' and
        payload['independent_final_success'] is False,'EXACT_SCOPED_CLOSURE_REQUIRED')
    view=current_issue_view(Path(role.descriptor()['domain_roots']['evidence']),
        current_subject=subject(role),required_refs=[packet['finding_ref'],closure],context_owner=working).to_dict()
    require(view['status']=='COMPLETE' and not view['diagnostics'] and
        any(item['finding_id']==payload['closure_for'] and closure in item['closure_refs']
            for item in view['current_closed']),'EXACT_CURRENT_FINDING_CLOSED_REQUIRED')
    return {'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE',
        'admission':role.descriptor()['context_admission'],'closure_ref':closure,
        'current_issue_view':view,'finding_closed':True,'global_Independent_PASS':False,
        'real_Host_qualification':False,'production_authority':False}


if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in {'isolated-current-source-consumer',
        'isolated-current-source-audit'},'TEST_CONTROLLER_ACTION_REQUIRED')
    action=consume if sys.argv[1]=='isolated-current-source-consumer' else audit_consume
    print(json.dumps(action(json.loads(os.environ['AIPE_ISOLATED_CONSUMER_INPUT'])),sort_keys=True))
