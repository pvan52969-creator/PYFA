"""Typed Human governance projections over existing Durable Decision authority."""
from datetime import datetime, timezone
import json
from .role_authority import require, AuthorityRejected
from .validation_evidence import read_record, emit_record, subject, stable_records, read_ref
from .validation_semantics import derived
from .revalidation_scope import contract
from .decision_question import DecisionNeed
from aipe_vnext_m2.inspection.current_issues import current_issue_view
from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
from aipe_vnext_m2.inspection.runtime import inspect_runtime_authority
from aipe_vnext_m2.gates.contracts import canonical_hash

GOVERNANCE_TYPES={'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'}
ACTIONS={'ACCEPT_RISK_AND_PROCEED','DO_NOT_ACCEPT','REQUEST_MORE_VALIDATION','REQUEST_CORRECTIVE'}
NON_WAIVABLE={'HUMAN_AUTHORITY_MISSING','UNTRUSTED_PROVENANCE','MANDATORY_HUMAN_GATE',
    'EVIDENCE_INTEGRITY','SUBJECT_IDENTITY','CANDIDATE_IDENTITY','AUTHORITY_VIOLATION',
    'DURABLE_DECISION_CONFLICT','DESTRUCTIVE_WITHOUT_AUTHORIZATION','MUST_VERIFY_BEFORE_PROGRESS'}

# Closed product factors, not scores or a general policy language.
PROJECTION_FACTORS={
    'impact':{'LOW','ORDINARY','HIGH','UNKNOWN'},
    'reversibility':{'REVERSIBLE','IRREVERSIBLE','UNKNOWN'},
    'authority':{'UNCHANGED','CHANGED','UNKNOWN'},
    'lifecycle':{'NONE','PRODUCTION','RELEASE','UNKNOWN'},
    'evidence_risk':{'ROUTINE','INTEGRITY','FOUNDATION','UNKNOWN'},
    'blast_radius':{'LOCAL','SHARED','GLOBAL','UNKNOWN'},
}
STRICT_TRIGGERS=(('impact',{'HIGH'}),('reversibility',{'IRREVERSIBLE'}),
    ('authority',{'CHANGED'}),('lifecycle',{'PRODUCTION','RELEASE'}),
    ('evidence_risk',{'INTEGRITY','FOUNDATION'}),('blast_radius',{'SHARED','GLOBAL'}))
LOCAL_OBLIGATIONS={'VALIDATION','INDEPENDENT_REVIEW','EFFECT_KNOWN','BLOCKERS_RESOLVED'}


def local_obligations(factors, *, scope, shared_dependencies=(), mandatory=()):
    """Original risk owner's finite rule table; this result is no permission."""
    require(isinstance(scope,str) and bool(scope.strip()),'LOCAL_RISK_SCOPE_REQUIRED')
    require(isinstance(factors,dict) and set(factors)==set(PROJECTION_FACTORS),
        'SIX_TYPED_RISK_FACTORS_REQUIRED')
    require(all(isinstance(factors[k],str) and factors[k] in values for k,values in PROJECTION_FACTORS.items()),
        'UNKNOWN_RISK_FACTOR_VALUE')
    require(isinstance(shared_dependencies,(list,tuple)) and all(isinstance(x,str) and x for x in shared_dependencies),
        'TYPED_SHARED_DEPENDENCIES_REQUIRED')
    require(set(mandatory)<=LOCAL_OBLIGATIONS,'UNKNOWN_MANDATORY_LOCAL_OBLIGATION')
    reasons=[k for k,values in STRICT_TRIGGERS if factors[k] in values]
    unknown=[k for k,v in factors.items() if v=='UNKNOWN']
    if reasons or unknown:mode='LOCAL_STRICT'
    elif factors['impact']=='LOW':mode='QUICK'
    else:mode='NORMAL'
    required={'VALIDATION','EFFECT_KNOWN','BLOCKERS_RESOLVED'}|set(mandatory)
    if mode=='LOCAL_STRICT':required.add('INDEPENDENT_REVIEW')
    return {'scope':scope,'affected_scopes':sorted({scope,*shared_dependencies}),
        'recommended_projection':mode,'effective_protection_floor':mode,
        'reason_factors':reasons,'unknown_factors':unknown,'factors':dict(factors),
        'required_obligations':sorted(required),'HARD_floor_reducible':False,
        'execution_authorization':False,'source_kind':'ORIGINAL_RISK_OWNER_RULES'}


