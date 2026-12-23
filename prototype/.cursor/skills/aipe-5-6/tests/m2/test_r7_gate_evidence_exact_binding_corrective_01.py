from __future__ import annotations

import unittest
from copy import deepcopy

from aipe_vnext_m2.gates import GateReviewConsumer, ShadowGateTransitionRepository, TransitionRejected
from aipe_vnext_m2.gates.contracts import bind_packet, canonical_hash
from aipe_vnext_m2.gates.transition import make_shadow_decision
from tests.m2.r7_fixtures import candidate, q1_context, q2_inputs


NOW = "2026-08-31T12:00:00+08:00"


def _project_like(value: dict, template: dict) -> dict:
    result = {}
    for key, expected in template.items():
        actual = value.get(key)
        result[key] = _project_like(actual, expected) if isinstance(expected, dict) and isinstance(actual, dict) else actual
    return result


def _rebind(value: dict) -> dict:
    result = deepcopy(value)
    result.pop("binding_hash", None)
    result["binding_hash"] = canonical_hash(result)
    return result


def _rebind_r6(value: dict, trusted: dict) -> dict:
    result = deepcopy(value)
    projected = _project_like(result, trusted)
    projected.pop("binding_hash", None)
    result["binding_hash"] = canonical_hash(projected)
    return result


class Q1DecisionSemanticBindingCorrectiveTests(unittest.TestCase):
    def setUp(self):
        self.subject = candidate("FORMING")
        self.context = q1_context(self.subject)
        self.packet = GateReviewConsumer.q1(
            self.subject, trusted_evidence_context=self.context, mode="SYNTHETIC_SHADOW"
        )
        self.decision = make_shadow_decision(
            self.packet, decision_id="CORRECTIVE-Q1", outcome="ACCEPT", decided_at=NOW
        )

    def test_same_ids_and_hashes_transition(self):
        result = ShadowGateTransitionRepository(
            self.subject, trusted_evidence_context=self.context
        ).apply(self.packet, self.decision)
        self.assertEqual("INTENT_ACCEPTED", result["candidate"]["maturity"])

    def test_same_id_changed_semantic_hash_rejects_atomically(self):
        changed = deepcopy(self.subject)
        changed["decisions"][0]["sha256"] = "f" * 64
        repo = ShadowGateTransitionRepository(changed, trusted_evidence_context=self.context)
        before = repo.state
        with self.assertRaisesRegex(TransitionRejected, "DECISION_CONTENT_STALE"):
            repo.apply(self.packet, self.decision)
        self.assertEqual(before, repo.state)

    def test_missing_semantic_hash_is_not_transition_capable(self):
        incomplete = deepcopy(self.subject)
        incomplete["decisions"][0].pop("sha256")
        packet = GateReviewConsumer.q1(
            incomplete, trusted_evidence_context=self.context, mode="SYNTHETIC_SHADOW"
        )
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("FAIL_CLOSED_STALE_OR_INCOMPLETE_DECISION_BINDING", packet["blocking_reasons"])
        decision = make_shadow_decision(packet, decision_id="MISSING-HASH", outcome="ACCEPT", decided_at=NOW)
        with self.assertRaisesRegex(TransitionRejected, "PACKET_NOT_READY"):
            ShadowGateTransitionRepository(
                incomplete, trusted_evidence_context=self.context
            ).apply(packet, decision)

    def test_extra_or_missing_packet_binding_rejects(self):
        for operation in ("extra", "missing"):
            packet = deepcopy(self.packet)
            bindings = packet["trace_anchors"]["decision_item_bindings"]
            if operation == "extra":
                bindings.append({"decision_item_id": "EXTRA", "decision_semantic_hash": "e" * 64})
            else:
                bindings.pop()
            packet["trace_anchors"]["decision_content_set_hash"] = canonical_hash(bindings)
            packet = bind_packet(packet)
            decision = make_shadow_decision(packet, decision_id=f"BINDING-{operation}", outcome="ACCEPT", decided_at=NOW)
            with self.subTest(operation=operation), self.assertRaisesRegex(TransitionRejected, "DECISION_CONTENT_STALE"):
                ShadowGateTransitionRepository(
                    self.subject, trusted_evidence_context=self.context
                ).apply(packet, decision)


