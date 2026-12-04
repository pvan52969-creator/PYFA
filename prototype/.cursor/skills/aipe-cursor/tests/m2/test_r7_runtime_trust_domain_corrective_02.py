from __future__ import annotations

from copy import deepcopy
from dataclasses import FrozenInstanceError
import inspect
import json
import unittest

import yaml

from aipe_vnext_m2.gates import (
    GateReviewConsumer,
    ShadowGateTransitionRepository,
    TransitionRejected,
    initialize_shadow_runtime_gate_evidence_context,
)
from aipe_vnext_m2.gates.contracts import bind_packet, canonical_hash
from aipe_vnext_m2.gates.evidence import (
    create_trusted_test_gate_evidence_context,
    validate_trusted_gate_evidence_context,
)
from aipe_vnext_m2.gates.transition import make_shadow_decision
from aipe_vnext_m2.governance.runtime_evidence import resolve_runtime_evidence_source_binding
from tests.m2.r7_fixtures import candidate, q1_context, q2_inputs


NOW = "2026-08-31T18:00:00+08:00"


def real_q2_inputs():
    sources = resolve_runtime_evidence_source_binding()
    candidate_value = sources.read_json("candidate")
    manifest = sources.read_json("decisions")
    global_context = sources.read_json("decision_content")
    decision_content = next(item["value"] for item in global_context["global"] if item["source_type"] == "ACCEPTED_DECISIONS")
    projection = yaml.safe_load(sources._source_path("projection").read_text(encoding="utf-8"))
    binding = sources.read_json("r5")
    projection["projection_hash"] = binding["projection_hash"]
    attention = yaml.safe_load(sources._source_path("attention").read_text(encoding="utf-8"))["items"]
    composition = sources.read_json("r6")
    revalidation = sources.read_json("revalidation")
    composition["runtime_validation"].update(revalidation["runtime_revalidation"])
    composition["historical_run"] = revalidation["historical_run"]
    reconciliation = sources.read_json("reconciliation")
    return candidate_value, projection, binding, composition, reconciliation, attention, manifest["accepted_decisions"], decision_content


def real_packet(*, binding=None, prototype=None):
    values = real_q2_inputs()
    subject, projection, accepted_binding, accepted_prototype, reconciliation, attention, decisions, content = values
    return GateReviewConsumer.q2(
        subject,
        projection=projection,
        projection_binding=binding or accepted_binding,
        prototype_evidence=prototype or accepted_prototype,
        reconciliation=reconciliation,
        attention_items=attention,
        accepted_decisions=decisions,
        accepted_decision_content=content,
        trusted_evidence_context=initialize_shadow_runtime_gate_evidence_context(),
        mode="SHADOW_REPLAY",
    )


def rebind(value):
    result = deepcopy(value); result.pop("binding_hash", None); result["binding_hash"] = canonical_hash(result); return result


def project_like(value, template):
    return {key: project_like(value.get(key), expected) if isinstance(expected, dict) and isinstance(value.get(key), dict) else value.get(key) for key, expected in template.items()}


def rebind_r6(value, trusted):
    result = deepcopy(value); projected = project_like(result, trusted); projected.pop("binding_hash", None); result["binding_hash"] = canonical_hash(projected); return result


def synthetic_q2(subject):
    projection, binding, prototype, reconciliation, attention, context = q2_inputs(subject)
    packet = GateReviewConsumer.q2(
        subject,
        projection=projection,
        projection_binding=binding,
        prototype_evidence=prototype,
        reconciliation=reconciliation,
        attention_items=attention,
        trusted_evidence_context=context,
        mode="SYNTHETIC_SHADOW",
    )
    return packet, context


