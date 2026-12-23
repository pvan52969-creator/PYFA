from __future__ import annotations

from dataclasses import replace
import hashlib
import inspect
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from aipe_vnext_m2.gates import (
    GateReviewConsumer,
    initialize_shadow_runtime_gate_evidence_context,
)
from aipe_vnext_m2.gates.evidence import validate_trusted_gate_evidence_context
from aipe_vnext_m2.governance.repository_bootstrap import (
    initialize_shadow_runtime_repository_bootstrap,
)
from aipe_vnext_m2.governance.runtime_evidence import (
    RuntimeEvidenceSourceBinding,
    _RuntimeEvidenceSourceSpec,
    _bootstrap_shadow_runtime_evidence_source_binding,
    _reset_runtime_evidence_source_binding,
    resolve_runtime_evidence_source_binding,
    validate_runtime_evidence_source_binding,
)
from tests.m2.r7_fixtures import candidate


def _spec_from(binding, execution_id=None):
    return _RuntimeEvidenceSourceSpec(
        execution_id=execution_id or binding.execution_id,
        candidate_repository_root=binding._candidate_repository_root(),
        sources={name: source._path for name, source in binding._sources.items()},
    )


class RelocatableRuntimeEvidenceBindingTests(unittest.TestCase):
    def setUp(self):
        self.original = resolve_runtime_evidence_source_binding()
        self.original_spec = _spec_from(self.original)

    def tearDown(self):
        _bootstrap_shadow_runtime_evidence_source_binding(self.original_spec)

    def test_a1_binding_is_execution_bound_sealed_and_deterministic(self):
        first = self.original.descriptor()
        second = _bootstrap_shadow_runtime_evidence_source_binding(self.original_spec).descriptor()
        self.assertEqual(first, second)
        self.assertEqual("ACTIVE", second["lifecycle"])
        self.assertEqual("SHADOW_RUNTIME", second["trust_domain"])
        self.assertEqual("AIPE_RUNTIME_EVIDENCE_SOURCE_BINDING", second["binding_kind"])

    def test_a2_serialized_or_reconstructed_binding_does_not_restore_trust(self):
        descriptor = self.original.descriptor()
        self.assertNotIn("path", json.dumps(descriptor))
        with self.assertRaises((TypeError, ValueError)):
            validate_runtime_evidence_source_binding(descriptor)
        forged = replace(self.original)
        with self.assertRaisesRegex(ValueError, "Unissued"):
            validate_runtime_evidence_source_binding(forged)

    def test_a3_replayed_execution_binding_is_rejected(self):
        old_context = initialize_shadow_runtime_gate_evidence_context()
        replacement = _spec_from(self.original, "R7_CORRECTIVE_03_DIFFERENT_EXECUTION")
        _bootstrap_shadow_runtime_evidence_source_binding(replacement)
        with self.assertRaisesRegex(ValueError, "inactive or replayed"):
            validate_trusted_gate_evidence_context(old_context)

    def test_a4_missing_runtime_binding_fails_closed_without_test_fallback(self):
        _reset_runtime_evidence_source_binding()
        packet = GateReviewConsumer.q1(candidate("FORMING"), mode="SHADOW")
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("RUNTIME_EVIDENCE_SOURCE_BINDING_UNAVAILABLE", packet["blocking_reasons"])
        self.assertEqual("UNRESOLVED", packet["trace_anchors"]["evidence_trust_domain"])
        with self.assertRaisesRegex(ValueError, "BINDING_UNAVAILABLE"):
            initialize_shadow_runtime_repository_bootstrap()

    def test_a5_stale_bound_source_fails_before_gate_mutation(self):
        with TemporaryDirectory() as directory:
            temporary = Path(directory)
            repository = temporary / "candidate-repository"
            repository.mkdir()
            sources = {}
            for name, source in self.original._sources.items():
                target = (
                    repository / f"{name}{source._path.suffix}"
                    if name == "candidate"
                    else temporary / f"{name}{source._path.suffix}"
                )
                shutil.copy2(source._path, target)
                sources[name] = target
            binding = _bootstrap_shadow_runtime_evidence_source_binding(
                _RuntimeEvidenceSourceSpec(
                    execution_id="R7_CORRECTIVE_03_STALE_SOURCE",
                    candidate_repository_root=repository,
                    sources=sources,
                )
            )
            sources["r5"].write_text("{}\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source stale: r5"):
                validate_runtime_evidence_source_binding(binding)
            packet = GateReviewConsumer.q1(candidate("FORMING"), mode="SHADOW")
            self.assertEqual("NOT_READY", packet["readiness"])

    def test_b1_repository_bootstrap_uses_runtime_bound_repository_identity(self):
        context = initialize_shadow_runtime_repository_bootstrap()
        expected = hashlib.sha256(
            str(self.original._candidate_repository_root()).encode("utf-8")
        ).hexdigest()
        self.assertEqual(expected, context.expected_repository_root_identity)
        self.assertEqual(self.original.execution_id, context.runtime_context_id)

    def test_b2_normal_supported_apis_have_no_source_injection_parameters(self):
        forbidden = {
            "accepted_root", "evidence_root", "r5_root", "r6_root", "resolver",
            "source_provider", "repository_map", "binding_file", "accepted_records",
        }
        supported = (
            GateReviewConsumer.q1,
            GateReviewConsumer.q2,
            initialize_shadow_runtime_gate_evidence_context,
            initialize_shadow_runtime_repository_bootstrap,
            resolve_runtime_evidence_source_binding,
        )
        for function in supported:
            self.assertFalse(forbidden.intersection(inspect.signature(function).parameters))

    def test_b3_production_resolution_has_no_development_workspace_literals(self):
        modules = (
            Path(inspect.getsourcefile(resolve_runtime_evidence_source_binding)),
            Path(inspect.getsourcefile(initialize_shadow_runtime_gate_evidence_context)),
            Path(inspect.getsourcefile(initialize_shadow_runtime_repository_bootstrap)),
        )
        forbidden = (
            "/Users/zhangfan/Documents/AIPE",
            "M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1",
            "M2-R5-HUMAN-REVIEW-PROJECTION-v0.1",
            "M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1",
            "Path(__file__).resolve().parents[5]",
        )
        for module in modules:
            source = module.read_text(encoding="utf-8")
            self.assertFalse(any(token in source for token in forbidden), module)

    def test_b4_candidate_decisions_r5_r6_are_all_bound(self):
        descriptor = self.original.descriptor()
        self.assertTrue({"candidate", "decisions", "r5", "r6"}.issubset(descriptor["source_refs"]))
        context = initialize_shadow_runtime_gate_evidence_context()
        self.assertEqual(self.original.binding_hash, context.runtime_source_binding_hash)
        self.assertEqual(
            self.original.source_identities["candidate"], context.candidate_source_identity
        )


if __name__ == "__main__":
    unittest.main()
