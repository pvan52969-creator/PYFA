"""B2 qualification of a declared combination, before the existing E2 validator.

Support is a pinned source of the versioned contract, never validation truth.
There is no inference, fixture repair, retry, evidence migration or new store.
"""
import inspect
import json
from dataclasses import replace
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.role_authority import require
from aipe_vnext_m2.production.validation_evidence import pin, read_ref
from .grammar import grammar_identity

SCHEMA = 'AIPE_E3_COMPATIBILITY_V1'


def runner_identity(executor):
    require(inspect.isfunction(executor) and executor.__closure__ is None
            and '<' not in executor.__qualname__, 'RUNNER_MODULE_FUNCTION_REQUIRED')
    module = inspect.getmodule(executor)
    require(module is not None and getattr(module, executor.__name__, None) is executor,
            'RUNNER_LOADED_FUNCTION_MISMATCH')
    version = getattr(module, 'B2_RUNNER_VERSION', None)
    require(isinstance(version, str) and bool(version), 'RUNNER_VERSION_REQUIRED')
    source = pin(Path(inspect.getsourcefile(executor)))
    return {'version': version, 'module_path': source['ref'], 'module_sha256': source['sha256'],
            'callable': executor.__qualname__}


def expected_identity(contract):
    # support_ref cannot include its own hash. All semantic contract fields remain.
    return {'version': contract.get('contract_version'),
            'sha256': canonical_hash({k: v for k, v in contract.items()
                                      if k not in {'compatibility', 'source_refs'}}),
            'source_refs': [r for r in contract.get('source_refs', [])
                            if r != contract.get('compatibility', {}).get('support_ref')]}


