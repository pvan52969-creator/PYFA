"""Disposable scoped summary of original owner facts; never an action lease."""

OUTCOMES=('SUCCESS','SUCCESS_WITH_CONCERNS','NEEDS_HUMAN_DECISION',
    'NEEDS_CORRECTIVE','BLOCKED','INVALID_EVIDENCE')
CONDITIONS=('exact_subject_known','action_fully_completed','result_output_known',
    'effect_known','evidence_available','current_owner_recognizes_result')


def project(raw):
    """Pure mapping for collected facts or explicitly synthetic test inputs."""
    payload=(raw.get('validation') or {}).get('payload',{})
    original=payload.get('unified_outcome',{}).get('outcome_code')
    completion=raw.get('completion') or {}
    complete=all(completion.get('conditions',{}).get(k) is True for k in CONDITIONS)
    completeness=('INTERRUPTED' if original=='INTERRUPTED' else
        'COMPLETE' if complete else 'INCOMPLETE' if completion else 'UNKNOWN')
    issues=raw.get('issues') or {};admission=raw.get('admission') or {}
    question=raw.get('question') or {};reasons=[]
    invalid=original=='INVALID_EVIDENCE' or issues.get('status')=='INVALID_EVIDENCE'
    hard=False
    for item in raw.get('unknowns',[]):
        if item.get('kind')=='EVIDENCE' and item.get('class')=='HARD':invalid=True
        if item.get('kind')=='AUTHORITY' and item.get('class')=='HARD':hard=True
        reasons.append(item.get('reason','OWNER_FACT_UNKNOWN'))
    if raw.get('freshness')!='CURRENT_AT_READ':hard=True;reasons.append('OWNER_FACTS_NOT_CURRENT')
    if issues.get('current_open_p1_count') is None or issues.get('current_open_p2_count') is None:
        hard=True;reasons.append('ISSUE_COUNTS_UNKNOWN')
    if not admission.get('permitted'):
        pending={'E2_MANDATORY_GATE_OPEN','E2_UNRESOLVED_HUMAN_OBLIGATION',
            'E2_RISK_ACCEPTANCE_REQUIRED_OR_STALE'}
        codes=admission.get('reason_codes',[]);reasons.extend(codes)
        if not codes or any(c not in pending for c in codes):hard=True
    if (raw.get('validation') or {}).get('mode')=='EXPLORATORY':
        invalid=True;reasons.append('EXPLORATION_IS_NOT_FORMAL_EVIDENCE')
    if payload.get('failure_classification')=='UNCLASSIFIED':hard=True;reasons.append('UNCLASSIFIED_RESULT')
    waiting=bool(raw.get('gate')) or question.get('action') in {
        'MUST_ASK_HUMAN','ASK_HUMAN','NEEDS_HUMAN_RISK_DECISION'} or original=='NEEDS_HUMAN_DECISION'
    corrective=original=='NEEDS_CORRECTIVE' or (issues.get('current_open_p1_count') or 0)>0 or (issues.get('current_open_p2_count') or 0)>0
    if invalid:code='INVALID_EVIDENCE'
    elif hard or original in {'BLOCKED','INTERRUPTED'}:code='BLOCKED'
    elif waiting:code='NEEDS_HUMAN_DECISION'
    elif corrective:code='NEEDS_CORRECTIVE'
    elif original in {'SUCCESS','SUCCESS_WITH_CONCERNS'} and complete:code=original
    else:code='BLOCKED';reasons.append('SIX_CONDITION_COMPLETION_NOT_RECOGNIZED')
    if waiting:reasons.append('CURRENT_HUMAN_OBLIGATION')
    if corrective:reasons.append('ORIGINAL_FINDING_REMAINS_OPEN')
    lifecycle={}
    for k in ('package','installed','active','loaded','released','frozen'):
        source=(raw.get('sources',{}).get('lifecycle') or {}).get(k) or {}
        lifecycle[k]=((raw.get('lifecycle') or {}).get(k,'UNKNOWN')
            if source.get('owner') and source.get('refs') and source.get('freshness')=='CURRENT_AT_READ'
            else 'UNKNOWN')
    return {'outcome':code,'completeness':completeness,'scope':raw.get('scope','UNKNOWN'),
        'stage':raw.get('stage','UNKNOWN'),'gate':raw.get('gate','UNKNOWN'),
        'candidate':raw.get('candidate','UNKNOWN'),'lifecycle':lifecycle,
        'next_action':'EXISTING_OWNER_RECHECK_REQUIRED','original_owner_outcome':original,
        'secondary_reasons':list(dict.fromkeys(reasons)),
        'sources':raw.get('sources',{}),'freshness':raw.get('freshness','UNKNOWN'),
        'issue_counts':issues.get('severity_counts'),'execution_authorization':False,
        'global_success':False,'release_authorization':False,'cache_required':False}
