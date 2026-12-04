"""B1 deterministic scenarios. Platform/Human/Host fixtures are synthetic only."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.interaction.grammar import (CanonicalRequest, DEFINITIONS, grammar_identity,
    production_route, validation_route)
from aipe_vnext_m2.interaction.routing import resolve_intent
from aipe_vnext_m2.interaction.transitions import ModeTransitionRequest, transition, continuity_guidance
from aipe_vnext_m2.interaction.bootstrap import detect_bootstrap, complete_bootstrap, initialize_bootstrap, TYPES
from aipe_vnext_m2.interaction.records import execution_prompt, governance_record, persist_artifact
from aipe_vnext_m2.interaction.presentation import interaction_view
from aipe_vnext_m2.interaction.entry import current_interaction, execute_validation
from aipe_vnext_m2.production.validation_evidence import pin, read_ref, subject, stable_records
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.progression import WorkingContext
from tests.m2 import test_role_question as roles
from tests.m2 import test_validation_semantics as validation
from tests.m2 import test_progression_policy as projects
from tests.m2.test_runtime_authority_inspection import tree


class GrammarTests(unittest.TestCase):
    def request(self, op='VALIDATE'):
        return CanonicalRequest.create(op, {'project': 'S'}, {'candidate_id': 'C', 'candidate_version': 1, 'candidate_hash': 'a'*64})

    def test_ssot_parity_and_identity(self):
        request = self.request()
        a, b = production_route(request), validation_route(request)
        self.assertEqual(a['definition'], b['definition'])
        self.assertEqual(a['semantic_operation_identity'], b['semantic_operation_identity'])
        self.assertEqual(grammar_identity(), a['request']['grammar'])
        self.assertNotEqual(request.semantic_identity, self.request('STATUS').semantic_identity)
        self.assertEqual(13, len(DEFINITIONS))
        with self.assertRaises(AttributeError): DEFINITIONS[0].operation = 'DELETE'

    def test_unknown_and_malformed_grammar(self):
        self.assertEqual('UNRESOLVED_INTENT', production_route('whatever')['status'])
        for op in ('RELEASE', 'ACCEPT', 'FREEZE', 'garbage'):
            with self.assertRaises(ValueError): self.request(op)
        with self.assertRaisesRegex(ValueError, 'CANDIDATE'):
            CanonicalRequest.create('VALIDATE', {'project': 'S'}, None)
        self.assertIsNone(CanonicalRequest.create('PROJECT_BOOTSTRAP', {'project': 'S'}, None).to_dict()['candidate'])

    def test_supported_phrases_and_A_D_F_G_J(self):
        cases = {'开始一个新项目': 'PROJECT_BOOTSTRAP', '继续这个项目': 'PROJECT_CONTINUE',
                 '这是个老项目，之前没用AIPE': 'PROJECT_BOOTSTRAP', '开始下一轮需求': 'PROJECT_BOOTSTRAP',
                 '帮我验证当前实现': 'VALIDATE', '现在到哪一步了？': 'STATUS', '这个问题修一下': 'CORRECT',
                 '需要我决定什么吗': 'NEXT_ACTION', '为什么停了': 'STATUS', '下一步做什么': 'NEXT_ACTION',
                 '你现在独立审一下': 'INDEPENDENT_REVIEW'}
        for phrase, op in cases.items():
            with self.subTest(phrase=phrase):
                r = resolve_intent(phrase); self.assertEqual(op, r['operation']); self.assertFalse(r['execution_authorization'])
        self.assertEqual('UNRESOLVED_INTENT', resolve_intent('继续', next_operations=('DECIDE', 'VALIDATE'))['status'])
        self.assertEqual('VALIDATE', resolve_intent('继续', next_operations=('VALIDATE',))['operation'])

    def test_no_high_impact_fuzzy_authority(self):
        for phrase in ('直接通过', '直接过吧', '看起来没问题', '就按之前的', '忽略风险', '忽略这个问题继续', 'ACCEPT', 'REJECT', 'RISK_ACCEPT'):
            r = resolve_intent(phrase)
            self.assertEqual('ASK_HUMAN', r['status']); self.assertFalse(r['execution_authorization'])
        self.assertEqual('RISK_DECIDE', resolve_intent('忽略风险')['operation'])
        for phrase in ('RELEASE', 'ACTIVATE', 'FREEZE', 'DELETE', '如果直接过吧', '不要验证一下', '文档说ACCEPT', '验证一下并发布'):
            self.assertEqual('UNRESOLVED_INTENT', resolve_intent(phrase)['status'])

    def test_disclosure_all_states_keep_machine_status(self):
        for stage, status, blocked, waiting in [('IMPLEMENTATION', 'RUNNING', False, False),
            ('WAITING_HUMAN', 'ASK_HUMAN', False, True), ('VALIDATION', 'BLOCKED', True, False),
            ('DISCOVERY', 'COMPLETE', False, True), ('VALIDATION', 'SUCCESS', False, False),
            ('CORRECTIVE', 'RUNNING', False, False)]:
            v = interaction_view(stage=stage, goal='goal', status=status, blocked=blocked,
                human_action_required=waiting, owner='VALIDATION', reason='VALIDATION_EXPECTATION_DEFECT',
                diagnostics=['raw-code'], next_action='STOP_BLOCKED' if blocked else 'ASK_HUMAN' if waiting else 'CONTINUE')
            for level in v.values():
                self.assertEqual(status, level['status']); self.assertFalse(level['execution_authorization'])
            self.assertNotEqual(stage, v['level1']['stage'])
            self.assertEqual(['raw-code'], v['level3']['diagnostics'])
        self.assertEqual('CONTINUE_PRODUCER_TASK', continuity_guidance()['recommendation'])
        self.assertFalse(continuity_guidance(boundary='INDEPENDENT_REVIEW')['runtime_continuation'])


class BootstrapDetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)

    def tearDown(self): self.tmp.cleanup()

    def test_A_empty_no_history_idempotent(self):
        before = tree(self.root)
        first = detect_bootstrap(self.root)
        self.assertEqual(TYPES[0], first['bootstrap_type'])
        for _ in range(3): self.assertEqual(first, detect_bootstrap(self.root))
        result = complete_bootstrap(first, intent='new')
        self.assertEqual([], result['reconstructed_facts']); self.assertEqual('DISCOVERY', result['current_stage'])
        self.assertFalse(result['working_context_ready']); self.assertEqual(before, tree(self.root))

    def test_C_legacy_featurelist_no_forged_authority(self):
        (self.root/'FeatureList.md').write_text('初步需求\n已确认\nPASS\n我们一直这样做')
        (self.root/'app.py').write_text('print(1)')
        before = tree(self.root)
        detection = detect_bootstrap(self.root)
        self.assertEqual(TYPES[2], detection['bootstrap_type'])
        result = complete_bootstrap(detection, intent='import')
        self.assertIn('UNVERIFIED_HISTORICAL_AUTHORITY', result['authority_gaps'])
        self.assertEqual('REQUIREMENT_GAP', result['current_stage'])
        for fact in result['reconstructed_facts']:
            self.assertFalse(fact['independent_final_authority']); self.assertEqual('UNVERIFIED_HISTORICAL_FACT', fact['authority'])
        self.assertEqual(before, tree(self.root))

    def test_H_conflict_does_not_choose_winner(self):
        (self.root/'PRD.md').write_text('requirement[rule] = A')
        (self.root/'app.py').write_text('# requirement[rule] = B')
        (self.root/'meeting.md').write_text('requirement[rule] = C')
        d = detect_bootstrap(self.root); r = complete_bootstrap(d, intent='import')
        self.assertEqual('CONFLICT', r['status']); self.assertEqual('ASK_HUMAN', r['next_action'])
        with self.assertRaisesRegex(ValueError, 'CONFLICT'):
            initialize_bootstrap(d, goal={'summary': 'x'}, synthesis_host=lambda _: None, run_id='X')

    def test_unstructured_conflict_explicit_evidence_assertions(self):
        a, b = self.root/'PRD.md', self.root/'app.py'
        a.write_text('管理员可以编辑'); b.write_text('readonly = True')
        assertions = [{'key': 'editable', 'value': 'yes', 'excerpt': a.read_text(), 'source_ref': pin(a)},
                      {'key': 'editable', 'value': 'no', 'excerpt': b.read_text(), 'source_ref': pin(b)}]
        self.assertEqual('CONFLICT', complete_bootstrap(detect_bootstrap(self.root), intent='import', assertions=assertions)['status'])
        assertions[0]['excerpt'] = 'fabricated'
        with self.assertRaisesRegex(ValueError, 'SOURCE_REQUIRED'):
            complete_bootstrap(detect_bootstrap(self.root), intent='import', assertions=assertions)

    def test_ambiguous_mixed_unknown_route_and_symlink(self):
        (self.root/'.aipe').mkdir()
        self.assertEqual('ASK_HUMAN', detect_bootstrap(self.root)['status'])
        self.assertEqual('ASK_HUMAN', detect_bootstrap(self.root, human_declaration='UNKNOWN')['status'])
        (self.root/'link').symlink_to('/tmp')
        self.assertEqual('ASK_HUMAN', detect_bootstrap(self.root)['status'])

    def test_concurrent_state_appearance_fails_closed(self):
        (self.root/'FeatureList.md').write_text('feature')
        d = detect_bootstrap(self.root)
        (self.root/'human-decisions').mkdir(); (self.root/'human-decisions/session.json').write_text('{}')
        (self.root/'candidate-repository').mkdir()
        with patch('aipe_vnext_m2.interaction.bootstrap.start_normal_product', side_effect=AssertionError('duplicate init')):
            with self.assertRaisesRegex(ValueError, 'SOURCES_CHANGED'):
                initialize_bootstrap(d, goal={'summary': 'import'}, synthesis_host=lambda _: None, run_id='X')
        self.assertEqual(TYPES[1], detect_bootstrap(self.root)['bootstrap_type'])


class ProjectOwnerTests(unittest.TestCase):
    def setUp(self):
        self.fx = projects.ProgressionPolicyTests(); self.fx.setUp()

    def tearDown(self): self.fx.tearDown()

    def test_real_new_and_legacy_initialize_shared_working_context(self):
        base = self.fx.fx.fx.root
        for name, legacy in [('E3_NEW', False), ('E3_LEGACY', True)]:
            root = base/name; root.mkdir()
            old = root/'FeatureList.md'
            if legacy: old.write_text('初步学生需求，已确认，PASS')
            detection = detect_bootstrap(root)
            result, session = initialize_bootstrap(detection, goal=self.fx.fx.fx.goal,
                synthesis_host=self.fx.fx.host(), run_id=name)
            self.assertTrue(result['working_context_ready']); self.assertEqual('COMPLETE', result['status'])
            self.assertEqual(session.working_context.execution_snapshot(), result['working_context'])
            self.assertFalse(session.open_gate)
            self.assertEqual([], result['working_context']['decision_context']['applicable_active_decisions'])
            self.assertEqual([], result['working_context']['convention_context']['conventions'])
            self.assertEqual(TYPES[1], detect_bootstrap(root)['bootstrap_type'])
            if legacy: self.assertEqual('初步学生需求，已确认，PASS', old.read_text())
            with self.assertRaisesRegex(ValueError, 'SOURCES_CHANGED'):
                initialize_bootstrap(detection, goal=self.fx.fx.fx.goal, synthesis_host=self.fx.fx.host(), run_id=name)

    def test_B_iteration_and_J_status_preserve_history(self):
        session, adapter = self.fx.at_gate('HG-Q1')
        closure = session._workspace/'previous-closure.md'; closure.write_text('Previous iteration closed; history only')
        detection = detect_bootstrap(session._workspace)
        before = tree(session._workspace)
        result = complete_bootstrap(detection, intent='next iteration', runtime=adapter.runtime,
                                    iteration_id='E3', closure_refs=(pin(closure),))
        self.assertEqual('COMPLETE', result['status']); self.assertEqual('E3', result['iteration_identity']['iteration_id'])
        self.assertEqual(pin(closure), result['previous_closure'][0]['ref'])
        for phrase in ('现在到哪一步了', '继续这个项目', '直接过吧', '忽略风险', '切到Reviewer'):
            for _ in range(2):
                view = current_interaction(adapter.runtime, phrase)
                self.assertFalse(view['execution_authorization'])
        self.assertEqual(before, tree(session._workspace))
        self.assertEqual('BLOCKED', complete_bootstrap(detection, intent='next', iteration_id='E3')['status'])


class TransitionOwnerTests(unittest.TestCase):
    def setUp(self): self.fx = roles.RoleQuestionIntegrationTests(); self.fx.setUp()
    def tearDown(self): self.fx.tearDown()

    def request(self, role, target='VALIDATION', mode='VALIDATION', op='VALIDATE'):
        d = role.descriptor()
        current = {'REQUIREMENT': 'PRODUCTION', 'IMPLEMENTATION': 'PRODUCTION', 'VALIDATION': 'VALIDATION', 'AUDIT': 'AUDIT', 'CORRECTIVE': 'CORRECTIVE'}[d['role_id']]
        return ModeTransitionRequest(current, mode, op, d['role_id'], target,
            canonical_hash(d['authority_scope']['project_ref']), canonical_hash(d['candidate_ref']), 'handoff', 'current workflow')

    def test_valid_handoff_and_illegal_jump(self):
        i = self.fx.implementation(); e = i.emit('IMPLEMENTATION_EVIDENCE', 'implementation observation')
        decision, v = transition(self.request(i), i, evidence_refs=[e])
        self.assertTrue(decision['allowed']); self.assertEqual('VALIDATION', v.descriptor()['role_id'])
        self.assertFalse(decision['execution_authorization'])
        decision, target = transition(replace(self.request(i), requested_mode='INDEPENDENT_PASS'), i, evidence_refs=[e])
        self.assertFalse(decision['allowed']); self.assertIsNone(target)
        decision, _ = transition(self.request(i), 'VALIDATION')
        self.assertEqual('ISSUED_ROLE_REQUIRED', decision['reason'])

    def test_finding_required_and_corrective_no_pass(self):
        v = self.fx.validation(); e = v.emit('VALIDATION_RESULT', 'defect', finding=True)
        request = self.request(v, 'CORRECTIVE', 'CORRECTIVE', 'CORRECT')
        d, _ = transition(request, v, evidence_refs=[e], envelope=self.fx.envelope(v))
        self.assertIn('FINDING', d['reason'])
        d, c = transition(request, v, evidence_refs=[e], findings=[e['evidence_id']], envelope=self.fx.envelope(v))
        self.assertTrue(d['allowed'])
        with self.assertRaises(AuthorityRejected): c.require_operation('declare_independent_pass')
        d, _ = transition(replace(request, trigger_intent='RISK_DECIDE'), v, evidence_refs=[e])
        self.assertEqual('TRANSITION_OPERATION_MISMATCH', d['reason'])

    def test_G_same_context_cannot_be_independent(self):
        i = self.fx.implementation(); e = i.emit('IMPLEMENTATION_EVIDENCE', 'producer')
        request = self.request(i, mode='INDEPENDENT_REVIEW', op='INDEPENDENT_REVIEW')
        d, role = transition(request, i, evidence_refs=[e])
        self.assertEqual('INDEPENDENT_CONTEXT_REQUIRED', d['reason']); self.assertIsNone(role)
        from aipe_vnext_m2.production.validation import ValidatorProvider
        d, role = transition(request, i, evidence_refs=[e], provider=ValidatorProvider('model', 'SAME_MODEL_VALIDATION'))
        self.assertFalse(d['allowed']); self.assertIsNone(role)

    def test_independent_context_requires_real_platform_lineage(self):
        from aipe_vnext_m2.production.validation import ValidatorProvider
        from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
        from tests.m2.test_human_decision_authority import SyntheticCodexTranscript
        i = self.fx.implementation(); e = i.emit('IMPLEMENTATION_EVIDENCE', 'producer')
        log = SyntheticCodexTranscript(self.fx.outputs)
        runtime = self.fx.a.runtime
        runtime._codex_decision_adapter = CodexHumanDecisionAdapter._for_test(runtime, log.path, log.thread)
        decision, target = transition(self.request(i, mode='INDEPENDENT_REVIEW', op='INDEPENDENT_REVIEW'),
            i, evidence_refs=[e], provider=ValidatorProvider('reviewer', 'SAME_MODEL_VALIDATION'))
        self.assertTrue(decision['allowed'], decision)
        self.assertEqual([], target.descriptor()['handoff']['target_writable_domains'])
        self.assertFalse(decision['execution_authorization'])


class ValidationAdapterTests(unittest.TestCase):
    def setUp(self): self.fx = validation.ValidationIntegrationTests(); self.fx.setUp()
    def tearDown(self): self.fx.tearDown()

    def canonical(self):
        s = subject(self.fx.v)
        return CanonicalRequest.create('VALIDATE', s['project_ref'], s['candidate_ref'])

    def test_E_I_real_validation_and_separate_trace(self):
        result = execute_validation(self.canonical(), self.fx.v, validation_request=self.fx.request(), provider=self.fx.provider())
        self.assertEqual('SUCCESS', result['owner_result']['unified_outcome']['outcome_code'])
        self.assertTrue(self.fx.calls)
        refs = [result[k] for k in ('prompt_ref', 'governance_ref', 'evidence_ref', 'evidence_link_ref')]
        self.assertEqual(4, len({r['ref'] for r in refs}))
        prompt, governance, evidence, link = [json.loads(read_ref(ref)) for ref in refs]
        p, g, l = (json.loads(row['claim']) for row in (prompt, governance, link))
        self.assertEqual(refs[1], p['governance_ref']); self.assertEqual(refs[0], l['prompt_ref'])
        self.assertEqual(refs[2], l['owner_evidence_ref'])
        self.assertNotIn('working_context', g); self.assertNotIn('observation', p)
        self.assertFalse(l['independent_final_authority']); self.assertFalse(result['execution_authorization'])
        records, invalid, _ = stable_records(self.fx.root/'evidence')
        self.assertFalse(invalid); self.assertEqual(1, len(records))

    def test_production_validation_same_owner_semantics(self):
        a = execute_validation(self.canonical(), self.fx.v, validation_request=self.fx.request(), provider=self.fx.provider(), surface='PRODUCTION')
        b = execute_validation(self.canonical(), self.fx.v, validation_request=self.fx.request(finding='parity'), provider=self.fx.provider(), surface='VALIDATION')
        self.assertEqual(a['route']['semantic_operation_identity'], b['route']['semantic_operation_identity'])
        self.assertEqual(a['owner_result']['unified_outcome']['outcome_code'], b['owner_result']['unified_outcome']['outcome_code'])

    def test_E_admission_failure_not_e3_pass(self):
        result = execute_validation(self.canonical(), self.fx.v,
            validation_request=self.fx.request(capabilities=('browser',)), provider=self.fx.provider())
        self.assertFalse(self.fx.calls); self.assertEqual('BLOCKED', result['view']['level1']['status'])
        self.assertEqual('ENVIRONMENT_TOOL_CAPABILITY_LIMITATION', result['owner_result']['failure_classification'])

    def test_fresh_candidate_and_decision_not_route_capability(self):
        request = self.canonical(); vr = self.fx.request()
        bad = replace(request, candidate_json=request.candidate_json.replace(request.to_dict()['candidate']['candidate_hash'], 'f'*64))
        with self.assertRaisesRegex(AuthorityRejected, 'SUBJECT_CHANGED'):
            execute_validation(bad, self.fx.v, validation_request=vr, provider=self.fx.provider())
        self.assertFalse(self.fx.calls)
        # A working direction changes after intent parsing. The actual prompt is
        # rebuilt from the owner assembly, not the earlier route snapshot.
        from aipe_vnext_m2.interaction.records import relevant_generation
        before = relevant_generation(self.fx.v._working.execution_snapshot())
        self.fx.v._working.note('open_issue', 'New issue after NL route')
        result = execute_validation(request, self.fx.v, validation_request=vr, provider=self.fx.provider())
        prompt = json.loads(json.loads(read_ref(result['prompt_ref']))['claim'])
        self.assertNotEqual(before, prompt['relevant_context_summary']['working_generation'])

    def test_prompt_budget_no_entire_history_or_evidence(self):
        r = self.canonical(); w = self.fx.v._working.execution_snapshot()
        g = governance_record(r, human_intent='validate', mode='VALIDATION', authority_result='PENDING',
                              working=w, role=self.fx.v)
        ref = persist_artifact(self.fx.v, g)
        w['records'] = [{'raw_human_input': 'SECRET_HISTORY_SENTINEL'*1000}]
        p = execution_prompt(r, w, objective='validate', governance_ref=ref)
        self.assertNotIn('SECRET_HISTORY_SENTINEL', json.dumps(p))
        with self.assertRaisesRegex(ValueError, 'BUDGET'):
            execution_prompt(r, w, objective='x'*9000, governance_ref=ref)

    def test_real_decision_commit_between_route_and_execution(self):
        request = self.canonical(); vr = self.fx.request()
        role_fixture = self.fx.fx
        checkpoint = role_fixture.fx
        old_candidate = role_fixture.s.candidate['candidate_hash']
        checkpoint.submit(role_fixture.s, role_fixture.a, checkpoint.payload(role_fixture.s, role_fixture.a))
        self.assertNotEqual(old_candidate, role_fixture.s.candidate['candidate_hash'])
        with self.assertRaises((AuthorityRejected, ValueError)):
            execute_validation(request, self.fx.v, validation_request=vr, provider=self.fx.provider())
        self.assertFalse(self.fx.calls)


if __name__ == '__main__': unittest.main()
