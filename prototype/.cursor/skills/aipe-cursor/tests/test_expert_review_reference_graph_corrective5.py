import copy
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

from aipe_vnext_m1.profiles.quick.expert_review_remediation import (  # noqa: E402
    ASSIGNMENT_ACTION,
    ASSIGNMENT_EFFECT,
    ASSIGNMENT_FIELD_WRITE_AUTHORITY,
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


class Corrective5ReferenceGraphTests(unittest.TestCase):
    def registry(self, bundle, ref):
        return next(item for item in bundle["reference_registry"] if item["ref"] == ref)

    def effect(self, bundle, action):
        return next(item for item in bundle["canonical_authorities"]["effect_authorities"]
                    if item["action_ref"] == action)

    def assert_rejected(self, mutate):
        bundle = valid_bundle()
        mutate(bundle)
        self.assertEqual("FAIL", validate_typed_references(bundle)["status"])
        self.assertEqual("FAIL", evaluate_canonical_materialization(bundle, SCHEMAS)["status"])

    # Required counterfactuals, spanning direct and nested authority dependencies.
    def test_n01_remove_page_experience_target(self):
        self.assert_rejected(lambda b: b["canonical_authorities"].update(page_experiences=[]))

    def test_n02_page_id_as_page_experience(self):
        self.assert_rejected(lambda b: b["page_field_usage"][0].update(page_experience_ref=SCORING_PAGE))

    def test_n03_remove_carrier_registry_record(self):
        self.assert_rejected(lambda b: b["canonical_authorities"].update(carrier_authorities=[]))

    def test_n04_raw_form_as_carrier(self):
        self.assert_rejected(lambda b: b["scoring"]["c22"]["placement"].update(carrier_ref="FORM"))

    def test_n05_wrong_carrier_type(self):
        self.assert_rejected(lambda b: self.registry(b, SCORING_FORM).update(target_types=["PAGE"]))

    def test_n06_wrong_carrier_application(self):
        self.assert_rejected(lambda b: b["canonical_authorities"]["carrier_authorities"][0].update(application_ref="APP-MANAGEMENT-UI"))

    def test_n07_remove_effect_authority_target(self):
        self.assert_rejected(lambda b: b["canonical_authorities"].update(
            effect_authorities=[x for x in b["canonical_authorities"]["effect_authorities"]
                                if x["action_ref"] != SCORING_ACTION]))

    def test_n08_product_action_as_effect(self):
        self.assert_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref=SCORING_ACTION))

    def test_n09_wrong_actions_effect(self):
        self.assert_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref=ASSIGNMENT_EFFECT))

    def test_n10_remove_required_effect_dependency(self):
        self.assert_rejected(lambda b: self.effect(b, ASSIGNMENT_ACTION).update(field_write_authority_refs=[]))

    def test_n11_product_action_as_field_write_dependency(self):
        self.assert_rejected(lambda b: self.effect(b, ASSIGNMENT_ACTION).update(field_write_authority_refs=[ASSIGNMENT_ACTION]))

    def test_n12_dangling_field_write_dependency(self):
        self.assert_rejected(lambda b: self.effect(b, ASSIGNMENT_ACTION).update(field_write_authority_refs=["FIELD-WRITE:DANGLING"]))

    def test_n13_unknown_role(self):
        self.assert_rejected(lambda b: b["scoring"]["c30"].update(role_refs=["ROLE-UNKNOWN"]))

    def test_n14_valid_but_wrong_role(self):
        self.assert_rejected(lambda b: b["scoring"]["c30"].update(role_refs=["COLLEGE_ADMIN"]))

    def test_n15_unknown_state(self):
        self.assert_rejected(lambda b: self.effect(b, SCORING_ACTION).update(applicable_states=["STATE-UNKNOWN"]))

    def test_n16_wrong_application(self):
        self.assert_rejected(lambda b: b["scoring"]["c23"].update(application_ref="APP-MANAGEMENT-UI"))

    def test_n17_superseded_authority(self):
        self.assert_rejected(lambda b: self.registry(b, SCORING_EFFECT).update(status="SUPERSEDED"))

    def test_n18_unresolved_alias(self):
        self.assert_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref="ALIAS::SCORING-EFFECT"))

    def test_n19_ambiguous_alias(self):
        self.assert_rejected(lambda b: b["reference_registry"].append(copy.deepcopy(self.registry(b, SCORING_FORM))))

    def test_n20_guessed_prefix(self):
        self.assert_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref="EFFECT::SCORING"))

    def test_n21_syntactically_valid_wrong_type(self):
        self.assert_rejected(lambda b: b["scoring"]["c23"].update(effect_authority_ref=SCORING_PAGE))

    def test_n22_nested_dangling_depth_two(self):
        self.assert_rejected(lambda b: self.effect(b, SCORING_ACTION).update(
            state_transition_authority_refs=["STATE-TRANSITION:DANGLING"]))

    def test_n23_nested_wrong_type_depth_three(self):
        self.assert_rejected(lambda b: b["canonical_authorities"]["carrier_authorities"][0].update(
            field_write_authority_refs=[SCORING_ACTION]))

    def test_n24_unknown_page_task(self):
        self.assert_rejected(lambda b: b["canonical_authorities"]["carrier_authorities"][0].update(
            page_task_ref="TASK-UNKNOWN"))

    def test_n25_cross_application_page_experience(self):
        self.assert_rejected(lambda b: b["canonical_authorities"]["page_experiences"][0].update(
            application_ref="APP-MANAGEMENT-UI"))

    def test_n26_nested_authority_marked_invalid(self):
        self.assert_rejected(lambda b: self.registry(b, ASSIGNMENT_FIELD_WRITE_AUTHORITY).update(authority_valid=False))

    def test_positive_full_graph_survives(self):
        bundle = valid_bundle()
        result = validate_typed_references(bundle)
        self.assertEqual("PASS", result["status"])
        self.assertEqual(result["total_refs"], result["validator_covered_refs"])
        self.assertEqual(100.0, result["coverage_percentage"])
        self.assertGreater(result["recursive_reference_instance_count"], 55)
        self.assertEqual(22, result["root_contract_count"])
        self.assertEqual(0, result["invalid_reference_count"])

    def test_positive_carrier_and_effect_dependencies_survive(self):
        bundle = valid_bundle()
        carrier = bundle["canonical_authorities"]["carrier_authorities"][0]
        self.assertEqual(SCORING_FORM, carrier["carrier_ref"])
        self.assertEqual([SCORE, COMMENT], carrier["field_refs"])
        self.assertEqual([ASSIGNMENT_FIELD_WRITE_AUTHORITY],
                         self.effect(bundle, ASSIGNMENT_ACTION)["field_write_authority_refs"])
        self.assertEqual("PASS", evaluate_canonical_materialization(bundle, SCHEMAS)["status"])


if __name__ == "__main__":
    unittest.main()
