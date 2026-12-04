"""Public reachable progression closure; synthetic Human provenance only."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests as Fixture
from aipe_vnext_m2.gates.recovery_guard import require_no_unresolved_formal_recovery
from aipe_vnext_m2.gates.transaction_completeness import discover_formal_transactions
from aipe_vnext_m2.completion.contracts import validate_completion_authorization_fact


class FormalRecoveryGuardTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    start = Fixture.start
    request = Fixture.request
    decide = Fixture.decide
    at_gate = Fixture.at_gate
    prototype = Fixture.prototype
    prototype_stage = Fixture.prototype_stage

    def snapshot(self):
        return {str(p.relative_to(self.fx.fx.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.fx.fx.root.rglob('*') if p.is_file()}

    def remove(self, result):
        path = Path(result['human_decision_receipt'])
        raw = path.read_bytes()
        before = self.snapshot()
        path.unlink()
        key = str(path.relative_to(self.fx.fx.root.resolve()))
        self.assertEqual({k:v for k,v in before.items() if k != key}, self.snapshot())
        return path, raw

    def blocked(self, s, a, actions):
        before = self.snapshot()
        candidate = s.candidate
        lifecycle = json.dumps(a.runtime._lifecycle, sort_keys=True)
        authorization = s.completion_authorization
        for name, action in actions.items():
            with self.subTest(entry=name):
                with self.assertRaisesRegex(ValueError, 'RECOVERY_REQUIRED'):
                    action()
                self.assertEqual(before, self.snapshot(), name)
                self.assertEqual(candidate, s.candidate)
                self.assertEqual(lifecycle, json.dumps(a.runtime._lifecycle, sort_keys=True))
                self.assertEqual(authorization, s.completion_authorization)

    def test_exact_p1_10_documented_adapter_open_q2_missing_q1_receipt(self):
        s,a = self.at_gate('HG-Q1')
        first = self.decide(s,a,'ACCEPT')
        self.request(s,a)
        self.assertEqual('HG-Q2', s.open_gate['gate_id'])
        context = a.port.active_context()
        turn = self.log.user('ACCEPT')
        path,raw = self.remove(first)
        transactions = discover_formal_transactions(a.runtime)
        self.assertTrue(any(t['status']=='COMMITTED' and not t['receipt_present'] for t in transactions))
        gate = s.open_gate
        self.blocked(s,a,{
            'session_submit': lambda:s.submit_codex_decision(context_id=context['context_id'],interaction_id=turn),
            'adapter_submit': lambda:a.submit(context_id=context['context_id'],interaction_id=turn),
            'continue': lambda:s.continue_product(self.fx.host()),
            'completion': a.runtime.require_completion_authorization,
        })
        self.assertEqual(gate, a.runtime.dispatcher.human_gates.load('HG-Q2'))
        self.assertIsNone(s.completion_authorization)
        path.write_bytes(raw)
        result = a.submit(context_id=context['context_id'],interaction_id=turn)
        self.assertEqual('DIRECTION_ACCEPTED',result['candidate']['maturity'])
        self.assertEqual('COMPLETION_AUTHORIZED',result['completion_authorization']['outcome'])

    def test_port_guard_after_envelope_before_reservation(self):
        s,a = self.at_gate('HG-Q1')
        first = self.decide(s,a)
        self.request(s,a)
        context = a.port.active_context()
        turn = self.log.user('ACCEPT')
        envelope = a.envelope(context_id=context['context_id'],interaction_id=turn)
        self.remove(first)
        self.blocked(s,a,{'port_submit':lambda:a.port.submit(envelope)})

    def test_adapter_mixed_control_rejected_before_control_or_trace(self):
        s,a = self.at_gate('HG-Q1')
        first = self.decide(s,a)
        self.request(s,a)
        context = a.port.active_context()
        turn = self.log.user('ACCEPT，审核后切 QUICK。')
        self.remove(first)
        self.blocked(s,a,{'adapter_envelope':lambda:a.envelope(context_id=context['context_id'],interaction_id=turn)})

    def test_q1_reject_and_revise_adapter_next_entry(self):
        for outcome in ('REJECT','REVISE'):
            with self.subTest(outcome=outcome):
                self.tearDown(); self.setUp()
                s,a = self.at_gate('HG-Q1',mode='QUICK')
                context = a.port.active_context()
                result = self.decide(s,a,outcome)
                path,raw = self.remove(result)
                turn = self.log.user('重新探索，恢复梳理。')
                self.blocked(s,a,{
                    'adapter_submit':lambda:a.submit(context_id=context['context_id'],interaction_id=turn),
                    'continue':lambda:s.continue_product(self.fx.host()),
                    'human_resume':s.interact,
                    'open_next':lambda:a.runtime.open({'gate_id':'HG-Q2'}),
                })
                self.assertFalse(path.exists())
                path.write_bytes(raw)
                s.interact()
                s.continue_product(self.fx.host())
                self.assertEqual('HG-Q1',s.open_gate['gate_id'])
                self.decide(s,a,'ACCEPT')
                require_no_unresolved_formal_recovery(a.runtime)

    def test_q2_outcomes_block_q3(self):
        for outcome in ('ACCEPT','REVISE','REJECT'):
            with self.subTest(outcome=outcome):
                self.tearDown(); self.setUp()
                s,a = self.at_gate('HG-Q2')
                context = a.port.active_context()
                result = self.decide(s,a,outcome)
                self.remove(result)
                self.blocked(s,a,{
                    'adapter_submit':lambda:a.submit(context_id=context['context_id']),
                    'continue':lambda:s.continue_product(self.fx.host()),
                    'open_q3':lambda:a.runtime.open({'gate_id':'HG-Q3'}),
                    'completion':a.runtime.require_completion_authorization,
                })

    def test_held_completion_authorization_rechecks_recovery(self):
        from aipe_vnext_m2.completion.contracts import (
            _issue_completion_authorization_fact, _ISSUED_COMPLETION_AUTHORIZATIONS)
        s,a = self.at_gate('HG-Q2')
        result = self.decide(s,a,'ACCEPT')
        fact = a.runtime.require_completion_authorization()
        path,raw = self.remove(result)
        action = lambda:validate_completion_authorization_fact(
            fact,s.candidate,production_binding_hash=a.runtime.production_binding.binding_hash)
        issued_count = len(_ISSUED_COMPLETION_AUTHORIZATIONS)
        self.blocked(s,a,{
            'held_authorization_consumer':action,
            'issuer':lambda:_issue_completion_authorization_fact(
                s.candidate, human_evidence=result['human_decision_evidence'],
                accepted_decision=result['accepted_decision'],
                production_binding_hash=a.runtime.production_binding.binding_hash, runtime=a.runtime),
        })
        self.assertEqual(issued_count,len(_ISSUED_COMPLETION_AUTHORIZATIONS))
        path.write_bytes(raw)
        self.assertIs(fact,action())

    def test_open_q3_missing_predecessor_blocks_adapter(self):
        s,a = self.at_gate('HG-Q2')
        result = self.decide(s,a)
        self.request(s,a)
        self.assertEqual('HG-Q3',s.open_gate['gate_id'])
        context = a.port.active_context()
        turn = self.log.user('ACCEPT')
        self.remove(result)
        self.blocked(s,a,{'q3_adapter':lambda:a.submit(context_id=context['context_id'],interaction_id=turn)})

    def test_open_q4_missing_q3_blocks_adapter(self):
        s,a = self.at_gate('HG-Q3')
        result = self.decide(s,a)
        self.prototype(s); self.request(s,a,'进入原型审核')
        self.assertEqual('HG-Q4',s.open_gate['gate_id'])
        context = a.port.active_context()
        turn = self.log.user('ACCEPT')
        self.remove(result)
        self.blocked(s,a,{'q4_adapter':lambda:a.submit(context_id=context['context_id'],interaction_id=turn)})

    def test_q3_missing_blocks_prototype_and_q4_before_callback(self):
        s,a = self.at_gate('HG-Q3')
        result = self.decide(s,a)
        self.remove(result)
        callback = Mock(side_effect=AssertionError('downstream callback'))
        self.blocked(s,a,{
            'prototype':lambda:s.generate_prototype(callback,consistency_reviewer=callback),
            'q3_prerequisite':a.runtime.require_q3_acceptance,
            'q4_open':lambda:a.runtime.open({'gate_id':'HG-Q4'}),
            'handoff':lambda:s.engineering_handoff(consumer_policy='Q4_ENABLED'),
        })
        callback.assert_not_called()

    def test_q4_missing_blocks_classification_and_engineering(self):
        s,a = self.prototype_stage()
        self.prototype(s); self.request(s,a,'进入原型审核')
        result = self.decide(s,a,'REJECT')
        self.remove(result)
        self.blocked(s,a,{
            'classification':lambda:s.classify_prototype_revision(impact='PRODUCT_MEANING',reason='调整规则'),
            'handoff':lambda:s.engineering_handoff(consumer_policy='Q4_ENABLED'),
            'revision':s.revise_product_definition,
        })

    def test_direct_apply_cannot_recover_interrupted_submission(self):
        s,a = self.at_gate('HG-Q1')
        captured = []
        def interrupt(evidence):
            captured.append(evidence)
            raise RuntimeError('interrupted application')
        with patch.object(a.runtime,'apply_human_decision',side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError,'interrupted'):
                self.decide(s,a,'ACCEPT')
        self.blocked(s,a,{
            'direct_apply':lambda:a.runtime.apply_human_decision(captured[0]),
            'working_activation':a.activate_working,
            'working_route':lambda:a.route_working(s,self.fx.host()),
        })

    def test_restarted_guard_idempotent_read_only_diagnostics(self):
        s,a = self.at_gate('HG-Q2')
        result = self.decide(s,a)
        path,raw = self.remove(result)
        r = a.runtime
        restarted = type(r)(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
        self.blocked(s,a,{
            'first':lambda:require_no_unresolved_formal_recovery(r),
            'repeat':lambda:require_no_unresolved_formal_recovery(r),
            'restarted':lambda:require_no_unresolved_formal_recovery(restarted),
        })
        self.assertTrue(discover_formal_transactions(restarted))
        self.assertEqual(s.candidate,restarted.repository.read(restarted.candidate_id))
        self.assertTrue(restarted.dispatcher.human_gates.load('HG-Q2'))
        path.write_bytes(raw)
        self.assertEqual(2,len(require_no_unresolved_formal_recovery(restarted)))
