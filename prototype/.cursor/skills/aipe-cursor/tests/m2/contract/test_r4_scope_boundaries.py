from __future__ import annotations

import unittest
from pathlib import Path


class R4ScopeBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = Path(__file__).resolve().parents[3]
        cls.critic_root = cls.skill / "scripts/lib/aipe_vnext_m2/critic"
        cls.text = "\n".join(path.read_text(encoding="utf-8") for path in cls.critic_root.glob("*.py"))
        cls.policy = (cls.skill / "policies/m2/r4-holistic-product-critic-policy-v1.yaml").read_text(encoding="utf-8")

    def test_critic_package_does_not_import_m1_expected_composition(self):
        self.assertNotIn("aipe_vnext_m1", self.text)
        self.assertNotIn("ExpectedActionSet", self.text)
        self.assertNotIn("ExpectedBinding", self.text)

    def test_no_reviser_implementation(self):
        self.assertFalse((self.critic_root / "reviser.py").exists())
        self.assertIn("PRODUCT_REVISER", self.policy)

    def test_no_r5_human_projection(self):
        self.assertFalse((self.critic_root / "human_projection.py").exists())
        self.assertIn("R5_HUMAN_REVIEW_PROJECTION", self.policy)

    def test_no_r6_prototype(self):
        self.assertFalse((self.critic_root / "prototype.py").exists())
        self.assertIn("R6_PROTOTYPE", self.policy)

    def test_no_numeric_quality_score(self):
        self.assertNotIn('"quality_score"', self.text)
        self.assertNotRegex(self.text, r"(?m)^[ \t]*quality_score\s*=")
        self.assertIn("NUMERIC_PRODUCT_SCORE", self.policy)

    def test_formal_gate_topology_unchanged(self):
        graph = (self.skill / "scripts/lib/aipe_vnext_m2/kernel/graph.py").read_text(encoding="utf-8")
        self.assertIn('HISTORICAL_R0_GATES', graph)

    def test_codex_structured_output_uses_supported_schema_subset(self):
        adapter = (self.skill / "tools/m2_shadow/codex_cli_critic_adapter.py").read_text(encoding="utf-8")
        self.assertNotIn('"uniqueItems"', adapter)


if __name__ == "__main__":
    unittest.main()