def _preflight(validation_request, provider, declaration):
    """Return diagnostics only. No provider or validation owner is called here."""
    checks = []
    def check(name, expected, actual, source, remedy):
        passed = actual == expected
        checks.append({'check': name, 'passed': passed, 'expected': expected,
                       'actual': actual, 'source': source,
                       'reason': None if passed else name,
                       'remedy': remedy})
    def read(ref, label):
        try:
            value = json.loads(read_ref(ref))
            require(isinstance(value, dict), 'OBJECT_REQUIRED')
            check(label, 'PIN_VALID', 'PIN_VALID', ref, '使用有明确版本和正确内容摘要的原始制品。')
            return value
        except (ValueError, OSError, KeyError, TypeError) as exc:
            check(label, 'PIN_VALID', type(exc).__name__ + ':' + str(exc), ref,
                  '检查此侧内容与 pin；修复需单独授权和新 generation，保留本次拒绝证据。')
            return {}
    d = declaration if isinstance(declaration, dict) else {}
    r = validation_request.to_dict()
    contract = read(r.get('contract_ref'), 'expected_contract_pin')
    config = contract.get('compatibility', {})
    config = config if isinstance(config, dict) else {}
    check('declaration_schema', SCHEMA, d.get('schema_version'), 'B2 declaration', '补齐明确的兼容声明。')
    check('contract_schema', SCHEMA, config.get('schema_version'), r.get('contract_ref'), '给 versioned contract 增加明确兼容来源。')
    fixture = read(d.get('fixture_ref'), 'fixture_pin')
    support_ref = config.get('support_ref')
    support = read(support_ref, 'support_pin')
    check('support_is_contract_source', True, support_ref is not None and support_ref in contract.get('source_refs', []),
          r.get('contract_ref'), '将明确支持矩阵纳入 contract 的 pinned source_refs。')
    for ref in contract.get('source_refs', []):
        try: read_ref(ref)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            check('contract_source_pin', 'PIN_VALID', str(exc), ref, '恢复原 contract 来源；不得迁移旧证据。')
    try: actual_runner = runner_identity(provider.executor)
    except (ValueError, OSError, TypeError) as exc: actual_runner = {'diagnostic': str(exc)}
    actual = {'fixture': {'version': fixture.get('fixture_version'), 'source': d.get('fixture_ref'),
                          'generation': fixture.get('generation')},
              'runner': actual_runner, 'grammar': {k: v for k, v in grammar_identity().items() if k != 'ref'},
              'expected_contract': expected_identity(contract)}
    for side, version in (('fixture', fixture.get('fixture_version')),
                          ('runner', actual_runner.get('version')),
                          ('grammar', d.get('grammar', {}).get('version') if isinstance(d.get('grammar'), dict) else None),
                          ('expected_contract', contract.get('contract_version'))):
        check(side + '_version_present', True, isinstance(version, str) and bool(version),
              r.get('contract_ref') if side == 'expected_contract' else side, '补齐此侧显式版本；不能推断。')
    check('fixture_metadata', True, fixture.get('fixture_format') == 'AIPE_E3_FIXTURE_V1'
          and type(fixture.get('generation')) is int and fixture['generation'] > 0
          and 'input' in fixture and 'expected' in fixture
          and isinstance(fixture.get('declared_relationship'), str), d.get('fixture_ref'), '补齐 fixture generation、input、expected、声明关系。')
    relation = d.get('relationship')
    check('fixture_relationship', relation, fixture.get('declared_relationship'), d.get('fixture_ref'), '使用 fixture 明确声明的关系。')
    check('support_schema', SCHEMA, support.get('compatibility_format'), support_ref, '更新明确版本的支持声明。')
    check('support_contract', True, support.get('authority_kind') == 'VERSIONED_CONTRACT'
          and support.get('subject') == r.get('subject')
          and d.get('fixture_ref') in support.get('source_refs', []),
          support_ref, '支持矩阵必须沿用 versioned contract 并列出实际 fixture 来源与 runner 字节身份。')
    check('support_generation', support.get('generation'), d.get('support_generation'), support_ref, '重新读取当前 contract 指定的支持矩阵 generation。')
    check('support_generation_present', True, type(support.get('generation')) is int and support['generation'] > 0,
          support_ref, '提供正整数 generation。')
    rows = support.get('relationships', [])
    matches = [row for row in rows if isinstance(row, dict) and row.get('id') == relation] if isinstance(rows, list) else []
    check('known_unique_relationship', 1, len(matches), support_ref, '选择矩阵中唯一且明确支持的 fixture/runner 组合。')
    row = matches[0] if len(matches) == 1 else {}
    for side in actual:
        check(side + '_supported', row.get(side), actual[side], support_ref, '核对 ' + side + ' 侧版本/identity 与支持关系；不要自动兼容。')
    for side in ('runner', 'grammar', 'expected_contract'):
        check(side + '_declaration', actual[side], d.get(side), 'B2 declaration', '声明已过时或不完整；重新读取 ' + side + ' 的实际 identity。')
    check('provider_binding', {'provider_id': provider.provider_id, 'provider_type': provider.provider_type},
          row.get('provider'), support_ref, '支持关系必须绑定实际 provider。')
    check('contract_binding', {'subject': r.get('subject'), 'claim_id': r.get('claim_id')},
          {k: contract.get(k) for k in ('subject', 'claim_id')}, r.get('contract_ref'), '使用当前 subject/claim 的 expected contract。')
    ready = all(c['passed'] for c in checks)
    return {'schema_version': SCHEMA, 'status': 'COMPATIBLE' if ready else 'COMPATIBILITY_REJECTED',
            'checks': checks, 'actual': actual, 'fixture': fixture,
            'source_refs': [r.get('contract_ref'), d.get('fixture_ref'), support_ref],
            'validation_started': False, 'provider_callback_executed': False,
            'product_failure': False, 'execution_authorization': False,
            'message': '兼容资格检查通过；验证仍由原 owner 准入。' if ready else
                       '兼容资格未通过，验证尚未发生。请按 expected / actual 修正对应制品；这不是 Product FAIL。'}


def preflight(validation_request, provider, declaration):
    try:
        return _preflight(validation_request, provider, declaration)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        return {'schema_version': SCHEMA, 'status': 'COMPATIBILITY_REJECTED',
                'checks': [{'check': 'metadata_shape', 'passed': False,
                            'expected': 'complete typed compatibility metadata',
                            'actual': str(exc), 'source': declaration,
                            'reason': 'INVALID_METADATA',
                            'remedy': '修正明确的 metadata 结构；不得推断兼容或自动修 fixture。'}],
                'validation_started': False, 'provider_callback_executed': False,
                'product_failure': False, 'execution_authorization': False,
                'message': '兼容声明不完整或格式不正确，验证尚未发生。'}


