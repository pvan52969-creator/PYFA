from __future__ import annotations

import importlib
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

from aipe_vnext_m2.compatibility.m1_guardrail import M1HardGovernanceAdapter
from aipe_vnext_m2.convergence.mode import (
    ConvergenceMode,
    ConvergenceModeRejected,
    dispatch_convergence,
    issue_convergence_context,
)
from aipe_vnext_m2.kernel.graph import FORMAL_GATES
from aipe_vnext_m2.retirement import (
    LegacyProductCompositionRetired,
    request_legacy_product_composition,
    retirement_status,
)


ROOT = Path(__file__).resolve().parents[2]
RETIRED_MODULES = (
    "aipe_vnext_m1.profiles.quick.aggregation",
    "aipe_vnext_m1.profiles.quick.product_model",
    "aipe_vnext_m1.regression.e2e",
)
RETIRED_PUBLIC_SYMBOLS = (
    "FullPrototypeAggregator",
    "ProductFunctionalModelValidator",
    "RepresentativePageSelector",
    "ProductPrototypeReconciler",
    "ProductCompletenessGate",
    "QuickM1E2ESimulator",
)


class RetirementBoundaryTests(unittest.TestCase):
    def test_supported_legacy_invocation_fails_closed(self):
        with self.assertRaisesRegex(LegacyProductCompositionRetired, "M1_PRODUCT_COMPOSITION_RETIRED"):
            request_legacy_product_composition("N1")

    def test_retired_modules_are_not_runtime_discoverable(self):
        for name in RETIRED_MODULES:
            with self.subTest(name=name):
                try:
                    spec = importlib.util.find_spec(name)
                except ModuleNotFoundError:
                    spec = None
                self.assertIsNone(spec)

    def test_retired_symbols_are_not_public(self):
        quick = importlib.import_module("aipe_vnext_m1.profiles.quick")
        regression = importlib.import_module("aipe_vnext_m1.regression")
        for symbol in RETIRED_PUBLIC_SYMBOLS:
            with self.subTest(symbol=symbol):
                self.assertFalse(hasattr(quick, symbol))
                self.assertFalse(hasattr(regression, symbol))

    def test_active_m2_imports_do_not_load_retired_modules(self):
        for name in (
            "aipe_vnext_m2.synthesis.runner",
            "aipe_vnext_m2.normal.service",
            "aipe_vnext_m2.gates.consumer",
            "aipe_vnext_m2.gates.transition",
            "aipe_vnext_m2.completion.runner",
            "aipe_vnext_m2.completion.q3",
            "aipe_vnext_m2.completion.canonicalization",
            "aipe_vnext_m2.compatibility.m1_guardrail",
            "aipe_vnext_m1.delivery.gates",
        ):
            importlib.import_module(name)
        self.assertFalse(set(RETIRED_MODULES) & set(sys.modules))

    def test_invalid_m2_context_cannot_fall_back(self):
        with self.assertRaises(ConvergenceModeRejected):
            issue_convergence_context(
                context_id="invalid", mode="M1", assurance_profile="R10",
                active_execution_binding_hash="a" * 64,
            )
        self.assertFalse(set(RETIRED_MODULES) & set(sys.modules))

    def test_flags_environment_and_config_cannot_reactivate(self):
        values = {
            "ENABLE_M1": "1",
            "USE_LEGACY_COMPOSITION": "true",
            "FALLBACK_TO_EXPECTED_PRODUCT": "yes",
            "CONVERGENCE_MODE": "LEGACY",
        }
        with mock.patch.dict(os.environ, values, clear=False):
            self.assertEqual(retirement_status()["status"], "SHADOW_RETIRED_IN_R10_TREE")
            with self.assertRaises(LegacyProductCompositionRetired):
                request_legacy_product_composition("ENV_NEGATIVE")
        policy = yaml.safe_load((ROOT / "policies/m2/r10-m1-retirement-policy-v1.yaml").read_text(encoding="utf-8"))
        self.assertEqual(policy["legacy_product_composition"]["config_reactivation"], "FORBIDDEN")

    def test_legacy_cli_route_is_unavailable(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/aipe_vnext.py"), "legacy-compose"],
            text=True, capture_output=True, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid choice", result.stderr)


class M2PreservationTests(unittest.TestCase):
    def test_modes_default_and_gate_topology(self):
        self.assertEqual([item.value for item in ConvergenceMode], ["QUICK", "NORMAL"])
        self.assertEqual(tuple(FORMAL_GATES), ("HG-Q1", "HG-Q2", "HG-Q3", "HG-Q4", "HG-D1", "HG-D2"))
        policy = yaml.safe_load((ROOT / "policies/m2/r10-m1-retirement-policy-v1.yaml").read_text(encoding="utf-8"))
        self.assertEqual(policy["default_convergence_mode"], "QUICK")
        self.assertEqual(policy["active_product_candidate_model"], "AIPE_PRODUCT_CANDIDATE_V1")
        self.assertEqual(policy["active_canonical_baseline"], "AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1")

    def test_quick_and_normal_ownership_still_dispatch(self):
        binding = "b" * 64
        quick = issue_convergence_context(context_id="q", mode="QUICK", assurance_profile="R10",
                                          active_execution_binding_hash=binding)
        normal = issue_convergence_context(context_id="n", mode="NORMAL", assurance_profile="R10",
                                           active_execution_binding_hash=binding)
        self.assertEqual(dispatch_convergence(quick, quick=lambda: "AGENT_LED", normal=lambda: "BAD"), "AGENT_LED")
        self.assertEqual(dispatch_convergence(normal, quick=lambda: "BAD", normal=lambda: "HUMAN_LED"), "HUMAN_LED")

    def test_c21_c22_c23_c30_guardrails_remain_and_cannot_generate_product(self):
        adapter = M1HardGovernanceAdapter()
        self.assertTrue(all(hasattr(adapter, name) for name in (
            "c21_execution_authority", "c22_scope_and_trigger", "c23_allowed", "c30_role_reference_collection"
        )))
        for name in ("expected_page_set", "product_composer", "placement_generator", "human_wording"):
            with self.subTest(name=name), self.assertRaises(AttributeError):
                getattr(adapter, name)

    def test_c31_projection_boundary_remains_importable(self):
        module = importlib.import_module("aipe_vnext_m2.projection.runner")
        self.assertTrue(hasattr(module, "HumanReviewProjectionRunner"))
        self.assertEqual(retirement_status()["authority_level"], "GOVERNANCE_EVIDENCE_ONLY")


if __name__ == "__main__":
    unittest.main()
