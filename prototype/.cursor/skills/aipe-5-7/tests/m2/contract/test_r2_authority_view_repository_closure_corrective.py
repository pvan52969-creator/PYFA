from __future__ import annotations

import copy
import json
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
    validate_authority_evaluation_binding,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy  # noqa: E402
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository  # noqa: E402
from aipe_vnext_m2.product.contracts import (  # noqa: E402
    content_hash,
    create_commit_receipt,
    create_delta,
    create_lineage,
)
from aipe_vnext_m2.product.errors import CandidateError  # noqa: E402
from tests.m2.r2_fixtures import candidate, delta, snapshot  # noqa: E402


EXECUTION = "SHADOW::R2::AUTHORITY_VIEW_CORRECTIVE_01"


class RepositoryBackedEvaluationBindingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name) / "shadow"
        self.repository = CandidateRepository(
            self.root, PathWritePolicy.create([self.root], [Path(self.temporary.name) / "protected"])
        )
        self.repository_binding = create_trusted_test_repository_binding(
            self.repository, test_runtime_id=EXECUTION
        )
        fixture = candidate()
        content = {key: fixture[key] for key in (
            "intent", "scope", "roles", "business_objects", "capabilities", "journeys",
            "workflows", "lifecycles", "permissions", "data_scopes", "applications",
            "navigation", "pages", "page_responsibilities", "actions", "fields", "exceptions",
            "solution_choices", "decisions", "assumptions", "prototype_refs", "finding_refs",
            "traceability_refs", "product_capability_refs", "execution_capability_refs",
        )}
        v1 = self.repository.create(fixture["candidate_id"], {"fixture": True}, content)
        prepare = delta(v1, delta_id="DELTA::PREPARE_V2")
        prepare_snapshot = snapshot(v1, shadow_execution_id=EXECUTION)
        prepare_verdict = GuardrailEvaluator().evaluate(
            v1, prepare, prepare_snapshot, shadow_execution_id=EXECUTION
        ).to_dict()
        CandidateCommitter(self.repository).commit(prepare, prepare_verdict, prepare_snapshot)
        self.baseline = self.repository.read(fixture["candidate_id"])
        self.authority = snapshot(self.baseline, shadow_execution_id=EXECUTION)
        advance = delta(self.baseline, delta_id="DELTA::PERSISTED_V3")
        advance_verdict = GuardrailEvaluator().evaluate(
            self.baseline, advance, self.authority, shadow_execution_id=EXECUTION
        ).to_dict()
        CandidateCommitter(self.repository).commit(advance, advance_verdict, self.authority)
        self.subject = self.repository.read(fixture["candidate_id"])
        self.proposed = delta(self.subject, delta_id="DELTA::CURRENT_PROPOSED")
        self.binding = self._binding(self.subject, self.proposed)

    def tearDown(self):
        self.temporary.cleanup()

    def _steps(self, subject=None):
        subject = subject or self.subject
        return [{
            "candidate_version": version,
            "candidate_hash": self.repository.read(subject["candidate_id"], version)["candidate_hash"],
            "lineage": self.repository.lineage(subject["candidate_id"], version),
            "receipt": self.repository.receipt(subject["candidate_id"], version),
        } for version in range(self.authority["candidate_version"] + 1, subject["candidate_version"] + 1)]

    def _binding(self, subject, proposed):
        return create_authority_evaluation_binding({
            "binding_id": f"BINDING::{subject['candidate_version']}::{proposed['delta_id']}",
            "shadow_execution_id": EXECUTION,
            "lineage_steps": self._steps(subject),
        }, self.authority, subject, proposed, repository_binding=self.repository_binding)

    @staticmethod
    def _reseal_binding(binding):
        result = copy.deepcopy(binding)
        result.pop("binding_hash", None)
        result["binding_hash"] = content_hash(result)
        return result

    def _validate(self, binding=None, subject=None, proposed=None, repository_binding=None):
        return validate_authority_evaluation_binding(
            binding or self.binding,
            self.authority,
            subject or self.subject,
            proposed or self.proposed,
            EXECUTION,
            repository_binding=repository_binding or self.repository_binding,
        )

    def test_a_unpersisted_resealed_lineage_receipt_and_historical_delta_are_rejected(self):
        attacks = {}

        lineage_fork = copy.deepcopy(self.binding)
        lineage = copy.deepcopy(lineage_fork["lineage_steps"][0]["lineage"])
        lineage["producer_identity"] = "ATTACKER::RESEALED"
        lineage_fork["lineage_steps"][0]["lineage"] = create_lineage(lineage)
        attacks["unpersisted_lineage"] = self._reseal_binding(lineage_fork)

        receipt_fork = copy.deepcopy(self.binding)
        receipt = copy.deepcopy(receipt_fork["lineage_steps"][0]["receipt"])
        receipt["guardrail_verdict_ref"] = "VERDICT::ATTACKER"
        receipt_fork["lineage_steps"][0]["receipt"] = create_commit_receipt(receipt)
        attacks["unpersisted_receipt"] = self._reseal_binding(receipt_fork)

        fake_delta = copy.deepcopy(self.binding)
        fake_hash = "1" * 64
        lineage = copy.deepcopy(fake_delta["lineage_steps"][0]["lineage"])
        receipt = copy.deepcopy(fake_delta["lineage_steps"][0]["receipt"])
        lineage.update({"delta_id": "DELTA::NEVER_PERSISTED", "delta_hash": fake_hash})
        receipt.update({"delta_id": "DELTA::NEVER_PERSISTED", "delta_hash": fake_hash})
        fake_delta["lineage_steps"][0]["lineage"] = create_lineage(lineage)
        fake_delta["lineage_steps"][0]["receipt"] = create_commit_receipt(receipt)
        attacks["fake_historical_delta"] = self._reseal_binding(fake_delta)

        for name, attack in attacks.items():
            with self.subTest(name=name), self.assertRaisesRegex(
                GuardrailContractError, "EVALUATION_BINDING_REPOSITORY_MISMATCH"
            ):
                self._validate(attack)

    def test_a_same_id_version_candidate_fork_is_rejected(self):
        fork = copy.deepcopy(self.subject)
        fork["intent"]["problem_statement"] = "same ID/version, different content"
        fork.pop("candidate_hash")
        fork["candidate_hash"] = content_hash(fork)
        fork_steps = self._steps()
        fork_steps[-1]["candidate_hash"] = fork["candidate_hash"]
        fork_receipt = copy.deepcopy(fork_steps[-1]["receipt"])
        fork_receipt["candidate_hash"] = fork["candidate_hash"]
        fork_steps[-1]["receipt"] = create_commit_receipt(fork_receipt)
        with self.assertRaisesRegex(GuardrailContractError, "EVALUATION_BINDING_REPOSITORY_MISMATCH"):
            create_authority_evaluation_binding({
                "binding_id": "BINDING::FORK",
                "shadow_execution_id": EXECUTION,
                "lineage_steps": fork_steps,
            }, self.authority, fork, self.proposed, repository_binding=self.repository_binding)

    def test_b_prior_verdict_or_delta_mismatch_is_rejected(self):
        verdict_attack = copy.deepcopy(self.binding)
        receipt = copy.deepcopy(verdict_attack["lineage_steps"][0]["receipt"])
        receipt["guardrail_verdict_ref"] = "VERDICT::WRONG"
        verdict_attack["lineage_steps"][0]["receipt"] = create_commit_receipt(receipt)

        delta_attack = copy.deepcopy(self.binding)
        lineage = copy.deepcopy(delta_attack["lineage_steps"][0]["lineage"])
        receipt = copy.deepcopy(delta_attack["lineage_steps"][0]["receipt"])
        lineage.update({"delta_id": "DELTA::WRONG_PRIOR", "delta_hash": "2" * 64})
        receipt.update({"delta_id": "DELTA::WRONG_PRIOR", "delta_hash": "2" * 64})
        delta_attack["lineage_steps"][0]["lineage"] = create_lineage(lineage)
        delta_attack["lineage_steps"][0]["receipt"] = create_commit_receipt(receipt)

        for attack in (verdict_attack, delta_attack):
            with self.assertRaisesRegex(GuardrailContractError, "EVALUATION_BINDING_REPOSITORY_MISMATCH"):
                self._validate(self._reseal_binding(attack))

    def test_b_missing_persisted_receipt_or_lineage_is_rejected(self):
        for artifact in ("receipt.json", "lineage.json"):
            with self.subTest(artifact=artifact):
                path = (
                    self.root / self.subject["candidate_id"] / "versions" / "00000003" / artifact
                )
                original = path.read_bytes()
                path.unlink()
                try:
                    with self.assertRaisesRegex(GuardrailContractError, "EVALUATION_BINDING_REPOSITORY_MISMATCH"):
                        self._validate()
                finally:
                    path.write_bytes(original)

    def test_repository_context_is_mandatory(self):
        with self.assertRaisesRegex(GuardrailContractError, "resolver unavailable"):
            validate_authority_evaluation_binding(
                self.binding,
                self.authority,
                self.subject,
                self.proposed,
                EXECUTION,
                repository_binding=None,
            )

    def test_d_subject_execution_candidate_and_stale_delta_protections(self):
        hash_attack = copy.deepcopy(self.binding)
        hash_attack["subject_candidate_hash"] = "3" * 64
        hash_attack = self._reseal_binding(hash_attack)
        with self.assertRaises(GuardrailContractError):
            self._validate(hash_attack)

        with self.assertRaises(GuardrailContractError):
            create_authority_evaluation_binding({
                "binding_id": "BINDING::CROSS_EXECUTION",
                "shadow_execution_id": "SHADOW::OTHER",
                "lineage_steps": self._steps(),
            }, self.authority, self.subject, self.proposed, repository_binding=self.repository_binding)

        other = copy.deepcopy(self.subject)
        other["candidate_id"] = "OTHER_CANDIDATE"
        other.pop("candidate_hash")
        other["candidate_hash"] = content_hash(other)
        other_delta = copy.deepcopy(self.proposed)
        other_delta.pop("delta_hash")
        other_delta["base_candidate_id"] = other["candidate_id"]
        other_delta = create_delta(other_delta)
        with self.assertRaises(GuardrailContractError):
            create_authority_evaluation_binding({
                "binding_id": "BINDING::CROSS_CANDIDATE",
                "shadow_execution_id": EXECUTION,
                "lineage_steps": self._steps(),
            }, self.authority, other, other_delta, repository_binding=self.repository_binding)

        stale = delta(self.baseline, delta_id="DELTA::STALE")
        stale_binding = create_authority_evaluation_binding({
            "binding_id": "BINDING::STALE_DELTA",
            "shadow_execution_id": EXECUTION,
            "lineage_steps": self._steps(),
        }, self.authority, self.subject, stale, repository_binding=self.repository_binding)
        result = GuardrailEvaluator(
            repository_binding=self.repository_binding, allow_test_repository_binding=True
        ).evaluate(
            self.subject,
            stale,
            self.authority,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=stale_binding,
        ).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")

    def test_e_committer_revalidates_binding_and_repository_state(self):
        evaluator = GuardrailEvaluator(
            repository_binding=self.repository_binding, allow_test_repository_binding=True
        )
        verdict = evaluator.evaluate(
            self.subject,
            self.proposed,
            self.authority,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=self.binding,
        ).to_dict()

        swapped = copy.deepcopy(self.binding)
        swapped["lineage_steps"][0]["candidate_hash"] = "4" * 64
        swapped = self._reseal_binding(swapped)
        with self.assertRaises(CandidateError):
            CandidateCommitter(
                self.repository, self.repository_binding, allow_test_repository_binding=True
            ).commit(
                self.proposed, verdict, self.authority, swapped
            )

        receipt = CandidateCommitter(
            self.repository, self.repository_binding, allow_test_repository_binding=True
        ).commit(
            self.proposed, verdict, self.authority, self.binding
        )
        self.assertEqual(receipt["candidate_version"], 4)

        with self.assertRaises(CandidateError):
            CandidateCommitter(
                self.repository, self.repository_binding, allow_test_repository_binding=True
            ).commit(
                self.proposed, verdict, self.authority, self.binding
            )

    def test_e_repository_tamper_after_pass_is_rejected_at_commit(self):
        verdict = GuardrailEvaluator(
            repository_binding=self.repository_binding, allow_test_repository_binding=True
        ).evaluate(
            self.subject,
            self.proposed,
            self.authority,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=self.binding,
        ).to_dict()
        path = (
            self.root / self.subject["candidate_id"] / "versions" / "00000003" / "lineage.json"
        )
        lineage = json.loads(path.read_text(encoding="utf-8"))
        lineage["producer_identity"] = "ATTACKER::AFTER_PASS"
        path.write_text(
            json.dumps(create_lineage(lineage), ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        with self.assertRaises(CandidateError):
            CandidateCommitter(
                self.repository, self.repository_binding, allow_test_repository_binding=True
            ).commit(
                self.proposed, verdict, self.authority, self.binding
            )

    def test_c_valid_persisted_v2_v3_v4_path_binds_one_snapshot(self):
        verdict = GuardrailEvaluator(
            repository_binding=self.repository_binding, allow_test_repository_binding=True
        ).evaluate(
            self.subject,
            self.proposed,
            self.authority,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=self.binding,
        ).to_dict()
        receipt = CandidateCommitter(
            self.repository, self.repository_binding, allow_test_repository_binding=True
        ).commit(
            self.proposed, verdict, self.authority, self.binding
        )
        self.assertEqual(receipt["candidate_version"], 4)
        self.assertEqual(verdict["authority_snapshot_hash"], self.authority["authority_snapshot_hash"])


if __name__ == "__main__":
    unittest.main()