def execute_compatible_validation(request, role, *, validation_request, provider, declaration, surface='PRODUCTION'):
    """B2 entry: required declaration, immediate callback fence and postcheck.

    B1 direct E2 entry retains its historical contract; it makes no B2 compatibility
    claim. This entry never falls back to it when qualification is missing.
    """
    from .entry import execute_validation
    first = preflight(validation_request, provider, declaration)
    if first['status'] != 'COMPATIBLE':
        return {'compatibility': first, 'owner_result': None, 'execution_authorization': False}
    calls = []
    observed_checks = []
    def guarded(packet):
        current = preflight(validation_request, provider, declaration)
        observed_checks.append(current)
        require(current == first, 'B2_COMPATIBILITY_CHANGED_BEFORE_CALLBACK')
        calls.append('EXECUTED')
        value = provider.executor({**packet, 'fixture': json.loads(json.dumps(first['fixture']))})
        require(preflight(validation_request, provider, declaration) == first,
                'B2_COMPATIBILITY_CHANGED_DURING_CALLBACK')
        return value
    try:
        result = execute_validation(request, role, validation_request=validation_request,
                                    provider=replace(provider, executor=guarded), surface=surface)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        after = preflight(validation_request, provider, declaration)
        if after == first: raise
        return {'compatibility': {**after, 'provider_callback_executed': bool(calls),
                                  'validation_started': bool(calls), 'e2_attempt_started': None},
                'owner_result': None, 'owner_diagnostic': type(exc).__name__ + ':' + str(exc),
                'execution_authorization': False}
    result['compatibility'] = {**(observed_checks[-1] if observed_checks else first),
                               'provider_callback_executed': bool(calls), 'validation_started': bool(calls),
                               'e2_attempt_started': result['owner_result']['validation_started']}
    result['compatibility']['callback_diagnostic'] = result['owner_result']['unified_outcome']['diagnostics']
    return result


def _experimental_adapter(provider):
    """One bounded adapter shape; no formal compatibility is inferred."""
    from functools import partial
    executor = provider.executor
    function = executor.func if type(executor) is partial else executor
    require(inspect.isfunction(function) and function.__closure__ is None
            and '<' not in function.__qualname__, 'EXPLORATORY_MODULE_FUNCTION_REQUIRED')
    module = inspect.getmodule(function)
    require(module is not None and getattr(module, function.__name__, None) is function,
            'EXPLORATORY_LOADED_FUNCTION_MISMATCH')
    # Bound parameters are data, never runtime/role objects or other capabilities.
    bound = {'args': executor.args, 'kwargs': executor.keywords} if type(executor) is partial else {}
    bound = json.loads(json.dumps(bound, allow_nan=False))
    return {'provider_id': provider.provider_id, 'provider_type': provider.provider_type,
            'function': function.__qualname__, 'source': pin(Path(inspect.getsourcefile(function))),
            'bound_data': bound, 'declared_version': getattr(module, 'B2_RUNNER_VERSION', None)}


def exploration_offer(role, *, validation_request, provider, declaration, input_value, output_root):
    """Read-only proposal, not permission. Show this binding before Human selection."""
    from aipe_vnext_m2.production.role_authority import RoleExecution
    from aipe_vnext_m2.production.validation_evidence import subject
    from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
    from .records import relevant_generation
    require(type(role) is RoleExecution, 'ISSUED_ROLE_REQUIRED')
    current = role.refreshed()
    working = current._fresh()
    identity = subject(current)
    require(validation_request.to_dict()['subject'] == identity, 'EXPLORATORY_SUBJECT_CHANGED')
    d = current.descriptor()
    output = Path(output_root).resolve()
    protected = [current._working.runtime.workspace, Path(__file__).resolve().parents[4],
                 *d['domain_roots'].values(), *d['protected_roots']]
    policy = PathWritePolicy.create([output], map(Path, protected))
    policy.validate_write_target(output)
    compatibility = preflight(validation_request, provider, declaration)
    binding = {'subject': identity, 'working_generation': relevant_generation(working),
               'adapter': _experimental_adapter(provider), 'input': json.loads(json.dumps(input_value, allow_nan=False)),
               'request': validation_request.to_dict(), 'declaration': declaration,
               'compatibility': compatibility, 'output_root': str(output)}
    ident = canonical_hash(binding)
    missing = any(not c['passed'] and (c['check'].endswith('_version_present') or 'metadata' in c['check']
                  or c['check'] in {'declaration_schema', 'known_unique_relationship'}) for c in compatibility['checks'])
    knowledge = 'COMPATIBLE' if compatibility['status'] == 'COMPATIBLE' else 'UNKNOWN' if missing else 'INCOMPATIBLE'
    return {'mode': 'EXPLORATORY', 'request_id': ident, 'binding': binding, 'compatibility_state': knowledge,
            'human_confirmation': '我知道兼容性未验证，仅做探索：' + ident,
            'message': '仅观察本次输出；不作为正式验证，不推进 Gate。确认内容绑定本次输入、adapter和输出位置。',
            'authority_level': 'NON_AUTHORITATIVE', 'execution_authorization': False}


