"""Bounded product review projections; no decisions, gates, writes or Host calls.

Pure functions describe supplied snapshots. Only the Session composition compares
fresh reads from the original owners. Neither path issues execution authority.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from .contracts import content_hash, validate_candidate_artifact
from .formal_projection import verify_committed_projection_source
from aipe_vnext_m2.production.meaning_delta import resolve
from aipe_vnext_m2.compatibility.m1_read import (
    read_prd_development_readiness, render_prd_zh_cn,
)

AUTHORITY = 'DERIVED_NON_AUTHORITATIVE_PRODUCT_REVIEW'
CONTENT_CATEGORIES = ('requirements', 'business_rules', 'actors', 'actions',
                      'inputs', 'exceptions', 'acceptance_conditions')
IMPACT_STATES = ('UNCHANGED', 'REQUIRES_UPDATE', 'REQUIRES_REVALIDATION',
                 'SUPERSEDED', 'UNRESOLVED')
MAX_ARTIFACTS = 32
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
_OWNER_BOUND_OBSERVATIONS = object()


def _ref(candidate):
    return {k: candidate[k] for k in ('candidate_id', 'candidate_version', 'candidate_hash')}


def _pointer(token):
    return str(token).replace('~', '~0').replace('/', '~1')


def _bound(reference, candidate):
    if not isinstance(reference, Mapping) or reference.get('candidate_ref') != _ref(candidate):
        raise ValueError('REVIEW_SOURCE_IDENTITY_MISMATCH')
    value = resolve(candidate, reference.get('pointer'))
    if reference.get('value_hash') != content_hash({'value': value}):
        raise ValueError('REVIEW_SOURCE_VALUE_MISMATCH')
    return deepcopy(value)


def _basis(candidate, pointer):
    parts = pointer.split('/')
    if len(parts) >= 3:
        entity = candidate.get(parts[1], {}).get(parts[2].replace('~1', '/').replace('~0', '~'), {})
        if isinstance(entity, Mapping):
            return deepcopy(entity.get('provenance_refs', []))
    return []


def project_current_context(candidate, working, decision_context, *, clause_notes=()):
    """Snapshot interpretation, never natural-language partial decision authority."""
    candidate = validate_candidate_artifact(candidate)
    complete = (decision_context.get('status') == 'COMPLETE' and
                decision_context.get('source_view_identity', {}).get('identity', {}).get('candidate') == _ref(candidate))
    effective = deepcopy(decision_context.get('applicable_active_decisions', [])) if complete else []
    assumptions = [{'label': 'WORKING_ASSUMPTION', 'source': deepcopy(row)}
                   for row in candidate['assumptions']]
    unresolved = deepcopy(decision_context.get('unresolved_decisions', []))
    historical, directions = [], []
    for row in [*working.get('records', []), *working.get('historical_records', [])]:
        if row.get('superseded_by'):
            historical.append({'label': 'HISTORICAL_REFERENCE', 'source': deepcopy(row)})
        elif row.get('kind') in {'open_issue', 'suggestion'}:
            unresolved.append({'label': 'UNRESOLVED', 'source': deepcopy(row)})
        elif row.get('kind') == 'working_assumption':
            assumptions.append({'label': 'WORKING_ASSUMPTION', 'source': deepcopy(row)})
        else:
            directions.append({'label': 'WORKING_INFORMATION', 'source': deepcopy(row),
                               'human_acceptance_inferred': False})
    clauses = []
    for note in clause_notes:
        row = {'label': 'UNRESOLVED', 'authority_class': 'HOST_SEMANTIC_ASSESSMENT',
               'authoritative_partial_supersession': False, 'note': deepcopy(note)}
        try:
            row['current_source_value'] = _bound(note['current_source'], candidate)
            row['source_basis'] = _basis(candidate, note['current_source']['pointer'])
            row['limitation'] = 'EXACT_CURRENT_CONTENT_ONLY; V1_CLAUSE_APPLICABILITY_UNRESOLVED'
        except (KeyError, TypeError, ValueError) as exc:
            row['limitation'] = str(exc)
        clauses.append(row)
    return {'authority_class': AUTHORITY, 'freshness': 'SNAPSHOT_ONLY',
            'candidate_ref': _ref(candidate), 'goal': deepcopy(candidate['intent']),
            'scope': deepcopy(candidate['scope']), 'effective_decisions': effective,
            'decision_status': 'SOURCE_VIEW_COMPLETE' if complete else 'UNRESOLVED',
            'decision_source_identity': deepcopy(decision_context.get('source_view_identity')),
            'decision_lineage': deepcopy(decision_context.get('decision_lineage_refs', [])),
            'decision_diagnostics': deepcopy(decision_context.get('diagnostics', [])),
            'source_decision_refs': deepcopy(candidate['decisions']),
            'assumptions': assumptions, 'unresolved': unresolved,
            'working_directions': directions, 'historical_references': historical,
            'clause_explanations': clauses,
            'limitations': ['WORKING_INFORMATION_IS_NOT_ACCEPTANCE',
                           'NO_AUTHORITATIVE_PARTIAL_SUPERSESSION',
                           'PERSISTED_ASSUMPTIONS_NOT_CLOSED_BY_TEXT_SIMILARITY']}


def project_change_impact(candidate, changes=(), *, artifacts=()):
    """Validate explicit impacts; discovery and unaffected meaning remain Host work."""
    candidate = validate_candidate_artifact(candidate)
    rows = []
    artifact_index = {a['path']: a for a in artifacts}
    for note in changes:
        row = deepcopy(dict(note))
        row.update(authority_class=AUTHORITY, discovery='HOST_ASSISTED',
                   structural_status='UNRESOLVED', synchronization='INCOMPLETE')
        try:
            if row.get('state') not in IMPACT_STATES or row.get('impact') not in {'DIRECT', 'INDIRECT'}:
                raise ValueError('REVIEW_IMPACT_CLASSIFICATION_INVALID')
            row['source_value'] = _bound(row['source'], candidate)
            if not row.get('reason'):
                raise ValueError('REVIEW_IMPACT_REASON_REQUIRED')
            row['structural_status'] = 'BOUND_REFERENCE'
            updates = [artifact_index[p] for p in row.get('updated_artifacts', [])]
            if any(a.get('role') == 'HISTORICAL' or a.get('status') != 'MATCHES_DECLARED_SOURCE'
                   for a in updates):
                raise ValueError('REVIEW_UPDATE_NOT_CURRENT_SOURCE_BOUND')
            if row['state'] == 'UNCHANGED':
                row['synchronization'] = 'PRESERVED_REVALIDATION_NOT_IMPLIED'
            elif row['state'] == 'SUPERSEDED':
                row['synchronization'] = 'HISTORY_RETAINED_NOT_AUTHORITY_OPERATION'
            elif row['state'] == 'REQUIRES_UPDATE' and updates:
                row['synchronization'] = 'LISTED_UPDATE_LINKED_REVALIDATION_PENDING'
            elif row['state'] == 'REQUIRES_REVALIDATION':
                row['synchronization'] = 'REVALIDATION_REQUIRED'
        except (KeyError, TypeError, ValueError) as exc:
            row.update(structural_status='UNRESOLVED', synchronization='INCOMPLETE', diagnostic=str(exc))
        rows.append(row)
    return {'authority_class': AUTHORITY, 'entries': rows,
            'artifacts': deepcopy(list(artifacts)),
            'stale_artifacts': [deepcopy(a) for a in artifacts if a.get('status') in {'STALE', 'UNRESOLVED'}],
            'limitations': ['EXPLICIT_BOUNDED_REFERENCES_ONLY', 'INDIRECT_IMPACT_RECALL_NOT_PROVEN',
                           'UNCHANGED_MEANING_REQUIRES_HOST_JUDGMENT',
                           'NO_AUTOMATIC_GATE_OR_FILE_UPDATE']}


def verify_constraint_evidence(candidate, cases=(), *, prototype=None, _owner_binding=None):
    """Compare finite observations from an original bound prototype browser record.

