"""Corrective06 bounded normal language; public ingress with packaged fixtures."""
import copy
import json
import os
from pathlib import Path
import unittest
from tests.m2 import test_pending_lifecycle as previous
from tests.m2 import test_confirmation_control as base

DATA = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/corrective06-control.json').read_text())


class NormalPathRecallTests(unittest.TestCase):
    fixture = base.ConfirmationControlTests.fixture
    turn = base.ConfirmationControlTests.turn
    unchanged = base.ConfirmationControlTests.unchanged
    q4 = previous.PendingLifecycleTests.q4

    def decline(self, raw, q4=False):
        f, s, a = self.q4() if q4 else self.fixture()
        before = copy.deepcopy(s.candidate)
        revisions = copy.deepcopy(a.runtime._lifecycle.get('prototype_revisions', []))
        prior_receipts = {p.name: p.read_bytes() for p in (a.port.root / 'receipts').glob('*.json')}
        old = self.turn(f, s, '切到 QUICK')['pending_control_request']
        handle = a.runtime._pending_control_request
        reply = self.turn(f, s, raw)
        self.assertEqual('CONTROL_DECLINED', reply['status'])
        self.assertEqual('CONTROL_RESPONSE_CONSUMED', reply['routing'])
        self.assertEqual('DECLINED', handle['status'])
        self.assertIsNone(a.runtime._pending_control_request)
        for kw in [{}, {'control_request_id': old['request_id']}, {'control_request_id': old['request_id']}]:
            self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, '确认', **kw)['status'])
            self.assertEqual('DECLINED', handle['status'])
            self.unchanged(s, before)
        self.assertEqual(prior_receipts, {p.name: p.read_bytes() for p in (a.port.root / 'receipts').glob('*.json')})
        self.assertEqual(revisions, a.runtime._lifecycle.get('prototype_revisions', []))
        if q4:
            self.assertEqual('HG-Q4', s.progression['next_formal_review'])
        print(json.dumps({'pid': os.getpid(), 'project_root': str(f.fx.fx.root), 'request_id': old['request_id'], 'terminal': handle['status'], 'live': a.runtime._pending_control_request, 'q4': q4}, ensure_ascii=False))

    def test_cancel_phrase_closes_pending(self):
        self.decline('取消吧')

    def test_keep_normal_phrase_closes_pending(self):
        self.decline('先保持 NORMAL')

    def test_cancel_then_new_request_gets_new_identity(self):
        f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
        old = self.turn(f, s, '切到 QUICK')['pending_control_request']; handle = a.runtime._pending_control_request
        self.turn(f, s, '取消吧')
        new = self.turn(f, s, '切到 QUICK')['pending_control_request']
        self.assertNotEqual(old['request_id'], new['request_id'])
        self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, '确认', control_request_id=old['request_id'])['status'])
        self.unchanged(s, before)
        self.turn(f, s, '确认', control_request_id=new['request_id']); self.unchanged(s, before, 1, 'AGENT')
        for request in [old, new]:
            self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, '确认', control_request_id=request['request_id'])['status'])
            self.unchanged(s, before, 1, 'AGENT')
        self.assertEqual('DECLINED', handle['status'])

    def test_q4_cancel_does_not_create_revision(self):
        self.decline('取消吧', q4=True)

    def test_q4_keep_normal_does_not_create_revision(self):
        self.decline('先保持 NORMAL', q4=True)

    def test_human_takeover_normal_phrases(self):
        for raw in ['我来接管', '切回 NORMAL', '后面我自己来']:
            with self.subTest(raw=raw):
                f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
                self.turn(f, s, '切到 QUICK'); self.turn(f, s, '确认')
                self.turn(f, s, raw)
                self.unchanged(s, before, 2)
                self.assertIsNone(a.runtime._pending_control_request)
                self.assertFalse(list((a.port.root / 'receipts').glob('*.json')))

    def test_confirmation_family_requires_live_pending(self):
        for raw in sorted(set(DATA['required_confirmations'] + DATA['audit05_confirmations'] + DATA['confirmation_variants'] + ['可以', '好'])):
            with self.subTest(raw=raw):
                f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
                self.assertEqual('NO_CONTROL_ACTION', self.turn(f, s, raw)['status'])
                self.assertIsNone(getattr(a.runtime, '_pending_control_request', None))
                self.unchanged(s, before)


def add_case(name, raw, kind):
    def test(self):
        if kind == 'decline':
            self.decline(raw)
            return
        f, s, a = self.fixture(); before = copy.deepcopy(s.candidate)
        if kind == 'confirmation':
            self.turn(f, s, '切到 QUICK')
        reply = self.turn(f, s, raw)
        self.assertEqual('PENDING_CONFIRMATION' if kind == 'intent' else 'CONTROL_CONFIRMED', reply['status'])
        self.unchanged(s, before, 0 if kind == 'intent' else 1, 'HUMAN' if kind == 'intent' else 'AGENT')
        self.assertFalse(list((a.port.root / 'receipts').glob('*.json')))
        if kind == 'confirmation':
            self.turn(f, s, raw); self.unchanged(s, before, 1, 'AGENT')
            event = s.working_context.load()['control_events'][0]
            self.assertEqual('CONFIRMED', event['confirmation']['status'])
            self.assertTrue(event['lineage']); self.assertTrue(event['event_hash'])
    test.__name__ = name
    setattr(NormalPathRecallTests, name, test)


for group, kind in [('audit05_intents', 'intent'), ('audit05_confirmations', 'confirmation'), ('audit05_declines', 'decline'), ('intent_variants', 'intent'), ('confirmation_variants', 'confirmation'), ('decline_variants', 'decline'), ('required_declines', 'decline'), ('required_confirmations', 'confirmation')]:
    for index, raw in enumerate(DATA[group], 1):
        add_case('test_' + group + '_' + str(index), raw, kind)
