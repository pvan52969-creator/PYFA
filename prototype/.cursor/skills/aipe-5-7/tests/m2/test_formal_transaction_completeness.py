"""Single-record partial persistence; synthetic Human seam, real Formal kernel."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests as Fixture
from aipe_vnext_m2.gates.transaction_completeness import discover_formal_transactions, validated_formal_boundaries
from aipe_vnext_m2.production.progression import WorkingContext, require_rejection_resumed


class FormalTransactionCompletenessTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    start = Fixture.start
    request = Fixture.request
    decide = Fixture.decide
    at_gate = Fixture.at_gate

    def restart(self, runtime):
        return type(runtime)(runtime.workspace, runtime.repository, runtime.repository_binding,
                             runtime.production_binding, runtime.candidate_id)

    def retained(self, runtime):
        return {str(p):hashlib.sha256(p.read_bytes()).hexdigest()
                for p in runtime.workspace.rglob('*') if p.is_file()}

    def missing(self, s, a, result):
        path = Path(result['human_decision_receipt'])
        original = path.read_bytes()
        before = self.retained(a.runtime)
        path.unlink()
        after = self.retained(a.runtime)
        self.assertEqual({k:v for k,v in before.items() if k != str(path)}, after)
        transactions = discover_formal_transactions(a.runtime)
        transaction = next(t for t in transactions if t.get('response_id') == result['human_decision_evidence']['response_id'])
        self.assertEqual('COMMITTED', transaction['status'])
        self.assertFalse(transaction['receipt_present'])
        restarted = self.restart(a.runtime)
        for reader in (lambda: WorkingContext(a.runtime).load(),
                       lambda: WorkingContext(restarted).load(),
                       lambda: require_rejection_resumed(restarted),
                       lambda: a.port.require_no_pending_submission(),
                       lambda: s.continue_product(self.fx.host())):
            with self.assertRaisesRegex(ValueError, 'FORMAL_TRANSACTION_RECOVERY_REQUIRED'):
                reader()
        self.assertFalse(s.open_gate)
        self.assertFalse(path.exists())
        self.assertEqual(after, self.retained(a.runtime))
        return path, original

    def test_exact_p1_09_missing_reject_receipt(self):
        s,a = self.at_gate('HG-Q1',mode='QUICK')
        result = self.decide(s,a,'REJECT')
        with self.assertRaisesRegex(ValueError,'REQUIRES_NEW_REVIEW'):
            s.continue_product(self.fx.host())
        self.missing(s,a,result)

    def test_q1_outcomes_missing_receipt(self):
        self.outcomes('HG-Q1')

    def test_q2_outcomes_missing_receipt(self):
        self.outcomes('HG-Q2')

    def test_q3_outcomes_missing_receipt(self):
        self.outcomes('HG-Q3')

    def outcomes(self, gate):
        for outcome in ('ACCEPT','REVISE','REJECT'):
            with self.subTest(gate=gate,outcome=outcome):
                self.tearDown(); self.setUp()
                s,a = self.at_gate(gate)
                result = self.decide(s,a,outcome)
                candidate = s.candidate
                lifecycle = json.dumps(a.runtime._lifecycle,sort_keys=True)
                self.missing(s,a,result)
                self.assertEqual(candidate,s.candidate)
                self.assertEqual(lifecycle,json.dumps(a.runtime._lifecycle,sort_keys=True))

    def test_recovery_original_receipt_then_valid_human_resume(self):
        s,a = self.at_gate('HG-Q1',mode='QUICK')
        result = self.decide(s,a,'REJECT')
        path,original = self.missing(s,a,result)
        self.log.user('重新探索，恢复梳理。')
        # A new Human turn cannot manufacture lost persistence evidence.
        with self.assertRaisesRegex(ValueError,'FORMAL_TRANSACTION_RECOVERY_REQUIRED'):
            s.interact()
        # Restore the exact retained artifact, never synthesize a replacement.
        path.write_bytes(original)
        s.interact()
        require_rejection_resumed(a.runtime)
        s.continue_product(self.fx.host())
        self.assertEqual('HG-Q1',s.open_gate['gate_id'])
        self.decide(s,a,'ACCEPT')
        require_rejection_resumed(self.restart(a.runtime))

    def test_incomplete_context_without_submission_remains_pending(self):
        s,a = self.at_gate('HG-Q1')
        transactions = discover_formal_transactions(a.runtime)
        self.assertTrue(transactions)
        self.assertTrue(all(t['status'] == 'PENDING' for t in transactions))
        self.assertEqual([],validated_formal_boundaries(a.runtime))
        a.port.require_no_pending_submission()
        self.assertEqual('HG-Q1',s.open_gate['gate_id'])

    def test_processing_without_response_is_pending(self):
        s,a = self.at_gate('HG-Q1')
        with patch.object(a.runtime,'_issue_observed_human_evidence',side_effect=RuntimeError('injected persistence interruption')):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                self.decide(s,a,'REJECT')
        self.assertTrue(all(t['status']=='PENDING' for t in discover_formal_transactions(a.runtime)))
        self.assertEqual([],validated_formal_boundaries(a.runtime))
        with self.assertRaisesRegex(ValueError,'HUMAN_DECISION_RECOVERY_REQUIRED'):
            a.port.require_no_pending_submission()

    def test_pending_missing_receipt_is_not_completion(self):
        s,a = self.at_gate('HG-Q1')
        with patch.object(a.runtime,'_issue_observed_human_evidence',side_effect=RuntimeError('injected interruption')):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                self.decide(s,a,'REJECT')
        path = next((a.port.root/'receipts').glob('*.json'))
        path.unlink()
        self.assertTrue(all(t['status']=='PENDING' for t in discover_formal_transactions(a.runtime)))
        with self.assertRaisesRegex(ValueError,'HUMAN_DECISION_RECOVERY_REQUIRED:MISSING_PENDING_RECEIPT'):
            a.port.require_no_pending_submission()

    def test_evidence_issued_is_committed_but_not_applied(self):
        s,a = self.at_gate('HG-Q1')
        with patch.object(a.runtime,'apply_human_decision',side_effect=RuntimeError('injected application interruption')):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                self.decide(s,a,'ACCEPT')
        transactions = discover_formal_transactions(a.runtime)
        self.assertEqual('COMMITTED',transactions[-1]['status'])
        self.assertEqual([],validated_formal_boundaries(a.runtime))
        with self.assertRaisesRegex(ValueError,'HUMAN_DECISION_RECOVERY_REQUIRED'):
            a.port.require_no_pending_submission()

    def test_response_with_prepared_journal_is_not_completion(self):
        s,a = self.at_gate('HG-Q1')
        store = a.runtime.dispatcher.human_gate_commits
        with patch.object(store,'mark_committed',side_effect=RuntimeError('injected journal interruption')):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                self.decide(s,a,'ACCEPT')
        self.assertTrue(list(a.runtime.dispatcher.human_responses.root.glob('*.yaml')))
        self.assertTrue(all(t['status']=='PENDING' for t in discover_formal_transactions(a.runtime)))
        self.assertEqual([],validated_formal_boundaries(a.runtime))
        with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):
            a.port.require_no_pending_submission()

    def test_same_gate_old_receipt_does_not_replace_new_missing_transaction(self):
        s,a = self.at_gate('HG-Q1')
        first = self.decide(s,a,'REVISE: 修改说明')
        self.request(s,a)
        second = self.decide(s,a,'REJECT')
        self.assertTrue(Path(first['human_decision_receipt']).is_file())
        path,original = self.missing(s,a,second)
        transactions = [t for t in discover_formal_transactions(a.runtime) if t['status']=='COMMITTED']
        self.assertEqual(2,len(transactions))
        self.assertEqual(1,sum(t['receipt_present'] for t in transactions))
        path.write_bytes(original)
        with self.assertRaisesRegex(ValueError,'REQUIRES_NEW_REVIEW'):
            require_rejection_resumed(self.restart(a.runtime))

    def test_sequential_q1_q2_receipts_remain_distinct(self):
        s,a = self.at_gate('HG-Q1')
        first = self.decide(s,a,'ACCEPT')
        self.request(s,a)
        second = self.decide(s,a,'ACCEPT')
        self.missing(s,a,second)
        self.assertTrue(Path(first['human_decision_receipt']).is_file())
        transactions = discover_formal_transactions(a.runtime)
        self.assertEqual({'HG-Q1':True,'HG-Q2':False},
                         {t['context']['gate_id']:t['receipt_present'] for t in transactions if t['status']=='COMMITTED'})

    def test_complete_transaction_reload(self):
        s,a = self.at_gate('HG-Q2')
        self.decide(s,a,'ACCEPT')
        before = WorkingContext(a.runtime).load()
        restarted = self.restart(a.runtime)
        self.assertEqual(before,WorkingContext(restarted).load())
        self.assertEqual(2,len(validated_formal_boundaries(restarted)))
        restarted.human_decision_port.require_no_pending_submission()

    def test_unused_same_revision_context_is_not_a_committed_transaction(self):
        s,a = self.at_gate('HG-Q1')
        old = a.port.active_context()
        current = a.activate('HG-Q1')
        self.assertNotEqual(old['context_id'],current['context_id'])
        self.decide(s,a,'ACCEPT')
        transactions = discover_formal_transactions(a.runtime)
        states = {t['context']['context_id']:t['status'] for t in transactions}
        self.assertEqual('PENDING',states[old['context_id']])
        self.assertEqual('COMMITTED',states[current['context_id']])
        self.assertEqual(1,len(validated_formal_boundaries(a.runtime)))
