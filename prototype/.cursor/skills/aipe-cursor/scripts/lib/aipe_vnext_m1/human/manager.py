from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Mapping, Optional

from aipe_vnext_m1.contracts import ContractValidator
from aipe_vnext_m1.runtime.context import ExecutionContext
from aipe_vnext_m1.runtime.dispatcher import RuntimeDispatcher

from .cards import normalize_card


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


REQUEST_EVENTS = {
    "CONTEXT_FORM": "HUMAN_INFORMATION_REQUESTED",
    "DECISION_CARD": "HUMAN_DECISION_REQUESTED",
    "ACCEPTANCE_CARD": "HUMAN_ACCEPTANCE_REQUESTED",
}


class HumanGateManager:
    def __init__(self, dispatcher: RuntimeDispatcher, validator: ContractValidator) -> None:
        self.dispatcher = dispatcher
        self.validator = validator

    def _event(self, context: ExecutionContext, event_type: str, payload: Dict[str, Any]) -> None:
        self.dispatcher.events.append({
            "schema_version": "AIPE_RUNTIME_EVENT_V1", "event_id": f"{uuid.uuid4().hex}",
            "event_type": event_type, "occurred_at": _now(), "project_id": context.project_id,
            "profile": context.profile, "execution_id": context.execution_id,
            "correlation_id": context.correlation_id, "causation_id": context.causation_id,
            "graph_id": context.graph_id, "graph_version": context.graph_version,
            "node_id": context.current_node, "payload": payload, "evidence_refs": [],
        })

    def create(self, context: ExecutionContext, *, gate_id: str, gate_type: str, reason: str,
               resume_node: str, card: Any, allowed_decisions: tuple,
               candidate_hashes: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
        current = self.dispatcher.human_gates.load(gate_id)
        revision = 1
        if current and current.get("status") == "OPEN":
            expected = {"suspended_execution_id": context.execution_id, "graph_id": context.graph_id,
                        "graph_version": context.graph_version, "resume_node": resume_node,
                        "candidate_hashes": dict(candidate_hashes or context.input_hashes)}
            if all(current.get(key) == value for key, value in expected.items()):
                return current
            superseded = dict(current, revision=current["revision"] + 1, status="SUPERSEDED", closed_at=_now())
            self.dispatcher.human_gates.append(superseded)
            revision = superseded["revision"] + 1
        elif current:
            revision = current["revision"] + 1
        rendered = normalize_card(card)
        hashes = dict(candidate_hashes or context.input_hashes)
        value: Dict[str, Any] = {
            "schema_version": "AIPE_HUMAN_GATE_V1", "gate_id": gate_id, "gate_type": gate_type,
            "reason": reason, "resume_node": resume_node, "interaction_contract": rendered["card_type"],
            "status": "OPEN", "suspended_execution_id": context.execution_id, "graph_id": context.graph_id,
            "graph_version": context.graph_version, "candidate_hashes": hashes,
            "allowed_decisions": list(allowed_decisions), "created_at": _now(), "revision": revision, "card": rendered,
        }
        if len(hashes) == 1:
            value["candidate_hash"] = next(iter(hashes.values()))
        validation = self.validator.validate("AIPE_HUMAN_GATE_V1", value)
        if not validation.valid:
            raise ValueError("INVALID_HUMAN_GATE:" + ";".join(validation.findings))
        path = self.dispatcher.human_gates.append(value)
        snapshot = self.dispatcher.snapshots.load() or {}
        self.dispatcher.snapshots.save({
            "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1", "execution_id": context.execution_id,
            "graph_id": context.graph_id, "current_node": context.current_node, "status": "SUSPENDED",
            "suspended_gate_ref": gate_id, "suspended_execution_id": context.execution_id,
            "suspension_reason": reason, "resume_node": resume_node,
            "repair_round": snapshot.get("repair_round", 0), "updated_at": _now(),
            "node_visits": snapshot.get("node_visits", {}), "edge_traversals": snapshot.get("edge_traversals", {}),
        })
        self._event(context, "HUMAN_GATE_CREATED", {"gate_id": gate_id, "gate_ref": str(path)})
        self._event(context, REQUEST_EVENTS[rendered["card_type"]], {"gate_id": gate_id})
        return value

    def create_from_result(self, context: ExecutionContext, specification: Dict[str, Any], **_: Any) -> Dict[str, Any]:
        required = ("gate_id", "gate_type", "reason", "resume_node", "card", "allowed_decisions")
        missing = [key for key in required if key not in specification]
        if missing:
            raise ValueError("HUMAN_GATE_SPECIFICATION_INCOMPLETE:" + ",".join(missing))
        return self.create(context, **{key: specification[key] for key in required},
                           candidate_hashes=specification.get("candidate_hashes"))

    def close(self, context: ExecutionContext, gate: Dict[str, Any], response_ref: str, *,
              closed_at: Optional[str] = None, event_id: Optional[str] = None,
              occurred_at: Optional[str] = None) -> Dict[str, Any]:
        current = self.dispatcher.human_gates.load(gate["gate_id"])
        if current and current.get("status") == "CLOSED":
            if current.get("response_ref") != response_ref:
                raise ValueError("HUMAN_GATE_ALREADY_CLOSED_WITH_DIFFERENT_RESPONSE")
            # A process can stop after the CLOSED gate revision is durable but
            # before its event is appended. Replaying the deterministic event
            # closes that recovery gap; EventStore keeps the append idempotent.
            if event_id:
                self.dispatcher.events.append({
                    "schema_version": "AIPE_RUNTIME_EVENT_V1", "event_id": event_id,
                    "event_type": "HUMAN_GATE_CLOSED", "occurred_at": occurred_at or current["closed_at"],
                    "project_id": context.project_id, "profile": context.profile,
                    "execution_id": context.execution_id, "correlation_id": context.correlation_id,
                    "causation_id": context.causation_id, "graph_id": context.graph_id,
                    "graph_version": context.graph_version, "node_id": context.current_node,
                    "payload": {"gate_id": gate["gate_id"], "response_ref": response_ref},
                    "evidence_refs": [],
                })
            return current
        if gate.get("status") != "OPEN" or current != gate:
            raise ValueError("HUMAN_GATE_NOT_OPEN")
        closed = dict(gate, revision=gate["revision"] + 1, status="CLOSED",
                      closed_at=closed_at or _now(), response_ref=response_ref)
        self.dispatcher.human_gates.append(closed)
        if event_id:
            self.dispatcher.events.append({
                "schema_version": "AIPE_RUNTIME_EVENT_V1", "event_id": event_id,
                "event_type": "HUMAN_GATE_CLOSED", "occurred_at": occurred_at or closed["closed_at"],
                "project_id": context.project_id, "profile": context.profile,
                "execution_id": context.execution_id, "correlation_id": context.correlation_id,
                "causation_id": context.causation_id, "graph_id": context.graph_id,
                "graph_version": context.graph_version, "node_id": context.current_node,
                "payload": {"gate_id": gate["gate_id"], "response_ref": response_ref},
                "evidence_refs": [],
            })
        else:
            self._event(context, "HUMAN_GATE_CLOSED", {"gate_id": gate["gate_id"],
                                                          "response_ref": response_ref})
        return closed
