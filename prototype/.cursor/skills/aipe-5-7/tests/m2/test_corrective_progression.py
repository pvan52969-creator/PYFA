import hashlib
import unittest
from pathlib import Path
from aipe_vnext_m2.production.progression import control_intent

class CorrectiveProgressionIntentTests(unittest.TestCase):
    def test_exact_real_turn_and_positive_forms(self):
        exact = (Path(__file__).parent / 'fixtures/exact-real-turn.txt').read_text()
        self.assertEqual(hashlib.sha256(exact.encode()).hexdigest(), '20e5988fc831672395043b22b8cdf4d4fdac7282dcbf6a7d8201deeb4073c53e')
        self.assertEqual('AGENT', control_intent(exact)[0])
        for raw in ('切 QUICK','接下来切换到 QUICK，由 Agent 继续推进','我授权将 progression control 从 HUMAN 切换到 AGENT'):
            self.assertEqual('AGENT', control_intent(raw)[0])
    def test_false_positive_and_conflict_forms_fail_closed(self):
        for raw in ('不要切 QUICK','能不能切 QUICK？','如果切 QUICK 会发生什么？','用户说“切 QUICK”是什么意思？','授权切 QUICK，但不要切 QUICK'):
            self.assertIsNone(control_intent(raw)[0])
        for raw in ('切回 NORMAL','我现在接管 progression control，从 AGENT 切回 HUMAN'):
            self.assertEqual('HUMAN', control_intent(raw)[0])

    def test_semantic_matrix(self):
        import json
        cases = json.loads((Path(__file__).parent / 'fixtures/control-intent-matrix.json').read_text())
        for case in cases:
            with self.subTest(case=case['id'], raw=case['text']):
                self.assertEqual(case['expected'], control_intent(case['text'])[0])

    def test_public_matrix_and_repetition(self):
        import json
        from tests.m2.test_progression_policy import ProgressionPolicyTests
        cases = json.loads((Path(__file__).parent / 'fixtures/control-intent-matrix.json').read_text())
        repeats = {'auditor-negative-QUESTION', 'auditor-positive-scoped', 'auditor-positive-arrow', 'producer-exact'}
        for case in cases:
            for repetition in range(2 if case['id'] in repeats else 1):
                with self.subTest(case=case['id'], repetition=repetition):
                    fixture = ProgressionPolicyTests()
                    fixture.setUp()
                    try:
                        session, adapter = fixture.start()
                        before = session.candidate
                        fixture.log.user(case['text'])
                        session.interact()
                        state = session.working_context.load()
                        events = state.get('control_events', [])
                        self.assertEqual(before, session.candidate)
                        self.assertFalse(session.open_gate)
                        self.assertFalse(list((adapter.port.root / 'receipts').glob('*.json')))
                        self.assertEqual('HUMAN', session.progression['progression_control'])
                        if case['expected'] == 'AGENT':
                            self.assertEqual([], events)
                            self.assertEqual('PENDING_CONFIRMATION', getattr(adapter.runtime, '_pending_control_request', {}).get('status', '').replace('AWAITING_CONFIRMATION','PENDING_CONFIRMATION'))
                            fixture.log.user('确认'); session.interact()
                            events = session.working_context.load().get('control_events', [])
                            self.assertEqual(1, len(events))
                            self.assertEqual('AGENT', events[0]['to_control'])
                        elif case['expected'] is None:
                            self.assertEqual([], events)
                        print(json.dumps({'public_case': case['id'], 'repetition': repetition,
                            'raw': case['text'], 'test_observation': True, 'status': 'PASS',
                            'progression': session.progression, 'events': events,
                            'candidate_unchanged': before == session.candidate,
                            'maturity_unchanged': before['maturity'] == session.candidate['maturity'],
                            'product_decisions_unchanged': before['decisions'] == session.candidate['decisions']}, ensure_ascii=False), flush=True)
                    finally:
                        fixture.tearDown()

    def test_true_process_restart_and_takeover_twice(self):
        import json
        import os
        import shutil
        import subprocess
        import sys
        import tempfile
        candidate = Path(__file__).resolve().parents[2]
        env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1',
               'PYTHONPATH': str(candidate / 'scripts/lib') + os.pathsep + str(candidate)}
        for sequence in range(2):
            with tempfile.TemporaryDirectory(prefix='corrective-restart-') as folder:
                descriptor = Path(folder) / 'project.json'
                pids = []
                try:
                    for phase in ('create', 'takeover', 'reload'):
                        command = [sys.executable, '-B', '-m', 'tests.m2.control_restart_worker', phase, str(descriptor)]
                        result = subprocess.run(command, cwd=candidate, env=env, capture_output=True, text=True, timeout=120)
                        self.assertEqual(0, result.returncode, result.stderr)
                        evidence = json.loads(result.stdout)
                        pids.append(evidence['pid'])
                        print(json.dumps({'restart_sequence': sequence, 'command': command,
                                          'exit_code': result.returncode, 'process_terminated': True, **evidence}, ensure_ascii=False), flush=True)
                        self.assertTrue(evidence['candidate_unchanged'])
                    self.assertEqual(3, len(set(pids)))
                finally:
                    if descriptor.exists():
                        shutil.rmtree(json.loads(descriptor.read_text())['root'])

    def test_turn_scope_withhold_and_target_order(self):
        from aipe_vnext_m2.production.progression import _control_clauses, _resolve_control_turn
        for raw in ('我授权切 QUICK，但现在先不要执行。', '现在先不要执行，我授权切 QUICK。',
                    '若我在下一轮确认，切 QUICK。', '上周的操作记录如下：\n切 QUICK。',
                    '以下为原话摘录：\n切 QUICK。', '练习用例的输入如下：\n切 QUICK。',
                    '李四留言如下：\n切 QUICK。', '等条件满足再执行，切 QUICK。'):
            with self.subTest(raw=raw):
                self.assertEqual('NO_CONTROL_ACTION', _resolve_control_turn(raw)[0])
                self.assertTrue(any(c.role in {'WITHHOLD','NON_EXECUTABLE'} for c in _control_clauses(raw)))
        for raw in ('切 QUICK，切回 NORMAL', '切回 NORMAL，切 QUICK'):
            self.assertIsNone(control_intent(raw)[0])

    def test_metamorphic_intent_boundaries(self):
        import json
        cases = json.loads((Path(__file__).parent / 'fixtures/control-intent-matrix.json').read_text())
        cases = [case for case in cases if case.get('group') == 'metamorphic']
        self.assertGreaterEqual(len(cases), 40)
        for case in cases:
            with self.subTest(case=case['id'], category=case['category']):
                self.assertEqual(case['expected'], control_intent(case['text'])[0])
