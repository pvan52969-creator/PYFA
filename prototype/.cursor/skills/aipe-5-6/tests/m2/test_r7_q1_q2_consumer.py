from __future__ import annotations

import unittest
from copy import deepcopy

from aipe_vnext_m2.gates import (
    create_trusted_test_gate_evidence_context,
    GateReviewConsumer,
    ShadowGateTransitionRepository,
    TransitionRejected,
)
from aipe_vnext_m2.gates.contracts import canonical_hash, validate_packet_integrity
from aipe_vnext_m2.gates.transition import make_shadow_decision
from tests.m2.r7_fixtures import candidate, q1_context, q2_inputs


NOW = "2026-08-31T00:00:00+08:00"


class Q1PacketTests(unittest.TestCase):
    def test_a1_to_a7_q1_packet_is_intent_focused(self):
        subject = candidate()
        packet = GateReviewConsumer.q1(
            subject, trusted_evidence_context=q1_context(subject), mode="SYNTHETIC_SHADOW"
        )
        review = packet["human_review"]
        self.assertEqual("READY_FOR_REVIEW", packet["readiness"])
        self.assertTrue(review["goal"])
        self.assertEqual(["申请", "评审"], review["scope"])
        self.assertEqual(["学生", "评审者"], review["core_actors"])
        self.assertTrue(review["working_assumptions"])
        self.assertNotIn("prototype_evidence", review)
        self.assertEqual(["ATTENTION::INTENT"], packet["attention_refs"])
        self.assertTrue(validate_packet_integrity(packet))

    def test_q1_wrong_maturity_not_ready(self):
        subject = candidate("INTENT_ACCEPTED")
        packet = GateReviewConsumer.q1(subject, trusted_evidence_context=q1_context(subject), mode="SYNTHETIC_SHADOW")
        self.assertEqual("NOT_READY", packet["readiness"])
        self.assertIn("Q1_REQUIRES_FORMING_CANDIDATE", packet["blocking_reasons"])


class Q1TransitionTests(unittest.TestCase):
    def setUp(self):
        self.subject = candidate()
        self.evidence_context = q1_context(self.subject)
        self.packet = GateReviewConsumer.q1(
            self.subject,
            trusted_evidence_context=self.evidence_context,
            mode="SYNTHETIC_SHADOW",
        )

    def decision(self, outcome="ACCEPT", decision_id="D-Q1"):
        return make_shadow_decision(self.packet, decision_id=decision_id, outcome=outcome, decided_at=NOW)

    def test_b1_accept_advances_to_intent_accepted(self):
        result = ShadowGateTransitionRepository(
            self.subject, trusted_evidence_context=self.evidence_context
        ).apply(self.packet, self.decision())
        self.assertEqual("INTENT_ACCEPTED", result["candidate"]["maturity"])

    def test_b2_reject_does_not_advance(self):
        result = ShadowGateTransitionRepository(
            self.subject, trusted_evidence_context=self.evidence_context
        ).apply(self.packet, self.decision("REJECT"))
        self.assertEqual("FORMING", result["candidate"]["maturity"])

    def test_b3_stale_packet_cannot_transition(self):
        changed_subject = deepcopy(self.subject)
        changed_subject["candidate_version"] = 2
        changed_subject["candidate_hash"] = canonical_hash(changed_subject)
        with self.assertRaisesRegex(TransitionRejected, "CANDIDATE_BINDING_STALE"):
            ShadowGateTransitionRepository(
                changed_subject, trusted_evidence_context=self.evidence_context
            ).apply(self.packet, self.decision())

    def test_b4_duplicate_accept_is_idempotent(self):
        repo = ShadowGateTransitionRepository(
            self.subject, trusted_evidence_context=self.evidence_context
        )
        decision = self.decision()
        repo.apply(self.packet, decision)
        result = repo.apply(self.packet, decision)
        self.assertEqual("DUPLICATE_NO_OP", result["status"])
        self.assertEqual(1, len(result["committed_shadow_decision_ids"]))


