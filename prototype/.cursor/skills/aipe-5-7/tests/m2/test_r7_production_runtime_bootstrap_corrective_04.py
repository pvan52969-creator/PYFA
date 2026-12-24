from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from aipe_vnext_m2.gates import GateReviewConsumer, ShadowGateTransitionRepository, TransitionRejected
from aipe_vnext_m2.gates.transition import make_shadow_decision
from aipe_vnext_m2.governance.runtime_activation import (
    _activate_runtime_evidence_binding,
    _rollback_active_runtime_evidence_binding,
)
from aipe_vnext_m2.governance.runtime_evidence import (
    _reset_runtime_evidence_source_binding,
    resolve_runtime_evidence_source_binding,
    validate_runtime_evidence_source_binding,
)
from tests.m2.r7_corrective_04_fixtures import candidate, write_bundle
from tests.m2.r7_fixtures import q1_context


SKILL_ROOT = Path(__file__).resolve().parents[2]
ACTIVATION_TOOL = SKILL_ROOT / "tools/m2_runtime/activate_r7_runtime_binding.py"
NOW = "2026-09-01T12:00:00+08:00"


class ProductionRuntimeBootstrapCorrective04Tests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.state = self.root / "runtime-state"
        self.previous_mode = os.environ.get("AIPE_R7_PRIVATE_TEST_RUNTIME_STATE")
        self.previous_root = os.environ.get("AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT")
        os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE"] = "1"
        os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT"] = str(self.state)
        _reset_runtime_evidence_source_binding()
        self.candidate_a = candidate(candidate_id="R7_CORRECTIVE_04_CANDIDATE_A")
        self.candidate_b = candidate(candidate_id="R7_CORRECTIVE_04_CANDIDATE_B")
        self.spec_a, self.spec_path_a = write_bundle(self.root, self.candidate_a, "EXECUTION_A")
        self.spec_b, self.spec_path_b = write_bundle(self.root, self.candidate_b, "EXECUTION_B")

    def tearDown(self):
        _reset_runtime_evidence_source_binding()
        if self.previous_mode is None:
            os.environ.pop("AIPE_R7_PRIVATE_TEST_RUNTIME_STATE", None)
        else:
            os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE"] = self.previous_mode
        if self.previous_root is None:
            os.environ.pop("AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT", None)
        else:
            os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT"] = self.previous_root
        self.temporary.cleanup()

    def _tool(self, operation: str, *arguments: str) -> dict:
        result = subprocess.run(
            [
                sys.executable,
                str(ACTIVATION_TOOL),
                operation,
                "--private-test-state-root",
                str(self.state),
                *arguments,
            ],
            cwd=self.root,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, result.returncode, result.stderr)
        marker = "R7_RUNTIME_ACTIVATION_RESULT="
        line = next(item for item in result.stdout.splitlines() if item.startswith(marker))
        return json.loads(line[len(marker):])

    def _fresh(self, expression: str, *, state: Path | None = None) -> dict:
        environment = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": f"{SKILL_ROOT / 'scripts/lib'}:{SKILL_ROOT}",
            "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE": "1",
            "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT": str(state or self.state),
        }
        result = subprocess.run(
            [sys.executable, "-c", expression],
            cwd=self.root,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout.strip())

    def test_a1_process_a_activation_process_b_zero_parameter_q1(self):
        activated = self._tool("prepare-activate", "--spec", str(self.spec_path_a))
        result = self._fresh(
            "import json; "
            "from aipe_vnext_m2.governance.runtime_evidence import resolve_runtime_evidence_source_binding; "
            "from aipe_vnext_m2.gates import GateReviewConsumer; "
            "b=resolve_runtime_evidence_source_binding(); c=b.read_json('candidate'); "
            "p=GateReviewConsumer.q1(c, mode='SHADOW'); "
            "print(json.dumps({'binding_id':b.binding_id,'candidate_id':c['candidate_id'],"
            "'readiness':p['readiness'],'trust':p['trace_anchors']['evidence_trust_domain']}))"
        )
        self.assertEqual(activated["binding"]["binding_id"], result["binding_id"])
        self.assertEqual("R7_CORRECTIVE_04_CANDIDATE_A", result["candidate_id"])
        self.assertEqual("READY_FOR_REVIEW", result["readiness"])
        self.assertEqual("SHADOW_RUNTIME", result["trust"])

    def test_a2_missing_activation_fails_closed_in_fresh_process(self):
        result = self._fresh(
            "import json; from aipe_vnext_m2.gates import GateReviewConsumer; "
            "from tests.m2.r7_corrective_04_fixtures import candidate; "
            "p=GateReviewConsumer.q1(candidate(), mode='SHADOW'); "
            "print(json.dumps({'readiness':p['readiness'],'reasons':p['blocking_reasons']}))",
            state=self.root / "empty-state",
        )
        self.assertEqual("NOT_READY", result["readiness"])
        self.assertIn("RUNTIME_EVIDENCE_SOURCE_BINDING_UNAVAILABLE", result["reasons"])

    def test_a3_explicit_a_to_b_switch_and_rollback_resolve_in_fresh_processes(self):
        first = self._tool("prepare-activate", "--spec", str(self.spec_path_a))
        second = self._tool("prepare-activate", "--spec", str(self.spec_path_b))
        resolved_b = self._fresh(
            "import json; from aipe_vnext_m2.governance.runtime_evidence import resolve_runtime_evidence_source_binding; "
            "b=resolve_runtime_evidence_source_binding(); print(json.dumps({'id':b.binding_id,'execution':b.execution_id}))"
        )
        self.assertEqual(second["binding"]["binding_id"], resolved_b["id"])
        rollback = self._tool("rollback")
        resolved_a = self._fresh(
            "import json; from aipe_vnext_m2.governance.runtime_evidence import resolve_runtime_evidence_source_binding; "
            "b=resolve_runtime_evidence_source_binding(); print(json.dumps({'id':b.binding_id,'execution':b.execution_id}))"
        )
        self.assertEqual(first["binding"]["binding_id"], rollback["binding"]["binding_id"])
        self.assertEqual(first["binding"]["binding_id"], resolved_a["id"])

    def test_a4_inactive_and_stale_bindings_fail_closed(self):
        binding_a = _activate_runtime_evidence_binding(self.spec_a)
        _activate_runtime_evidence_binding(self.spec_b)
        with self.assertRaisesRegex(ValueError, "inactive or replayed"):
            validate_runtime_evidence_source_binding(binding_a)
        self.spec_b.sources["candidate"].write_text("{}\n", encoding="utf-8")
        _reset_runtime_evidence_source_binding()
        with self.assertRaisesRegex(ValueError, "stale|invalid"):
            resolve_runtime_evidence_source_binding()

    def test_b1_q1_exact_candidate_and_negative_identity_matrix(self):
        _activate_runtime_evidence_binding(self.spec_a)
        exact = GateReviewConsumer.q1(self.candidate_a, mode="SHADOW")
        self.assertEqual("READY_FOR_REVIEW", exact["readiness"])
        variants = []
        different_id = deepcopy(self.candidate_a); different_id["candidate_id"] = "OTHER"
        variants.append(different_id)
        different_version = deepcopy(self.candidate_a); different_version["candidate_version"] = 2
        variants.append(different_version)
        different_hash = deepcopy(self.candidate_a); different_hash["candidate_hash"] = "f" * 64
        variants.append(different_hash)
        same_ref_changed_content = deepcopy(self.candidate_a); same_ref_changed_content["intent"] = {"summary": "changed"}
        variants.append(same_ref_changed_content)
        for value in variants:
            with self.subTest(candidate=value):
                packet = GateReviewConsumer.q1(value, mode="SHADOW")
                self.assertEqual("NOT_READY", packet["readiness"])
                self.assertTrue(
                    {"RUNTIME_CANDIDATE_BINDING_MISMATCH", "RUNTIME_CANDIDATE_CONTENT_MISMATCH"}
                    & set(packet["blocking_reasons"])
                )

    def test_b2_transition_revalidates_active_binding_and_repository_provenance(self):
        _activate_runtime_evidence_binding(self.spec_a)
        packet = GateReviewConsumer.q1(self.candidate_a, mode="SHADOW")
        context_binding = resolve_runtime_evidence_source_binding()
        from aipe_vnext_m2.gates import initialize_shadow_runtime_gate_evidence_context

        context = initialize_shadow_runtime_gate_evidence_context()
        repository = ShadowGateTransitionRepository(self.candidate_a, trusted_evidence_context=context)
        decision = make_shadow_decision(packet, decision_id="Q1-A", outcome="ACCEPT", decided_at=NOW)
        same_candidate_new_repository = self.root / "same-candidate-new-repository"
        spec_c, _ = write_bundle(same_candidate_new_repository, self.candidate_a, "EXECUTION_C")
        binding_c = _activate_runtime_evidence_binding(spec_c)
        self.assertNotEqual(context_binding.candidate_repository_identity, binding_c.candidate_repository_identity)
        with self.assertRaisesRegex(TransitionRejected, "inactive|stale|TRUSTED_ACCEPTED_SOURCE_STALE"):
            repository.apply(packet, decision)
        self.assertEqual("FORMING", repository.state["candidate"]["maturity"])

    def test_b3_synthetic_custom_candidate_remains_testable(self):
        subject = candidate(candidate_id="R7_CORRECTIVE_04_SYNTHETIC")
        context = q1_context(subject)
        packet = GateReviewConsumer.q1(
            subject, trusted_evidence_context=context, mode="SYNTHETIC_SHADOW"
        )
        result = ShadowGateTransitionRepository(
            subject, trusted_evidence_context=context
        ).apply(
            packet,
            make_shadow_decision(packet, decision_id="Q1-SYNTHETIC", outcome="ACCEPT", decided_at=NOW),
        )
        self.assertEqual("INTENT_ACCEPTED", result["candidate"]["maturity"])


if __name__ == "__main__":
    unittest.main()
