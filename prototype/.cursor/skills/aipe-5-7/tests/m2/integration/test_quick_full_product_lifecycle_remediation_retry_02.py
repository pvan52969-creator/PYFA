from __future__ import annotations

from dataclasses import replace
import inspect
import os
from pathlib import Path
import tempfile
import unittest
from tests.m2.presentation_fixture import presentation_host

from aipe_vnext_m2 import start_quick_product
from aipe_vnext_m2.completion import CompletionRejected, ProductCompletionRunner
from aipe_vnext_m2.gates.formal import FormalGateRejected
from aipe_vnext_m2.governance.runtime_activation import (
    _activate_prepared_production_quick_binding,
    _prepare_production_quick_binding,
)
from aipe_vnext_m2.product.contracts import create_delta
from aipe_vnext_m2.production.quick import probe_production_readiness
from aipe_vnext_m2.production.host_contract import HOST_CONTRACT_VERSION


SKILL_ROOT = Path(__file__).resolve().parents[3]


class QuickFullProductLifecycleRetry02Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="m2-remediation-retry-02-")
        self.root = Path(self.temporary.name)
        self.previous = {
            name: os.environ.get(name)
            for name in (
                "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE",
                "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT",
                "AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE",
            )
        }
        os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE"] = "1"
        os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT"] = str(self.root / "registry")
        os.environ["AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE"] = "1"
        binding = _prepare_production_quick_binding(
            skill_root=SKILL_ROOT, qualification_hash="2" * 64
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
                "rationale_summary": "Controlled Agent synthesis for full lifecycle proof.",
                "trace_refs": [{"ref_id": "RETRY02::CONTROLLED_HOST", "ref_type": "AGENT_OUTPUT"}],
            },
        }

    def start(self, suffix: str):
        return start_quick_product(
            goal={
                "summary": f"Retry 02 lifecycle {suffix}",
                "scope": {"included": ["full product lifecycle"]},
            },
            workspace_root=self.root / suffix,
            synthesis_host=self.host,
            run_id=f"RETRY02_{suffix.upper()}",
        )

    def accept(self, session, gate_id: str, suffix: str):
        evidence = session.issue_canonical_test_human_evidence(
            gate_id=gate_id,
            response_id=f"RETRY02_{suffix}_{gate_id.replace('-', '_')}",
            responder="TEST_HUMAN_DECISION_EVIDENCE",
        )
        return evidence, session.apply_human_decision(evidence)

    def through_q2(self, suffix: str):
        session = self.start(suffix)
        candidate_id = session.candidate["candidate_id"]
        run_id = session.run_id
        q1, q1_result = self.accept(session, "HG-Q1", suffix)
        q2_open = session.continue_product(self.host)
        q2, q2_result = self.accept(session, "HG-Q2", suffix)
        return session, candidate_id, run_id, q1, q1_result, q2_open, q2, q2_result

    def test_supported_q2_continuation_preserves_candidate_and_run(self) -> None:
        session, candidate_id, run_id, _, q1_result, q2_open, _, q2_result = self.through_q2("continuity")
        self.assertEqual("INTENT_ACCEPTED", q1_result["candidate"]["maturity"])
        self.assertEqual("HG-Q2", q2_open["review_packet"]["gate_id"])
        self.assertEqual("PRODUCTION", q2_open["review_packet"]["mode"])
        self.assertEqual("DIRECTION_ACCEPTED", q2_result["candidate"]["maturity"])
        self.assertEqual(candidate_id, session.candidate["candidate_id"])
        self.assertEqual(run_id, session.run_id)

    def test_formal_q2_issues_canonical_completion_authorization(self) -> None:
        session, _, _, _, _, _, _, result = self.through_q2("authorization")
        fact = result["completion_authorization"]
        self.assertEqual("COMPLETION_AUTHORIZED", fact["outcome"])
        self.assertEqual("CANONICAL_FORMAL_HG_Q2_RUNTIME", fact["issuer"])
        self.assertEqual("HG-Q2", fact["gate_id"])
        self.assertEqual(session.candidate["candidate_hash"], fact["authorized_candidate_ref"]["candidate_hash"])

    def test_caller_boolean_or_descriptor_cannot_authorize_production_completion(self) -> None:
        session, _, _, _, _, _, _, result = self.through_q2("caller_boolean")
        candidate = session.candidate
        decisions = session._accepted_decision_bindings(candidate)
        delta = create_delta({
            "delta_id": "CALLER_BOOLEAN_COMPLETION",
            "base_candidate_id": candidate["candidate_id"],
            "base_candidate_version": candidate["candidate_version"],
            "producer_identity": "CALLER",
            "scope": {"whole_product_completion": True},
            "additions": [], "modifications": [], "removals": [],
            "decision_dependencies": [
                {"ref_id": item["decision_item_id"], "ref_type": "ACCEPTED_DECISION"}
                for item in decisions
            ],
            "assumption_dependencies": [], "capability_dependencies": [],
            "authority_refs": [], "affected_entities": [candidate["candidate_id"]],
            "expected_downstream_impact": ["HG_Q3_REVIEW_EVIDENCE_STALE"],
            "trace_refs": [{"ref_id": "CALLER::BOOLEAN", "ref_type": "TRACE"}],
            "rationale_summary": "Caller must not own completion authority.",
            "maturity_transition": {
                "from": "DIRECTION_ACCEPTED", "to": "FULL_PRODUCT_CANDIDATE",
                "authorization": "FORMAL_COMPLETION_RECEIPT",
            },
        })
        runner = ProductCompletionRunner(
            session._repository,
            repository_binding=session._formal_runtime.repository_binding,
            production_binding_hash=session._runtime_binding.binding_hash,
        )
        binding = session._execution_binding(candidate, decisions, "CALLER")
        with self.assertRaisesRegex(CompletionRejected, "CANONICAL_Q2"):
            runner.complete(
                delta, {}, {}, completion_authorized=True,
                accepted_decisions=decisions, active_execution_binding=binding,
            )
        with self.assertRaisesRegex(CompletionRejected, "UNTRUSTED"):
            runner.complete(
                delta, {}, {}, completion_authorization=result["completion_authorization"],
                accepted_decisions=decisions, active_execution_binding=binding,
            )
        self.assertEqual("DIRECTION_ACCEPTED", session.candidate["maturity"])

    def test_q1_evidence_cannot_authorize_q2(self) -> None:
        session = self.start("q1_not_q2")
        q1 = session.issue_canonical_test_human_evidence(
            gate_id="HG-Q1", response_id="RETRY02_Q1_ONLY", responder="TEST_HUMAN_DECISION_EVIDENCE"
        )
        with self.assertRaisesRegex(FormalGateRejected, "UNTRUSTED|TAMPERED"):
            session.apply_human_decision(replace(q1, gate_id="HG-Q2"))
        self.assertEqual("FORMING", session.candidate["maturity"])

    def test_q2_evidence_cannot_authorize_q3(self) -> None:
        session, _, _, _, _, _, q2, _ = self.through_q2("q2_not_q3")
        session.continue_product(self.host)
        with self.assertRaisesRegex(FormalGateRejected, "UNTRUSTED|TAMPERED|REPLAYED"):
            session.apply_human_decision(replace(q2, gate_id="HG-Q3"))
        self.assertEqual(0, session.canonical_baseline_count)

    def test_full_lifecycle_reaches_q3_then_exactly_one_baseline(self) -> None:
        session, candidate_id, run_id, _, _, _, _, _ = self.through_q2("full")
        q3_open = session.continue_product(self.host)
        self.assertEqual("FULL_PRODUCT_CANDIDATE", q3_open["candidate"]["maturity"])
        self.assertEqual("HG-Q3", q3_open["review_packet"]["gate_id"])
        self.assertEqual("OPEN", q3_open["open_gate"]["status"])
        self.assertEqual(0, session.canonical_baseline_count)
        q3, result = self.accept(session, "HG-Q3", "full")
        self.assertEqual("PROTOTYPE_DESIGN_AUTHORIZED", result["status"])
        self.assertNotIn("baseline", result)
        self.assertEqual(candidate_id, result["accepted_decision"]["candidate_ref"]["candidate_id"])
        self.assertEqual(run_id, session.run_id)
        self.assertEqual(0, session.canonical_baseline_count)
        with self.assertRaisesRegex(FormalGateRejected, "REPLAYED"):
            session.apply_human_decision(q3)
        self.assertEqual(0, session.canonical_baseline_count)

    def test_completion_uses_formal_receipt_not_shadow_test_authority(self) -> None:
        session, _, _, _, _, _, _, _ = self.through_q2("no_shadow_completion")
        result = session.continue_product(self.host)
        self.assertEqual("FULL_PRODUCT_CANDIDATE", result["candidate"]["maturity"])
        version = result["candidate"]["candidate_version"]
        committed = session._repository.read(result["candidate"]["candidate_id"], version)
        self.assertEqual("FULL_PRODUCT_CANDIDATE", committed["maturity"])
        source = inspect.getsource(session._complete_and_open_q3)
        self.assertIn("FORMAL_COMPLETION_RECEIPT", source)
        self.assertNotIn("SHADOW_TEST_ONLY", source)

    def test_public_composition_exposes_no_direct_canonicalization(self) -> None:
        import aipe_vnext_m2.production.quick as quick

        source = inspect.getsource(quick)
        self.assertNotIn("CanonicalBaselineRepository", source)
        self.assertNotIn(".canonicalize(", source)

    def test_full_readiness_requires_q2_completion_and_q3(self) -> None:
        result = probe_production_readiness()
        self.assertEqual("PASS", result["status"])
        self.assertEqual("PRE_PROTOTYPE_LIFECYCLE_READY", result["reason"])
        self.assertEqual("LEVEL_2_PRE_PROTOTYPE_LIFECYCLE", result["proof_level"])
        self.assertEqual(0, result["canonical_baseline_before_q3_accept"])
        self.assertEqual(0, result["canonical_baseline_after_q3_accept"])
        self.assertEqual(0, result["external_host_calls"])


if __name__ == "__main__":
    unittest.main()
