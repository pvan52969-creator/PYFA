"""Bounded transient interaction dispatch. No workflow store or resumable token."""
from dataclasses import dataclass
import json

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.production.role_authority import RoleExecution, require
from .routing import resolve_intent
from .grammar import CanonicalRequest
from .bootstrap import detect_bootstrap, complete_bootstrap
from .records import relevant_generation


def _source(runtime):
    w = WorkingContext(runtime).execution_snapshot()
    m = w['convention_context']['assembly_source_manifest']
    return {'subject': m['project_ref'], 'candidate': m['candidate_ref'],
            'generation': relevant_generation(w)}


@dataclass(frozen=True)
class CanonicalInteractionPlan:
    payload_json: str

    def to_dict(self):
        return json.loads(self.payload_json)


def bind_interaction(text, *, runtime=None, detection=None, next_operations=()):
    intent = resolve_intent(text, next_operations=next_operations)
    steps = intent.get('plan', {}).get('ordered_intents') or [{
        'index': 0, 'step_id': canonical_hash({'text': text, 'index': 0}), 'intent': intent,
        'depends_on': [], 'requires_human': intent['next_action'] == 'ASK_HUMAN'}]
    value = {'raw_input': text, 'ordered_intents': steps, 'current_step': 0,
             'next_operations': list(next_operations),
             'source': _source(runtime) if runtime is not None else None,
             'bootstrap_source': detection, 'execution_authorization': False}
    value['plan_id'] = canonical_hash(value)
    return CanonicalInteractionPlan(json.dumps(value, sort_keys=True))


def decision_interaction(runtime):
    """Read the genuine HumanDecisionPort context; never submit from a phrase."""
    current = _source(runtime)
    try:
        context = runtime.human_decision_port.active_context()
    except ValueError as exc:
        return {'status': 'ASK_HUMAN', 'owner': 'HumanDecisionPort', 'reason': str(exc),
                'next_action': 'ASK_HUMAN', 'execution_authorization': False}
    require(context['candidate_ref'] == current['candidate'], 'E3_HUMAN_QUESTION_CANDIDATE_CHANGED')
    return {'status': 'ASK_HUMAN', 'owner': 'HumanDecisionPort', 'next_action': 'ASK_HUMAN',
            'question_ref': {'context_id': context['context_id'], 'gate_id': context['gate_id'],
                             'candidate': context['candidate_ref'], 'source_identity': canonical_hash(context)},
            'reason': 'EXPLICIT_CURRENT_HUMAN_PORT_SUBMISSION_REQUIRED', 'execution_authorization': False}


