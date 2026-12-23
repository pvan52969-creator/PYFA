import copy
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from aipe_vnext_m2.packaging.identity import tree_identity
from aipe_vnext_m2.prototype import (
    BrowserValidator,
    ExecutingGoalDirectedPrototypeHost,
    GoalDirectedPrototypeRunner,
    PrototypeContractError,
    PrototypeHostError,
    RecordedGoalDirectedPrototypeHost,
    build_prototype_context,
    derive_route_id,
    inspect_artifact_bundle,
    inspect_artifact_structure,
)
from tests.m2.r6_fixtures import build_prototype, host_result, inputs, semantic_map


class R6PrototypeRunnerTests(unittest.TestCase):
    def test_synthetic_whole_product_runs_in_real_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            runner = GoalDirectedPrototypeRunner(RecordedGoalDirectedPrototypeHost(build_prototype), BrowserValidator(), r6_tree_hash="synthetic-tree", prototype_contract_hash="prototype-contract", reconciliation_contract_hash="reconciliation-contract")
            result = runner.run(workspace_root=Path(directory), prototype_run_id="SYNTHETIC-R6", require_real_host=False, **inputs())
            self.assertEqual(result["status"], "PASS_R6_GOAL_DIRECTED_PROTOTYPE_IMPLEMENTATION")
            self.assertTrue(result["browser_validation"]["responsive_375_valid"])
            self.assertTrue(result["browser_validation"]["responsive_1440_valid"])
            self.assertEqual(len(result["browser_validation"]["screenshots"]), 6)
            self.assertEqual(result["browser_validation"]["dom_measurement"], "EXACT_CDP_DEVICE_METRICS_SCENARIO_APPLICABLE_NAV_MATERIAL_CONTENT_AND_ROUTE_FINGERPRINT")
            self.assertTrue(all(item["innerWidth"] == item["width"] for item in result["browser_validation"]["measurements"]))
            self.assertFalse(result["browser_validation"]["critical_horizontal_overflow_present"])
            self.assertEqual(result["reconciliation"]["unresolved_material_semantic_conflict_count"], 0)
            self.assertFalse(result["shadow_binding"]["effects"]["candidate_mutated"])
            self.assertNotIn("routes", result["host_result"])
            self.assertTrue(all(route["route_id"].startswith("route-") for route in result["manifest"]["routes"]))

    def test_current_decision_item_id_preserved_in_real_runner_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            values=inputs()
            values['accepted_decisions']=[{'decision_item_id':'D-1','summary':'Synthetic current accepted decision'}]
            runner=GoalDirectedPrototypeRunner(RecordedGoalDirectedPrototypeHost(build_prototype), BrowserValidator(),
                r6_tree_hash='synthetic-tree',prototype_contract_hash='prototype-contract',reconciliation_contract_hash='reconciliation-contract')
            result=runner.run(workspace_root=Path(directory),prototype_run_id='CURRENT-DECISION-REF',require_real_host=False,**values)
            self.assertEqual(['D-1'],result['shadow_binding']['accepted_decision_refs'])
            self.assertTrue(result['browser_validation']['responsive_375_valid'])

    def _bundle(self, directory: str) -> tuple[Path, dict]:
        root = Path(directory) / "run"
        build_prototype(root)
        context = build_prototype_context(**inputs())
        return root, context["source_catalog"]

    def _write_map(self, root: Path, value: dict) -> None:
        (root / "prototype-semantic-map.yaml").write_text(
            yaml.safe_dump(value, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )

    def test_runtime_derives_route_id_deterministically(self):
        self.assertEqual(derive_route_id("#/detail"), derive_route_id("#/detail"))
        self.assertNotEqual(derive_route_id("#/detail"), derive_route_id("#/request"))

    def test_unknown_semantic_ref_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            value = semantic_map(); value["surfaces"][0]["semantic_refs"] = ["PAGE::按中文猜测"]
            self._write_map(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_SEMANTIC_REF_UNKNOWN"):
                inspect_artifact_bundle(root, catalog)

    def test_missing_sidecar_for_material_surfaces_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            (root / "prototype-semantic-map.yaml").unlink()
            with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_SEMANTIC_SIDECAR_MISSING"):
                inspect_artifact_bundle(root, catalog)

    def test_sidecar_locator_that_does_not_exist_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            value = semantic_map(); value["surfaces"][0]["locator"] = "#/missing"
            self._write_map(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_SIDECAR_LOCATOR_NOT_FOUND"):
                inspect_artifact_bundle(root, catalog)

    def test_duplicate_derived_route_identity_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            value = semantic_map(); value["surfaces"].append(copy.deepcopy(value["surfaces"][0]))
            self._write_map(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_ROUTE_NOT_UNIQUE"):
                inspect_artifact_bundle(root, catalog)

    def test_fixture_data_remains_prototype_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            inspected = inspect_artifact_bundle(root, catalog)
            self.assertTrue(all(item["authority_class"] == "PROTOTYPE_FIXTURE_ONLY" for item in inspected["fixtures"]))
            value = semantic_map(); value["fixtures"] = [{"authority_class": "PRODUCT_AUTHORITY"}]
            self._write_map(root, value)
            inspected = inspect_artifact_bundle(root, catalog)
            self.assertTrue(all(item["authority_class"] == "PROTOTYPE_FIXTURE_ONLY" for item in inspected["fixtures"]))
            self.assertNotIn("PRODUCT_AUTHORITY", str(inspected["fixtures"]))

    def test_review_refs_cannot_become_product_semantics(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            value = semantic_map(); value["surfaces"][0]["semantic_refs"] = ["REVIEW::R4::FINDING_SET"]
            self._write_map(root, value)
            with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_REVIEW_REF_CANNOT_BE_PRODUCT_SEMANTIC"):
                inspect_artifact_bundle(root, catalog)

    def test_manifest_is_runtime_derived_not_host_trusted(self):
        def invalid_builder(root: Path):
            build_prototype(root)
            return {**host_result(), "manifest_identity": "host-invented"}
        with tempfile.TemporaryDirectory() as directory:
            host = RecordedGoalDirectedPrototypeHost(invalid_builder)
            with self.assertRaisesRegex(PrototypeHostError, "PROTOTYPE_HOST_GOVERNANCE_METADATA_FORBIDDEN"):
                host.generate({"prototype_run_id": "X"}, Path(directory) / "run")

    def test_candidate_does_not_generate_missing_routes(self):
        with tempfile.TemporaryDirectory() as directory:
            root, catalog = self._bundle(directory)
            inspected = inspect_artifact_bundle(root, catalog)
            self.assertEqual({"#/", "#/request", "#/detail"}, {item["path"] for item in inspected["routes"]})
            self.assertNotIn("#/candidate-generated", {item["path"] for item in inspected["routes"]})

    def test_historical_failed_run_stays_immutable_and_diagnostic_only(self):
        historical = Path(__file__).resolve().parents[4] / "shadow/prototype-runs/PROTOTYPE-R6-20260830T080856Z"
        if not historical.is_dir():
            self.skipTest("historical failed run fixture unavailable")
        before = tree_identity(historical)
        structure = inspect_artifact_structure(historical)
        self.assertEqual(len(structure["routes"]), 10)
        with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_SEMANTIC_SIDECAR_MISSING"):
            inspect_artifact_bundle(historical, {})
        self.assertFalse((historical / "manifest/prototype-manifest.yaml").exists())
        self.assertEqual(before, tree_identity(historical))

    def test_host_attempt_is_persisted_before_post_processing_failure(self):
        def executor(request, root):
            result = build_prototype(root)
            value = semantic_map(); value["surfaces"][0]["semantic_refs"] = ["UNKNOWN::REF"]
            self._write_map(root, value)
            return {**result, "__host_execution_metadata__": {"run_id": "local-attempt-1"}}
        with tempfile.TemporaryDirectory() as directory:
            host = ExecutingGoalDirectedPrototypeHost(
                executor, provider_identity="LOCAL_TEST", model_identity="LOCAL_TEST",
                adapter_identity="LOCAL_TEST", adapter_version="1",
            )
            runner = GoalDirectedPrototypeRunner(
                host, BrowserValidator(), r6_tree_hash="test-tree",
                prototype_contract_hash="prototype-contract", reconciliation_contract_hash="reconciliation-contract",
            )
            with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_SEMANTIC_REF_UNKNOWN"):
                runner.run(workspace_root=Path(directory), prototype_run_id="ATTEMPT-R6", require_real_host=True, **inputs())
            attempt_path = Path(directory) / "shadow/prototype-runs/ATTEMPT-R6/evidence/host-attempt.json"
            attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
            self.assertTrue(attempt["host_invoked"])
            self.assertEqual(attempt["external_run_id"], "local-attempt-1")
            self.assertEqual(attempt["post_processing_terminal_stage"], "RUNTIME_POST_PROCESSING_FAILED")


if __name__ == "__main__":
    unittest.main()
import json
