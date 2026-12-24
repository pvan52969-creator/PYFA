from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from aipe_vnext_m1.adapters import NodeAdapterRegistry, RecoveryPolicy
from aipe_vnext_m1.persistence import (ContextStore, EvidenceStore, EventStore, HumanGateCommitStore,
                                       HumanGateStore, HumanInteractionCommitStore,
                                       HumanInteractionResponseStore, HumanInteractionResumeReceiptStore,
                                       HumanInteractionStore, HumanResponseStore, ImmutableResultStore,
                                       ResumeReceiptStore, ReviewSurfaceStore, SnapshotStore)

from .context import ExecutionContext


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class DispatchOutcome:
    execution_id: str
    status: str
    result: Optional[Dict[str, Any]]
    result_ref: Optional[str]
    next_node_candidate: Optional[str]
    auto_transition_executed: bool = False


class RuntimeDispatcher:
    def __init__(self, storage_root: Path, adapters: NodeAdapterRegistry) -> None:
        self.root = storage_root
        self.adapters = adapters
        self.snapshots = SnapshotStore(storage_root)
        self.contexts = ContextStore(storage_root)
        self.results = ImmutableResultStore(storage_root)
        self.events = EventStore(storage_root)
        self.evidence = EvidenceStore(storage_root)
        self.human_gates = HumanGateStore(storage_root)
        self.human_responses = HumanResponseStore(storage_root)
        self.human_gate_commits = HumanGateCommitStore(storage_root)
        self.resume_receipts = ResumeReceiptStore(storage_root)
        self.human_interactions = HumanInteractionStore(storage_root)
        self.human_interaction_responses = HumanInteractionResponseStore(storage_root)
        self.human_interaction_commits = HumanInteractionCommitStore(storage_root)
        self.human_interaction_resume_receipts = HumanInteractionResumeReceiptStore(storage_root)
        self.review_surfaces = ReviewSurfaceStore(storage_root)

    def _event(self, context: ExecutionContext, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        event_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}-{uuid.uuid4().hex[:10]}"
        self.events.append({"schema_version": "AIPE_RUNTIME_EVENT_V1", "event_id": event_id,
                            "event_type": event_type, "occurred_at": _now(), "project_id": context.project_id,
                            "profile": context.profile, "execution_id": context.execution_id,
                            "correlation_id": context.correlation_id, "causation_id": context.causation_id,
                            "graph_id": context.graph_id, "graph_version": context.graph_version,
                            "node_id": context.current_node, "payload": payload or {}, "evidence_refs": []})

    def _snapshot(self, context: ExecutionContext, result: Dict[str, Any]) -> None:
        status = {"EXTERNAL_WAIT": "SUSPENDED", "BLOCKED": "BLOCKED", "TERMINAL": "COMPLETE"}.get(result["control_outcome"], "READY")
        current = self.snapshots.load() or {}
        value = {"schema_version": "AIPE_RUNTIME_SNAPSHOT_V1", "execution_id": context.execution_id,
                 "graph_id": context.graph_id, "current_node": context.current_node, "status": status,
                 "repair_round": result.get("repair_round", current.get("repair_round", 0)),
                 "updated_at": _now()}
        for key in ("security_remediation_round", "enhanced_security_decision",
                    "node_visits", "edge_traversals", "human_review_surface"):
            if key in current:
                value[key] = current[key]
        self.snapshots.save(value)
        self._event(context, "SNAPSHOT_UPDATED", {"status": status})

    def dispatch(self, context: ExecutionContext, adapter_id: str, next_node_candidate: Optional[str] = None) -> DispatchOutcome:
        adapter = self.adapters.resolve(adapter_id)
        self.contexts.commit(context.to_dict())
        snapshot = self.snapshots.load()
        if snapshot and snapshot.get("execution_id") == context.execution_id and snapshot.get("current_node") != context.current_node:
            raise RuntimeError("SNAPSHOT_CONTEXT_CONFLICT")
        committed = self.results.load(context.execution_id, context.attempt)
        started = self.events.has_type(context.execution_id, "NODE_STARTED")
        if committed:
            if committed.get("input_hashes") != context.input_hashes or committed.get("node_id") != context.current_node:
                raise RuntimeError("IDEMPOTENCY_INPUT_CONFLICT")
            self._event(context, "RECOVERY_STARTED", {"mode": "COMMITTED_RESULT_REPLAY"})
            self._snapshot(context, committed)
            self._event(context, "RECOVERY_COMPLETED", {"mode": "COMMITTED_RESULT_REPLAY"})
            return DispatchOutcome(context.execution_id, "REPLAYED", committed,
                                   str(self.results.path_for(context.execution_id, context.attempt)), next_node_candidate)
        if started and adapter.recovery_policy == RecoveryPolicy.NON_IDEMPOTENT:
            self._event(context, "RECOVERY_BLOCKED", {"reason": "AMBIGUOUS_NON_IDEMPOTENT_EXECUTION"})
            return DispatchOutcome(context.execution_id, "RECOVERY_AMBIGUOUS", None, None, next_node_candidate)
        if started:
            self._event(context, "RECOVERY_STARTED", {"mode": "SAFE_RETRY"})
        else:
            self._event(context, "NODE_STARTED", {"adapter_id": adapter_id, "attempt": context.attempt})
        try:
            adapter.validate_input(context)
            result = adapter.execute(context)
            adapter.validate_result(result)
            if result.get("execution_id") != context.execution_id or result.get("input_hashes") != context.input_hashes:
                raise RuntimeError("RESULT_CONTEXT_MISMATCH")
            result_path = self.results.commit(result, context.attempt)
            self._event(context, "RESULT_COMMITTED", {"result_ref": str(result_path)})
            for index, item in enumerate(result.get("machine_gate", {}).get("evidence", [])):
                record = {"schema_version": "AIPE_MACHINE_EVIDENCE_RECORD_V1", "evidence_id": item.get("evidence_id", f"{context.execution_id}-{index}"),
                          "execution_id": context.execution_id, "node_id": context.current_node, "check": item.get("check", "UNSPECIFIED"),
                          "input_hashes": context.input_hashes, "result": item.get("result", "PASS"), "repair_round": result.get("repair_round", 0),
                          "artifact_refs": item.get("artifact_refs", [])}
                self.evidence.register(record)
                self._event(context, "EVIDENCE_RECORDED", {"evidence_id": record["evidence_id"]})
            self._snapshot(context, result)
            self._event(context, "NODE_COMPLETED", {"business_result": result["business_result"], "control_outcome": result["control_outcome"]})
            if started:
                self._event(context, "RECOVERY_COMPLETED", {"mode": "SAFE_RETRY"})
            return DispatchOutcome(context.execution_id, "COMPLETED", result, str(result_path), next_node_candidate)
        except Exception as exc:
            self._event(context, "ERROR", {"error_type": type(exc).__name__, "message": str(exc)})
            raise
