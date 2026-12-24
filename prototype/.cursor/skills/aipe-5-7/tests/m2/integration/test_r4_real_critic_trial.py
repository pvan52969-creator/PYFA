from __future__ import annotations

import json
import unittest
from pathlib import Path

from aipe_vnext_m2.critic import validate_finding, validate_finding_set, verify_host_receipt
from aipe_vnext_m2.packaging.identity import executable_tree_identity
from aipe_vnext_m2.product.contracts import validate_candidate_artifact


SKILL_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE = SKILL_ROOT.parent
RUN_ROOT = WORKSPACE / "shadow/critic-runs/CRITIC-R4-20260829T100000Z"
R3_CANDIDATE = (
    WORKSPACE.parent
    / "M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1"
    / "shadow/runs/SHADOW-R3-20260829T012500Z/candidate/final-shadow-candidate.json"
)


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


@unittest.skipUnless(RUN_ROOT.is_dir(), "real R4 Critic trial has not run yet")
class R4RealCriticTrialTests(unittest.TestCase):
    def test_real_host_receipt_and_findings_close(self):
        request = read(RUN_ROOT / "host/request.json")
        response = read(RUN_ROOT / "host/raw-response.json")
        receipt = verify_host_receipt(
            read(RUN_ROOT / "host/receipt.json"), request, response, require_real=True
        )
        candidate = validate_candidate_artifact(read(R3_CANDIDATE))
        finding_set = validate_finding_set(
            read(RUN_ROOT / "findings/finding-set.json"),
            candidate,
            evidence_catalog=request["context"]["evidence_catalog"],
        )
        for finding in finding_set["findings"]:
            validate_finding(
                finding,
                critic_run_id=request["critic_run_id"],
                candidate=candidate,
                evidence_catalog=request["context"]["evidence_catalog"],
            )
        self.assertEqual("REAL_HOST", receipt["execution_mode"])
        self.assertTrue(receipt["external_provider_receipt"].get("run_id"))
        self.assertGreater(finding_set["finding_count"], 0)

    def test_binding_is_shadow_non_active_and_frozen_tree_bound(self):
        binding = read(WORKSPACE / "shadow/binding/r4-shadow-binding.json")
        self.assertEqual("SHADOW", binding["mode"])
        self.assertEqual("NOT_ACTIVE", binding["activation_state"])
        self.assertEqual("DRAFT", binding["lifecycle"])
        if binding["critic_run_id"] == "CRITIC::R4::20260829T100000Z":
            self.assertEqual("1f6ae42f4711b441eac4f6348c64ca4a4643dcf91ee0232099f0cfba4db47bcd", binding["critic_tree_hash"])
            self.assertNotEqual(executable_tree_identity(SKILL_ROOT).tree_hash, binding["critic_tree_hash"])
        else:
            self.assertEqual(executable_tree_identity(SKILL_ROOT).tree_hash, binding["critic_tree_hash"])

    def test_candidate_immutability_evidence_is_closed(self):
        evidence = read(RUN_ROOT / "evidence/candidate-immutability.json")
        self.assertTrue(evidence["unchanged"])
        self.assertEqual(evidence["candidate_file_hash_pre"], evidence["candidate_file_hash_post"])
        self.assertEqual(evidence["candidate_tree_pre"], evidence["candidate_tree_post"])


if __name__ == "__main__":
    unittest.main()