def _exploratory_human(role, offer, interaction_id):
    from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
    from aipe_vnext_m2.production.progression import active_gate
    runtime = role._working.runtime
    adapter = runtime._codex_decision_adapter
    require(type(adapter) is CodexHumanDecisionAdapter and adapter.runtime is runtime,
            'EXPLORATORY_HUMAN_PROVENANCE_REQUIRED')
    turns = (adapter._observations(adapter.port.active_context()) if active_gate(runtime)
             else adapter.working_observations())
    require(bool(turns), 'EXPLORATORY_EXPLICIT_HUMAN_REQUIRED')
    observed = max(turns, key=lambda t: t['ordering_identity'])
    require(observed['interaction_id'] == interaction_id
            and observed['raw_human_input'] == offer['human_confirmation'],
            'EXPLORATORY_EXACT_HUMAN_SELECTION_REQUIRED')
    return observed


def execute_exploratory(role, *, validation_request, provider, declaration, input_value,
                        output_root, human_interaction_id):
    """Explicit Human-only observation; never calls the formal validation owner.

    Adapters must be bounded JSON computations. Existing in-process role guards
    apply; this does not sandbox arbitrary Python or authorize external effects.
    """
    from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter
    from aipe_vnext_m2.kernel.commit_fence import mutation
    query = dict(validation_request=validation_request, provider=provider, declaration=declaration,
                 input_value=input_value, output_root=output_root)
    offer = exploration_offer(role, **query)
    observed = _exploratory_human(role, offer, human_interaction_id)
    current = role.refreshed()
    d = current.descriptor()
    root = Path(offer['binding']['output_root'])
    policy = PathWritePolicy.create([root], map(Path, [current._working.runtime.workspace,
        Path(__file__).resolve().parents[4], *d['domain_roots'].values(), *d['protected_roots']]))
    writer = ShadowWriter(root, policy)
    name = 'exploration-' + canonical_hash(observed['provenance_reference']) + '.json'
    result = {'mode': 'EXPLORATORY', 'authority_level': 'NON_AUTHORITATIVE',
              'human_explicitly_requested': True, 'human_source': observed, 'offer': offer,
              'compatibility_state': offer['compatibility_state'],
              'unverified': [c for c in offer['binding']['compatibility']['checks'] if not c['passed']],
              'formal_validation_eligible': False, 'gate_advancement': False,
              'replaces_formal_validation': False, 'automatic_promotion': False,
              'execution_authorization': False, 'observation_state': 'STARTED', 'output': None}
    # Local observation file claims one exact Human turn. It is not an authority
    # record; no formal reader accepts this envelope. A crash never auto-replays.
    with current._working.runtime._codex_decision_adapter._interaction_lock(), mutation():
        require(not (root / name).exists(), 'EXPLORATORY_TURN_ALREADY_USED')
        require(exploration_offer(current, **query) == offer, 'EXPLORATORY_INPUT_CHANGED')
        require(_exploratory_human(current, offer, human_interaction_id) == observed, 'EXPLORATORY_HUMAN_CHANGED')
        writer.write_text(Path(name), json.dumps(result, ensure_ascii=False))
    try:
        with current.activate():
            value = provider.executor(json.loads(json.dumps(offer['binding']['input'])))
            result['output'] = json.loads(json.dumps(value, allow_nan=False))
        require(exploration_offer(current, **query) == offer, 'EXPLORATORY_INPUT_CHANGED_DURING_RUN')
        result['observation_state'] = 'RETURNED'
    except Exception as exc:
        result.update(observation_state='ERROR', diagnostic=type(exc).__name__ + ':' + str(exc))
    writer.write_text(Path(name), json.dumps(result, ensure_ascii=False))
    return result