def local_protection(role, policy, *, boundary, records, issues, accepted_findings=()):
    from .validation_evidence import context_consumption
    with context_consumption(role):
        return _local_protection(role,policy,boundary=boundary,records=records,issues=issues,
            accepted_findings=accepted_findings)


def _local_protection(role, policy, *, boundary, records, issues, accepted_findings=()):
    """Read the opt-in protected workflow contract in the existing admission owner.

    Caller records/issues must come from its original verified fresh readers.
    Summaries, caches, caller completion booleans and mode overrides are not inputs.
    """
    role._fresh();d=role.descriptor()
    require(policy['candidate_ref']==d['candidate_ref'] and
        policy['production_root']==d['domain_roots']['production'],'LOCAL_RISK_IDENTITY_DRIFT')
    spec=policy['governance_projection']
    require(set(spec)=={'scope','factors','shared_dependencies','mandatory_obligations'},
        'LOCAL_RISK_CONTRACT_FIELDS_REQUIRED')
    require(spec['scope']==d['domain_roots']['production'] and boundary in policy['boundaries'],
        'LOCAL_RISK_BOUNDARY_MISMATCH')
    projected=local_obligations(spec['factors'],scope=spec['scope'],
        shared_dependencies=spec['shared_dependencies'],mandatory=spec['mandatory_obligations'])
    # Shared scopes require their own original bound workflow entry; a name is
    # not a proof of dependency completion and never silently extends authority.
    expected=subject(role)
    validation=[v for v in records if v['subject']==expected and v['kind']=='VALIDATION_RESULT']
    latest={}
    for row in sorted(validation,key=lambda v:(v['created_at'],v['ordering_id'])):
        latest[row['payload']['claim_id']]=row
    valid=bool(latest) and all(v['payload']['unified_outcome']['outcome_code'] in
        {'SUCCESS','SUCCESS_WITH_CONCERNS'} or (v['payload']['unified_outcome']['outcome_code']=='NEEDS_CORRECTIVE'
        and v['source_ref'] in accepted_findings) for v in latest.values())
    audits=[v for v in records if v['subject']==expected and v['kind']=='AUDIT_JUDGEMENT'
        and v['payload'].get('claim_supported') is True]
    from .validation_evidence import verified_independence
    independent=valid and all(any(v['source_ref'] in a['input_evidence'] and
        a['payload'].get('evidence_bundle',{}).get('status')=='ALL_CONSISTENT' for a in audits)
        and verified_independence(v['payload']['validator_provider'],v['provenance'],expected,
            v['payload']['request']['producer_provenance_ref']) for v in latest.values())
    blocked=progression_blocking_set(issues,records,expected,boundary,None)
    # Existing admission evaluates exact Human P2 acceptance separately. Keep
    # the risk OPEN; this local floor does not create an override or close it.
    nonwaivable=[b for b in blocked['blockers'] if set(b['reasons'])-{'OTHER_OPEN_RISK_NOT_ACCEPTED'}]
    completion={'VALIDATION':valid,'INDEPENDENT_REVIEW':independent,
        'EFFECT_KNOWN':not any(v['payload'].get('attempt',{}).get('environment',{}).get('external_effect')=='UNKNOWN'
            for v in validation),'BLOCKERS_RESOLVED':issues['status']=='COMPLETE' and not nonwaivable}
    missing=[k for k in projected['required_obligations'] if not completion[k]]
    if projected['unknown_factors']:missing.append('RISK_FACTORS_UNKNOWN')
    return {**projected,'completed_obligations':completion,'missing_obligations':missing,
        'strict_exit_supported':not missing and not spec['shared_dependencies'],
        'source_refs':[v['source_ref'] for v in validation+audits],
        'shared_dependencies':list(spec['shared_dependencies']),
        'current_subject':expected,'finding_closure':False}


def unexpired(value):
    date=datetime.fromisoformat(value)
    return date.tzinfo is not None and date>datetime.now(timezone.utc)