class RuntimeTrustDomainConsumerTests(unittest.TestCase):
    def test_normal_shadow_q1_uses_runtime_bound_candidate(self):
        subject = resolve_runtime_evidence_source_binding().read_json("candidate")
        packet = GateReviewConsumer.q1(subject, mode="SHADOW")
        self.assertNotIn("RUNTIME_CANDIDATE_BINDING_MISMATCH", packet["blocking_reasons"])
        self.assertNotIn("RUNTIME_CANDIDATE_CONTENT_MISMATCH", packet["blocking_reasons"])
        self.assertEqual("SHADOW_RUNTIME", packet["trace_anchors"]["evidence_trust_domain"])

    def test_shadow_replay_accepts_only_shadow_runtime_pairing(self):
        subject = candidate("FORMING")
        runtime = initialize_shadow_runtime_gate_evidence_context()
        valid = GateReviewConsumer.q1(
            subject, trusted_evidence_context=runtime, mode="SHADOW_REPLAY"
        )
        invalid = GateReviewConsumer.q1(
            subject, trusted_evidence_context=q1_context(subject), mode="SHADOW_REPLAY"
        )
        self.assertNotIn("GATE_RUNTIME_TRUST_DOMAIN_MISMATCH", valid["blocking_reasons"])
        self.assertIn("GATE_RUNTIME_TRUST_DOMAIN_MISMATCH", invalid["blocking_reasons"])
        self.assertEqual("NOT_READY", invalid["readiness"])

    def test_test_runtime_cannot_make_normal_q1_ready(self):
        subject = candidate("FORMING")
        packet = GateReviewConsumer.q1(
            subject, trusted_evidence_context=q1_context(subject), mode="SHADOW"
        )
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("GATE_RUNTIME_TRUST_DOMAIN_MISMATCH", packet["blocking_reasons"])

    def test_original_combined_q2_bypass_fails_closed(self):
        subject = candidate("INTENT_ACCEPTED")
        projection, binding, prototype, reconciliation, attention, context = q2_inputs(subject)
        for mode in ("SHADOW", "SHADOW_REPLAY"):
            packet = GateReviewConsumer.q2(
                subject,
                projection=projection,
                projection_binding=binding,
                prototype_evidence=prototype,
                reconciliation=reconciliation,
                attention_items=attention,
                trusted_evidence_context=context,
                mode=mode,
            )
            with self.subTest(mode=mode):
                self.assertEqual("NOT_READY", packet["readiness"])
                self.assertFalse(packet["transition_allowed"])
                self.assertIn("GATE_RUNTIME_TRUST_DOMAIN_MISMATCH", packet["blocking_reasons"])

    def test_shadow_runtime_cannot_enter_synthetic_mode(self):
        subject = candidate("FORMING")
        packet = GateReviewConsumer.q1(
            subject,
            trusted_evidence_context=initialize_shadow_runtime_gate_evidence_context(),
            mode="SYNTHETIC_SHADOW",
        )
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("GATE_RUNTIME_TRUST_DOMAIN_MISMATCH", packet["blocking_reasons"])

    def test_synthetic_mode_requires_explicit_test_context(self):
        packet = GateReviewConsumer.q1(candidate("FORMING"), mode="SYNTHETIC_SHADOW")
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("SYNTHETIC_GATE_EVIDENCE_CONTEXT_REQUIRED", packet["blocking_reasons"])

    def test_genuine_shadow_runtime_keeps_r5_exact_binding(self):
        self.assertEqual("READY_FOR_REVIEW", real_packet()["readiness"])
        accepted = real_q2_inputs()[2]
        for field, value in {
            "candidate_hash": "0" * 64,
            "decision_set_hash": "1" * 64,
            "finding_set_hash": "2" * 64,
            "support_index_hash": "3" * 64,
            "projection_run_id": "OTHER",
            "r5_tree_hash": "4" * 64,
            "lifecycle": "ACTIVE",
            "authority_level": "PRODUCT_AUTHORITY",
        }.items():
            altered = deepcopy(accepted); altered[field] = value; altered = rebind(altered)
            with self.subTest(field=field):
                self.assertEqual("NOT_READY", real_packet(binding=altered)["readiness"])

    def test_genuine_shadow_runtime_keeps_r6_exact_binding(self):
        accepted = real_q2_inputs()[3]
        trusted = initialize_shadow_runtime_gate_evidence_context().r6_composition
        mutations = {
            "runtime": lambda value: value.__setitem__("current_runtime_tree", "0" * 64),
            "artifact": lambda value: value["immutable_artifact"].__setitem__("tree_hash", "1" * 64),
            "manifest": lambda value: value["runtime_validation"].__setitem__("manifest_hash", "2" * 64),
            "trace": lambda value: value["runtime_validation"].__setitem__("trace_hash", "3" * 64),
            "reconciliation": lambda value: value["runtime_validation"].__setitem__("reconciliation_hash", "4" * 64),
            "browser": lambda value: value["runtime_validation"].__setitem__("browser_validation_hash", "5" * 64),
            "authority": lambda value: value.__setitem__("authority", "PRODUCT_AUTHORITY"),
        }
        for name, mutate in mutations.items():
            altered = deepcopy(accepted); mutate(altered); altered = rebind_r6(altered, trusted)
            with self.subTest(field=name):
                self.assertEqual("NOT_READY", real_packet(prototype=altered)["readiness"])


