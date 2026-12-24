from copy import deepcopy
from pathlib import Path
import sys
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.graph import (  # noqa: E402
    HISTORICAL_R0_GATES,
    load_and_validate_graph,
    validate_graph_data,
)


class GraphTopologyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_and_validate_graph(SKILL_ROOT / "graphs/AIPE_M2_CONVERGENCE_GRAPH_V1.yaml")

    def test_graph_is_non_active_responsibility_skeleton(self) -> None:
        self.assertEqual(self.graph["activation_state"], "NOT_ACTIVE")
        self.assertEqual(self.graph["execution_logic"], "NOT_IMPLEMENTED")
        self.assertTrue(all(node["executable"] is False for node in self.graph["node_families"]))

    def test_historical_r0_retains_five_formal_gates(self) -> None:
        self.assertEqual(self.graph["formal_gates"], list(HISTORICAL_R0_GATES))
        self.assertEqual(len(self.graph["formal_gates"]), 5)
        self.assertEqual(self.graph["new_formal_gate_count"], 0)

    def test_extra_formal_gate_fails(self) -> None:
        invalid = deepcopy(self.graph)
        invalid["formal_gates"].append("HG-M2-SHADOW")
        with self.assertRaises(ValueError):
            validate_graph_data(invalid)


if __name__ == "__main__":
    unittest.main()

