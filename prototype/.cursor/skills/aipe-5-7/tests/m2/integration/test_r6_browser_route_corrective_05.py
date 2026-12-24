from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.packaging.identity import tree_identity
from aipe_vnext_m2.prototype import (
    BrowserValidationError,
    BrowserValidator,
    PrototypeContractError,
    build_prototype_context,
    complete_artifact_inspection,
    inspect_artifact_claims,
)


class R6BrowserRouteCorrective05Tests(unittest.TestCase):
    def _historical(self) -> tuple[Path, dict]:
        workspace = Path(__file__).resolve().parents[4]
        historical = workspace / "shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-03"
        accepted = __import__("tools.m2_shadow.r6_support", fromlist=["accepted_inputs"]).accepted_inputs(workspace.parent)[0]
        return historical, build_prototype_context(**accepted)

    def test_d_all_sixteen_historical_failures_are_classified(self):
        workspace = Path(__file__).resolve().parents[4]
        value = json.loads((workspace / "evidence/r6-navigation-failure-classification.json").read_text(encoding="utf-8"))
        self.assertEqual(value["browser_failure_count"], 16)
        self.assertEqual(len(value["browser_failures"]), 16)
        self.assertEqual(value["unclassified_browser_failure_count"], 0)
        self.assertTrue(all(item["classification"] and item["scenario"] and item["failure_reason"] for item in value["browser_failures"]))

    def test_a_b_f_dynamic_surface_and_scenario_aware_historical_replay(self):
        historical, context = self._historical(); before = tree_identity(historical)
        claims = inspect_artifact_claims(historical, context["source_catalog"], allow_browser_only_surfaces=True)
        with tempfile.TemporaryDirectory() as directory:
            browser = BrowserValidator().diagnose(
                prototype_root=historical / "prototype", routes=claims["routes"], journey_coverage=[],
                evidence_root=Path(directory),
            )
        self.assertEqual(browser["status"], "PASS")
        self.assertTrue(browser["browser_verified_surface_supported"])
        self.assertTrue(browser["dynamic_browser_route_can_pass_without_static_edge"])
        self.assertTrue(browser["nav_usable_is_scenario_aware"])
        self.assertFalse(browser["all_role_nav_must_be_visible_simultaneously"])
        self.assertTrue(browser["route_scenarios"]["#/review/competition"].startswith("scenario-"))
        self.assertTrue(browser["route_scenarios"]["#/management"].startswith("scenario-"))
        self.assertTrue(all(item["prototype_role"] is None for item in browser["browser_scenarios"]))
        self.assertTrue(browser["responsive_375_valid"])
        self.assertTrue(browser["responsive_1440_valid"])
        self.assertTrue(browser["cross_page_navigation_valid"])
        self.assertEqual(before, tree_identity(historical))

    def test_a_broken_or_fatal_browser_result_rejects(self):
        validator = object.__new__(BrowserValidator)
        routes = [{"route_id": "route-a", "path": "#/a"}]
        base = {
            "failures": [{"reason": "BROKEN_OR_FATAL"}], "responsive_policy_explicit": True,
            "cross_page_navigation_valid": True, "browser_verified_surface_supported": False,
        }
        with self.assertRaisesRegex(BrowserValidationError, "BROWSER_VALIDATION_FAILED"):
            validator.validate_result(base, routes=routes, journey_coverage=[])

    def test_c_direct_routes_without_browser_transitions_fail_journey(self):
        historical, context = self._historical()
        claims = inspect_artifact_claims(historical, context["source_catalog"], allow_browser_only_surfaces=True)
        with self.assertRaisesRegex(PrototypeContractError, "PROTOTYPE_JOURNEY_ROUTE_NOT_REACHABLE"):
            complete_artifact_inspection(
                claims, context["source_catalog"],
                browser_interactions=[{
                    "interaction_id": "interaction-entry-only", "source_surface": "#/workbench",
                    "element_locator": "#self", "effect": "NAVIGATE", "destination_surface": "#/workbench",
                    "discovery": "BROWSER_RENDERED_CONTROL", "artifact_ref": "browser:default",
                }],
            )

    def test_c_e_browser_transitions_close_journey_without_creating_authority(self):
        historical, context = self._historical()
        claims = inspect_artifact_claims(historical, context["source_catalog"], allow_browser_only_surfaces=True)
        paths = [str(route["path"]) for route in claims["routes"]]
        interactions = []
        for index, path in enumerate(paths):
            interactions.append({
                "interaction_id": f"interaction-browser-{index}", "source_surface": paths[0],
                "element_locator": f"[data-test='{index}']", "effect": "NAVIGATE", "destination_surface": path,
                "discovery": "BROWSER_RENDERED_CONTROL", "artifact_ref": "browser:role:prototype",
            })
        completed = complete_artifact_inspection(
            claims, context["source_catalog"], browser_interactions=interactions,
            browser_scenarios=[{
                "scenario_id": "role:prototype", "prototype_role": "prototype", "classification": "PROTOTYPE_ONLY_PRESENTATION",
            }], browser_verified_surface_paths=paths, browser_entry_path=paths[0],
        )
        self.assertTrue(completed["journey_coverage"])
        role_entries = [item for item in completed["reconciliation_entries"] if item["category"] == "PROTOTYPE_ONLY"]
        self.assertEqual(len(role_entries), 1)
        self.assertEqual(role_entries[0]["candidate_or_decision_refs"], [])
        self.assertFalse(role_entries[0]["authority_invention"])
        self.assertTrue(completed["runtime_derivation"]["browser_verified_surfaces"])


if __name__ == "__main__":
    unittest.main()
