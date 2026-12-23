from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.governance import create_authority_snapshot
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.synthesis import (
    CapabilityAuthorityEnvelope,
    ContextItem,
    ExecutingStructuredHost,
    QuickShadowSynthesisRunner,
    RecordedStructuredHost,
    RunAuthorityFreeze,
    StructuredSynthesisResult,
    SynthesisContractError,
    SynthesisHostError,
    SynthesisTask,
    verify_host_execution_receipt,
)
from aipe_vnext_m2.synthesis.contracts import canonical_hash, classify_capability_proposals
from tests.m2.r3_test_support import (
    assembler,
    candidate_content,
    responses,
    snapshot_factory,
    trusted_binding,
)


def task(task_type="WHOLE_PRODUCT_SKELETON"):
    return SynthesisTask(
        f"TASK_1_{task_type}", task_type, "WHOLE_PRODUCT", "CANDIDATE", 2,
        "GOAL", "INTENT", ("DECISION::ACCEPTED",), (), ("CAP::PRODUCT",),
        ("DESIGN",), "SNAPSHOT",
    )


def result_with_capability(capability_id, **values):
    raw = copy.deepcopy(responses()["WHOLE_PRODUCT_SKELETON"][0])
    raw["additions"][3]["entity"]["capability_id"] = capability_id
    raw["additions"][3]["entity"].update(values)
    return StructuredSynthesisResult.from_mapping(raw, task())


