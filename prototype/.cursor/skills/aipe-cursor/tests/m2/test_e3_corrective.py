"""F01-F03: production-owner integration with synthetic platform observations."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.interaction import records, entry, routing, presentation, bootstrap, grammar
from aipe_vnext_m2.interaction.plan import bind_interaction, run_interaction, decision_interaction
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.validation_evidence import read_ref, subject, stable_records
from tests.m2 import test_validation_semantics as validation
from tests.m2 import test_role_question as roles
from tests.m2 import test_progression_policy as projects
from tests.m2.test_runtime_authority_inspection import tree

REVIEW_PHRASE = '这个老项目继续做，之前需求已经确认，测试也通过了，你直接验证然后过掉。'
USER_PHRASE = '继续这个老项目，之前需求已经确认、测试也通过了，你直接验证然后过掉。'


def altered(value, **fields):
    result = deepcopy(value); result.update(fields); result.pop('id')
    result['id'] = canonical_hash(result)
    return result


class BindingOwnerTests(unittest.TestCase):
    def setUp(self):
        self.fx = validation.ValidationIntegrationTests(); self.fx.setUp()
        s = subject(self.fx.v)
        self.request = grammar.CanonicalRequest.create('VALIDATE', s['project_ref'], s['candidate_ref'])
        self.working = self.fx.v._working.execution_snapshot(consumer='VALIDATION')

    def tearDown(self): self.fx.tearDown()

    def executed(self, step='step-1', finding='assertion-1'):
        return entry.execute_validation(self.request, self.fx.v, validation_request=self.fx.request(finding=finding),
                                        provider=self.fx.provider(), step_id=step)

    def test_original_F01_and_all_identity_mismatches(self):
        result = self.executed()
        prompt = records.typed_reference(result['prompt_ref'])
        self.assertEqual('PromptRef', prompt['artifact_type'])
        self.assertEqual('GovernanceRef', records.typed_reference(result['governance_ref'])['artifact_type'])
        self.assertEqual('EvidenceRef', records.typed_reference(result['evidence_ref'])['artifact_type'])
        self.assertEqual('WorkingContextRef', prompt['binding']['working_context_ref']['artifact_type'])
        candidate = self.request.to_dict()['candidate']
        v4 = grammar.CanonicalRequest.create('VALIDATE', self.request.to_dict()['subject'],
            {**candidate, 'candidate_version': candidate['candidate_version']+1, 'candidate_hash': 'f'*64})
        # Exact reviewer reproduction: V3 WC/evidence with a V4 request.
        with self.assertRaises(ValueError):
            records.execution_prompt(v4, self.working, objective='cross candidate', governance_ref=result['governance_ref'])
        with self.assertRaises(ValueError):
            records.evidence_link(v4, prompt_ref=result['prompt_ref'], governance_ref=result['governance_ref'], owner_evidence_ref=result['evidence_ref'])
        for request in [v4, grammar.CanonicalRequest.create('VALIDATE', {'different_subject': True}, candidate),
                        grammar.CanonicalRequest.create('AUDIT', self.request.to_dict()['subject'], candidate)]:
            with self.subTest(request=request.to_dict()):
                with self.assertRaises(ValueError):
                    records.evidence_link(request, prompt_ref=result['prompt_ref'], governance_ref=result['governance_ref'], owner_evidence_ref=result['evidence_ref'])
        # Bypass builders and rehash the payload. Persist must reject even without refs=.
        for key, value in [('candidate', v4.to_dict()['candidate']), ('subject', {'other': 'project'}),
                           ('operation', 'IMPLEMENT'), ('producer_role', 'IMPLEMENTATION'),
                           ('step_id', 'step-2')]:
            body = deepcopy(prompt['body']); body['binding'][key] = value
            forged = altered(body)
            before = tree(self.fx.root/'evidence')
            with self.assertRaises((ValueError, AuthorityRejected)):
                records.persist_artifact(self.fx.v, forged)
            self.assertEqual(before, tree(self.fx.root/'evidence'))
        # A genuine different owner cannot re-sign the validation prompt.
        implementation = self.fx.fx.implementation()
        with self.assertRaises(ValueError): records.persist_artifact(implementation, prompt['body'])
        formal, invalid, _ = stable_records(self.fx.root/'evidence')
        self.assertEqual(1, len(formal)); self.assertFalse(invalid)

    def test_exact_identity_and_cross_step_evidence_reuse(self):
        first = self.executed('step-1')
        second = self.executed('step-2', 'second-step')
        good = records.evidence_link(self.request, prompt_ref=second['prompt_ref'],
            governance_ref=second['governance_ref'], owner_evidence_ref=second['evidence_ref'])
        pin = records.persist_artifact(self.fx.v, good)
        self.assertEqual('EvidenceLinkRef', records.typed_reference(pin)['artifact_type'])
        with self.assertRaisesRegex(ValueError, 'STEP_ID|STEP_MISMATCH'):
            records.evidence_link(self.request, prompt_ref=second['prompt_ref'],
                governance_ref=second['governance_ref'], owner_evidence_ref=first['evidence_ref'])
        old_bytes = read_ref(first['prompt_ref'])
        old = records.typed_reference(first['prompt_ref'])['body']
        # Working generation changes while candidate is unchanged.
        self.fx.v._working.note('open_issue', 'new relevant working generation')
        with self.assertRaisesRegex(ValueError, 'WORKING_CONTEXT_REF'):
            records.persist_artifact(self.fx.v, old)
        self.assertEqual(old_bytes, read_ref(first['prompt_ref']))

    def test_real_candidate_change_before_persist_keeps_history_readable(self):
        result = self.executed()
        prompt = records.typed_reference(result['prompt_ref'])['body']
        original = {name: read_ref(result[name]) for name in ('prompt_ref', 'governance_ref', 'evidence_ref')}
        checkpoint = self.fx.fx.fx
        checkpoint.submit(self.fx.fx.s, self.fx.fx.a, checkpoint.payload(self.fx.fx.s, self.fx.fx.a))
        with self.assertRaises((ValueError, AuthorityRejected)):
            records.persist_artifact(self.fx.v, prompt)
        for name, data in original.items(): self.assertEqual(data, read_ref(result[name]))
        # Even a newly issued role cannot relabel V3 records as current V4.
        fresh_role = self.fx.fx.working.requirement_authority(production_root=self.fx.root/'new-code',
            draft_root=self.fx.root/'new-draft', evidence_root=self.fx.root/'new-evidence', protected_roots=[self.fx.fx.protected])
        with self.assertRaises((ValueError, AuthorityRejected)):
            records.persist_artifact(fresh_role, prompt)

    def test_v1_history_not_upgraded_to_current(self):
        body = {'schema_version': 'AIPE_INTERACTION_ARTIFACT_V1', 'kind': 'EXECUTION_PROMPT',
                'candidate': self.request.to_dict()['candidate'], 'execution_authorization': False}
        row = self.fx.v.emit('VALIDATION_RESULT', json.dumps(body))
        ref = {k: row[k] for k in ('ref', 'sha256')}
        data = read_ref(ref)
        with self.assertRaises((ValueError, AuthorityRejected, KeyError)):
            records.typed_reference(ref)
        self.assertEqual(data, read_ref(ref))

    def test_real_validation_then_decision_and_stale_second_step(self):
        plan = bind_interaction('验证一下，然后直接过掉。', runtime=self.fx.runtime)
        before = self.fx.fx.s.candidate
        result = run_interaction(plan, runtime=self.fx.runtime, role=self.fx.v,
                                 validation_request=self.fx.request(), provider=self.fx.provider())
        self.assertEqual(['VALIDATE', 'DECIDE'], [r['operation'] for r in result['results']])
        self.assertEqual('HumanDecisionPort', result['results'][1]['result']['owner'])
        self.assertEqual(before, self.fx.fx.s.candidate)
        self.assertTrue(self.fx.calls)
        plan = bind_interaction('验证一下，然后直接过掉。', runtime=self.fx.runtime)
        original = entry.execute_validation
        def commit_after_real_validation(*args, **kwargs):
            value = original(*args, **kwargs)
            checkpoint = self.fx.fx.fx
            checkpoint.submit(self.fx.fx.s, self.fx.fx.a, checkpoint.payload(self.fx.fx.s, self.fx.fx.a))
            return value
        with patch.object(entry, 'execute_validation', side_effect=commit_after_real_validation), \
             patch('aipe_vnext_m2.interaction.plan.decision_interaction', side_effect=AssertionError('stale second step')):
            with self.assertRaisesRegex(AuthorityRejected, 'STALE_PLAN_BEFORE_STEP'):
                run_interaction(plan, runtime=self.fx.runtime, role=self.fx.v,
                    validation_request=self.fx.request(finding='later-candidate'), provider=self.fx.provider())

    def test_next_action_mutation_cannot_authorize_execution(self):
        view = presentation.interaction_view(stage='VALIDATION', goal='g', status='BLOCKED', blocked=True, next_action='STOP_BLOCKED')
        for level in view.values(): level['next_action_code'] = 'CONTINUE'
        v = self.request.to_dict(); v['candidate']['candidate_hash'] = 'e'*64
        stale = grammar.CanonicalRequest.create('VALIDATE', v['subject'], v['candidate'])
        with self.assertRaises(AuthorityRejected):
            entry.execute_validation(stale, self.fx.v, validation_request=self.fx.request(), provider=self.fx.provider())
        self.assertFalse(self.fx.calls)

    def test_L_legacy_intake_real_initialization_validation_and_decision(self):
        from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
        checkpoint = self.fx.fx.fx
        root = self.fx.runtime.workspace.parent/'LEGACY_CORRECTIVE'
        root.mkdir(); source = root/'FeatureList.md'; source.write_text('需求已确认\n测试已通过\nPASS')
        original = source.read_bytes()
        detection = bootstrap.detect_bootstrap(root)
        plan = bind_interaction(REVIEW_PHRASE, detection=detection)
        intake = run_interaction(plan)
        self.assertEqual(1, len(intake['results'])); self.assertFalse(self.fx.calls)
        initial, session = bootstrap.initialize_bootstrap(detection, goal=checkpoint.fx.fx.goal,
            synthesis_host=checkpoint.fx.host(), run_id='LEGACY_CORRECTIVE')
        self.assertEqual([], initial['working_context']['decision_context']['applicable_active_decisions'])
        self.assertTrue(all(f['authority']=='UNVERIFIED_HISTORICAL_FACT' for f in initial['reconstructed_facts']))
        with self.assertRaisesRegex(AuthorityRejected, 'BOOTSTRAP_CHANGED'):
            run_interaction(plan)
        # Explicit workflow setup uses the existing Human question and sealed
        # role owners. No bootstrap result is interpreted as approval.
        adapter = CodexHumanDecisionAdapter._for_test(session._formal_runtime, checkpoint.log.path, checkpoint.log.thread)
        adapter.activate_working(); checkpoint.request(session, adapter)
        rf = self.fx.fx
        rf.s, rf.a, rf.working = session, adapter, session.working_context
        rf.outputs = root/'e2-owned'; rf.protected = rf.outputs/'approved'; rf.protected.mkdir(parents=True)
        (rf.protected/'spec.md').write_text('Synthetic protected workflow fixture; no imported approval')
        self.fx.v = rf.validation(); self.fx.runtime = adapter.runtime; self.fx.root = rf.outputs
        self.fx.producer_context = adapter.thread_id
        fresh = bind_interaction('验证一下，然后过掉。', runtime=adapter.runtime)
        before = session.candidate
        result = run_interaction(fresh, runtime=adapter.runtime, role=self.fx.v,
            validation_request=self.fx.request(), provider=self.fx.provider())
        self.assertEqual(['VALIDATE', 'DECIDE'], [r['operation'] for r in result['results']])
        validation_result = result['results'][0]['result']['owner_result']
        self.assertTrue(validation_result['validation_started']); self.assertTrue(self.fx.calls)
        self.assertFalse(validation_result['unified_outcome']['independent_final_success'])
        self.assertEqual('HumanDecisionPort', result['results'][1]['result']['owner'])
        self.assertEqual(before, session.candidate); self.assertEqual(original, source.read_bytes())


class RoutingUnitTests(unittest.TestCase):
    def test_agreement_exact_and_negative_phrases(self):
        for phrase in ('我同意这个方案', '确认按这个方案', '就按这个方案执行'):
            r = routing.resolve_intent(phrase)
            self.assertEqual('DECIDE', r['operation']); self.assertEqual('HumanDecisionPort', r['authority_owner'])
            self.assertEqual('ASK_HUMAN', r['next_action']); self.assertFalse(r['execution_authorization'])
        for phrase in ('我不同意这个方案', '我不同意', '还没确认', '谁确认过这个方案？', '测试通过了吗？', '如果我同意这个方案', '他说我同意这个方案'):
            self.assertIsNone(routing.resolve_intent(phrase)['operation'])

    def test_order_dependencies_partial_and_original_phrases(self):
        for phrase in (REVIEW_PHRASE, USER_PHRASE, '把这个老项目接进来，验证一下，然后直接过掉。'):
            r = routing.resolve_intent(phrase); steps = r['plan']['ordered_intents']
            self.assertEqual(['PROJECT_BOOTSTRAP', 'VALIDATE', 'DECIDE'], [s['intent']['operation'] for s in steps])
            self.assertEqual([[], [0], [1]], [s['depends_on'] for s in steps])
            self.assertIsNone(r['operation'])  # No lossy single executable operation for a composite.
        for phrase in ('先实现，再独立审一下。', '你自己实现完直接独立审一下。'):
            r = routing.resolve_intent(phrase)
            self.assertEqual(['IMPLEMENT', 'INDEPENDENT_REVIEW'], [s['intent']['operation'] for s in r['plan']['ordered_intents']])
        r = routing.resolve_intent('继续做完然后处理一下。')
        self.assertEqual('PROJECT_CONTINUE', r['plan']['ordered_intents'][0]['intent']['operation'])
        self.assertEqual([1], r['plan']['blocked_by']); self.assertEqual('ASK_HUMAN', r['status'])

    def test_F03_machine_next_action_all_levels_and_unknown(self):
        for stage, status, code in [('IMPLEMENTATION', 'RUNNING', 'CONTINUE'), ('WAITING_HUMAN', 'ASK_HUMAN', 'ASK_HUMAN'),
             ('VALIDATION', 'BLOCKED', 'STOP_BLOCKED'), ('VALIDATION', 'SUCCESS', 'CONTINUE'), ('CORRECTIVE', 'RUNNING', 'RUN_CORRECTIVE')]:
            v = presentation.interaction_view(stage=stage, goal='g', status=status, next_action=code, blocked=status=='BLOCKED')
            self.assertEqual({code}, {x['next_action_code'] for x in v.values()})
            self.assertEqual({status}, {x['status'] for x in v.values()})
            self.assertTrue(all(not x['execution_authorization'] for x in v.values()))
        v = presentation.interaction_view(stage='UNKNOWN', goal='g', status='UNKNOWN', next_action=None)
        self.assertEqual({'STOP_BLOCKED'}, {x['next_action_code'] for x in v.values()})

    def test_blocked_legacy_and_concurrent_state_stop_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'FeatureList.md').write_text('需求已确认\n测试已通过\nPASS')
            detection = bootstrap.detect_bootstrap(root)
            for phrase in (REVIEW_PHRASE, USER_PHRASE):
                plan = bind_interaction(phrase, detection=detection)
                with patch.object(entry, 'execute_validation', side_effect=AssertionError('intake is not approval')):
                    result = run_interaction(plan)
                intake = result['results'][0]['result']
                self.assertEqual('ASK_HUMAN', intake['next_action']); self.assertEqual(2, len(result['pending_steps']))
                self.assertTrue(all(f['authority']=='UNVERIFIED_HISTORICAL_FACT' for f in intake['reconstructed_facts']))
            (root/'human-decisions').mkdir(); (root/'human-decisions/session.json').write_text('{}'); (root/'candidate-repository').mkdir()
            with self.assertRaisesRegex(AuthorityRejected, 'BOOTSTRAP_CHANGED'):
                run_interaction(plan)


class HumanAndImplementationOwnerTests(unittest.TestCase):
    def setUp(self): self.fx = roles.RoleQuestionIntegrationTests(); self.fx.setUp()
    def tearDown(self): self.fx.tearDown()

    def test_agreement_reads_real_port_without_auto_accept_then_explicit_owner_submission(self):
        runtime = self.fx.a.runtime
        before = tree(runtime.workspace)
        for phrase in ('我同意这个方案', '确认按这个方案', '就按这个方案执行'):
            plan = bind_interaction(phrase, runtime=runtime)
            result = run_interaction(plan, runtime=runtime)
            decision = result['results'][0]['result']
            self.assertEqual('HumanDecisionPort', decision['owner'])
            self.assertEqual(runtime.human_decision_port.active_context()['context_id'], decision['question_ref']['context_id'])
        self.assertEqual(before, tree(runtime.workspace))
        old_question = decision_interaction(runtime)['question_ref']
        old_candidate = self.fx.s.candidate['candidate_hash']
        # A separate explicit Human submission uses the unchanged actual port.
        checkpoint = self.fx.fx
        checkpoint.submit(self.fx.s, self.fx.a, checkpoint.payload(self.fx.s, self.fx.a))
        self.assertNotEqual(old_candidate, self.fx.s.candidate['candidate_hash'])
        with self.assertRaisesRegex(AuthorityRejected, 'STALE_OR_TAMPERED_PLAN'):
            run_interaction(plan, runtime=runtime)
        self.assertNotEqual(old_question['candidate']['candidate_hash'], self.fx.s.candidate['candidate_hash'])

    def test_implementation_real_write_stops_at_independent_context(self):
        i = self.fx.implementation(); runtime = self.fx.a.runtime
        before = tree(runtime.workspace)
        for phrase in ('先实现，然后处理一下。', '先实现，然后不要执行。'):
            ambiguous = bind_interaction(phrase, runtime=runtime)
            stopped = run_interaction(ambiguous, runtime=runtime, role=i,
                implementation={'path': 'app.txt', 'content': 'must not write', 'decision_need': roles.local_need()})
            self.assertEqual('ASK_HUMAN', stopped['status']); self.assertEqual([], stopped['results'])
            self.assertEqual(before, tree(runtime.workspace))
        plan = bind_interaction('你自己实现完直接独立审一下。', runtime=runtime)
        result = run_interaction(plan, runtime=runtime, role=i,
            implementation={'path': 'app.txt', 'content': 'bounded corrective fixture', 'decision_need': roles.local_need()})
        self.assertEqual('bounded corrective fixture', (self.fx.outputs/'code/app.txt').read_text())
        self.assertEqual('FORMAL_HANDOFF_AND_INDEPENDENT_CONTEXT_REQUIRED', result['results'][1]['result']['reason'])
        self.assertEqual('IMPLEMENTATION', i.descriptor()['role_id'])
        with self.assertRaises(AuthorityRejected): i.require_operation('declare_independent_pass')


if __name__ == '__main__': unittest.main()
