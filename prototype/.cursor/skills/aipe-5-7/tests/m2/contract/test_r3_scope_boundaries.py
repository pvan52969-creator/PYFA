from __future__ import annotations

import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]


class R3ScopeBoundaryTests(unittest.TestCase):
    def test_formal_gate_count_remains_five(self):
        graph = yaml.safe_load((ROOT / "graphs/AIPE_M2_CONVERGENCE_GRAPH_V1.yaml").read_text(encoding="utf-8"))
        self.assertEqual(["HG-Q1", "HG-Q2", "HG-Q3", "HG-D1", "HG-D2"], graph["formal_gates"])
        self.assertEqual(0, graph["new_formal_gate_count"])

    def test_r3_has_no_critic_human_projection_or_prototype_package(self):
        package = ROOT / "scripts/lib/aipe_vnext_m2"
        self.assertFalse((package / "review").exists())
        self.assertFalse((package / "prototype").exists())
        self.assertFalse((package / "human_projection").exists())

    def test_policy_forbids_m1_fallback_and_direct_commit(self):
        policy = yaml.safe_load((ROOT / "policies/m2/r3-quick-shadow-synthesis-policy-v1.yaml").read_text(encoding="utf-8"))
        self.assertIn("M1_PRODUCT_GENERATOR_FALLBACK", policy["forbidden"])
        self.assertIn("DIRECT_CANDIDATE_WRITE_BY_PRODUCER", policy["forbidden"])
        self.assertTrue(policy["execution"]["whole_product_first"])

    def test_global_graph_is_responsibility_level_only(self):
        graph = yaml.safe_load((ROOT / "graphs/AIPE_M2_CONVERGENCE_GRAPH_V1.yaml").read_text(encoding="utf-8"))
        ids = {item["id"] for item in graph["node_families"]}
        self.assertTrue({"CONTEXT_ASSEMBLY", "DELTA_BUILD", "GUARDRAIL", "COMMIT"}.isdisjoint(ids))
        self.assertEqual(["M2_SHADOW_ENTRY", "QUICK_Q2_SHADOW", "SHADOW_RESULT"], graph["shadow_flow"]["sequence"])
        self.assertEqual("ENGINE_INTERNAL_NON_ROUTING", graph["shadow_flow"]["status"])


if __name__ == "__main__":
    unittest.main()
