"""Small read-only product entry. Selection is never an execution capability."""
import importlib
import json
from pathlib import Path

from .interaction import routing, bootstrap, state
from .production.progression import WorkingContext, active_gate

OPERATIONS = {
    'PROJECT_BOOTSTRAP': 'bootstrap', 'PROJECT_CONTINUE': 'status',
    'REQUIREMENT_WORK': 'planning', 'IMPLEMENT': 'implementation',
    'VALIDATE': 'validation', 'CORRECT': 'corrective',
    'INDEPENDENT_REVIEW': 'review', 'AUDIT': 'review',
    'DECIDE': 'decision', 'RISK_DECIDE': 'risk', 'STATUS': 'status',
    'NEXT_ACTION': 'status',
}
NEXT_CAPABILITY = {'RUN_VALIDATION': 'validation', 'RUN_CORRECTIVE': 'corrective',
                   'RUN_INDEPENDENT_REVIEW': 'review', 'ASK_HUMAN': 'decision'}


def product(root=None):
    root = Path(root) if root else Path(__file__).resolve().parents[3]
    return json.loads((root / 'manifests/aipe-product.json').read_text())


def capability(name, *, hosts=None, root=None):
    """Discover the shipped callable and explicit host supply; never issue a role."""
    item = product(root)['capabilities'][name]
    missing = []
    try:
        module, member = item['entry'].split(':')
        value = importlib.import_module(module)
        for part in member.split('.'): value = getattr(value, part)
        if not callable(value): missing.append(item['entry'])
    except (ImportError, AttributeError):
        missing.append(item['entry'])
    if item['host'] and not callable((hosts or {}).get(item['host'])):
        missing.append(item['host'])
    return {'name': name, 'entry': item['entry'], 'missing': missing,
            'available': not missing, 'execution_authorization': False,
            'note': 'Callable presence is not owner admission or Reviewer independence.'}


def recover(runtime, *, role=None, scope='CONTINUE_DESIGN', **query):
    """Read existing current owners; there is no checkpoint or resume store."""
    working = WorkingContext(runtime).execution_snapshot()
    manifest = working['convention_context']['assembly_source_manifest']
    if role is not None and role._working.runtime is not runtime:
        raise ValueError('B3_ROLE_RUNTIME_MISMATCH')
    view = state.current_view(role, scope=scope, **query) if role is not None else None
    candidate = runtime.repository.read(runtime.candidate_id)
    if WorkingContext(runtime)._assembly_source_manifest() != manifest:
        raise ValueError('B3_OWNER_SOURCES_CHANGED_DURING_READ')
    return {'current_objective': {'intent': candidate['intent'], 'scope': candidate['scope']},
            'current_candidate': manifest['candidate_ref'],
            'current_stage': working['current_stage'],
            'completed_stage': {'accepted_decision_facts': working['prior_accepted_decisions'],
                                'note': 'Historical accepted facts; current applicability is in active_decisions.'},
            'active_decisions': working['decision_context']['applicable_active_decisions'],
            'current_gate': active_gate(runtime), 'working': working, 'view': view,
            'blockers': view['level1']['facts']['blocked_scope'] if view else 'ROLE_SCOPE_NOT_BOUND',
            'next_action': view['level1']['next_action_code'] if view else 'ASK_HUMAN',
            'source_identity': manifest, 'execution_authorization': False}


def route(text, *, project_root, runtime=None, role=None, scope='CONTINUE_DESIGN',
          hosts=None, **query):
    """Consume B1 parsing and B2 projection. Actual effects stay at original owners."""
    intent = routing.resolve_intent(text)
    result = {'intent': intent, 'execution_authorization': False, 'executed': False}
    current = None
    if runtime is None:
        from .product_recovery import recover_project
        current = recover_project(project_root, scope=scope)
        result['recovered'] = current
    if intent['operation'] == 'STOP':
        return {**result, 'next_action': 'STOP_BLOCKED', 'capability': None}
    if intent['operation'] is None:
        return {**result, 'next_action': 'ASK_HUMAN', 'capability': None,
                'message': '请明确当前意图；组合请求继续按 B1 有界计划逐步处理。'}
    name = OPERATIONS[intent['operation']]
    if runtime is not None:
        try:
            current = recover(runtime, role=role, scope=scope, **query)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            return {**result, 'next_action': 'STOP_BLOCKED', 'capability': None,
                    'message': '当前 authority 来源无法核验，请恢复原 runtime/来源后重读。',
                    'diagnostic': str(exc)}
        result['recovered'] = current
    if current and name == 'status': name = NEXT_CAPABILITY.get(current['next_action'], 'status')
    if name == 'bootstrap':
        result['detection'] = bootstrap.detect_bootstrap(project_root,
            human_declaration=intent.get('bootstrap_type'))
    info = capability(name, hosts=hosts)
    missing = list(info['missing'])
    if name not in {'bootstrap', 'package'} and runtime is None: missing.append('live runtime')
    if name in {'implementation', 'validation', 'corrective', 'planning'} and role is None:
        missing.append('issued role for current scope')
    next_action = current['next_action'] if current else intent['next_action']
    if current and current['current_gate'] not in (None, {}, [], 'UNKNOWN'): next_action = 'ASK_HUMAN'
    if name in {'decision', 'risk', 'review', 'bootstrap'}: next_action = 'ASK_HUMAN'
    if missing:
        next_action = 'ASK_HUMAN'
    if current and current['next_action'] == 'STOP_BLOCKED' and (current['current_candidate'] != 'UNKNOWN' or name == 'status'):
        next_action = 'STOP_BLOCKED'
    return {**result, 'capability': {**info, 'missing': missing, 'available': not missing},
            'next_action': next_action,
            'guidance': {'needed': name, 'missing': missing,
                         'can_do': '读取现有材料、解释已核验状态、整理问题或草稿',
                         'cannot_do': '缺少能力时不能声称对应动作已执行或获得 authority',
                         'human_option': '提供原 runtime/所需 provider 或决定延后；独立审核需独立 context'},
            'owner_entry_required': True}


def lifecycle_journey(operation, *, root=None):
    """Product navigation, not an addition to canonical grammar or a mutation API."""
    if operation not in product(root)['lifecycle_operations']:
        raise ValueError('UNSUPPORTED_LIFECYCLE_JOURNEY')
    return {'operation': operation, 'reference': 'docs/lifecycle.md',
            'capability': capability('package', root=root) if operation == 'package' else None,
            'execution_authorization': False, 'live_mutation': False,
            'human_authorization_required': operation in {'install', 'activate', 'release', 'upgrade'}}
