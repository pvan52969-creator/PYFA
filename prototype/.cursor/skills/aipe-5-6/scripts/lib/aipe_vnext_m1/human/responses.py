from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional, Tuple

from aipe_vnext_m1.contracts import ContractValidator
from aipe_vnext_m1.persistence import StoreConflict
from aipe_vnext_m1.runtime import AutomationRunResult, ExecutionContext, RuntimeAutomationController

from .manager import HumanGateManager


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


RECEIVED_EVENTS = {"CONTEXT_FORM": "HUMAN_INFORMATION_RECEIVED", "DECISION_CARD": "HUMAN_DECISION_RECEIVED",
                   "ACCEPTANCE_CARD": "HUMAN_ACCEPTANCE_RECEIVED"}
ROUTING_FIELDS = {"next_node", "resume_node", "target_node", "execute_node"}


def parse_human_response_literal(value: str) -> Tuple[str, Dict[str, Any]]:
    """Parse the minimal Human response vocabulary without accepting routing instructions."""
    normalized = value.strip()
    if normalized in {"ACCEPT", "REJECT"}:
        return normalized, {}
    prefix = "RETURN_WITH_NOTES"
    if normalized == prefix:
        return prefix, {"notes": ""}
    if normalized.startswith(prefix + ":"):
        return prefix, {"notes": normalized[len(prefix) + 1:].strip()}
    raise ValueError("UNSUPPORTED_HUMAN_RESPONSE_LITERAL")


def bind_human_response_literal(value: str, gate: Dict[str, Any], *, responder: str,
                                responded_at: Optional[str] = None,
                                response_id: Optional[str] = None) -> Dict[str, Any]:
    """Bind a literal decision to the active gate; routing remains runtime-owned."""
    decision, payload = parse_human_response_literal(value)
    return {
        "schema_version": "AIPE_HUMAN_RESPONSE_V1",
        "response_id": response_id or f"response-{uuid.uuid4().hex}",
        "gate_id": gate["gate_id"],
        "suspended_execution_id": gate["suspended_execution_id"],
        "decision": decision,
        "responder": responder,
        "responded_at": responded_at or _now(),
        "candidate_hashes": dict(gate.get("candidate_hashes", {})),
        "payload": payload,
    }


@dataclass(frozen=True)
class HumanResponseResult:
    status: str
    gate_id: str
    resumed: bool
    automation: Optional[AutomationRunResult] = None