Generic navigation evidence does not supply business actors/states or form steps.
Missing capture fields stay missing. Caller PASS/executed flags are ignored.
"""
    candidate = validate_candidate_artifact(candidate)
    results = []
    for case in cases:
        row = {'case_id': case.get('case_id'), 'structural_traceability': 'UNRESOLVED',
               'semantic_assessment': {'classification': 'HOST_ASSISTED_UNVERIFIED',
                                       'reason': case.get('semantic_reason')},
               'executed_interaction_evidence': {'status': 'NOT_EXECUTED'},
               'human_review': {'status': 'NOT_ESTABLISHED',
                                'provided_reference': deepcopy(case.get('human_review_ref'))}}
        try:
            for ref in case.get('source_refs', []):
                _bound(ref, candidate)
            if not case.get('source_refs'):
                raise ValueError('CONSTRAINT_SOURCE_REQUIRED')
            row['structural_traceability'] = 'BOUND_REFERENCES'
            if not prototype:
                row['executed_interaction_evidence']['status'] = 'STATIC_ONLY' if case.get('static_refs') else 'NOT_EXECUTED'
                results.append(row)
                continue
            if case.get('prototype_content_hash') != prototype['content_hash'] or prototype['candidate_ref'] != _ref(candidate):
                row['executed_interaction_evidence']['status'] = 'STALE'
                results.append(row)
                continue
            browser = prototype['browser']
            if browser.get('schema_version') != 'AIPE_M2_R6_BROWSER_VALIDATION_V1' or browser.get('browser') != 'CHROME_CDP_HEADLESS':
                raise ValueError('ACTUAL_BROWSER_OBSERVATION_REQUIRED')
            scenario = next(x for x in browser.get('browser_scenarios', [])
                            if x['scenario_id'] == case.get('scenario_id'))
            context = case.get('context', {})
            if not context or any(scenario.get(k) != v for k, v in context.items()):
                raise ValueError('BUSINESS_SCENARIO_CONTEXT_NOT_OBSERVED')
            steps = case.get('step_refs', [])
            if not steps:
                raise ValueError('EXECUTED_STEPS_REQUIRED')
            for pointer in steps:
                if not pointer.startswith(('/browser/browser_observed_interactions/', '/browser/browser_scenario_transitions/')):
                    raise ValueError('EXECUTED_STEP_REFERENCE_INVALID')
                step = resolve(prototype, pointer)
                if (step.get('scenario_id', step.get('destination_scenario_id')) != scenario['scenario_id']
                        or not (step.get('browser_observed') is True or
                                step.get('discovery') in {'BROWSER_SCENARIO_BEHAVIOR', 'BROWSER_RENDERED_CONTROL'})):
                    raise ValueError('STEP_NOT_BOUND_TO_BROWSER_SCENARIO')
            checks = []
            for assertion in case.get('assertions', []):
                pointer = assertion['observation_pointer']
                if not pointer.startswith('/browser/measurements/'):
                    raise ValueError('ACTUAL_OBSERVATION_POINTER_REQUIRED')
                parent = resolve(prototype, pointer.rsplit('/', 1)[0])
                if parent.get('scenario_id') != scenario['scenario_id']:
                    raise ValueError('OBSERVATION_SCENARIO_MISMATCH')
                actual = resolve(prototype, pointer)
                operation = assertion['operation']
                expected = assertion['expected']
                if operation == 'equals':
                    match = type(actual) is type(expected) and actual == expected
                elif operation == 'absence' and isinstance(actual, str) and isinstance(expected, str):
                    match = expected not in actual
                elif operation == 'input_preserved':
                    before_pointer = assertion['before_pointer']
                    if not before_pointer.startswith('/browser/measurements/'):
                        raise ValueError('BOUND_BEFORE_OBSERVATION_REQUIRED')
                    before = resolve(prototype, before_pointer)
                    before_parent = resolve(prototype, before_pointer.rsplit('/', 1)[0])
                    if before_parent.get('scenario_id') != scenario['scenario_id']:
                        raise ValueError('BEFORE_SCENARIO_MISMATCH')
                    match = actual == before == expected
                else:
                    raise ValueError('FINITE_OBSERVATION_PREDICATE_INVALID')
                checks.append({'pointer': pointer, 'operation': operation, 'actual': deepcopy(actual),
                               'expected': deepcopy(expected), 'matches': match})
            if not checks:
                raise ValueError('OBSERVABLE_ASSERTION_REQUIRED')
            fixture = browser.get('test_substitution') or browser.get('evidence_class') == 'FIXTURE_NONAUTHORITATIVE'
            if not fixture and _owner_binding is not _OWNER_BOUND_OBSERVATIONS:
                raise ValueError('ORIGINAL_PROTOTYPE_OWNER_BINDING_NOT_ESTABLISHED')
            status = ('VERIFIED_FIXTURE_OBSERVATION' if fixture else 'VERIFIED_OBSERVATION') if all(x['matches'] for x in checks) else 'CONTRADICTION'
            row['executed_interaction_evidence'] = {'status': status, 'checks': checks,
                'prototype_content_hash': prototype['content_hash'], 'scenario_id': scenario['scenario_id'],
                'scope': 'ONLY_LISTED_STEPS_AND_EXPLICIT_OBSERVABLE_VALUES',
                'authority_class': 'FIXTURE_NONAUTHORITATIVE' if fixture else 'NON_AUTHORITATIVE_BROWSER_OBSERVATION'}
        except (KeyError, TypeError, ValueError, StopIteration) as exc:
            row['executed_interaction_evidence'] = {'status': 'EVIDENCE_INCOMPLETE', 'diagnostic': str(exc)}
        results.append(row)
    return {'authority_class': AUTHORITY, 'cases': results,
            'limitations': ['EXPECTATIONS_REQUIRE_HOST_JUDGMENT', 'NO_UNIVERSAL_BUSINESS_RULE_ENGINE',
                           'GENERIC_BROWSER_PASS_NOT_BUSINESS_PROOF', 'HUMAN_REVIEW_NOT_INFERRED']}


def _content_inventory(candidate):
    inventory = []
    for collection, category in (('capabilities', 'requirements'), ('roles', 'actors'),
                                 ('actions', 'actions'), ('exceptions', 'exceptions')):
        inventory.extend((category, '/' + collection + '/' + _pointer(key)) for key in candidate[collection])
    # Only explicit content fields in the bounded Candidate, not inferred rules.
    def fields(value, pointer):
        if isinstance(value, Mapping):
            for key, item in value.items():
                path = pointer + '/' + _pointer(key)
                category = {'business_rules': 'business_rules', 'inputs': 'inputs',
                            'acceptance': 'acceptance_conditions', 'acceptance_criteria': 'acceptance_conditions'}.get(key)
                if category and item not in (None, '', [], {}):
                    inventory.append((category, path))
                fields(item, path)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                fields(item, pointer + '/' + str(index))
    for section in ('intent', 'capabilities', 'roles', 'actions', 'exceptions', 'traceability_refs'):
        fields(candidate[section], '/' + section)
    return sorted(set(inventory))


def _render_content(candidate, blocks, missing):
    lines = ['# 当前产品定义交接（派生审阅稿）', '', '## 目标与范围', '',
             json.dumps({'goal': candidate['intent'], 'scope': candidate['scope']}, ensure_ascii=False, indent=2)]
    for index, block in enumerate(blocks):
        # The exact source object, including rules/inputs/exceptions, is retained.
        lines += ['', '## ' + block['category'] + ' — ' + block['pointer'],
                  '<!-- source-content:' + str(index) + ' -->',
                  json.dumps(block['value'], ensure_ascii=False, indent=2),
                  '<!-- /source-content:' + str(index) + ' -->']
    lines += ['', '## 内容缺口', '', *['- ' + m for m in missing], '',
              '## 交接边界', '', '工作假设和未决问题见当前上下文；本稿不产生 Human 接受或建设授权。',
              'M1 readiness 与源正文覆盖分别报告；本稿仍需 Host 语义与 Human 审阅。']
    return '\n'.join(lines) + '\n'


def _rendered_coverage(text, blocks):
    gaps = []
    for index, block in enumerate(blocks):
        begin, end = '<!-- source-content:' + str(index) + ' -->', '<!-- /source-content:' + str(index) + ' -->'
        try:
            if text.count(begin) != 1 or text.count(end) != 1:
                raise ValueError('render marker missing or duplicate')
            actual = json.loads(text.split(begin, 1)[1].split(end, 1)[0])
            if content_hash({'value': actual}) != block['value_hash']:
                raise ValueError('rendered source value changed')
        except (ValueError, TypeError) as exc:
            gaps.append('RENDERED_CONTENT_MISSING_OR_CHANGED:' + block['pointer'] + ':' + str(exc))
    return gaps


def _m1_handoff(candidate, blocks):
    # Only an explicit source-bound projection supplies behavior/permission facts.
    supplied = [block for block in blocks if block['category'] == 'requirements'
                and isinstance(block['value'], Mapping) and 'prd_projection' in block['value']]
    diagnostics = []
    if len(supplied) == 1:
        projection = supplied[0]['value']['prd_projection']
        basis = {'candidate_ref': _ref(candidate), 'pointer': supplied[0]['pointer'],
                 'value_hash': supplied[0]['value_hash']}
    else:
        projection = {'goal': deepcopy(candidate['intent'])}
        basis = {'candidate_ref': _ref(candidate), 'pointer': '/intent',
                 'value_hash': content_hash({'value': candidate['intent']})}
        diagnostics.append('M1_PRD_PROJECTION_AMBIGUOUS' if supplied else 'M1_PRD_HOST_SEMANTIC_MAPPING_MISSING')
    readiness = {'status': 'INPUT_INVALID'}
    rendered, render_status = '', 'INPUT_INVALID'
    try:
        readiness = read_prd_development_readiness(projection)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        diagnostics.append('M1_READINESS_INPUT_INVALID:' + type(exc).__name__)
    try:
        rendered = render_prd_zh_cn(projection)
        render_status = 'RENDERED_EXISTING_M1_SECTIONS'
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        # A missing field name is useful; never print arbitrary input payloads.
        field = str(exc.args[0]) if isinstance(exc, KeyError) else type(exc).__name__
        diagnostics.append('M1_RENDER_INPUT_INCOMPLETE:' + field)
    return {'readiness': readiness, 'render_status': render_status,
            'source_basis': basis, 'diagnostics': diagnostics,
            'provenance_authority_verified': False}, rendered


def assemble_definition_handoff(candidate, content_bindings=(), *, baseline=None, prototype=None,
                                 _owner_binding=None):
    """Render exact available source content; missing or unsupported stays explicit."""
    candidate = validate_candidate_artifact(candidate)
    blocks, missing = [], []
    seen = set()
    inventory = _content_inventory(candidate)
    for binding in content_bindings:
        try:
            category, pointer = binding['category'], binding['pointer']
            if category not in CONTENT_CATEGORIES or (category, pointer) in seen:
                raise ValueError('CONTENT_CATEGORY_INVALID_OR_DUPLICATE')
            seen.add((category, pointer))
            value = _bound(binding, candidate)
            if not any(c == category and (p == pointer or p.startswith(pointer + '/'))
                       for c, p in inventory):
                raise ValueError('CONTENT_CATEGORY_SOURCE_NOT_ESTABLISHED')
            if value in (None, '', [], {}):
                raise ValueError('EMPTY_CONTENT_NOT_COMPLETENESS')
            blocks.append({'category': category, 'pointer': pointer, 'value': value,
                           'value_hash': binding['value_hash'], 'basis': _basis(candidate, pointer)})
        except (KeyError, TypeError, ValueError) as exc:
            missing.append('CONTENT_BINDING_INVALID:' + str(exc))
    covered = {(b['category'], b['pointer']) for b in blocks}
    for category in CONTENT_CATEGORIES:
        if not any(c == category for c, _ in covered):
            missing.append('CONTENT_CATEGORY_MISSING:' + category)
    for category, pointer in inventory:
        if not any(c == category and (p == pointer or pointer.startswith(p + '/')) for c, p in covered):
            missing.append('AVAILABLE_SOURCE_NOT_RENDERED:' + category + ':' + pointer)
    if not candidate['intent'] or not candidate['scope']:
        missing.append('GOAL_OR_SCOPE_MISSING')
    blocks.sort(key=lambda b: (b['category'], b['pointer']))
    source_missing = list(missing)
    m1, m1_text = _m1_handoff(candidate, blocks)
    text = m1_text + '\n' + _render_content(candidate, blocks, missing)
    render_missing = _rendered_coverage(text, blocks)
    missing += render_missing
    bound_baseline = bool(_owner_binding is _OWNER_BOUND_OBSERVATIONS and baseline
                          and baseline.get('source_candidate_ref') == _ref(candidate)
                          and baseline.get('lifecycle_policy') == 'Q4_ENABLED'
                          and baseline.get('accepted_prototype') == prototype)
    return {'authority_class': AUTHORITY, 'status': 'PROVISIONAL',
            'content_status': 'MISSING_CONTENT' if missing else 'AVAILABLE_SOURCE_CONTENT_COVERED',
            'semantic_completeness': 'HOST_REVIEW_REQUIRED', 'missing': missing,
            'source_bindings': [{k: deepcopy(v) for k, v in b.items() if k != 'value'} for b in blocks],
            'rendered_document': text, 'rendered_hash': hashlib.sha256(text.encode()).hexdigest(),
            'baseline_ref': ({k: baseline[k] for k in ('canonical_baseline_id', 'baseline_hash')}
                             if bound_baseline else None),
            'prototype_ref': ({k: prototype[k] for k in ('artifact_id', 'content_hash', 'preview_ref')}
                              if prototype and _owner_binding is _OWNER_BOUND_OBSERVATIONS else None),
            'development_readiness': m1['readiness'].get('result', {}).get('level', 'INPUT_INVALID'),
            'm1_prd': m1,
            'source_content_coverage': {'status': 'MISSING_CONTENT' if source_missing else 'AVAILABLE_SOURCE_CONTENT_COVERED',
                                        'missing': source_missing},
            'rendered_document_completeness': {'status': 'MISSING_CONTENT' if missing else 'AVAILABLE_SOURCE_CONTENT_COVERED',
                                               'missing': render_missing, 'semantic_completeness': 'HOST_REVIEW_REQUIRED'},
            'host_semantic_review': 'NOT_PERFORMED', 'human_review': 'NOT_ESTABLISHED',
            'formal_authority': 'NOT_ISSUED_BY_REVIEW',
            'build_authorized': False, 'd1_d2_required_for_product_definition': False,
            'limitations': ['SOURCE_COVERAGE_NOT_SEMANTIC_COMPLETENESS',
                           'M1_READINESS_NOT_FORMAL_AUTHORITY',
                           'M1_RENDERER_OMITS_RULE_AND_INPUT_BODY_SOURCE_APPENDIX_REQUIRED']}


def _read_artifacts(workspace, artifacts, candidate, decision_identity, prototype):
    if len(artifacts) > MAX_ARTIFACTS:
        raise ValueError('REVIEW_ARTIFACT_BOUND_EXCEEDED')
    root = Path(workspace).resolve(strict=True)
    rows = []
    paths = set()
    for item in artifacts:
        raw = Path(item['path'])
        path = (root / raw).resolve(strict=True)
        if root not in path.parents or not path.is_file() or str(path) in paths:
            raise ValueError('REVIEW_ARTIFACT_PATH_INVALID')
        paths.add(str(path))
        if path.stat().st_size > MAX_ARTIFACT_BYTES:
            raise ValueError('REVIEW_ARTIFACT_SIZE_BOUND_EXCEEDED')
        raw_bytes = path.read_bytes()
        if len(raw_bytes) > MAX_ARTIFACT_BYTES:
            raise ValueError('REVIEW_ARTIFACT_SIZE_BOUND_EXCEEDED')
        digest = hashlib.sha256(raw_bytes).hexdigest()
        if item.get('role') not in {'CURRENT', 'HISTORICAL'}:
            raise ValueError('REVIEW_ARTIFACT_ROLE_INVALID')
        row = {'path': str(path.relative_to(root)), 'role': item['role'], 'sha256': digest,
               'status': 'HISTORICAL_REFERENCE' if item['role'] == 'HISTORICAL' else 'UNRESOLVED'}
        binding = item.get('source_binding', {})
        if item['role'] == 'CURRENT' and binding:
            fresh = binding.get('candidate_ref') == _ref(candidate) and binding.get('artifact_sha256') == digest
            if 'decision_source_identity' in binding:
                fresh &= binding['decision_source_identity'] == decision_identity
            if 'prototype_content_hash' in binding:
                fresh &= bool(prototype and binding['prototype_content_hash'] == prototype['content_hash'])
            row['status'] = 'MATCHES_DECLARED_SOURCE' if fresh else 'STALE'
        rows.append(row)
    return sorted(rows, key=lambda r: r['path'])


def _collect(session, artifacts, prototype_reader):
    from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
    from aipe_vnext_m2.production.decision_context import source_view_identity
    runtime = session._formal_runtime
    candidate = session.candidate
    verify_committed_projection_source(session._repository, candidate)
    working = session.working_context.execution_snapshot(consumer='REQUIREMENT')
    working['historical_records'] = [deepcopy(r) for r in session.working_context.load()['records']
                                     if r.get('superseded_by')]
    active = read_active_decisions(workspace_root=session._workspace, candidate_id=session._candidate_id,
                                  production_binding=runtime.production_binding, runtime=runtime)
    if working['decision_context']['source_view_identity'] != source_view_identity(active):
        raise ValueError('REVIEW_DECISION_READ_BATCH_CHANGED')
    prototype = prototype_reader()
    baseline = session.engineering_handoff(consumer_policy='Q4_ENABLED') if session.canonical_baseline_count else None
    return {'candidate': candidate, 'working': working, 'decision_context': working['decision_context'],
            'stage': session.progression, 'prototype': prototype, 'baseline': baseline,
            'lifecycle_hash': content_hash(runtime._lifecycle),
            'artifacts': _read_artifacts(session._workspace, artifacts, candidate,
                                       source_view_identity(active), prototype)}


def compose_session_review(session, *, prototype_reader, artifacts=(), content_bindings=(), impact_notes=(),
                           constraint_cases=(), clause_notes=()):
    """Explicit read entry. Original owner rejection propagates; no recovery/write."""
    artifacts = deepcopy(tuple(artifacts))
    content_bindings, impact_notes, constraint_cases, clause_notes = (
        deepcopy(tuple(rows)) for rows in (content_bindings, impact_notes, constraint_cases, clause_notes))
    before = _collect(session, artifacts, prototype_reader)
    candidate = before['candidate']
    result = {'authority_class': AUTHORITY, 'freshness': 'UNRESOLVED',
        'current_context': project_current_context(candidate, before['working'], before['decision_context'], clause_notes=clause_notes),
        'change_impact': project_change_impact(candidate, impact_notes, artifacts=before['artifacts']),
        'interaction_evidence': verify_constraint_evidence(candidate, constraint_cases, prototype=before['prototype'],
                                                          _owner_binding=_OWNER_BOUND_OBSERVATIONS),
        'handoff': assemble_definition_handoff(candidate, content_bindings, baseline=before['baseline'], prototype=before['prototype'],
                                              _owner_binding=_OWNER_BOUND_OBSERVATIONS),
        'stage': before['stage'], 'next_eligible_action': deepcopy(before['stage']),
        'optional_stop': 'STOP_AFTER_PRODUCT_DEFINITION_WITHOUT_D1_D2',
        'execution_authorization': False}
    after = _collect(session, artifacts, prototype_reader)
    if content_hash(before) != content_hash(after):
        result['freshness'] = 'STALE'
        result['current_context']['effective_decisions'] = []
        result['current_context']['decision_status'] = 'UNRESOLVED'
        result['handoff']['baseline_ref'] = None
        result['next_eligible_action'] = {'status': 'UNRESOLVED_SOURCE_CHANGED_DURING_REVIEW'}
        for row in result['interaction_evidence']['cases']:
            row['executed_interaction_evidence'] = {'status': 'STALE'}
    else:
        result['freshness'] = 'MATCHES_ORIGINAL_OWNER_READ_BATCH'
    result['current_context']['freshness'] = result['freshness']
    result['change_impact']['freshness'] = result['freshness']
    result['handoff']['freshness'] = result['freshness']
    result['source_batch_hash'] = content_hash(before)
    return deepcopy(result)
