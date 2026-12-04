from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.critic import FindingStore, HolisticProductCriticRunner, RecordedCriticHost, validate_finding_set
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from tests.m2.r4_fixtures import context_args, response_for_case


class R4CriticRunnerIntegrationTests(unittest.TestCase):
    def test_critic_run_binds_candidate_goal_authority_and_findings(self):
        args = context_args()
        result = HolisticProductCriticRunner(RecordedCriticHost(response_for_case("GOAL_DRIFT")), critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::INTEGRATION", **args)
        self.assertEqual("PASS", result["status"])
        self.assertEqual(args["candidate_value"]["candidate_hash"], result["critic_run"]["candidate_hash"])
        self.assertEqual(result["finding_set"]["finding_set_hash"], result["critic_run"]["finding_set_hash"])

    def test_finding_store_is_separate_from_candidate_repository(self):
        args = context_args()
        result = HolisticProductCriticRunner(RecordedCriticHost(response_for_case("WORKFLOW_MISSING_EXCEPTION")), critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::STORE", **args)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); finding_root = root / "findings"; candidate_root = root / "candidates"
            candidate_root.mkdir()
            policy = PathWritePolicy.create([finding_root], [candidate_root])
            paths = FindingStore(finding_root, policy).publish("CRITIC::STORE", critic_run=result["critic_run"], finding_set=result["finding_set"])
            self.assertTrue(Path(paths["finding_set"]).is_file())
            self.assertEqual([], list(candidate_root.iterdir()))

    def test_finding_set_round_trip_validation(self):
        args = context_args()
        result = HolisticProductCriticRunner(RecordedCriticHost(response_for_case("CROSS_PAGE_BREAK")), critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::ROUNDTRIP", **args)
        self.assertEqual(
            result["finding_set"],
            validate_finding_set(
                result["finding_set"],
                args["candidate_value"],
                evidence_catalog=result["request"]["context"]["evidence_catalog"],
            ),
        )

    def test_no_reviser_delta_or_commit_is_emitted(self):
        result = HolisticProductCriticRunner(RecordedCriticHost(response_for_case("PAGE_PURPOSE_DUPLICATION")), critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::NO_REVISER", **context_args())
        self.assertNotIn("delta", result)
        self.assertNotIn("commit", result)
        self.assertNotIn("candidate", result)
        self.assertNotIn("accepted_decision", result["finding_set"])
        self.assertNotIn("commit_authorization", result["critic_run"])


if __name__ == "__main__":
    unittest.main()
