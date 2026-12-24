"""Finite synthetic comparisons, never live Host/Human/browser qualification."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.product.contracts import create_candidate, content_hash
from aipe_vnext_m2.product import review_views as views
from aipe_vnext_m2.compatibility import m1_read
from aipe_vnext_m2.inspection.runtime import RuntimeAuthorityInspection
from aipe_vnext_m2.inspection.active_decisions import derive_active_decisions
from aipe_vnext_m2.production.decision_context import project_decision_context
from tests.m2.test_active_decisions import event, inspection


def candidate(rule='仅同项目一次代理；其他条款继续适用'):
    return create_candidate('C', {'created_by': 'SYNTHETIC_TEST'}, {
        'intent': {'summary': '项目申请与公开版本管理'}, 'scope': {'included': ['申请']},
        'capabilities': {'R': {'capability_id': 'R', 'human_label': '申请',
            'business_rules': {'grant': rule, 'review': '改稿须复核；待审保留原有效版'},
            'acceptance_criteria': ['错项目拒绝且不显示有效授权']}},
        'roles': {'LEADER': {'role_id': 'LEADER', 'human_label': '负责人'}},
        'actions': {'SUBMIT': {'action_id': 'SUBMIT', 'human_label': '提交',
                              'inputs': ['项目编号', '联系信息']}},
        'exceptions': {'FAIL': {'exception_id': 'FAIL', 'human_label': '加载失败保留输入'}}})


def binding(c, pointer, category=None):
    row = {'candidate_ref': views._ref(c), 'pointer': pointer,
           'value_hash': content_hash({'value': views.resolve(c, pointer)})}
    if category:
        row['category'] = category
    return row


def bindings(c):
    return [binding(c, pointer, category) for category, pointer in views._content_inventory(c)]


def decision_context(c):
    a = event(1); b = event(2, a, 'SUPERSEDE')
    value = inspection([a, b]); value['identity']['candidate'] = views._ref(c)
    return project_decision_context(derive_active_decisions(
        RuntimeAuthorityInspection(json.dumps(value)))).to_dict()


def observation(c, *, actual='无效授权', expected='无效授权'):
    prototype = {'candidate_ref': views._ref(c), 'content_hash': 'a'*64,
        'browser': {'schema_version': 'AIPE_M2_R6_BROWSER_VALIDATION_V1',
            'browser': 'CHROME_CDP_HEADLESS', 'test_substitution': True,
            'browser_scenarios': [{'scenario_id': 'WRONG_PROJECT', 'actor': 'member',
                                   'project': 'P001', 'grant_project': 'P002'}],
            'browser_observed_interactions': [{'scenario_id': 'WRONG_PROJECT', 'browser_observed': True}],
            'measurements': [{'scenario_id': 'WRONG_PROJECT', 'label': actual,
                              'before': '未保存联系信息', 'after': '未保存联系信息',
                              'public_text': '项目基本资料'}]}}
    case = {'case_id': 'cross_project_grant', 'scenario_id': 'WRONG_PROJECT',
        'prototype_content_hash': prototype['content_hash'],
        'source_refs': [binding(c, '/capabilities/R/business_rules/grant')],
        'context': {'actor': 'member', 'project': 'P001', 'grant_project': 'P002'},
        'step_refs': ['/browser/browser_observed_interactions/0'],
        'assertions': [{'observation_pointer': '/browser/measurements/0/label',
                        'operation': 'equals', 'expected': expected}]}
    return prototype, case


class ProductDefinitionReviewViewsTests(unittest.TestCase):
    def setUp(self):
        self.c = candidate()

    def evidence(self, case, prototype=None):
        return views.verify_constraint_evidence(self.c, [case], prototype=prototype)['cases'][0]

    def test_r1_current_accept_preserves_pending_history(self):
        context = decision_context(self.c)
        old = {'id': 'OLD_PENDING', 'kind': 'open_issue', 'superseded_by': 'NEW_WORKING', 'text': 'PENDING'}
        working = {'records': [old, {'kind': 'working_assumption', 'text': '待核验'}]}
        original = deepcopy((working, context))
        row = views.project_current_context(self.c, working, context)
        self.assertEqual(1, len(row['effective_decisions']))
        self.assertTrue(row['effective_decisions'][0]['source_authority_ref'])
        self.assertEqual('HISTORICAL_REFERENCE', row['historical_references'][0]['label'])
        self.assertTrue(row['decision_lineage'])
        self.assertEqual(original, (working, context))

    def test_r1_summary_cannot_accept(self):
        row = views.project_current_context(self.c, {'records': [{'text': 'ACCEPT', 'kind': 'direction'}]}, {})
        self.assertEqual([], row['effective_decisions'])
        self.assertFalse(row['working_directions'][0]['human_acceptance_inferred'])

    def test_r2_field_bound_partial_explanation(self):
        note = {'current_source': binding(self.c, '/capabilities/R/business_rules/grant'), 'explanation': '仅替代独占发起'}
        row = views.project_current_context(self.c, {}, decision_context(self.c), clause_notes=[note])['clause_explanations'][0]
        self.assertEqual('UNRESOLVED', row['label'])
        self.assertFalse(row['authoritative_partial_supersession'])
        self.assertIn('其他条款', row['current_source_value'])

    def test_r2_one_clause_unmapped_remainder_unresolved(self):
        note = {'current_source': binding(self.c, '/capabilities/R/business_rules/grant')}
        note['current_source']['pointer'] = '/capabilities/NOT_PRESENT'
        row = views.project_current_context(self.c, {}, {}, clause_notes=[note])
        self.assertEqual('UNRESOLVED', row['clause_explanations'][0]['label'])
        self.assertNotIn('current_source_value', row['clause_explanations'][0])

    def test_r3_refs_do_not_prove_authorization(self):
        prototype, case = observation(self.c)
        case.update(executed=True, status='PASS', static_refs=['index.html'])
        self.assertEqual('STATIC_ONLY', self.evidence(case)['executed_interaction_evidence']['status'])
        prototype['browser'] = {'status': 'PASS', 'test_substitution': True}
        self.assertEqual('EVIDENCE_INCOMPLETE', self.evidence(case, prototype)['executed_interaction_evidence']['status'])

    def test_r3_correct_but_incomplete_evidence(self):
        prototype, case = observation(self.c)
        case['step_refs'] = []
        self.assertEqual('EVIDENCE_INCOMPLETE', self.evidence(case, prototype)['executed_interaction_evidence']['status'])

    def test_r3_bound_negative_fixture_observation(self):
        prototype, case = observation(self.c, actual='有效授权')
        row = self.evidence(case, prototype)
        self.assertEqual('CONTRADICTION', row['executed_interaction_evidence']['status'])
        self.assertEqual('HOST_ASSISTED_UNVERIFIED', row['semantic_assessment']['classification'])
        self.assertEqual('NOT_ESTABLISHED', row['human_review']['status'])

    def test_r4_effective_and_candidate_labels(self):
        prototype, case = observation(self.c, actual='候选v3', expected='有效公开v2')
        self.assertEqual('CONTRADICTION', self.evidence(case, prototype)['executed_interaction_evidence']['status'])
        prototype['candidate_ref']['candidate_version'] += 1
        self.assertEqual('STALE', self.evidence(case, prototype)['executed_interaction_evidence']['status'])

    def test_r4_pending_not_published(self):
        prototype, case = observation(self.c, actual='已公开', expected='待复核')
        self.assertEqual('CONTRADICTION', self.evidence(case, prototype)['executed_interaction_evidence']['status'])

    def test_r5_delegation_bounded_impact(self):
        source = binding(self.c, '/capabilities/R/business_rules/grant')
        notes = [{'source': source, 'state': 'REQUIRES_UPDATE', 'impact': 'DIRECT', 'reason': '申请资格', 'updated_artifacts': ['prd.md']},
                 {'source': source, 'state': 'REQUIRES_REVALIDATION', 'impact': 'INDIRECT', 'reason': '隐私与历史'}]
        artifacts = [{'path': 'prd.md', 'role': 'CURRENT', 'status': 'STALE'}]
        row = views.project_change_impact(self.c, notes, artifacts=artifacts)
        self.assertEqual('UNRESOLVED', row['entries'][0]['structural_status'])
        self.assertEqual('REVALIDATION_REQUIRED', row['entries'][1]['synchronization'])
        self.assertEqual(1, len(row['stale_artifacts']))
        self.assertIn('INDIRECT_IMPACT_RECALL_NOT_PROVEN', row['limitations'])

    def test_r5_proposal_not_approved(self):
        original = deepcopy(self.c)
        row = views.project_change_impact(self.c, [{'source': binding(self.c, '/capabilities/R'),
            'state': 'REQUIRES_UPDATE', 'impact': 'DIRECT', 'reason': '未批准提议'}])
        self.assertEqual('INCOMPLETE', row['entries'][0]['synchronization'])
        self.assertEqual(original, self.c)

    def test_r6_unchanged_review_policy_requires_focused_regression(self):
        source = binding(self.c, '/capabilities/R/business_rules/review')
        row = views.project_change_impact(self.c, [
            {'source': source, 'state': 'UNCHANGED', 'impact': 'INDIRECT', 'reason': '复核政策保留'},
            {'source': source, 'state': 'REQUIRES_REVALIDATION', 'impact': 'INDIRECT', 'reason': '代理不能公开改稿'}])
        self.assertEqual('PRESERVED_REVALIDATION_NOT_IMPLIED', row['entries'][0]['synchronization'])
        self.assertEqual('REVALIDATION_REQUIRED', row['entries'][1]['synchronization'])
        self.assertIn('待审保留', row['entries'][0]['source_value'])

    def test_r8_same_id_content_change(self):
        old = binding(self.c, '/capabilities/R/business_rules/grant', 'business_rules')
        changed = candidate('跨项目不限次数代理')
        self.assertEqual(self.c['capabilities'].keys(), changed['capabilities'].keys())
        row = views.assemble_definition_handoff(changed, [old])
        self.assertEqual('MISSING_CONTENT', row['content_status'])
        self.assertTrue(any('MISMATCH' in x for x in row['missing']))

    def test_r8_same_candidate_stale_value_hash(self):
        ref = binding(self.c, '/capabilities/R/business_rules/grant', 'business_rules')
        ref['value_hash'] = 'f'*64
        self.assertIn('CONTENT_BINDING_INVALID:REVIEW_SOURCE_VALUE_MISMATCH',
                      views.assemble_definition_handoff(self.c, [ref])['missing'])

    def test_r9_reference_only_is_not_prd(self):
        row = views.assemble_definition_handoff(self.c, [binding(self.c, '/intent/summary', c) for c in views.CONTENT_CATEGORIES])
        self.assertEqual('MISSING_CONTENT', row['content_status'])
        self.assertEqual([], row['source_bindings'])

    def test_r9_rendered_rule_body_and_inputs_required(self):
        row = views.assemble_definition_handoff(self.c, bindings(self.c))
        self.assertEqual('AVAILABLE_SOURCE_CONTENT_COVERED', row['content_status'])
        self.assertIn('仅同项目一次代理', row['rendered_document'])
        self.assertIn('联系信息', row['rendered_document'])
        with patch.object(views, '_render_content', return_value='IDs齐全但无规则与输入正文'):
            broken = views.assemble_definition_handoff(self.c, bindings(self.c))
        self.assertEqual('MISSING_CONTENT', broken['content_status'])
        self.assertTrue(any('RENDERED_CONTENT_MISSING' in x for x in broken['missing']))

    def test_r10_unresolved_explicit_not_development_ready(self):
        row = views.assemble_definition_handoff(self.c, bindings(self.c))
        self.assertEqual('PROVISIONAL', row['status'])
        self.assertIsNone(row['baseline_ref'])
        self.assertFalse(row['build_authorized'])
        self.assertFalse(row['d1_d2_required_for_product_definition'])
        self.assertEqual('FAIL', row['m1_prd']['readiness']['result']['status'])
        self.assertIn('PRD_PROVENANCE_INCOMPLETE', row['m1_prd']['readiness']['result']['critical_blockers'])

    def test_r10_caller_baseline_not_issued_by_assembler(self):
        fake = {'source_candidate_ref': views._ref(self.c), 'lifecycle_policy': 'Q4_ENABLED',
                'accepted_prototype': None, 'canonical_baseline_id': 'CALLER', 'baseline_hash': 'a'*64}
        self.assertIsNone(views.assemble_definition_handoff(self.c, bindings(self.c), baseline=fake)['baseline_ref'])

    def test_r11_no_authority_from_summary_or_hash(self):
        context = decision_context(self.c)
        context['source_view_identity']['identity']['candidate']['candidate_hash'] = '0'*64
        self.assertEqual([], views.project_current_context(self.c, {}, context)['effective_decisions'])
        context = decision_context(self.c); context['status'] = 'INCOMPLETE'
        self.assertEqual('UNRESOLVED', views.project_current_context(self.c, {}, context)['decision_status'])

    def test_caller_browser_markers_not_actual_observation(self):
        prototype, case = observation(self.c)
        prototype['browser'].pop('test_substitution')
        row = self.evidence(case, prototype)
        self.assertEqual('EVIDENCE_INCOMPLETE', row['executed_interaction_evidence']['status'])
        self.assertIn('OWNER_BINDING', row['executed_interaction_evidence']['diagnostic'])

    def test_cross_project_context_cannot_match(self):
        prototype, case = observation(self.c)
        case['context']['project'] = 'FOREIGN'
        self.assertEqual('EVIDENCE_INCOMPLETE', self.evidence(case, prototype)['executed_interaction_evidence']['status'])

    def test_read_failure_input_preservation_and_privacy(self):
        prototype, case = observation(self.c)
        case['assertions'] = [{'observation_pointer': '/browser/measurements/0/after',
            'before_pointer': '/browser/measurements/0/before', 'operation': 'input_preserved', 'expected': '未保存联系信息'},
            {'observation_pointer': '/browser/measurements/0/public_text', 'operation': 'absence', 'expected': '未保存联系信息'}]
        self.assertEqual('VERIFIED_FIXTURE_OBSERVATION', self.evidence(case, prototype)['executed_interaction_evidence']['status'])
        prototype['browser']['measurements'][0]['after'] = ''
        self.assertEqual('CONTRADICTION', self.evidence(case, prototype)['executed_interaction_evidence']['status'])

    def test_determinism_immutability(self):
        original = deepcopy(self.c)
        first = views.assemble_definition_handoff(self.c, bindings(self.c))
        second = views.assemble_definition_handoff(self.c, reversed(bindings(self.c)))
        self.assertEqual(first, second)
        self.assertEqual(original, self.c)
        first['source_bindings'].clear()
        self.assertTrue(second['source_bindings'])


def prd_projection():
    action = {'action_id': 'SUBMIT', 'goal': '提交', 'trigger': '点击',
        'preconditions': ['已登录'], 'allowed_roles': ['LEADER'], 'data_scope': '本项目',
        'state_condition': '草稿', 'resulting_state': '待复核', 'validation': ['项目编号'],
        'success_result': '提交成功', 'failure_behaviors': ['保留输入'], 'acceptance': ['返回待复核'],
        'business_rule_refs': ['GRANT'], 'inputs': ['INPUT_BODY_SENTINEL']}
    return {'goal': '项目申请', 'features': [{'feature_id': 'R', 'name': '申请',
        'goal': '项目申请', 'roles': ['LEADER'], 'data_scope': '本项目', 'pages': ['P'],
        'actions': [action]}], 'business_rules': [{'rule_id': 'GRANT',
        'applies_to_actions': ['SUBMIT'], 'condition': 'RULE_CONDITION_SENTINEL',
        'success_effect': 'RULE_SUCCESS_SENTINEL', 'failure_effect': 'RULE_FAILURE_SENTINEL'}]}


class M1PRDFacadeTests(unittest.TestCase):
    def setUp(self):
        self.projection = prd_projection()
        base = candidate()
        payload = {key: deepcopy(base[key]) for key in ('intent', 'scope', 'capabilities', 'roles', 'actions', 'exceptions')}
        payload['capabilities']['R']['prd_projection'] = deepcopy(self.projection)
        self.c = create_candidate('C', {'created_by': 'SYNTHETIC_TEST'}, payload)

    def test_read_only_original_invocation_and_input_preservation(self):
        original = deepcopy(self.projection)
        validate = m1_read.PRDDevelopmentReadinessValidator.validate
        render = m1_read.DevelopmentReadyPRDProjector.render_zh_cn
        with patch.object(m1_read.PRDDevelopmentReadinessValidator, 'validate', autospec=True,
                          side_effect=validate) as reader, patch.object(m1_read.DevelopmentReadyPRDProjector,
                          'render_zh_cn', autospec=True, side_effect=render) as projector, patch.object(
                          Path, 'write_text', side_effect=AssertionError('UNAUTHORIZED_WRITE')):
            row = m1_read.read_prd_development_readiness(self.projection)
            text = m1_read.render_prd_zh_cn(self.projection)
        self.assertEqual(1, reader.call_count)
        self.assertEqual(1, projector.call_count)
        self.assertEqual(original, self.projection)
        self.assertFalse(row['execution_authorization'])
        self.assertNotIn('allows_hg_d1', row['result'])
        self.assertTrue(text)

    def test_missing_fields_and_incomplete_provenance(self):
        row = m1_read.read_prd_development_readiness({})['result']
        self.assertEqual('FAIL', row['status'])
        self.assertIn('PRD_PROVENANCE_INCOMPLETE', row['critical_blockers'])
        broken = deepcopy(self.projection)
        del broken['features'][0]['actions'][0]['inputs']
        self.assertIn('PRODUCT_FIELD_SEMANTIC_GAP', m1_read.read_prd_development_readiness(broken)['result']['findings'])
        with self.assertRaises(KeyError):
            m1_read.render_prd_zh_cn({'features': [{}]})

    def test_renderer_omissions_preserved_in_final_source_appendix(self):
        text = m1_read.render_prd_zh_cn(self.projection)
        self.assertIn('GRANT', text)
        for marker in ('INPUT_BODY_SENTINEL', 'RULE_CONDITION_SENTINEL', 'RULE_SUCCESS_SENTINEL', 'RULE_FAILURE_SENTINEL'):
            self.assertNotIn(marker, text)
        row = views.assemble_definition_handoff(self.c, bindings(self.c))
        self.assertEqual('AVAILABLE_SOURCE_CONTENT_COVERED', row['source_content_coverage']['status'])
        self.assertEqual('AVAILABLE_SOURCE_CONTENT_COVERED', row['rendered_document_completeness']['status'])
        for marker in ('INPUT_BODY_SENTINEL', 'RULE_CONDITION_SENTINEL', 'RULE_SUCCESS_SENTINEL', 'RULE_FAILURE_SENTINEL'):
            self.assertIn(marker, row['rendered_document'])
        self.assertEqual('NOT_PERFORMED', row['host_semantic_review'])
        self.assertEqual('NOT_ESTABLISHED', row['human_review'])
        self.assertEqual('NOT_ISSUED_BY_REVIEW', row['formal_authority'])
        self.assertFalse(row['build_authorized'])

    def test_final_render_tamper_cannot_be_hidden_by_m1_result(self):
        with patch.object(views, '_render_content', return_value='摘要而非源正文'), patch.object(
                views, 'read_prd_development_readiness', return_value={
                    'result': {'status': 'PASS', 'level': 'LEVEL_4_TEST_DERIVABLE'}}):
            row = views.assemble_definition_handoff(self.c, bindings(self.c))
        self.assertEqual('PASS', row['m1_prd']['readiness']['result']['status'])
        self.assertEqual('AVAILABLE_SOURCE_CONTENT_COVERED', row['source_content_coverage']['status'])
        self.assertEqual('MISSING_CONTENT', row['rendered_document_completeness']['status'])
        self.assertEqual('MISSING_CONTENT', row['content_status'])

    def test_same_id_projection_change_invalidates_old_binding(self):
        old = bindings(self.c)
        payload = {key: deepcopy(self.c[key]) for key in ('intent', 'scope', 'capabilities', 'roles', 'actions', 'exceptions')}
        payload['capabilities']['R']['prd_projection']['business_rules'][0]['condition'] = 'changed'
        newer = create_candidate('C', {'created_by': 'SYNTHETIC_TEST'}, payload)
        self.assertEqual(self.c['capabilities'].keys(), newer['capabilities'].keys())
        self.assertEqual('MISSING_CONTENT', views.assemble_definition_handoff(newer, old)['content_status'])

    def test_invalid_projection_shape_is_diagnostic_without_placeholders(self):
        with patch.object(views, 'render_prd_zh_cn', side_effect=KeyError('action_id')):
            row = views.assemble_definition_handoff(self.c, bindings(self.c))
        self.assertIn('M1_RENDER_INPUT_INCOMPLETE:action_id', row['m1_prd']['diagnostics'])
        self.assertEqual('PROVISIONAL', row['status'])
        self.assertIsNone(row['baseline_ref'])

    def test_facade_bounds_and_non_json_objects(self):
        with self.assertRaisesRegex(ValueError, 'BOUND_EXCEEDED'):
            m1_read.render_prd_zh_cn({'goal': 'x' * (2 * 1024 * 1024 + 1)})
        with self.assertRaisesRegex(ValueError, 'JSON_DATA_REQUIRED'):
            m1_read.read_prd_development_readiness({'features': [object()]})

    def test_timing_probe_interrupt_never_completes(self):
        from tests.m2.integration.test_product_definition_handoff import ReviewTimingProbe
        with tempfile.TemporaryDirectory() as directory:
            probe = ReviewTimingProbe(Path(directory) / 'timing.json')
            with self.assertRaises(KeyboardInterrupt):
                with probe.measure('phase.setup'):
                    raise KeyboardInterrupt
            probe.close()
            self.assertEqual(0, probe.metrics['phase.setup']['completed'])
            self.assertEqual(1, probe.metrics['phase.setup']['interrupted'])

    def test_no_new_import_boundary_violations(self):
        from aipe_vnext_m2.kernel.boundaries import scan_import_boundaries
        source = Path(__file__).resolve().parents[3]
        violations = scan_import_boundaries(source)
        self.assertEqual(52, len(violations))
        self.assertTrue(all(v.rule == 'M2_READS_M1_ONLY_THROUGH_FACADE' for v in violations))
        self.assertFalse(any(v.path.endswith(('product/review_views.py', 'compatibility/m1_read.py')) for v in violations))
