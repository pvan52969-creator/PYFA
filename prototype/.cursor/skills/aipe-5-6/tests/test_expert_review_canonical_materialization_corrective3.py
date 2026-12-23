import copy
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

from aipe_vnext_m1.profiles.quick.expert_review_remediation import (  # noqa: E402
    evaluate_canonical_materialization,
    materialize_expert_review_contracts,
    validate_canonical_contracts,
)


SCORE = "BF-EXPERT-REVIEW-SCORE-ITEMS"
COMMENT = "BF-EXPERT-REVIEW-COMMENT"
SCHEMAS = ROOT / "contracts" / "schemas"


def valid_bundle():
    return materialize_expert_review_contracts(SCORE, COMMENT, 322)


class Corrective3CanonicalMaterializationTests(unittest.TestCase):
    def assert_rejected(self, mutate):
        bundle = valid_bundle()
        mutate(bundle)
        self.assertEqual("FAIL", evaluate_canonical_materialization(bundle, SCHEMAS)["status"])

    # Required negative cases 1-20.
    def test_n01_rejects_singular_role_ref(self):
        def mutate(b):
            x = b["field_write_authority"][0]; x["role_ref"] = x.pop("role_refs")[0]
        self.assert_rejected(mutate)

    def test_n02_rejects_singular_page_ref(self):
        def mutate(b):
            x = b["field_write_authority"][0]; x["page_ref"] = x.pop("page_refs")[0]
        self.assert_rejected(mutate)

    def test_n03_rejects_applicable_state_refs_alias(self):
        def mutate(b):
            x = b["field_write_authority"][0]; x["applicable_state_refs"] = x.pop("applicable_states")
        self.assert_rejected(mutate)

    def test_n04_rejects_missing_source_authority(self):
        self.assert_rejected(lambda b: b["field_write_authority"][0].pop("source_authority"))

    def test_n05_rejects_missing_required_page_field_usage_property(self):
        self.assert_rejected(lambda b: b["page_field_usage"][0].pop("primary_user_task_ref"))

    def test_n06_rejects_unknown_canonical_property(self):
        self.assert_rejected(lambda b: b["field_write_authority"][0].update(unknown_property=True))

    def test_n07_rejects_generic_dictionary_as_c21(self):
        self.assert_rejected(lambda b: b["scoring"]["c21"].update(execution_path={"action_ref": "generic"}))

    def test_n08_rejects_schema_valid_wrong_role(self):
        self.assert_rejected(lambda b: b["field_write_authority"][0].update(role_refs=["STUDENT"]))

    def test_n09_rejects_schema_valid_wrong_page(self):
        self.assert_rejected(lambda b: b["page_field_usage"][0].update(page_ref="PG-WRONG"))

    def test_n10_rejects_wrong_scoring_field_ref(self):
        self.assert_rejected(lambda b: b["page_field_usage"][0].update(field_ref="BF-WRONG"))

    def test_n11_rejects_independent_score_comment_actions(self):
        self.assert_rejected(lambda b: b["transaction_safety"].update(independent_product_actions=2))

    def test_n12_rejects_persistent_draft_capability(self):
        self.assert_rejected(lambda b: b["transaction_safety"].update(persistent_draft_capability=True))

    def test_n13_rejects_partial_submission(self):
        self.assert_rejected(lambda b: b["transaction_safety"].update(partial_submission_allowed=True))

    def test_n14_rejects_post_submit_edit(self):
        self.assert_rejected(lambda b: b["transaction_safety"].update(post_submit_edit_allowed=True))

    def test_n15_rejects_c30_before_upstream_field_contracts(self):
        self.assert_rejected(lambda b: b.update(field_write_authority=[]))

    def test_n16_rejects_dangling_page_experience_ref(self):
        self.assert_rejected(lambda b: b["page_field_usage"][0].update(page_experience_ref="page-experience:DANGLING"))

    def test_n17_rejects_dangling_primary_task_ref(self):
        self.assert_rejected(lambda b: b["page_field_usage"][0].update(primary_user_task_ref="TASK-DANGLING"))

    def test_n18_rejects_candidate31_workaround(self):
        self.assert_rejected(lambda b: b["candidate31"].update(executed=True))

    def test_n19_rejects_partial_semantic_support_regeneration(self):
        self.assert_rejected(lambda b: b["semantic_support"].update(regeneration_mode="TARGETED"))

    def test_n20_rejects_unrelated_contract_mutation(self):
        self.assert_rejected(lambda b: b.update(scope_conservation=False))

    # Required positive survival cases 1-16.
    def test_p01_known_valid_fwa_shape_parses(self):
        self.assertEqual("PASS", validate_canonical_contracts(valid_bundle(), SCHEMAS)["results"][0]["status"])

    def test_p02_score_fwa_parses(self):
        self.assertEqual(SCORE, valid_bundle()["field_write_authority"][0]["field_ref"])

    def test_p03_comment_fwa_parses(self):
        self.assertEqual(COMMENT, valid_bundle()["field_write_authority"][1]["field_ref"])

    def test_p04_known_valid_pfu_shape_parses(self):
        self.assertEqual("FORM", valid_bundle()["page_field_usage"][0]["usage_roles"][0])

    def test_p05_score_input_usage_parses(self):
        self.assertTrue(valid_bundle()["page_field_usage"][0]["required_for_task"])

    def test_p06_comment_input_usage_parses(self):
        self.assertTrue(valid_bundle()["page_field_usage"][1]["required_for_task"])

    def test_p07_c21_contracts_parse(self):
        self.assertEqual("AIPE_ACTION_EXECUTION_PATH_CONTRACT_V1", valid_bundle()["scoring"]["c21"]["execution_path"]["schema_version"])

    def test_p08_c22_contracts_parse(self):
        self.assertEqual("FORM_ACTION", valid_bundle()["scoring"]["c22"]["placement"]["ui_scope"])

    def test_p09_c23_contracts_parse(self):
        self.assertEqual(["REVIEW_EXPERT"], valid_bundle()["scoring"]["c23"]["applicable_role_refs"])

    def test_p10_c30_contracts_parse(self):
        self.assertEqual("VALID_BINDING", valid_bundle()["scoring"]["c30"]["binding_verdict"])

    def test_p11_all_schema_refs_close(self):
        self.assertEqual("PASS", validate_canonical_contracts(valid_bundle(), SCHEMAS)["status"])

    def test_p12_business_semantics_remain_faithful(self):
        self.assertEqual("PASS", evaluate_canonical_materialization(valid_bundle(), SCHEMAS)["status"])

    def test_p13_assignment_remediation_survives(self):
        self.assertEqual(["COLLEGE_ADMIN", "SCHOOL_BUSINESS_ADMIN"], valid_bundle()["assignment"]["c30"]["business_actor"])

    def test_p14_scoring_transaction_remains_atomic(self):
        self.assertEqual("SCORE_AND_COMMENT_ONE_COMPLETE_REVIEW_TRANSACTION", valid_bundle()["scoring"]["c30"]["transaction_meaning"])

    def test_p15_full_regeneration_plan_survives(self):
        self.assertEqual("FULL_GOVERNED_BASELINE", valid_bundle()["semantic_support"]["regeneration_mode"])

    def test_p16_candidate31_readiness_restored(self):
        self.assertEqual(0, valid_bundle()["candidate31"]["remaining_blockers"])


if __name__ == "__main__":
    unittest.main()
