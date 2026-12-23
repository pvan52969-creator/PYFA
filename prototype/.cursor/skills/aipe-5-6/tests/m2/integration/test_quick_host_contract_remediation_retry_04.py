from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from tests.m2.presentation_fixture import presentation_support

from aipe_vnext_m2 import start_quick_product
from aipe_vnext_m2.governance.runtime_activation import (
    _activate_prepared_production_quick_binding,
    _prepare_production_quick_binding,
)
from aipe_vnext_m2.production.host_contract import (
    HOST_CONTRACT_VERSION,
    HOST_REQUEST_SCHEMA,
    HostOutputContractError,
    ProductionHostEdge,
    build_host_request,
    dispatch_host_response,
    normalize_host_delta_v1,
)
from aipe_vnext_m2.production.quick import (
    ProductionQuickRejected,
    probe_host_contract_readiness,
)


SKILL_ROOT = Path(__file__).resolve().parents[3]
CAPTURE = SKILL_ROOT / "tests/fixtures/real-host-captured-response-stage-b.json"


def proposal(**updates):
    value = {
        "rationale_summary": "Versioned non-authoritative Host proposal.",
        "trace_refs": [{"ref_id": "RETRY04::HOST", "ref_type": "AGENT_OUTPUT"}],
        "additions": [], "modifications": [], "removals": [],
        "assumption_dependencies": [], "capability_dependencies": [],
        "affected_entities": [],
    }
    value.update(updates)
    return value


def response(payload=None, version=HOST_CONTRACT_VERSION):
    return {"contract_version": version, "proposal": payload or proposal()}


class RecordingHost:
    assess_support = staticmethod(presentation_support)
    def __init__(self, result=None):
        self.result = result if result is not None else response()
        self.requests = []

    def __call__(self, request):
        self.requests.append(deepcopy(dict(request)))
        return deepcopy(self.result)


