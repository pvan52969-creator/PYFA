from __future__ import annotations

import copy
import unittest

from aipe_vnext_m2.projection import HumanReviewProjectionRunner, ProjectionContractError, RecordedHumanReviewProjectionHost
from tests.m2.r5_fixtures import args, response_for_args


class R5ProjectionContractTests(unittest.TestCase):
    def run_valid(self, **fixture_flags):
        run_args = args(**fixture_flags); response = response_for_args(run_args)
        return run_args, HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response), projection_contract_hash="c" * 64).run(**run_args)

    def test_a1_projection_does_not_mutate_candidate(self):
        run_args = args(); before = copy.deepcopy(run_args["candidate_value"])
        HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response_for_args(run_args)), projection_contract_hash="c" * 64).run(**run_args)
        self.assertEqual(before, run_args["candidate_value"])

    def test_a2_projection_does_not_mutate_finding_set(self):
        run_args = args(); before = copy.deepcopy(run_args["finding_set"])
        HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response_for_args(run_args)), projection_contract_hash="c" * 64).run(**run_args)
        self.assertEqual(before, run_args["finding_set"])

    def test_a3_attention_is_not_authority_or_decision(self):
        run_args = args(decision_gap=True); _, result = self.run_valid(decision_gap=True)
        item = result["attention_items"][0]
        self.assertEqual("NON_AUTHORITATIVE_HUMAN_REVIEW_ITEM", item["authority_class"])
        self.assertNotIn("accepted_decision", item)

    def test_a4_projection_is_shadow_draft_not_active(self):
        _, result = self.run_valid()
        self.assertEqual(("DRAFT", "NOT_ACTIVE"), (result["projection"]["lifecycle"], result["projection"]["activation_state"]))

    def test_c2_unsupported_product_claim_rejects(self):
        run_args = args(); response = response_for_args(run_args)
        response["sections"][0]["statements"][0]["source_refs"] = ["CANDIDATE::pages::MISSING"]
        with self.assertRaises(ProjectionContractError):
            HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response), projection_contract_hash="c" * 64).run(**run_args)

    def test_c2_explicit_unsupported_status_rejects(self):
        run_args = args(); response = response_for_args(run_args)
        response["sections"][0]["statements"][0]["support_status"] = "UNSUPPORTED"
        with self.assertRaises(ProjectionContractError):
            HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response), projection_contract_hash="c" * 64).run(**run_args)

    def test_c5_decision_misrepresented_as_assumption_rejects(self):
        run_args = args(); response = response_for_args(run_args)
        response["sections"][5]["statements"][0]["statement_kind"] = "WORKING_ASSUMPTION"
        with self.assertRaises(ProjectionContractError):
            HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response), projection_contract_hash="c" * 64).run(**run_args)

    def test_c6_assumption_misrepresented_as_decision_rejects(self):
        run_args = args(decision_gap=True); response = response_for_args(run_args)
        response["sections"][-1]["statements"][0]["statement_kind"] = "ACCEPTED_DECISION"
        with self.assertRaises(ProjectionContractError):
            HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response), projection_contract_hash="c" * 64).run(**run_args)


if __name__ == "__main__":
    unittest.main()
