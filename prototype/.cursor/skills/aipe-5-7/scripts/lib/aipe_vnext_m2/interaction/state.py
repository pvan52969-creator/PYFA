"""B2 owner-backed read model. Rendered values never authorize execution."""
import json
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.role_authority import RoleExecution, require
from aipe_vnext_m2.production.validation_evidence import subject, read_record, pin, read_ref
from aipe_vnext_m2.production.validation_semantics import OUTCOMES
from .presentation import interaction_view, NEXT
from .records import relevant_generation

QUESTION_ACTIONS = ('MUST_ASK_HUMAN', 'ASK_HUMAN', 'INHERIT_DURABLE_DECISION',
                    'INHERIT_CONVENTION', 'AI_MAY_DECIDE', 'NEEDS_HUMAN_RISK_DECISION')
OUTCOME_TEXT = {
    'SUCCESS': '当前验证范围成功；不表示整个项目成功或可发布。',
    'SUCCESS_WITH_CONCERNS': '当前验证范围成功但仍有关注项；不表示可发布。',
    'NEEDS_HUMAN_DECISION': '当前验证需要 Human 决定。',
    'NEEDS_CORRECTIVE': '当前验证发现产品问题，需要修正。',
    'BLOCKED': '当前验证受阻，请先处理原 owner 给出的原因。',
    'INVALID_EVIDENCE': '证据不完整或无效，不能据此宣布通过。',
    'INTERRUPTED': '验证执行中断；需按原 recovery policy 处理。',
}


def _human_submission(runtime, source_ref):
    """Inspect only actual Port locations and verify original Human provenance."""
    if source_ref is None: return None
    path = Path(source_ref['ref']).resolve()
    root = runtime.human_decision_port.root.resolve()
    require(path.parent in {root / 'receipts', root / 'interaction-traces'}, 'HUMAN_PORT_SOURCE_REQUIRED')
    value = json.loads(read_ref(source_ref))
    envelope = value.get('envelope', value.get('human_input'))
    require(isinstance(envelope, dict), 'HUMAN_ENVELOPE_REQUIRED')
    from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
    from aipe_vnext_m2.gates.human_decision import normalize_decision
    context = envelope['decision_context']
    reader = CodexHumanDecisionAdapter._for_retained_boundary(runtime, context['platform_boundary'])
    require(sum(x == envelope['observed_user_turn'] for x in reader._extract_observations(context)) == 1,
            'HUMAN_SOURCE_NOT_VERIFIED')
    trace = envelope['normalization_trace']
    require(trace == normalize_decision(envelope['observed_user_turn']['raw_human_input'],
            interpretation=trace.get('agent_interpretation')), 'HUMAN_TRACE_MISMATCH')
    applied = False
    if value.get('status') == 'APPLIED':
        from aipe_vnext_m2.gates.transaction_completeness import inspect_persisted_formal_boundaries
        applied = any(Path(p).resolve() == path for p, _ in inspect_persisted_formal_boundaries(runtime))
        require(applied, 'FORMAL_APPLICATION_NOT_VERIFIED')
    return {'received': trace.get('normalized_decision'), 'applied': applied,
            'candidate': context['candidate_ref'], 'source': source_ref,
            'admission': value.get('admission', value.get('progression', {}).get('admission')),
            'raw': value}


def collect(role, *, scope, need=None, validation_ref=None, required_refs=(),
            risk_requests=(), human_source=None):
    from aipe_vnext_m2.production.validation_evidence import context_consumption
    require(type(role) is RoleExecution, 'ISSUED_ROLE_REQUIRED')
    with context_consumption(role):
        return _collect(role,scope=scope,need=need,validation_ref=validation_ref,
            required_refs=required_refs,risk_requests=risk_requests,human_source=human_source)