class QuickHostContractRetry04Tests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="m2-retry-04-host-contract-")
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
            skill_root=SKILL_ROOT, qualification_hash="4" * 64
        )
        _activate_prepared_production_quick_binding(binding.binding_id)

    def tearDown(self):
        for name, value in self.previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temporary.cleanup()

    def start(self, host, suffix):
        return start_quick_product(
            goal={"summary": f"Retry 04 {suffix}", "scope": {"included": ["Host contract"]}},
            workspace_root=self.root / suffix,
            synthesis_host=host,
            run_id=f"RETRY04_{suffix.upper()}",
        )

    def assert_no_downstream_commit(self, suffix):
        workspace = self.root / suffix
        self.assertFalse((workspace / "agent-output/pre-q1.json").exists())
        self.assertFalse(any((workspace / "candidate-repository").rglob("receipts/*.json")))
        self.assertFalse((workspace / "formal-gate-runtime/human/gates/HG-Q1").exists())

    def test_actual_production_request_transmits_v1_and_response_schema(self):
        host = RecordingHost()
        session = self.start(host, "transmission")
        self.assertEqual(1, len(host.requests))
        request = host.requests[0]
        self.assertEqual(HOST_REQUEST_SCHEMA, request["schema_version"])
        self.assertEqual(HOST_CONTRACT_VERSION, request["expected_response_contract_version"])
        contract = request["response_contract"]
        self.assertEqual(HOST_CONTRACT_VERSION, contract["contract_version"])
        self.assertEqual(["contract_version", "proposal"], contract["response_envelope"]["required"])
        self.assertIn("entity_id", contract["operation_shapes"]["modification"]["required"])
        self.assertEqual("OPEN", session.open_gate["status"])

    def test_valid_v1_reaches_r2_candidate_commit_and_formal_hg_q1(self):
        host = RecordingHost(response(proposal()))
        session = self.start(host, "valid")
        self.assertEqual(2, session.candidate["candidate_version"])
        self.assertEqual("FORMING", session.candidate["maturity"])
        self.assertEqual([], session.candidate["decisions"])
        self.assertEqual("HG-Q1", session.review_packet["gate_id"])
        output = json.loads((self.root / "valid/agent-output/pre-q1.json").read_text())
        self.assertEqual(host.requests[0]["request_hash"], output["host_request_hash"])

    def test_missing_version_fails_before_v1_and_product_processing(self):
        host = RecordingHost({"proposal": proposal()})
        with self.assertRaisesRegex(ProductionQuickRejected, "MISSING_HOST_CONTRACT_VERSION"):
            self.start(host, "missing")
        self.assert_no_downstream_commit("missing")

    def test_exact_historical_capture_is_missing_version_in_production(self):
        captured = json.loads(CAPTURE.read_text())["proposal"]
        host = RecordingHost(captured)
        with self.assertRaisesRegex(ProductionQuickRejected, "MISSING_HOST_CONTRACT_VERSION"):
            self.start(host, "capture")
        self.assert_no_downstream_commit("capture")

    def test_historical_payload_semantics_remain_ambiguous(self):
        captured = json.loads(CAPTURE.read_text())["proposal"]
        with self.assertRaisesRegex(HostOutputContractError, "AMBIGUOUS_HOST_DELTA"):
            normalize_host_delta_v1(captured, stage="HISTORICAL_SEMANTIC_ANALYSIS")

    def test_unknown_version_is_explicit_and_never_reaches_v1_parser(self):
        reached = []

        def v1_parser(_payload, *, stage):
            reached.append(stage)
            return {}

        with self.assertRaisesRegex(HostOutputContractError, "UNSUPPORTED_HOST_CONTRACT_VERSION"):
            dispatch_host_response(
                response(version="AIPE_M2_HOST_PRODUCT_DELTA_V999"),
                expected_contract_version=HOST_CONTRACT_VERSION,
                stage="PRE_Q1",
                dispatcher={HOST_CONTRACT_VERSION: v1_parser},
            )
        self.assertEqual([], reached)

    def test_known_but_unexpected_version_is_explicit_mismatch(self):
        reached = []

        def other_parser(_payload, *, stage):
            reached.append(stage)
            return {}

        with self.assertRaisesRegex(HostOutputContractError, "HOST_CONTRACT_VERSION_MISMATCH"):
            dispatch_host_response(
                response(version="AIPE_M2_HOST_PRODUCT_DELTA_V2"),
                expected_contract_version=HOST_CONTRACT_VERSION,
                stage="PRE_Q1",
                dispatcher={
                    HOST_CONTRACT_VERSION: normalize_host_delta_v1,
                    "AIPE_M2_HOST_PRODUCT_DELTA_V2": other_parser,
                },
            )
        self.assertEqual([], reached)

    def test_versioned_ambiguous_payload_reaches_v1_then_fails_closed(self):
        host = RecordingHost(response(proposal(additions=["natural-language product intent"])))
        with self.assertRaisesRegex(ProductionQuickRejected, "AMBIGUOUS_HOST_DELTA"):
            self.start(host, "ambiguous")
        self.assert_no_downstream_commit("ambiguous")

    def test_versioned_malformed_v1_is_not_classified_as_unsupported(self):
        host = RecordingHost(response(proposal(modifications=[{"collection": "capabilities"}])))
        with self.assertRaisesRegex(ProductionQuickRejected, "INVALID_HOST_DELTA") as caught:
            self.start(host, "malformed")
        self.assertNotIn("UNSUPPORTED_HOST_CONTRACT_VERSION", str(caught.exception))
        self.assert_no_downstream_commit("malformed")

    def test_legacy_two_argument_adapter_is_never_a_production_fallback(self):
        calls = []

        def legacy(_goal, _candidate):
            calls.append(True)
            return proposal()

        with self.assertRaisesRegex(
            ProductionQuickRejected, "LEGACY_UNVERSIONED_PRODUCTION_HOST_UNSUPPORTED"
        ):
            self.start(legacy, "legacy")
        self.assertEqual([], calls)
        self.assert_no_downstream_commit("legacy")

    def test_host_contract_readiness_executes_actual_public_edge(self):
        result = probe_host_contract_readiness()
        self.assertEqual("PASS", result["status"])
        self.assertTrue(result["actual_production_request_carries_contract"])
        self.assertTrue(result["actual_host_adapter_received_contract"])
        self.assertTrue(result["version_dispatch_reachable"])
        self.assertEqual("OPEN", result["formal_hg_q1_status"])
        self.assertEqual(0, result["external_host_calls"])

    def test_readiness_fails_when_request_contract_edge_is_missing(self):
        def broken_builder(*, goal, candidate, stage):
            return {
                "schema_version": HOST_REQUEST_SCHEMA, "goal": dict(goal),
                "candidate": dict(candidate), "stage": stage,
                "expected_response_contract_version": HOST_CONTRACT_VERSION,
                "response_contract": {}, "request_hash": "broken",
            }

        result = probe_host_contract_readiness(
            host_edge=ProductionHostEdge(request_builder=broken_builder)
        )
        self.assertEqual("FAIL", result["status"])
        self.assertIn("HOST_REQUEST_CONTRACT_EDGE_MISSING", result["reason"])

    def test_readiness_fails_when_response_version_is_optional(self):
        result = probe_host_contract_readiness(
            host_edge=ProductionHostEdge(response_version_required=False)
        )
        self.assertEqual("FAIL", result["status"])
        self.assertIn("VERSION_ENFORCEMENT_UNAVAILABLE", result["reason"])

    def test_readiness_fails_when_dispatcher_is_missing(self):
        result = probe_host_contract_readiness(
            host_edge=ProductionHostEdge(response_dispatcher=None)
        )
        self.assertEqual("FAIL", result["status"])
        self.assertIn("VERSION_DISPATCH_UNAVAILABLE", result["reason"])

    def test_readiness_fails_when_v1_pipeline_is_broken(self):
        def broken_dispatcher(*_args, **_kwargs):
            raise HostOutputContractError("V1_CANONICAL_PIPELINE_UNAVAILABLE", "broken probe")

        result = probe_host_contract_readiness(
            host_edge=ProductionHostEdge(response_dispatcher=broken_dispatcher)
        )
        self.assertEqual("FAIL", result["status"])
        self.assertIn("V1_CANONICAL_PIPELINE_UNAVAILABLE", result["reason"])

    def test_build_host_request_is_deterministic_and_host_visible(self):
        goal = {"summary": "x", "scope": {"included": ["y"]}}
        candidate = {"candidate_id": "C", "candidate_version": 1}
        first = build_host_request(goal=goal, candidate=candidate, stage="PRE_Q1")
        second = build_host_request(goal=goal, candidate=candidate, stage="PRE_Q1")
        self.assertEqual(first, second)
        self.assertIn(HOST_CONTRACT_VERSION, json.dumps(first, ensure_ascii=False))

    def test_full_q1_to_q3_lifecycle_uses_versioned_edge_at_every_host_stage(self):
        host = RecordingHost()
        session = self.start(host, "lifecycle")
        q1 = session.issue_canonical_test_human_evidence(
            gate_id="HG-Q1", response_id="RETRY04_Q1", responder="TEST_HUMAN_DECISION_EVIDENCE"
        )
        session.apply_human_decision(q1)
        session.continue_product(host)
        q2 = session.issue_canonical_test_human_evidence(
            gate_id="HG-Q2", response_id="RETRY04_Q2", responder="TEST_HUMAN_DECISION_EVIDENCE"
        )
        session.apply_human_decision(q2)
        q3_open = session.continue_product(host)
        self.assertEqual("FULL_PRODUCT_CANDIDATE", q3_open["candidate"]["maturity"])
        q3 = session.issue_canonical_test_human_evidence(
            gate_id="HG-Q3", response_id="RETRY04_Q3", responder="TEST_HUMAN_DECISION_EVIDENCE"
        )
        result = session.apply_human_decision(q3)
        self.assertEqual("PROTOTYPE_DESIGN_AUTHORIZED", result["status"])
        self.assertEqual(["PRE_Q1", "POST_Q1_DIRECTION", "PRODUCT_COMPLETION"], [
            request["stage"] for request in host.requests
        ])
        self.assertTrue(all(
            request["response_contract"]["contract_version"] == HOST_CONTRACT_VERSION
            for request in host.requests
        ))


if __name__ == "__main__":
    unittest.main()
