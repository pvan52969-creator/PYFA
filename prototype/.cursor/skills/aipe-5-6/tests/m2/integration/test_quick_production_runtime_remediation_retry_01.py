from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest
from tests.m2.presentation_fixture import presentation_host
import inspect

from aipe_vnext_m2 import start_quick_product
from aipe_vnext_m2.gates.formal import FormalGateRejected
from aipe_vnext_m2.governance.runtime_activation import (
    _activate_prepared_production_quick_binding,
    _prepare_production_quick_binding,
    _rollback_active_production_quick_binding,
    resolve_active_production_quick_binding,
    validate_production_quick_binding,
)
from aipe_vnext_m2.production.quick import ProductionQuickRejected
from aipe_vnext_m2.production.host_contract import HOST_CONTRACT_VERSION
from aipe_vnext_m2.kernel.graph import FORMAL_GATES
from aipe_vnext_m2.product.contracts import CandidateMaturity


SKILL_ROOT = Path(__file__).resolve().parents[3]


class QuickProductionRemediationRetry01Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="m2-remediation-retry-01-")
        self.root = Path(self.temporary.name)
        self.state = self.root / "registry"
        self.previous = {
            name: os.environ.get(name)
            for name in (
                "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE",
                "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT",
                "AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE",
            )
        }
        os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE"] = "1"
        os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT"] = str(self.state)
        os.environ["AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE"] = "1"
        binding = _prepare_production_quick_binding(
            skill_root=SKILL_ROOT, qualification_hash="a" * 64
        )
        _activate_prepared_production_quick_binding(binding.binding_id)

    def tearDown(self) -> None:
        for name, value in self.previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temporary.cleanup()

    @staticmethod
    @presentation_host
    def host(_request):
        return {
            "contract_version": HOST_CONTRACT_VERSION,
            "proposal": {
                "rationale_summary": "Controlled Agent Host produced trace-bound pre-Q1 synthesis.",
                "trace_refs": [{"ref_id": "HOST::CONTROLLED", "ref_type": "AGENT_OUTPUT"}],
            },
        }

    def start(self, name: str = "one"):
        return start_quick_product(
            goal={"summary": "创新创业管理平台", "scope": {"included": ["创业项目管理"]}},
            workspace_root=self.root / name,
            synthesis_host=self.host,
            run_id=f"REMEDIATION_{name.upper()}",
        )

    def test_goal_to_r2_to_canonical_formal_hg_q1_open(self) -> None:
        session = self.start()
        self.assertEqual("FORMING", session.candidate["maturity"])
        self.assertEqual("HG-Q1", session.review_packet["gate_id"])
        self.assertEqual("PRODUCTION", session.review_packet["mode"])
        self.assertEqual("READY_FOR_REVIEW", session.review_packet["readiness"])
        self.assertEqual("OPEN", session.open_gate["status"])
        self.assertEqual("AIPE_HUMAN_GATE_V1", session.open_gate["schema_version"])
        self.assertEqual("PRODUCTION_RUNTIME", session.runtime_binding["trust_domain"])

    def test_empty_host_output_cannot_open_q1(self) -> None:
        with self.assertRaisesRegex(ProductionQuickRejected, "INVALID_HOST_DELTA"):
            start_quick_product(
                goal={"summary": "x", "scope": {"included": ["x"]}},
                workspace_root=self.root / "empty",
                synthesis_host=lambda _request: {
                    "contract_version": HOST_CONTRACT_VERSION, "proposal": {}
                },
                run_id="EMPTY_HOST",
            )
        self.assertFalse((self.root / "empty/formal-gate-runtime/human/gates/HG-Q1").exists())

    def test_callable_but_broken_public_entrypoint_fails_readiness(self) -> None:
        import aipe_vnext_m2
        from aipe_vnext_m2.production.quick import probe_production_readiness

        original = aipe_vnext_m2.start_quick_product
        try:
            def broken(**_values):
                raise RuntimeError("DETERMINISTICALLY_BROKEN")
            aipe_vnext_m2.start_quick_product = broken
            result = probe_production_readiness()
        finally:
            aipe_vnext_m2.start_quick_product = original
        self.assertEqual("FAIL", result["status"])

    def test_caller_human_string_and_crafted_evidence_fail_closed(self) -> None:
        session = self.start("forgery")
        before = session.candidate
        with self.assertRaisesRegex(FormalGateRejected, "UNTRUSTED"):
            session.apply_human_decision({
                "decision_authority": "HUMAN", "decision": "ACCEPT_INTENT"
            })
        self.assertEqual(before, session.candidate)
        self.assertFalse((self.root / "forgery/accepted-decisions").exists())

    def test_canonical_test_human_evidence_advances_and_replay_fails(self) -> None:
        session = self.start("valid")
        evidence = session.issue_canonical_test_human_evidence(
            gate_id="HG-Q1", response_id="decision-q1", responder="CONTROLLED_TEST_HUMAN"
        )
        result = session.apply_human_decision(evidence)
        self.assertEqual("TEST_HUMAN_EVIDENCE", evidence.trust_class)
        self.assertEqual("INTENT_ACCEPTED", result["candidate"]["maturity"])
        self.assertEqual(1, len(result["candidate"]["decisions"]))
        self.assertEqual("FORMAL_HUMAN_GATE_AUTHORITY", result["accepted_decision"]["authority_class"])
        with self.assertRaisesRegex(FormalGateRejected, "REPLAYED"):
            session.apply_human_decision(evidence)

    def test_evidence_is_cross_candidate_and_cross_gate_bound(self) -> None:
        first = self.start("candidate_a")
        evidence = first.issue_canonical_test_human_evidence(
            gate_id="HG-Q1", response_id="decision-a", responder="CONTROLLED_TEST_HUMAN"
        )
        second = self.start("candidate_b")
        with self.assertRaisesRegex(FormalGateRejected, "UNTRUSTED"):
            second.apply_human_decision(evidence)
        forged = replace(evidence, gate_id="HG-Q2")
        with self.assertRaisesRegex(FormalGateRejected, "UNTRUSTED|UNISSUED|TAMPERED"):
            first.apply_human_decision(forged)

    def test_registry_activation_resolution_and_rollback(self) -> None:
        old = resolve_active_production_quick_binding()
        other = self.root / "other-skill/scripts/lib/aipe_vnext_m2/production"
        other.mkdir(parents=True)
        (other / "quick.py").write_text("OTHER = True\n", encoding="utf-8")
        proposed = _prepare_production_quick_binding(
            skill_root=self.root / "other-skill", qualification_hash="b" * 64
        )
        active = _activate_prepared_production_quick_binding(proposed.binding_id)
        self.assertEqual(proposed.binding_hash, active.binding_hash)
        restored = _rollback_active_production_quick_binding()
        self.assertEqual(old.binding_hash, restored.binding_hash)
        self.assertEqual(old.binding_hash, resolve_active_production_quick_binding().binding_hash)

    def test_wrong_and_stale_binding_fail_closed(self) -> None:
        binding = resolve_active_production_quick_binding()
        with self.assertRaisesRegex(ValueError, "UNISSUED|STALE"):
            validate_production_quick_binding(replace(binding, trust_domain="SHADOW_RUNTIME"))
        marker = SKILL_ROOT / ".binding-stale-test"
        try:
            marker.write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "STALE"):
                resolve_active_production_quick_binding()
        finally:
            marker.unlink(missing_ok=True)

    def test_production_composition_has_no_parallel_lifecycle_or_canonicalizer(self) -> None:
        import aipe_vnext_m2.production.quick as quick

        source = inspect.getsource(quick)
        for forbidden in (
            "ShadowGateTransitionRepository", "make_shadow_decision",
            "CanonicalBaselineRepository", "aipe_vnext_m1.profiles",
            "AIPE_M2_PRODUCTION_CANONICAL_BASELINE_V1",
        ):
            self.assertNotIn(forbidden, source)
        self.assertEqual(("HG-Q1", "HG-Q2", "HG-Q3", "HG-Q4", "HG-D1", "HG-D2"), tuple(FORMAL_GATES))
        self.assertEqual(
            ["FORMING", "INTENT_ACCEPTED", "DIRECTION_ACCEPTED", "FULL_PRODUCT_CANDIDATE"],
            [item.value for item in CandidateMaturity],
        )


if __name__ == "__main__":
    unittest.main()