class Q2PacketTests(unittest.TestCase):
    def setUp(self):
        self.subject = candidate("INTENT_ACCEPTED")
        self.inputs = q2_inputs(self.subject)

    def packet(self):
        projection, binding, prototype, reconciliation, attention, context = self.inputs
        return GateReviewConsumer.q2(
            self.subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation,
            attention_items=attention, trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )

    def test_c1_to_c6_q2_packet_separates_authority_and_variation(self):
        packet = self.packet()
        review = packet["human_review"]
        self.assertEqual("READY_FOR_REVIEW", packet["readiness"])
        self.assertEqual("PASS", review["prototype_evidence"]["status"])
        self.assertEqual(sorted(x["ref_id"] for x in self.subject["decisions"]), packet["decision_refs"])
        self.assertEqual(1, review["prototype_variation"]["prototype_only_count"])
        self.assertEqual("供 Human 判断的非权威审阅主题", review["review_topics"][0]["性质"])
        self.assertTrue(validate_packet_integrity(packet))

    def test_q2_forming_candidate_not_ready(self):
        forming = candidate("FORMING")
        projection, binding, prototype, reconciliation, attention, context = q2_inputs(forming)
        packet = GateReviewConsumer.q2(
            forming, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation, attention_items=attention,
            trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )
        self.assertIn("Q2_REQUIRES_INTENT_ACCEPTED", packet["blocking_reasons"])

    def test_e3_stale_projection_not_ready(self):
        projection, binding, prototype, reconciliation, attention, context = self.inputs
        binding = {**binding, "candidate_hash": "0" * 64}
        packet = GateReviewConsumer.q2(
            self.subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation, attention_items=attention,
            trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )
        self.assertIn("R5_PROJECTION_STALE", packet["blocking_reasons"])

    def test_e4_stale_prototype_not_ready(self):
        projection, binding, prototype, reconciliation, attention, context = self.inputs
        prototype = deepcopy(prototype)
        prototype["candidate_ref"]["candidate_hash"] = "0" * 64
        packet = GateReviewConsumer.q2(
            self.subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation, attention_items=attention,
            trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )
        self.assertIn("R6_PROTOTYPE_STALE", packet["blocking_reasons"])

    def test_e5_material_semantic_conflict_not_ready(self):
        projection, binding, prototype, reconciliation, attention, context = self.inputs
        reconciliation = deepcopy(reconciliation)
        reconciliation["entries"] = [{"category": "SEMANTIC_CONFLICT", "semantic_impact": "MATERIAL"}]
        packet = GateReviewConsumer.q2(
            self.subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation, attention_items=attention,
            trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )
        self.assertIn("MATERIAL_SEMANTIC_CONFLICT", packet["blocking_reasons"])

    def test_decision_semantic_set_change_makes_r5_stale(self):
        projection, binding, prototype, reconciliation, attention, context = self.inputs
        packet = GateReviewConsumer.q2(
            self.subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation, attention_items=attention,
            accepted_decision_content=[{"id": "changed", "statement": "changed"}],
            trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )
        self.assertIn("R5_DECISION_SET_STALE", packet["blocking_reasons"])

    def test_incomplete_r6_evidence_composition_not_ready(self):
        projection, binding, prototype, reconciliation, attention, context = self.inputs
        prototype = deepcopy(prototype)
        prototype.pop("immutable_artifact")
        packet = GateReviewConsumer.q2(
            self.subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation, attention_items=attention,
            trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )
        self.assertIn("R6_IMMUTABLE_ARTIFACT_BINDING_MISSING", packet["blocking_reasons"])


