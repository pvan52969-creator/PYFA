from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.packaging.identity import tree_identity
from aipe_vnext_m2.prototype import (
    BrowserValidator,
    PrototypeContractError,
    build_prototype_context,
    canonicalize_route_syntax,
    create_manifest,
    create_reconciliation,
    create_semantic_trace,
    discover_artifact_interactions,
    discover_artifact_route_graph,
    discover_artifact_routes,
    inspect_artifact_bundle,
)


class R6RouteInteractionCorrective03Tests(unittest.TestCase):
    def _prototype(self, directory: str, html: str, js: str = "") -> Path:
        root = Path(directory) / "prototype"; root.mkdir()
        (root / "index.html").write_text(html, encoding="utf-8")
        (root / "app.js").write_text(js, encoding="utf-8")
        return root

    def test_a1_a4_equivalent_fragment_forms_canonicalize(self):
        expected = "#/workbench"
        self.assertEqual(canonicalize_route_syntax("#/workbench"), expected)
        self.assertEqual(canonicalize_route_syntax("#workbench"), expected)
        self.assertEqual(canonicalize_route_syntax("index.html#workbench"), expected)
        self.assertEqual(canonicalize_route_syntax("prototype/index.html#workbench"), expected)

    def test_a5_unknown_or_human_label_is_not_guessed(self):
        with self.assertRaisesRegex(PrototypeContractError, "ROUTE_SYNTAX_INVALID"):
            canonicalize_route_syntax("工作台")

    def test_a6_declared_surface_canonical_collision_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._prototype(directory, '<main data-page="workbench"></main><main data-page="/workbench"></main>')
            with self.assertRaisesRegex(PrototypeContractError, "ROUTE_CANONICAL_COLLISION"):
                discover_artifact_route_graph(root)

    def test_b1_b3_hash_styles_are_discovered_as_one_canonical_graph(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._prototype(directory, '<a href="#workbench">A</a><a href="#/workbench">B</a>')
            graph = discover_artifact_route_graph(root)
            self.assertEqual(graph["canonical_paths"], ["#/workbench"])
            self.assertEqual(set(graph["routes"][0]["raw_locators"]), {"#workbench", "#/workbench"})

    def test_b4_candidate_semantics_do_not_create_routes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._prototype(directory, '<a href="#only-artifact">A</a>')
            self.assertEqual(discover_artifact_routes(root), ["#/only-artifact"])
            self.assertNotIn("#/candidate-page", discover_artifact_routes(root))

    def test_c4_actual_dom_and_script_interactions_are_discovered(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._prototype(
                directory,
                '<main data-page="workbench"><button data-route="detail">Go</button></main><main data-page="detail"><form id="f"></form></main>',
                "route('detail')",
            )
            graph = discover_artifact_route_graph(root); interactions = discover_artifact_interactions(root, graph)
            self.assertTrue(any(item["destination_surface"] == "#/detail" for item in interactions))
            self.assertTrue(any(item["effect"] == "FORM_SUBMIT" for item in interactions))
            self.assertTrue(all(item["interaction_id"].startswith("interaction-") for item in interactions))

    def _historical(self) -> tuple[Path, dict]:
        workspace = Path(__file__).resolve().parents[4]
        historical = workspace / "shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-02"
        accepted = __import__("tools.m2_shadow.r6_support", fromlist=["accepted_inputs"]).accepted_inputs(workspace.parent)[0]
        return historical, build_prototype_context(**accepted)

    def test_c1_c3_natural_language_notes_are_non_authoritative(self):
        historical, context = self._historical(); before = tree_identity(historical)
        inspected = inspect_artifact_bundle(historical, context["source_catalog"])
        self.assertEqual(len(inspected["interaction_notes"]), 15)
        self.assertTrue(all(item["authority"] == "NON_AUTHORITATIVE" for item in inspected["interaction_notes"]))
        trace_refs = {ref for item in inspected["trace_entries"] if item["kind"] == "INTERACTION" for ref in item["semantic_refs"]}
        self.assertTrue(trace_refs)
        self.assertTrue(all(ref.startswith("PROTOTYPE_SOLUTION::INTERACTION::") for ref in trace_refs))
        self.assertFalse(any(ref.startswith("DECISION::") or ref.startswith("CANDIDATE::") for ref in trace_refs))
        self.assertEqual(before, tree_identity(historical))

    def test_e_historical_runtime_replay_reaches_manifest_trace_and_reconciliation(self):
        historical, context = self._historical(); before = tree_identity(historical)
        inspected = inspect_artifact_bundle(historical, context["source_catalog"])
        semantic_refs = [ref for route in inspected["routes"] for ref in route["semantic_refs"]]
        self.assertEqual(len(inspected["routes"]), 8)
        self.assertEqual(len(semantic_refs), 35)
        self.assertFalse(set(semantic_refs) - set(context["source_catalog"]))
        manifest = create_manifest(
            prototype_run_id="DIAGNOSTIC_ONLY", candidate_ref=context["candidate_ref"], routes=inspected["routes"],
            journey_coverage=inspected["journey_coverage"], fixtures=inspected["fixtures"],
            design_context_refs=[], artifact_refs=inspected["artifact_refs"],
        )
        trace = create_semantic_trace(prototype_run_id="DIAGNOSTIC_ONLY", entries=inspected["trace_entries"], source_catalog=context["source_catalog"])
        reconciliation = create_reconciliation(source_candidate=context["candidate_ref"], prototype_run_id="DIAGNOSTIC_ONLY", entries=inspected["reconciliation_entries"])
        self.assertEqual(len(manifest["routes"]), 8)
        self.assertEqual({item["kind"] for item in trace["entries"]}, {"ROUTE", "JOURNEY", "INTERACTION", "WORKFLOW_STATE"})
        self.assertEqual(reconciliation["status"], "PASS")
        self.assertFalse((historical / "manifest/prototype-manifest.yaml").exists())
        self.assertEqual(before, tree_identity(historical))

    def test_e_historical_browser_diagnostic_covers_both_widths_without_publication(self):
        historical, context = self._historical(); before = tree_identity(historical)
        inspected = inspect_artifact_bundle(historical, context["source_catalog"])
        with tempfile.TemporaryDirectory() as directory:
            result = BrowserValidator().diagnose(
                prototype_root=historical / "prototype", routes=inspected["routes"],
                journey_coverage=inspected["journey_coverage"], evidence_root=Path(directory),
            )
        self.assertEqual({item["width"] for item in result["measurements"]}, {375, 1440})
        self.assertTrue(result["cross_page_navigation_valid"])
        self.assertFalse((historical / "manifest/prototype-manifest.yaml").exists())
        self.assertFalse((Path(__file__).resolve().parents[4] / "shadow/bindings/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-02/r6-shadow-binding.json").exists())
        self.assertEqual(before, tree_identity(historical))


if __name__ == "__main__":
    unittest.main()