class RuntimeTrustDomainTransitionTests(unittest.TestCase):
    def test_synthetic_q1_and_q2_remain_testable_in_isolated_state(self):
        q1_subject = candidate("FORMING")
        q1_test_context = q1_context(q1_subject)
        q1_packet = GateReviewConsumer.q1(
            q1_subject,
            trusted_evidence_context=q1_test_context,
            mode="SYNTHETIC_SHADOW",
        )
        q1_result = ShadowGateTransitionRepository(
            q1_subject, trusted_evidence_context=q1_test_context
        ).apply(
            q1_packet,
            make_shadow_decision(q1_packet, decision_id="TD-Q1", outcome="ACCEPT", decided_at=NOW),
        )
        self.assertEqual("INTENT_ACCEPTED", q1_result["candidate"]["maturity"])

        q2_subject = candidate("INTENT_ACCEPTED")
        q2_packet, q2_test_context = synthetic_q2(q2_subject)
        q2_result = ShadowGateTransitionRepository(
            q2_subject, trusted_evidence_context=q2_test_context
        ).apply(
            q2_packet,
            make_shadow_decision(q2_packet, decision_id="TD-Q2", outcome="ACCEPT", decided_at=NOW),
        )
        self.assertEqual("DIRECTION_ACCEPTED", q2_result["candidate"]["maturity"])
        self.assertTrue(q2_result["completion_authorized"])
        self.assertFalse(q2_result["canonicalized"])

    def test_mode_tampering_rejects_before_mutation(self):
        subject = candidate("INTENT_ACCEPTED")
        packet, context = synthetic_q2(subject)
        tampered = deepcopy(packet)
        tampered["mode"] = "SHADOW"
        tampered = bind_packet(tampered)
        decision = make_shadow_decision(
            tampered, decision_id="TD-MODE-TAMPER", outcome="ACCEPT", decided_at=NOW
        )
        repo = ShadowGateTransitionRepository(subject, trusted_evidence_context=context)
        before = repo.state
        with self.assertRaisesRegex(TransitionRejected, "GATE_RUNTIME_TRUST_DOMAIN_MISMATCH"):
            repo.apply(tampered, decision)
        self.assertEqual(before, repo.state)

    def test_manually_ready_normal_packet_with_test_context_rejects(self):
        subject = candidate("INTENT_ACCEPTED")
        packet, context = synthetic_q2(subject)
        forged = deepcopy(packet)
        forged["mode"] = "SHADOW"
        forged["trace_anchors"]["execution_mode"] = "SHADOW"
        forged["readiness"] = "READY_FOR_REVIEW"
        forged["transition_allowed"] = True
        forged["blocking_reasons"] = []
        forged = bind_packet(forged)
        decision = make_shadow_decision(
            forged, decision_id="TD-FORGED-READY", outcome="ACCEPT", decided_at=NOW
        )
        repo = ShadowGateTransitionRepository(subject, trusted_evidence_context=context)
        before = repo.state
        with self.assertRaisesRegex(TransitionRejected, "GATE_RUNTIME_TRUST_DOMAIN_MISMATCH"):
            repo.apply(forged, decision)
        self.assertEqual(before, repo.state)

    def test_synthetic_packet_cannot_replay_in_runtime_repository(self):
        subject = candidate("INTENT_ACCEPTED")
        packet, _ = synthetic_q2(subject)
        decision = make_shadow_decision(
            packet, decision_id="TD-CROSS-REPLAY", outcome="ACCEPT", decided_at=NOW
        )
        repo = ShadowGateTransitionRepository(subject)
        before = repo.state
        with self.assertRaisesRegex(TransitionRejected, "GATE_RUNTIME_TRUST_DOMAIN_MISMATCH"):
            repo.apply(packet, decision)
        self.assertEqual(before, repo.state)

    def test_normal_packet_cannot_replay_in_test_repository(self):
        subject = candidate("FORMING")
        normal = GateReviewConsumer.q1(subject, mode="SHADOW")
        decision = make_shadow_decision(
            normal, decision_id="TD-NORMAL-IN-TEST", outcome="ACCEPT", decided_at=NOW
        )
        repo = ShadowGateTransitionRepository(
            subject, trusted_evidence_context=q1_context(subject)
        )
        with self.assertRaisesRegex(TransitionRejected, "GATE_RUNTIME_TRUST_DOMAIN_MISMATCH"):
            repo.apply(normal, decision)