def governance_decisions(runtime):
    view=read_active_decisions(workspace_root=runtime.workspace,candidate_id=runtime.candidate_id,
        production_binding=runtime.production_binding,runtime=runtime).to_dict()
    require(view['status']=='COMPLETE','HUMAN_AUTHORITY_NOT_COMPLETE')
    return view.get('governance_decisions',[])


def explicit_retry_authorization(runtime,decision_id,binding):
    for row in governance_decisions(runtime):
        if row['decision_id']!=decision_id:continue
        p=row['decision_payload']['governance']
        return (row['decision_type']=='VALIDATION_RETRY_AUTHORIZATION' and row['status']=='ACTIVE'
            and row['applicability']['status']=='APPLICABLE' and p['action']=='RETRY_ONCE_MORE'
            and p['attempt_binding']==binding and unexpired(p['expires_at']))
    return False


def progression_blocking_set(issues, records, expected_subject, boundary, accepted_ref):
    """Derived at consumption, exact subject/candidate/boundary; no blanket capability."""
    blockers=[];applicable=[]
    for item in issues['current_open']:
        if item['source_subject']!=expected_subject:continue
        record=read_record(item['source_refs'][-1]);p=record['payload']
        profile=contract(record).get('governance',{}).get('risk',{})
        boundaries=profile.get('allowed_boundaries')
        if boundaries is not None and boundary not in boundaries:continue
        applicable.append(item)
        reasons=[]
        if item['severity']=='P1':reasons.append('OPEN_P1_NON_WAIVABLE')
        if p['failure_classification'] in {'AUTHORITY_PRECONDITION_FAILURE','EVIDENCE_INTEGRITY_FAILURE','VALIDATION_EXPECTATION_DEFECT'}:
            reasons.append(p['failure_classification'])
        reasons.extend(profile.get('constraints',[]))
        if record['source_ref']!=accepted_ref:reasons.append('OTHER_OPEN_RISK_NOT_ACCEPTED')
        if reasons:blockers.append({'finding_id':item['finding_id'],'source_ref':record['source_ref'],'reasons':reasons})
    for record in records:
        if record['kind']!='VALIDATION_RESULT' or record['subject']!=expected_subject:continue
        attempt=record['payload'].get('attempt',{})
        if attempt.get('environment',{}).get('external_effect')=='UNKNOWN':
            blockers.append({'source_ref':record['source_ref'],'reasons':['UNKNOWN_EXTERNAL_EFFECT']})
    return {'subject':expected_subject,'boundary':boundary,'applicable_open':applicable,
        'blockers':blockers,'blocking':bool(blockers),'authority':'DERIVED_FRESH_NOT_A_CAPABILITY'}


def snapshot(role,finding_ref,boundary):
    from .validation_evidence import context_consumption
    with context_consumption(role):return _snapshot(role,finding_ref,boundary)


