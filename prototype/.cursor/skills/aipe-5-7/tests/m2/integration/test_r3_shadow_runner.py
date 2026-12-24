from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.kernel.binding import BindingValue, ShadowExecutionBinding, ValueState
from aipe_vnext_m2.governance import create_authority_snapshot
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.synthesis import QuickShadowSynthesisRunner, RecordedStructuredHost, SynthesisHostError
from tests.m2.r3_test_support import (
    assembler,
    candidate_content,
    responses,
    snapshot_factory,
    trusted_binding,
)


class R3ShadowRunnerTests(unittest.TestCase):
    def runner(self, root: Path, response_set, *, max_repairs=2):
        policy = PathWritePolicy.create([root], [])
        repository = CandidateRepository(root / "candidates", policy)
        host = RecordedStructuredHost(response_set, model_identity="TEST_MODEL", evidence_ref="EVIDENCE::HOST")
        return QuickShadowSynthesisRunner(
            repository_binding=trusted_binding(repository), context_assembler=assembler(), host=host,
            snapshot_factory=snapshot_factory, max_guardrail_repair_rounds=max_repairs,
        ), repository

    def test_pass_uses_r2_then_r1_and_produces_direction_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            runner, repository = self.runner(Path(directory), responses())
            result = runner.run(shadow_execution_id="SHADOW::R3::PASS", candidate_id="R3_TEST_CANDIDATE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("PASS", result.status)
            self.assertEqual("R3_TEST_CANDIDATE@4", result.candidate_identity)
            self.assertEqual("DIRECTION_ACCEPTED", repository.read("R3_TEST_CANDIDATE")["maturity"])
            self.assertEqual(3, len(result.deltas))
            self.assertTrue(all(item["verdict"] == "PASS" for item in result.verdicts))
            self.assertEqual(3, len(result.receipts))

    def test_guardrail_block_gets_bounded_local_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            runner, _ = self.runner(Path(directory), responses(bad_first=True))
            result = runner.run(shadow_execution_id="SHADOW::R3::REPAIR", candidate_id="R3_REPAIR_CANDIDATE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("PASS", result.status)
            self.assertEqual(1, result.repair_rounds)
            self.assertEqual("BLOCK", result.verdicts[1]["verdict"])
            self.assertEqual("PASS", result.verdicts[2]["verdict"])

    def test_requires_decision_stops_without_partial_bound_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            runner, repository = self.runner(Path(directory), responses(requires_decision=True))
            result = runner.run(shadow_execution_id="SHADOW::R3::DECISION", candidate_id="R3_DECISION_CANDIDATE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("SHADOW_SYNTHESIS_REQUIRES_DECISION", result.status)
            self.assertIsNone(result.candidate_identity)
            self.assertEqual("INTENT_ACCEPTED", repository.read("R3_DECISION_CANDIDATE")["maturity"])
            self.assertFalse(result.attention_candidates[0].get("formal_gate_created", False))

    def test_host_failure_has_no_m1_generator_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            runner, repository = self.runner(Path(directory), {})
            result = runner.run(shadow_execution_id="SHADOW::R3::HOST_FAIL", candidate_id="R3_HOST_FAIL_CANDIDATE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("HOST_EXECUTION_FAILED", result.status)
            self.assertEqual("R3::ACCEPTED_INPUT_BINDING", result.deltas[0]["delta_id"])
            self.assertEqual("INTENT_ACCEPTED", repository.read("R3_HOST_FAIL_CANDIDATE")["maturity"])

    def test_incomplete_skeleton_is_rejected_before_candidate_commit(self):
        response_set = responses()
        response_set["WHOLE_PRODUCT_SKELETON"][0]["additions"] = [
            item for item in response_set["WHOLE_PRODUCT_SKELETON"][0]["additions"]
            if item["collection"] != "pages"
        ]
        with tempfile.TemporaryDirectory() as directory:
            runner, repository = self.runner(Path(directory), response_set)
            result = runner.run(shadow_execution_id="SHADOW::R3::INCOMPLETE", candidate_id="R3_INCOMPLETE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("SHADOW_SYNTHESIS_BLOCKED", result.status)
            self.assertEqual("INTENT_ACCEPTED", repository.read("R3_INCOMPLETE")["maturity"])
            self.assertEqual(1, len(result.receipts))

    def test_product_capability_may_be_established_without_execution_available(self):
        with tempfile.TemporaryDirectory() as directory:
            runner, _ = self.runner(Path(directory), responses())
            result = runner.run(shadow_execution_id="SHADOW::R3::CAP", candidate_id="R3_CAP_CANDIDATE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("PASS", result.status)
            self.assertFalse(any(ref["ref_type"] == "EXECUTION_CAPABILITY_STATE"
                                 for delta in result.deltas for ref in delta["capability_dependencies"]))

    def test_r2_conflict_stops_and_does_not_commit_affected_scope(self):
        def conflict_snapshot(base, info):
            snapshot = snapshot_factory(base, info)
            value = {key: item for key, item in snapshot.items() if key != "authority_snapshot_hash"}
            value["facts"].append({
                "fact_id": "FACT::CORE_FORBID", "responsibility": "CAPABILITY",
                "subject_ref": "CAPABILITY::CORE", "authority_ref": "AUTH::CONFLICT",
                "status": "ACTIVE", "effect": "FORBID",
            })
            return create_authority_snapshot(value)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            policy = PathWritePolicy.create([root], [])
            repository = CandidateRepository(root / "candidates", policy)
            runner = QuickShadowSynthesisRunner(
                repository_binding=trusted_binding(repository), context_assembler=assembler(),
                host=RecordedStructuredHost(responses(), model_identity="TEST_MODEL", evidence_ref="EVIDENCE::HOST"),
                snapshot_factory=conflict_snapshot,
            )
            result = runner.run(shadow_execution_id="SHADOW::R3::CONFLICT", candidate_id="R3_CONFLICT_CANDIDATE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            self.assertEqual("SHADOW_SYNTHESIS_CONFLICT", result.status)
            self.assertEqual("INTENT_ACCEPTED", repository.read("R3_CONFLICT_CANDIDATE")["maturity"])
            self.assertIsNone(result.candidate_identity)

    def test_successful_candidate_can_form_non_active_shadow_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runner, repository = self.runner(root, responses())
            result = runner.run(shadow_execution_id="SHADOW::R3::BIND", candidate_id="R3_BOUND_CANDIDATE",
                                metadata={"created_by": "R3_TEST"}, accepted_input_content=candidate_content(), jit_by_task={})
            binding = ShadowExecutionBinding(
                binding_id="R3_TEST_BINDING", skill_package_identity=BindingValue(ValueState.BOUND, "R3"),
                skill_tree_hash=BindingValue(ValueState.BOUND, "tree"), graph_identity=BindingValue(ValueState.BOUND, "graph"),
                policy_identity=BindingValue(ValueState.BOUND, "policy"), runtime_execution_identity=BindingValue(ValueState.BOUND, "SHADOW::R3::BIND"),
                product_candidate_identity=BindingValue(ValueState.BOUND, result.candidate_identity), gate_candidate_ref=BindingValue(ValueState.UNBOUND),
                shadow_root=str(root), current_observation_digest="current", assurance_profile="R3_QUICK_SHADOW",
            )
            binding.validate(PathWritePolicy.create([root], []), current_skill_tree_hash="tree", candidate_resolver=repository.read)
            self.assertEqual("NOT_ACTIVE", binding.activation_state)
            self.assertEqual("NON_AUTHORITATIVE", binding.authority_level)


if __name__ == "__main__":
    unittest.main()
