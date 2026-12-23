"""Formal reference consistency regressions using synthetic platform records."""
from tests.m2.confirmation_fixture import confirm
from copy import deepcopy
import json
from pathlib import Path
import unittest

from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests as Fixture
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.receipt_binding import resolve_validated_formal_boundary, matches_deferred_boundary
from aipe_vnext_m2.production.progression import WorkingContext


class FormalReceiptBindingTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    start = Fixture.start
    request = Fixture.request
    decide = Fixture.decide
    at_gate = Fixture.at_gate

    def restart(self, runtime):
        runtime._persist_formal_state()
        return type(runtime)(runtime.workspace, runtime.repository, runtime.repository_binding,
                             runtime.production_binding, runtime.candidate_id)

    def rejected(self, s, a):
        for reader in (lambda: WorkingContext(a.runtime).load(), lambda: s.progression,
                       lambda: WorkingContext(self.restart(a.runtime)).load()):
            with self.assertRaisesRegex(ValueError, 'FORMAL_RECEIPT_REFERENCE_INCONSISTENT'):
                reader()

    def write(self, path, receipt):
        receipt['envelope_hash'] = canonical_hash(receipt['envelope'])
        evidence = receipt['canonical_human_evidence']
        evidence['human_decision'] = deepcopy(receipt['envelope'])
        evidence['evidence_hash'] = canonical_hash({k:v for k,v in evidence.items() if k != 'evidence_hash'})
        path.write_text(json.dumps(receipt, ensure_ascii=False))

    def test_exact_p1_08_old_q1_later_human_cannot_release_q2(self):
        s,a = self.at_gate('HG-Q1')
        result = self.decide(s,a,'接受当前方案。')
        path = Path(result['human_decision_receipt']); original = json.loads(path.read_text())
        self.log.user('下一阶段切 QUICK'); s.interact(); confirm(self,s)
        state = s.working_context.load()
        self.assertEqual('HUMAN', state['progression_control'])
        self.assertEqual('AGENT', state['post_review_control'])
        self.assertEqual('HG-Q2', state['control_events'][-1]['current_stage'])
        self.assertFalse(s.open_gate)
        candidate = deepcopy(s.candidate)
        identity = self.log.user('继续由我推进。')
        observed = next(o for o in a._extract_observations(original['envelope']['decision_context']) if o['interaction_id'] == identity)
        projected = deepcopy(state); projected['progression_control'] = 'AGENT'
        projected.pop('post_review_control'); projected.pop('working_hash')
        projected['working_hash'] = canonical_hash(projected)
        s.working_context.path.write_text(json.dumps(projected))
        with self.assertRaisesRegex(ValueError,'persisted projection'): WorkingContext(a.runtime).load()
        altered = deepcopy(original); altered['envelope']['observed_user_turn'] = observed
        altered['envelope']['normalization_trace']['raw_human_input'] = observed['raw_human_input']
        self.write(path,altered)
        self.rejected(s,a)
        self.assertEqual(candidate,s.candidate)
        self.assertEqual(state['control_events'],projected['control_events'])
        path.write_text(json.dumps(original)); s.working_context.path.write_text(json.dumps(state))
        self.assertEqual('HUMAN',WorkingContext(self.restart(a.runtime)).load()['progression_control'])
        self.assertEqual('AGENT',s.working_context.load()['post_review_control'])

    def test_receipt_reference_matrix_recomputed_metadata(self):
        s,a = self.at_gate('HG-Q2'); result = self.decide(s,a)
        path = Path(result['human_decision_receipt']); original = json.loads(path.read_text())
        response_id = original['canonical_human_evidence']['response_id']
        context = original['envelope']['decision_context']
        other = self.log.user('继续由我推进。')
        turn = next(o for o in a._extract_observations(context) if o['interaction_id'] == other)
        variations = ['gate','context','candidate','version','outcome','decision','interaction','turn','order','timestamp','response','missing_context','packet','commit']
        for kind in variations:
            with self.subTest(kind=kind):
                receipt = deepcopy(original); env = receipt['envelope']; ev = receipt['canonical_human_evidence']
                if kind == 'gate': env['decision_context']['gate_id'] = 'HG-Q3'
                if kind == 'context': env['decision_context']['context_id'] = '0'*64
                if kind == 'candidate': ev['candidate_ref']['candidate_hash'] = '0'*64
                if kind == 'version': ev['candidate_ref']['candidate_version'] += 1
                if kind == 'outcome': ev['outcome'] = 'REVISE'
                if kind == 'decision': env['normalization_trace']['normalized_decision'] = 'REVISE'
                if kind == 'interaction': env['observed_user_turn']['interaction_id'] = other
                if kind == 'turn': env['observed_user_turn'] = deepcopy(turn)
                if kind == 'order': env['observed_user_turn']['ordering_identity'] += 100
                if kind == 'timestamp': env['observed_user_turn']['created_at'] = '2099-01-01T00:00:00Z'
                if kind == 'response': ev['response_id'] = 'USER_TURN_' + canonical_hash({'thread':turn['thread_id'],'interaction':other})
                if kind == 'missing_context': env.pop('decision_context')
                if kind == 'packet': ev['packet_hash'] = '0'*64
                if kind == 'commit': ev['commit_id'] = 'other'
                self.write(path,receipt)
                self.rejected(s,a)
                path.write_text(json.dumps(original))
        self.assertEqual(response_id,resolve_validated_formal_boundary(a.runtime,path)['response_id'])

    def test_response_and_receipt_cannot_disagree_with_journal_or_platform(self):
        import yaml
        s,a = self.at_gate('HG-Q2'); result = self.decide(s,a)
        path = Path(result['human_decision_receipt']); original = json.loads(path.read_text())
        evidence = original['canonical_human_evidence']; context = original['envelope']['decision_context']
        response = a.runtime.dispatcher.human_responses.load(evidence['response_id'])
        response_path = a.runtime.dispatcher.human_responses.path_for(evidence['response_id'])
        original_bytes = response_path.read_bytes()
        for paired in (False,True):
            with self.subTest(paired=paired):
                changed = deepcopy(response); changed['payload']['human_decision']['observed_user_turn']['ordering_identity'] += 100
                response_path.write_text(yaml.safe_dump(changed,allow_unicode=True))
                receipt = deepcopy(original); receipt['canonical_human_evidence']['response_hash'] = canonical_hash(changed)
                if paired: receipt['envelope'] = deepcopy(changed['payload']['human_decision'])
                self.write(path,receipt); self.rejected(s,a)
                path.write_text(json.dumps(original)); response_path.write_bytes(original_bytes)
        # Even agreement with a recomputed journal does not replace platform facts.
        journal_path = a.runtime.dispatcher.human_gate_commits.path_for(context['gate_id'],context['source_gate_revision'])
        journal_bytes = journal_path.read_bytes(); journal = yaml.safe_load(journal_bytes)
        from aipe_vnext_m1.human.responses import HumanResponseProcessor
        changed = deepcopy(response); changed['payload']['human_decision']['observed_user_turn']['ordering_identity'] += 100
        journal['response'] = changed
        journal['decision_fingerprint'] = HumanResponseProcessor._decision_fingerprint(changed,journal['source_gate'])
        journal['commit_id'] = journal['decision_fingerprint'][:24]
        receipt = deepcopy(original); receipt['envelope'] = changed['payload']['human_decision']
        ev = receipt['canonical_human_evidence']; ev.update(response_hash=canonical_hash(changed),commit_id=journal['commit_id'],decision_fingerprint=journal['decision_fingerprint'],evidence_id='FORMAL_HUMAN::'+journal['commit_id'])
        response_path.write_text(yaml.safe_dump(changed)); journal_path.write_text(yaml.safe_dump(journal)); self.write(path,receipt)
        self.rejected(s,a)
        response_path.write_bytes(original_bytes); journal_path.write_bytes(journal_bytes); path.write_text(json.dumps(original))

    def test_q2_accept_working_deferred_restart_before_after(self):
        s,a = self.at_gate('HG-Q1'); self.decide(s,a)
        self.log.user('下一阶段切 QUICK'); s.interact(); confirm(self,s)
        before = WorkingContext(self.restart(a.runtime)).load()
        self.assertEqual(('HUMAN','AGENT'),(before['progression_control'],before['post_review_control']))
        self.request(s,a); self.decide(s,a)
        after = WorkingContext(self.restart(a.runtime)).load()
        self.assertEqual('AGENT',after['progression_control']); self.assertNotIn('post_review_control',after)

    def test_same_gate_wrong_response_and_stale_context(self):
        s,a = self.at_gate('HG-Q2'); first = self.decide(s,a,'REVISE: 修改说明')
        self.request(s,a); self.decide(s,a,'审核后切 QUICK'); self.decide(s,a,'确认')
        event = deepcopy(s.working_context.load()['control_events'][-1])
        old = resolve_validated_formal_boundary(a.runtime,Path(first['human_decision_receipt']))
        self.assertFalse(matches_deferred_boundary(event,old))
        second = self.decide(s,a)
        path = Path(second['human_decision_receipt']); original = json.loads(path.read_text())
        altered = deepcopy(original)
        altered['canonical_human_evidence']['response_id'] = first['human_decision_evidence']['response_id']
        altered['canonical_human_evidence']['response_hash'] = first['human_decision_evidence']['response_hash']
        self.write(path,altered); self.rejected(s,a); path.write_text(json.dumps(original))

    def test_valid_gate_outcome_matrix_and_exact_context_matching(self):
        # Each row owns its fixture; preserves Q3 reset and REJECT continuation policy.
        for gate in ('HG-Q1','HG-Q2','HG-Q3'):
            for outcome in ('ACCEPT','REVISE','REJECT'):
                with self.subTest(gate=gate,outcome=outcome):
                    self.tearDown(); self.setUp()
                    s,a = self.at_gate(gate)
                    self.decide(s,a,'审核后切 QUICK'); self.decide(s,a,'确认')
                    event = deepcopy(s.working_context.load()['control_events'][-1])
                    result = self.decide(s,a,outcome)
                    boundary = resolve_validated_formal_boundary(a.runtime,Path(result['human_decision_receipt']))
                    self.assertTrue(matches_deferred_boundary(event,boundary))
                    for other_gate in ('HG-Q1','HG-Q2','HG-Q3'):
                        changed = deepcopy(boundary); changed['context']['gate_id'] = other_gate
                        self.assertEqual(other_gate == gate,matches_deferred_boundary(event,changed))
                    changed = deepcopy(boundary); changed['context']['context_id'] = 'different'
                    self.assertFalse(matches_deferred_boundary(event,changed))
                    expected = 'HUMAN' if gate == 'HG-Q3' and outcome == 'ACCEPT' else 'AGENT'
                    state = WorkingContext(self.restart(a.runtime)).load()
                    self.assertEqual(expected,state['progression_control']); self.assertNotIn('post_review_control',state)
                    if outcome == 'REJECT':
                        from aipe_vnext_m2.production.progression import require_rejection_resumed
                        with self.assertRaisesRegex(ValueError,'REQUIRES_NEW_REVIEW'): require_rejection_resumed(a.runtime)

    def test_two_sequential_boundaries_keep_their_own_events(self):
        s,a = self.at_gate('HG-Q1')
        first = self.decide(s,a,'ACCEPT，审核后切 NORMAL')
        self.log.user('下一阶段切 QUICK'); s.interact(); confirm(self,s)
        event = deepcopy(s.working_context.load()['control_events'][-1])
        q1 = resolve_validated_formal_boundary(a.runtime,Path(first['human_decision_receipt']))
        self.assertFalse(matches_deferred_boundary(event,q1))
        self.assertEqual('HUMAN',s.progression['progression_control'])
        self.request(s,a); second = self.decide(s,a)
        q2 = resolve_validated_formal_boundary(a.runtime,Path(second['human_decision_receipt']))
        self.assertTrue(matches_deferred_boundary(event,q2))
        self.assertEqual('AGENT',s.progression['progression_control'])
