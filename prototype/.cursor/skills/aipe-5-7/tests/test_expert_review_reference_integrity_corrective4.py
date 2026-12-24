import copy
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

from aipe_vnext_m1.profiles.quick.expert_review_remediation import (  # noqa: E402
    ASSIGNMENT_EFFECT,
    ASSIGNMENT_PAGE_EXPERIENCE,
    SCORING_ACTION,
    SCORING_EFFECT,
    SCORING_FORM,
    SCORING_PAGE,
    evaluate_canonical_materialization,
    materialize_expert_review_contracts,
    validate_typed_references,
)


SCHEMAS = ROOT / "contracts" / "schemas"
SCORE = "BF-EXPERT-REVIEW-SCORE-ITEMS"
COMMENT = "BF-EXPERT-REVIEW-COMMENT"


def valid_bundle():
    return materialize_expert_review_contracts(SCORE, COMMENT, 322)


class Corrective4ReferenceIntegrityTests(unittest.TestCase):
    def assert_ref_rejected(self, mutate):
        bundle = valid_bundle()
        mutate(bundle)
        result = validate_typed_references(bundle)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual("FAIL", evaluate_canonical_materialization(bundle, SCHEMAS)["status"])

    def registry(self, bundle, ref):
        return next(item for item in bundle["reference_registry"] if item["ref"] == ref)

    # Required fail-closed negative reference cases 1-18.
    def test_n01_missing_page_experience_target(self):
        self.assert_ref_rejected(lambda b: b.update(reference_registry=[x for x in b["reference_registry"] if x["ref"] != b["page_field_usage"][0]["page_experience_ref"]]))

    def test_n02_page_ref_used_as_page_experience(self):
        self.assert_ref_rejected(lambda b: b["page_field_usage"][0].update(page_experience_ref=SCORING_PAGE))

    def test_n03_route_used_as_page_experience(self):
        self.assert_ref_rejected(lambda b: b["page_field_usage"][0].update(page_experience_ref="/innovation/projects/reviews"))

    def test_n04_form_string_used_as_carrier_contract(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c22"]["placement"].update(carrier_ref="FORM"))

    def test_n05_missing_carrier_target(self):
        self.assert_ref_rejected(lambda b: b.update(reference_registry=[x for x in b["reference_registry"] if x["ref"] != SCORING_FORM]))

    def test_n06_wrong_carrier_type(self):
        def mutate(b): self.registry(b, SCORING_FORM)["target_types"] = ["PAGE"]
        self.assert_ref_rejected(mutate)

    def test_n07_product_action_as_effect_authority(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c22"]["placement"].update(effect_authority_ref=f"aipe-quick/product/functional-model/feature-action-model.yaml#{SCORING_ACTION}"))

    def test_n08_wrong_actions_effect_authority(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref=ASSIGNMENT_EFFECT))

    def test_n09_effect_authority_wrong_application(self):
        def mutate(b): self.registry(b, SCORING_EFFECT)["application_ref"] = "APP-MANAGEMENT-UI"
        self.assert_ref_rejected(mutate)

    def test_n10_superseded_authority(self):
        def mutate(b): self.registry(b, SCORING_EFFECT)["status"] = "SUPERSEDED"
        self.assert_ref_rejected(mutate)

    def test_n11_dangling_page_task(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c30"].update(page_task_ref="TASK-DANGLING"))

    def test_n12_dangling_field(self):
        self.assert_ref_rejected(lambda b: b["page_field_usage"][0].update(field_ref="BF-DANGLING"))

    def test_n13_dangling_role(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c30"].update(role_refs=["ROLE-DANGLING"]))

    def test_n14_dangling_state(self):
        self.assert_ref_rejected(lambda b: b["field_write_authority"][0].update(applicable_states=["STATE-DANGLING"]))

    def test_n15_cross_application_page_experience(self):
        self.assert_ref_rejected(lambda b: b["page_field_usage"][0].update(page_experience_ref=ASSIGNMENT_PAGE_EXPERIENCE))

    def test_n16_syntactically_valid_wrong_type(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref=SCORING_PAGE))

    def test_n17_guessed_fallback_ref(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref="EFFECT::ACT-F-PROJECT-04-05-ACTION"))

    def test_n18_unresolved_alias(self):
        self.assert_ref_rejected(lambda b: b["scoring"]["c22"]["placement"].update(carrier_ref="FORM::PG-PORTAL-PROJECT-EXPERT::COMPLETE-PROJECT-REVIEW"))

    # Required positive reference survival cases.
    def test_p01_valid_page_experience(self): self.assertEqual("PASS", validate_typed_references(valid_bundle())["status"])
    def test_p02_valid_page_ref(self): self.assertEqual(SCORING_PAGE, valid_bundle()["scoring"]["c30"]["page_ref"])
    def test_p03_valid_page_task(self): self.assertTrue(valid_bundle()["scoring"]["c30"]["page_task_ref"].startswith("TASK-"))
    def test_p04_valid_form_carrier(self): self.assertEqual(SCORING_FORM, valid_bundle()["scoring"]["c22"]["placement"]["carrier_ref"])
    def test_p05_valid_effect_authority(self): self.assertEqual(SCORING_EFFECT, valid_bundle()["scoring"]["c23"]["effect_authority_ref"])
    def test_p06_product_action_stays_product_action(self): self.assertEqual(SCORING_ACTION, valid_bundle()["scoring"]["c30"]["action_ref"])
    def test_p07_valid_fields(self): self.assertEqual([SCORE, COMMENT], [x["field_ref"] for x in valid_bundle()["page_field_usage"]])
    def test_p08_valid_roles(self): self.assertEqual(["REVIEW_EXPERT"], valid_bundle()["scoring"]["c30"]["role_refs"])
    def test_p09_valid_placement(self): self.assertTrue(valid_bundle()["scoring"]["c30"]["candidate22_placement_ref"].startswith("PLACEMENT::"))
    def test_p10_valid_applicability(self): self.assertTrue(valid_bundle()["scoring"]["c30"]["candidate23_applicability_ref"].startswith("candidate23::"))
    def test_p11_valid_source_authority(self): self.assertEqual("HD-C29-02-EXPERT-SCORING", valid_bundle()["canonical_authorities"]["effect_authorities"][1]["authority_evidence"]["human_decision_ref"])


if __name__ == "__main__":
    unittest.main()