def _snapshot(role,finding_ref,boundary):
    working=role._fresh();finding=read_record(finding_ref);runtime=role._working.runtime
    require(finding['kind']=='VALIDATION_RESULT' and finding['payload']['issue_owner'],'OPEN_RISK_FINDING_REQUIRED')
    require(finding['subject']==subject(role),'RISK_SUBJECT_STALE')
    root=role.descriptor()['domain_roots']['evidence']
    issues=current_issue_view(root,current_subject=subject(role),required_refs=[finding_ref]).to_dict()
    require(issues['status']=='COMPLETE','RISK_EVIDENCE_NOT_COMPLETE')
    current=[r for r in issues['current_open'] if r['finding_id']==finding['payload']['finding_id']
        and r['source_subject']==finding['subject']]
    require(len(current)==1,'RISK_FINDING_NOT_CURRENT_OPEN')
    policy=contract(finding).get('governance',{}).get('risk')
    require(isinstance(policy,dict),'RISK_PROFILE_REQUIRED')
    require(boundary in policy['allowed_boundaries'] and boundary not in {'ALL','RELEASE','DEPLOY','GATE_ACCEPT'},'RISK_BOUNDARY_NOT_AUTHORIZED')
    require(policy['reversibility'] in {'REVERSIBLE','IRREVERSIBLE'} and policy['blast_radius'] in {'LOCAL','SHARED','GLOBAL'}
        and policy['evidence_confidence'] in {'VERIFIED','INSUFFICIENT'},'TYPED_RISK_PROFILE_REQUIRED')
    require(set(policy['constraints'])<=NON_WAIVABLE,'UNKNOWN_NON_WAIVABLE_CONSTRAINT')
    inspected=inspect_runtime_authority(workspace_root=runtime.workspace,candidate_id=runtime.candidate_id,
        production_binding=runtime.production_binding,runtime=runtime).to_dict()
    require(inspected['authority_data_integrity']=='COMPLETE','RISK_AUTHORITY_NOT_READY')
    records,invalid,generation=stable_records(root);require(not invalid,'RISK_EVIDENCE_NOT_COMPLETE')
    blocking=progression_blocking_set(issues,records,finding['subject'],boundary,finding_ref)
    applicable_refs=[ref for item in blocking['applicable_open'] for ref in item['source_refs']]
    validation_refs=sorted(applicable_refs,key=lambda r:r['ref'])
    # Semantic fingerprints exclude unrelated audit/proposal appends and Human receipt writes.
    state={'subject':subject(role),'finding_ref':finding_ref,'finding_id':current[0]['finding_id'],
        'severity':current[0]['severity'],'current_issues':[[r['finding_id'],r['severity'],r['source_refs']] for r in blocking['applicable_open']],
        'progression_blocking_set':blocking,
        'validation_refs':validation_refs,'profile':policy,'boundary':boundary,
        'requirement_ref':finding['payload']['request']['contract_ref'],
        'failure_classification':finding['payload']['failure_classification'],
        'validation_outcome':finding['payload']['unified_outcome'],
        'decision_conflict':working['decision_context']['status']!='COMPLETE' or bool(working['decision_context']['unresolved_decisions']),
        'mandatory_gates':[{**g} for g in inspected['identity']['current_gates'] if g['gate_id'] in policy.get('mandatory_gates',[])]}
    require({g['gate_id'] for g in state['mandatory_gates']}==set(policy.get('mandatory_gates',[])), 'REQUIRED_GATE_UNOBSERVED')
    from aipe_vnext_m2.gates.transaction_completeness import inspect_persisted_formal_boundaries
    formal=inspect_persisted_formal_boundaries(runtime)
    for gate in state['mandatory_gates']:
        gate['human_accepted']=any(b['outcome']=='ACCEPT' and b['context']['gate_id']==gate['gate_id']
            and b['context']['source_gate_revision']+1==gate['revision'] for _,b in formal)
    state['snapshot_identity']=canonical_hash(state)
    return state


def eligibility(value):
    p=value['profile'];violations=list(p['constraints']);severity=value['severity']
    if severity=='P1':violations.append('P1_NO_EXISTING_OVERRIDE_CONTRACT')
    if value['failure_classification'] in {'AUTHORITY_PRECONDITION_FAILURE','EVIDENCE_INTEGRITY_FAILURE','VALIDATION_EXPECTATION_DEFECT'}:
        violations.append({'AUTHORITY_PRECONDITION_FAILURE':'AUTHORITY_VIOLATION',
            'EVIDENCE_INTEGRITY_FAILURE':'EVIDENCE_INTEGRITY',
            'VALIDATION_EXPECTATION_DEFECT':'VALIDATION_OWNED_CORRECTIVE_REQUIRED'}[value['failure_classification']])
    if value['failure_classification']=='VALIDATION_EXPECTATION_DEFECT':violations.append('VALIDATION_OWNED_CORRECTIVE_REQUIRED')
    if value['decision_conflict']:violations.append('DURABLE_DECISION_CONFLICT')
    if any(g['status']!='CLOSED' or not g.get('human_accepted') for g in value['mandatory_gates']):violations.append('MANDATORY_HUMAN_GATE')
    if p['reversibility']=='IRREVERSIBLE':violations.append('DESTRUCTIVE_WITHOUT_AUTHORIZATION')
    if violations:status='NOT_ELIGIBLE_NON_WAIVABLE'
    elif p['evidence_confidence']!='VERIFIED':status='NOT_ELIGIBLE_INSUFFICIENT_EVIDENCE'
    elif p['blast_radius']!='LOCAL':status='REQUIRES_HIGHER_VALIDATION_SCOPE'
    else:status='ELIGIBLE'
    return {'status':status,'violations':sorted(set(violations)),
        'risk_level':'CRITICAL' if severity=='P1' or violations else 'HIGH' if p['blast_radius']!='LOCAL' else 'MODERATE' if severity=='P2' else 'LOW',
        'profile_dimensions':{k:p[k] for k in ('reversibility','blast_radius','evidence_confidence')},
        'severity':severity,'human_decision_required':True,'execution_authorization':False}