def _collect(role, *, scope, need=None, validation_ref=None, required_refs=(),
             risk_requests=(), human_source=None):
    """Fresh owner reads; caller supplies locators, never outcome/decision facts."""
    require(type(role) is RoleExecution, 'ISSUED_ROLE_REQUIRED')
    require(isinstance(scope, str) and bool(scope.strip()), 'STATUS_SCOPE_REQUIRED')
    current = role.refreshed()
    working = current._fresh()
    identity = subject(current)
    from aipe_vnext_m2.inspection.current_issues import current_issue_view
    from aipe_vnext_m2.production import human_risk
    from aipe_vnext_m2.production.execution_admission import admit, FinalAdmissionRejected
    from aipe_vnext_m2.production.progression import active_gate
    root = current.descriptor()['domain_roots']['evidence']
    issues = current_issue_view(root, current_subject=identity, required_refs=required_refs).to_dict()
    question = current.classify(need) if need is not None else None
    unknowns = []
    validation = None;completion=None
    if validation_ref is not None:
        try:
            record = read_record(validation_ref)
            require(record['kind'] in {'VALIDATION_RESULT', 'AUDIT_JUDGEMENT'}, 'VALIDATION_OWNER_RECORD_REQUIRED')
            require(record['subject'] == identity, 'STATUS_VALIDATION_SUBJECT_STALE')
            validation = record
            if record['kind']=='VALIDATION_RESULT':
                from aipe_vnext_m2.production.validation_evidence import completion_view
                completion=completion_view(current,validation_ref,request_value=record['payload']['request'],
                    input_identity=record['payload']['attempt']['input_identity'])
        except (ValueError, OSError, KeyError, TypeError) as exc:
            unknowns.append({'kind': 'EVIDENCE', 'class': 'HARD', 'source': validation_ref,
                             'reason': str(exc), 'scope': 'FORMAL_VALIDATION'})
    risks = []
    for item in risk_requests:
        try:
            snapshot = human_risk.snapshot(current, item['finding_ref'], item['boundary'])
            acceptance = (human_risk.acceptance_view(current, item['decision_id'], boundary=item['boundary'],
                          finding_ref=item['finding_ref']).to_dict() if item.get('decision_id') else None)
            decision_row = next((row for row in human_risk.governance_decisions(current._working.runtime)
                                 if row['decision_id'] == item.get('decision_id')), None)
            risks.append({'decision_source': decision_row,
                          'declared_expiry': decision_row['decision_payload'].get('governance', {}).get('expires_at') if decision_row else None,
                          'snapshot': snapshot, 'acceptance': acceptance,
                          'source': item['finding_ref'], 'issue_state': 'CURRENT_OPEN',
                          'unverified': snapshot['profile'].get('validation_not_performed'),
                          'unknowns': snapshot['profile'].get('unknowns'),
                          'reevaluate': 'subject/candidate/source/boundary/expiry changed'})
        except (ValueError, OSError, KeyError, TypeError) as exc:
            unknowns.append({'kind': 'EVIDENCE', 'class': 'HARD', 'source': item,
                             'reason': str(exc), 'scope': 'RISK_ACCEPTANCE'})
    try: admission = admit(current._working.runtime, 'B2_STATUS_READ', expected_candidate=identity['candidate_ref'])
    except FinalAdmissionRejected as exc: admission = exc.result
    try: human = _human_submission(current._working.runtime, human_source)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        human = None
        unknowns.append({'kind': 'AUTHORITY', 'class': 'HARD', 'source': human_source,
                         'reason': str(exc), 'scope': 'HUMAN_DECISION'})
    again = current_issue_view(root, current_subject=identity, required_refs=required_refs).to_dict()
    require(again == issues and current._fresh() == working, 'B2_OWNER_SOURCES_CHANGED_DURING_READ')
    d = current.descriptor()
    value = {'subject': identity, 'candidate': identity['candidate_ref'], 'scope': scope,
             'role': d['role_id'], 'stage': working['current_stage'],
             'gate': active_gate(current._working.runtime), 'question': question,
             'validation': validation, 'completion':completion, 'issues': issues, 'risks': risks,
             'admission': admission, 'human_submission': human,
             'working_identity': canonical_hash(working), 'working_relevant_generation': relevant_generation(working),
             'unknowns': unknowns,
             'sources': {'working': working['convention_context']['assembly_source_manifest'],
                         'issues': {'owner': 'current_issue_view', 'root': root,
                                    'generation': issues['generation'], 'refs': issues['source_refs']},
                         'question': {'owner': 'RoleExecution.classify', 'identity': question.get('question_identity') if question else None},
                         'validation': {'owner': 'validation_evidence.read_record', 'ref': validation_ref},
                         'risk': {'owner': 'human_risk.snapshot/acceptance_view', 'requests': list(risk_requests)},
                         'admission': {'owner': 'execution_admission.admit', 'boundary': admission['boundary']},
                         'human': {'owner': 'HumanDecisionPort', 'ref': human_source}},
             'freshness': 'CURRENT_AT_READ', 'execution_authorization': False}
    value['identity'] = _identity(value)
    return value