class CapabilityAuthorityIsolationTests(unittest.TestCase):
    def setUp(self):
        self.base = {"candidate_id": "CANDIDATE", "candidate_version": 2, **candidate_content()}
        self.snapshot = snapshot_factory(self.base, {
            "task_type": "WHOLE_PRODUCT_SKELETON", "delta_id": "R3::TASK_1_WHOLE_PRODUCT_SKELETON",
        })
        self.envelope = CapabilityAuthorityEnvelope.from_snapshot(self.snapshot)

    def test_existing_established_capability_is_usable(self):
        self.assertEqual((), classify_capability_proposals(result_with_capability("CAPABILITY::CORE"), self.envelope))

    def test_new_host_capability_is_only_a_proposed_need(self):
        needs = classify_capability_proposals(result_with_capability("CAPABILITY::NEW"), self.envelope)
        self.assertEqual("AIPE_M2_R3_PROPOSED_CAPABILITY_NEED_V1", needs[0].to_dict()["schema_version"])
        self.assertFalse(needs[0].to_dict()["established"])

    def test_optional_future_capability_is_recorded_without_authority(self):
        needs = classify_capability_proposals(
            result_with_capability("CAPABILITY::FUTURE", need_class="OPTIONAL_FUTURE"), self.envelope,
        )
        self.assertEqual("OPTIONAL_FUTURE", needs[0].need_class)
        self.assertEqual("PRODUCT_PROPOSAL", needs[0].authority_class)

    def test_host_cannot_label_new_capability_established(self):
        with self.assertRaisesRegex(SynthesisContractError, "PROPOSAL_CANNOT_CREATE_AUTHORITY"):
            classify_capability_proposals(
                result_with_capability("CAPABILITY::NEW", capability_status="ESTABLISHED"), self.envelope,
            )

    def test_tool_availability_cannot_establish_product_capability(self):
        tool_context = ContextItem("TOOL", "TOOL_AVAILABILITY", "TOOL::X", "PRODUCT_CONTEXT", "audit", {"available": True})
        self.assertTrue(tool_context.value["available"])
        self.assertFalse(self.envelope.contains("CAPABILITY::TOOL_X"))

    def test_capability_envelope_is_content_immutable(self):
        before = self.envelope.to_dict()
        classify_capability_proposals(result_with_capability("CAPABILITY::NEW"), self.envelope)
        self.assertEqual(before, self.envelope.to_dict())

    def test_material_unestablished_capability_cannot_silently_commit(self):
        response_set = responses()
        response_set["WHOLE_PRODUCT_SKELETON"][0]["additions"][3]["entity"]["capability_id"] = "CAPABILITY::NEW"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = CandidateRepository(root / "candidate", PathWritePolicy.create([root], []))
            runner = QuickShadowSynthesisRunner(
                repository_binding=trusted_binding(repository), context_assembler=assembler(),
                host=RecordedStructuredHost(response_set, model_identity="TEST", evidence_ref="STATIC"),
                snapshot_factory=snapshot_factory,
            )
            actual = runner.run(shadow_execution_id="SHADOW::CAP", candidate_id="CAP_CANDIDATE",
                                metadata={"fixture": True}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("SHADOW_SYNTHESIS_BLOCKED", actual.status)
            self.assertIsNone(actual.candidate_identity)
            self.assertEqual("CAPABILITY::NEW", actual.proposed_capability_needs[0]["capability_ref"])


class RepairAuthorityFreezeTests(unittest.TestCase):
    def setUp(self):
        self.base = {"candidate_id": "CANDIDATE", "candidate_version": 2, **candidate_content()}
        self.snapshot = snapshot_factory(self.base, {
            "task_type": "WHOLE_PRODUCT_SKELETON", "delta_id": "R3::TASK_1_WHOLE_PRODUCT_SKELETON",
        })
        self.freeze = RunAuthorityFreeze.create(
            shadow_execution_id="SHADOW::FREEZE", snapshot=self.snapshot, candidate=self.base,
            source_intent_refs=("SOURCE", "INTENT"), design_system_refs=("DESIGN",),
        )

    def validate_core(self, snapshot=None, candidate=None):
        self.freeze.validate_authority_core(
            snapshot=snapshot or self.snapshot, candidate=candidate or self.base,
            source_intent_refs=("SOURCE", "INTENT"), design_system_refs=("DESIGN",),
        )

    def test_same_snapshot_repair_is_allowed(self):
        self.freeze.validate_exact_snapshot(self.snapshot)
        self.validate_core()

    def test_different_snapshot_is_rejected_before_evaluation(self):
        changed = copy.deepcopy(self.snapshot); changed["snapshot_id"] = "SNAPSHOT::B"
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT:authority_snapshot"):
            self.freeze.validate_exact_snapshot(changed)

    def test_same_id_changed_snapshot_hash_is_rejected(self):
        changed = copy.deepcopy(self.snapshot); changed["authority_snapshot_hash"] = "0" * 64
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT:authority_snapshot"):
            self.freeze.validate_exact_snapshot(changed)

    def test_policy_change_is_rejected(self):
        changed = copy.deepcopy(self.snapshot); changed["policy_hash"] = "0" * 64
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT:guardrail_policy_hash"):
            self.validate_core(snapshot=changed)

    def test_accepted_decision_change_is_rejected(self):
        changed = copy.deepcopy(self.base); changed["decisions"].append({"ref_id": "DECISION::NEW", "ref_type": "ACCEPTED_DECISION"})
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT:accepted_decision_set_hash"):
            self.validate_core(candidate=changed)

    def test_capability_authority_change_is_rejected(self):
        unhashed = {key: copy.deepcopy(value) for key, value in self.snapshot.items() if key != "authority_snapshot_hash"}
        unhashed["facts"].append({
            "fact_id": "FACT::NEW", "responsibility": "CAPABILITY", "subject_ref": "CAPABILITY::NEW",
            "authority_ref": "AUTH::NEW", "status": "ACTIVE", "effect": "ALLOW", "capability_status": "ESTABLISHED",
        })
        changed = create_authority_snapshot(unhashed)
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT:capability_authority_hash"):
            self.validate_core(snapshot=changed)

    def test_same_capability_id_with_changed_authority_is_rejected(self):
        unhashed = {key: copy.deepcopy(value) for key, value in self.snapshot.items() if key != "authority_snapshot_hash"}
        for authority_fact in unhashed["facts"]:
            if authority_fact.get("subject_ref") == "CAPABILITY::CORE":
                authority_fact["authority_ref"] = "AUTH::REPLACEMENT"
        changed = create_authority_snapshot(unhashed)
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT:capability_authority_hash"):
            self.validate_core(snapshot=changed)

    def test_solution_only_repair_uses_one_exact_snapshot(self):
        calls = {"count": 0}
        def one_snapshot(base, info):
            calls["count"] += 1
            return snapshot_factory(base, info)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = CandidateRepository(root / "candidate", PathWritePolicy.create([root], []))
            runner = QuickShadowSynthesisRunner(
                repository_binding=trusted_binding(repository), context_assembler=assembler(),
                host=RecordedStructuredHost(responses(bad_first=True), model_identity="TEST", evidence_ref="STATIC"),
                snapshot_factory=one_snapshot,
            )
            actual = runner.run(shadow_execution_id="SHADOW::REPAIR", candidate_id="REPAIR_CANDIDATE",
                                metadata={"fixture": True}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("PASS", actual.status)
            self.assertEqual(1, actual.repair_rounds)
            self.assertEqual(1, calls["count"])

    def test_new_authority_requires_new_execution(self):
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT"):
            self.freeze.validate_authority_core(
                snapshot=self.snapshot, candidate=self.base, source_intent_refs=("SOURCE", "INTENT", "NEW_AUTHORITY"),
                design_system_refs=("DESIGN",),
            )


class HostExecutionEvidenceTests(unittest.TestCase):
    def execute(self):
        expected = responses()["WHOLE_PRODUCT_SKELETON"][0]
        calls = {"count": 0}
        def executor(_request):
            calls["count"] += 1
            return copy.deepcopy(expected)
        host = ExecutingStructuredHost(
            executor, provider_identity="LOCAL_TEST_PROVIDER",
            model_identity="TEST_MODEL", adapter_identity="TEST_ADAPTER", adapter_version="1",
        )
        base = {"candidate_id": "CANDIDATE", "candidate_version": 2, "candidate_hash": "a" * 64}
        package = assembler().assemble(purpose="WHOLE_PRODUCT_SKELETON", scope="WHOLE_PRODUCT", jit_items=[])
        host.synthesize(task(), package, base, execution_context={
            "shadow_execution_id": "SHADOW::HOST", "input_manifest_hash": "b" * 64,
            "run_authority_freeze_id": "RUN_AUTHORITY_FREEZE::SHADOW::HOST",
            "run_authority_freeze_hash": "c" * 64,
            "authority_freeze_hash": "c" * 64,
        })
        self.assertEqual(1, calls["count"])
        return host.executions[0]

    def test_live_executor_contract_generates_execution_time_receipt(self):
        execution = self.execute(); receipt = execution["receipt"]
        self.assertEqual("REAL_HOST", receipt["execution_mode"])
        self.assertEqual("SUCCEEDED", receipt["status"])
        self.assertLessEqual(receipt["request_started_at"], receipt["response_completed_at"])
        verify_host_execution_receipt(receipt, execution["request"], execution["response"], require_real=True)

    def test_request_response_task_and_run_identity_are_verifiable(self):
        execution = self.execute(); receipt = execution["receipt"]
        self.assertEqual("TASK_1_WHOLE_PRODUCT_SKELETON", receipt["task_id"])
        self.assertEqual("SHADOW::HOST", receipt["shadow_execution_id"])
        self.assertEqual("b" * 64, receipt["input_manifest_hash"])
        self.assertEqual("c" * 64, receipt["authority_freeze_hash"])
        self.assertEqual("RUN_AUTHORITY_FREEZE::SHADOW::HOST", receipt["run_authority_freeze_id"])

    def test_static_recording_cannot_claim_real_host(self):
        host = RecordedStructuredHost(responses(), model_identity="TEST", evidence_ref="STATIC")
        base = {"candidate_id": "CANDIDATE", "candidate_version": 2, "candidate_hash": "a" * 64}
        package = assembler().assemble(purpose="WHOLE_PRODUCT_SKELETON", scope="WHOLE_PRODUCT", jit_items=[])
        host.synthesize(task(), package, base, execution_context={
            "shadow_execution_id": "SHADOW::STATIC",
            "run_authority_freeze_id": "RUN_AUTHORITY_FREEZE::SHADOW::STATIC",
            "run_authority_freeze_hash": "c" * 64,
            "authority_freeze_hash": "c" * 64,
        })
        execution = host.executions[0]
        self.assertEqual("SYNTHETIC_TEST", execution["receipt"]["execution_mode"])
        with self.assertRaisesRegex(SynthesisHostError, "REAL_HOST_EXECUTION_EVIDENCE_REQUIRED"):
            verify_host_execution_receipt(execution["receipt"], execution["request"], execution["response"], require_real=True)

    def test_missing_or_mismatched_receipt_fails_verification(self):
        execution = self.execute()
        with self.assertRaises(SynthesisHostError):
            verify_host_execution_receipt({}, execution["request"], execution["response"], require_real=True)
        with self.assertRaisesRegex(SynthesisHostError, "HOST_RESPONSE_HASH_MISMATCH"):
            verify_host_execution_receipt(execution["receipt"], execution["request"], {"tampered": True}, require_real=True)

    def test_request_hash_mismatch_is_rejected(self):
        execution = self.execute()
        changed = copy.deepcopy(execution["request"]); changed["candidate_hash"] = "0" * 64
        with self.assertRaisesRegex(SynthesisHostError, "HOST_REQUEST_HASH_MISMATCH"):
            verify_host_execution_receipt(execution["receipt"], changed, execution["response"], require_real=True)

    def test_task_and_run_mismatch_are_rejected(self):
        execution = self.execute()
        changed_task = copy.deepcopy(execution["receipt"]); changed_task["task_id"] = "TASK::OTHER"
        unhashed = {key: value for key, value in changed_task.items() if key != "receipt_hash"}
        changed_task["receipt_hash"] = canonical_hash(unhashed)
        with self.assertRaisesRegex(SynthesisHostError, "HOST_TASK_ID_MISMATCH"):
            verify_host_execution_receipt(changed_task, execution["request"], execution["response"], require_real=True)
        changed_run = copy.deepcopy(execution["receipt"]); changed_run["shadow_execution_id"] = "SHADOW::OTHER"
        unhashed = {key: value for key, value in changed_run.items() if key != "receipt_hash"}
        changed_run["receipt_hash"] = canonical_hash(unhashed)
        with self.assertRaisesRegex(SynthesisHostError, "HOST_RUN_ID_MISMATCH"):
            verify_host_execution_receipt(changed_run, execution["request"], execution["response"], require_real=True)

    def test_after_the_fact_receipt_without_invocation_proof_is_rejected(self):
        execution = self.execute(); fabricated = copy.deepcopy(execution["receipt"])
        fabricated.pop("invocation_proof_hash")
        fabricated["receipt_hash"] = canonical_hash({key: value for key, value in fabricated.items() if key != "receipt_hash"})
        with self.assertRaisesRegex(SynthesisHostError, "HOST_EXECUTION_RECEIPT_INCOMPLETE"):
            verify_host_execution_receipt(fabricated, execution["request"], execution["response"], require_real=True)

    def test_failed_host_call_is_receipted_but_cannot_form_success_evidence(self):
        def fail(_request):
            raise RuntimeError("provider unavailable")
        host = ExecutingStructuredHost(
            fail, provider_identity="LOCAL_TEST_PROVIDER", model_identity="TEST_MODEL",
            adapter_identity="TEST_ADAPTER", adapter_version="1",
        )
        base = {"candidate_id": "CANDIDATE", "candidate_version": 2, "candidate_hash": "a" * 64}
        package = assembler().assemble(purpose="WHOLE_PRODUCT_SKELETON", scope="WHOLE_PRODUCT", jit_items=[])
        with self.assertRaisesRegex(SynthesisHostError, "HOST_EXECUTION_FAILED"):
            host.synthesize(task(), package, base, execution_context={
                "shadow_execution_id": "SHADOW::FAILED",
                "run_authority_freeze_id": "RUN_AUTHORITY_FREEZE::SHADOW::FAILED",
                "run_authority_freeze_hash": "c" * 64,
                "authority_freeze_hash": "c" * 64,
            })
        execution = host.executions[0]
        self.assertEqual("FAILED", execution["receipt"]["status"])
        verify_host_execution_receipt(execution["receipt"], execution["request"], execution["response"], require_real=False)
        with self.assertRaisesRegex(SynthesisHostError, "REAL_HOST_EXECUTION_NOT_SUCCESSFUL"):
            verify_host_execution_receipt(execution["receipt"], execution["request"], execution["response"], require_real=True)


if __name__ == "__main__":
    unittest.main()