class HumanResponseProcessor:
    def __init__(self, manager: HumanGateManager, controller: RuntimeAutomationController,
                 validator: ContractValidator, *,
                 commit_hook: Optional[Callable[[str], None]] = None) -> None:
        self.manager = manager
        self.dispatcher = manager.dispatcher
        self.controller = controller
        self.validator = validator
        self.commit_hook = commit_hook

    def _hook(self, stage: str) -> None:
        if self.commit_hook:
            self.commit_hook(stage)

    @staticmethod
    def _event_record(context: ExecutionContext, event_type: str, payload: Dict[str, Any], *,
                      event_id: Optional[str] = None, occurred_at: Optional[str] = None) -> Dict[str, Any]:
        return {
            "schema_version": "AIPE_RUNTIME_EVENT_V1", "event_id": event_id or uuid.uuid4().hex,
            "event_type": event_type, "occurred_at": occurred_at or _now(),
            "project_id": context.project_id, "profile": context.profile,
            "execution_id": context.execution_id, "correlation_id": context.correlation_id,
            "causation_id": context.causation_id, "graph_id": context.graph_id,
            "graph_version": context.graph_version, "node_id": context.current_node,
            "payload": payload, "evidence_refs": [],
        }

    def _event(self, context: ExecutionContext, event_type: str, payload: Dict[str, Any]) -> None:
        self.dispatcher.events.append(self._event_record(context, event_type, payload))

    @staticmethod
    def _resumable(decision: str) -> bool:
        return decision in {"ACCEPT", "ACCEPT_WITH_NOTES", "RETURN_WITH_NOTES", "REJECT",
                            "AUTHORIZE", "PROVIDE_INFORMATION"}

    @staticmethod
    def _target(graph: Dict[str, Any], gate: Dict[str, Any], decision: str) -> str:
        trigger = "HUMAN_RETURNED" if decision in {"RETURN_WITH_NOTES", "REJECT"} else "HUMAN_ACCEPTED"
        matches = [edge for edge in graph.get("edges", [])
                   if edge.get("from") == gate["resume_node"] and edge.get("on") == trigger]
        if len(matches) != 1:
            raise RuntimeError("HUMAN_RESUME_GRAPH_CARDINALITY")
        return matches[0]["to"]

    @staticmethod
    def _decision_fingerprint(response: Dict[str, Any], gate: Dict[str, Any]) -> str:
        material = {
            "gate_id": gate["gate_id"], "source_gate_revision": gate["revision"],
            "suspended_execution_id": gate["suspended_execution_id"],
            "graph_id": gate["graph_id"], "graph_version": gate["graph_version"],
            "candidate_hashes": response.get("candidate_hashes", {}),
            "decision": response.get("decision"), "payload": response.get("payload", {}),
        }
        encoded = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def _validate_contract(self, response: Dict[str, Any]) -> None:
        if ROUTING_FIELDS.intersection(response):
            raise ValueError("HUMAN_ROUTING_FIELDS_FORBIDDEN")
        validation = self.validator.validate("AIPE_HUMAN_RESPONSE_V1", response)
        if not validation.valid:
            raise ValueError("INVALID_HUMAN_RESPONSE:" + ";".join(validation.findings))
        for field in ("response_id", "suspended_execution_id"):
            if not response.get(field):
                raise ValueError(f"{field.upper()}_REQUIRED")

    def _validate_gate_binding(self, response: Dict[str, Any], gate: Dict[str, Any],
                               graph: Dict[str, Any]) -> None:
        if response["gate_id"] != gate["gate_id"]:
            raise ValueError("HUMAN_GATE_NOT_ACTIVE")
        if response["suspended_execution_id"] != gate.get("suspended_execution_id"):
            raise ValueError("STALE_HUMAN_RESPONSE_EXECUTION")
        if response["decision"] not in gate.get("allowed_decisions", []):
            raise ValueError("HUMAN_DECISION_NOT_ALLOWED")
        expected_hashes = gate.get("candidate_hashes", {})
        if expected_hashes and response.get("candidate_hashes", {}) != expected_hashes:
            raise ValueError("STALE_HUMAN_RESPONSE_CANDIDATE_HASH")
        if (gate.get("candidate_hash") and response.get("candidate_hash") is not None and
                response.get("candidate_hash") != gate.get("candidate_hash")):
            raise ValueError("STALE_HUMAN_RESPONSE_CANDIDATE_HASH")
        if (graph.get("graph_id") != gate.get("graph_id") or
                graph.get("graph_version") != gate.get("graph_version")):
            raise ValueError("HUMAN_RESUME_GRAPH_VERSION_MISMATCH")

    def _validate(self, response: Dict[str, Any], gate: Dict[str, Any], snapshot: Dict[str, Any],
                  graph: Dict[str, Any]) -> None:
        self._validate_contract(response)
        self._validate_gate_binding(response, gate, graph)
        if gate.get("status") != "OPEN":
            raise ValueError("HUMAN_GATE_NOT_ACTIVE")
        if snapshot.get("status") != "SUSPENDED" or snapshot.get("suspended_gate_ref") != gate["gate_id"]:
            raise ValueError("STALE_HUMAN_RESPONSE_SNAPSHOT")
        if gate.get("interaction_contract") == "CONTEXT_FORM" and response["decision"] in {
                "PROVIDE_INFORMATION", "ACCEPT"}:
            answers = response.get("payload", {}).get("answers", {})
            if not isinstance(answers, dict):
                raise ValueError("CONTEXT_FORM_ANSWERS_INVALID")
            missing = []
            for field in gate.get("card", {}).get("fields", []):
                value = answers.get(field.get("field_id"), field.get("value"))
                if field.get("required") and (value is None or (isinstance(value, str) and not value.strip())):
                    missing.append(field.get("field_id"))
            if missing:
                raise ValueError("CONTEXT_FORM_REQUIRED_FIELDS_MISSING:" + ",".join(missing))

    def _prepare(self, response: Dict[str, Any], gate: Dict[str, Any], graph: Dict[str, Any],
                 context: ExecutionContext) -> Dict[str, Any]:
        prepared_at = _now()
        fingerprint = self._decision_fingerprint(response, gate)
        commit_id = fingerprint[:24]
        value = {
            "schema_version": "AIPE_HUMAN_GATE_COMMIT_V1", "commit_id": commit_id,
            "gate_id": gate["gate_id"], "source_gate_revision": gate["revision"],
            "decision_fingerprint": fingerprint, "status": "PREPARED", "prepared_at": prepared_at,
            "target_node": self._target(graph, gate, response["decision"]),
            "response": response, "source_gate": gate,
            "event_ids": {
                "prepared": f"human-{commit_id}-prepared", "received": f"human-{commit_id}-received",
                "closed": f"human-{commit_id}-closed", "committed": f"human-{commit_id}-committed",
            },
            "context": {
                "project_id": context.project_id, "profile": context.profile,
                "execution_id": context.execution_id, "correlation_id": context.correlation_id,
                "causation_id": context.causation_id, "graph_id": context.graph_id,
                "graph_version": context.graph_version, "node_id": context.current_node,
            },
        }
        self.dispatcher.human_gate_commits.prepare(value)
        prepared = self.dispatcher.human_gate_commits.load(gate["gate_id"], gate["revision"])
        if prepared is None:
            raise RuntimeError("HUMAN_GATE_COMMIT_PREPARE_FAILED")
        self.dispatcher.events.append(self._event_record(
            context, "HUMAN_RESPONSE_COMMIT_PREPARED",
            {"gate_id": gate["gate_id"], "commit_id": commit_id},
            event_id=prepared["event_ids"]["prepared"], occurred_at=prepared_at,
        ))
        self._hook("PREPARED")
        return prepared

    def _commit_prepared(self, journal: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        frozen = journal["context"]
        context = replace(
            context,
            project_id=frozen["project_id"],
            profile=frozen["profile"],
            execution_id=frozen["execution_id"],
            correlation_id=frozen["correlation_id"],
            causation_id=frozen["causation_id"],
            graph_id=frozen["graph_id"],
            graph_version=frozen["graph_version"],
            current_node=frozen["node_id"],
        )
        response = journal["response"]
        gate = journal["source_gate"]
        occurred_at = journal["prepared_at"]
        response_path = self.dispatcher.human_responses.commit(response)
        self._hook("RESPONSE_COMMITTED")
        self.dispatcher.events.append(self._event_record(
            context, RECEIVED_EVENTS[gate["interaction_contract"]],
            {"gate_id": gate["gate_id"], "response_id": response["response_id"]},
            event_id=journal["event_ids"]["received"], occurred_at=occurred_at,
        ))
        self._hook("RECEIVED_EVENT_COMMITTED")
        closed = self.manager.close(
            context, gate, str(response_path), closed_at=occurred_at,
            event_id=journal["event_ids"]["closed"], occurred_at=occurred_at,
        )
        self._hook("GATE_CLOSED")
        snapshot = self.dispatcher.snapshots.load() or {}
        if snapshot.get("status") == "SUSPENDED" and snapshot.get("suspended_gate_ref") not in {
                None, gate["gate_id"]}:
            raise StoreConflict("HUMAN_GATE_COMMIT_SNAPSHOT_CONFLICT")
        ready = {
            "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1",
            "execution_id": journal["context"]["execution_id"], "graph_id": gate["graph_id"],
            "current_node": journal["target_node"], "status": "READY", "repair_round": 0,
            "updated_at": occurred_at, "human_response_ref": response["response_id"],
            "node_visits": snapshot.get("node_visits", {}),
            "edge_traversals": snapshot.get("edge_traversals", {}),
        }
        self.dispatcher.snapshots.save(ready)
        self._hook("SNAPSHOT_READY")
        self.dispatcher.events.append(self._event_record(
            context, "HUMAN_RESPONSE_COMMITTED",
            {"gate_id": gate["gate_id"], "commit_id": journal["commit_id"],
             "target_node": journal["target_node"]},
            event_id=journal["event_ids"]["committed"], occurred_at=occurred_at,
        ))
        self._hook("COMMITTED_EVENT_WRITTEN")
        self.dispatcher.human_gate_commits.mark_committed(
            gate["gate_id"], gate["revision"], journal["decision_fingerprint"], occurred_at,
        )
        self._hook("COMMIT_FINALIZED")
        return closed

    def _resume(self, response: Dict[str, Any], gate: Dict[str, Any], graph: Dict[str, Any],
                context_factory: Callable[[str, int], ExecutionContext], **run_kwargs: Any) -> HumanResponseResult:
        if (graph.get("graph_id") != gate.get("graph_id") or
                graph.get("graph_version") != gate.get("graph_version")):
            raise ValueError("HUMAN_RESUME_GRAPH_VERSION_MISMATCH")
        target = self._target(graph, gate, response["decision"])
        current_context = context_factory(gate["resume_node"], 0)
        receipt = self.dispatcher.resume_receipts.load(gate["gate_id"], response["response_id"])
        if receipt and receipt.get("response_id") != response["response_id"]:
            receipt = None
        if receipt and receipt.get("status") == "COMPLETED":
            return HumanResponseResult("IDEMPOTENT_REPLAY", gate["gate_id"], False)
        snapshot = self.dispatcher.snapshots.load() or {}
        if receipt and receipt.get("status") == "STARTED" and snapshot.get("status") in {
                "SUSPENDED", "BLOCKED", "COMPLETE"} and snapshot.get("current_node") != target:
            inferred = {"SUSPENDED": "HUMAN_REQUIRED", "BLOCKED": "BLOCKED", "COMPLETE": "TERMINAL"}[
                snapshot["status"]]
            automation = AutomationRunResult(inferred, snapshot.get("current_node", target), 0,
                                             "RECOVERED_POST_RESUME_STOP", None)
        else:
            ready = {
                "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1",
                "execution_id": context_factory(target, 0).execution_id, "graph_id": gate["graph_id"],
                "current_node": target, "status": "READY", "repair_round": 0, "updated_at": _now(),
                "human_response_ref": response["response_id"],
                "node_visits": snapshot.get("node_visits", {}),
                "edge_traversals": snapshot.get("edge_traversals", {}),
            }
            self.dispatcher.snapshots.save(ready)
            self.dispatcher.resume_receipts.save({
                "gate_id": gate["gate_id"], "response_id": response["response_id"], "status": "STARTED",
                "target_node": target, "updated_at": _now(),
            }, response_id=response["response_id"])
            self._event(current_context, "AUTO_RESUME_STARTED", {"gate_id": gate["gate_id"], "target": target})
            automation = self.controller.run_until_stop(context_factory(target, 0), graph,
                                                        context_factory, **run_kwargs)
        self.dispatcher.resume_receipts.save({
            "gate_id": gate["gate_id"], "response_id": response["response_id"], "status": "COMPLETED",
            "target_node": target, "result": automation.status, "updated_at": _now(),
        }, response_id=response["response_id"])
        self._event(current_context, "AUTO_RESUME_COMPLETED", {"gate_id": gate["gate_id"],
                                                                 "result": automation.status})
        return HumanResponseResult("AUTO_RESUMED", gate["gate_id"], True, automation)

    def _replay_journal(self, journal: Dict[str, Any], incoming: Dict[str, Any], graph: Dict[str, Any],
                        context_factory: Callable[[str, int], ExecutionContext],
                        **run_kwargs: Any) -> HumanResponseResult:
        response = journal["response"]
        gate = journal["source_gate"]
        self._validate_contract(incoming)
        self._validate_gate_binding(incoming, gate, graph)
        if self._decision_fingerprint(incoming, gate) != journal["decision_fingerprint"]:
            raise StoreConflict("HUMAN_GATE_DECISION_CONFLICT")
        context = context_factory(gate["resume_node"], 0)
        if journal.get("status") != "COMMITTED":
            self._commit_prepared(journal, context)
        receipt = self.dispatcher.resume_receipts.load(gate["gate_id"], response["response_id"])
        if receipt and receipt.get("response_id") != response["response_id"]:
            receipt = None
        if receipt and receipt.get("status") == "COMPLETED":
            return HumanResponseResult("IDEMPOTENT_REPLAY", gate["gate_id"], False)
        return self._resume(response, dict(gate, status="CLOSED"), graph, context_factory, **run_kwargs)

    def process(self, response: Dict[str, Any], graph: Dict[str, Any],
                context_factory: Callable[[str, int], ExecutionContext], **run_kwargs: Any) -> HumanResponseResult:
        response_id = response.get("response_id", "")
        existing = self.dispatcher.human_responses.load(response_id) if response_id else None
        if existing is not None and existing != response:
            raise StoreConflict("HUMAN_RESPONSE_ID_CONFLICT")
        active_gate = self.dispatcher.human_gates.load(response.get("gate_id", ""))
        source_revision = active_gate["revision"] if active_gate and active_gate.get("status") == "OPEN" else None
        journal = self.dispatcher.human_gate_commits.load(response.get("gate_id", ""), source_revision)
        if journal is not None:
            return self._replay_journal(journal, response, graph, context_factory, **run_kwargs)
        if existing is not None and active_gate and active_gate.get("status") == "OPEN":
            raise StoreConflict("HUMAN_RESPONSE_ID_REPLAYED_IN_NEW_GATE")
        gate = self.dispatcher.human_gates.load(response.get("gate_id", ""))
        if gate is None:
            raise ValueError("UNKNOWN_HUMAN_GATE")
        snapshot = self.dispatcher.snapshots.load() or {}
        context = context_factory(gate["resume_node"], 0)
        try:
            self._validate(response, gate, snapshot, graph)
        except ValueError as exc:
            event = "HUMAN_RESPONSE_STALE" if "STALE" in str(exc) else "HUMAN_RESPONSE_REJECTED"
            self._event(context, event, {"gate_id": gate["gate_id"], "reason": str(exc)})
            raise
        journal = self._prepare(response, gate, graph, context)
        closed = self._commit_prepared(journal, context)
        if not self._resumable(response["decision"]):
            return HumanResponseResult("HUMAN_RESPONSE_RECORDED", gate["gate_id"], False)
        return self._resume(response, closed, graph, context_factory, **run_kwargs)

    def resume_pending(self, gate_id: str, graph: Dict[str, Any],
                       context_factory: Callable[[str, int], ExecutionContext], **run_kwargs: Any) -> HumanResponseResult:
        active_gate = self.dispatcher.human_gates.load(gate_id)
        source_revision = active_gate["revision"] if active_gate and active_gate.get("status") == "OPEN" else None
        journal = self.dispatcher.human_gate_commits.load(gate_id, source_revision)
        if source_revision is not None and journal is None:
            raise ValueError("NO_PENDING_HUMAN_RESUME")
        if journal is not None:
            response = journal["response"]
            context = context_factory(journal["source_gate"]["resume_node"], 0)
            if journal.get("status") != "COMMITTED":
                self._commit_prepared(journal, context)
            gate = dict(journal["source_gate"], status="CLOSED")
        else:
            gate = self.dispatcher.human_gates.load(gate_id)
            if not gate or gate.get("status") != "CLOSED" or not gate.get("response_ref"):
                raise ValueError("NO_PENDING_HUMAN_RESUME")
            response_id = gate["response_ref"].rsplit("/", 1)[-1].removesuffix(".yaml")
            response = self.dispatcher.human_responses.load(response_id)
            if not response:
                raise ValueError("NO_RESUMABLE_RESPONSE")
        if not self._resumable(response["decision"]):
            raise ValueError("NO_RESUMABLE_RESPONSE")
        receipt = self.dispatcher.resume_receipts.load(gate_id)
        if receipt and receipt.get("status") == "COMPLETED":
            return HumanResponseResult("IDEMPOTENT_REPLAY", gate_id, False)
        return self._resume(response, gate, graph, context_factory, **run_kwargs)