def current_view(role, *, scope, **query):
    try:
        return project(collect(role, scope=scope, **query))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        return project({'scope': scope, 'freshness': 'UNKNOWN', 'stale_reason': str(exc),
                        'issues': None, 'sources': {'read_error': str(exc)},
                        'unknowns': [{'kind': 'AUTHORITY', 'class': 'HARD', 'scope': 'CURRENT_OWNER_READ', 'reason': str(exc)}]})


def _identity(value):
    # evaluated_at is observational; it is not a new authority identity.
    copy = json.loads(json.dumps(value))
    copy.pop('identity', None)
    copy.pop('refresh', None)
    if copy.get('admission'): copy['admission'].pop('evaluated_at', None)
    return canonical_hash(copy)


def _relevant_facts(raw):
    """Compare scoped facts, not a second global digest or full source inventory."""
    issues = raw.get('issues') or {}
    admission = raw.get('admission') or {}
    return {**{k: raw.get(k) for k in ('subject', 'candidate', 'role', 'stage', 'scope',
             'working_relevant_generation', 'question', 'validation', 'risks')},
            'unknowns': [u for u in raw.get('unknowns', []) if u.get('kind') != 'INFORMATIONAL'],
            'counts': {k: (issues.get('severity_counts') or {}).get(k) for k in ('P1', 'P2')},
            'issues': {k: issues.get(k) for k in ('status', 'current_open',
                       'current_closed', 'current_open_p1_count', 'current_open_p2_count')},
            'admission': {k: admission.get(k) for k in ('permitted', 'boundary', 'reason_codes')}}


def refresh_view(previous, role, **query):
    """Invalidate the old view, then show verified new facts without a global STOP."""
    try:
        fresh = collect(role, **query)
        changed = fresh['identity'] != previous.get('identity')
        relevant = _relevant_facts(fresh) != _relevant_facts(previous)
        fresh['refresh'] = {'previous_current': not changed,
                            'previous_integrity': previous.get('identity') == _identity(previous),
                            'relevant_change': relevant, 'display_or_history_change': changed and not relevant,
                            'old_result_may_authorize_execution': False}
        fresh['identity'] = _identity(fresh)
        return project(fresh)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        return project({**previous, 'freshness': 'STALE', 'stale_reason': str(exc),
                        'unknowns': [{'kind': 'AUTHORITY', 'class': 'HARD', 'scope': 'CURRENT_OWNER_READ', 'reason': str(exc)}]})


