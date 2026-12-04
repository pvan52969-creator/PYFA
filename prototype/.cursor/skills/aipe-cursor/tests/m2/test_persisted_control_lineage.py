"""Persisted control is a projection. All platform observations are synthetic."""
from tests.m2.confirmation_fixture import confirm, formal_handoff
from copy import deepcopy
import json
import unittest

from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests as Fixture
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.progression import WorkingContext


class PersistedControlLineageTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    start = Fixture.start
    request = Fixture.request
    decide = Fixture.decide
    at_gate = Fixture.at_gate
    prototype_stage = Fixture.prototype_stage

    def write(self, session, state):
        value = deepcopy(state)
        value.pop('working_hash', None)
        value['working_hash'] = canonical_hash(value)
        session.working_context.path.parent.mkdir(parents=True, exist_ok=True)
        session.working_context.path.write_text(json.dumps(value, ensure_ascii=False))

    def rehash_events(self, state):
        predecessor = None
        for event in state['control_events']:
            event['lineage']['predecessor_hash'] = predecessor
            event.pop('event_hash', None)
            event['event_hash'] = canonical_hash(event)
            predecessor = event['event_hash']

    def rejected(self, session, state):
        self.write(session, state)
        with self.assertRaisesRegex(ValueError, 'CONTROL_STATE_INCONSISTENT'):
            WorkingContext(session._formal_runtime).load()
        with self.assertRaisesRegex(ValueError, 'CONTROL_STATE_INCONSISTENT'):
            _ = session.progression

    def handoff(self):
        session, adapter = self.start()
        self.log.user('学院管理员只管理本学院，切 QUICK。')
        session.interact()
        confirm(self, session)
        return session, adapter

    def test_A_normal_initial_human(self):
        s, a = self.start()
        state = s.working_context.load()
        state['progression_control'] = 'HUMAN'
        self.write(s, state)
        self.assertEqual('HUMAN', s.progression['progression_control'])

    def test_B_exact_audit_retry06_p1(self):
        s, a = self.start()
        before = s.working_context.load()
        candidate, transcript = s.candidate, self.log.path.read_bytes()
        forged = deepcopy(before)
        forged['progression_control'] = 'AGENT'
        with self.assertRaisesRegex(ValueError, 'NO_AGENT_SELF_TAKEOVER'):
            s.working_context.save(forged)
        self.rejected(s, forged)
        self.assertEqual(candidate, s.candidate)
        self.assertEqual(transcript, self.log.path.read_bytes())
        self.assertEqual(before['records'], forged['records'])
        self.assertEqual([], forged.get('control_events', []))

    def test_C_quick_initial_agent(self):
        s, a = self.start('QUICK')
        state = s.working_context.load()
        state['progression_control'] = 'AGENT'
        self.write(s, state)
        self.assertEqual('AGENT', s.progression['progression_control'])

    def test_D_quick_initial_unproven_human(self):
        s, a = self.start('QUICK')
        state = s.working_context.load()
        state['progression_control'] = 'HUMAN'
        self.rejected(s, state)

    def test_E_valid_handoff_reload_without_adapter(self):
        s, a = self.handoff()
        a.runtime._codex_decision_adapter = None
        self.assertEqual('AGENT', WorkingContext(a.runtime).load()['progression_control'])
        self.assertEqual('QUICK', s.progression['mode'])
        r = a.runtime
        r._persist_formal_state()
        reloaded = type(r)(r.workspace, r.repository, r.repository_binding, r.production_binding, r.candidate_id)
        from aipe_vnext_m2.production.progression import mode
        self.assertEqual('QUICK', mode(reloaded))

    def test_F_nonhuman_and_recommendation_provenance(self):
        s, a = self.handoff()
        original = s.working_context.load()
        for mutate in ('role', 'raw', 'reference', 'event', 'boundary'):
            with self.subTest(mutate=mutate):
                state = deepcopy(original)
                event = state['control_events'][0]
                observed = event['observed_user_turn']
                if mutate == 'role': observed['raw_user_record']['payload']['role'] = 'assistant'
                if mutate == 'raw': observed['raw_human_input'] = '建议切 QUICK'
                if mutate == 'reference': event['human_interaction_reference'] = 'another-human'
                if mutate == 'event': observed['platform_user_event']['payload']['item']['type'] = 'AgentMessage'
                if mutate == 'boundary': event['lineage']['observation_context']['platform_boundary']['prefix_sha256'] = '0' * 64
                self.rehash_events(state)
                self.rejected(s, state)

    def test_G_cross_session(self):
        s, a = self.handoff()
        state = s.working_context.load()
        state['control_events'][0]['lineage']['product_session_id'] = 'OTHER_SESSION'
        self.rehash_events(state)
        self.rejected(s, state)

    def test_H_cross_candidate_and_version(self):
        s, a = self.handoff()
        original = s.working_context.load()
        for field, value in [('candidate_id', 'OTHER_CANDIDATE'), ('candidate_hash', '0' * 64), ('candidate_version', 999)]:
            with self.subTest(field=field):
                state = deepcopy(original)
                state['control_events'][0]['lineage']['candidate_ref'][field] = value
                self.rehash_events(state)
                self.rejected(s, state)

    def test_I_handoff_takeover_reload(self):
        s, a = self.handoff()
        self.log.user('这里我来'); s.interact()
        self.assertEqual('HUMAN', WorkingContext(a.runtime).load()['progression_control'])
        self.assertEqual('NORMAL', s.progression['mode'])

    def test_J_takeover_old_agent_projection_rejected(self):
        s, a = self.handoff()
        self.log.user('暂停自动推进'); s.interact()
        state = s.working_context.load(); state['progression_control'] = 'AGENT'
        self.rejected(s, state)

    def test_K_deleted_handoff_and_takeover(self):
        s, a = self.handoff()
        original = s.working_context.load()
        state = deepcopy(original); state['control_events'] = []
        self.rejected(s, state)
        self.write(s, original)
        self.log.user('切 NORMAL'); s.interact()
        state = s.working_context.load(); state['control_events'].pop()
        self.rejected(s, state)

    def test_L_reorder_with_recomputed_hash_chain(self):
        s, a = self.handoff()
        self.log.user('切 NORMAL'); s.interact()
        state = s.working_context.load(); state['control_events'].reverse()
        self.rehash_events(state)
        self.rejected(s, state)

    def test_M_duplicate_conflicting_missing_predecessor(self):
        s, a = self.handoff()
        original = s.working_context.load()
        for kind in ('duplicate', 'conflict', 'predecessor', 'from', 'invalid_to', 'hash'):
            with self.subTest(kind=kind):
                state = deepcopy(original); event = state['control_events'][0]
                if kind == 'duplicate': state['control_events'].append(deepcopy(event))
                if kind == 'conflict': event['to_control'] = 'HUMAN'
                if kind == 'from': event['from_control'] = 'AGENT'
                if kind == 'invalid_to': event['to_control'] = 'SYSTEM'
                self.rehash_events(state)
                if kind == 'predecessor': event['lineage']['predecessor_hash'] = 'missing'
                if kind == 'hash': event['event_hash'] = '0' * 64
                self.rejected(s, state)

    def test_N_quick_q3_reset_and_persisted_agent(self):
        s, a = self.at_gate('HG-Q3', 'QUICK')
        self.decide(s, a)
        self.assertEqual('HUMAN', WorkingContext(a.runtime).load()['progression_control'])
        state = s.working_context.load(); state['progression_control'] = 'AGENT'
        self.rejected(s, state)

    def test_O_normal_q4_persisted_agent(self):
        s, a = self.prototype_stage()
        state = s.working_context.load(); state['progression_control'] = 'AGENT'
        self.rejected(s, state)

    def test_P_cross_stage_and_q4_event_rebind(self):
        s, a = self.handoff()
        original = s.working_context.load()
        for stage in ('HG-Q2', 'HG-Q3', 'HG-Q4', 'HG-D1', 'UNKNOWN'):
            with self.subTest(stage=stage):
                state = deepcopy(original); state['control_events'][0]['current_stage'] = stage
                self.rehash_events(state); self.rejected(s, state)

    def test_Q_accept_post_control_reload(self):
        s, a = self.at_gate('HG-Q1')
        formal_handoff(self, s, a)
        self.decide(s, a, '接受当前方案。')
        self.assertEqual('AGENT', WorkingContext(a.runtime).load()['progression_control'])
        self.assertIsNone(s.working_context.load().get('post_review_control'))

    def test_R_revise_post_takeover_reload(self):
        s, a = self.at_gate('HG-Q1', 'QUICK')
        self.decide(s, a, '把管理员权限改为只管理本学院，后面切 NORMAL。')
        self.assertEqual('HUMAN', WorkingContext(a.runtime).load()['progression_control'])
        self.assertIn('本学院', json.dumps(s.working_context.snapshot(), ensure_ascii=False))

    def test_S_same_turn_freshness_and_new_handoff_after_takeover(self):
        s, a = self.handoff()
        self.assertIn('只管理本学院', json.dumps(WorkingContext(a.runtime).load(), ensure_ascii=False))
        self.log.user('切 NORMAL'); s.interact()
        self.log.user('切 QUICK'); s.interact(); confirm(self, s)
        self.assertEqual('AGENT', WorkingContext(a.runtime).load()['progression_control'])
        self.assertEqual(3, len(s.working_context.load()['control_events']))

    def test_T_open_gate_only_control_not_decision(self):
        s, a = self.at_gate('HG-Q1')
        packet, candidate = s.review_packet, s.candidate
        self.assertEqual('PENDING_CONFIRMATION', self.decide(s, a, '后面切 QUICK。')['status'])
        self.decide(s, a, '确认')
        self.assertEqual(packet, s.review_packet)
        self.assertEqual(candidate, s.candidate)
        self.assertEqual('HUMAN', s.progression['progression_control'])
        self.assertEqual('AGENT', WorkingContext(a.runtime).load()['post_review_control'])

    def test_U_legacy_missing_proof_fail_closed(self):
        s, a = self.handoff()
        state = s.working_context.load()
        state['control_events'][0].pop('lineage')
        self.rejected(s, state)

    def test_V_pending_takeover_stops_future_auto_open_reload(self):
        Fixture.test_S4_D8_takeover_during_host_stops_auto_open(self)

    def test_W_old_snapshot_cannot_delete_takeover_lineage(self):
        s, a = self.handoff()
        old = s.working_context.load()
        self.log.user('暂停自动推进'); s.interact()
        self.rejected(s, old)

    def test_X_recomputed_issuance_hash_does_not_authorize(self):
        s, a = self.handoff()
        original = s.working_context.load()
        original_trace = next((a.port.root / 'interaction-traces').glob('control-*.json'))
        original_bytes = original_trace.read_bytes()
        for kind in ('from', 'human', 'session', 'candidate', 'version', 'stage', 'order'):
            with self.subTest(kind=kind):
                state = deepcopy(original); event = state['control_events'][0]
                if kind == 'from': event['from_control'] = 'AGENT'
                if kind == 'human': event['observed_user_turn']['raw_user_record']['payload']['role'] = 'assistant'
                if kind == 'session': event['lineage']['product_session_id'] = 'OTHER'
                if kind == 'candidate': event['lineage']['candidate_ref']['candidate_id'] = 'OTHER'
                if kind == 'version': event['lineage']['candidate_ref']['candidate_version'] = 999
                if kind == 'stage': event['current_stage'] = 'HG-Q4'
                if kind == 'order': event['event_order'] += 1
                trace = {'control_event': {k:v for k,v in event.items() if k not in {'lineage','event_hash'}},
                         'lineage': {k:v for k,v in event['lineage'].items() if k != 'issuance_trace_hash'}}
                identity = canonical_hash(trace)
                path = original_trace.parent / ('control-' + identity + '.json')
                original_trace.unlink()
                path.write_text(json.dumps(trace, ensure_ascii=False))
                event['lineage']['issuance_trace_hash'] = identity
                self.rehash_events(state)
                try:
                    self.rejected(s, state)
                finally:
                    path.unlink(); original_trace.write_bytes(original_bytes)

    def test_Y_deleted_whole_quick_takeover_history(self):
        s, a = self.start('QUICK')
        self.decide(s, a, '把管理员权限改为只管理本学院，后面切 NORMAL。')
        state = s.working_context.load()
        state['control_events'] = []
        state['progression_control'] = 'AGENT'
        self.rejected(s, state)

    def test_Z_immediate_takeover_cancels_deferred_handoff(self):
        s, a = self.start()
        self.log.user('审核后切 QUICK'); s.interact(); confirm(self, s)
        self.assertEqual('AGENT', s.working_context.load()['post_review_control'])
        self.log.user('暂停自动推进'); s.interact()
        self.assertIsNone(s.working_context.load().get('post_review_control'))
        self.request(s, a); self.decide(s, a)
        self.assertEqual('HUMAN', WorkingContext(a.runtime).load()['progression_control'])

    def test_reconfirmation_stage_control_preserves_full_maturity(self):
        s, a = self.prototype_stage()
        s.revise_product_definition(earliest_gate='HG-Q1')
        self.log.user('切 QUICK'); s.interact(); confirm(self, s)
        self.assertEqual('FULL_PRODUCT_CANDIDATE', s.candidate['maturity'])
        self.assertEqual('AGENT', WorkingContext(a.runtime).load()['progression_control'])
        self.assertEqual('HG-Q1', s.progression['next_formal_review'])

    def test_resolution_receipt_rehash_cannot_change_outcome_or_binding(self):
        s, a = self.at_gate('HG-Q1')
        formal_handoff(self, s, a)
        self.decide(s, a, '接受当前方案。')
        path = next((a.port.root / 'receipts').glob('*.json'))
        original = json.loads(path.read_text())
        for kind in ('outcome', 'gate', 'candidate'):
            with self.subTest(kind=kind):
                receipt = deepcopy(original)
                evidence = receipt['canonical_human_evidence']
                if kind == 'outcome':
                    evidence['outcome'] = 'REVISE'
                    receipt['envelope']['normalization_trace']['normalized_decision'] = 'REVISE'
                    evidence['human_decision'] = deepcopy(receipt['envelope'])
                if kind == 'gate': evidence['gate_id'] = 'HG-Q3'
                if kind == 'candidate': evidence['candidate_ref']['candidate_hash'] = '0' * 64
                receipt['envelope_hash'] = canonical_hash(receipt['envelope'])
                evidence.pop('evidence_hash')
                evidence['evidence_hash'] = canonical_hash(evidence)
                path.write_text(json.dumps(receipt, ensure_ascii=False))
                with self.assertRaisesRegex(ValueError, 'CONTROL_STATE_INCONSISTENT:resolution lineage'):
                    WorkingContext(a.runtime).load()
        path.write_text(json.dumps(original, ensure_ascii=False))
        self.assertEqual('AGENT', s.progression['progression_control'])

    def test_same_turn_q4_revision_handoff_uses_valid_q3_stage(self):
        s, a = self.prototype_stage()
        candidate = s.candidate
        identity = self.log.user('删除按钮只给学院管理员显示，后面切 QUICK。')
        s.interact()
        confirm(self, s)
        state = WorkingContext(a.runtime).load()
        record = next(r for r in state['records'] if r['id'] == identity)
        self.assertEqual('原型交互设计', record['stage'])
        self.assertEqual('HG-Q3', state['control_events'][-1]['current_stage'])
        self.assertEqual('AGENT', state['progression_control'])
        self.assertEqual('HG-Q3', s.progression['next_formal_review'])
        self.assertEqual(candidate, s.candidate)
        self.assertFalse(s.open_gate)
        self.assertEqual(0, s.canonical_baseline_count)
        revisions = deepcopy(a.runtime._lifecycle['prototype_revisions'])
        for field, value in [('source', 'OTHER'), ('raw', 'OTHER'), ('candidate_ref', {})]:
            with self.subTest(field=field):
                a.runtime._lifecycle['prototype_revisions'] = deepcopy(revisions)
                a.runtime._lifecycle['prototype_revisions'][-1][field] = value
                with self.assertRaisesRegex(ValueError, 'CONTROL_STATE_INCONSISTENT:working stage'):
                    WorkingContext(a.runtime).load()
        a.runtime._lifecycle['prototype_revisions'] = revisions


if __name__ == '__main__':
    unittest.main()
