from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from tests.m2.presentation_fixture import presentation_host

from aipe_vnext_m2 import start_quick_product
from aipe_vnext_m2.governance.runtime_activation import (
    _activate_prepared_production_quick_binding,
    _prepare_production_quick_binding,
)
from aipe_vnext_m2.product.contracts import create_delta
from aipe_vnext_m2.production.host_contract import (
    CANONICAL_DELTA_CONTRACT,
    HOST_OUTPUT_CONTRACT,
    HostOutputContractError,
    normalize_host_delta_v1 as normalize_host_output,
    production_host_output_contract,
)
from aipe_vnext_m2.production.quick import ProductionQuickRejected, probe_host_contract_readiness


SKILL_ROOT = Path(__file__).resolve().parents[3]
FIXTURE = SKILL_ROOT / "tests/fixtures/real-host-captured-response-stage-b.json"
FIXTURE_SHA256 = "7856e86a79b78e17688ac99c01817a3f0f3d20295cc0ef63f650e35e25125f5f"


def canonical_addition(identifier: str = "CAPABILITY::HOST_CONTRACT") -> dict:
    return {
        "collection": "capabilities",
        "entity": {
            "capability_id": identifier,
            "human_label": "Host contract capability",
            "aliases": [],
            "source_refs": [],
            "details": {"nested": {"preserved": True}},
        },
    }


def proposal(**updates):
    value = {
        "rationale_summary": "Contract-conforming non-authoritative proposal.",
        "trace_refs": [{"ref_id": "HOST::FIXTURE", "ref_type": "AGENT_OUTPUT"}],
        "additions": [],
        "modifications": [],
        "removals": [],
        "assumption_dependencies": [],
        "capability_dependencies": [],
        "affected_entities": [],
    }
    value.update(updates)
    return value


def response(value=None):
    return {"contract_version": HOST_OUTPUT_CONTRACT, "proposal": value or proposal()}


