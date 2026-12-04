from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple

from aipe_vnext_m1.authorization import AuthorizedEnvelopeGuard, ProtectedBoundaryGuard, ProtectedBoundaryViolation
from aipe_vnext_m1.gaps import ControlOutcomeResolver, GapClassifier
from aipe_vnext_m1.gates import MachineGateRegistry
from aipe_vnext_m1.repairs import RepairRequest, RepairResult, RepairerRegistry

from .context import ExecutionContext
from .dispatcher import RuntimeDispatcher


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class AutomationRunResult:
    status: str
    current_node: str
    executed_nodes: int
    stop_reason: str
    last_result: Optional[Dict[str, Any]]


class RuntimeAutomationController:
    """Bounded graph controller layered on top of the P2 one-node dispatcher."""

    def __init__(self, dispatcher: RuntimeDispatcher, gates: MachineGateRegistry,
                 repairs: RepairerRegistry, *, max_nodes_per_invocation: int = 50,
                 human_gate_handler: Optional[Callable[..., Any]] = None,
                 human_interaction_handler: Optional[Callable[..., Any]] = None) -> None:
        if max_nodes_per_invocation < 1:
            raise ValueError("INVALID_NODE_BUDGET")
        self.dispatcher = dispatcher
        self.gates = gates
        self.repairs = repairs
        self.max_nodes = max_nodes_per_invocation
        self.classifier = GapClassifier()
        self.outcomes = ControlOutcomeResolver()
        self.envelopes = AuthorizedEnvelopeGuard()
        self.human_gate_handler = human_gate_handler
        self.human_interaction_handler = human_interaction_handler

    def bind_human_gate_handler(self, handler: Callable[..., Any]) -> None:
        """Attach the profile-neutral gate persistence hook after construction."""
        self.human_gate_handler = handler

    def bind_human_interaction_handler(self, handler: Callable[..., Any]) -> None:
        self.human_interaction_handler = handler

    def _event(self, context: ExecutionContext, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        self.dispatcher.events.append({
            "schema_version": "AIPE_RUNTIME_EVENT_V1",
            "event_id": f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}-{uuid.uuid4().hex[:10]}",
            "event_type": event_type,
            "occurred_at": _now(),
            "project_id": context.project_id,
            "profile": context.profile,
            "execution_id": context.execution_id,
            "correlation_id": context.correlation_id,
            "causation_id": context.causation_id,
            "graph_id": context.graph_id,
            "graph_version": context.graph_version,
            "node_id": context.current_node,
            "payload": payload or {},
            "evidence_refs": [],
        })

    def _save_state(self, context: ExecutionContext, status: str, *, reason: str = "",
                    repair_round: int = 0, next_node: str = "", node_visits: Counter = None,
                    edge_traversals: Counter = None) -> None:
        current = self.dispatcher.snapshots.load() or {}
        record: Dict[str, Any] = {
            "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1",
            "execution_id": context.execution_id,
            "graph_id": context.graph_id,
            "current_node": context.current_node,
            "status": status,
            "repair_round": repair_round,
            "updated_at": _now(),
            "node_visits": dict(node_visits or {}),
            "edge_traversals": dict(edge_traversals or {}),
        }
        if reason:
            record["suspension_reason"] = reason
        if next_node:
            record["next_node"] = next_node
        for key in ("security_remediation_round", "enhanced_security_decision", "human_review_surface"):
            if key in current:
                record[key] = current[key]
        self.dispatcher.snapshots.save(record)

    def _stop(self, context: ExecutionContext, status: str, reason: str, executed: int,
              result: Optional[Dict[str, Any]], visits: Counter, traversals: Counter) -> AutomationRunResult:
        snapshot_status = "SUSPENDED" if status in {"HUMAN_REQUIRED", "EXTERNAL_WAIT"} else status
        if snapshot_status not in {"BLOCKED", "COMPLETE", "SUSPENDED"}:
            snapshot_status = "BLOCKED"
        self._save_state(context, snapshot_status, reason=reason, node_visits=visits, edge_traversals=traversals)
        if status == "HUMAN_REQUIRED" and result and result.get("human_gate"):
            # P1-P3 callers remain valid without a persistence adapter. Profiles
            # that require durable human gates bind the adapter explicitly.
            if self.human_gate_handler is not None:
                self.human_gate_handler(context, result["human_gate"], node_visits=visits,
                                        edge_traversals=traversals)
        elif status == "HUMAN_REQUIRED" and result and result.get("human_interaction"):
            if self.human_interaction_handler is not None:
                self.human_interaction_handler(
                    context, result["human_interaction"], node_visits=visits,
                    edge_traversals=traversals,
                )
        self._event(context, "EXECUTION_SUSPENDED", {"status": status, "reason": reason})
        return AutomationRunResult(status, context.current_node, executed, reason, result)

    @staticmethod
    def _node_map(graph: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        return {node["node_id"]: node for node in graph.get("nodes", [])}

    @staticmethod
    def _resolve_edge(graph: Dict[str, Any], source: str, trigger: str) -> Dict[str, Any]:
        matches = [edge for edge in graph.get("edges", []) if edge.get("from") == source and edge.get("on") == trigger]
        if len(matches) != 1:
            raise RuntimeError(f"GRAPH_TRANSITION_CARDINALITY:{source}:{trigger}:{len(matches)}")
        return matches[0]

    def _run_gate(self, gate_id: str, context: ExecutionContext, result: Dict[str, Any]) -> Tuple[Dict[str, Any], ...]:
        self._event(context, "MACHINE_GATE_STARTED", {"gate_id": gate_id})
        gate_result = self.gates.run(gate_id, context, result)
        evidence_id = f"{context.execution_id}-{gate_id}-{result.get('repair_round', 0)}"
        record = {
            "schema_version": "AIPE_MACHINE_EVIDENCE_RECORD_V1",
            "evidence_id": evidence_id,
            "execution_id": context.execution_id,
            "node_id": context.current_node,
            "check": gate_id,
            "input_hashes": context.input_hashes,
            "result": gate_result.status,
            "repair_round": result.get("repair_round", 0),
            "artifact_refs": list(gate_result.evidence.get("artifact_refs", ())),
        }
        self.dispatcher.evidence.register(record)
        self._event(context, "MACHINE_GATE_COMPLETED", {"gate_id": gate_id, "status": gate_result.status,
                                                         "evidence_id": evidence_id})
        if gate_result.status == "PASS":
            return ()
        if gate_result.status == "NOT_RUN":
            return ({"code": "MACHINE_GATE_NOT_RUN"},)
        return (gate_result.gap or {"code": "MACHINE_GATE_FAILURE"},)

    def run_until_stop(self, initial_context: ExecutionContext, graph: Dict[str, Any],
                       context_factory: Callable[[str, int], ExecutionContext], *,
                       envelope: Optional[Dict[str, Any]] = None, expected_baseline_hash: str = "",
                       requested_scope: Optional[Mapping[str, Iterable[str]]] = None,
                       requested_deltas: Iterable[str] = (),
                       protected_paths: Optional[Mapping[str, Path]] = None) -> AutomationRunResult:
        nodes = self._node_map(graph)
        if initial_context.current_node not in nodes:
            return AutomationRunResult("BLOCKED", initial_context.current_node, 0, "UNKNOWN_START_NODE", None)
        snapshot = self.dispatcher.snapshots.load()
        visits = Counter(snapshot.get("node_visits", {}) if snapshot and snapshot.get("graph_id") == initial_context.graph_id else {})
        traversals = Counter(snapshot.get("edge_traversals", {}) if snapshot and snapshot.get("graph_id") == initial_context.graph_id else {})
        if snapshot and snapshot.get("graph_id") == initial_context.graph_id and snapshot.get("status") in {"SUSPENDED", "BLOCKED"}:
            return AutomationRunResult(snapshot["status"], snapshot["current_node"], 0,
                                       snapshot.get("suspension_reason", "SUSPENDED_EXECUTION_REQUIRES_EXPLICIT_RESUME"), None)
        context = initial_context
        if snapshot and snapshot.get("graph_id") == initial_context.graph_id and snapshot.get("status") == "READY":
            context = context_factory(snapshot["current_node"], snapshot.get("repair_round", 0))
        repair_rounds: Counter = Counter()
        executed = 0
        last_result: Optional[Dict[str, Any]] = None
        while executed < self.max_nodes:
            node = nodes.get(context.current_node)
            if not node:
                return self._stop(context, "BLOCKED", "GRAPH_NODE_NOT_FOUND", executed, last_result, visits, traversals)
            visits[context.current_node] += 1
            requirement = node.get("authorization_requirement")
            if requirement is None:
                decision = self.envelopes.validate("UNKNOWN", envelope)
            else:
                node_scope = node.get("authorization_scope", requested_scope or {})
                node_deltas = node.get("allowed_delta_refs", requested_deltas)
                decision = self.envelopes.validate(requirement, envelope, expected_baseline_hash=expected_baseline_hash,
                                                   requested_scope=node_scope, requested_deltas=node_deltas)
            if not decision.allowed:
                self._event(context, "AUTHORIZED_ENVELOPE_VIOLATION", {"reason": decision.reason})
                return self._stop(context, "BLOCKED", "AUTHORIZED_EXECUTION_ENVELOPE_VIOLATION:" + decision.reason,
                                  executed, last_result, visits, traversals)
            try:
                dispatch = self.dispatcher.dispatch(context, node["task_ref"])
            except Exception as exc:
                return self._stop(context, "BLOCKED", f"NODE_DISPATCH_ERROR:{type(exc).__name__}:{exc}",
                                  executed, last_result, visits, traversals)
            if dispatch.result is None:
                return self._stop(context, "BLOCKED", dispatch.status, executed, last_result, visits, traversals)
            executed += 1
            last_result = dispatch.result
            gaps = list(last_result.get("gaps", []))
            gate_ref = node.get("machine_gate_ref")
            if gate_ref:
                try:
                    gaps.extend(self._run_gate(gate_ref, context, last_result))
                except Exception as exc:
                    gaps.append({"code": "MACHINE_GATE_ORCHESTRATION_ERROR"})
            classified = self.classifier.classify(gaps)
            self._event(context, "GAP_CLASSIFIED", {"dominant_class": classified.dominant_class,
                                                     "fail_closed": classified.fail_closed,
                                                     "findings": list(classified.findings)})
            engineering_gaps = [gap for gap in gaps if gap.get("gap_type") == "ENGINEERING_IMPLEMENTATION_DELTA"]
            authorized_delta = bool(engineering_gaps) and self.envelopes.validate(
                node.get("authorization_requirement", "UNKNOWN"), envelope,
                expected_baseline_hash=expected_baseline_hash,
                requested_scope=node.get("authorization_scope", requested_scope or {}),
                requested_deltas=[gap.get("delta_ref", "") for gap in engineering_gaps],
            ).allowed
            outcome = self.outcomes.resolve(
                last_result.get("business_result", ""), classified,
                terminal=context.current_node in set(graph.get("terminal_nodes", [])),
                external_wait=last_result.get("control_outcome") == "EXTERNAL_WAIT",
                human_requested=bool(last_result.get("human_input_required")),
                authorized_engineering_delta=authorized_delta,
            )
            self._event(context, "CONTROL_OUTCOME_RESOLVED", {"outcome": outcome})
            if outcome == "TERMINAL":
                self._save_state(context, "COMPLETE", node_visits=visits, edge_traversals=traversals)
                return AutomationRunResult("TERMINAL", context.current_node, executed, "TERMINAL_NODE", last_result)
            if outcome in {"HUMAN_REQUIRED", "EXTERNAL_WAIT", "BLOCKED"}:
                reason = classified.findings[0] if classified.findings else (classified.dominant_class or outcome)
                return self._stop(context, outcome, reason, executed, last_result, visits, traversals)
            if outcome == "REPAIR":
                policy_ref = node.get("repair_policy_ref", "")
                try:
                    policy, repairer = self.repairs.resolve(policy_ref)
                    self.repairs.validate_support(policy, tuple(gaps))
                    if not repairer.safe():
                        raise ValueError("UNSAFE_REPAIRER_FORBIDDEN")
                    repair_rounds[context.current_node] += 1
                    round_number = repair_rounds[context.current_node]
                    if round_number > policy.max_attempts:
                        self._event(context, "AUTO_REPAIR_EXHAUSTED", {"repair_round": round_number - 1})
                        return self._stop(context, "HUMAN_REQUIRED", "AUTO_REPAIR_EXHAUSTED",
                                          executed, last_result, visits, traversals)
                    paths = dict(protected_paths or {})
                    missing = sorted(policy.protected_boundaries - set(paths))
                    if missing:
                        raise ProtectedBoundaryViolation("PROTECTED_BOUNDARY_NOT_CAPTURED:" + ",".join(missing))
                    before = ProtectedBoundaryGuard.capture(paths)
                    self._event(context, "AUTO_REPAIR_STARTED", {"repair_round": round_number,
                                                                  "repairer_id": repairer.repairer_id})
                    repaired = repairer.execute(RepairRequest(context, last_result, tuple(gaps), round_number))
                    if not isinstance(repaired, RepairResult) or repaired.status != "PASS":
                        raise ValueError("INVALID_REPAIR_RESULT")
                    after = ProtectedBoundaryGuard.capture(paths)
                    ProtectedBoundaryGuard.verify(before, after)
                    for post_gate in policy.post_repair_gates:
                        post = self.gates.run(post_gate, context, last_result)
                        if post.status != "PASS":
                            raise ValueError(f"POST_REPAIR_GATE_FAILED:{post_gate}:{post.status}")
                    self._event(context, "AUTO_REPAIR_COMPLETED", {"repair_round": round_number,
                                                                    "changed_refs": list(repaired.changed_refs)})
                    context = context_factory(context.current_node, context.attempt + 1)
                    continue
                except ProtectedBoundaryViolation as exc:
                    self._event(context, "PROTECTED_BOUNDARY_BLOCKED", {"reason": str(exc)})
                    return self._stop(context, "BLOCKED", str(exc), executed, last_result, visits, traversals)
                except Exception as exc:
                    return self._stop(context, "BLOCKED", f"AUTO_REPAIR_BLOCKED:{type(exc).__name__}:{exc}",
                                      executed, last_result, visits, traversals)
            trigger = "NON_BLOCKING_GAP" if classified.dominant_class == "NON_BLOCKING_EXTERNAL_GAP" else "PASS"
            try:
                edge = self._resolve_edge(graph, context.current_node, trigger)
                target = edge["to"]
                if last_result.get("next_node") not in {None, target}:
                    raise RuntimeError("NODE_RESULT_NEXT_NODE_MISMATCH")
                key = f"{context.current_node}->{target}:{trigger}"
                traversals[key] += 1
                if traversals[key] > edge.get("max_traversals", 1):
                    raise RuntimeError("EDGE_TRAVERSAL_LIMIT_EXCEEDED")
                next_context = context_factory(target, 0)
                self._event(context, "AUTO_TRANSITION_STARTED", {"target": target, "trigger": trigger})
                self._save_state(next_context, "READY", next_node=target, node_visits=visits, edge_traversals=traversals)
                self._event(context, "AUTO_TRANSITION_COMPLETED", {"target": target, "trigger": trigger})
                context = next_context
            except Exception as exc:
                return self._stop(context, "BLOCKED", f"AUTO_TRANSITION_BLOCKED:{type(exc).__name__}:{exc}",
                                  executed, last_result, visits, traversals)
        return self._stop(context, "BLOCKED", "MAX_NODES_PER_INVOCATION_EXCEEDED", executed,
                          last_result, visits, traversals)
