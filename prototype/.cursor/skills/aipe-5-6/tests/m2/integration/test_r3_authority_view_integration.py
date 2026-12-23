from __future__ import annotations

import inspect
import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.governance import GuardrailEvaluator
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.packaging.identity import executable_tree_identity
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.synthesis import QuickShadowSynthesisRunner, RecordedStructuredHost
from tests.m2.r3_test_support import (
    assembler,
    candidate_content,
    responses,
    snapshot_factory,
    trusted_binding,
)


class R3AuthorityViewIntegrationTests(unittest.TestCase):
    def run_fixture(self, response_set=None):
        directory = tempfile.TemporaryDirectory()
        root = Path(directory.name)
        repository = CandidateRepository(
            root / "candidates", PathWritePolicy.create([root], [])
        )
        binding = trusted_binding(repository, "R3_AUTHORITY_VIEW_INTEGRATION")
        calls = []

        def one_snapshot(base, info):
            calls.append(dict(info))
            return snapshot_factory(base, info)

        runner = QuickShadowSynthesisRunner(
            repository_binding=binding,
            context_assembler=assembler(),
            host=RecordedStructuredHost(
                response_set or responses(),
                model_identity="TEST_MODEL",
                evidence_ref="STATIC_TEST_ONLY",
            ),
            snapshot_factory=one_snapshot,
        )
        result = runner.run(
            shadow_execution_id="SHADOW::R3::AUTHORITY_VIEW_INTEGRATION",
            candidate_id="R3_AUTHORITY_VIEW_INTEGRATION_TEST",
            metadata={"authority": "NON_AUTHORITATIVE", "activation": "NOT_ACTIVE"},
            accepted_input_content=candidate_content(),
            jit_by_task={},
        )
        return directory, runner, repository, binding, calls, result

    def test_one_snapshot_many_views_and_multi_version_bindings(self):
        directory, runner, repository, binding, calls, result = self.run_fixture()
        self.addCleanup(directory.cleanup)
        self.assertEqual("PASS", result.status)
        self.assertEqual(1, len(calls))
        self.assertEqual(1, len(result.authority_freezes))
        self.assertEqual(3, len(result.authority_views))
        self.assertEqual(3, len(result.evaluation_bindings))
        self.assertEqual(
            1,
            len({item["authority_snapshot_identity"] for item in result.verdicts}),
        )
        self.assertEqual(
            1,
            len({item["authority_snapshot_hash"] for item in result.verdicts}),
        )
        self.assertTrue(
            all(
                item["authority_class"] == "NON_AUTHORITATIVE_PROJECTION"
                for item in result.authority_views
            )
        )
        self.assertEqual(
            [1, 2, 3],
            [item["subject_candidate_version"] for item in result.evaluation_bindings],
        )
        self.assertEqual(
            [2, 3],
            [
                item["candidate_version"]
                for item in result.evaluation_bindings[-1]["lineage_steps"]
            ],
        )
        self.assertEqual(4, repository.read(result.verdicts[0]["candidate_id"])["candidate_version"])
        self.assertIs(runner.guardrail.repository_binding, binding)
        self.assertIs(runner.committer.repository_binding, binding)

    def test_repository_provenance_is_exact_across_binding_verdict_and_committer(self):
        directory, runner, _, binding, _, result = self.run_fixture()
        self.addCleanup(directory.cleanup)
        expected = (binding.binding_id, binding.binding_hash)
        self.assertEqual(
            {expected},
            {
                (item["repository_binding_id"], item["repository_binding_hash"])
                for item in result.evaluation_bindings
            },
        )
        self.assertEqual(
            {expected},
            {
                (item["repository_binding_id"], item["repository_binding_hash"])
                for item in result.verdicts
            },
        )
        self.assertIs(runner.committer.repository, binding.repository)

    def test_phase_local_snapshot_materialization_is_statically_absent(self):
        source = inspect.getsource(QuickShadowSynthesisRunner)
        self.assertNotIn("create_authority_snapshot", source)
        self.assertEqual(1, source.count("self.snapshot_factory("))

    def test_evaluator_has_no_per_call_repository_selection(self):
        parameters = inspect.signature(GuardrailEvaluator.evaluate).parameters
        self.assertNotIn("repository", parameters)
        self.assertNotIn("resolver", parameters)
        self.assertNotIn("root", parameters)

    def test_repair_creates_a_new_view_without_replacing_frozen_authority(self):
        directory, _, _, _, calls, result = self.run_fixture(responses(bad_first=True))
        self.addCleanup(directory.cleanup)
        self.assertEqual("PASS", result.status)
        self.assertEqual(1, result.repair_rounds)
        self.assertEqual(1, len(calls))
        self.assertEqual(
            1,
            len({item["authority_snapshot_hash"] for item in result.verdicts}),
        )
        self.assertTrue(
            any("REPAIR" in item["projection_purpose"] for item in result.authority_views)
        )


class ExecutableTreeIdentityTests(unittest.TestCase):
    def test_transient_cache_does_not_change_executable_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
            before = executable_tree_identity(root)
            cache = root / "__pycache__"
            cache.mkdir()
            (cache / "module.cpython-312.pyc").write_bytes(b"transient")
            (root / ".DS_Store").write_bytes(b"transient")
            after = executable_tree_identity(root)
            self.assertEqual(before.tree_hash, after.tree_hash)
            self.assertEqual(before.file_count, after.file_count)

    def test_failed_run_branch_precedes_shadow_binding_publication(self):
        runner = Path(__file__).resolve().parents[3] / "tools/m2_shadow/run_r3_shadow.py"
        source = runner.read_text(encoding="utf-8")
        failure_branch = source.index('if result.status != "PASS"')
        binding_publication = source.index('write_json(writer, "shadow/binding/shadow-binding.json"')
        self.assertLess(failure_branch, binding_publication)


if __name__ == "__main__":
    unittest.main()
