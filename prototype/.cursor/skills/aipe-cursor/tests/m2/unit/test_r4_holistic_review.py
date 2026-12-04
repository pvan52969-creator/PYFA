from __future__ import annotations

import copy
import unittest

from aipe_vnext_m2.critic import (
    HolisticProductCriticRunner,
    RecordedCriticHost,
    build_critic_context,
    canonical_hash,
    evaluate_fixture_findings,
)
from tests.m2.r4_fixtures import DEFECT_CASES, context_args, response_for_case


class R4HolisticReviewTests(unittest.TestCase):
    def run_case(self, case):
        args = context_args(case=case)
        result = HolisticProductCriticRunner(RecordedCriticHost(response_for_case(case)), critic_contract_hash="c" * 64).run(critic_run_id=f"CRITIC::{case}", **args)
        return args, result

    def test_whole_product_model_built_before_dimensions(self):
        package = build_critic_context(**context_args())
        self.assertTrue(package["whole_product_first"])
        self.assertEqual("UNDERSTAND_GOAL", package["review_order"][0])
        self.assertEqual("PRODUCE_FINDINGS", package["review_order"][-1])
        self.assertEqual(8, len(package["review_dimensions"]))

    def test_recorded_negative_responses_cover_contract_categories_only(self):
        for case, (category, _) in DEFECT_CASES.items():
            with self.subTest(case=case):
                _, result = self.run_case(case)
                evaluation = evaluate_fixture_findings(result["finding_set"]["findings"], expected_categories=(category,))
                self.assertEqual("PASS", evaluation["status"])

    def test_c1_good_candidate_has_no_severe_false_positive(self):
        _, result = self.run_case("GOOD_COHERENT_PRODUCT")
        evaluation = evaluate_fixture_findings(result["finding_set"]["findings"], max_severe_findings=0)
        self.assertEqual("PASS", evaluation["status"])

    def test_c2_valid_page_grouping_variation_not_automatic_defect(self):
        _, result = self.run_case("GOOD_COHERENT_PRODUCT")
        self.assertNotIn("PAGE_PURPOSE", {item["category"] for item in result["finding_set"]["findings"]})

    def test_c3_modal_vs_drawer_not_automatic_defect(self):
        _, result = self.run_case("GOOD_COHERENT_PRODUCT")
        self.assertEqual([], result["finding_set"]["findings"])

    def test_c4_action_grouping_variation_not_automatic_defect(self):
        _, result = self.run_case("GOOD_COHERENT_PRODUCT")
        self.assertEqual(0, result["finding_set"]["finding_count"])

    def test_a1_runner_does_not_mutate_candidate(self):
        args = context_args(); candidate = args["candidate_value"]; before = canonical_hash(candidate)
        result = HolisticProductCriticRunner(RecordedCriticHost(response_for_case("ROLE_TASK_MISMATCH")), critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::IMMUTABLE", **args)
        self.assertTrue(result["candidate_unchanged"])
        self.assertEqual(before, canonical_hash(candidate))
        self.assertEqual([], candidate["finding_refs"])

    def test_d1_to_d4_legacy_quality_authorities_are_explicitly_forbidden(self):
        package = build_critic_context(**context_args())
        forbidden = set(package["forbidden_quality_authorities"])
        self.assertTrue({"EXPECTED_PAGE_SET", "EXPECTED_ACTION_SET", "PLACEMENT_EXPECTATION", "APPLICABLE_AS_MUST_DISPLAY", "AVAILABLE_FIELD_UNION"} <= forbidden)

    def test_duplicate_findings_are_deduplicated_at_product_issue_granularity(self):
        response = response_for_case("ROLE_TASK_MISMATCH")
        response["findings"].append(copy.deepcopy(response["findings"][0]))
        result = HolisticProductCriticRunner(RecordedCriticHost(response), critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::DEDUPE", **context_args())
        self.assertEqual(1, result["finding_set"]["finding_count"])

    def test_a5_runner_does_not_import_guardrail_or_committer(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[3] / "scripts/lib/aipe_vnext_m2/critic/runner.py").read_text()
        self.assertNotIn("GuardrailEvaluator", source)
        self.assertNotIn("CandidateCommitter", source)


if __name__ == "__main__":
    unittest.main()
