from __future__ import annotations

import unittest

from aipe_vnext_m2.projection import HumanReviewProjectionRunner, RecordedHumanReviewProjectionHost, validate_projection
from tests.m2.r5_fixtures import args, response_for_args


class R5ProjectionRunnerTests(unittest.TestCase):
    def test_full_recorded_projection_pipeline(self):
        run_args = args(grouped=True, decision_gap=True)
        result = HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response_for_args(run_args)), projection_contract_hash="c" * 64).run(**run_args)
        self.assertEqual("PASS", result["status"])
        self.assertTrue(result["accepted_inputs_unchanged"])
        context = result["request"]["context"]
        self.assertEqual(
            result["projection"],
            validate_projection(
                result["projection"], source_catalog=context["source_catalog"],
                support_index=context["projection_support_index"],
                candidate_ref=context["candidate_ref"], attention_items=result["attention_items"],
                expected_recall=context["expected_recall"],
            ),
        )

    def test_projection_artifact_count_remains_compact(self):
        run_args = args(); result = HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response_for_args(run_args)), projection_contract_hash="c" * 64).run(**run_args)
        core = {"human_review_markdown", "projection", "attention_items"}
        self.assertTrue(core <= set(result))

    def test_recorded_host_is_not_real_host_evidence(self):
        run_args = args(); host = RecordedHumanReviewProjectionHost(response_for_args(run_args))
        HumanReviewProjectionRunner(host, projection_contract_hash="c" * 64).run(**run_args)
        self.assertIsNone(host.last_evidence)


if __name__ == "__main__":
    unittest.main()
