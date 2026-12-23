"""Corrective05 public ingress regressions; fixtures are packaged."""
import copy
import json
from pathlib import Path
import unittest
from tests.m2 import test_confirmation_control as base
from tests.m2 import test_lifecycle_driving_control as lifecycle

DATA = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/corrective05-control.json').read_text())

class PendingLifecycleTests(unittest.TestCase):
    fixture = base.ConfirmationControlTests.fixture
    turn = base.ConfirmationControlTests.turn
    unchanged = base.ConfirmationControlTests.unchanged

    def q4(self):
        f = lifecycle.LifecycleDrivingControlTests(); f.setUp(); self.addCleanup(f.tearDown)
        s, a = f.prototype_stage()
        return f, s, a

    def decline(self, raw, explicit=False):
        f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
        old = self.turn(f, s, '切到 QUICK')['pending_control_request']
        handle = a.runtime._pending_control_request
        self.assertEqual('CONTROL_DECLINED', self.turn(f, s, raw)['status'])
        self.assertEqual('DECLINED', handle['status'])
        self.assertIsNone(a.runtime._pending_control_request)
        reply = self.turn(f, s, '确认', **({'control_request_id':old['request_id']} if explicit else {}))
        self.assertEqual('NO_CONTROL_ACTION', reply['status'])
        self.unchanged(s, before)
        self.assertFalse(list((a.port.root/'receipts').glob('*.json')))

    def test_decline_closes_pending(self):
        for raw in DATA['declines']:
            with self.subTest(raw=raw): self.decline(raw)

    def test_decline_then_confirm_is_no_action(self):
        self.decline('不用了')

    def test_declined_request_id_cannot_be_reused(self):
        self.decline('不用了', explicit=True)

    def test_decline_then_new_request_uses_new_request(self):
        f,s,a = self.fixture(); before = copy.deepcopy(s.candidate)
        old = self.turn(f,s,'切到 QUICK')['pending_control_request']
        self.turn(f,s,'不用了')
        new = self.turn(f,s,'切到 QUICK')['pending_control_request']
        self.assertNotEqual(old['request_id'],new['request_id'])
        self.turn(f,s,'确认',control_request_id=old['request_id']); self.unchanged(s,before)
        self.turn(f,s,'确认',control_request_id=new['request_id']); self.unchanged(s,before,1,'AGENT')
        self.turn(f,s,'确认',control_request_id=new['request_id']); self.unchanged(s,before,1,'AGENT')

    def test_q4_decline_does_not_create_product_revision(self):
        f,s,a = self.q4(); before=copy.deepcopy(s.candidate)
        revisions=copy.deepcopy(a.runtime._lifecycle.get('prototype_revisions',[]))
        self.turn(f,s,'切到 QUICK'); handle=a.runtime._pending_control_request
        self.assertEqual('CONTROL_DECLINED',self.turn(f,s,'不用了')['status'])
        self.assertEqual('DECLINED',handle['status']); self.assertIsNone(a.runtime._pending_control_request)
        self.assertEqual(revisions,a.runtime._lifecycle.get('prototype_revisions',[]))
        self.assertEqual('HG-Q4',s.progression['next_formal_review']);self.unchanged(s,before)

    def test_control_reply_consumed_before_product_meaning(self):
        f,s,a = self.q4(); before=copy.deepcopy(s.candidate)
        revisions=copy.deepcopy(a.runtime._lifecycle.get('prototype_revisions',[]))
        self.turn(f,s,'切到 QUICK')
        for raw in DATA['questions']+DATA['defers']+DATA['unknown']:
            r=self.turn(f,s,raw)
            self.assertEqual('CONTROL_RESPONSE_CONSUMED',r['routing'])
            self.assertEqual('CLARIFICATION_REQUIRED',r['status'])
            self.assertEqual('AWAITING_CONFIRMATION',a.runtime._pending_control_request['status'])
            self.assertEqual('HG-Q4',s.progression['next_formal_review'])
            self.assertEqual(revisions,a.runtime._lifecycle.get('prototype_revisions',[]));self.unchanged(s,before)
        self.assertEqual([],s.working_context.snapshot()['records'])

    def test_question_reply_not_product_revision(self):
        self.test_control_reply_consumed_before_product_meaning()

    def test_confirmation_reply_not_product_decision(self):
        f,s,a=self.fixture();before=copy.deepcopy(s.candidate)
        self.turn(f,s,'切到 QUICK'); r=self.turn(f,s,'确认')
        self.assertEqual('CONTROL_RESPONSE_CONSUMED',r['routing']); self.unchanged(s,before,1,'AGENT')
        self.assertEqual([],s.working_context.snapshot()['records'])
        self.assertFalse(list((a.port.root/'receipts').glob('*.json')))
        event=s.working_context.load()['control_events'][0]
        self.assertEqual('CONFIRMED',event['confirmation']['status'])
        self.assertEqual('切到 QUICK',event['confirmation']['source_human_turn']['raw_human_input'])
        self.assertTrue(event['lineage']); self.assertTrue(event['event_hash'])

    def test_pending_closed_restores_normal_product_routing(self):
        f,s,a=self.q4();self.turn(f,s,'切到 QUICK'); self.turn(f,s,'不用了')
        raw='把学生资料列表改成支持批量删除，并增加管理员审批。'
        before=len(a.runtime._lifecycle.get('prototype_revisions',[]))
        self.turn(f,s,raw)
        self.assertEqual(before+1,len(a.runtime._lifecycle['prototype_revisions']))
        self.assertEqual('HG-Q3',s.progression['next_formal_review'])
        self.assertIn(raw,[r['raw_human_input'] for r in s.working_context.snapshot()['records']])

    def test_formal_unknown_pending_reply_is_not_product_decision(self):
        f=base.fixtures.ProgressionPolicyTests(); f.setUp(); self.addCleanup(f.tearDown)
        s,a=f.at_gate('HG-Q1');before=copy.deepcopy(s.candidate);packet=copy.deepcopy(s.review_packet)
        self.turn(f,s,'切到 QUICK')
        for raw in ['接受当前方案','为什么？','我先考虑一下']:
            self.assertEqual('CLARIFICATION_REQUIRED',self.turn(f,s,raw)['status'])
            self.assertEqual(before,s.candidate); self.assertEqual(packet,s.review_packet)
            self.assertEqual('HG-Q1',s.open_gate['gate_id'])
            self.assertFalse(list((a.port.root/'receipts').glob('*.json')))
        self.assertEqual('CONTROL_DECLINED',self.turn(f,s,'不用了')['status'])


def add_case(name,raw,kind):
    def test(self):
        f,s,a=self.fixture();before=copy.deepcopy(s.candidate)
        if kind=='confirmation':self.turn(f,s,'切到 QUICK')
        reply=self.turn(f,s,raw)
        self.assertEqual('PENDING_CONFIRMATION' if kind=='intent' else 'CONTROL_CONFIRMED',reply['status'])
        self.unchanged(s,before,0 if kind=='intent' else 1,'HUMAN' if kind=='intent' else 'AGENT')
        if kind=='confirmation':
            self.turn(f,s,raw);self.unchanged(s,before,1,'AGENT')
    test.__name__=name;setattr(PendingLifecycleTests,name,test)
for group,kind in [('audit04_intents','intent'),('audit04_confirmations','confirmation'),('intent_variants','intent'),('confirmation_variants','confirmation')]:
    for index,raw in enumerate(DATA[group],1):add_case('test_'+group+'_'+str(index),raw,kind)
