from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
import sys


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.binding import (
    BindingValidationError,
    BindingValue,
    ShadowExecutionBinding,
    ValueState,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product import CandidateRepository
from aipe_vnext_m2.product.contracts import (
    content_hash,
    create_commit_receipt,
    create_delta,
    create_lineage,
    validate_candidate,
)
from aipe_vnext_m2.product.errors import (
    ARTIFACT_INTEGRITY_VIOLATION,
    GUARDRAIL_NOT_PASS,
    INVALID_DELTA,
    TRANSACTION_CLOSURE_VIOLATION,
    WRITE_BOUNDARY_VIOLATION,
    CandidateError,
)
from tests.m2.product_fixtures import candidate_content, delta
from tests.m2.integration import test_candidate_commit as commit_fixture


class CandidateCorrectiveIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.root = self.base / "shadow" / "candidates"
        self.protected = self.base / "protected"
        self.protected.mkdir()
        self.policy = PathWritePolicy.create([self.root.parent], [self.protected])
        self.repository = CandidateRepository(self.root, self.policy)
        self.repository.create("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
        self.commit_fixture = commit_fixture.CandidateCommitIntegrationTest()
        self.commit_fixture.repository = self.repository
        self.commit_fixture.bindings = {}
        self.commit_fixture.authorizations = {}

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _commit(self, repository=None, value=None):
        repository = repository or self.repository
        created = create_delta(value or delta())
        authorization = self._authorization(created, repository)
        receipt = self._committer(repository).commit(created, *authorization)
        self.last_authorization = authorization
        return created, receipt

    def _authorization(self, created, repository):
        # Use the current material support fixture before exercising corruption.
        return self.commit_fixture._authorization(created, repository=repository)

    def _committer(self, repository):
        return self.commit_fixture._committer(repository)

    def _binding(self, candidate_ref: str) -> ShadowExecutionBinding:
        return ShadowExecutionBinding(
            binding_id="M2_R1_TEST_BINDING",
            skill_package_identity=BindingValue(ValueState.BOUND, "M2_R1_CANDIDATE_DEV"),
            skill_tree_hash=BindingValue(ValueState.BOUND, "current-tree"),
            graph_identity=BindingValue(ValueState.BOUND, "AIPE_M2_CONVERGENCE_GRAPH_V1"),
            policy_identity=BindingValue(ValueState.BOUND, "AIPE_M2_R0_PROTECTED_PATH_GUARD"),
            runtime_execution_identity=BindingValue(ValueState.NOT_AVAILABLE),
            product_candidate_identity=BindingValue(ValueState.BOUND, candidate_ref),
            gate_candidate_ref=BindingValue(ValueState.UNBOUND),
            shadow_root=str(self.root.parent),
            current_observation_digest="synthetic-current",
            assurance_profile="R1_CANDIDATE",
        )

    def _resolve_candidate(self, candidate_id: str, version: int):
        return self.repository.read(candidate_id, version)

    @staticmethod
    def _write_json(path: Path, value) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")

    def test_p1_01_delta_parent_symlink_escape_is_blocked(self) -> None:
        deltas = self.root / "CANDIDATE_TEST" / "deltas"
        deltas.rmdir()
        deltas.symlink_to(self.protected, target_is_directory=True)
        with self.assertRaisesRegex(CandidateError, WRITE_BOUNDARY_VIOLATION):
            self.repository.submit_delta(delta())
        self.assertFalse((self.protected / "DELTA_1.json").exists())

    def test_p1_01_candidate_version_symlink_escape_is_blocked(self) -> None:
        target = self.root / "CANDIDATE_TEST" / "versions" / "00000002"
        target.symlink_to(self.protected / "escaped-version", target_is_directory=True)
        created = create_delta(delta())
        with self.assertRaisesRegex(CandidateError, WRITE_BOUNDARY_VIOLATION):
            self._committer(self.repository).commit(
                created, *self._authorization(created, self.repository)
            )
        self.assertFalse((self.protected / "escaped-version").exists())
        self.assertEqual(self.repository.current_version("CANDIDATE_TEST"), 1)

    def test_p1_01_staged_nested_artifact_symlink_escapes_are_blocked(self) -> None:
        for artifact in ("receipt.json", "diff.json", "journal.json"):
            with self.subTest(artifact=artifact), tempfile.TemporaryDirectory() as temporary:
                base = Path(temporary)
                root = base / "shadow" / "candidates"
                protected = base / "protected"
                protected.mkdir()
                policy = PathWritePolicy.create([root], [protected])

                def inject(point: str) -> None:
                    if point == "after_candidate_staged":
                        stage = next((root / ".staging").glob("commit-*"))
                        (stage / artifact).symlink_to(protected / f"escaped-{artifact}")

                repository = CandidateRepository(root, policy, inject)
                repository.create("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
                created = create_delta(delta())
                with self.assertRaisesRegex(CandidateError, WRITE_BOUNDARY_VIOLATION):
                    self._committer(repository).commit(
                        created, *self._authorization(created, repository)
                    )
                self.assertFalse((protected / f"escaped-{artifact}").exists())
                self.assertEqual(repository.current_version("CANDIDATE_TEST"), 1)

    def test_p1_02_delta_payload_tamper_with_old_hash_is_rejected(self) -> None:
        submitted = self.repository.submit_delta(delta())
        path = self.root / "CANDIDATE_TEST" / "deltas" / "DELTA_1.json"
        submitted["rationale_summary"] = "tampered"
        self._write_json(path, submitted)
        with self.assertRaisesRegex(CandidateError, ARTIFACT_INTEGRITY_VIOLATION):
            self.repository.load_delta("CANDIDATE_TEST", "DELTA_1")

    def test_p1_02_delta_hash_only_tamper_is_rejected(self) -> None:
        submitted = self.repository.submit_delta(delta())
        path = self.root / "CANDIDATE_TEST" / "deltas" / "DELTA_1.json"
        submitted["delta_hash"] = "0" * 64
        self._write_json(path, submitted)
        with self.assertRaisesRegex(CandidateError, ARTIFACT_INTEGRITY_VIOLATION):
            self.repository.load_delta("CANDIDATE_TEST", "DELTA_1")

    def test_p1_02_serialized_object_order_preserves_semantic_identity(self) -> None:
        submitted = self.repository.submit_delta(delta())
        path = self.root / "CANDIDATE_TEST" / "deltas" / "DELTA_1.json"
        reordered = dict(reversed(list(submitted.items())))
        path.write_text(json.dumps(reordered, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
        loaded = self.repository.load_delta("CANDIDATE_TEST", "DELTA_1")
        self.assertEqual(loaded["delta_hash"], submitted["delta_hash"])
        self.assertEqual(loaded, submitted)

    def test_p1_03_receipt_version_tamper_replay_is_rejected(self) -> None:
        created, _ = self._commit()
        path = self.root / "CANDIDATE_TEST" / "versions" / "00000002" / "receipt.json"
        receipt = json.loads(path.read_text(encoding="utf-8"))
        receipt["candidate_version"] = 999
        self._write_json(path, create_commit_receipt(receipt))
        with self.assertRaisesRegex(CandidateError, TRANSACTION_CLOSURE_VIOLATION):
            self._committer(self.repository).commit(created, *self.last_authorization)

    def test_p1_03_missing_candidate_replay_is_rejected(self) -> None:
        created, _ = self._commit()
        (self.root / "CANDIDATE_TEST" / "versions" / "00000002" / "candidate.json").unlink()
        with self.assertRaisesRegex(CandidateError, TRANSACTION_CLOSURE_VIOLATION):
            self._committer(self.repository).commit(created, *self.last_authorization)

    def test_p1_03_lineage_self_cycle_is_rejected(self) -> None:
        created, _ = self._commit()
        path = self.root / "CANDIDATE_TEST" / "versions" / "00000002" / "lineage.json"
        lineage = json.loads(path.read_text(encoding="utf-8"))
        lineage["previous_version"] = 2
        self._write_json(path, create_lineage(lineage))
        with self.assertRaisesRegex(CandidateError, TRANSACTION_CLOSURE_VIOLATION):
            self._committer(self.repository).commit(created, *self.last_authorization)

    def test_p1_03_receipt_cross_artifact_mismatches_fail_closed(self) -> None:
        mutations = {
            "wrong_delta": ("delta_id", "OTHER_DELTA"),
            "wrong_delta_hash": ("delta_hash", "0" * 64),
            "wrong_candidate": ("candidate_id", "OTHER_CANDIDATE"),
        }
        for name, (field, replacement) in mutations.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary) / "shadow" / "candidates"
                protected = Path(temporary) / "protected"
                protected.mkdir()
                repository = CandidateRepository(root, PathWritePolicy.create([root], [protected]))
                repository.create("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
                created, _ = self._commit(repository)
                path = root / "CANDIDATE_TEST" / "versions" / "00000002" / "receipt.json"
                receipt = json.loads(path.read_text(encoding="utf-8"))
                receipt[field] = replacement
                self._write_json(path, create_commit_receipt(receipt))
                with self.assertRaisesRegex(CandidateError, TRANSACTION_CLOSURE_VIOLATION):
                    self._committer(repository).commit(created, *self.last_authorization)

    def test_p1_03_missing_parent_and_missing_current_target_fail_closed(self) -> None:
        for scenario in ("missing_parent", "missing_current_target"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary) / "shadow" / "candidates"
                protected = Path(temporary) / "protected"
                protected.mkdir()
                repository = CandidateRepository(root, PathWritePolicy.create([root], [protected]))
                repository.create("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
                created, _ = self._commit(repository)
                if scenario == "missing_parent":
                    shutil.rmtree(root / "CANDIDATE_TEST" / "versions" / "00000001")
                else:
                    self._write_json(root / "CANDIDATE_TEST" / "current.json", {
                        "candidate_id": "CANDIDATE_TEST", "candidate_version": 999,
                    })
                with self.assertRaisesRegex(CandidateError, TRANSACTION_CLOSURE_VIOLATION):
                    self._committer(repository).commit(created, *self.last_authorization)

    def test_p1_03_candidate_version_resealed_tamper_fails_closure(self) -> None:
        created, _ = self._commit()
        path = self.root / "CANDIDATE_TEST" / "versions" / "00000002" / "candidate.json"
        candidate = json.loads(path.read_text(encoding="utf-8"))
        candidate["candidate_version"] = 999
        normalized = validate_candidate(candidate)
        normalized["candidate_hash"] = content_hash(normalized)
        self._write_json(path, normalized)
        with self.assertRaisesRegex(CandidateError, TRANSACTION_CLOSURE_VIOLATION):
            self._committer(self.repository).commit(created, *self.last_authorization)

    def test_replay_requires_identical_pass_guardrail_binding(self) -> None:
        created, _ = self._commit()
        changed_verdict = dict(self.last_authorization[0])
        changed_verdict["verdict_ref"] = "SYNTHETIC::PASS::DIFFERENT_AUTHORITY"
        with self.assertRaisesRegex(CandidateError, GUARDRAIL_NOT_PASS):
            self._committer(self.repository).commit(
                created, changed_verdict, self.last_authorization[1]
            )

    def test_p1_04_schema_invalid_delta_shapes_are_rejected_before_persistence(self) -> None:
        mutations = {
            "scope": "not-an-object",
            "affected_entities": "not-an-array",
            "expected_downstream_impact": "not-an-array",
        }
        for field, replacement in mutations.items():
            with self.subTest(field=field):
                value = delta(f"DELTA_INVALID_{field.upper()}")
                value[field] = replacement
                with self.assertRaisesRegex(CandidateError, INVALID_DELTA):
                    self.repository.submit_delta(value)
                self.assertFalse((self.root / "CANDIDATE_TEST" / "deltas" / f"{value['delta_id']}.json").exists())

    def test_p1_05_sensitive_key_variants_are_rejected_recursively(self) -> None:
        variants = (
            "password", "PASSWD", "secret", "client-secret", "ClientSecret", "access_token",
            "AccessToken", "refresh token", "api-key", "apiKey", "apikey", "private_key", "credential",
        )
        for index, key in enumerate(variants):
            with self.subTest(key=key):
                value = delta(f"DELTA_SENSITIVE_{index}")
                value["scope"] = {"nested": [{"payload": {key: "forbidden"}}]}
                with self.assertRaisesRegex(CandidateError, INVALID_DELTA):
                    self.repository.submit_delta(value)
                self.assertFalse((self.root / "CANDIDATE_TEST" / "deltas" / f"{value['delta_id']}.json").exists())

    def test_p1_05_benign_semantic_keys_are_not_false_positives(self) -> None:
        value = delta("DELTA_BENIGN_KEYS")
        value["scope"] = {"secretary_name": "A", "token_count": 3, "password_policy_enabled": True}
        submitted = self.repository.submit_delta(value)
        self.assertEqual(submitted["delta_id"], "DELTA_BENIGN_KEYS")

    def test_bound_candidate_requires_valid_transaction_closure(self) -> None:
        binding = self._binding("CANDIDATE_TEST@1")
        binding.validate(
            self.policy,
            current_skill_tree_hash="current-tree",
            candidate_resolver=self._resolve_candidate,
        )
        missing = self._binding("MISSING_CANDIDATE@1")
        with self.assertRaisesRegex(BindingValidationError, "missing or transaction-invalid"):
            missing.validate(
                self.policy,
                current_skill_tree_hash="current-tree",
                candidate_resolver=self._resolve_candidate,
            )

    def test_bound_transaction_invalid_candidate_fails_binding_validation(self) -> None:
        self._commit()
        (self.root / "CANDIDATE_TEST" / "versions" / "00000002" / "lineage.json").unlink()
        binding = self._binding("CANDIDATE_TEST@2")
        with self.assertRaisesRegex(BindingValidationError, "missing or transaction-invalid"):
            binding.validate(
                self.policy,
                current_skill_tree_hash="current-tree",
                candidate_resolver=self._resolve_candidate,
            )


if __name__ == "__main__":
    unittest.main()