def run_interaction(plan, *, runtime=None, role=None, validation_request=None, provider=None,
                    implementation=None, iteration_id=None, assertions=()):
    """At most four bounded steps; there is no external 'prior step succeeded' input.

    Each actual effect uses its E1/E2 owner. Bootstrap intake and Human/reviewer
    boundaries stop the call. After clarification/handoff, bind a new plan from
    the fresh runtime; this value cannot be resumed as a capability.
    """
    from .entry import execute_validation, current_interaction
    p = plan.to_dict()
    require(p == bind_interaction(p['raw_input'], runtime=runtime, detection=p['bootstrap_source'],
                                  next_operations=p['next_operations']).to_dict(), 'E3_STALE_OR_TAMPERED_PLAN')
    results = []
    unresolved = [s['index'] for s in p['ordered_intents'] if s['intent']['operation'] is None]
    if unresolved:
        return {'status': 'ASK_HUMAN', 'next_action': 'ASK_HUMAN',
                'reason': 'UNRESOLVED_COMPOSITE_REQUIRES_CLARIFICATION',
                'current_step': 0, 'blocked_by': unresolved, 'results': [],
                'pending_steps': [s['step_id'] for s in p['ordered_intents']],
                'execution_authorization': False}
    for step in p['ordered_intents']:
        index = step['index']
        if runtime is not None:
            require(_source(runtime) == p['source'], 'E3_STALE_PLAN_BEFORE_STEP')
        if p['bootstrap_source'] is not None:
            old = p['bootstrap_source']
            new = detect_bootstrap(old['root'], human_declaration=old.get('human_declaration'))
            require(old == new, 'E3_BOOTSTRAP_CHANGED_REBIND_PLAN')
        op = step['intent']['operation']
        stop = True
        if op == 'PROJECT_BOOTSTRAP':
            require(p['bootstrap_source'] is not None, 'E3_BOOTSTRAP_DETECTION_REQUIRED')
            result = complete_bootstrap(p['bootstrap_source'], intent=p['raw_input'], runtime=runtime,
                                        iteration_id=iteration_id, assertions=assertions)
            # Intake still requires Human scope/authority confirmation. It never
            # silently initializes a project or dispatches the next validator.
        elif op == 'DECIDE':
            require(runtime is not None, 'E3_CURRENT_RUNTIME_REQUIRED')
            result = decision_interaction(runtime)
        elif op == 'INDEPENDENT_REVIEW':
            result = {'status': 'ASK_HUMAN', 'next_action': 'RUN_INDEPENDENT_REVIEW',
                      'reason': 'FORMAL_HANDOFF_AND_INDEPENDENT_CONTEXT_REQUIRED', 'execution_authorization': False}
        elif op == 'VALIDATE':
            require(runtime is not None and type(role) is RoleExecution and role._working.runtime is runtime,
                    'E3_EXISTING_ROLE_OWNER_REQUIRED')
            s = _source(runtime)
            request = CanonicalRequest.create(op, s['subject'], s['candidate'])
            result = execute_validation(request, role, validation_request=validation_request, provider=provider,
                human_intent=p['raw_input'], step_id=step['step_id'], interaction={
                    'plan_id': p['plan_id'], 'ordered_operations': [s['intent']['operation'] for s in p['ordered_intents']],
                    'current_step': index})
            stop = result['owner_result']['unified_outcome']['outcome_code'] != 'SUCCESS'
        elif op == 'IMPLEMENT':
            require(runtime is not None and type(role) is RoleExecution and role._working.runtime is runtime,
                    'E3_EXISTING_ROLE_OWNER_REQUIRED')
            require(role.descriptor()['role_id'] == 'IMPLEMENTATION' and isinstance(implementation, dict), 'E3_IMPLEMENTATION_INPUT_REQUIRED')
            role._fresh()
            path = role.write_text('production', implementation['path'], implementation['content'], decision_need=implementation['decision_need'])
            result = {'status': 'OWNER_WRITE_COMPLETED', 'path': str(path), 'execution_authorization': False}
            stop = False
        elif op in {'STATUS', 'NEXT_ACTION', 'PROJECT_CONTINUE'}:
            require(runtime is not None, 'E3_CURRENT_RUNTIME_REQUIRED')
            result = current_interaction(runtime, {'STATUS': '现在到哪一步了', 'NEXT_ACTION': '下一步做什么', 'PROJECT_CONTINUE': '继续这个项目'}[op])
            stop = False
        else:
            result = {'status': 'ASK_HUMAN', 'next_action': 'ASK_HUMAN',
                      'reason': 'UNRESOLVED_INTENT' if op is None else 'EXPLICIT_EXISTING_OWNER_INTERACTION_REQUIRED',
                      'execution_authorization': False}
        results.append({'step_id': step['step_id'], 'operation': op, 'result': result})
        if stop:
            return {'status': 'STOPPED_AT_OWNER_BOUNDARY', 'current_step': index, 'results': results,
                    'pending_steps': [s['step_id'] for s in p['ordered_intents'][index+1:]],
                    'execution_authorization': False}
    return {'status': 'DISPATCH_COMPLETE', 'current_step': len(results), 'results': results,
            'pending_steps': [], 'execution_authorization': False}