class RuntimeTrustDomainSupportedApiTests(unittest.TestCase):
    def test_test_context_trust_marker_is_immutable(self):
        context = q1_context(candidate("FORMING"))
        with self.assertRaises(FrozenInstanceError):
            context.trust_domain = "SHADOW_RUNTIME"

    def test_serialized_context_cannot_create_runtime_trust(self):
        context = initialize_shadow_runtime_gate_evidence_context()
        serialized = {"context_id": context.context_id, "trust_domain": "SHADOW_RUNTIME"}
        with self.assertRaisesRegex(ValueError, "Untrusted Gate evidence context"):
            validate_trusted_gate_evidence_context(serialized)

    def test_runtime_factory_and_public_consumers_have_no_root_or_resolver_injection(self):
        runtime_parameters = set(
            inspect.signature(initialize_shadow_runtime_gate_evidence_context).parameters
        )
        q1_parameters = set(inspect.signature(GateReviewConsumer.q1).parameters)
        q2_parameters = set(inspect.signature(GateReviewConsumer.q2).parameters)
        forbidden = {"root", "path", "resolver", "provider", "filesystem_root"}
        self.assertFalse(runtime_parameters)
        self.assertFalse(forbidden & q1_parameters)
        self.assertFalse(forbidden & q2_parameters)

    def test_test_factory_always_issues_test_runtime(self):
        subject = candidate("FORMING")
        projection, binding, prototype, _, _, _ = q2_inputs(subject)
        prototype.pop("historical_run", None)
        prototype["runtime_validation"].pop("status", None)
        prototype["runtime_validation"].pop("surface_total", None)
        prototype.pop("binding_hash")
        prototype["binding_hash"] = canonical_hash(prototype)
        context = create_trusted_test_gate_evidence_context(
            binding,
            prototype,
            [{"decision_item_id": item["ref_id"], "sha256": item["sha256"]} for item in subject["decisions"]],
            test_runtime_id="TD-FACTORY",
        )
        self.assertEqual("TEST_RUNTIME", context.trust_domain)


if __name__ == "__main__":
    unittest.main()
