from __future__ import annotations

import copy
import unittest

from aipe_vnext_m2.projection import HumanReviewProjectionRunner, ProjectionContractError, RecordedHumanReviewProjectionHost
from tests.m2.r5_fixtures import args, response_for_args


class R5ProjectionValidationTests(unittest.TestCase):
    def execute(self, run_args, response=None):
        return HumanReviewProjectionRunner(RecordedHumanReviewProjectionHost(response or response_for_args(run_args)), projection_contract_hash="c" * 64).run(**run_args)

    def test_b1_to_b6_critical_recall_passes(self):
        run_args = args(grouped=True)
        result = self.execute(run_args)
        projected = {ref for anchor in result["projection"]["trace_anchors"] for ref in anchor["source_refs"]}
        context = result["request"]["context"]
        for family in ("goal", "core_actors", "core_journeys", "major_product_structure", "accepted_decisions", "critical_major_findings"):
            with self.subTest(family=family):
                self.assertTrue(set(context["expected_recall"][family]) <= projected)

    def test_b6_major_finding_cannot_disappear(self):
        run_args = args(); response = response_for_args(run_args)
        response["sections"] = [section for section in response["sections"] if section["section_id"] != "ISSUES"]
        with self.assertRaisesRegex(ProjectionContractError, "CRITICAL_HUMAN_REVIEW_OMISSION"):
            self.execute(run_args, response)

    def test_b7_decision_gap_requires_representation(self):
        run_args = args(decision_gap=True); response = response_for_args(run_args, attention=False)
        response["sections"] = [section for section in response["sections"] if section["section_id"] != "ASSUMPTIONS"]
        with self.assertRaisesRegex(ProjectionContractError, "CRITICAL_HUMAN_REVIEW_OMISSION"):
            self.execute(run_args, response)

    def test_d1_d2_many_fields_actions_do_not_create_attention_items(self):
        run_args = args(many_low_level_facts=True)
        result = self.execute(run_args)
        self.assertEqual(0, len(result["attention_items"]))
        self.assertEqual(0, result["attention_compression"]["candidate_action_refs_in_review"])
        self.assertEqual(0, result["attention_compression"]["candidate_field_refs_in_review"])
        self.assertGreater(result["attention_compression"]["candidate_action_total"], 30)
        self.assertGreater(result["attention_compression"]["candidate_field_total"], 40)

    def test_d3_related_findings_group_and_preserve_refs(self):
        run_args = args(grouped=True); result = self.execute(run_args)
        finding_statements = [s for section in result["projection"]["sections"] for s in section["statements"] if s["statement_kind"] == "FINDING_SUMMARY"]
        self.assertEqual(1, len(finding_statements))
        self.assertEqual(2, len(finding_statements[0]["source_refs"]))

    def test_d4_machine_resolvable_issue_rejected(self):
        run_args = args(decision_gap=True); response = response_for_args(run_args)
        response["attention_items"][0]["machine_resolvable"] = True
        with self.assertRaises(ProjectionContractError):
            self.execute(run_args, response)

    def test_e3_recommendation_remains_non_authoritative(self):
        result = self.execute(args(decision_gap=True))
        markdown = result["human_review_markdown"]
        self.assertIn("Agent 推荐方向（非权威）", markdown)
        self.assertNotIn("推荐方向已接受", markdown)

    def test_f1_to_f7_chinese_product_review_is_readable(self):
        result = self.execute(args(decision_gap=True))
        markdown = result["human_review_markdown"]
        for phrase in ("我们正在做什么", "核心用户与核心任务", "整体产品结构", "核心用户旅程", "已确认的关键决策", "当前仍存在的重要问题", "建议你重点判断"):
            self.assertIn(phrase, markdown)


if __name__ == "__main__":
    unittest.main()
