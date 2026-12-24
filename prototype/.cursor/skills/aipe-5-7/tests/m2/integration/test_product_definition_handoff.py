"""Actual Session composition through original owners in isolated synthetic fixtures."""
from copy import deepcopy
from contextlib import contextmanager, ExitStack
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

from tests.m2 import test_lifecycle_driving_control as fixture
from tests.m2.unit.test_product_definition_review_views import binding, bindings
from aipe_vnext_m2.product import review_views as views


def manifest(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


class ReviewTimingProbe:
    """Opt-in test-only wrappers: original return values and exceptions propagate.

    Inclusive timings overlap. Self timings exclude instrumented children only.
    No call arguments, authority payloads or return values are recorded.
    """
    def __init__(self, path):
        self.path = Path(path)
        self.started = time.perf_counter()
        self.frames, self.metrics, self.events, self.by_phase = [], {}, [], {}
        self.patches = ExitStack()
        self.last_flush = 0
        self.collections = 0

    @contextmanager
    def measure(self, name):
        frame = [name, time.perf_counter(), 0.0]
        self.frames.append(frame)
        empty = {'calls': 0, 'completed': 0, 'interrupted': 0, 'exceptions': 0,
                 'inclusive_seconds': 0.0, 'self_seconds': 0.0}
        metrics = [self.metrics.setdefault(name, dict(empty))]
        scope = next((f[0] for f in reversed(self.frames[:-1]) if f[0].startswith(('phase.', 'collection.'))), None)
        if scope:
            metrics.append(self.by_phase.setdefault(scope, {}).setdefault(name, dict(empty)))
        for metric in metrics:
            metric['calls'] += 1
        outcome = 'COMPLETED'
        try:
            yield
        except BaseException as exc:
            outcome = 'INTERRUPTED' if isinstance(exc, KeyboardInterrupt) else 'EXCEPTION'
            for metric in metrics:
                metric['interrupted' if outcome == 'INTERRUPTED' else 'exceptions'] += 1
            raise
        else:
            for metric in metrics:
                metric['completed'] += 1
        finally:
            elapsed = time.perf_counter() - frame[1]
            for metric in metrics:
                metric['inclusive_seconds'] += elapsed
                metric['self_seconds'] += max(0.0, elapsed - frame[2])
            self.frames.pop()
            if self.frames:
                self.frames[-1][2] += elapsed
            if name.startswith(('phase.', 'collection.')):
                self.events.append({'name': name, 'outcome': outcome,
                    'start_seconds': frame[1] - self.started, 'elapsed_seconds': elapsed})
            self.flush(force=outcome == 'INTERRUPTED')

    def flush(self, force=False):
        now = time.perf_counter()
        if force or now - self.last_flush >= 1:
            self.path.write_text(json.dumps({'elapsed_seconds': now - self.started,
                'metrics': self.metrics, 'by_phase': self.by_phase, 'events': self.events,
                'in_flight': [{'name': f[0], 'elapsed_seconds': now - f[1]} for f in self.frames]}, indent=2))
            self.last_flush = now

    def install(self):
        from aipe_vnext_m2.production import progression, quick
        from aipe_vnext_m2.inspection import active_decisions, runtime
        from aipe_vnext_m2.product import store
        from aipe_vnext_m2.gates import receipt_binding
        from aipe_vnext_m2.governance import runtime_activation
        from aipe_vnext_m2.prototype import lifecycle
        from aipe_vnext_m2.packaging import identity
        history_caller = views._collect.__code__
        targets = [(progression.WorkingContext, 'execution_snapshot', 'working.snapshot'),
            (progression.WorkingContext, 'load', 'working.load'),
            (store.CandidateRepository, 'read', 'candidate.read'),
            (store.CandidateRepository, '_validate_chain_through', 'candidate.chain'),
            (quick.QuickProductSession, 'product_definition_review', 'phase.review'),
            (lifecycle, 'validate_prototype_review', 'prototype.owner'),
            (active_decisions, 'read_active_decisions', 'active_decisions.read'),
            (runtime, 'inspect_runtime_authority', 'runtime.inspection'),
            (runtime, '_tree', 'identity.workspace_tree'),
            (runtime_activation, '_tree_hash', 'identity.source_tree_hash'),
            (runtime_activation, 'validate_production_quick_binding', 'identity.binding_verify'),
            (identity, 'tree_identity', 'identity.package_tree'),
            (receipt_binding, '_resolve_formal_boundary', 'receipt.verify'),
            (views, 'verify_committed_projection_source', 'candidate.projection_verify'),
            (views, '_collect', 'collection')]
        for owner, attr, label in targets:
            original = getattr(owner, attr)
            def wrapper(*args, _original=original, _label=label, **kwargs):
                name = _label
                if name == 'phase.review':
                    self.collections = 0
                if name == 'collection':
                    self.collections += 1
                    name = 'collection.before' if self.collections == 1 else 'collection.after'
                caller = sys._getframe(1)
                if name == 'working.load' and caller.f_code is history_caller:
                    name = 'working.additional_history'
                with self.measure(name):
                    return _original(*args, **kwargs)
            wrapped = wraps(original)(wrapper)
            self.patches.enter_context(patch.object(owner, attr, wrapped))
            # Patch already-imported aliases too; no alternate implementation.
            if not isinstance(owner, type):
                for module in tuple(sys.modules.values()):
                    if module and getattr(module, '__name__', '').startswith('aipe_vnext_m2.'):
                        for alias, value in tuple(vars(module).items()):
                            if value is original:
                                self.patches.enter_context(patch.object(module, alias, wrapped))

    def close(self):
        self.patches.close()
        self.flush(force=True)


class ProductDefinitionHandoffTests(unittest.TestCase):
    tearDown = fixture.LifecycleDrivingControlTests.tearDown
    at_gate = fixture.LifecycleDrivingControlTests.at_gate
    prototype_stage = fixture.LifecycleDrivingControlTests.prototype_stage

    def setUp(self):
        self.timing = None
        self.request_count = self.decision_count = 0
        if os.environ.get('AIPE_REVIEW_TIMING_PATH'):
            self.timing = ReviewTimingProbe(os.environ['AIPE_REVIEW_TIMING_PATH'])
            with self.phase('instrumentation.install'):
                self.timing.install()
            self.addCleanup(self.timing.close)
        with self.phase('setup'):
            fixture.LifecycleDrivingControlTests.setUp(self)

    @contextmanager
    def phase(self, name):
        if self.timing:
            with self.timing.measure('phase.' + name):
                yield
        else:
            yield

    def start(self, *args, **kwargs):
        with self.phase('Q1_Q2.start'):
            return fixture.LifecycleDrivingControlTests.start(self, *args, **kwargs)

    def request(self, *args, **kwargs):
        self.request_count += 1
        with self.phase('Q' + str(self.request_count) + '.prepare'):
            return fixture.LifecycleDrivingControlTests.request(self, *args, **kwargs)

    def decide(self, *args, **kwargs):
        self.decision_count += 1
        with self.phase('Q' + str(self.decision_count) + '.accept'):
            return fixture.LifecycleDrivingControlTests.decide(self, *args, **kwargs)

    def prototype(self, *args, **kwargs):
        with self.phase('prototype.generate'):
            return fixture.LifecycleDrivingControlTests.prototype(self, *args, **kwargs)

    def test_current_source_batch_and_no_q4_provisional(self):
        s, _ = self.start()
        s.working_context.note('working_assumption', 'U1待核验')
        s.working_context.note('open_issue', '公开联系信息尚待审')
        old = self.log.user('旧工作问题 PENDING'); s.interact()
        s.working_context.annotate(old, kind='direction', scope='公开信息')
        new = self.log.user('新工作方向：公开联系信息可空'); s.interact()
        s.working_context.annotate(new, kind='direction', scope='公开信息', supersedes=(old,))
        before = manifest(s._workspace)
        row = s.product_definition_review(content_bindings=bindings(s.candidate))
        self.assertEqual('MATCHES_ORIGINAL_OWNER_READ_BATCH', row['freshness'])
        self.assertEqual(s.candidate['intent'], row['current_context']['goal'])
        self.assertTrue(row['current_context']['assumptions'])
        self.assertTrue(row['current_context']['unresolved'])
        self.assertEqual(old, row['current_context']['historical_references'][0]['source']['id'])
        self.assertEqual([], row['current_context']['effective_decisions'])
        self.assertEqual('MISSING_CONTENT', row['handoff']['content_status'])
        self.assertIsNone(row['handoff']['baseline_ref'])
        self.assertEqual('FAIL', row['handoff']['m1_prd']['readiness']['result']['status'])
        self.assertEqual('NOT_PERFORMED', row['handoff']['host_semantic_review'])
        self.assertEqual('NOT_ISSUED_BY_REVIEW', row['handoff']['formal_authority'])
        self.assertEqual(before, manifest(s._workspace))
        self.assertFalse(s.open_gate)
        Path('/private/tmp/aipe-corrective-session-sample.json').write_text(
            json.dumps(row, ensure_ascii=False, indent=2))

    def test_r10_q4_handoff_without_construction_and_r12_no_formal_effect(self):
        s, a = self.prototype_stage(); self.prototype(s)
        self.request(s, a, '进入原型交互审核'); self.decide(s, a)
        before = manifest(s._workspace); stage = deepcopy(s.progression)
        row = s.product_definition_review(content_bindings=bindings(s.candidate))
        self.assertEqual('MATCHES_ORIGINAL_OWNER_READ_BATCH', row['freshness'])
        self.assertIsNotNone(row['handoff']['baseline_ref'])
        self.assertIsNotNone(row['handoff']['prototype_ref'])
        self.assertEqual(stage, row['next_eligible_action'])
        self.assertFalse(row['execution_authorization'])
        self.assertFalse(row['handoff']['build_authorized'])
        self.assertEqual('NOT_PERFORMED', row['handoff']['host_semantic_review'])
        self.assertEqual('NOT_ISSUED_BY_REVIEW', row['handoff']['formal_authority'])
        self.assertEqual(1, s.canonical_baseline_count)
        self.assertFalse(s.open_gate)
        self.assertEqual(before, manifest(s._workspace))
        Path('/private/tmp/aipe-corrective-session-sample.json').write_text(
            json.dumps(row, ensure_ascii=False, indent=2))

    def test_bound_negative_fixture_not_claimed_executed(self):
        s, _ = self.prototype_stage(); prototype = self.prototype(s)['prototype']
        case = {'case_id': 'cross_project_grant', 'source_refs': [binding(s.candidate, '/intent')],
                'prototype_content_hash': prototype['content_hash'], 'executed': True, 'status': 'PASS'}
        row = s.product_definition_review(constraint_cases=[case])
        self.assertEqual('EVIDENCE_INCOMPLETE', row['interaction_evidence']['cases'][0]['executed_interaction_evidence']['status'])

    def test_prototype_capture_identity_mismatch(self):
        s, _ = self.prototype_stage(); self.prototype(s)
        case = {'case_id': 'old_prototype', 'source_refs': [binding(s.candidate, '/intent')],
                'prototype_content_hash': '0'*64}
        self.assertEqual('STALE', s.product_definition_review(constraint_cases=[case])['interaction_evidence']['cases'][0]['executed_interaction_evidence']['status'])

    def test_stale_prototype_original_owner_rejects(self):
        s, _ = self.prototype_stage(); self.prototype(s)
        Path(s._formal_runtime._lifecycle['prototype']['preview_ref']).write_text('changed')
        before = manifest(s._workspace)
        with self.assertRaisesRegex(ValueError, 'PROTOTYPE_CONTENT_STALE'):
            s.product_definition_review()
        self.assertEqual(before, manifest(s._workspace))

    def test_artifact_freshness_content_and_source_identity(self):
        s, _ = self.start(); path = s._workspace/'prd.md'; path.write_text('源绑定审阅稿')
        identity = {'candidate_ref': views._ref(s.candidate), 'artifact_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        item = {'path': 'prd.md', 'role': 'CURRENT', 'source_binding': identity}
        self.assertEqual('MATCHES_DECLARED_SOURCE', s.product_definition_review(artifacts=[item])['change_impact']['artifacts'][0]['status'])
        path.write_text('正文发生变化，ID未变')
        self.assertEqual('STALE', s.product_definition_review(artifacts=[item])['change_impact']['artifacts'][0]['status'])
        item['role'] = 'HISTORICAL'
        self.assertEqual('HISTORICAL_REFERENCE', s.product_definition_review(artifacts=[item])['change_impact']['artifacts'][0]['status'])

    def test_prototype_updated_prd_stale(self):
        s, _ = self.prototype_stage(); prototype = self.prototype(s)['prototype']
        path = s._workspace/'prd.md'; path.write_text('旧原型交接')
        item = {'path': 'prd.md', 'role': 'CURRENT', 'source_binding': {
            'candidate_ref': views._ref(s.candidate), 'artifact_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'prototype_content_hash': prototype['content_hash']}}
        self.prototype(s)
        # Identical regenerated bytes preserve content identity; explicitly old hash must fail.
        item['source_binding']['prototype_content_hash'] = '0'*64
        self.assertEqual('STALE', s.product_definition_review(artifacts=[item])['change_impact']['artifacts'][0]['status'])

    def test_source_changes_during_read(self):
        s, _ = self.start(); original = views._collect; calls = []
        def collect(*args):
            value = original(*args); calls.append(True)
            if len(calls) == 2:
                value['lifecycle_hash'] = '0'*64
            return value
        before = manifest(s._workspace)
        with patch.object(views, '_collect', side_effect=collect):
            row = s.product_definition_review()
        self.assertEqual('STALE', row['freshness'])
        self.assertEqual([], row['current_context']['effective_decisions'])
        self.assertEqual('UNRESOLVED_SOURCE_CHANGED_DURING_REVIEW', row['next_eligible_action']['status'])
        self.assertEqual(before, manifest(s._workspace))

    def test_incomplete_reader_original_rejection_propagates(self):
        s, _ = self.start()
        with patch.object(type(s.working_context), 'execution_snapshot', side_effect=ValueError('ORIGINAL_OWNER_SOURCE_INCOMPLETE')):
            with self.assertRaisesRegex(ValueError, 'ORIGINAL_OWNER_SOURCE_INCOMPLETE'):
                s.product_definition_review()

    def test_foreign_artifact_path_rejected_without_write(self):
        s, _ = self.start(); before = manifest(s._workspace)
        with self.assertRaisesRegex(ValueError, 'REVIEW_ARTIFACT_PATH_INVALID'):
            s.product_definition_review(artifacts=[{'path': str(Path(__file__).resolve()), 'role': 'CURRENT'}])
        self.assertEqual(before, manifest(s._workspace))

    def test_original_owner_at_equivalent_prototype_stage(self):
        """Bounded control: same source and NORMAL/Q3/prototype lifecycle recipe.

        This measures an original snapshot, not a substitute for review assertions.
        Different fixture wall times must never be subtracted as API overhead.
        """
        s, _ = self.prototype_stage(); self.prototype(s)
        before = manifest(s._workspace)
        with self.phase('original_owner_control'):
            snapshot = s.working_context.execution_snapshot(consumer='REQUIREMENT')
        self.assertEqual('COMPLETE', snapshot['decision_context']['status'])
        self.assertEqual(before, manifest(s._workspace))
