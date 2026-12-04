from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from aipe_vnext_m2.projection import (
    HumanReviewProjectionRunner,
    ProjectionContractError,
    RecordedHumanReviewProjectionHost,
    build_host_result_schema,
    build_projection_context,
    create_attention_item,
    create_projection,
    preflight_host_schema,
    render_supported_fact,
    render_human_review,
)
from tests.m2.r5_fixtures import args, response_for_args
from tools.m2_shadow.prepare_r5_pre_host import accepted_context


class R5FocusedCorrective01Tests(unittest.TestCase):
    def context(self, run_args):
        return build_projection_context(
            candidate_value=run_args["candidate_value"], goal=run_args["goal"],
            scope=run_args["scope"], accepted_decisions=run_args["accepted_decisions"],
            finding_set=run_args["finding_set"], authority_snapshot_ref=run_args["authority_snapshot_ref"],
            important_assumptions=run_args["important_assumptions"],
            capability_context=run_args["capability_context"], source_paths=run_args["source_paths"],
        )

    def execute(self, run_args, response=None):
        return HumanReviewProjectionRunner(
            RecordedHumanReviewProjectionHost(response or response_for_args(run_args)),
            projection_contract_hash="c" * 64,
        ).run(**run_args)

    def assert_rejects(self, run_args, response, pattern=None):
        manager = self.assertRaisesRegex(ProjectionContractError, pattern) if pattern else self.assertRaises(ProjectionContractError)
        with manager:
            self.execute(run_args, response)

    def test_a1_to_a7_support_index_comes_only_from_accepted_inputs(self):
        context, _ = accepted_context()
        atoms = list(context["projection_support_index"]["atoms"].values())
        families = {atom["claim_family"] for atom in atoms}
        for family in ("GOAL", "ACTOR", "JOURNEY", "PRODUCT_STRUCTURE", "ACCEPTED_DECISION", "R4_FINDING"):
            with self.subTest(family=family):
                self.assertIn(family, families)
        self.assertEqual(16, sum(atom["claim_family"] == "ACCEPTED_DECISION" for atom in atoms))
        self.assertEqual(8, sum(atom["claim_family"] == "R4_FINDING" for atom in atoms))
        serialized = json.dumps(context["projection_support_index"], ensure_ascii=False)
        self.assertNotIn("M2-R4.1-", serialized)
        self.assertNotIn("R4.1_REVISION", serialized)

    def test_b1_to_b5_valid_fact_families_pass(self):
        run_args = args(decision_gap=True)
        result = self.execute(run_args)
        facts = [statement for section in result["projection"]["sections"] for statement in section["statements"] if statement["statement_type"] == "SUPPORTED_FACT"]
        self.assertTrue(facts)
        self.assertTrue(all(statement["text"] for statement in facts))
        self.assertTrue(all(statement["support_atom_refs"] for statement in facts))

    def test_c1_wrong_source_type_rejects(self):
        run_args = args(); response = response_for_args(run_args); context = self.context(run_args)
        decision_ref = context["expected_recall"]["accepted_decisions"][0]
        statement = response["sections"][0]["statements"][0]
        statement["source_refs"] = [decision_ref]
        statement["support_atom_refs"] = [context["projection_support_index"]["source_to_atom"][decision_ref]]
        self.assert_rejects(run_args, response, "family")

    def test_c2_valid_decision_ref_wrong_decision_value_rejects(self):
        run_args = args(); response = response_for_args(run_args); context = self.context(run_args)
        refs = context["expected_recall"]["accepted_decisions"]
        first_atom = context["projection_support_index"]["source_to_atom"][refs[0]]
        second_atom = context["projection_support_index"]["source_to_atom"][refs[1]]
        statement = response["sections"][5]["statements"][0]
        statement["source_refs"] = [refs[0]]
        statement["support_atom_refs"] = [first_atom]
        statement["text"] = render_supported_fact([second_atom], context["projection_support_index"])
        self.assert_rejects(run_args, response, "NOT_CANONICAL")

    def test_c3_valid_actor_ref_wrong_actor_subject_rejects(self):
        run_args = args(); response = response_for_args(run_args); context = self.context(run_args)
        refs = context["expected_recall"]["core_actors"]
        first_atom = context["projection_support_index"]["source_to_atom"][refs[0]]
        second_atom = context["projection_support_index"]["source_to_atom"][refs[1]]
        statement = response["sections"][1]["statements"][0]
        statement["source_refs"] = [refs[0]]
        statement["support_atom_refs"] = [first_atom]
        statement["text"] = render_supported_fact([second_atom], context["projection_support_index"])
        self.assert_rejects(run_args, response, "NOT_CANONICAL")

    def test_c4_valid_page_ref_invented_workflow_relation_rejects(self):
        run_args = args(); response = response_for_args(run_args); context = self.context(run_args)
        structure = context["expected_recall"]["major_product_structure"]
        page_ref = next(ref for ref in structure if "::pages::" in ref)
        workflow_ref = next(ref for ref in structure if "::workflows::" in ref)
        page_atom = context["projection_support_index"]["source_to_atom"][page_ref]
        workflow_atom = context["projection_support_index"]["source_to_atom"][workflow_ref]
        statement = response["sections"][2]["statements"][0]
        statement["source_refs"] = [page_ref]
        statement["support_atom_refs"] = [page_atom]
        statement["text"] = render_supported_fact([workflow_atom], context["projection_support_index"])
        self.assert_rejects(run_args, response, "NOT_CANONICAL")

    def test_c5_valid_finding_ref_unrelated_product_fact_rejects(self):
        run_args = args(); response = response_for_args(run_args)
        statement = response["sections"][6]["statements"][0]
        statement["text"] = "该产品已经具备量子支付结算、无人机配送和区块链存证能力。"
        self.assert_rejects(run_args, response, "NOT_CANONICAL")

    def test_c6_primary_fabricated_capability_with_valid_goal_refs_rejects(self):
        run_args = args(); response = response_for_args(run_args)
        statement = response["sections"][0]["statements"][0]
        statement["text"] = "该产品已经具备量子支付结算、无人机配送和区块链存证能力。"
        self.assert_rejects(run_args, response, "NOT_CANONICAL")

    def test_d1_inference_with_relevant_atoms_is_non_authoritative(self):
        result = self.execute(args())
        statement = result["projection"]["sections"][4]["statements"][0]
        self.assertEqual(("INFERRED_FOR_REVIEW", "AGENT_INTERPRETATION"), (statement["statement_type"], statement["statement_kind"]))

    def test_d2_inference_presented_as_fact_rejects(self):
        run_args = args(); response = response_for_args(run_args)
        statement = response["sections"][4]["statements"][0]
        statement.update({"statement_type": "SUPPORTED_FACT", "statement_kind": "PRODUCT_CLAIM", "support_status": "SUPPORTED"})
        self.assert_rejects(run_args, response)

    def test_d3_recommendation_remains_non_authoritative(self):
        run_args = args(); response = response_for_args(run_args)
        response["sections"][4]["statements"][0].update({"statement_type": "AGENT_RECOMMENDATION", "statement_kind": "AGENT_RECOMMENDATION"})
        result = self.execute(run_args, response)
        self.assertIn("Agent 推荐方向（非权威）", result["human_review_markdown"])

    def test_d4_recommendation_presented_as_accepted_decision_rejects(self):
        run_args = args(); response = response_for_args(run_args)
        statement = response["sections"][4]["statements"][0]
        statement.update({"statement_type": "SUPPORTED_FACT", "statement_kind": "ACCEPTED_DECISION", "support_status": "SUPPORTED", "text": ""})
        self.assert_rejects(run_args, response)

    def test_e1_attention_factual_premise_supported(self):
        result = self.execute(args(decision_gap=True))
        item = result["attention_items"][0]
        self.assertTrue(item["factual_premise"])
        self.assertTrue(item["premise_atom_refs"])

    def test_e2_attention_factual_premise_fabrication_rejects(self):
        run_args = args(decision_gap=True); response = response_for_args(run_args)
        response["attention_items"][0]["factual_premise"] = "系统已经具备自动批准能力。"
        self.assert_rejects(run_args, response, "ATTENTION_FACTUAL_PREMISE_NOT_CANONICAL")

    def test_e3_e4_attention_recommendation_cannot_create_decision(self):
        run_args = args(decision_gap=True); response = response_for_args(run_args)
        response["attention_items"][0]["accepted_decision"] = True
        self.assert_rejects(run_args, response, "cannot create Product Authority")

    def test_f_recall_remains_complete(self):
        result = self.execute(args(grouped=True))
        context = result["request"]["context"]
        refs = {ref for anchor in result["projection"]["trace_anchors"] for ref in anchor["source_refs"]}
        for family in ("goal", "core_actors", "core_journeys", "major_product_structure", "accepted_decisions", "critical_major_findings"):
            self.assertTrue(set(context["expected_recall"][family]) <= refs)

    def test_g_h_compression_and_readability_hide_support_ids(self):
        result = self.execute(args(many_low_level_facts=True, decision_gap=True))
        markdown = result["human_review_markdown"]
        self.assertNotIn("SUPPORT::", markdown)
        self.assertNotIn("claim_family", markdown)
        self.assertLess(sum(len(section["statements"]) for section in result["projection"]["sections"]), result["attention_compression"]["machine_source_element_count"])
        self.assertIn("建议你重点判断", markdown)

    def test_i_host_schema_remains_provider_known_good(self):
        context = self.context(args())
        schema = build_host_result_schema(sorted(context["source_catalog"]), sorted(context["projection_support_index"]["atoms"]))
        self.assertEqual("PASS", preflight_host_schema(schema)["status"])

    def test_no_general_purpose_semantic_engine_is_introduced(self):
        root = Path(__file__).resolve().parents[3] / "scripts/lib/aipe_vnext_m2/projection"
        source = (root / "support.py").read_text(encoding="utf-8").casefold()
        for forbidden in ("embedding", "cosine", "transformer", "language model", "nli model"):
            self.assertNotIn(forbidden, source)

    def test_existing_real_output_migrates_in_memory_to_supported_atoms(self):
        context, _ = accepted_context()
        workspace = Path(__file__).resolve().parents[4]
        response = json.loads((workspace / "shadow/projection-runs/PROJECTION-R5-20260830T010000Z/host/response.json").read_text(encoding="utf-8"))
        migrated = copy.deepcopy(response)
        atom_for = context["projection_support_index"]["source_to_atom"]
        for section in migrated["sections"]:
            for statement in section["statements"]:
                if statement["support_status"] == "SUPPORTED":
                    statement["statement_type"] = "SUPPORTED_FACT"
                    statement["text"] = ""
                elif statement["statement_kind"] == "AGENT_RECOMMENDATION":
                    statement["statement_type"] = "AGENT_RECOMMENDATION"
                else:
                    statement["statement_type"] = "INFERRED_FOR_REVIEW"
                statement["support_atom_refs"] = [atom_for[ref] for ref in statement["source_refs"]]
        attention = []
        for index, item in enumerate(migrated["attention_items"], 1):
            item["premise_atom_refs"] = [atom_for[ref] for ref in item["source_refs"]]
            attention.append(create_attention_item(
                item, source_catalog=context["source_catalog"], support_index=context["projection_support_index"],
                candidate_ref=context["candidate_ref"], sequence=index,
            ))
        projection = create_projection(
            {"projection_id": "R5_HISTORICAL_LOCAL_MIGRATION", "executive_summary": migrated["executive_summary"], "sections": migrated["sections"]},
            source_catalog=context["source_catalog"], support_index=context["projection_support_index"],
            candidate_ref=context["candidate_ref"], attention_items=attention,
            expected_recall=context["expected_recall"],
        )
        markdown = render_human_review(projection, attention)
        self.assertEqual(16, len(projection["decision_refs"]))
        self.assertEqual(8, len(projection["finding_refs"]))
        self.assertEqual(19, len(projection["trace_anchors"]))
        self.assertNotIn("SUPPORT::", markdown)
        self.assertIn("Agent 推荐方向（非权威）", markdown)

    def test_historical_real_output_is_classified_but_not_silently_patched(self):
        workspace = Path(__file__).resolve().parents[4]
        response = json.loads((workspace / "shadow/projection-runs/PROJECTION-R5-20260830T010000Z/host/response.json").read_text(encoding="utf-8"))
        statements = [item for section in response["sections"] for item in section["statements"]]
        self.assertEqual(17, sum(item["support_status"] == "SUPPORTED" for item in statements))
        self.assertEqual(2, sum(item["statement_kind"] == "AGENT_RECOMMENDATION" for item in statements))
        self.assertTrue(all("support_atom_refs" not in item for item in statements))
        self.assertTrue(all("premise_atom_refs" not in item for item in response["attention_items"]))


if __name__ == "__main__":
    unittest.main()
