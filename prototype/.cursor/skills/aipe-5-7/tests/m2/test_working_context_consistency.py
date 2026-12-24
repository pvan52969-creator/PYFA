"""E1-IQ-01: real owner writes and deterministic cross-process assembly barriers."""
from copy import deepcopy
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from tests.m2 import test_advisory_checkpoint as fixtures
from tests.m2 import test_project_learnings as fx
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected
from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
from aipe_vnext_m2.production import convention_context as knowledge
from aipe_vnext_m2.production.progression import WorkingContext, MAX_ASSEMBLY_RETRIES


def commit_successor(t, s, a, value, output):
    try:
        output.send({'event': t.submit(s, a, value), 'pid': os.getpid()})
    except BaseException as exc:
        output.send({'error': repr(exc)})
    finally:
        output.close()


class WorkingContextConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.t = fixtures.CheckpointTests()
        self.t.setUp()

    def tearDown(self):
        self.t.tearDown()

    def prepared(self, gate='HG-Q1'):
        s, a, _ = self.t.setup_checkpoint(gate)
        payload = self.t.payload(s, a)
        old = self.t.submit(s, a, payload)
        self.t.request(s, a)
        successor = self.t.related(payload, old, 'SUPERSEDE')
        successor['decision_payload']['statement'] = 'Successor durable rule at assembly barrier.'
        self.t.knowledge(s, 'FACT')
        self.t.knowledge(s, 'CONVENTION')
        return s, a, old, successor

    def writer(self, s, a, value):
        ctx = multiprocessing.get_context('fork')
        receive, send = ctx.Pipe(duplex=False)
        process = ctx.Process(target=commit_successor, args=(self.t, s, a, value, send))
        process.start(); send.close()
        try:
            self.assertTrue(receive.poll(60), 'WRITER_TIMEOUT')
            result = receive.recv()
            process.join(20)
            self.assertEqual(0, process.exitcode)
            self.assertNotIn('error', result)
            self.assertNotEqual(os.getpid(), result['pid'])
            return result['event']
        finally:
            receive.close()
            if process.is_alive():
                process.terminate(); process.join(5)

    def assert_consistent(self, value):
        d, l, c = (value[key] for key in ('decision_context', 'learning_context', 'convention_context'))
        manifest = c['assembly_source_manifest']
        self.assertEqual(canonical_hash(manifest), c['assembly_generation_digest'])
        self.assertEqual(d['source_view_identity'], manifest['decision_source_identity'])
        self.assertEqual(d['source_view_identity']['identity']['candidate'], manifest['candidate_ref'])
        self.assertEqual(canonical_hash(d), manifest['decision_context_hash'])
        self.assertEqual(l['assembly_inputs'], c['assembly_inputs'])
        self.assertEqual(canonical_hash(d), c['assembly_inputs']['decision_context_hash'])
        self.assertEqual(l['source_view_hash'], c['source_view_hash'])
        self.assertEqual(l['source_view_hash'], manifest['learning_view_hash'])
        for key in ('project_ref', 'candidate_ref', 'binding_hash', 'gate'):
            self.assertEqual(manifest[key], c['execution_context'][key])
            self.assertEqual(manifest[key], c['assembly_inputs'][key])
        self.assertNotIn('CONVENTION', [row['learning_type'] for row in l['learnings']])
        return [row['decision_id'] for row in d['applicable_active_decisions']]

    def decision_timing(self, timing, gate='HG-Q1'):
        s, a, old, successor = self.prepared(gate)
        working = WorkingContext(a.runtime)
        before_candidate = deepcopy(s.candidate)
        events, calls = [], []
        original = knowledge.assemble_knowledge_context
        def commit():
            if not events:
                events.append(self.t.submit(s, a, successor) if gate == 'HG-Q2'
                              else self.writer(s, a, successor))
        def assemble(runtime, decision, **kwargs):
            calls.append(decision)
            commit()
            return original(runtime, decision, **kwargs)
        if timing == 'before':
            commit(); value = working.execution_snapshot()
        elif timing == 'decision':
            with patch.object(knowledge, 'assemble_knowledge_context', side_effect=assemble):
                value = working.execution_snapshot()
            self.assertEqual(2, len(calls))
        elif timing == 'knowledge':
            resolve = knowledge.resolve_conventions
            def during(*args, **kwargs):
                calls.append(kwargs['execution_context'])
                commit()
                return resolve(*args, **kwargs)
            with patch.object(knowledge, 'resolve_conventions', side_effect=during):
                value = working.execution_snapshot()
            self.assertEqual(2, len(calls))
        else:
            matches = working._assembly_matches
            def validated(value, manifest):
                result = matches(value, manifest)
                self.assertTrue(result)
                commit()
                return result
            with patch.object(working, '_assembly_matches', side_effect=validated):
                value = working.execution_snapshot()
        ids = self.assert_consistent(value)
        self.assertEqual([old['decision_id'] if timing == 'after' else events[0]['decision_id']], ids)
        fresh = read_active_decisions(workspace_root=s._workspace, candidate_id=s._candidate_id,
                                     production_binding=s._runtime_binding).to_dict()
        self.assertEqual([events[0]['decision_id']], [r['decision_id'] for r in fresh['active_decisions']])
        if gate == 'HG-Q2':
            self.assertEqual(before_candidate, s.candidate, 'Decision-only Q3 commit changed Candidate')
        else:
            self.assertNotEqual(before_candidate['candidate_hash'], s.candidate['candidate_hash'])
        output = os.environ.get('AIPE_CONSISTENCY_EVIDENCE_DIR')
        if output:
            Path(output, 'timing-' + gate + '-' + timing + '.json').write_text(json.dumps(
                {'old': old, 'new': events[0], 'working': value, 'fresh': fresh,
                 'candidate_before': before_candidate['candidate_hash'],
                 'candidate_after': s.candidate['candidate_hash'], 'real_process_writer': gate != 'HG-Q2'}, indent=2))

    def test_original_e1_iq_01_after_decision(self):
        self.decision_timing('decision')

    def test_writer_before_read(self):
        self.decision_timing('before')

    def test_writer_during_knowledge(self):
        self.decision_timing('knowledge')

    def test_writer_after_final_validation_allows_complete_old(self):
        self.decision_timing('after')

    def test_decision_only_supersede_candidate_unchanged(self):
        self.decision_timing('decision', gate='HG-Q2')

    def test_cross_process_stale_runtime_lifecycle_fails_closed(self):
        s, a, old, successor = self.prepared('HG-Q2')
        working = WorkingContext(a.runtime)
        candidate = deepcopy(s.candidate)
        lifecycle = deepcopy(a.runtime._lifecycle)
        original = knowledge.assemble_knowledge_context
        events = []
        def interleave(*args, **kwargs):
            if not events:
                events.append(self.writer(s, a, successor))
            return original(*args, **kwargs)
        with patch.object(knowledge, 'assemble_knowledge_context', side_effect=interleave):
            with self.assertRaisesRegex(HumanDecisionRejected, 'WORKING_CONTEXT_ASSEMBLY_UNSTABLE'):
                working.execution_snapshot()
        self.assertEqual(candidate, s.candidate)
        self.assertEqual(lifecycle, a.runtime._lifecycle)

    def knowledge_mutation(self, kind):
        s, a, _ = self.t.setup_checkpoint()
        store, old, subject = self.t.knowledge(s, kind)
        self.t.knowledge(s, 'FACT' if kind == 'CONVENTION' else 'CONVENTION')
        original = knowledge.resolve_conventions
        new, reads = [], []
        def interleave(*args, **kwargs):
            reads.append(kwargs['execution_context'])
            result = original(*args, **kwargs)
            if not new:
                value = deepcopy(subject); value['content']['statement'] = 'New knowledge generation'
                new.append(store.supersede_learning(old, value, promotion=fx.promotion(store, value)))
            return result
        with patch.object(knowledge, 'resolve_conventions', side_effect=interleave):
            value = WorkingContext(a.runtime).execution_snapshot()
        self.assertEqual(2, len(reads))
        self.assert_consistent(value)
        section, rows, key = (('convention_context', 'conventions', 'convention_id') if kind == 'CONVENTION'
                              else ('learning_context', 'learnings', 'learning_id'))
        self.assertEqual(new, [r[key] for r in value[section][rows]])

    def test_learning_supersede_between_projections(self):
        self.knowledge_mutation('FACT')

    def test_convention_supersede_between_projections(self):
        self.knowledge_mutation('CONVENTION')

    def test_gate_q2_to_q3_and_formal_claims_retry(self):
        s, a, _ = self.t.setup_checkpoint('HG-Q2')
        store, _, _ = self.t.knowledge(s)
        ids = {}
        for gate in ('HG-Q2', 'HG-Q3'):
            _, ids[gate], _ = self.t.knowledge(s, 'CONVENTION',
                content={'statement': gate + ' convention'},
                scope={'scope_type': 'GATE', 'project_ref': store.project, 'gate_id': gate})
        original = knowledge.assemble_knowledge_context
        calls = []
        def interleave(*args, **kwargs):
            calls.append(True)
            if len(calls) == 1:
                self.t.decide(s, a); self.t.request(s, a)
            return original(*args, **kwargs)
        with patch.object(knowledge, 'assemble_knowledge_context', side_effect=interleave):
            value = WorkingContext(a.runtime).execution_snapshot()
        self.assert_consistent(value)
        self.assertGreaterEqual(len(calls), 2)
        self.assertEqual('HG-Q3', value['convention_context']['execution_context']['gate']['gate_id'])
        self.assertEqual([ids['HG-Q3']], [r['convention_id'] for r in value['convention_context']['conventions']])

    def test_binding_activation_during_assembly_fails_closed(self):
        s, a, _ = self.t.setup_checkpoint()
        from aipe_vnext_m2.governance.runtime_activation import (
            _prepare_production_quick_binding, _activate_prepared_production_quick_binding)
        from tests.m2.authority_fixture import TREE
        other = self.t.fx.fx.root / 'alternate-skill'
        shutil.copytree(TREE, other, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        module = other / 'scripts/lib/aipe_vnext_m2/production/quick.py'
        module.write_bytes(module.read_bytes() + b'\n# Alternate synthetic binding.\n')
        binding = _prepare_production_quick_binding(skill_root=other, qualification_hash='3'*64)
        original = knowledge.assemble_knowledge_context
        calls = []
        def interleave(*args, **kwargs):
            result = original(*args, **kwargs)
            calls.append(True)
            if len(calls) == 1:
                _activate_prepared_production_quick_binding(binding.binding_id)
            return result
        with patch.object(knowledge, 'assemble_knowledge_context', side_effect=interleave):
            with self.assertRaisesRegex(HumanDecisionRejected, 'WORKING_CONTEXT_ASSEMBLY_UNSTABLE'):
                WorkingContext(a.runtime).execution_snapshot()
        self.assertLessEqual(len(calls), MAX_ASSEMBLY_RETRIES + 1)

    def test_continuous_churn_exhausts_exact_bound(self):
        s, a, _ = self.t.setup_checkpoint()
        store, old, subject = self.t.knowledge(s)
        original = knowledge.assemble_knowledge_context
        calls = []
        def interleave(*args, **kwargs):
            nonlocal old
            result = original(*args, **kwargs)
            calls.append(True)
            value = deepcopy(subject); value['content']['statement'] = 'Churn ' + str(len(calls))
            old = store.supersede_learning(old, value, promotion=fx.promotion(store, value))
            return result
        with patch.object(knowledge, 'assemble_knowledge_context', side_effect=interleave):
            with self.assertRaisesRegex(HumanDecisionRejected, '^WORKING_CONTEXT_ASSEMBLY_UNSTABLE$'):
                WorkingContext(a.runtime).execution_snapshot()
        self.assertEqual(MAX_ASSEMBLY_RETRIES + 1, len(calls))

    def test_precedence_exact_decision_no_duplicates_control_hash_read_only(self):
        s, a, old, successor = self.prepared()
        _, conflict, _ = self.t.knowledge(s, 'CONVENTION', content={'statement': 'Conflicting convention'},
            claim={'key': 'decision:' + old['decision_id'], 'value': 'contradiction'})
        working = WorkingContext(a.runtime)
        before = fx.tree(s._workspace)
        base_hash = canonical_hash(working.snapshot())
        with patch.object(s._host_edge, 'invoke', side_effect=AssertionError('HOST_CALLED')):
            value = working.execution_snapshot()
        self.assert_consistent(value)
        self.assertEqual(before, fx.tree(s._workspace))
        self.assertEqual(base_hash, canonical_hash({k: v for k, v in value.items()
            if k not in {'decision_context', 'learning_context', 'convention_context'}}))
        self.assertIn('HIGHER_AUTHORITY_CONFLICT', next(r['reasons'] for r in
            value['convention_context']['excluded'] if r['convention_id'] == conflict))
        original = knowledge.assemble_knowledge_context
        observations = []
        def interleave(runtime, decision, **kwargs):
            if not observations:
                self.writer(s, a, successor)
            result = original(runtime, decision, **kwargs)
            observations.append((deepcopy(decision), result[1].to_dict()))
            return result
        with patch.object(knowledge, 'assemble_knowledge_context', side_effect=interleave):
            value = working.execution_snapshot()
        self.assertEqual(2, len(observations))
        self.assert_consistent(value)
        self.assertEqual(value['decision_context'], observations[-1][0])
        self.assertIn('CLAIM_TARGET_UNRESOLVED', next(r['reasons'] for r in
            value['convention_context']['excluded'] if r['convention_id'] == conflict))
        self.assertNotEqual(observations[0][0], observations[1][0])

    def test_section_identity_mismatch_fails_closed_without_source_churn(self):
        s, a, _ = self.t.setup_checkpoint()
        original = knowledge.assemble_knowledge_context
        calls = []
        def mismatched(*args, **kwargs):
            learning, convention = original(*args, **kwargs)
            value = convention.to_dict()
            value['assembly_inputs']['decision_context_hash'] = '0' * 64
            calls.append(True)
            return learning, knowledge.ConventionContextProjection(json.dumps(value))
        before = fx.tree(s._workspace)
        with patch.object(knowledge, 'assemble_knowledge_context', side_effect=mismatched):
            with self.assertRaisesRegex(HumanDecisionRejected, 'WORKING_CONTEXT_ASSEMBLY_UNSTABLE'):
                WorkingContext(a.runtime).execution_snapshot()
        self.assertEqual(MAX_ASSEMBLY_RETRIES + 1, len(calls))
        self.assertEqual(before, fx.tree(s._workspace))

    def test_fresh_interpreter_assembly_no_chat(self):
        s, a, _ = self.t.setup_checkpoint()
        self.t.knowledge(s); self.t.knowledge(s, 'CONVENTION')
        self.t.log.path.unlink()
        before = fx.tree(s._workspace)
        code = '''import json, sys
from pathlib import Path
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
root=Path(sys.argv[1])
repo=CandidateRepository(root / 'candidate-repository', PathWritePolicy.create((root,), ()), read_only=True)
from aipe_vnext_m2.governance.repository_bootstrap import initialize_production_runtime_repository_bootstrap
from aipe_vnext_m2.governance.repository_binding import bind_production_runtime_repository
binding=resolve_active_production_quick_binding()
repository_binding=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repo, binding), repo)
r=FormalProductGateRuntime(root, repo, repository_binding, binding, sys.argv[2])
w=WorkingContext(r).execution_snapshot()
assert r._completion_authorization is None
print(json.dumps(w))'''
        # Rebind read-only repository identity; this issues no execution capability.
        result = subprocess.check_output([sys.executable, '-B', '-c', code,
            str(s._workspace), s._candidate_id], text=True)
        self.assert_consistent(json.loads(result))
        self.assertEqual(before, fx.tree(s._workspace))
