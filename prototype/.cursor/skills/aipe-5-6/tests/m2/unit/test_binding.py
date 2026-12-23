import json
from pathlib import Path
import sys
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE_ROOT = SKILL_ROOT.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.binding import (  # noqa: E402
    BindingValue,
    BindingValidationError,
    ShadowActivationForbidden,
    ShadowExecutionBinding,
    ValueState,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy  # noqa: E402
from aipe_vnext_m2.packaging.identity import executable_tree_identity  # noqa: E402


class ShadowExecutionBindingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = PathWritePolicy.create(
            [WORKSPACE_ROOT],
            [
                Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
                Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
            ],
        )
        self.binding = ShadowExecutionBinding(
            binding_id="m2-r0-shadow-binding-001",
            skill_package_identity=BindingValue(ValueState.BOUND, "M2_R0_FOUNDATION_DEV"),
            skill_tree_hash=BindingValue(ValueState.BOUND, "abc123", "development-copy"),
            graph_identity=BindingValue(ValueState.BOUND, "AIPE_M2_CONVERGENCE_GRAPH_V1"),
            policy_identity=BindingValue(ValueState.BOUND, "AIPE_M2_R0_SHADOW_WRITE_POLICY_V1"),
            runtime_execution_identity=BindingValue(ValueState.NOT_AVAILABLE),
            product_candidate_identity=BindingValue(ValueState.NOT_APPLICABLE),
            gate_candidate_ref=BindingValue(ValueState.UNBOUND),
            shadow_root=str(WORKSPACE_ROOT / "shadow"),
            current_observation_digest="current-observation-digest",
        )

    def test_shadow_binding_is_valid_and_explicitly_non_authoritative(self) -> None:
        self.binding.validate(self.policy, current_skill_tree_hash="abc123")
        serialized = self.binding.to_dict()
        self.assertEqual(serialized["mode"], "SHADOW")
        self.assertEqual(serialized["authority_level"], "NON_AUTHORITATIVE")
        self.assertEqual(serialized["activation_state"], "NOT_ACTIVE")
        self.assertNotEqual(
            serialized["runtime_execution_identity"]["state"],
            serialized["product_candidate_identity"]["state"],
        )

    def test_unbound_product_candidate_is_valid(self) -> None:
        binding = ShadowExecutionBinding(
            **{
                **self.binding.__dict__,
                "product_candidate_identity": BindingValue(
                    ValueState.UNBOUND,
                    evidence_source="NO_VALID_CURRENT_SHADOW_CANDIDATE_AFTER_R1_CONTRACT_HARDENING",
                ),
            }
        )
        binding.validate(self.policy, current_skill_tree_hash="abc123")

    def test_stale_skill_tree_hash_fails_closed(self) -> None:
        with self.assertRaisesRegex(BindingValidationError, "stale"):
            self.binding.validate(self.policy, current_skill_tree_hash="current-hash")

    def test_bound_candidate_requires_closure_validating_resolver(self) -> None:
        binding = ShadowExecutionBinding(
            **{
                **self.binding.__dict__,
                "product_candidate_identity": BindingValue(ValueState.BOUND, "CANDIDATE_TEST@1"),
            }
        )
        with self.assertRaisesRegex(BindingValidationError, "closure-validating resolver"):
            binding.validate(self.policy, current_skill_tree_hash="abc123")

    def test_current_r3_shadow_binding_is_valid_but_non_active(self) -> None:
        binding = json.loads(
            (WORKSPACE_ROOT / "shadow/binding/shadow-binding.json").read_text(encoding="utf-8")
        )
        product_identity = binding["product_candidate_identity"]
        self.assertEqual(product_identity["state"], "BOUND")
        self.assertTrue(
            product_identity["value"].startswith("R3_AUTHORITY_VIEW_INTEGRATION_")
        )
        self.assertNotEqual(product_identity["value"], "R1_SAMPLE_CANDIDATE@2")
        self.assertEqual(binding["authority_level"], "NON_AUTHORITATIVE")
        self.assertEqual(binding["activation_state"], "NOT_ACTIVE")
        self.assertEqual(
            binding["skill_tree_hash"]["value"], executable_tree_identity(SKILL_ROOT).tree_hash
        )
        self.assertEqual(binding["lifecycle"], "DRAFT")

        historical_root = (
            WORKSPACE_ROOT / "shadow/candidates/R1_SAMPLE_CANDIDATE/versions/00000002"
        )
        self.assertFalse(historical_root.exists(), "R3 must not revive the historical R1 sample Candidate")

    def test_shadow_activation_fails_closed(self) -> None:
        with self.assertRaises(ShadowActivationForbidden):
            self.binding.request_activation()

    def test_shadow_cannot_write_current_pointer(self) -> None:
        with self.assertRaises(ShadowActivationForbidden):
            self.binding.write_current_pointer(Path("CURRENT"))


if __name__ == "__main__":
    unittest.main()
