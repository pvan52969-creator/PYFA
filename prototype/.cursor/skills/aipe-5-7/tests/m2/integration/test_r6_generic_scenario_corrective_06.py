from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.prototype import BrowserValidationError, BrowserValidator


HTML = """<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="styles.css"></head>
<body><nav><a href="#/home">Home</a></nav><main><h1>Home</h1>
<button id="semantic" data-role="presentation">Semantic hint</button>
<button id="unknown" data-mystery="unrecognized">Unknown hint</button>
<button id="unchanged">No state change</button>
<section id="chooser" role="dialog" hidden><h2>Presentation chooser</h2>
<button id="target" data-view="target">Target</button><button id="duplicate" data-switch="elsewhere">Duplicate target</button>
<button id="close">Close</button></section></main><script src="app.js"></script></body></html>"""

CSS = """body{margin:0;font-family:sans-serif}nav,main{padding:16px}button,a{display:inline-block;margin:4px;padding:8px}@media(max-width:600px){nav,main{padding:8px}}"""

JS = """const chooser=document.querySelector('#chooser');
const open=()=>{chooser.hidden=false};
document.querySelector('#semantic').onclick=open;document.querySelector('#unknown').onclick=open;
document.querySelector('#close').onclick=()=>{chooser.hidden=true};
document.querySelector('#target').onclick=()=>{location.hash='#/target'};
document.querySelector('#duplicate').onclick=()=>{location.hash='#/target'};
const render=()=>{document.querySelector('h1').textContent=location.hash==='#/target'?'Target':location.hash==='#/home'||!location.hash?'Home':'Missing'};
addEventListener('hashchange',render);render();"""


class R6GenericScenarioCorrective06Tests(unittest.TestCase):
    def _fixture(self, root: Path) -> None:
        (root / "index.html").write_text(HTML, encoding="utf-8")
        (root / "styles.css").write_text(CSS, encoding="utf-8")
        (root / "app.js").write_text(JS, encoding="utf-8")

    def test_a_b_generic_hints_behavior_dedupe_cycle_and_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); self._fixture(root)
            evidence = root / "c06-evidence"
            result = BrowserValidator().diagnose(
                prototype_root=root,
                routes=[{"route_id": "home", "path": "#/home"}, {"route_id": "target", "path": "#/target"}],
                journey_coverage=[], evidence_root=evidence,
            )
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["scenario_discovery_max_depth"], 2)
        self.assertEqual(result["scenario_discovery_max_states"], 16)
        self.assertLessEqual(result["scenario_state_count"], 16)
        self.assertEqual(max(item["depth"] for item in result["browser_scenarios"]), 2)
        self.assertEqual(len({item["fingerprint"] for item in result["browser_scenarios"]}), result["scenario_state_count"])
        self.assertIn("#/target", result["behaviorally_reachable_paths"])
        self.assertTrue(any(item["depth"] == 2 for item in result["browser_scenario_transitions"]))
        self.assertTrue(all(item["transition_type"] == "SCENARIO_TRANSITION" for item in result["browser_scenario_transitions"]))
        self.assertTrue(all(item["transition_type"] == "PRODUCT_NAVIGATION_TRANSITION" for item in result["browser_observed_interactions"]))
        self.assertFalse(any(item["control_locator"] == "#unchanged" for item in result["browser_scenario_transitions"]))
        menu_targets = [item["destination_scenario_id"] for item in result["browser_scenario_transitions"] if item["control_locator"] in {"#semantic", "#unknown"}]
        self.assertEqual(len(set(menu_targets)), 1)
        self.assertFalse(result["scenario_state_is_product_actor"])
        self.assertFalse(result["scenario_state_can_create_permission"])

    def test_c_direct_route_existence_and_broken_graph_fail_closed(self) -> None:
        validator = object.__new__(BrowserValidator)
        result = {
            "failures": [], "responsive_policy_explicit": True,
            "cross_page_navigation_valid": False, "browser_verified_surface_supported": True,
        }
        with self.assertRaisesRegex(BrowserValidationError, "CROSS_PAGE_NAVIGATION_NOT_REACHABLE"):
            validator.validate_result(result, routes=[{"route_id": "a", "path": "#/a"}], journey_coverage=[])

    def test_d_browser_scenario_has_no_product_authority_fields(self) -> None:
        observation = {
            "currentRoute": "#/home", "navigationTargets": [], "selectedControls": [],
            "visibleSurfaces": [{"locator": "main", "heading": "Home"}],
        }
        self.assertEqual(
            BrowserValidator._scenario_fingerprint(observation),
            BrowserValidator._scenario_fingerprint(dict(observation)),
        )
        forbidden = {"actor", "permission", "accepted_decision", "product_authority"}
        self.assertTrue(forbidden.isdisjoint(observation))


if __name__ == "__main__":
    unittest.main()
