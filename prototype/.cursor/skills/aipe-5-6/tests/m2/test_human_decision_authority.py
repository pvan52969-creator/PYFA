"""Synthetic Producer qualification. These records are never real Human smoke."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid

from aipe_vnext_m2.gates.formal import FormalProductGateRuntime, FormalGateRejected
from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected, normalize_decision
from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
from tests.m2 import test_material_narrative_boundary as narrative_fixture


class SyntheticCodexTranscript:
    def __init__(self, root, originator="Codex Desktop"):
        self.originator = originator
        self.thread = str(uuid.uuid4())
        self.path = root / ('rollout-' + self.thread + '.jsonl')
        self.ordinal = 0
        self.write('session_meta', {'id': self.thread, 'session_id': self.thread,
                                  'originator': self.originator, 'source': 'vscode', 'thread_source': 'user', 'cwd': str(root)})

    def write(self, kind, payload):
        self.ordinal += 1
        with self.path.open('a') as stream:
            stream.write(json.dumps({'timestamp': datetime.now(timezone.utc).isoformat(),
                                     'ordinal': self.ordinal, 'type': kind, 'payload': payload}, ensure_ascii=False) + '\n')

    def user(self, text, *, role='user', kinds=None, event=True, created=None, thread=None):
        turn = str(uuid.uuid4()); identity = 'msg_' + uuid.uuid4().hex
        self.write('response_item', {'type': 'message', 'role': role, 'id': identity,
                                    'content': [{'type': 'input_text', 'text': text}],
                                    'internal_chat_message_metadata_passthrough': {
                                        'turn_id': turn, 'create_time': created or datetime.now(timezone.utc).timestamp(),
                                        'content_item_kinds': kinds or ['user.text']}})
        if event:
            self.write('event_msg', {'type': 'item_completed', 'thread_id': thread or self.thread,
                                    'turn_id': turn, 'item': {'type': 'UserMessage', 'id': uuid.uuid4().hex,
                                    'content': [{'type': 'text', 'text': text, 'text_elements': []}]}})
        return identity


class HumanDecisionAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.fx = narrative_fixture.MaterialNarrativeBoundaryTests(); self.fx.setUp()
        # Existing production registry isolation is reused; fixed ACCEPT is disabled.
        os.environ.pop('AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE', None)
        self.log = SyntheticCodexTranscript(self.fx.fx.root)

    def tearDown(self):
        self.decision_artifacts = [json.loads(p.read_text()) for p in self.fx.fx.root.glob('*/human-decisions/receipts/*.json')]
        self.fx.tearDown()

    def start(self, suffix='PRODUCT'):
        s = self.fx.fx.start(self.fx.host(), suffix=suffix)
        a = CodexHumanDecisionAdapter._for_test(s._formal_runtime, self.log.path, self.log.thread)
        ctx = a.activate('HG-Q1')
        return s, a, ctx

    def decide(self, s, a, text='ACCEPT', interpretation=None):
        if s.open_gate.get('gate_id') == 'HG-Q3':
            from aipe_vnext_m2.production.q3_presentation import Q3PresentationOwner, runtime_identity
            view = Q3PresentationOwner(a.runtime.workspace).observe(runtime_identity(a.runtime, a.thread_id))
            if view['state'] == 'NOT_STARTED':
                a.deliver_q3_presentation(lambda attempt: self.log.write('synthetic_q3_display',
                                            {'packet_hash': attempt.packet['packet_hash']}))
        ctx = a.port.active_context()
        identity = self.log.user(text)
        return s.submit_codex_decision(context_id=ctx['context_id'], interaction_id=identity, interpretation=interpretation)

    def test_A_q1_accept_preserves_raw_binding_and_single_transition(self):
        s, a, ctx = self.start(); before = s.candidate
        result = self.decide(s, a, '整体方向接受。')
        self.assertEqual('INTENT_ACCEPTED', s.candidate['maturity'])
        self.assertEqual(before['candidate_version'] + 1, s.candidate['candidate_version'])
        e = result['human_decision_evidence']; d = e['human_decision']
        self.assertEqual('整体方向接受。', d['observed_user_turn']['raw_human_input'])
        self.assertEqual(ctx, d['decision_context'])
        self.assertEqual('AGENT_INFERENCE', d['normalization_trace']['interpretation_authority_basis'])
        self.assertTrue(d['observed_user_turn']['provenance_reference']['record_sha256'])
        self.assertEqual('APPLIED', json.loads(Path(result['human_decision_receipt']).read_text())['status'])
        self.assertEqual('TEST_OBSERVED_USER_TURN_DECISION_EVIDENCE', e['evidence_class'])

    def test_B_revise_retained_no_maturity_then_reopen_fresh_accept(self):
        s, a, ctx = self.start(); before = s.candidate
        result = self.decide(s, a, '删除校友就业跟踪，调整后重新给我确认。')
        self.assertEqual(before, s.candidate)
        self.assertIsNone(result['accepted_decision'])
        self.assertEqual('删除校友就业跟踪，调整后重新给我确认。', result['revision_instruction'])
        self.assertEqual('CLOSED', a.runtime.dispatcher.human_gates.load('HG-Q1')['status'])
        # Agent revises through the existing supported delta/R2/Committer boundary.
        from aipe_vnext_m2.production.quick import _prepare_supported_delta
        from aipe_vnext_m2.product.contracts import create_delta
        from aipe_vnext_m2.product.committer import CandidateCommitter
        from aipe_vnext_m2.governance import create_authority_snapshot, GuardrailEvaluator
        from aipe_vnext_m2.gates.consumer import GateReviewConsumer
        from aipe_vnext_m2.gates.evidence import create_production_gate_evidence_context
        host = self.fx.host('管理员可导入学生名单。', sources=('line[2]',))
        proposal, normalized, request = s._invoke_host(host, stage='PRE_Q1')
        _, old_delta, snapshot, binding = self.fx.fx.bound(s)
        delta = deepcopy(old_delta); delta.pop('delta_hash')
        delta.update(delta_id='REVISION::AFTER_Q1', base_candidate_version=before['candidate_version'],
                     **normalized['canonical_delta_fields'])
        snapshot.pop('authority_snapshot_hash', None)
        snapshot['facts'] = [f for f in snapshot['facts'] if f.get('entity_type') == 'AGENT_OUTPUT']
        snapshot.update(snapshot_id='AUTHORITY::REVISION', candidate_version=before['candidate_version'])
        delta, snapshot = _prepare_supported_delta(before, create_delta(delta), create_authority_snapshot(snapshot), request, proposal, host, binding)
        verdict = GuardrailEvaluator(repository_binding=binding).evaluate(before, delta, snapshot, shadow_execution_id=a.runtime.production_binding.binding_id).to_dict()
        self.assertEqual('PASS', verdict['verdict'])
        CandidateCommitter(s._repository, binding).commit(delta, verdict, snapshot)
        self.assertEqual('FORMING', s.candidate['maturity'])
        self.assertEqual([], s.candidate['decisions'])
        trusted = create_production_gate_evidence_context(s.candidate, binding, a.runtime.production_binding)
        packet = GateReviewConsumer.q1(s.candidate, trusted_evidence_context=trusted, mode='PRODUCTION', convergence_mode='QUICK')
        a.runtime.open(packet)
        new = a.port.active_context()
        self.assertGreater(new['source_gate_revision'], ctx['source_gate_revision'])
        result2 = self.decide(s, a)
        self.assertEqual('INTENT_ACCEPTED', result2['candidate']['maturity'])
        self.assertEqual(2, len(list((a.port.root / 'receipts').glob('*.json'))))
        self.assertTrue(Path(result['human_decision_receipt']).exists())

    def test_C_reject_has_no_accepted_truth_or_continuation(self):
        s, a, _ = self.start(); before = s.candidate
        result = self.decide(s, a, 'REJECT')
        self.assertEqual(before, s.candidate)
        self.assertEqual('REJECT', result['outcome'])
        self.assertFalse(result['continuation_allowed'])
        self.assertFalse(s.candidate['decisions'])
        with self.assertRaisesRegex(ValueError, 'NEW_REVIEW'):
            s.continue_product(self.fx.host())
        self.assertEqual(0, s.canonical_baseline_count)

    def test_D_ambiguous_turn_requires_clarification(self):
        s, a, _ = self.start(); before = s.candidate
        result = self.decide(s, a, '感觉差不多。', {'normalized_decision': 'ACCEPT'})
        self.assertEqual('REQUIRES_DECISION_CLARIFICATION', result['status'])
        self.assertEqual('REQUEST_HUMAN_DECISION_CLARIFICATION', result['action'])
        self.assertEqual(before, s.candidate)
        self.assertEqual('OPEN', s.open_gate['status'])
        self.assertFalse(list((a.port.root / 'receipts').glob('*.json')))
        self.assertEqual('INTENT_ACCEPTED', self.decide(s, a)['candidate']['maturity'])

    def test_E_before_gate_turn_and_delayed_old_record_rejected(self):
        old = self.log.user('ACCEPT'); old_time = datetime.now(timezone.utc).timestamp()
        s, a, ctx = self.start()
        with self.assertRaises(HumanDecisionRejected):
            a.submit(context_id=ctx['context_id'], interaction_id=old)
        delayed = self.log.user('ACCEPT', created=old_time)
        with self.assertRaises(HumanDecisionRejected):
            a.submit(context_id=ctx['context_id'], interaction_id=delayed)
        self.assertEqual('FORMING', s.candidate['maturity'])

    def test_F_duplicate_envelope_cannot_repeat_transition(self):
        s, a, ctx = self.start(); identity = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=identity)
        a.port.submit(e); before = s.candidate
        with self.assertRaisesRegex(HumanDecisionRejected, 'REPLAYED'):
            a.port.submit(e)
        self.assertEqual(before, s.candidate)
        self.assertEqual(1, len(list((a.port.root / 'receipts').glob('*.json'))))

    def test_G_old_instance_envelope_cannot_apply_new_gate(self):
        s, a, ctx = self.start(); identity = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=identity)
        a.runtime.open(s.review_packet)
        with self.assertRaises(HumanDecisionRejected): a.port.submit(e)
        with self.assertRaises(HumanDecisionRejected): a.submit(context_id=ctx['context_id'], interaction_id=identity)
        self.assertEqual('FORMING', s.candidate['maturity'])

    def test_H_cross_candidate_and_product_session_fail_closed(self):
        s, a, ctx = self.start(); identity = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=identity)
        other, b, ctx2 = self.start('OTHER')
        self.assertNotEqual(ctx['product_session_id'], ctx2['product_session_id'])
        with self.assertRaises(HumanDecisionRejected): b.port.submit(e)
        with self.assertRaises(HumanDecisionRejected): b.submit(context_id=ctx2['context_id'], interaction_id=identity)
        self.assertEqual('FORMING', other.candidate['maturity'])

    def test_I_agent_only_payload_and_agent_message_rejected(self):
        s, a, ctx = self.start()
        payload = {'actor': 'human', 'decision': 'ACCEPT'}
        with self.assertRaises(HumanDecisionRejected): a.port.submit(payload)
        with self.assertRaises(FormalGateRejected): s.apply_human_decision(payload)
        identity = self.log.user('ACCEPT', role='assistant')
        with self.assertRaises(HumanDecisionRejected): a.submit(context_id=ctx['context_id'], interaction_id=identity)
        with self.assertRaisesRegex(FormalGateRejected, 'NOT_AUTHORIZED'):
            s.issue_canonical_test_human_evidence(gate_id='HG-Q1', response_id='TEST', responder='human')

    def test_J_expanded_revision_cannot_inherit_human_authority(self):
        s, a, ctx = self.start(); identity = self.log.user('删除校友就业跟踪，调整后重新给我确认。')
        with self.assertRaisesRegex(HumanDecisionRejected, 'AUTHORITY_EXPANSION'):
            a.submit(context_id=ctx['context_id'], interaction_id=identity,
                     interpretation={'normalized_decision': 'REVISE', 'revision_payload': '删除校友就业跟踪；删除校友企业合作。'})
        self.assertFalse(list((a.port.root / 'receipts').glob('*.json')))
        result = a.submit(context_id=ctx['context_id'], interaction_id=identity,
                          interpretation={'normalized_decision': 'REVISE', 'revision_payload': '删除校友就业跟踪'})
        self.assertEqual([], s.candidate['decisions'])
        self.assertFalse(result['human_decision_evidence']['human_decision']['normalization_trace']['product_claim_authority_granted'])

    def q2(self):
        s, a, _ = self.start(); self.decide(s, a)
        s.continue_product(self.fx.host())
        return s, a

    def test_K_q2_accept_preserves_completion_authorization(self):
        s, a = self.q2(); result = self.decide(s, a)
        self.assertEqual('DIRECTION_ACCEPTED', s.candidate['maturity'])
        self.assertEqual('HG-Q2', result['human_decision_evidence']['gate_id'])
        self.assertEqual(result['completion_authorization'], s.completion_authorization)
        self.assertIsNotNone(a.runtime.require_completion_authorization())

    def test_L_q3_shared_path_canonicalization_without_d1(self):
        s, a = self.q2(); self.decide(s, a)
        s.continue_product(self.fx.host(human_projection={'product_goal': '学生信息管理', 'major_areas': ['学生资料维护']}))
        self.assertEqual('FULL_PRODUCT_CANDIDATE', s.candidate['maturity'])
        self.assertEqual('HG-Q3', s.open_gate['gate_id'])
        before = s.candidate; result = self.decide(s, a)
        self.assertEqual(before, s.candidate)
        self.assertEqual(0, s.canonical_baseline_count)
        self.assertEqual('HG-Q3', result['accepted_decision']['gate_id'])
        self.assertIsNone(a.runtime.dispatcher.human_gates.load('HG-D1'))

    def test_M_normal_ordinary_conversation_has_no_false_authority(self):
        s, a, _ = self.start()
        from aipe_vnext_m2.gates.consumer import GateReviewConsumer
        from aipe_vnext_m2.gates.evidence import create_production_gate_evidence_context
        trusted = create_production_gate_evidence_context(s.candidate, a.runtime.repository_binding, a.runtime.production_binding)
        packet = GateReviewConsumer.q1(s.candidate, trusted_evidence_context=trusted, mode='PRODUCTION', convergence_mode='NORMAL')
        a.runtime.open(packet)
        self.assertEqual('NORMAL', packet['trace_anchors']['convergence_mode'])
        (a.port.root / 'active.json').unlink()
        identity = self.log.user('这个模块我觉得还可以继续看看。')
        with self.assertRaisesRegex(HumanDecisionRejected, 'NO_ACTIVE'):
            a.submit(context_id='none', interaction_id=identity)
        ctx = a.activate('HG-Q1')
        result = self.decide(s, a, '这个方向感觉可以，再看看权限部分。')
        self.assertEqual('NO_FORMAL_DECISION', result['status'])
        self.assertFalse(s.candidate['decisions'])

    def test_N_quick_formal_language_accepts(self):
        s, a, _ = self.start()
        self.assertEqual('INTENT_ACCEPTED', self.decide(s, a, '接受，按这个方向继续。')['candidate']['maturity'])

    def test_provenance_canonical_alias_and_negative_boundaries(self):
        from aipe_vnext_m2.production.codex_decision import normalize_platform_provenance
        self.assertEqual("CODEX_DESKTOP_TRUSTED", normalize_platform_provenance("Codex Desktop"))
        self.assertEqual("CODEX_DESKTOP_TRUSTED", normalize_platform_provenance("codex_work_desktop"))
        for raw in ("codex_desktop", "work_desktop", "desktop", "codex_work", "codex_work_desktop_fake", "fake_codex_work_desktop", "Codex Desktop Fake", "codex-web-desktop", "", None):
            self.assertIsNone(normalize_platform_provenance(raw), raw)

    def test_production_style_codex_work_desktop_adapter_path_is_accepted(self):
        log = SyntheticCodexTranscript(self.fx.fx.root, originator="codex_work_desktop")
        s = self.fx.fx.start(self.fx.host(), suffix="CANONICAL")
        a = CodexHumanDecisionAdapter._for_test(s._formal_runtime, log.path, log.thread)
        ctx = a.activate("HG-Q1")
        identity = log.user("ACCEPT")
        result = s.submit_codex_decision(context_id=ctx["context_id"], interaction_id=identity)
        self.assertEqual("INTENT_ACCEPTED", result["candidate"]["maturity"])
        self.assertEqual("CODEX", result["human_decision_evidence"]["human_decision"]["observed_user_turn"]["platform_origin"])

    def test_synthetic_test_observation_stays_non_authoritative_with_alias(self):
        s, a, ctx = self.start()
        self.assertTrue(a.test)
        identity = self.log.user("ACCEPT")
        result = a.submit(context_id=ctx["context_id"], interaction_id=identity)
        self.assertEqual("TEST_OBSERVED_USER_TURN_DECISION_EVIDENCE", result["human_decision_evidence"]["evidence_class"])

    def test_provenance_requires_matching_platform_event(self):
        s, a, ctx = self.start()
        for options in ({'event': False}, {'thread': str(uuid.uuid4())}, {'kinds': ['tool.output']}):
            with self.subTest(options=options):
                identity = self.log.user('ACCEPT', **options)
                with self.assertRaises(HumanDecisionRejected): a.submit(context_id=ctx['context_id'], interaction_id=identity)

    def test_raw_record_mutation_after_normalization_rejected(self):
        s, a, ctx = self.start(); identity = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=identity)
        self.log.path.write_text(self.log.path.read_text().replace('ACCEPT', 'REJECT'))
        with self.assertRaises(HumanDecisionRejected): a.port.submit(e)
        self.assertFalse(s.candidate['decisions'])

    def test_transcript_truncation_rejected(self):
        self.log.user('ordinary discussion'); s, a, ctx = self.start()
        self.log.path.write_text(self.log.path.read_text().splitlines()[0] + '\n')
        with self.assertRaises(HumanDecisionRejected): a.envelope(context_id=ctx['context_id'])

    def test_multiple_eligible_turns_require_explicit_selection(self):
        s, a, ctx = self.start(); self.log.user('ACCEPT'); self.log.user('REJECT')
        with self.assertRaisesRegex(HumanDecisionRejected, 'ONE_ELIGIBLE'):
            a.submit(context_id=ctx['context_id'])

    def test_reject_q2_cannot_fall_through_to_completion(self):
        s, a = self.q2(); result = self.decide(s, a, 'REJECT')
        self.assertEqual('INTENT_ACCEPTED', s.candidate['maturity'])
        self.assertIsNone(s.completion_authorization)
        with self.assertRaisesRegex(ValueError, 'NEW_REVIEW'): s.continue_product(self.fx.host())

    def test_interrupted_submission_is_durable_fail_closed(self):
        s, a, ctx = self.start(); identity = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=identity)
        with patch.object(a.runtime, 'apply_human_decision', side_effect=RuntimeError('injected stop')):
            with self.assertRaisesRegex(RuntimeError, 'injected stop'): a.port.submit(e)
        r = json.loads(next((a.port.root / 'receipts').glob('*.json')).read_text())
        self.assertEqual('EVIDENCE_ISSUED', r['status'])
        self.assertEqual('ACCEPT', r['canonical_human_evidence']['outcome'])
        self.assertEqual('FORMING', s.candidate['maturity'])
        with self.assertRaisesRegex(HumanDecisionRejected, 'REPLAYED'): a.port.submit(e)
        with self.assertRaisesRegex(ValueError, 'RECOVERY_REQUIRED'): s.continue_product(self.fx.host())
        with self.assertRaisesRegex(HumanDecisionRejected, 'RECOVERY_REQUIRED'): a.runtime.open(s.review_packet)
        with self.assertRaisesRegex(HumanDecisionRejected, 'RECOVERY_REQUIRED'): a.activate('HG-Q1')

    def test_final_consumer_rechecks_gate_instance_after_issuance(self):
        s, a, ctx = self.start(); identity = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=identity)
        original = a.runtime.apply_human_decision
        def changed_gate(evidence):
            closed = a.runtime.dispatcher.human_gates.load('HG-Q1')
            with patch.object(a.runtime.dispatcher.human_gates, 'load', return_value=dict(closed, revision=closed['revision'] + 2)):
                return original(evidence)
        with patch.object(a.runtime, 'apply_human_decision', side_effect=changed_gate):
            with self.assertRaisesRegex(FormalGateRejected, 'INSTANCE_STALE'): a.port.submit(e)
        self.assertEqual('FORMING', s.candidate['maturity'])

    def test_restart_cannot_replay_already_consumed_turn(self):
        s, a, ctx = self.start(); self.decide(s, a)
        r = a.runtime
        restored = FormalProductGateRuntime(r.workspace, r.repository, r.repository_binding, r.production_binding, r.candidate_id)
        b = CodexHumanDecisionAdapter._for_test(restored, self.log.path, self.log.thread)
        with self.assertRaises(HumanDecisionRejected): b.activate('HG-Q1')
        self.assertEqual('INTENT_ACCEPTED', s.candidate['maturity'])
        self.assertEqual(1, len(list((b.port.root / 'receipts').glob('*.json'))))

    def test_test_adapter_requires_private_registry(self):
        s, a, _ = self.start()
        with patch.dict(os.environ, {'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE': '0'}):
            with self.assertRaisesRegex(HumanDecisionRejected, 'NOT_AUTHORIZED'):
                CodexHumanDecisionAdapter._for_test(a.runtime, self.log.path, self.log.thread)

    def test_restart_open_context_resumes_same_window(self):
        s, a, ctx = self.start(); identity = self.log.user('ACCEPT')
        r = a.runtime
        restored = FormalProductGateRuntime(r.workspace, r.repository, r.repository_binding, r.production_binding, r.candidate_id)
        b = CodexHumanDecisionAdapter._for_test(restored, self.log.path, self.log.thread)
        self.assertEqual(ctx, b.resume())
        result = b.submit(context_id=ctx['context_id'], interaction_id=identity)
        self.assertEqual('INTENT_ACCEPTED', result['candidate']['maturity'])

    def test_only_latest_candidate_context_in_task_can_consume(self):
        s, a, ctx = self.start()
        other, b, ctx2 = self.start('OTHER')
        identity = self.log.user('ACCEPT')
        with self.assertRaisesRegex(HumanDecisionRejected, 'CONTEXT_MISMATCH'):
            a.submit(context_id=ctx['context_id'], interaction_id=identity)
        self.assertEqual('FORMING', s.candidate['maturity'])
        self.assertEqual('INTENT_ACCEPTED', b.submit(context_id=ctx2['context_id'], interaction_id=identity)['candidate']['maturity'])

    def test_ordinary_private_issuer_call_cannot_bypass_port(self):
        s, a, ctx = self.start()
        with self.assertRaisesRegex(FormalGateRejected, 'PORT_REQUIRED'):
            a.runtime._issue_observed_human_evidence({'actor': 'human', 'decision': 'ACCEPT'}, _port=a.port)

    def test_test_fixture_is_not_a_production_adapter_source(self):
        s, a, _ = self.start()
        with patch.dict(os.environ, {'CODEX_THREAD_ID': self.log.thread, 'CODEX_HOME': str(self.log.path.parent)}):
            with self.assertRaisesRegex(HumanDecisionRejected, 'ROLLOUT_UNAVAILABLE'):
                CodexHumanDecisionAdapter(a.runtime)

    def test_prepared_current_instance_can_use_existing_m1_recovery(self):
        from aipe_vnext_m1.human import bind_human_response_literal
        s, a, ctx = self.start(); r = a.runtime
        def crash(stage):
            if stage == 'PREPARED': raise RuntimeError('injected PREPARED crash')
        r.processor.commit_hook = crash
        response = bind_human_response_literal('REJECT', s.open_gate, responder='SYNTHETIC_M1_RECOVERY_TEST', response_id='PREPARED_RECOVERY')
        with self.assertRaisesRegex(RuntimeError, 'PREPARED'):
            r.processor.process(response, r._graph('HG-Q1'), r._context)
        r.processor.commit_hook = None
        self.assertEqual('OPEN', r.dispatcher.human_gates.load('HG-Q1')['status'])
        r.processor.resume_pending('HG-Q1', r._graph('HG-Q1'), r._context)
        self.assertEqual('CLOSED', r.dispatcher.human_gates.load('HG-Q1')['status'])
        self.assertEqual('COMMITTED', r.dispatcher.human_gate_commits.load('HG-Q1', ctx['source_gate_revision'])['status'])
        self.assertEqual('FORMING', s.candidate['maturity'])
        self.assertEqual([], s.candidate['decisions'])

    def test_new_open_instance_does_not_resume_older_journal(self):
        s, a, _ = self.start(); self.decide(s, a, 'REVISE: 调整后再审')
        a.runtime.open(s.review_packet)
        with self.assertRaisesRegex(ValueError, 'NO_PENDING'):
            a.runtime.processor.resume_pending('HG-Q1', a.runtime._graph('HG-Q1'), a.runtime._context)
        self.assertEqual('OPEN', a.runtime.dispatcher.human_gates.load('HG-Q1')['status'])

    def test_resume_receipts_preserve_old_completed_response(self):
        from aipe_vnext_m1.persistence.stores import ResumeReceiptStore, StoreConflict
        store = ResumeReceiptStore(self.fx.fx.root / 'receipt-test')
        first = {'gate_id':'HG-Q1','response_id':'one','status':'COMPLETED'}
        second = {'gate_id':'HG-Q1','response_id':'two','status':'COMPLETED'}
        store.save(first, response_id='one'); store.save(second, response_id='two')
        self.assertEqual(first, store.load('HG-Q1', 'one'))
        self.assertEqual(second, store.load('HG-Q1'))
        with self.assertRaises(StoreConflict): store.save(dict(first, status='STARTED'), response_id='one')

    def test_semantics_do_not_expand_agent_decision(self):
        for raw in ('看起来还行。', '这个方向感觉可以，再看看权限部分。', '可能接受', 'ACCEPT 如果先调整权限', '删除校友就业跟踪是不是可以？'):
            self.assertIn(normalize_decision(raw)['status'], {'REQUIRES_DECISION_CLARIFICATION', 'NO_FORMAL_DECISION'})
        with self.assertRaises(HumanDecisionRejected):
            normalize_decision('REJECT', interpretation={'normalized_decision': 'ACCEPT'})




class Retry02DecisionTests(unittest.TestCase):
    setUp = HumanDecisionAuthorityTests.setUp
    def tearDown(self):
        self.interaction_traces = [json.loads(p.read_text()) for p in self.fx.fx.root.glob('*/human-decisions/interaction-traces/*.json')]
        HumanDecisionAuthorityTests.tearDown(self)

    start = HumanDecisionAuthorityTests.start
    decide = HumanDecisionAuthorityTests.decide
    q2 = HumanDecisionAuthorityTests.q2

    def normal(self, gate='HG-Q1'):
        from aipe_vnext_m2.gates.consumer import GateReviewConsumer
        if gate == 'HG-Q2':
            s, a, _ = self.start(); self.decide(s, a)
            original = GateReviewConsumer.q2
            def normal_q2(*args, **kwargs):
                return original(*args, **dict(kwargs, convergence_mode='NORMAL'))
            with patch.object(GateReviewConsumer, 'q2', side_effect=normal_q2):
                s.continue_product(self.fx.host())
            self.assertEqual('NORMAL', s.review_packet['trace_anchors']['convergence_mode'])
            return s, a
        s, a = self.at_gate(gate)
        from aipe_vnext_m2.gates.evidence import create_production_gate_evidence_context
        trusted = create_production_gate_evidence_context(s.candidate, a.runtime.repository_binding, a.runtime.production_binding)
        packet = getattr(GateReviewConsumer, gate[-2:].lower())(s.candidate, trusted_evidence_context=trusted, mode='PRODUCTION', convergence_mode='NORMAL')
        a.runtime.open(packet)
        return s, a

    def at_gate(self, gate):
        if gate == 'HG-Q1':
            s, a, _ = self.start()
        else:
            s, a = self.q2()
            if gate == 'HG-Q3':
                self.decide(s, a)
                s.continue_product(self.fx.host(human_projection={'product_goal': '学生信息管理', 'major_areas': ['学生资料维护']}))
        return s, a

    def discussion(self, s, a, text, status='NO_FORMAL_DECISION'):
        before = s.candidate
        receipts = list((a.port.root / 'receipts').glob('*.json'))
        baselines = s.canonical_baseline_count
        result = self.decide(s, a, text)
        self.assertEqual(status, result.get('status'), result)
        self.assertIsNone(result['normalized_decision'])
        self.assertNotIn('human_decision_evidence', result)
        self.assertEqual(before, s.candidate)
        self.assertEqual('OPEN', a.runtime.dispatcher.human_gates.load(a.port.active_context()['gate_id'])['status'])
        self.assertEqual(receipts, list((a.port.root / 'receipts').glob('*.json')))
        self.assertEqual(baselines, s.canonical_baseline_count)
        self.assertIsNone(a.runtime.dispatcher.human_gates.load('HG-D1'))
        return result

    def test_POC01_selected_old_accept_after_observed_reject(self):
        s, a, ctx = self.start()
        old = self.log.user('ACCEPT'); self.log.user('REJECT')
        with self.assertRaisesRegex(HumanDecisionRejected, 'TEMPORALLY_SUPERSEDED'):
            s.submit_codex_decision(context_id=ctx['context_id'], interaction_id=old)
        self.assertEqual('FORMING', s.candidate['maturity'])
        self.assertFalse(s.candidate['decisions'])

    def test_POC01_existing_envelope_after_appended_reject(self):
        s, a, ctx = self.start(); old = self.log.user('ACCEPT')
        envelope = a.envelope(context_id=ctx['context_id'], interaction_id=old)
        self.log.user('不接受。')
        with self.assertRaisesRegex(HumanDecisionRejected, 'TEMPORALLY_SUPERSEDED'):
            a.port.submit(envelope)
        self.assertEqual('FORMING', s.candidate['maturity'])

    def test_POC02_original_normal_deferred_deletion(self):
        s, a = self.normal()
        self.discussion(s, a, '删除校友就业跟踪这个建议先不要执行，我们继续讨论。')


    def temporal(self, old_text, new_text):
        s, a, ctx = self.start(); old = self.log.user(old_text)
        e = a.envelope(context_id=ctx['context_id'], interaction_id=old)
        new = self.log.user(new_text)
        result = a.submit(context_id=ctx['context_id'], interaction_id=new)
        before = s.candidate
        with self.assertRaisesRegex(HumanDecisionRejected, 'TEMPORALLY_SUPERSEDED'):
            a.port.submit(e)
        with self.assertRaisesRegex(HumanDecisionRejected, 'TEMPORALLY_SUPERSEDED'):
            a.submit(context_id=ctx['context_id'], interaction_id=old)
        self.assertEqual(before, s.candidate)
        receipts = list((a.port.root / 'receipts').glob('*.json'))
        self.assertEqual(1, len(receipts))
        self.assertEqual(new, json.loads(receipts[0].read_text())['envelope']['observed_user_turn']['interaction_id'])
        traces = [json.loads(p.read_text()) for p in (a.port.root / 'interaction-traces').glob('*.json')]
        stale = [t for t in traces if t.get('status') == 'TEMPORALLY_SUPERSEDED']
        self.assertTrue(stale)
        self.assertEqual(old, stale[-1]['older']['interaction_id'])
        self.assertEqual(new, stale[-1]['newer']['interaction_id'])
        return s, a, result

    def test_T1_older_accept_after_newer_reject(self):
        s, a, r = self.temporal('ACCEPT', 'REJECT')
        self.assertEqual('FORMING', s.candidate['maturity'])
        self.assertEqual('REJECT', r['outcome'])

    def test_T2_older_accept_after_newer_revise(self):
        s, a, r = self.temporal('ACCEPT', '删除校友就业跟踪，调整后重新给我确认。')
        self.assertEqual('FORMING', s.candidate['maturity'])
        self.assertIsNone(r['accepted_decision'])

    def test_T3_older_revise_after_newer_accept(self):
        s, a, r = self.temporal('REVISE', 'ACCEPT')
        self.assertEqual('INTENT_ACCEPTED', s.candidate['maturity'])

    def test_T4_T5_same_replay_distinct_from_older(self):
        s, a, ctx = self.start(); old = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=old)
        new = self.log.user('ACCEPT'); latest = a.envelope(context_id=ctx['context_id'], interaction_id=new)
        a.port.submit(latest)
        with self.assertRaisesRegex(HumanDecisionRejected, 'REPLAYED'):
            a.port.submit(latest)
        with self.assertRaisesRegex(HumanDecisionRejected, 'TEMPORALLY_SUPERSEDED'):
            a.port.submit(e)

    def test_T6_gate_and_instance_isolation(self):
        s, a, _ = self.start(); self.decide(s, a, 'REJECT')
        a.runtime.open(s.review_packet)
        self.assertEqual('INTENT_ACCEPTED', self.decide(s, a)['candidate']['maturity'])
        s.continue_product(self.fx.host())
        self.assertEqual('DIRECTION_ACCEPTED', self.decide(s, a)['candidate']['maturity'])
        self.assertEqual(3, len(list((a.port.root / 'context-receipts').glob('*.json'))))

    def test_T7_candidate_order_isolation(self):
        s, a, _ = self.start()
        self.discussion(s, a, '权限这部分我有点疑问。')
        self.decide(s, a)
        # A fresh transcript deliberately starts with a LOWER order for Candidate B.
        self.log = SyntheticCodexTranscript(self.fx.fx.root)
        other = self.fx.fx.start(self.fx.host(), suffix='OTHER_CANDIDATE', goal=dict(self.fx.fx.goal, summary='学院权限审批管理'))
        b = CodexHumanDecisionAdapter._for_test(other._formal_runtime, self.log.path, self.log.thread)
        b.activate('HG-Q1')
        self.assertNotEqual(s.candidate['candidate_id'], other.candidate['candidate_id'])
        self.assertEqual('INTENT_ACCEPTED', self.decide(other, b)['candidate']['maturity'])

    def test_T8_older_reject_after_newer_accept(self):
        self.temporal('REJECT', 'ACCEPT')

    def test_T9_restart_retains_consumed_order(self):
        s, a, ctx = self.start(); old = self.log.user('ACCEPT'); self.decide(s, a, 'REJECT')
        r = a.runtime
        restored = FormalProductGateRuntime(r.workspace, r.repository, r.repository_binding, r.production_binding, r.candidate_id)
        b = CodexHumanDecisionAdapter._for_test(restored, self.log.path, self.log.thread)
        with self.assertRaisesRegex(HumanDecisionRejected, 'TEMPORALLY_SUPERSEDED'):
            b.submit(context_id=ctx['context_id'], interaction_id=old)

    def test_S9_normal_multiturn_discussion_then_accept(self):
        s, a = self.normal()
        for text in ('权限这部分我有点疑问。', '先看看学院管理员的边界。', '这个建议先别执行。'):
            self.discussion(s, a, text)
        self.assertEqual('INTENT_ACCEPTED', self.decide(s, a, '好，按现在调整后的方向接受。')['candidate']['maturity'])

    def test_COMBINED_discussion_reject_supersedes_accept(self):
        s, a, ctx = self.start(); old = self.log.user('接受，继续。')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=old)
        self.discussion(s, a, '等等，先不要推进，我们继续讨论。')
        self.decide(s, a, '当前方向不接受。')
        with self.assertRaisesRegex(HumanDecisionRejected, 'TEMPORALLY_SUPERSEDED'):
            a.port.submit(e)
        self.assertEqual('FORMING', s.candidate['maturity'])
        self.assertFalse(s.candidate['decisions'])

    def test_discussion_does_not_advance_formal_watermark(self):
        s, a, ctx = self.start(); old = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=old)
        self.discussion(s, a, '我对这个方案还有疑问。')
        self.assertFalse(list((a.port.root / 'context-receipts').glob('*.json')))
        self.assertEqual('INTENT_ACCEPTED', a.port.submit(e)['candidate']['maturity'])

    def test_agent_label_cannot_promote_discussion(self):
        s, a, _ = self.start()
        r = self.decide(s, a, '这个建议先不要执行，我们继续讨论', {'normalized_decision':'REVISE'})
        self.assertEqual('NO_FORMAL_DECISION', r['status'])
        self.assertFalse(list((a.port.root / 'receipts').glob('*.json')))



    def test_T5_different_older_interaction_is_not_duplicate(self):
        self.temporal('ACCEPT', 'REJECT')

    def test_ineligible_newer_turn_cannot_supersede(self):
        s, a, ctx = self.start(); old = self.log.user('ACCEPT')
        e = a.envelope(context_id=ctx['context_id'], interaction_id=old)
        self.log.user('REJECT', role='assistant')
        self.log.user('REJECT', event=False)
        self.assertEqual('INTENT_ACCEPTED', a.port.submit(e)['candidate']['maturity'])

    def test_normal_q2_discussion_remains_open(self):
        s, a = self.normal('HG-Q2')
        self.discussion(s, a, '我觉得角色关系还要再看看，先不要调整结构，我们继续讨论学院管理员权限。')
        self.assertIsNone(s.completion_authorization)


def _semantic_probe(text, expected):
    def test(self):
        if text == '接受，继续。':
            s, a, _ = self.start()
        else:
            s, a = self.normal()
        if expected in {'NO_FORMAL_DECISION', 'REQUIRES_DECISION_CLARIFICATION'}:
            self.discussion(s, a, text, expected)
        else:
            r = self.decide(s, a, text)
            self.assertEqual(expected, r['human_decision_evidence']['human_decision']['normalization_trace']['normalized_decision'])
            self.assertEqual('INTENT_ACCEPTED' if expected == 'ACCEPT' else 'FORMING', s.candidate['maturity'])
    return test


for _name, _text, _expected in [
    ('S1', '这个建议先不要执行，我们继续讨论', 'NO_FORMAL_DECISION'),
    ('S2', '这个方向我还没想好，我们继续讨论。', 'NO_FORMAL_DECISION'),
    ('S3', '这个建议我不太认同。', 'NO_FORMAL_DECISION'),
    ('S4', '这个点可以。', 'NO_FORMAL_DECISION'),
    ('S5', '接受当前方案，按这个方向继续。', 'ACCEPT'),
    ('S6', '删除校友就业跟踪，其他方向保留，调整后重新给我确认。', 'REVISE'),
    ('S7', '当前整体方向不接受，停止按这个方案推进。', 'REJECT'),
    ('S8', '先别这么定。', 'REQUIRES_DECISION_CLARIFICATION'),
    ('S10', '接受，继续。', 'ACCEPT'),
    ('S11', '这个建议不要。', 'NO_FORMAL_DECISION'),
    ('S12', '我对这个方案还有疑问。', 'NO_FORMAL_DECISION'),
    ('S13', '这里感觉有问题，我们再看看。', 'NO_FORMAL_DECISION'),
    ('S14', '这个思路先放着。', 'NO_FORMAL_DECISION'),
    ('S15', '这里改成学院负责审批，改完后重新给我确认。', 'REVISE'),
    ('S16', '把 A 从范围删除，其他接受，调整后再给我。', 'REVISE'),
    ('S17', '这个方向不接受。', 'REJECT'),
    ('S18', '删除校友就业跟踪。', 'REVISE'),
    ('S19', '接受当前方案，但是先别执行。', 'REQUIRES_DECISION_CLARIFICATION'),
    ('S21', '接受当前方案，停止按这个方案推进。', 'REQUIRES_DECISION_CLARIFICATION'),
    ('S20', '删除校友就业跟踪是不是可以？', 'REQUIRES_DECISION_CLARIFICATION'),
]:
    setattr(Retry02DecisionTests, 'test_' + _name + '_formal_semantics', _semantic_probe(_text, _expected))


def _gate_probe(gate, decision):
    def test(self):
        s, a = self.at_gate(gate); before = s.candidate
        if decision == 'DISCUSS':
            self.discussion(s, a, '这个结构先再讨论一下' if gate == 'HG-Q2' else '我还想再看看权限模型。')
        else:
            text = {'ACCEPT':'接受当前方案，按这个方向继续。', 'REVISE':'这里改成学院负责审批，改完后重新给我确认。', 'REJECT':'当前整体方向不接受，停止按这个方案推进。'}[decision]
            r = self.decide(s, a, text)
            if decision == 'ACCEPT' and gate == 'HG-Q2':
                self.assertEqual('DIRECTION_ACCEPTED', s.candidate['maturity'])
                self.assertIsNotNone(r['completion_authorization'])
                self.assertIsNotNone(a.runtime.require_completion_authorization())
            else:
                self.assertEqual(before, s.candidate)
        if gate == 'HG-Q2' and decision != 'ACCEPT':
            self.assertIsNone(s.completion_authorization)
        self.assertEqual(0, s.canonical_baseline_count)
        self.assertIsNone(a.runtime.dispatcher.human_gates.load('HG-D1'))
        self.assertIsNone(a.runtime.dispatcher.human_gates.load('HG-D2'))
    return test


for _gate in ('HG-Q2', 'HG-Q3'):
    for _decision in ('ACCEPT', 'DISCUSS', 'REVISE', 'REJECT'):
        setattr(Retry02DecisionTests, 'test_' + _gate[-2:] + '_' + _decision, _gate_probe(_gate, _decision))



# Minimal contrasts exercise the same public submit path in NORMAL and QUICK.
RETRY03_PAIRS = [
    ('这个建议先不要执行，我们继续讨论。', 'NO_FORMAL_DECISION',
     '这个建议不要采用，把当前方案改成第二种。', 'REVISE'),
    ('这个权限设计我不太喜欢，我们再看看。', 'NO_FORMAL_DECISION',
     '这个权限设计改成学院只能管理本学院数据。', 'REVISE'),
    ('我们再看看另一个可能性。', 'NO_FORMAL_DECISION',
     '采用第二种方案替换当前方案。', 'REVISE'),
    ('这个角色设计可以。', 'NO_FORMAL_DECISION',
     '当前 Q2 整体结构接受，按这个方向继续。', 'ACCEPT'),
    ('这个模块我不喜欢。', 'NO_FORMAL_DECISION',
     '当前 Q2 整体方向不接受，停止按这个方案推进。', 'REJECT'),
    ('先别这么定。', 'REQUIRES_DECISION_CLARIFICATION',
     '先别这么定，把权限范围改成只管理本学院数据。', 'REVISE'),
]
RETRY03_SENTENCES = [
    ('R1', '把学院管理员改成只管理本学院的数据。', 'REVISE'),
    ('R2', '这里改成学院管理员只看本学院数据，其他内容不变。', 'REVISE'),
    ('R3', '把审批权限从校级管理员调整到学院管理员，调整后再确认。', 'REVISE'),
    ('R4', '采用第二种角色方案替换当前方案，其他部分保持不变。', 'REVISE'),
    ('R5', '就业范围里删除校友就业跟踪，其余接受。', 'REVISE'),
    ('R6', '这个流程改成学院先审、学校终审。', 'REVISE'),
    ('bare_delete', '把 A 删除。', 'REVISE'),
    ('bare_replace', '这里改成 B。', 'REVISE'),
    ('bare_adjust', '角色权限调整为 C。', 'REVISE'),
    ('negative', '这个设计我觉得不太合理，我们再看看。', 'NO_FORMAL_DECISION'),
    ('role', '这个角色划分感觉有问题。', 'NO_FORMAL_DECISION'),
    ('analysis', '我们继续分析学院管理员权限。', 'NO_FORMAL_DECISION'),
    ('dislike', '我不喜欢这个设计。', 'NO_FORMAL_DECISION'),
    ('unreasonable', '这个权限设计不合理。', 'NO_FORMAL_DECISION'),
    ('negative_edit', '这个权限设计不合理，改成学院只能管理本学院数据。', 'REVISE'),
    ('explore', '我们再看看另外一种可能性。', 'NO_FORMAL_DECISION'),
    ('explore_question', '有没有别的可能性？', 'NO_FORMAL_DECISION'),
    ('explore_alternative', '这个方向先放着，我们讨论另一个方案。', 'NO_FORMAL_DECISION'),
    ('explore_more', '我还想看看其他可能性。', 'NO_FORMAL_DECISION'),
    ('ambiguous_direction', '这个方向暂时不要。', 'REQUIRES_DECISION_CLARIFICATION'),
    ('quick_accept', '接受，继续。', 'ACCEPT'),
    ('accept', '当前方案接受，按这个方向继续。', 'ACCEPT'),
    ('completion', 'Q2 整体结构没问题，继续 Product Completion。', 'ACCEPT'),
    ('reject', '当前整体方向不接受。', 'REJECT'),
    ('veto', '这个 Q2 方案否决，不按这个方向继续。', 'REJECT'),
    ('reject_product', '当前完整产品方案不接受，需要重新考虑整体方向。', 'REJECT'),
    ('field', '这个字段不要。', 'REVISE'),
    ('local_rejection', '这个建议我不同意。', 'NO_FORMAL_DECISION'),
    ('local_not_accept', '这个功能我不接受。', 'NO_FORMAL_DECISION'),
    ('negated_imperative', '不要把学院管理员改成学校管理员。', 'NO_FORMAL_DECISION'),
    ('discussion_complement', '我们讨论把学院管理员改成学校管理员。', 'NO_FORMAL_DECISION'),
    ('question_change', '能不能把学院管理员改成学校管理员？', 'REQUIRES_DECISION_CLARIFICATION'),
    ('withdraw_change', '把学院管理员改成学校管理员，先不要修改。', 'NO_FORMAL_DECISION'),
    ('local_hold_other_change', '这个建议先不要执行，把当前方案改成第二种。', 'REVISE'),
]


class Retry03SemanticTests(unittest.TestCase):
    setUp = HumanDecisionAuthorityTests.setUp
    tearDown = Retry02DecisionTests.tearDown
    start = HumanDecisionAuthorityTests.start
    decide = HumanDecisionAuthorityTests.decide
    q2 = HumanDecisionAuthorityTests.q2
    normal = Retry02DecisionTests.normal
    at_gate = Retry02DecisionTests.at_gate
    discussion = Retry02DecisionTests.discussion

    def formal(self, s, a, raw, expected):
        before = s.candidate
        gate = a.port.active_context()['gate_id']
        receipts = len(list((a.port.root / 'receipts').glob('*.json')))
        result = self.decide(s, a, raw)
        trace = result['human_decision_evidence']['human_decision']['normalization_trace']
        self.assertEqual(expected, trace['normalized_decision'])
        self.assertEqual(raw, trace['raw_human_input'])
        self.assertEqual(receipts + 1, len(list((a.port.root / 'receipts').glob('*.json'))))
        self.assertEqual('CLOSED', a.runtime.dispatcher.human_gates.load(gate)['status'])
        if expected == 'REVISE':
            self.assertEqual(raw, trace['revision_payload'])
            self.assertEqual(raw, result['revision_instruction'])
            self.assertIsNone(result['accepted_decision'])
        if expected != 'ACCEPT':
            self.assertEqual(before, s.candidate)
        elif gate != 'HG-Q3':
            self.assertEqual('INTENT_ACCEPTED' if gate == 'HG-Q1' else 'DIRECTION_ACCEPTED', s.candidate['maturity'])
        if gate == 'HG-Q2':
            if expected == 'ACCEPT':
                self.assertIsNotNone(s.completion_authorization)
            else:
                self.assertIsNone(s.completion_authorization)
        self.assertEqual(0, s.canonical_baseline_count)
        for downstream in ('HG-D1', 'HG-D2'):
            self.assertIsNone(a.runtime.dispatcher.human_gates.load(downstream))
        return result

    def test_P1_original_q2_revise_then_reopen(self):
        s, a = self.normal('HG-Q2')
        ctx = a.port.active_context()
        raw = '把学院管理员改为只管理本学院数据，其他结构不变，调整后重新给我确认。'
        self.formal(s, a, raw, 'REVISE')
        self.assertEqual('INTENT_ACCEPTED', s.candidate['maturity'])
        # Historical fixture labels its packet NORMAL but the Session is QUICK.
        # Retry04 real NORMAL lifecycle is covered by test_progression_policy.
        # Preserve the original Formal wording and explicit R2 revision below.
        with patch.object(s, '_run_id', s._run_id + '::HUMAN_REVISION'):
            revised, output = s._commit_direction(self.fx.host(
                '学院管理员只管理本学院数据。', 'AGENT_INFERENCE', ('line[2]',)))
            self.assertEqual('INTENT_ACCEPTED', revised['maturity'])
            self.assertNotEqual(ctx['candidate_ref']['candidate_hash'], revised['candidate_hash'])
            s._open_q2(revised, output)
        self.assertEqual('HG-Q2', s.open_gate['gate_id'])
        self.assertEqual('OPEN', s.open_gate['status'])
        self.assertGreater(a.port.active_context()['source_gate_revision'], ctx['source_gate_revision'])
        self.assertIsNone(s.completion_authorization)

    def test_P2_original_possibility_discussion(self):
        s, a = self.normal()
        self.discussion(s, a, '先保留这个方案，继续看看另外一个可能性。')

    def test_normal_U200_U203(self):
        s, a = self.normal('HG-Q2')
        for raw in ('学院管理员这个角色我觉得还不够清楚。', '我们看看还有没有另一种可能性。', '校级和学院级的边界再分析一下。'):
            self.discussion(s, a, raw)
            self.assertIsNone(s.completion_authorization)
        self.formal(s, a, '把学院管理员改为只管理本学院数据，其他结构保持不变，调整后重新给我确认。', 'REVISE')

    def test_quick_direct_accept(self):
        s, a, _ = self.start()
        self.formal(s, a, '接受，继续。', 'ACCEPT')

    def test_revision_authority_no_agent_expansion(self):
        s, a = self.normal('HG-Q2'); ctx = a.port.active_context()
        raw = '把学院管理员改为只管理本学院数据。'
        identity = self.log.user(raw)
        with self.assertRaisesRegex(HumanDecisionRejected, 'AUTHORITY_EXPANSION'):
            s.submit_codex_decision(context_id=ctx['context_id'], interaction_id=identity,
                interpretation={'normalized_decision': 'REVISE', 'revision_payload': raw + '同时删除校友企业合作权限。'})
        self.assertEqual('OPEN', s.open_gate['status'])
        self.assertIsNone(s.completion_authorization)
        self.assertEqual('REVISE', normalize_decision(raw)['normalized_decision'])


def _retry03_probe(gate, raw, expected):
    def test(self):
        s, a = self.normal(gate) if gate != 'HG-Q3' else self.at_gate(gate)
        if expected in {'NO_FORMAL_DECISION', 'REQUIRES_DECISION_CLARIFICATION'}:
            self.discussion(s, a, raw, expected)
        else:
            self.formal(s, a, raw, expected)
    return test


for _index, (_left, _le, _right, _re) in enumerate(RETRY03_PAIRS, 1):
    for _side, _raw, _outcome in [('left', _left, _le), ('right', _right, _re)]:
        setattr(Retry03SemanticTests, 'test_pair_%s_%s' % (_index, _side), _retry03_probe('HG-Q2', _raw, _outcome))

for _name, _raw, _outcome in [
    ('feedback_modify', '这个权限设计我不太喜欢，把学院管理员改为只能管理本学院数据。', 'REVISE'),
    ('feedback_no_change', '这个权限设计我不太喜欢，不过先不要调整，我们继续讨论。', 'NO_FORMAL_DECISION'),
    ('partial_accept_modify', '其他结构接受，但学院管理员改成只管理本学院数据。', 'REVISE'),
    ('delete_other_accept', '删除校友就业跟踪，其他内容接受。', 'REVISE'),
]:
    setattr(Retry03SemanticTests, 'test_mixed_' + _name, _retry03_probe('HG-Q2', _raw, _outcome))

for _gate, _cases in [
    ('HG-Q1', [('把就业范围里的校友就业跟踪删除，其他产品方向保留。', 'REVISE'),
               ('这个范围我还想再讨论。', 'NO_FORMAL_DECISION'),
               ('当前 Product Intent 接受。', 'ACCEPT'), ('当前产品定位不接受。', 'REJECT')]),
    ('HG-Q2', [('角色权限这里还需要继续讨论。', 'NO_FORMAL_DECISION'),
               ('把学院管理员权限限制在本学院。', 'REVISE'),
               ('当前整体结构接受。', 'ACCEPT'), ('当前整体结构不接受。', 'REJECT')]),
    ('HG-Q3', [('我还想再看看权限模型。', 'NO_FORMAL_DECISION'),
               ('把管理员权限调整为分级授权，其他完整产品内容保持不变。', 'REVISE'),
               ('当前 Complete Product 接受。', 'ACCEPT'), ('当前 Complete Product 不接受。', 'REJECT')]),
]:
    for _raw, _outcome in _cases:
        setattr(Retry03SemanticTests, 'test_' + _gate[-2:] + '_' + _outcome, _retry03_probe(_gate, _raw, _outcome))


class Retry03NormalizationTests(unittest.TestCase):
    pass


def _normalization_probe(raw, expected):
    def test(self):
        result = normalize_decision(raw)
        actual = result['normalized_decision'] or result['status']
        self.assertEqual(expected, actual, raw)
        self.assertEqual(raw, result['raw_human_input'])
        if expected == 'REVISE':
            self.assertEqual(raw, result['revision_payload'])
            self.assertFalse(result['product_claim_authority_granted'])
    return test


for _name, _raw, _outcome in RETRY03_SENTENCES:
    setattr(Retry03NormalizationTests, 'test_' + _name, _normalization_probe(_raw, _outcome))


if __name__ == '__main__': unittest.main()
