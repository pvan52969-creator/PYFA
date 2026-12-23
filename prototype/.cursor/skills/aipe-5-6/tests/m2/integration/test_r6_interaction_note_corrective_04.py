from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml

from aipe_vnext_m2.packaging.identity import tree_identity
from aipe_vnext_m2.prototype import (
    BrowserValidator,
    PrototypeContractError,
    build_prototype_context,
    derive_route_id,
    inspect_artifact_bundle,
    inspect_artifact_structure,
    normalize_surface_locator,
)
from aipe_vnext_m2.prototype.artifact import MINIMAL_SIDECAR_CONTRACT, _interaction_notes


class R6InteractionNoteCorrective04Tests(unittest.TestCase):
    def test_a1_absent_or_null_normalizes_to_empty_list(self):
        self.assertEqual(_interaction_notes(None), [])

    def test_a2_scalar_string_normalizes_to_single_item_list(self):
        self.assertEqual(_interaction_notes("  打开详情  "), ["打开详情"])

    def test_a3_string_list_preserves_order(self):
        self.assertEqual(_interaction_notes([" 第二步 ", "第一步"]), ["第二步", "第一步"])

    def test_a4_number_rejects(self):
        with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_INTERACTION_NOTE_INVALID"):
            _interaction_notes(1)

    def test_a5_boolean_and_object_reject(self):
        for value in (True, {"note": "x"}):
            with self.subTest(value=value), self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_INTERACTION_NOTE_INVALID"):
                _interaction_notes(value)

    def test_a6_mixed_list_rejects(self):
        with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_INTERACTION_NOTE_INVALID"):
            _interaction_notes(["valid", 2])

    def test_a7_nested_or_empty_string_rejects(self):
        for value in (["valid", ["nested"]], ["  "]):
            with self.subTest(value=value), self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_INTERACTION_NOTE_INVALID"):
                _interaction_notes(value)

    def _historical(self) -> tuple[Path, dict]:
        workspace = Path(__file__).resolve().parents[4]
        historical = workspace / "shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-03"
        accepted = __import__("tools.m2_shadow.r6_support", fromlist=["accepted_inputs"]).accepted_inputs(workspace.parent)[0]
        return historical, build_prototype_context(**accepted)

    def test_b1_b4_notes_remain_outside_product_and_decision_authority(self):
        historical, _ = self._historical()
        sidecar = yaml.safe_load((historical / "prototype-semantic-map.yaml").read_text(encoding="utf-8"))
        notes = [_interaction_notes(item.get("interactions")) for item in sidecar["surfaces"]]
        self.assertEqual(sum(map(len, notes)), 8)
        self.assertEqual(MINIMAL_SIDECAR_CONTRACT["surfaces"]["interactions_classification"], "PROTOTYPE_INTERACTION_NOTE_NON_AUTHORITATIVE")

    def test_b2_note_cannot_create_route_or_journey_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root / "prototype").mkdir()
            (root / "prototype/index.html").write_text('<main data-page="home"><button>Stay</button></main>', encoding="utf-8")
            (root / "prototype-semantic-map.yaml").write_text(
                "surfaces:\n  - locator: '#home'\n    label: Home\n    semantic_refs: [KNOWN]\n    interactions: 'Navigate to a route that does not exist'\n",
                encoding="utf-8",
            )
            catalog = {
                "KNOWN": {"authority_class": "PRODUCT_AUTHORITY"},
                "CANDIDATE::journeys::JOURNEY::KNOWN": {"authority_class": "PRODUCT_AUTHORITY"},
            }
            inspected = inspect_artifact_bundle(root, catalog)
            self.assertEqual(len(inspected["routes"]), 1)
            self.assertEqual(inspected["journey_coverage"][0]["route_ids"], [inspected["routes"][0]["route_id"]])

    def test_c1_c5_historical_raw_sidecar_is_immutable_and_fully_normalized(self):
        historical, context = self._historical(); before = tree_identity(historical)
        structure = inspect_artifact_structure(historical)
        sidecar = yaml.safe_load((historical / "prototype-semantic-map.yaml").read_text(encoding="utf-8"))
        semantic_refs = [ref for item in sidecar["surfaces"] for ref in item["semantic_refs"]]
        notes = [_interaction_notes(item.get("interactions")) for item in sidecar["surfaces"]]
        self.assertEqual(len(structure["routes"]), 8)
        self.assertEqual(sum(map(len, notes)), 8)
        self.assertEqual(len(semantic_refs), 38)
        self.assertFalse(set(semantic_refs) - set(context["source_catalog"]))
        self.assertTrue(structure["interactions"])
        self.assertEqual(before, tree_identity(historical))

    def test_c6_c7_historical_replay_fail_closes_before_manifest_and_reconciliation(self):
        historical, context = self._historical(); before = tree_identity(historical)
        with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_JOURNEY_ROUTE_NOT_REACHABLE:#/review/competition"):
            inspect_artifact_bundle(historical, context["source_catalog"])
        self.assertFalse((historical / "manifest/prototype-manifest.yaml").exists())
        self.assertFalse((historical / "reconciliation/prototype-reconciliation.yaml").exists())
        self.assertEqual(before, tree_identity(historical))

    def test_c8_maximum_diagnostic_browser_reclassifies_scenario_false_failures(self):
        historical, _ = self._historical(); before = tree_identity(historical)
        structure = inspect_artifact_structure(historical)
        sidecar = yaml.safe_load((historical / "prototype-semantic-map.yaml").read_text(encoding="utf-8"))
        routes = []
        for item in sidecar["surfaces"]:
            locator = normalize_surface_locator(item["locator"], structure["route_locators"])
            routes.append({"route_id": derive_route_id(locator), "path": locator, "surface_label": item["label"], "semantic_refs": item["semantic_refs"]})
        entry = structure["route_graph"]["entry_path"]
        entry_id = next(item["route_id"] for item in routes if item["path"] == entry)
        with tempfile.TemporaryDirectory() as directory:
            result = BrowserValidator().diagnose(
                prototype_root=historical / "prototype", routes=routes,
                journey_coverage=[{"journey_ref": "DIAGNOSTIC_ENTRY_ONLY", "route_ids": [entry_id], "primary": True}],
                evidence_root=Path(directory),
            )
        self.assertEqual({item["width"] for item in result["measurements"]}, {375, 1440})
        self.assertTrue(result["responsive_375_valid"])
        self.assertTrue(result["responsive_1440_valid"])
        self.assertTrue(result["cross_page_navigation_valid"])
        self.assertTrue(result["nav_usable_is_scenario_aware"])
        self.assertLessEqual(len(result["browser_scenarios"]), 16)
        self.assertTrue(all(item["prototype_role"] is None for item in result["browser_scenarios"]))
        self.assertFalse((historical / "manifest/prototype-manifest.yaml").exists())
        self.assertEqual(before, tree_identity(historical))

    def test_d1_d4_contract_and_generator_budget_remain_unchanged(self):
        self.assertEqual(MINIMAL_SIDECAR_CONTRACT["surfaces"]["required"], ["locator", "label", "semantic_refs"])
        self.assertEqual(MINIMAL_SIDECAR_CONTRACT["surfaces"]["optional"], ["review_refs", "interactions"])
        self.assertNotIn("interaction_id", MINIMAL_SIDECAR_CONTRACT["surfaces"])


if __name__ == "__main__":
    unittest.main()
