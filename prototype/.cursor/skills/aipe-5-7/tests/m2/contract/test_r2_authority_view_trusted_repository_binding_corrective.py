from __future__ import annotations

import copy
from dataclasses import FrozenInstanceError, asdict, replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import (  # noqa: E402
    GuardrailContractError,
    GuardrailEvaluator,
    create_authority_evaluation_binding,
    create_trusted_test_repository_binding,
    initialize_shadow_runtime_repository_bootstrap,
    validate_trusted_repository_binding,
)
from aipe_vnext_m2.governance.repository_binding import (  # noqa: E402
    bind_shadow_runtime_repository,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy  # noqa: E402
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository  # noqa: E402
from aipe_vnext_m2.product.contracts import content_hash  # noqa: E402
from aipe_vnext_m2.product.errors import CandidateError  # noqa: E402
from tests.m2.r2_fixtures import candidate, delta, snapshot  # noqa: E402


EXECUTION = "SHADOW::R2::TRUSTED_REPOSITORY_BINDING_02"


class EchoResolver:
    def __init__(self, root: Path):
        self.root = root

    def resolve_evaluation_binding_closure(self, *_args):
        return {"candidate": {}, "lineage_steps": []}


class TrustedRepositoryBindingCorrectiveTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        temporary = Path(self.temporary.name)
        self.repository_a, self.subject_a, self.authority_a = self._build_repository(
            temporary / "trusted-a"
        )
        self.repository_b, self.subject_b, self.authority_b = self._build_repository(
            temporary / "attacker-b"
        )
        self.binding_a = create_trusted_test_repository_binding(
            self.repository_a, test_runtime_id=f"{EXECUTION}::A"
        )
        self.binding_b = create_trusted_test_repository_binding(
            self.repository_b, test_runtime_id=f"{EXECUTION}::B"
        )
        self.proposed_a = delta(self.subject_a, delta_id="DELTA::TRUSTED_V4")
        self.proposed_b = delta(self.subject_b, delta_id="DELTA::TRUSTED_V4")
        self.evaluation_binding_a = self._evaluation_binding(
            self.repository_a,
            self.binding_a,
            self.subject_a,
            self.authority_a,
            self.proposed_a,
        )
        self.evaluation_binding_b = self._evaluation_binding(
            self.repository_b,
            self.binding_b,
            self.subject_b,
            self.authority_b,
            self.proposed_b,
        )

    def tearDown(self):
        self.temporary.cleanup()

    @staticmethod
    def _build_repository(root: Path):
        repository = CandidateRepository(
            root, PathWritePolicy.create([root], [root.parent / f"protected-{root.name}"])
        )
        fixture = candidate()
        content = {key: fixture[key] for key in (
            "intent", "scope", "roles", "business_objects", "capabilities", "journeys",
            "workflows", "lifecycles", "permissions", "data_scopes", "applications",
            "navigation", "pages", "page_responsibilities", "actions", "fields", "exceptions",
            "solution_choices", "decisions", "assumptions", "prototype_refs", "finding_refs",
            "traceability_refs", "product_capability_refs", "execution_capability_refs",
        )}
        v1 = repository.create(fixture["candidate_id"], {"fixture": True}, content)
        prepare = delta(v1, delta_id="DELTA::PREPARE_V2")
        prepare_snapshot = snapshot(v1, shadow_execution_id=EXECUTION)
        prepare_verdict = GuardrailEvaluator().evaluate(
            v1, prepare, prepare_snapshot, shadow_execution_id=EXECUTION
        ).to_dict()
        CandidateCommitter(repository).commit(prepare, prepare_verdict, prepare_snapshot)
        v2 = repository.read(fixture["candidate_id"])
        authority = snapshot(v2, shadow_execution_id=EXECUTION)
        advance = delta(v2, delta_id="DELTA::PERSISTED_V3")
        advance_verdict = GuardrailEvaluator().evaluate(
            v2, advance, authority, shadow_execution_id=EXECUTION
        ).to_dict()
        CandidateCommitter(repository).commit(advance, advance_verdict, authority)
        return repository, repository.read(fixture["candidate_id"]), authority

    @staticmethod
    def _evaluation_binding(repository, repository_binding, subject, authority, proposed):
        steps = [{
            "candidate_version": version,
            "candidate_hash": repository.read(subject["candidate_id"], version)["candidate_hash"],
            "lineage": repository.lineage(subject["candidate_id"], version),
            "receipt": repository.receipt(subject["candidate_id"], version),
        } for version in range(authority["candidate_version"] + 1, subject["candidate_version"] + 1)]
        return create_authority_evaluation_binding({
            "binding_id": f"AUTHORITY_BINDING::{repository_binding.binding_id}",
            "shadow_execution_id": EXECUTION,
            "lineage_steps": steps,
        }, authority, subject, proposed, repository_binding=repository_binding)

    def test_a1_duck_typed_echo_resolver_is_not_trusted(self):
        echo = EchoResolver(Path(self.temporary.name))
        with self.assertRaises((TypeError, ValueError)):
            create_trusted_test_repository_binding(echo, test_runtime_id=EXECUTION)
        with self.assertRaises((TypeError, ValueError)):
            GuardrailEvaluator(repository_binding=echo)

    def test_a2_runtime_binding_rejects_attacker_controlled_root(self):
        bootstrap = initialize_shadow_runtime_repository_bootstrap()
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            bind_shadow_runtime_repository(
                bootstrap,
                self.repository_b,
            )

    def test_a3_same_content_wrong_repository_identity_is_rejected(self):
        self.assertEqual(self.subject_a["candidate_hash"], self.subject_b["candidate_hash"])
        with self.assertRaisesRegex(GuardrailContractError, "repository_binding_id mismatch"):
            GuardrailEvaluator(
                repository_binding=self.binding_a, allow_test_repository_binding=True
            ).evaluate(
                self.subject_a,
                self.proposed_a,
                self.authority_a,
                shadow_execution_id=EXECUTION,
                authority_evaluation_binding_value=self.evaluation_binding_b,
            )

    def test_a4_spoofed_binding_identifiers_are_rejected(self):
        forged_runtime_binding = replace(self.binding_a, binding_id="REPOSITORY_BINDING::SPOOF")
        with self.assertRaisesRegex(ValueError, "Unissued"):
            validate_trusted_repository_binding(forged_runtime_binding)

        forged_evaluation_binding = copy.deepcopy(self.evaluation_binding_a)
        forged_evaluation_binding["repository_binding_id"] = "REPOSITORY_BINDING::SPOOF"
        forged_evaluation_binding.pop("binding_hash")
        forged_evaluation_binding["binding_hash"] = content_hash(forged_evaluation_binding)
        with self.assertRaisesRegex(GuardrailContractError, "repository_binding_id mismatch"):
            GuardrailEvaluator(
                repository_binding=self.binding_a, allow_test_repository_binding=True
            ).evaluate(
                self.subject_a,
                self.proposed_a,
                self.authority_a,
                shadow_execution_id=EXECUTION,
                authority_evaluation_binding_value=forged_evaluation_binding,
            )

    def test_a5_repository_cannot_be_swapped_per_evaluation(self):
        with self.assertRaisesRegex(TypeError, "candidate_repository"):
            GuardrailEvaluator(
                repository_binding=self.binding_a, allow_test_repository_binding=True
            ).evaluate(
                self.subject_a,
                self.proposed_a,
                self.authority_a,
                shadow_execution_id=EXECUTION,
                authority_evaluation_binding_value=self.evaluation_binding_a,
                candidate_repository=self.repository_b,
            )

    def test_a6_serialized_binding_is_not_a_runtime_capability(self):
        with self.assertRaises((TypeError, ValueError)):
            GuardrailEvaluator(repository_binding=asdict(self.binding_a))

    def test_b1_runtime_binding_is_immutable(self):
        with self.assertRaises(FrozenInstanceError):
            self.binding_a.binding_id = "REPOSITORY_BINDING::MUTATED"
        evaluator = GuardrailEvaluator(
            repository_binding=self.binding_a, allow_test_repository_binding=True
        )
        with self.assertRaises(AttributeError):
            evaluator.repository_binding = self.binding_b
        committer = CandidateCommitter(
            self.repository_a, self.binding_a, allow_test_repository_binding=True
        )
        with self.assertRaises(AttributeError):
            committer.repository = self.repository_b
        with self.assertRaises(AttributeError):
            committer.repository_binding = self.binding_b

    def test_b2_trusted_test_binding_evaluates_and_commits_with_provenance(self):
        verdict = GuardrailEvaluator(
            repository_binding=self.binding_a, allow_test_repository_binding=True
        ).evaluate(
            self.subject_a,
            self.proposed_a,
            self.authority_a,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=self.evaluation_binding_a,
        ).to_dict()
        self.assertEqual(verdict["verdict"], "PASS")
        self.assertEqual(verdict["repository_binding_id"], self.binding_a.binding_id)
        self.assertEqual(verdict["repository_binding_hash"], self.binding_a.binding_hash)
        receipt = CandidateCommitter(
            self.repository_a, self.binding_a, allow_test_repository_binding=True
        ).commit(
            self.proposed_a, verdict, self.authority_a, self.evaluation_binding_a
        )
        self.assertEqual(receipt["candidate_version"], 4)

    def test_b3_evaluator_and_committer_repository_binding_must_match(self):
        verdict = GuardrailEvaluator(
            repository_binding=self.binding_a, allow_test_repository_binding=True
        ).evaluate(
            self.subject_a,
            self.proposed_a,
            self.authority_a,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=self.evaluation_binding_a,
        ).to_dict()
        with self.assertRaises(CandidateError):
            CandidateCommitter(
                self.repository_b, self.binding_b, allow_test_repository_binding=True
            ).commit(
                self.proposed_b, verdict, self.authority_b, self.evaluation_binding_a
            )

    def test_b4_test_binding_requires_explicit_test_runtime_setup(self):
        test_binding = create_trusted_test_repository_binding(
            self.repository_a, test_runtime_id=f"{EXECUTION}::TEST_HARNESS"
        )
        with self.assertRaisesRegex(ValueError, "outside test runtime"):
            GuardrailEvaluator(repository_binding=test_binding)
        evaluator = GuardrailEvaluator(
            repository_binding=test_binding, allow_test_repository_binding=True
        )
        self.assertIs(evaluator.repository_binding, test_binding)
        committer = CandidateCommitter(
            self.repository_a, test_binding, allow_test_repository_binding=True
        )
        self.assertIs(committer.repository_binding, test_binding)


if __name__ == "__main__":
    unittest.main()
