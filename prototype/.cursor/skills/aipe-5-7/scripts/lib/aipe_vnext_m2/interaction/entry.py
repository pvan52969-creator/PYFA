"""Production/Validation adapters reuse the canonical request and E1/E2 owners."""
from aipe_vnext_m2.production.progression import WorkingContext, active_gate
from aipe_vnext_m2.production.role_authority import RoleExecution, require
from aipe_vnext_m2.production.validation_evidence import subject
from .grammar import CanonicalRequest, production_route, validation_route
from .routing import resolve_intent
from .presentation import interaction_view
from .records import governance_record, execution_prompt, persist_artifact, evidence_link


def current_interaction(runtime, text, *, next_operations=()):
    """STATUS/CONTINUE are read-only. No implicit continuation or runtime replay."""
    working = WorkingContext(runtime).execution_snapshot()
    manifest = working['convention_context']['assembly_source_manifest']
    intent = resolve_intent(text, next_operations=next_operations)
    request = (CanonicalRequest.create(intent['operation'], manifest['project_ref'], manifest['candidate_ref'])
               if intent['operation'] else None)
    waiting = bool(active_gate(runtime)) or intent['next_action'] == 'ASK_HUMAN'
    return {'intent': intent, 'canonical': production_route(request),
            'interaction_plan': intent.get('plan'),
            'working_generation': working['convention_context']['assembly_generation_digest'],
            'view': interaction_view(stage='WAITING_HUMAN' if waiting else working['current_stage'],
                goal='确认当前项目状态与下一步', status=intent['status'], human_action_required=waiting,
                question='请明确本轮动作或进入当前正式决策交互。' if waiting else None,
                next_action='ASK_HUMAN' if waiting else intent['next_action'], candidate=manifest['candidate_ref'],
                reason=intent['reason']), 'execution_authorization': False}


def execute_validation(request, role, *, validation_request, provider, human_intent='VALIDATE', surface='PRODUCTION',
                       step_id=None, interaction=None):
    """Fresh owner admission, never execute from a route token or cached context."""
    require(type(role) is RoleExecution, 'ISSUED_ROLE_REQUIRED')
    require(type(request) is CanonicalRequest and request.operation == 'VALIDATE', 'CANONICAL_VALIDATE_REQUIRED')
    require(surface in {'PRODUCTION', 'VALIDATION'}, 'INTERACTION_SURFACE_INVALID')
    current = role.refreshed()
    require(current.descriptor()['role_id'] == 'VALIDATION', 'VALIDATION_ROLE_REQUIRED')
    working = current._working.execution_snapshot(consumer='VALIDATION')
    identity = subject(current)
    require(request.to_dict()['subject'] == identity['project_ref'] and
            request.to_dict()['candidate'] == identity['candidate_ref'], 'E3_REQUEST_SUBJECT_CHANGED')
    require(validation_request.to_dict()['subject'] == identity, 'E3_VALIDATION_SUBJECT_CHANGED')
    route = (production_route if surface == 'PRODUCTION' else validation_route)(request)
    decisions = [row['decision_id'] for row in working['decision_context']['applicable_active_decisions']]
    governance = governance_record(request, human_intent=human_intent, mode='VALIDATION',
        working=working, role=current, step_id=step_id, interaction=interaction,
        authority_result='PENDING_E2_VALIDATION_ADMISSION', decision_refs=decisions,
        reason='Role verified; E2 must still admit the exact request', next_action='RUN_VALIDATION')
    governance_ref = persist_artifact(current, governance)
    prompt = execution_prompt(request, working, objective='验证当前候选的指定 contract',
        governance_ref=governance_ref, constraints=('Do not mutate validation subject or expected contract',),
        evidence_refs=(validation_request.to_dict()['contract_ref'],))
    prompt_ref = persist_artifact(current, prompt, refs=(governance_ref,))
    # All truth classification and executor preconditions remain in E2.
    from aipe_vnext_m2.production.validation_semantics import derived
    # E2 preserves request metadata in its original evidence. This binds the
    # observation to this prompt/step without re-signing it as an E3 observation.
    bound_request = derived({**validation_request.to_dict(), 'e3_interaction': {
        'binding': prompt['binding'], 'prompt_ref': prompt_ref, 'governance_ref': governance_ref}})
    result = current.validate(bound_request, provider).to_dict()
    refs = [prompt_ref, governance_ref]
    link_ref = None
    if result.get('evidence_ref'):
        link = evidence_link(request, prompt_ref=prompt_ref, governance_ref=governance_ref,
                             owner_evidence_ref=result['evidence_ref'])
        link_ref = persist_artifact(current, link, refs=(*refs, result['evidence_ref']))
        refs.extend((result['evidence_ref'], link_ref))
    code = result['unified_outcome']['outcome_code']
    blocked = code == 'BLOCKED'
    conclusion = governance_record(request, human_intent=human_intent, mode='VALIDATION',
        working=working, role=current, step_id=step_id, interaction=interaction,
        authority_result=result['precondition_result']['status'], decision_refs=decisions,
        evidence_refs=refs, blocked=blocked, reason=result.get('failure_classification') or code,
        next_action='STOP_BLOCKED' if blocked else 'RUN_CORRECTIVE' if code == 'NEEDS_CORRECTIVE' else 'CONTINUE')
    conclusion_ref = persist_artifact(current, conclusion, refs=refs)
    return {'route': route, 'prompt_ref': prompt_ref, 'governance_ref': governance_ref,
            'governance_result_ref': conclusion_ref, 'evidence_ref': result.get('evidence_ref'),
            'evidence_link_ref': link_ref, 'owner_result': result,
            'view': interaction_view(stage='VALIDATION', goal=prompt['objective'], status=code,
                result=code, blocked=blocked, reason=result.get('failure_classification') or code,
                owner=result.get('issue_owner'), next_action=conclusion['next_action'],
                refs=(*refs, conclusion_ref), candidate=identity['candidate_ref']),
            'execution_authorization': False}