class QuickHostContractRetry03Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="m2-retry-03-host-contract-")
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
            skill_root=SKILL_ROOT, qualification_hash="3" * 64
        )
        _activate_prepared_production_quick_binding(binding.binding_id)

    def tearDown(self) -> None:
        for name, value in self.previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temporary.cleanup()

    def captured_proposal(self) -> dict:
        return json.loads(FIXTURE.read_text(encoding="utf-8"))["proposal"]

    def test_captured_fixture_identity_and_provenance_are_exact(self) -> None:
        self.assertEqual(FIXTURE_SHA256, hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        envelope = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual("gpt-5.6-sol", envelope["host_execution"]["model"])
        self.assertEqual("medium", envelope["host_execution"]["reasoning_effort"])

    def test_prompt_contract_is_explicit_and_versioned(self) -> None:
        contract = production_host_output_contract()
        self.assertEqual(HOST_OUTPUT_CONTRACT, contract["contract_version"])
        self.assertEqual(CANONICAL_DELTA_CONTRACT, contract["canonical_target"])
        self.assertEqual("FAIL_CLOSED", contract["ambiguity_policy"])
        self.assertIn("entity_id", contract["operation_shapes"]["modification"]["required"])

    def test_exact_captured_response_fails_at_first_addition_with_precise_error(self) -> None:
        with self.assertRaisesRegex(
            HostOutputContractError,
            r"AMBIGUOUS_HOST_DELTA:additions\[0\].*collection,entity",
        ):
            normalize_host_output(self.captured_proposal(), stage="PRE_Q1")

    def test_exact_captured_response_is_replayed_through_production_boundary(self) -> None:
        workspace = self.root / "captured-production-replay"
        with self.assertRaisesRegex(ProductionQuickRejected, "MISSING_HOST_CONTRACT_VERSION"):
            start_quick_product(
                goal={"summary": "Captured replay", "scope": {"included": ["contract"]}},
                workspace_root=workspace,
                synthesis_host=lambda _request: self.captured_proposal(),
                run_id="RETRY03_CAPTURED_REPLAY",
            )
        self.assertFalse((workspace / "agent-output/pre-q1.json").exists())
        self.assertFalse(any((workspace / "candidate-repository").rglob("receipts/*.json")))

    def test_normalization_is_deterministic_and_traceable(self) -> None:
        value = proposal(additions=[canonical_addition()])
        first = normalize_host_output(value, stage="PRE_Q1")
        second = normalize_host_output(deepcopy(value), stage="PRE_Q1")
        self.assertEqual(first, second)
        self.assertEqual("additions[0]", first["traceability"][0]["raw_entry_path"])
        self.assertEqual("CANONICALLY_NORMALIZED", first["traceability"][0]["disposition"])

    def test_single_multiple_and_nested_additions_preserve_exact_content(self) -> None:
        additions = [canonical_addition(), canonical_addition("CAPABILITY::SECOND")]
        result = normalize_host_output(proposal(additions=additions), stage="PRE_Q1")
        self.assertEqual(additions, result["canonical_delta_fields"]["additions"])
        self.assertTrue(result["canonical_delta_fields"]["additions"][0]["entity"]["details"]["nested"]["preserved"])

    def test_missing_empty_wrong_and_ambiguous_additions_fail_closed(self) -> None:
        cases = [
            ({"additions": [{}]}, "missing fields"),
            ({"additions": [3]}, "must be an object"),
            ({"additions": ["natural language"]}, "AMBIGUOUS_HOST_DELTA"),
        ]
        for updates, message in cases:
            with self.subTest(updates=updates):
                with self.assertRaisesRegex(HostOutputContractError, message):
                    normalize_host_output(proposal(**updates), stage="PRE_Q1")

    def test_unknown_addition_field_is_never_silently_dropped(self) -> None:
        entry = canonical_addition()
        entry["comment"] = "material unknown"
        with self.assertRaisesRegex(HostOutputContractError, "unknown material fields:comment"):
            normalize_host_output(proposal(additions=[entry]), stage="PRE_Q1")

    def test_modification_requires_target_and_preserves_before_after_payload(self) -> None:
        modification = {
            "collection": "capabilities",
            "entity_id": "CAPABILITY::HOST_CONTRACT",
            "changes": {"human_label": "Updated", "superseded": ["old"]},
        }
        result = normalize_host_output(proposal(modifications=[modification]), stage="POST_Q1_DIRECTION")
        self.assertEqual(modification, result["canonical_delta_fields"]["modifications"][0])
        with self.assertRaisesRegex(HostOutputContractError, "missing fields:entity_id"):
            normalize_host_output(
                proposal(modifications=[{"collection": "capabilities", "changes": {}}]),
                stage="POST_Q1_DIRECTION",
            )

    def test_deletion_is_separate_and_malformed_deletion_fails(self) -> None:
        deletion = {"collection": "capabilities", "entity_id": "CAPABILITY::OLD"}
        result = normalize_host_output(proposal(removals=[deletion]), stage="PRODUCT_COMPLETION")
        self.assertEqual([deletion], result["canonical_delta_fields"]["removals"])
        with self.assertRaisesRegex(HostOutputContractError, "missing fields:entity_id"):
            normalize_host_output(proposal(removals=[{"collection": "capabilities"}]), stage="PRE_Q1")

    def test_string_dependencies_are_ambiguous_not_coerced(self) -> None:
        with self.assertRaisesRegex(HostOutputContractError, "lacks canonical ref_id/ref_type"):
            normalize_host_output(
                proposal(assumption_dependencies=["requires human confirmation"]), stage="PRE_Q1"
            )

    def test_unknown_top_level_material_field_is_rejected(self) -> None:
        with self.assertRaisesRegex(HostOutputContractError, "unknown material fields:mystery"):
            normalize_host_output(proposal(mystery={"operation": "invented"}), stage="PRE_Q1")

    def test_canonical_validator_remains_strict(self) -> None:
        value = {
            "delta_id": "STRICTNESS", "base_candidate_id": "CANDIDATE::STRICT",
            "base_candidate_version": 1, "producer_identity": "TEST", "scope": {},
            "additions": ["still forbidden"], "modifications": [], "removals": [],
            "decision_dependencies": [], "assumption_dependencies": [],
            "capability_dependencies": [], "authority_refs": [], "affected_entities": [],
            "expected_downstream_impact": [], "trace_refs": [],
            "rationale_summary": "Strict canonical contract.",
        }
        with self.assertRaisesRegex(Exception, "INVALID_DELTA:invalid additions entry"):
            create_delta(value)

    def test_production_boundary_classifies_canonical_validation_separately(self) -> None:
        invalid = proposal(additions=[{
            "collection": "unknown_collection",
            "entity": {"unknown_id": "UNKNOWN::ONE", "human_label": "Unknown"},
        }])
        with self.assertRaisesRegex(ProductionQuickRejected, "INVALID_CANONICAL_DELTA:INVALID_DELTA"):
            start_quick_product(
                goal={"summary": "Canonical classification", "scope": {"included": ["contract"]}},
                workspace_root=self.root / "canonical-classification",
                synthesis_host=lambda _request: response(invalid),
                run_id="RETRY03_CANONICAL_CLASSIFICATION",
            )

    def test_mixed_valid_invalid_delta_is_atomic_before_agent_artifact_and_commit(self) -> None:
        mixed = proposal(additions=[canonical_addition(), "ambiguous second entry"])
        workspace = self.root / "atomic"
        with self.assertRaisesRegex(ProductionQuickRejected, "AMBIGUOUS_HOST_DELTA"):
            start_quick_product(
                goal={"summary": "Atomic", "scope": {"included": ["contract"]}},
                workspace_root=workspace, synthesis_host=lambda _request: response(mixed),
                run_id="RETRY03_ATOMIC",
            )
        self.assertFalse((workspace / "agent-output/pre-q1.json").exists())
        self.assertFalse(any((workspace / "candidate-repository").rglob("receipts/*.json")))
        self.assertFalse((workspace / "formal-gate-runtime/human/gates/HG-Q1").exists())

    def test_contract_conforming_response_reaches_r2_commit_and_hg_q1_forming(self) -> None:
        workspace = self.root / "positive"
        session = start_quick_product(
            goal={"summary": "Contract positive", "scope": {"included": ["contract"]}},
            workspace_root=workspace, synthesis_host=presentation_host(lambda _request: response()),
            run_id="RETRY03_POSITIVE",
        )
        self.assertEqual(2, session.candidate["candidate_version"])
        self.assertEqual("FORMING", session.candidate["maturity"])
        self.assertEqual("HG-Q1", session.review_packet["gate_id"])
        self.assertEqual("OPEN", session.open_gate["status"])
        self.assertEqual([], session.candidate["decisions"])
        output = json.loads((workspace / "agent-output/pre-q1.json").read_text(encoding="utf-8"))
        self.assertEqual(HOST_OUTPUT_CONTRACT, output["host_output_contract"])

    def test_host_contract_readiness_is_compositionally_reachable_without_host_call(self) -> None:
        result = probe_host_contract_readiness()
        self.assertEqual("PASS", result["status"])
        self.assertTrue(result["compositionally_reachable"])
        self.assertEqual(0, result["external_host_calls"])


if __name__ == "__main__":
    unittest.main()
