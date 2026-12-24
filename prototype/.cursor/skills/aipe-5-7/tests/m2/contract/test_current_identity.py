from pathlib import Path
import sys
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
CURRENT_ROOT = Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")
CANARY_ROOT = Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试")
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.compatibility.m1_read import CurrentIdentityObserver  # noqa: E402


class CurrentIdentityObserverContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.observation = CurrentIdentityObserver(CURRENT_ROOT, CANARY_ROOT).observe()

    def test_exactly_one_current_observation_is_resolved(self) -> None:
        self.assertEqual(self.observation.resolved_current_count, 1)
        self.assertEqual(self.observation.authority_source, "CURRENT_SKILL_ROOT")
        self.assertEqual(
            self.observation.canary_runtime_registry_identity["identity_role"],
            "DERIVED_MIRROR",
        )

    def test_installed_tree_graph_policy_and_runtime_are_observable(self) -> None:
        self.assertEqual(self.observation.tree_identity.file_count, 418)
        self.assertEqual(self.observation.graph_identity["id"], "AIPE_QUICK_CONVERGENCE_GRAPH_V1")
        self.assertEqual(self.observation.graph_identity["observed_node_count"], 180)
        self.assertEqual(self.observation.policy_identity["observed_binding_count"], 180)
        self.assertEqual(self.observation.runtime_observation["status"], "SUSPENDED")
        self.assertEqual(self.observation.gate_observation["suspended_gate_ref"], "HG-Q2")

    def test_175_180_drift_is_detected_and_not_rewritten(self) -> None:
        drift = next(item for item in self.observation.known_drift if item.classification == "METADATA_DRIFT")
        self.assertEqual(drift.declared_value, 175)
        self.assertEqual(drift.observed_value, {"graph_nodes": 180, "binding_count": 180})
        self.assertFalse(drift.repaired)
        self.assertIn("manifest", drift.declared_evidence_source)

    def test_installed_vs_canary_identity_drift_is_preserved(self) -> None:
        drift = next(
            item for item in self.observation.known_drift
            if item.classification == "CURRENT_IDENTITY_DRIFT"
        )
        self.assertEqual(drift.declared_value, "0.1.0-candidate.24")
        self.assertNotEqual(drift.declared_value, drift.observed_value)
        self.assertFalse(drift.repaired)


if __name__ == "__main__":
    unittest.main()