def unknown_classification(raw):
    items = []
    for item in raw.get('unknowns', []):
        kind = item.get('kind') if item.get('kind') in {'AUTHORITY', 'EVIDENCE', 'COMPATIBILITY', 'INFORMATIONAL'} else 'AUTHORITY'
        items.append({**item, 'kind': kind, 'class': {'AUTHORITY': 'HARD', 'EVIDENCE': 'HARD',
                     'COMPATIBILITY': 'GUARDED', 'INFORMATIONAL': 'ADVISORY'}[kind]})
    issues = raw.get('issues') or {}
    counts = issues.get('severity_counts') or {}
    if raw.get('freshness') != 'CURRENT_AT_READ':
        items.append({'kind': 'AUTHORITY', 'class': 'HARD', 'scope': 'CURRENT_OWNER_READ', 'reason': 'CURRENT_SOURCE_UNVERIFIED'})
    if issues.get('status') != 'COMPLETE' or any(type(counts.get(k)) is not int for k in ('P1', 'P2')):
        items.append({'kind': 'EVIDENCE', 'class': 'HARD', 'scope': 'FORMAL_ISSUE_HISTORY', 'reason': 'REQUIRED_HISTORY_OR_COUNTS_UNKNOWN'})
    elif type(counts.get('P3')) is not int:
        items.append({'kind': 'INFORMATIONAL', 'class': 'ADVISORY', 'scope': 'P3_DISPLAY_COUNT', 'reason': 'DISPLAY_COUNT_UNAVAILABLE'})
    admission = raw.get('admission') or {}
    for reason in admission.get('reason_codes', []):
        if reason in {'E2_MANDATORY_GATE_OPEN', 'E2_UNRESOLVED_HUMAN_OBLIGATION', 'E2_RISK_ACCEPTANCE_REQUIRED_OR_STALE', 'E2_NON_WAIVABLE_CURRENT_ISSUE'}: continue
        if reason == 'E2_CURRENT_VALIDATION_EVIDENCE_REQUIRED':
            items.append({'kind': 'EVIDENCE', 'class': 'GUARDED', 'scope': admission.get('boundary'), 'reason': reason})
        else:
            kind = 'EVIDENCE' if reason in {'E2_INVALID_EVIDENCE', 'E2_INVALID_CLOSURE_EVIDENCE', 'E2_VALIDATION_RECOVERY_OR_EVIDENCE_REQUIRED', 'E2_UNKNOWN_EXTERNAL_EFFECT'} else 'AUTHORITY'
            items.append({'kind': kind, 'class': 'HARD', 'scope': admission.get('boundary'), 'reason': reason})
    compatibility = raw.get('compatibility')
    if compatibility and compatibility.get('status') != 'COMPATIBLE':
        items.append({'kind': 'COMPATIBILITY', 'class': 'GUARDED', 'scope': 'FORMAL_VALIDATION',
                      'reason': compatibility.get('status', 'UNKNOWN'), 'human_option': 'EXPLICIT_NON_AUTHORITATIVE_EXPLORATION'})
    return items


def _accepted_p2(raw):
    """Read the original final owner's scoped acceptance, never recompute eligibility."""
    admission = raw.get('admission') or {}
    issues = raw.get('issues') or {}
    count = issues.get('current_open_p2_count')
    if not admission.get('permitted') or type(count) is not int or count <= 0:
        return False
    if admission.get('boundary') != 'CONTINUE_DESIGN': return False
    for scoped in (admission.get('facts') or {}).get('scopes', []):
        if (scoped.get('subject') == raw.get('subject') and scoped.get('accepted')
                and scoped.get('issues', {}).get('current_open') == issues.get('current_open')):
            return True
    return False


def next_action(raw):
    """Presentation ordering only; final owner still checks every actual action."""
    issues = raw.get('issues') or {}
    validation = raw.get('validation') or {}
    payload = validation.get('payload', {})
    code = payload.get('unified_outcome', {}).get('outcome_code')
    q = raw.get('question') or {}
    admission = raw.get('admission') or {}
    reasons = admission.get('reason_codes', [])
    known_interactions = {'E2_MANDATORY_GATE_OPEN', 'E2_UNRESOLVED_HUMAN_OBLIGATION',
                          'E2_CURRENT_VALIDATION_EVIDENCE_REQUIRED', 'E2_RISK_ACCEPTANCE_REQUIRED_OR_STALE'}
    if not admission.get('permitted') and (not reasons or any(r not in known_interactions for r in reasons)):
        return 'STOP_BLOCKED'
    if any(u['kind'] in {'AUTHORITY', 'EVIDENCE'} and u['class'] == 'HARD' for u in unknown_classification(raw)):
        return 'STOP_BLOCKED'
    # Authority/evidence UNKNOWN and P1 remain hard; optional display counts do not.
    if (raw.get('freshness') != 'CURRENT_AT_READ' or issues.get('status') != 'COMPLETE'
            or any(type(issues.get('severity_counts', {}).get(k)) is not int for k in ('P1', 'P2'))
            or issues.get('current_open_p1_count') != 0
            or (code is not None and code not in OUTCOMES)
            or payload.get('failure_classification') == 'UNCLASSIFIED'
            or code in {'INVALID_EVIDENCE', 'INTERRUPTED'}):
        return 'STOP_BLOCKED'
    if raw.get('gate') or 'E2_UNRESOLVED_HUMAN_OBLIGATION' in reasons or 'E2_MANDATORY_GATE_OPEN' in reasons or q.get('action') in {'MUST_ASK_HUMAN', 'ASK_HUMAN', 'NEEDS_HUMAN_RISK_DECISION'} or code == 'NEEDS_HUMAN_DECISION':
        return 'ASK_HUMAN'
    if q and q.get('action') not in QUESTION_ACTIONS: return 'STOP_BLOCKED'
    if any(u['kind'] == 'COMPATIBILITY' for u in unknown_classification(raw)): return 'ASK_HUMAN'
    if code == 'BLOCKED': return 'STOP_BLOCKED'
    if raw.get('role') == 'CORRECTIVE':
        return 'RUN_INDEPENDENT_REVIEW' if code in {'SUCCESS', 'SUCCESS_WITH_CONCERNS'} else 'RUN_VALIDATION'
    if _accepted_p2(raw):
        # human_risk.acceptance_view binds an exact boundary; no scope hierarchy.
        return 'CONTINUE' if raw.get('scope') == admission['boundary'] else 'STOP_BLOCKED'
    if code == 'NEEDS_CORRECTIVE' or issues.get('current_open_p2_count', 0) > 0:
        return 'RUN_CORRECTIVE'
    if code is None: return 'RUN_VALIDATION'
    if not admission.get('permitted'): return 'STOP_BLOCKED'
    return 'CONTINUE'


