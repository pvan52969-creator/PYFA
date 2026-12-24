from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

import yaml

from aipe_vnext_m2.packaging.identity import tree_identity
from aipe_vnext_m2.prototype import (
    BrowserValidationError,
    BrowserValidator,
    PrototypeContractError,
    build_prototype_context,
    create_manifest,
    create_reconciliation,
    create_semantic_trace,
    inspect_artifact_bundle,
    inspect_artifact_structure,
    normalize_surface_locator,
)
from tests.m2.r6_fixtures import build_prototype, inputs, semantic_map


class R6MinimalSidecarCorrective02Tests(unittest.TestCase):
    def _bundle(self, directory: str) -> tuple[Path, dict[str, object]]:
        root = Path(directory) / "run"
        build_prototype(root)
        catalog = build_prototype_context(**inputs())["source_catalog"]
        return root, catalog

    def _write(self, root: Path, value: dict[str, object]) -> None:
        (root / "prototype-semantic-map.yaml").write_text(
            yaml.safe_dump(value, allow_unicode=True, sort_keys=False), encoding="utf-8",
        )

    def test_a1_a6_minimal_sidecar_omits_all_runtime_owned_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            value = semantic_map()
            self.assertEqual(set(value), {"surfaces"})
            self.assertTrue(all(set(surface).issubset({"locator", "label", "semantic_refs", "interactions", "review_refs"}) for surface in value["surfaces"]))
            result = inspect_artifact_bundle(root, catalog)
            self.assertEqual(len(result["routes"]), 3)
            self.assertTrue(result["runtime_derivation"]["primary_journey"])
            self.assertTrue(result["runtime_derivation"]["fixtures"])
            self.assertTrue(result["runtime_derivation"]["reconciliation"])

    def test_b1_canonical_locator_passes(self):
        self.assertEqual(normalize_surface_locator("#/request", ["#/", "#/request"]), "#/request")

    def test_b2_file_route_locator_normalizes_narrowly(self):
        self.assertEqual(normalize_surface_locator("prototype/index.html#/request", ["#/request"]), "#/request")
        self.assertEqual(normalize_surface_locator("/request", ["#/request"]), "#/request")

    def test_b3_unknown_locator_rejects(self):
        with self.assertRaisesRegex(PrototypeContractError, "LOCATOR_NOT_FOUND"):
            normalize_surface_locator("#/guessed", ["#/request"])

    def test_b4_ambiguous_locator_rejects(self):
        with self.assertRaisesRegex(PrototypeContractError, "LOCATOR_AMBIGUOUS"):
            normalize_surface_locator("/request", ["/request", "#/request"])

    def test_b5_duplicate_canonical_mapping_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            value = semantic_map()
            duplicate = copy.deepcopy(value["surfaces"][1]); duplicate["locator"] = "prototype/index.html#/request"
            value["surfaces"].append(duplicate); self._write(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_ROUTE_NOT_UNIQUE"):
                inspect_artifact_bundle(root, catalog)

    def test_c1_known_product_ref_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            result = inspect_artifact_bundle(root, catalog)
            self.assertIn("CANDIDATE::pages::PAGE::WORKBENCH", result["routes"][0]["semantic_refs"])

    def test_c2_unknown_ref_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory); value = semantic_map()
            value["surfaces"][0]["semantic_refs"] = ["CANDIDATE::pages::按标签猜"]
            self._write(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "SEMANTIC_REF_UNKNOWN"):
                inspect_artifact_bundle(root, catalog)

    def test_c3_r4_review_cannot_substitute_product_ref(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory); value = semantic_map()
            value["surfaces"][0]["semantic_refs"] = ["REVIEW::R4::FINDING_SET"]
            self._write(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "REVIEW_REF_CANNOT_BE_PRODUCT_SEMANTIC"):
                inspect_artifact_bundle(root, catalog)

    def test_c4_r5_review_cannot_become_decision(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory); value = semantic_map()
            value["surfaces"][0]["semantic_refs"] = ["REVIEW::R5::PROJECTION_AND_ATTENTION"]
            self._write(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "REVIEW_REF_CANNOT_BE_PRODUCT_SEMANTIC"):
                inspect_artifact_bundle(root, catalog)

    def test_c5_r4_1_ref_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory); value = semantic_map()
            value["surfaces"][0]["semantic_refs"] = ["REVIEW::R4.1::EXPERIMENT"]
            self._write(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "R4_1_EXPERIMENTAL_REF_FORBIDDEN"):
                inspect_artifact_bundle(root, catalog)

    def test_d1_d5_all_governance_metadata_is_runtime_derived(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            context = build_prototype_context(**inputs())
            inspected = inspect_artifact_bundle(root, catalog)
            manifest = create_manifest(
                prototype_run_id="DIAGNOSTIC", candidate_ref=context["candidate_ref"], routes=inspected["routes"],
                journey_coverage=inspected["journey_coverage"], fixtures=inspected["fixtures"],
                design_context_refs=[], artifact_refs=inspected["artifact_refs"],
            )
            trace = create_semantic_trace(prototype_run_id="DIAGNOSTIC", entries=inspected["trace_entries"], source_catalog=catalog)
            reconciliation = create_reconciliation(source_candidate=context["candidate_ref"], prototype_run_id="DIAGNOSTIC", entries=inspected["reconciliation_entries"])
            self.assertTrue(all(route["route_id"].startswith("route-") for route in manifest["routes"]))
            self.assertTrue(manifest["journey_coverage"][0]["primary"])
            self.assertEqual(manifest["fixture_declarations"][0]["authority_class"], "PROTOTYPE_FIXTURE_ONLY")
            self.assertEqual({item["kind"] for item in trace["entries"]}, {"ROUTE", "JOURNEY", "INTERACTION", "WORKFLOW_STATE"})
            self.assertEqual(reconciliation["status"], "PASS")

    def test_e_host_reconciliation_cannot_override_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory); value = semantic_map()
            value["reconciliation"] = [{"classification": "SEMANTIC_CONFLICT", "semantic_impact": "MATERIAL"}]
            self._write(root, value)
            inspected = inspect_artifact_bundle(root, catalog)
            result = create_reconciliation(source_candidate={"candidate_hash": "h"}, prototype_run_id="RUN", entries=inspected["reconciliation_entries"])
            self.assertTrue(inspected["runtime_derivation"]["host_reconciliation_ignored"])
            self.assertEqual(result["category_counts"]["SEMANTIC_CONFLICT"], 0)
            self.assertEqual(set(result["category_counts"]), {"SPEC_ONLY", "PROTOTYPE_ONLY", "SEMANTIC_CONFLICT", "SOLUTION_VARIATION", "IMPLEMENTATION_DETAIL_ONLY"})

    def test_f1_f5_failed_corrective_01_replays_in_memory_without_mutation(self):
        workspace = Path(__file__).resolve().parents[4]
        historical = workspace / "shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-01"
        if not historical.is_dir():
            self.skipTest("historical corrective-01 run unavailable")
        before = tree_identity(historical)
        context = build_prototype_context(**__import__("tools.m2_shadow.r6_support", fromlist=["accepted_inputs"]).accepted_inputs(workspace.parent)[0])
        inspected = inspect_artifact_bundle(historical, context["source_catalog"])
        manifest = create_manifest(
            prototype_run_id="DIAGNOSTIC_ONLY", candidate_ref=context["candidate_ref"], routes=inspected["routes"],
            journey_coverage=inspected["journey_coverage"], fixtures=inspected["fixtures"],
            design_context_refs=[], artifact_refs=inspected["artifact_refs"],
        )
        reconciliation = create_reconciliation(source_candidate=context["candidate_ref"], prototype_run_id="DIAGNOSTIC_ONLY", entries=inspected["reconciliation_entries"])
        self.assertEqual(len(manifest["routes"]), 8)
        self.assertEqual(reconciliation["status"], "PASS")
        self.assertFalse((historical / "manifest/prototype-manifest.yaml").exists())
        self.assertEqual(before, tree_identity(historical))

    def test_f6_f7_historical_375_defect_remains_and_run_stays_invalid(self):
        workspace = Path(__file__).resolve().parents[4]
        historical = workspace / "shadow/prototype-runs/PROTOTYPE-R6-20260830T080856Z"
        if not historical.is_dir():
            self.skipTest("historical browser-defect run unavailable")
        before = tree_identity(historical); structure = inspect_artifact_structure(historical)
        journey = [{"journey_ref": "DIAGNOSTIC_ONLY", "route_ids": [route["route_id"] for route in structure["routes"]], "primary": True}]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(BrowserValidationError, r"'width': 375.*'navUsable': False"):
                BrowserValidator().validate(prototype_root=historical / "prototype", routes=structure["routes"], journey_coverage=journey, evidence_root=Path(directory))
        self.assertFalse((historical / "manifest/prototype-manifest.yaml").exists())
        self.assertEqual(before, tree_identity(historical))


if __name__ == "__main__":
    unittest.main()
