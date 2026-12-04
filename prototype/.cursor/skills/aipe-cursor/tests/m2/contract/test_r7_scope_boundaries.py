from __future__ import annotations

import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]


class R7ScopeBoundaryTests(unittest.TestCase):
    def test_one_shared_packet_contract_serves_q1_and_q2(self):
        contracts = list((ROOT / "contracts/schemas").glob("*GATE_REVIEW_PACKET*.yaml"))
        self.assertEqual(["AIPE_M2_GATE_REVIEW_PACKET_V1.yaml"], [path.name for path in contracts])
        schema = yaml.safe_load(contracts[0].read_text(encoding="utf-8"))
        self.assertEqual(["HG-Q1", "HG-Q2"], schema["properties"]["gate_id"]["enum"])

    def test_formal_gate_topology_remains_exactly_five(self):
        policy = yaml.safe_load((ROOT / "policies/m2/r7-q1-q2-consumer-cutover-policy-v1.yaml").read_text(encoding="utf-8"))
        self.assertEqual(["HG-Q1", "HG-Q2", "HG-Q3", "HG-D1", "HG-D2"], policy["formal_gate_topology"])

    def test_r8_r9_and_formal_activation_are_prohibited(self):
        policy = yaml.safe_load((ROOT / "policies/m2/r7-q1-q2-consumer-cutover-policy-v1.yaml").read_text(encoding="utf-8"))
        prohibited = set(policy["prohibited_effects"])
        self.assertTrue({"FORMAL_GATE_ACTIVATION", "R8_Q3_IMPLEMENTATION", "R9_NORMAL_IMPLEMENTATION"} <= prohibited)

    def test_consumer_has_no_m1_expected_composition_dependency(self):
        source = (ROOT / "scripts/lib/aipe_vnext_m2/gates/consumer.py").read_text(encoding="utf-8").lower()
        for forbidden in ("expected_page", "expected_action", "placement", "carrier", "aipe_vnext_m1"):
            self.assertNotIn(forbidden, source)

    def test_q3_is_not_an_r7_packet_gate(self):
        schema = yaml.safe_load((ROOT / "contracts/schemas/AIPE_M2_GATE_REVIEW_PACKET_V1.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("HG-Q3", schema["properties"]["gate_id"]["enum"])

    def test_runtime_trust_domain_profile_is_exact_and_non_activating(self):
        profile = yaml.safe_load(
            (ROOT / "policies/m2/r7-runtime-trust-domain-profile-v1.yaml").read_text(encoding="utf-8")
        )
        self.assertEqual(
            {
                "SHADOW": "SHADOW_RUNTIME",
                "SHADOW_REPLAY": "SHADOW_RUNTIME",
                "SYNTHETIC_SHADOW": "TEST_RUNTIME",
            },
            profile["mode_trust_matrix"],
        )
        self.assertFalse(profile["shadow_runtime_source"]["caller_selectable_records"])
        self.assertFalse(profile["shadow_runtime_source"]["caller_selectable_root_or_resolver"])
        self.assertEqual("SYNTHETIC_SHADOW", profile["test_runtime_scope"]["mode"])
        self.assertFalse(profile["test_runtime_scope"]["formal_authority"])
        self.assertTrue(
            {
                "FORMAL_GATE_ACTIVATION",
                "R7_B_IMPLEMENTATION",
                "R8_Q3_IMPLEMENTATION",
                "R9_NORMAL_IMPLEMENTATION",
            }
            <= set(profile["prohibited"])
        )


if __name__ == "__main__":
    unittest.main()
