from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.boundaries import scan_import_boundaries
from aipe_vnext_m2.kernel.binding import BindingValue, ShadowExecutionBinding, ValueState
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product.errors import CandidateError, WRITE_BOUNDARY_VIOLATION
from aipe_vnext_m2.product.store import CandidateRepository


class ProductBoundaryContractTest(unittest.TestCase):
    def test_r0_and_r1_import_boundaries(self) -> None:
        self.assertEqual(scan_import_boundaries(SKILL_ROOT), [])

    def test_product_has_no_generator_critic_prototype_or_guardrail_registry_import(self) -> None:
        forbidden = ("synthesis", "critic", "prototype", "guardrail_registry", "quick", "normal")
        product = SKILL_ROOT / "scripts/lib/aipe_vnext_m2/product"
        for path in product.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            imports = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imports.append(node.module or "")
            self.assertFalse(any(marker in imported.lower() for imported in imports for marker in forbidden), path.name)

    def test_shadow_candidate_binding_remains_non_active(self) -> None:
        with tempfile_context() as root:
            policy = PathWritePolicy.create([root], [root.parent / "protected"])
            binding = ShadowExecutionBinding(
                binding_id="M2_R1_SHADOW_BINDING",
                skill_package_identity=BindingValue(ValueState.BOUND, "M2_R1_CANDIDATE_DEV"),
                skill_tree_hash=BindingValue(ValueState.BOUND, "fixture"),
                graph_identity=BindingValue(ValueState.BOUND, "AIPE_M2_CONVERGENCE_GRAPH_V1"),
                policy_identity=BindingValue(ValueState.BOUND, "R0_PROTECTED_PATH_GUARD"),
                runtime_execution_identity=BindingValue(ValueState.NOT_AVAILABLE),
                product_candidate_identity=BindingValue(ValueState.UNBOUND),
                gate_candidate_ref=BindingValue(ValueState.UNBOUND),
                shadow_root=str(root),
                current_observation_digest="fixture",
                assurance_profile="R1_CANDIDATE",
            )
            binding.validate(policy, current_skill_tree_hash="fixture")
            self.assertEqual(binding.activation_state, "NOT_ACTIVE")

    def test_repository_cannot_target_current_canary_or_r0(self) -> None:
        workspace = SKILL_ROOT.parent
        protected = [
            Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
            Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
            Path("/Users/zhangfan/Documents/AIPE/vnext-m2/implementation/M2-R0-FOUNDATION-v0.1"),
        ]
        policy = PathWritePolicy.create([workspace], protected)
        for target in protected:
            with self.subTest(target=target):
                with self.assertRaisesRegex(CandidateError, WRITE_BOUNDARY_VIOLATION):
                    CandidateRepository(target, policy)


class tempfile_context:
    def __enter__(self) -> Path:
        import tempfile
        self._temporary = tempfile.TemporaryDirectory()
        root = Path(self._temporary.name) / "shadow"
        root.mkdir()
        return root

    def __exit__(self, *_args: object) -> None:
        self._temporary.cleanup()


if __name__ == "__main__":
    unittest.main()