class ReviewedArtifactExactBindingCorrectiveTests(unittest.TestCase):
    def _assert_mutations_reject(self, subject, packet, context=None):
        expected = list(packet["review_artifact_refs"]) + list(packet["prototype_refs"])
        mutations = {
            "remove": expected[:-1],
            "replace": expected[:-1] + ["UNRELATED::ARTIFACT"],
            "add": expected + ["UNAUTHORIZED::ARTIFACT"],
        }
        for name, refs in mutations.items():
            decision = make_shadow_decision(packet, decision_id=f"REVIEW-{name}", outcome="ACCEPT", decided_at=NOW)
            decision["reviewed_artifact_refs"] = refs
            repo = ShadowGateTransitionRepository(subject, trusted_evidence_context=context)
            before = repo.state
            with self.subTest(name=name), self.assertRaisesRegex(
                TransitionRejected, "GATE_DECISION_REVIEWED_ARTIFACT_MISMATCH"
            ):
                repo.apply(packet, decision)
            self.assertEqual(before, repo.state)

    def test_q1_reviewed_artifacts_exact_match_required(self):
        subject = candidate("FORMING")
        context = q1_context(subject)
        self._assert_mutations_reject(
            subject,
            GateReviewConsumer.q1(
                subject, trusted_evidence_context=context, mode="SYNTHETIC_SHADOW"
            ),
            context,
        )

    def test_q2_reviewed_artifacts_exact_match_required(self):
        subject = candidate("INTENT_ACCEPTED")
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
        self._assert_mutations_reject(subject, packet, context)

    def test_reject_also_requires_provenance_validity(self):
        subject = candidate("FORMING")
        context = q1_context(subject)
        packet = GateReviewConsumer.q1(
            subject, trusted_evidence_context=context, mode="SYNTHETIC_SHADOW"
        )
        decision = make_shadow_decision(packet, decision_id="BAD-REJECT", outcome="REJECT", decided_at=NOW)
        decision["reviewed_artifact_refs"] = []
        with self.assertRaisesRegex(TransitionRejected, "GATE_DECISION_REVIEWED_ARTIFACT_MISMATCH"):
            ShadowGateTransitionRepository(
                subject, trusted_evidence_context=context
            ).apply(packet, decision)

    def test_duplicate_does_not_hide_reviewed_artifact_tampering(self):
        subject = candidate("FORMING")
        context = q1_context(subject)
        packet = GateReviewConsumer.q1(
            subject, trusted_evidence_context=context, mode="SYNTHETIC_SHADOW"
        )
        decision = make_shadow_decision(packet, decision_id="DUPLICATE", outcome="ACCEPT", decided_at=NOW)
        repo = ShadowGateTransitionRepository(subject, trusted_evidence_context=context)
        repo.apply(packet, decision)
        tampered = deepcopy(decision)
        tampered["reviewed_artifact_refs"] = ["UNRELATED"]
        with self.assertRaisesRegex(TransitionRejected, "GATE_DECISION_REVIEWED_ARTIFACT_MISMATCH"):
            repo.apply(packet, tampered)


class Q2AcceptedCompositionCorrectiveTests(unittest.TestCase):
    def setUp(self):
        self.subject = candidate("INTENT_ACCEPTED")
        (
            self.projection,
            self.binding,
            self.prototype,
            self.reconciliation,
            self.attention,
            self.context,
        ) = q2_inputs(self.subject)

    def packet(self, *, binding=None, prototype=None, context=True):
        return GateReviewConsumer.q2(
            self.subject,
            projection=self.projection,
            projection_binding=binding or self.binding,
            prototype_evidence=prototype or self.prototype,
            reconciliation=self.reconciliation,
            attention_items=self.attention,
            trusted_evidence_context=self.context if context else None,
            mode="SYNTHETIC_SHADOW",
        )

    def test_trusted_context_is_required(self):
        packet = self.packet(context=False)
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("TRUSTED_ACCEPTED_SOURCE_UNAVAILABLE", packet["blocking_reasons"])

    def test_r5_transition_relevant_fields_exact_match(self):
        mutations = {
            "candidate_hash": "c" * 64,
            "decision_set_hash": "d" * 64,
            "finding_set_hash": "e" * 64,
            "support_index_hash": "f" * 64,
            "projection_run_id": "PROJECTION::R5::OTHER",
            "r5_tree_hash": "0" * 64,
            "lifecycle": "ACTIVE",
            "authority_level": "PRODUCT_AUTHORITY",
        }
        for field_name, value in mutations.items():
            changed = deepcopy(self.binding)
            changed[field_name] = value
            changed = _rebind(changed)
            with self.subTest(field=field_name):
                self.assertEqual("NOT_READY", self.packet(binding=changed)["readiness"])

    def test_r5_binding_hash_tamper_is_not_ready(self):
        changed = deepcopy(self.binding)
        changed["binding_hash"] = "0" * 64
        packet = self.packet(binding=changed)
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("R5_BINDING_IDENTITY_INVALID", packet["blocking_reasons"])

    def test_r6_transition_relevant_fields_exact_match(self):
        mutations = (
            ("runtime_tree", lambda value: value.__setitem__("current_runtime_tree", "0" * 64)),
            ("artifact_tree", lambda value: value["immutable_artifact"].__setitem__("tree_hash", "1" * 64)),
            ("reconciliation", lambda value: value["runtime_validation"].__setitem__("reconciliation_hash", "2" * 64)),
            ("manifest", lambda value: value["runtime_validation"].__setitem__("manifest_hash", "3" * 64)),
            ("trace", lambda value: value["runtime_validation"].__setitem__("trace_hash", "4" * 64)),
        )
        trusted = self.context.r6_composition
        for name, mutate in mutations:
            changed = deepcopy(self.prototype)
            mutate(changed)
            changed = _rebind_r6(changed, trusted)
            with self.subTest(field=name):
                self.assertEqual("NOT_READY", self.packet(prototype=changed)["readiness"])

    def test_r6_binding_hash_tamper_is_not_ready(self):
        changed = deepcopy(self.prototype)
        changed["binding_hash"] = "0" * 64
        packet = self.packet(prototype=changed)
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("R6_EVIDENCE_BINDING_INVALID", packet["blocking_reasons"])

    def test_exact_accepted_compositions_remain_ready_and_transition(self):
        packet = self.packet()
        self.assertEqual("READY_FOR_REVIEW", packet["readiness"])
        decision = make_shadow_decision(packet, decision_id="CORRECTIVE-Q2", outcome="ACCEPT", decided_at=NOW)
        result = ShadowGateTransitionRepository(
            self.subject, trusted_evidence_context=self.context
        ).apply(packet, decision)
        self.assertEqual("DIRECTION_ACCEPTED", result["candidate"]["maturity"])
        self.assertTrue(result["completion_authorized"])
        self.assertFalse(result["canonicalized"])


if __name__ == "__main__":
    unittest.main()