def propose(role,*,finding_ref,boundary,expires_at):
    require(role.descriptor()['role_id']=='AUDIT','AUDIT_RISK_PROPOSAL_REQUIRED')
    require(unexpired(expires_at),'RISK_EXPIRY_REQUIRED')
    value=snapshot(role,finding_ref,boundary);eligible=eligibility(value)
    options=[{'id':a,'label':a,'pros':'Human controls the exact next boundary',
        'cons':'Residual risk remains' if a=='ACCEPT_RISK_AND_PROCEED' else 'Progression waits for further action'} for a in sorted(ACTIONS)]
    q={'stakes':value['profile']['description'],'options':options,'recommendation':'NO_RECOMMENDATION',
        'impact':boundary,'reversibility':value['profile']['reversibility'],'risk_description':value['profile']['description'],
        'affected_subject':value['subject'],'current_finding_status':'CURRENT_OPEN','finding_ref':finding_ref,
        'known_facts':{'outcome':value['validation_outcome'],'severity':value['severity']},
        'unknowns':value['profile'].get('unknowns',[]),'open_findings':value['current_issues'],
        'residual_risk':value['profile']['description'],'validation_performed':value['validation_refs'],
        'validation_not_performed':value['profile'].get('validation_not_performed',[]),
        'acceptance_consequence':'Only the named boundary; finding stays OPEN and original Validation outcome is unchanged',
        'rejection_consequence':'STOP or explicit validation/corrective routing; no automatic implementation',
        'expiry':expires_at,'non_waivable_constraints':sorted(NON_WAIVABLE),'evidence_refs':[finding_ref]}
    question=role.classify(DecisionNeed(issue='Residual risk acceptance',requested_action=boundary,
        scope=value['snapshot_identity'],risk_acceptance=True,question=q))
    ref=emit_record(role,'AUDIT_JUDGEMENT',{'risk_proposal':True,'snapshot':value,'eligibility':eligible,
        'expires_at':expires_at,'question':question},inputs=[finding_ref])
    return derived({'proposal_ref':ref,'eligibility':eligible,'question':question,'human_authority':False})


def risk_request(runtime,proposal_ref,action,*,relation=None):
    require(action in ACTIONS,'RISK_ACTION_REQUIRED');proposal=read_record(proposal_ref)['payload']
    require(proposal.get('risk_proposal') is True,'RISK_PROPOSAL_REQUIRED')
    from aipe_vnext_m2.gates.durable_decision import inspect_writer_history
    project,_=inspect_writer_history(runtime)
    return {'schema_version':'AIPE_DURABLE_DECISION_V1','decision_type':'RISK_ACCEPTANCE',
        'decision_payload':{'statement':'Human risk disposition at '+proposal['snapshot']['boundary'],
            'governance':{'action':action,'proposal_ref':proposal_ref,'expires_at':proposal['expires_at']}},
        'scope':{'scope_type':'ARTIFACT','artifact_type':'PRODUCT_CANDIDATE','project_ref':project,
            'candidate_ref':proposal['snapshot']['subject']['candidate_ref']},'relation':relation or {'operation':'NEW'}}


def acceptance_view(role,decision_id,*,boundary,finding_ref):
    from .validation_evidence import owner_context_read
    with owner_context_read(role._working):
        return _acceptance_view(role,decision_id,boundary=boundary,finding_ref=finding_ref)


