"""Isolated, non-active state transition simulation for R7-A."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from .contracts import DECISION_SCHEMA, canonical_hash, validate_packet_integrity
from .evidence import (
    GateEvidenceBindingVerifier,
    TrustedGateEvidenceContext,
    initialize_shadow_runtime_gate_evidence_context,
    resolve_gate_runtime_trust,
)


class TransitionRejected(ValueError):
    pass


class ShadowGateTransitionRepository:
    """In-memory repository with exact binding and idempotent decision commits."""

    def __init__(
        self,
        candidate: Mapping[str, Any],
        *,
        trusted_evidence_context: TrustedGateEvidenceContext | None = None,
    ):
        self._candidate = deepcopy(dict(candidate))
        self._decisions: dict[str, dict[str, Any]] = {}
        self._completion_authorized = False
        self._canonicalized = False
        self._trusted_evidence_context = (
            trusted_evidence_context
            if trusted_evidence_context is not None
            else initialize_shadow_runtime_gate_evidence_context()
        )

    @property
    def state(self) -> dict[str, Any]:
        return {
            "candidate": deepcopy(self._candidate),
            "completion_authorized": self._completion_authorized,
            "canonicalized": self._canonicalized,
            "committed_shadow_decision_ids": sorted(self._decisions),
        }

    def apply(self, packet: Mapping[str, Any], decision: Mapping[str, Any]) -> dict[str, Any]:
        decision_id = str(decision.get("decision_id", ""))
        if not decision_id or decision.get("schema_version") != DECISION_SCHEMA:
            raise TransitionRejected("INVALID_SHADOW_DECISION_CONTRACT")
        if decision.get("authority_class") != "NON_AUTHORITATIVE" or decision.get("activation_state") != "NOT_ACTIVE":
            raise TransitionRejected("REAL_GATE_DECISION_FORBIDDEN")
        if not validate_packet_integrity(packet):
            raise TransitionRejected("PACKET_INTEGRITY_INVALID")
        try:
            runtime_context = resolve_gate_runtime_trust(
                str(packet.get("mode", "")), self._trusted_evidence_context
            )
        except ValueError as exc:
            raise TransitionRejected(str(exc)) from exc
        anchors = packet.get("trace_anchors", {})
        if (
            anchors.get("execution_mode") != packet.get("mode")
            or anchors.get("evidence_trust_domain") != runtime_context.trust_domain
        ):
            raise TransitionRejected("PACKET_RUNTIME_TRUST_BINDING_STALE")
        evidence_verifier = GateEvidenceBindingVerifier(runtime_context)
        if packet.get("readiness") != "READY_FOR_REVIEW":
            raise TransitionRejected("PACKET_NOT_READY")
        if not packet.get("transition_allowed"):
            raise TransitionRejected("PACKET_TRANSITION_FORBIDDEN")
        if packet.get("mode") == "SHADOW_REPLAY":
            raise TransitionRejected("REPLAY_PACKET_CANNOT_TRANSITION")
        current_ref = {
            "candidate_id": self._candidate["candidate_id"],
            "candidate_version": self._candidate["candidate_version"],
            "candidate_hash": self._candidate["candidate_hash"],
        }
        if packet.get("candidate_ref") != current_ref or decision.get("candidate_ref") != current_ref:
            raise TransitionRejected("CANDIDATE_BINDING_STALE")
        if decision.get("packet_hash") != packet.get("packet_hash"):
            raise TransitionRejected("PACKET_BINDING_STALE")
        current_decisions = sorted(str(item["ref_id"]) for item in self._candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION")
        if packet.get("trace_anchors", {}).get("decision_set_hash") != canonical_hash(current_decisions):
            raise TransitionRejected("DECISION_SET_STALE")
        try:
            evidence_verifier.validate_packet_freshness(self._candidate, packet)
            evidence_verifier.validate_decision_reviewed_artifacts(packet, decision)
        except ValueError as exc:
            raise TransitionRejected(str(exc)) from exc
        gate_id = packet.get("gate_id")
        if decision.get("gate_id") != gate_id:
            raise TransitionRejected("GATE_BINDING_INVALID")
        if decision_id in self._decisions:
            if canonical_hash(self._decisions[decision_id]) != canonical_hash(decision):
                raise TransitionRejected("DECISION_ID_COLLISION")
            return {"status": "DUPLICATE_NO_OP", **self.state}
        outcome = decision.get("outcome")
        maturity = self._candidate.get("maturity")
        if outcome != "ACCEPT":
            if outcome not in {"REJECT", "ADJUST", "RETURN", "REVISE"}:
                raise TransitionRejected("UNSUPPORTED_OUTCOME")
            self._decisions[decision_id] = deepcopy(dict(decision))
            return {"status": f"{outcome}_NO_ADVANCE", **self.state}
        if gate_id == "HG-Q1" and maturity == "FORMING":
            self._candidate["maturity"] = "INTENT_ACCEPTED"
        elif gate_id == "HG-Q2" and maturity == "INTENT_ACCEPTED":
            self._candidate["maturity"] = "DIRECTION_ACCEPTED"
            self._completion_authorized = True
        else:
            raise TransitionRejected("INVALID_GATE_ORDER_OR_MATURITY")
        self._decisions[decision_id] = deepcopy(dict(decision))
        return {"status": "SHADOW_TRANSITION_APPLIED", **self.state}


def make_shadow_decision(
    packet: Mapping[str, Any], *, decision_id: str, outcome: str, decided_at: str,
    provenance: str = "R7_SYNTHETIC_SHADOW_VALIDATION",
) -> dict[str, Any]:
    return {
        "schema_version": DECISION_SCHEMA,
        "decision_id": decision_id,
        "gate_id": packet["gate_id"],
        "candidate_ref": deepcopy(packet["candidate_ref"]),
        "packet_hash": packet["packet_hash"],
        "reviewed_artifact_refs": list(packet["review_artifact_refs"]) + list(packet["prototype_refs"]),
        "outcome": outcome,
        "decided_at": decided_at,
        "provenance": provenance,
        "authority_class": "NON_AUTHORITATIVE",
        "activation_state": "NOT_ACTIVE",
    }
