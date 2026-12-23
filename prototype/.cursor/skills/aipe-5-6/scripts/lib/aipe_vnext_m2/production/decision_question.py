"""Question routing from one E1 WorkingContext; never issues Human authority."""
from dataclasses import dataclass, asdict
from typing import Optional

from aipe_vnext_m2.gates.contracts import canonical_hash
from .decision_context import current_decision_context
from .role_authority import AuthorityRejected, require


@dataclass(frozen=True)
class DecisionNeed:
    issue: str
    requested_action: str
    scope: str
    impact: str = 'HIGH'
    reversible: bool = False
    local: bool = False
    blocking: bool = False
    mandatory_gate: bool = False
    authority_escalation: bool = False
    scope_change: bool = False
    requirement_change: bool = False
    decision_change: bool = False
    reconsider: bool = False
    risk_acceptance: bool = False
    requirement_decision_conflict: bool = False
    decision_id: Optional[str] = None
    convention_key: Optional[str] = None
    exact_statement: Optional[str] = None
    question: Optional[dict] = None
    choice: Optional[str] = None
    rationale: Optional[str] = None


def _question(need, decisions, conventions):
    q = need.question
    require(isinstance(q, dict), 'IMPORTANT_QUESTION_REQUIRED')
    for key in ('stakes', 'options', 'recommendation', 'impact', 'reversibility'):
        require(bool(q.get(key)), 'QUESTION_FIELD_REQUIRED:' + key)
    require(isinstance(q['options'], list) and len(q['options']) >= 2, 'QUESTION_OPTIONS_REQUIRED')
    for option in q['options']:
        require(isinstance(option, dict) and all(isinstance(option.get(k), str) and option[k].strip()
                    for k in ('id', 'label', 'pros', 'cons')), 'QUESTION_OPTION_INCOMPLETE')
    ids = [o['id'] for o in q['options']]
    require(len(set(ids)) == len(ids), 'QUESTION_OPTION_ID_COLLISION')
    require(q['recommendation'] in [*ids, 'NO_RECOMMENDATION'], 'QUESTION_RECOMMENDATION_INVALID')
    recommendation = q['recommendation']
    support = q.get('recommendation_support', [])
    verified = []
    if recommendation != 'NO_RECOMMENDATION' and isinstance(support, list):
        label = next(o['label'] for o in q['options'] if o['id'] == recommendation)
        # Exact current owner-projected statements only; existence of a citation
        # alone is not evidence that it supports the proposed option.
        sources = {('DURABLE_DECISION', r['decision_id']): r['decision_payload']['statement'] for r in decisions}
        sources.update({('CONVENTION', r['convention_id']): r['content']['statement'] for r in conventions})
        for ref in support:
            if (isinstance(ref, dict) and set(ref) == {'kind', 'ref'}
                    and isinstance(ref['kind'], str) and isinstance(ref['ref'], str)
                    and sources.get((ref['kind'], ref['ref'])) == label):
                verified.append(dict(ref))
    unsupported = recommendation != 'NO_RECOMMENDATION' and not verified
    if unsupported:
        recommendation = 'NO_RECOMMENDATION'
    return {**q, 'recommendation': recommendation, 'recommendation_support': verified,
        'recommendation_diagnostics': ['UNSUPPORTED_RECOMMENDATION'] if unsupported else [],
        'issue': need.issue, 'why_this_matters': q.get('why_this_matters', q['stakes']),
        'blocking_reason': q.get('blocking_reason', need.issue if need.blocking or need.mandatory_gate else 'NOT_BLOCKING'),
        'related_refs': {'decision': need.decision_id, 'convention_key': need.convention_key},
        'authority': 'RECOMMENDATION_ONLY_NOT_HUMAN_DECISION'}