def _acceptance_view(role,decision_id,*,boundary,finding_ref):
    """Fresh two-pass derived projection; no issue mutation and no Gate capability."""
    try:
        rows=governance_decisions(role._working.runtime)
        row=next((r for r in rows if r['decision_id']==decision_id and r['decision_type']=='RISK_ACCEPTANCE'),None)
        require(row is not None and row['status']=='ACTIVE' and row['applicability']['status']=='APPLICABLE','RISK_DECISION_STALE_OR_ABSENT')
        p=row['decision_payload']['governance'];proposal=read_record(p['proposal_ref'])['payload'];original=proposal['snapshot']
        require(finding_ref==original['finding_ref'],'RISK_FINDING_SCOPE_MISMATCH')
        current=snapshot(role,original['finding_ref'],boundary)
        require(current==original and boundary==original['boundary'] and unexpired(p['expires_at']),'RISK_ACCEPTANCE_STALE')
        e=eligibility(current);require(e['status']=='ELIGIBLE',e['status'])
        require(rows==governance_decisions(role._working.runtime) and current==snapshot(role,original['finding_ref'],boundary),'RISK_VIEW_UNSTABLE')
        accepted=p['action']=='ACCEPT_RISK_AND_PROCEED'
        permitted=accepted and not current['progression_blocking_set']['blocking']
        return derived({'status':('RISK_ACCEPTED_FOR_PROGRESSION' if permitted else 'RISK_ACCEPTED_PROGRESSION_BLOCKED') if accepted else p['action'],
            'risk_accepted':accepted,'issue_state':'CURRENT_OPEN','finding_id':current['finding_id'],
            'accepted_by':row['source_human_authority'],'acceptance_ref':row['source_refs'],
            'acceptance_scope':{'subject':current['subject'],'boundary':boundary,'expires_at':p['expires_at']},
            'validation_outcome':current['validation_outcome'],'acceptance_freshness':'ACTIVE_APPLICABLE',
            'progression_permitted':permitted,'progression_blocking_set':current['progression_blocking_set'],'gate_accept':False,'execution_authorization':False,
            'generation':canonical_hash({'decision':row['event_hash'],'snapshot':current['snapshot_identity']})})
    except (AuthorityRejected,ValueError,KeyError,TypeError,OSError) as exc:
        return derived({'status':'STALE_OR_NOT_ELIGIBLE','risk_accepted':False,'acceptance_freshness':'INAPPLICABLE',
            'diagnostic':str(exc),'progression_permitted':False,'gate_accept':False,'execution_authorization':False})


def issue_risk_view(role,decisions=()):
    issues=current_issue_view(role.descriptor()['domain_roots']['evidence'],current_subject=subject(role)).to_dict()
    dispositions=[acceptance_view(role,ident,boundary=boundary,finding_ref=finding).to_dict() for ident,boundary,finding in decisions]
    again=current_issue_view(role.descriptor()['domain_roots']['evidence'],current_subject=subject(role)).to_dict()
    require(issues==again,'ISSUE_RISK_VIEW_UNSTABLE')
    return derived({'issues':issues,'risk_dispositions':dispositions,'closure_axis_unchanged':True,'execution_authorization':False})


def retry_request(role,request_value,provider,*,expires_at):
    from .validation import preconditions
    from .validation_recovery import admission
    from aipe_vnext_m2.gates.durable_decision import inspect_writer_history
    require(unexpired(expires_at),'RETRY_EXPIRY_REQUIRED')
    request=request_value.to_dict();pre,formal=preconditions(role,request,provider)
    preview=admission(role,request,pre.to_dict(),provider,formal)
    project,_=inspect_writer_history(role._working.runtime)
    return {'schema_version':'AIPE_DURABLE_DECISION_V1','decision_type':'VALIDATION_RETRY_AUTHORIZATION',
        'decision_payload':{'statement':'One more Validation operation; no runtime resume or side-effect replay',
            'governance':{'action':'RETRY_ONCE_MORE','attempt_binding':preview['retry_binding'],'expires_at':expires_at}},
        'scope':{'scope_type':'ARTIFACT','artifact_type':'PRODUCT_CANDIDATE','project_ref':project,
            'candidate_ref':request['subject']['candidate_ref']},'relation':{'operation':'NEW'}}