class Q2TransitionAndAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.subject = candidate("INTENT_ACCEPTED")
        projection, binding, prototype, reconciliation, attention, context = q2_inputs(self.subject)
        self.evidence_context = context
        self.packet = GateReviewConsumer.q2(
            self.subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation,
            attention_items=attention, trusted_evidence_context=context,
            mode="SYNTHETIC_SHADOW",
        )

    def decision(self, outcome="ACCEPT"):
        return make_shadow_decision(self.packet, decision_id="D-Q2", outcome=outcome, decided_at=NOW)

    def test_d1_to_d3_q2_accepts_direction_and_authorizes_completion_only(self):
        result = ShadowGateTransitionRepository(
            self.subject, trusted_evidence_context=self.evidence_context
        ).apply(self.packet, self.decision())
        self.assertEqual("DIRECTION_ACCEPTED", result["candidate"]["maturity"])
        self.assertTrue(result["completion_authorized"])
        self.assertFalse(result["canonicalized"])
        self.assertNotIn("prototype_choices", result["candidate"])
        self.assertNotIn("critic_recommendations", result["candidate"])

    def test_d4_reject_does_not_authorize_completion(self):
        result = ShadowGateTransitionRepository(
            self.subject, trusted_evidence_context=self.evidence_context
        ).apply(self.packet, self.decision("REJECT"))
        self.assertEqual("INTENT_ACCEPTED", result["candidate"]["maturity"])
        self.assertFalse(result["completion_authorized"])

    def test_d5_q2_cannot_skip_q1(self):
        forming = candidate("FORMING")
        with self.assertRaisesRegex(TransitionRejected, "CANDIDATE_BINDING_STALE|PACKET_NOT_READY"):
            ShadowGateTransitionRepository(
                forming, trusted_evidence_context=self.evidence_context
            ).apply(self.packet, self.decision())

    def test_f1_to_f5_sources_and_packet_remain_non_authoritative(self):
        self.assertEqual("DERIVED_NON_AUTHORITATIVE_VIEW", self.packet["authority_class"])
        self.assertFalse(self.packet["effects"]["candidate_mutated"])
        self.assertFalse(self.packet["effects"]["decision_created"])
        self.assertIn("不是规格或产品权威", self.packet["human_review"]["prototype_evidence"]["role"])

    def test_test_runtime_cannot_create_shadow_replay_packet(self):
        replay_subject = candidate("DIRECTION_ACCEPTED")
        projection, binding, prototype, reconciliation, attention, context = q2_inputs(replay_subject)
        replay_packet = GateReviewConsumer.q2(
            replay_subject, projection=projection, projection_binding=binding,
            prototype_evidence=prototype, reconciliation=reconciliation,
            attention_items=attention, trusted_evidence_context=context, mode="SHADOW_REPLAY",
        )
        self.assertEqual("NOT_READY", replay_packet["readiness"])
        self.assertIn("GATE_RUNTIME_TRUST_DOMAIN_MISMATCH", replay_packet["blocking_reasons"])
        decision = make_shadow_decision(replay_packet, decision_id="REPLAY", outcome="ACCEPT", decided_at=NOW)
        with self.assertRaisesRegex(TransitionRejected, "GATE_RUNTIME_TRUST_DOMAIN_MISMATCH"):
            ShadowGateTransitionRepository(
                replay_subject, trusted_evidence_context=context
            ).apply(replay_packet, decision)

    def test_old_accept_cannot_replay_when_decision_content_changes(self):
        changed_bindings = self.evidence_context.accepted_decision_bindings
        changed_bindings[0]["decision_semantic_hash"] = "f" * 64
        changed_context = create_trusted_test_gate_evidence_context(
            self.evidence_context.r5_binding,
            self.evidence_context.r6_composition,
            changed_bindings,
            test_runtime_id="R7_CHANGED_ACCEPTED_DECISION_SOURCE",
        )
        with self.assertRaisesRegex(TransitionRejected, "DECISION_CONTENT_STALE"):
            ShadowGateTransitionRepository(
                self.subject, trusted_evidence_context=changed_context
            ).apply(self.packet, self.decision())


if __name__ == "__main__":
    unittest.main()