def project(raw):
    """Pure renderer for collected facts or explicitly synthetic fixture data.

    It cannot verify caller dictionaries; public current reads use collect/refresh.
    Every result remains a projection with execution_authorization=False.
    """
    action = next_action(raw)
    # Exploration envelopes are never treated as formal validation records.
    if (raw.get('validation') or {}).get('mode') == 'EXPLORATORY':
        raw = {**raw, 'validation': None, 'unknowns': [*raw.get('unknowns', []),
               {'kind': 'EVIDENCE', 'class': 'HARD', 'scope': 'FORMAL_VALIDATION', 'reason': 'EXPLORATION_IS_NOT_FORMAL_EVIDENCE'}]}
        action = next_action(raw)
    payload = (raw.get('validation') or {}).get('payload', {})
    original = payload.get('unified_outcome', {}).get('outcome_code')
    q = raw.get('question') or {}
    question = q.get('question') or {}
    human = raw.get('human_submission') or {}
    status = 'STALE' if raw.get('freshness') != 'CURRENT_AT_READ' else 'BLOCKED' if action == 'STOP_BLOCKED' else 'WAITING_HUMAN' if action == 'ASK_HUMAN' else 'SCOPED_STATUS'
    message = OUTCOME_TEXT.get(original, '当前范围尚无完整验证结论。')
    if human.get('received') == 'ACCEPT':
        message = ('原 Human 接受已由 owner 应用；当前推进资格仍须重查。' if human.get('applied') else
                   '已收到 Human 接受，但当前尚未推进。')
    if payload.get('failure_classification') == 'ENVIRONMENT_TOOL_CAPABILITY_LIMITATION':
        message = '当前环境能力不足，尚不能完成验证；不等于产品失败。'
    accepted = _accepted_p2(raw)
    boundary = (raw.get('admission') or {}).get('boundary', 'CURRENT_OWNER_BOUNDARY_UNAVAILABLE')
    scope_mismatch = accepted and raw.get('scope') != boundary
    if action == 'CONTINUE' and accepted: message = '当前 P2 仍 OPEN；原 owner 已认可 CONTINUE_DESIGN 的风险接受，仅可在该精确边界继续。修复可按 Human 决定延期。'
    if scope_mismatch:
        message = ('当前 P2 仍 OPEN；Human 已接受的风险范围仅为 ' + boundary +
                   '；当前请求范围为 ' + str(raw.get('scope')) +
                   '，该 acceptance 不覆盖当前 scope。发布就绪尚未评估（NOT_EVALUATED），'
                   '不能据此解释为当前范围的继续或发布授权；请由对应原 owner 评估准入。')
    if action == 'STOP_BLOCKED': message = '当前指定范围的正式动作受阻或未验证；仍可查看来源、解释原因与讨论后续选择。' + message
    issues = raw.get('issues') or {}
    reasons = (raw.get('admission') or {}).get('reason_codes', [])
    blocked_scope = {'subject': raw.get('subject'), 'boundary': boundary, 'display_scope': raw.get('scope'),
                     'reasons': reasons} if not (raw.get('admission') or {}).get('permitted') else None
    if scope_mismatch:
        blocked_scope = {'subject': raw.get('subject'), 'boundary': raw.get('scope'),
                         'display_scope': raw.get('scope'), 'accepted_boundary': boundary,
                         'reasons': [*reasons, 'REQUESTED_SCOPE_NOT_COVERED_BY_ACCEPTANCE']}
    if blocked_scope is None and action in {'STOP_BLOCKED', 'ASK_HUMAN', 'RUN_CORRECTIVE'}:
        blocked_scope = {'subject': raw.get('subject'), 'boundary': 'CURRENT_VALIDATION_OR_DECISION',
                         'display_scope': raw.get('scope'), 'reasons': [action]}
    facts = {'subject': raw.get('subject'), 'candidate': raw.get('candidate'), 'scope': raw.get('scope'),
             'freshness': raw.get('freshness', 'UNKNOWN'), 'original_outcome': original,
             'issue_counts': issues.get('severity_counts'), 'risk_stays_open': bool(raw.get('risks')),
             'recommendation': question.get('recommendation', 'NO_RECOMMENDATION'),
             'question_action': q.get('action'), 'admission_reasons': reasons,
             'human_received': human.get('received'), 'human_applied': human.get('applied', False),
             'corrective_owner': 'ORIGINAL_PRODUCER', 'corrective_completion_is_closure': False,
             'error_kind': ('PRODUCT_ERROR' if payload.get('failure_classification') == 'PRODUCT_BEHAVIOR_FAILURE'
                            else 'ENVIRONMENT_LIMITATION' if payload.get('failure_classification') == 'ENVIRONMENT_TOOL_CAPABILITY_LIMITATION'
                            else 'EXECUTION_ERROR_UNCLASSIFIED' if any(str(d).startswith('RUNNER_EXCEPTION:') for d in payload.get('unified_outcome', {}).get('diagnostics', []))
                            else payload.get('failure_classification') or 'NONE_OR_UNKNOWN'),
             'human_source_candidate': human.get('candidate'),
             'release_readiness': 'NOT_EVALUATED', 'execution_authorization': False,
             'unknowns': unknown_classification(raw), 'risk_continuation': accepted and not scope_mismatch,
             'role': raw.get('role'), 'current_stage': raw.get('stage'), 'current_operation': 'READ_STATUS',
             'blocked_scope': blocked_scope, 'project_global_blocked': False,
             'available_read_only_actions': ['查看已核验来源', '解释当前限制', '讨论明确的探索选择'],
             'allowed_scope': 'READ_ONLY_INTERACTION; any actual effect requires its existing owner',
             'refresh': raw.get('refresh')}
    view = interaction_view(stage=raw.get('stage') or '阶段未知', goal='读取当前范围的真实状态',
        doing='本次只读取状态，未启动验证或独立核验',
        status=status, result=message, blocked=action == 'STOP_BLOCKED',
        human_action_required=action == 'ASK_HUMAN', question=question or None,
        reason=message if scope_mismatch else '; '.join(reasons) or raw.get('stale_reason', ''), owner=raw.get('role'),
        next_action=action, scope=raw.get('scope'), candidate=raw.get('candidate'),
        refs=[raw.get('sources', {})])
    view['level1']['stage'] = '当前阶段：' + str(raw.get('stage') or '未知')
    for level in view.values(): level['facts'] = json.loads(json.dumps(facts))
    view['level2'].update(available_actions=question.get('options', []),
                          prior_decisions=q.get('decision_refs', []), prior_conventions=q.get('convention_refs', []),
                          risks=raw.get('risks', []), issues=issues,
                          next_authority=('HUMAN' if action == 'ASK_HUMAN' else 'INDEPENDENT_REVIEWER' if action == 'RUN_INDEPENDENT_REVIEW' else 'VALIDATION' if action == 'RUN_VALIDATION' else 'ORIGINAL_PRODUCER' if action == 'RUN_CORRECTIVE' else 'EXISTING_OWNER'),
                          why_human=question.get('why_this_matters'))
    view['level3'].update(raw_owner_state=raw, source_identity=raw.get('identity'), sources=raw.get('sources'))
    from .outcome_projection import project as scoped_outcome
    dimensions=scoped_outcome(raw)
    dimensions['next_action']=action
    for level in view.values():level['dimensions']=json.loads(json.dumps(dimensions))
    assert action in dict(NEXT)
    return view
