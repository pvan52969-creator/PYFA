import copy
import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

from aipe_vnext_m1.profiles.quick import expert_review_remediation as remediation  # noqa: E402
from aipe_vnext_m1.profiles.quick import reference_graph  # noqa: E402


SCORE = "BF-EXPERT-REVIEW-SCORE-ITEMS"
COMMENT = "BF-EXPERT-REVIEW-COMMENT"


def valid_bundle():
    return remediation.materialize_expert_review_contracts(SCORE, COMMENT, 322)


class Corrective6ReferenceFieldDiscoveryTests(unittest.TestCase):
    def validate(self, bundle):
        return remediation.validate_typed_references(bundle)

    def assert_rejected(self, mutate):
        bundle = valid_bundle()
        mutate(bundle)
        result = self.validate(bundle)
        self.assertEqual("FAIL", result["status"])
        self.assertGreater(result["invalid_reference_count"], 0)

    def test_baseline_uses_schema_and_governed_catalog_at_full_coverage(self):
        bundle = valid_bundle()
        result = self.validate(bundle)
        self.assertEqual("PASS", result["status"])
        self.assertEqual(100.0, result["coverage_percentage"])
        self.assertEqual(result["total_refs"], result["validator_covered_refs"])
        self.assertEqual(0, result["missing_descriptor_refs"])
        self.assertEqual(0, result["skipped_authority_refs"])
        self.assertNotIn("REFERENCE_TYPE_BY_FIELD", (ROOT / "scripts/lib/aipe_vnext_m1/profiles/quick/reference_graph.py").read_text())
        gates = remediation.evaluate_canonical_materialization(
            bundle, ROOT / "contracts" / "schemas"
        )["gates"]
        self.assertEqual("PASS", gates["MG-ER-C6-NO-FIELD-NAME-WHITELIST-DEPENDENCY"]["status"])

    def test_known_false_accept_source_route_is_rejected(self):
        self.assert_rejected(lambda b: b["scoring"]["c22"]["trigger_context"]["route_context_mapping"].update(source_route="/dangling-route"))

    def test_known_false_accept_business_target_is_rejected(self):
        self.assert_rejected(lambda b: b["scoring"]["c30"].update(business_target=["BO-DANGLING"]))

    def test_known_false_accept_result_route_is_rejected(self):
        self.assert_rejected(lambda b: b["scoring"]["c21"]["execution_path"].update(result_route="/dangling-result-route"))

    def test_known_false_accept_row_click_interaction_is_rejected(self):
        self.assert_rejected(lambda b: b["assignment"]["c22"]["placement"].update(row_click_interaction_ref="INTERACTION-DANGLING"))

    def test_wrong_business_target_type_is_rejected(self):
        self.assert_rejected(lambda b: b["scoring"]["c30"].update(business_target=[remediation.SCORING_ACTION]))

    def test_wrong_route_application_is_rejected(self):
        self.assert_rejected(lambda b: b["scoring"]["c21"]["execution_path"].update(result_route="/projects/applications"))

    def test_optional_route_and_page_interaction_positive_targets_survive(self):
        bundle = valid_bundle()
        bundle["scoring"]["c21"]["execution_path"]["result_route"] = "/innovation/projects/reviews"
        interaction = "PAGE-INTERACTION::APP-MANAGEMENT-UI::PG-ADMIN-PROJECT-APPLICATION"
        bundle["assignment"]["c22"]["placement"]["row_click_interaction_ref"] = interaction
        bundle["reference_registry"].append({
            "ref": interaction, "target_types": ["PAGE_INTERACTION"], "status": "ACTIVE",
            "authority_valid": True, "application_ref": remediation.ASSIGNMENT_APP,
            "page_ref": remediation.ASSIGNMENT_PAGE,
        })
        self.assertEqual("PASS", self.validate(bundle)["status"])

    def test_non_reference_strings_are_not_classified(self):
        roots = remediation._promotion_roots(valid_bundle())
        instances = reference_graph.discover_reference_instances(roots)
        paths = {row["path"] for row in instances}
        self.assertFalse(any(path.endswith("human_label") for path in paths))
        self.assertFalse(any(path.endswith("placement_reason") for path in paths))
        self.assertFalse(any(path.endswith("transaction_meaning") for path in paths))

    def test_missing_descriptor_fails_closed(self):
        roots = [{"contract_ref": "SYNTHETIC", "contract_type": "SYNTHETIC", "contract": {"mystery": "TARGET"}}]
        catalog = {"defaults": {"authority_bearing": True}, "field_descriptors": {"mystery": {}}}
        result = reference_graph.validate_reference_graph(roots, [], descriptor_catalog=catalog)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(1, result["missing_descriptor_refs"])

    def test_every_live_descriptor_class_has_generated_fail_closed_coverage(self):
        baseline = valid_bundle()
        roots = remediation._promotion_roots(baseline)
        field_paths = reference_graph.discover_reference_field_paths(roots)
        covered_classes = set()
        for row in field_paths:
            descriptor_class = (
                f"{row['schema_id']}::{row['path']}::{row.get('expected_target_type')}"
            )
            if not row.get("authority_bearing") or descriptor_class in covered_classes:
                continue
            covered_classes.add(descriptor_class)
            mutated_roots = copy.deepcopy(roots)
            root = next(item for item in mutated_roots if item["contract_ref"] == row["root_ref"])
            cursor = root["contract"]
            segments = re.findall(r"[^.\[\]]+|\[\]", row["path"])
            for segment in segments[:-1]:
                cursor = cursor[0] if segment == "[]" else cursor[segment]
            value = ["C6-DANGLING-REFERENCE"] if row.get("cardinality") == "LIST" else "C6-DANGLING-REFERENCE"
            if segments[-1] == "[]":
                cursor[0] = value
            else:
                cursor[segments[-1]] = value
            mutation = reference_graph.validate_reference_graph(
                mutated_roots, baseline["reference_registry"]
            )
            self.assertEqual("FAIL", mutation["status"], descriptor_class)
        self.assertEqual(
            len({
                f"{row['schema_id']}::{row['path']}::{row.get('expected_target_type')}"
                for row in field_paths if row.get("authority_bearing")
            }),
            len(covered_classes),
        )


if __name__ == "__main__":
    unittest.main()
