"""Finite normal semantic families through the existing public Human ingress."""
import copy
import json
from pathlib import Path
import unittest
from tests.m2 import test_normal_path_recall as previous
from aipe_vnext_m2.production import progression

DATA = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/corrective07-control.json').read_text())


class SemanticControlFamilyTests(unittest.TestCase):
    fixture = previous.NormalPathRecallTests.fixture
    turn = previous.NormalPathRecallTests.turn
    unchanged = previous.NormalPathRecallTests.unchanged
    q4 = previous.NormalPathRecallTests.q4
    decline = previous.NormalPathRecallTests.decline

    def exercise(self, raw, kind):
        if kind == 'decline':
            self.decline(raw)
            return
        f, s, a = self.fixture()
        before = copy.deepcopy(s.candidate)
        if kind == 'confirmation':
            old = self.turn(f, s, '切到 QUICK')['pending_control_request']
        reply = self.turn(f, s, raw)
        self.assertEqual('PENDING_CONFIRMATION' if kind == 'intent' else 'CONTROL_CONFIRMED', reply['status'])
        self.assertEqual('CONTROL_RESPONSE_CONSUMED', reply['routing'])
        self.unchanged(s, before, 0 if kind == 'intent' else 1, 'HUMAN' if kind == 'intent' else 'AGENT')
        self.assertFalse(list((a.port.root / 'receipts').glob('*.json')))
        if kind == 'intent':
            self.assertEqual('AWAITING_CONFIRMATION', a.runtime._pending_control_request['status'])
        else:
            event = s.working_context.load()['control_events'][0]
            self.assertEqual(raw, event['observed_user_turn']['raw_human_input'])
            self.assertEqual('切到 QUICK', event['confirmation']['source_human_turn']['raw_human_input'])
            self.assertEqual('CONFIRMED', event['confirmation']['status'])
            self.assertEqual(('HUMAN', 'AGENT'), (event['from_control'], event['to_control']))
            self.assertTrue(event['lineage']); self.assertTrue(event['event_hash'])
            self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, raw, control_request_id=old['request_id'])['status'])
            self.unchanged(s, before, 1, 'AGENT')

    def test_cancel_object_phrase_closes_pending(self):
        self.decline('取消这个切换')

    def test_cancel_this_switch_old_request_no_action(self):
        self.decline('取消这个切换')

    def test_cancel_family_variants(self):
        for raw in DATA['variants']['cancel']:
            with self.subTest(raw=raw): self.decline(raw)

    def test_keep_current_family_variants(self):
        for raw in DATA['variants']['keep-current']:
            with self.subTest(raw=raw): self.decline(raw)

    def test_reject_family_variants(self):
        for raw in DATA['variants']['reject-switch']:
            with self.subTest(raw=raw): self.decline(raw)

    def test_audit06_intent_misses(self):
        for raw in ['后面的步骤你接着推进吧', '下面你继续往下做']:
            with self.subTest(raw=raw): self.exercise(raw, 'intent')

    def test_audit06_confirmation_miss(self):
        self.exercise('没问题，就按这个切', 'confirmation')

    def test_confirmation_family_requires_live_pending(self):
        for raw in DATA['no_pending'] + DATA['variants']['confirmation']:
            with self.subTest(raw=raw):
                f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
                self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, raw)['status'])
                self.assertIsNone(getattr(a.runtime, '_pending_control_request', None))
                self.unchanged(s, before)

    def test_pronoun_direction_you_vs_me(self):
        f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
        self.assertEqual('PENDING_CONFIRMATION', self.turn(f, s, '后面你继续推进')['status'])
        self.unchanged(s, before)
        self.turn(f, s, '确认'); self.unchanged(s, before, 1, 'AGENT')
        self.turn(f, s, '后面我自己来'); self.unchanged(s, before, 2)
        self.assertIsNone(a.runtime._pending_control_request)

    def test_q4_cancel_this_switch_no_revision(self):
        self.decline('取消这个切换', q4=True)

    def test_cancel_then_new_request(self):
        f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
        old = self.turn(f, s, '切到 QUICK')['pending_control_request']; handle = a.runtime._pending_control_request
        self.turn(f, s, '取消这个切换')
        new = self.turn(f, s, '切到 QUICK')['pending_control_request']
        self.assertNotEqual(old['request_id'], new['request_id'])
        self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, '确认', control_request_id=old['request_id'])['status'])
        self.unchanged(s, before)
        self.turn(f, s, '没问题，就按这个切', control_request_id=new['request_id'])
        self.unchanged(s, before, 1, 'AGENT')
        self.assertEqual('DECLINED', handle['status'])
        for request in [old, new]:
            self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, '确认', control_request_id=request['request_id'])['status'])
            self.unchanged(s, before, 1, 'AGENT')

    def test_unknown_and_defer_keep_pending(self):
        f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
        old = self.turn(f, s, '切到 QUICK')['pending_control_request']
        for raw in DATA['defer'] + DATA['unknown'] + ['QUICK有什么区别？']:
            with self.subTest(raw=raw):
                reply = self.turn(f, s, raw)
                self.assertEqual('CLARIFICATION_REQUIRED', reply['status'])
                self.assertEqual('CONTROL_RESPONSE_CONSUMED', reply['routing'])
                self.assertEqual(old['request_id'], a.runtime._pending_control_request['request_id'])
                self.assertEqual('AWAITING_CONFIRMATION', a.runtime._pending_control_request['status'])
                self.unchanged(s, before)
        for raw in DATA['defer']:
            self.assertEqual('DEFER', progression.control_response(raw))


def add_case(name, raw, kind):
    def test(self): self.exercise(raw, kind)
    test.__name__ = name
    setattr(SemanticControlFamilyTests, name, test)


for case in DATA['audit06']:
    add_case('test_audit06_all_frozen_' + case['id'].replace('-', '_'), case['raw'], case['kind'])
for kind in ['intent', 'confirmation']:
    for index, raw in enumerate(DATA['variants'][kind], 1):
        add_case('test_' + kind + '_family_variant_' + str(index), raw, kind)
