from __future__ import annotations

from dataclasses import replace
import inspect
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE = SKILL_ROOT.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import (  # noqa: E402
    GuardrailEvaluator,
    TrustedRepositoryBootstrapContext,
    bind_shadow_runtime_repository,
    bind_test_runtime_repository,
    create_trusted_test_bootstrap_context,
    initialize_shadow_runtime_repository_bootstrap,
    validate_trusted_repository_bootstrap_context,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy  # noqa: E402
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository  # noqa: E402
from aipe_vnext_m2.governance.runtime_evidence import (  # noqa: E402
    resolve_runtime_evidence_source_binding,
)
from tests.m2.r2_fixtures import candidate, delta, snapshot  # noqa: E402


EXECUTION = "TEST::R2_AUTHORITY_VIEW_CORRECTIVE_03"


class RuntimeBootstrapCorrectiveTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        temporary = Path(self.temporary.name)
        self.repository_a = self._repository(temporary / "repository-a")
        self.repository_b = self._repository(temporary / "repository-b")
        self.context_a = create_trusted_test_bootstrap_context(
            self.repository_a, test_runtime_id=f"{EXECUTION}::A"
        )
        self.context_b = create_trusted_test_bootstrap_context(
            self.repository_b, test_runtime_id=f"{EXECUTION}::B"
        )
        self.binding_a = bind_test_runtime_repository(self.context_a, self.repository_a)
        self.binding_b = bind_test_runtime_repository(self.context_b, self.repository_b)

    def tearDown(self):
        self.temporary.cleanup()

    @staticmethod
    def _repository(root: Path) -> CandidateRepository:
        return CandidateRepository(
            root,
            PathWritePolicy.create([root], [root.parent / f"protected-{root.name}"]),
        )

    def test_a1_self_attested_root_api_is_unavailable(self):
        parameters = inspect.signature(bind_shadow_runtime_repository).parameters
        self.assertNotIn("expected_repository_root", parameters)
        self.assertNotIn("runtime_context_id", parameters)
        with self.assertRaises(TypeError):
            bind_shadow_runtime_repository(
                self.repository_b,
                runtime_context_id="CALLER::CLAIMED",
                expected_repository_root=self.repository_b.root,
            )

    def test_a2_self_attested_identity_api_is_unavailable(self):
        parameters = inspect.signature(bind_shadow_runtime_repository).parameters
        self.assertFalse({
            "expected_repository_identity",
            "expected_store_implementation_identity",
            "repository_identity",
        }.intersection(parameters))

    def test_a3_reconstructed_bootstrap_context_is_rejected(self):
        reconstructed = replace(self.context_a)
        with self.assertRaisesRegex(ValueError, "Unissued"):
            validate_trusted_repository_bootstrap_context(reconstructed)
        with self.assertRaises(ValueError):
            bind_test_runtime_repository(reconstructed, self.repository_a)

    def test_a4_serialized_bootstrap_descriptor_cannot_establish_trust(self):
        descriptor = self.context_a.descriptor()
        with self.assertRaises((TypeError, ValueError)):
            bind_test_runtime_repository(descriptor, self.repository_a)
        reconstructed = TrustedRepositoryBootstrapContext(**descriptor, _seal=object())
        with self.assertRaises(ValueError):
            validate_trusted_repository_bootstrap_context(reconstructed)

    def test_a5_test_context_and_binding_are_rejected_by_production_evaluator(self):
        with self.assertRaisesRegex(ValueError, "outside test runtime"):
            GuardrailEvaluator(repository_binding=self.binding_a)

    def test_a6_trusted_context_a_rejects_repository_b(self):
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            bind_test_runtime_repository(self.context_a, self.repository_b)

    def test_a7_same_implementation_wrong_root_is_rejected(self):
        self.assertIs(type(self.repository_a), type(self.repository_b))
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            bind_test_runtime_repository(self.context_a, self.repository_b)

    def test_a8_runtime_issued_context_accepts_only_fixed_shadow_repository(self):
        root = resolve_runtime_evidence_source_binding()._candidate_repository_root()
        repository = CandidateRepository(
            root,
            PathWritePolicy.create([root], [WORKSPACE / "protected-runtime"]),
        )
        context = initialize_shadow_runtime_repository_bootstrap()
        binding = bind_shadow_runtime_repository(context, repository)
        evaluator = GuardrailEvaluator(repository_binding=binding)
        self.assertIs(evaluator.repository_binding, binding)
        self.assertEqual(binding.bootstrap_context_id, context.bootstrap_context_id)

    def test_b1_direct_backing_attribute_reassignment_is_rejected(self):
        evaluator = GuardrailEvaluator(
            repository_binding=self.binding_a, allow_test_repository_binding=True
        )
        with self.assertRaises(AttributeError):
            evaluator._repository_binding = self.binding_b
        with self.assertRaisesRegex(AttributeError, "immutable"):
            evaluator._runtime_context = evaluator._runtime_context

    def test_b2_repository_binding_property_assignment_is_rejected(self):
        evaluator = GuardrailEvaluator(
            repository_binding=self.binding_a, allow_test_repository_binding=True
        )
        with self.assertRaises(AttributeError):
            evaluator.repository_binding = self.binding_b

    def test_b3_evaluator_has_no_public_rebind_api(self):
        public = {name for name in dir(GuardrailEvaluator) if not name.startswith("_")}
        self.assertFalse({"rebind", "set_repository", "configure_repository"}.intersection(public))

    def test_b4_multiple_evaluations_retain_the_same_binding(self):
        evaluator = GuardrailEvaluator(
            repository_binding=self.binding_a, allow_test_repository_binding=True
        )
        subject = candidate()
        proposed = delta(subject, delta_id="DELTA::CORRECTIVE_03_REPEAT")
        authority = snapshot(subject, shadow_execution_id=EXECUTION)
        first = evaluator.evaluate(
            subject, proposed, authority, shadow_execution_id=EXECUTION
        )
        second = evaluator.evaluate(
            subject, proposed, authority, shadow_execution_id=EXECUTION
        )
        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertIs(evaluator.repository_binding, self.binding_a)

    def test_b5_new_repository_requires_new_context_binding_and_evaluator(self):
        evaluator_a = GuardrailEvaluator(
            repository_binding=self.binding_a, allow_test_repository_binding=True
        )
        evaluator_b = GuardrailEvaluator(
            repository_binding=self.binding_b, allow_test_repository_binding=True
        )
        self.assertIs(evaluator_a.repository_binding.repository, self.repository_a)
        self.assertIs(evaluator_b.repository_binding.repository, self.repository_b)
        self.assertIsNot(evaluator_a, evaluator_b)

    def test_c1_committer_repository_and_binding_reassignment_are_rejected(self):
        committer = CandidateCommitter(
            self.repository_a,
            self.binding_a,
            allow_test_repository_binding=True,
        )
        with self.assertRaises(AttributeError):
            committer._repository_binding = self.binding_b
        with self.assertRaises(AttributeError):
            committer._repository = self.repository_b
        with self.assertRaises(AttributeError):
            committer.repository_binding = self.binding_b
        with self.assertRaisesRegex(AttributeError, "immutable"):
            committer._runtime_context = committer._runtime_context

    def test_c2_committer_has_no_public_rebind_api(self):
        public = {name for name in dir(CandidateCommitter) if not name.startswith("_")}
        self.assertFalse({"rebind", "set_repository", "configure_repository"}.intersection(public))


if __name__ == "__main__":
    unittest.main()
