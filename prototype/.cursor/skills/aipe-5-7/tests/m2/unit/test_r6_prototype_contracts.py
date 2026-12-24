import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.prototype import PrototypeContractError, build_prototype_context, create_manifest, create_reconciliation, create_semantic_trace, inspect_artifact_bundle
from tests.m2.r6_fixtures import build_prototype, inputs


class R6PrototypeContractTests(unittest.TestCase):
    def test_manifest_is_non_authoritative_and_fixture_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "run"; build_prototype(root)
            context = build_prototype_context(**inputs())
            result = inspect_artifact_bundle(root, context["source_catalog"])
            manifest = create_manifest(prototype_run_id="RUN-1", candidate_ref={"candidate_hash": "h"}, routes=result["routes"], journey_coverage=result["journey_coverage"], fixtures=result["fixtures"], design_context_refs=[], artifact_refs=result["artifact_refs"])
            self.assertEqual(manifest["authority"], "NON_AUTHORITATIVE_PROTOTYPE")
            self.assertEqual(manifest["fixture_declarations"][0]["authority_class"], "PROTOTYPE_FIXTURE_ONLY")
            self.assertTrue(all(item["route_id"].startswith("route-") for item in manifest["routes"]))

    def test_all_five_reconciliation_categories_supported(self):
        entries = [
            {"entry_id": f"R-{index}", "category": category, "prototype_refs": [f"runtime:{index}"],
             "candidate_or_decision_refs": [], "reason": "Runtime classification test", "semantic_impact": "NONE"}
            for index, category in enumerate(("SPEC_ONLY", "PROTOTYPE_ONLY", "SEMANTIC_CONFLICT", "SOLUTION_VARIATION", "IMPLEMENTATION_DETAIL_ONLY"), 1)
        ]
        reconciliation = create_reconciliation(source_candidate={"candidate_hash": "h"}, prototype_run_id="RUN", entries=entries)
        self.assertEqual(set(reconciliation["category_counts"]), {"SPEC_ONLY", "PROTOTYPE_ONLY", "SEMANTIC_CONFLICT", "SOLUTION_VARIATION", "IMPLEMENTATION_DETAIL_ONLY"})

    def test_material_semantic_conflict_fails_reconciliation(self):
        entry = {"entry_id": "C", "category": "SEMANTIC_CONFLICT", "prototype_refs": ["state:not-x"], "candidate_or_decision_refs": ["DECISION::D-1"], "reason": "Candidate says X, prototype says not-X", "semantic_impact": "MATERIAL"}
        result = create_reconciliation(source_candidate={"candidate_hash": "h"}, prototype_run_id="RUN", entries=[entry])
        self.assertEqual(result["status"], "FAIL")

    def test_authority_invention_fails_reconciliation(self):
        entry = {"entry_id": "A", "category": "PROTOTYPE_ONLY", "prototype_refs": ["permission:new"], "candidate_or_decision_refs": [], "reason": "new permission", "semantic_impact": "MATERIAL", "authority_invention": True}
        result = create_reconciliation(source_candidate={"candidate_hash": "h"}, prototype_run_id="RUN", entries=[entry])
        self.assertEqual(result["prototype_only_authority_semantic_count"], 1)
        self.assertEqual(result["status"], "FAIL")

    def test_trace_unknown_authority_fails_closed(self):
        with self.assertRaisesRegex(PrototypeContractError, "TRACE_SOURCE_UNKNOWN"):
            create_semantic_trace(prototype_run_id="RUN", entries=[{"kind": "ROUTE", "prototype_ref": "x", "semantic_refs": ["UNKNOWN"]}], source_catalog={})

    def test_available_and_applicable_sets_are_not_generator_inputs(self):
        self.assertNotIn("available_fields", inputs())
        self.assertNotIn("applicable_actions", inputs())
        self.assertNotIn("expected_page_set", inputs())


if __name__ == "__main__":
    unittest.main()
