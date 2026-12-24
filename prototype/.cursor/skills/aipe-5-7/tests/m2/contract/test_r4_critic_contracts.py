from __future__ import annotations

import copy
import unittest
from pathlib import Path

from aipe_vnext_m2.critic import (
    CriticContractError,
    build_critic_context,
    canonical_hash,
    create_finding,
    create_finding_set,
    validate_finding,
    validate_finding_set,
)
from tests.m2.r4_fixtures import AUTHORITY, context_args, proposed_finding, ref


class R4CriticContractTests(unittest.TestCase):
    def setUp(self):
        self.args = context_args()
        self.candidate = self.args["candidate_value"]
        self.context = build_critic_context(**self.args)
        self.catalog = self.context["evidence_catalog"]
        self.raw = proposed_finding("ROLE_TASK", ref("roles", "ROLE::STUDENT"))
        self.finding = create_finding(self.raw, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog)

    def test_f1_typed_finding_valid(self):
        self.assertEqual("AIPE_M2_PRODUCT_CRITIC_FINDING_V1", self.finding["schema_version"])
        self.assertEqual("REVIEW_FINDING_NON_AUTHORITATIVE", self.finding["authority_class"])
        self.assertEqual("OPEN", self.finding["status"])
        self.assertEqual(self.finding, validate_finding(self.finding, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog))

    def test_f1_machine_schema_is_shipped(self):
        schema = Path(__file__).resolve().parents[3] / "contracts/schemas/AIPE_M2_PRODUCT_CRITIC_FINDING_V1.yaml"
        text = schema.read_text(encoding="utf-8")
        self.assertIn("AIPE_M2_PRODUCT_CRITIC_FINDING_V1", text)
        self.assertIn("REVIEW_FINDING_NON_AUTHORITATIVE", text)

    def test_f2_invalid_evidence_ref_rejected(self):
        bad = copy.deepcopy(self.raw); bad["evidence_refs"].append("CANDIDATE::pages::MISSING")
        with self.assertRaises(CriticContractError):
            create_finding(bad, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog)

    def test_f3_candidate_hash_mismatch_rejected(self):
        finding_set = create_finding_set(critic_run_id="CRITIC::TEST", candidate=self.candidate, goal_refs=("GOAL::ACCEPTED_R3",), decision_set_hash="d" * 64, authority_snapshot_ref=AUTHORITY, findings=(self.finding,), overall_review_summary="审视完成。")
        other = copy.deepcopy(self.candidate); other["candidate_hash"] = "0" * 64
        with self.assertRaises(Exception):
            validate_finding_set(finding_set, other, evidence_catalog=self.catalog)

    def test_f4_finding_hash_mismatch_rejected(self):
        bad = copy.deepcopy(self.finding); bad["finding_hash"] = "0" * 64
        with self.assertRaises(CriticContractError):
            validate_finding(bad, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog)

    def test_f5_finding_set_exact_binds_candidate(self):
        finding_set = create_finding_set(critic_run_id="CRITIC::TEST", candidate=self.candidate, goal_refs=("GOAL::ACCEPTED_R3",), decision_set_hash=canonical_hash([]), authority_snapshot_ref=AUTHORITY, findings=(self.finding,), overall_review_summary="审视完成。")
        self.assertEqual(
            self.candidate["candidate_hash"],
            validate_finding_set(finding_set, self.candidate, evidence_catalog=self.catalog)["candidate_hash"],
        )

    def test_a2_finding_cannot_enter_authority_snapshot(self):
        bad = copy.deepcopy(self.raw); bad["authority_class"] = "PRODUCT_AUTHORITY"
        with self.assertRaises(CriticContractError):
            create_finding(bad, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog)

    def test_a3_finding_cannot_create_accepted_decision(self):
        bad = copy.deepcopy(self.raw); bad["accepted_decision"] = {"statement": "必须修改"}
        with self.assertRaises(CriticContractError):
            create_finding(bad, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog)

    def test_a4_finding_cannot_authorize_commit(self):
        bad = copy.deepcopy(self.raw); bad["commit_authorization"] = "ALLOW"
        with self.assertRaises(CriticContractError):
            create_finding(bad, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog)

    def test_only_open_status_can_be_created(self):
        bad = copy.deepcopy(self.raw); bad["status"] = "ACKNOWLEDGED"
        with self.assertRaises(CriticContractError):
            create_finding(bad, critic_run_id="CRITIC::TEST", candidate=self.candidate, evidence_catalog=self.catalog)


if __name__ == "__main__":
    unittest.main()