def classify(role, working, need):
    """No Store scans and no free-text conflict adjudication. Unknowns ask Human."""
    require(isinstance(need, DecisionNeed), 'DECISION_NEED_REQUIRED')
    require(all(isinstance(s, str) and s.strip() for s in (need.issue, need.requested_action, need.scope)), 'DECISION_NEED_IDENTITY_REQUIRED')
    require(need.impact in {'LOW', 'HIGH'}, 'IMPACT_CLASS_REQUIRED')
    for field in ('reversible', 'local', 'blocking', 'mandatory_gate', 'authority_escalation',
                  'scope_change', 'requirement_change', 'decision_change', 'reconsider',
                  'risk_acceptance', 'requirement_decision_conflict'):
        require(type(getattr(need, field)) is bool, 'DECISION_FLAG_MUST_BE_BOOLEAN:' + field)
    role.require_operation('request_human_decision')
    identity = role.descriptor()
    decision = current_decision_context(working).to_dict()
    convention = working['convention_context']; learning = working['learning_context']
    manifest = convention['assembly_source_manifest']
    require(canonical_hash(manifest) == convention['assembly_generation_digest'] == identity['assembly_generation_digest'], 'QUESTION_ASSEMBLY_IDENTITY_MISMATCH')
    require(canonical_hash(decision) == manifest['decision_context_hash'] == identity['decision_context_identity'], 'QUESTION_DECISION_CONTEXT_MISMATCH')
    require(learning['source_view_hash'] == convention['source_view_hash'] == manifest['learning_view_hash'], 'QUESTION_KNOWLEDGE_VIEW_MISMATCH')
    require(learning['assembly_inputs'] == convention['assembly_inputs'], 'QUESTION_TORN_ASSEMBLY')
    require(convention['execution_context']['applicable_artifacts'] == identity['applicable_artifacts'],
            'QUESTION_ARTIFACT_CONTEXT_MISMATCH')
    diagnostics = list(convention['diagnostics'])
    matches = [r for r in decision['applicable_active_decisions'] if
        (need.decision_id is not None and r['decision_id'] == need.decision_id) or
        (need.exact_statement is not None and r['decision_payload']['statement'] == need.exact_statement)]
    conventions = [r for r in convention['conventions'] if
        (need.convention_key is not None and r.get('claim') and r['claim']['key'] == need.convention_key) or
        (need.exact_statement is not None and r['content']['statement'] == need.exact_statement)]
    gate = manifest['gate']
    # Asking an extra question and accepting an OPEN mandatory Gate are different acts.
    # Only an operation requesting Gate passage is blocking here; every response keeps gate_accept=False.
    unresolved = decision['status'] != 'COMPLETE' or bool(decision['unresolved_decisions'])
    authority_change = any((need.mandatory_gate, need.authority_escalation, need.scope_change,
        need.requirement_change, need.decision_change, need.reconsider, need.requirement_decision_conflict))
    if authority_change or unresolved or len(matches) > 1:
        category, action = 'BLOCKING_DECISION', 'MUST_ASK_HUMAN'
    elif need.risk_acceptance:
        category, action = 'HUMAN_RISK_ACCEPTANCE', 'NEEDS_HUMAN_RISK_DECISION'
    elif matches:
        category, action = 'PREVIOUSLY_APPROVED_DECISION', 'INHERIT_DURABLE_DECISION'
    elif conventions:
        category, action = 'KNOWN_PROJECT_CONVENTION', 'INHERIT_CONVENTION'
    elif need.blocking:
        category, action = 'BLOCKING_DECISION', 'MUST_ASK_HUMAN'
    elif need.impact == 'HIGH':
        category, action = 'HIGH_IMPACT_PREFERENCE', 'ASK_HUMAN'
    elif need.local and need.reversible:
        category, action = 'REVERSIBLE_IMPLEMENTATION_CHOICE', 'AI_MAY_DECIDE'
    else:
        category, action = 'BLOCKING_DECISION', 'MUST_ASK_HUMAN'
    if action.startswith('INHERIT_'):
        diagnostics.append({'code': 'QUESTION_SUPPRESSED_BY_EXISTING_AUTHORITY'})
    if action == 'AI_MAY_DECIDE':
        require(bool(need.choice) and bool(need.rationale), 'LOCAL_CHOICE_AND_RATIONALE_REQUIRED')
    question = _question(need, matches if not unresolved else [], conventions if not unresolved else []) if action in {'MUST_ASK_HUMAN', 'ASK_HUMAN', 'NEEDS_HUMAN_RISK_DECISION'} else None
    if question is not None:
        question['related_refs']['requirement_candidate'] = manifest['candidate_ref']
    value = {'decision_class': category, 'action': action, 'question': question,
        'decision_refs': [r['decision_id'] for r in matches] if action == 'INHERIT_DURABLE_DECISION' else [],
        'convention_refs': [r['convention_id'] for r in conventions] if action == 'INHERIT_CONVENTION' else [],
        'diagnostics': diagnostics, 'current_gate': gate, 'gate_accept': False,
        'execution_authorization': False, 'durable_decision_created': False,
        'choice_record': {'choice': need.choice, 'rationale': need.rationale, 'durable': False} if action == 'AI_MAY_DECIDE' else None,
        'role_id': identity['role_id'], 'subject': manifest['candidate_ref'],
        'decision_context_identity': identity['decision_context_identity']}
    value['obligation_binding'] = {'authority_scope':identity['authority_scope'],
        'candidate_ref':identity['candidate_ref'],'decision_context_identity':identity['decision_context_identity'],
        'need':asdict(need),'prior_decision_events':[_decision_authority_identity(r) for r in decision['applicable_active_decisions']]}
    value['question_identity'] = canonical_hash({'subject': value['subject'], 'issue': need.issue,
        'requested_action': need.requested_action, 'scope': need.scope, 'decision_class': category,
        'assembly_generation_digest': identity['assembly_generation_digest']})
    return value


def unresolved_obligations(role, working=None):
    """Resolve signed handoff obligations through the current E1 decision projection."""
    d=role.descriptor();working=working or role._fresh();pending=[]
    for question in [*d.get('inherited_obligations',[]), *(d.get('handoff') or {}).get('open_questions',[])]:
        if question.get('action')!='MUST_ASK_HUMAN':continue
        binding=question.get('obligation_binding')
        require(isinstance(binding,dict),'QUESTION_OBLIGATION_BINDING_REQUIRED')
        if binding['candidate_ref']!=d['candidate_ref'] or binding['authority_scope']!=d['authority_scope']:continue
        require(binding['decision_context_identity']==question['decision_context_identity'], 'QUESTION_CONTEXT_LINEAGE_INVALID')
        need=DecisionNeed(**binding['need'])
        # Mandatory fresh Gate obligations are never satisfied by an ordinary decision.
        decisions=working['decision_context']['applicable_active_decisions']
        matches=[r for r in decisions if (need.decision_id and r['decision_id']==need.decision_id)
            or (need.exact_statement and r['decision_payload']['statement']==need.exact_statement)]
        unresolved=working['decision_context']['status']!='COMPLETE' or bool(working['decision_context']['unresolved_decisions'])
        fresh_authority=any((need.authority_escalation,need.scope_change,need.requirement_change,
            need.decision_change,need.reconsider,need.requirement_decision_conflict))
        old_resolution=bool(matches and fresh_authority and _decision_authority_identity(matches[0]) in binding.get('prior_decision_events',[]))
        if need.mandatory_gate or unresolved or len(matches)!=1 or old_resolution:pending.append(question)
    return pending


def _decision_authority_identity(row):
    return canonical_hash({'source':row['source_authority_ref'],
        'reaffirmations':row['lineage']['reaffirmations']})
