from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

from aipe_vnext_m1.delivery.models import ExecutionKind
from aipe_vnext_m1.yaml_io import load_graph_yaml


@dataclass(frozen=True)
class SharedDeliveryBinding:
    node_id: str
    task_ref: str
    execution_kind: ExecutionKind
    machine_gate_ids: Tuple[str, ...] = ()
    authorization_requirement: str = "NONE"
    evidence_type: str = "MACHINE_GATE_EVIDENCE"
    human_gate_id: Optional[str] = None
    human_interaction_kind: Optional[str] = None


_HOST_TASK_NODES = frozenset({
    "DELIVERY_PRD_PROJECTION",
    "DELIVERY_PRD_BASELINE_MATERIALIZATION",
    "DELIVERY_ENGINEERING_BASELINE_PREPARE",
    "DELIVERY_ENGINEERING_BASELINE_FINALIZE",
    "DELIVERY_PATTERN_SLICE",
    "DELIVERY_CONSTRUCTION",
    "DELIVERY_PREPARE_HUMAN_REVIEW_SURFACE",
})
_AUTHORIZED_NODES = frozenset({
    "DELIVERY_PATTERN_SLICE", "DELIVERY_CONSTRUCTION", "DELIVERY_BASELINE_VALIDATION",
    "DELIVERY_ENHANCED_SECURITY_REVIEW", "DELIVERY_SECURITY_FINDING_HANDLING",
    "DELIVERY_SECURITY_REGRESSION", "DELIVERY_PREPARE_HUMAN_REVIEW_SURFACE",
    "MG_HUMAN_REVIEW_SURFACE_READY",
})
_GATES = {
    "DELIVERY_PRODUCT_CONVERGENCE_INTAKE": ("DELIVERY_INTAKE_GATE",),
    "DELIVERY_PRD_RECONCILIATION": ("DELIVERY_PRD_TRACE_GATE",),
    "DELIVERY_PRD_DEVELOPMENT_READINESS": ("DELIVERY_PRD_DEVELOPMENT_READINESS_GATE",),
    "DELIVERY_ENGINEERING_READINESS": ("DELIVERY_ENGINEERING_READINESS_GATE",),
    "DELIVERY_BASELINE_VALIDATION": ("DELIVERY_BASELINE_VALIDATION_GATE",),
    "MG_HUMAN_REVIEW_SURFACE_READY": ("MG-HUMAN-REVIEW-SURFACE-READY",),
    "DELIVERY_SECURITY_REGRESSION": ("DELIVERY_SECURITY_REGRESSION_GATE",),
    "DELIVERY_FULL_REGRESSION": ("DELIVERY_FULL_REGRESSION_GATE",),
    "DELIVERY_AS_BUILT_RECONCILIATION": ("DELIVERY_AS_BUILT_GATE",),
}


def load_shared_delivery_graph(graph_path: Path) -> dict:
    return load_graph_yaml(graph_path)


class SharedDeliveryBindingRegistry:
    def __init__(self, graph_path: Path) -> None:
        graph = load_shared_delivery_graph(graph_path)
        if graph.get("graph_id") != "AIPE_SHARED_DELIVERY_GRAPH_V1":
            raise ValueError("SHARED_DELIVERY_GRAPH_ID_MISMATCH")
        nodes = graph.get("nodes", [])
        self._items: Dict[str, SharedDeliveryBinding] = {}
        for node in nodes:
            node_id = node["node_id"]
            human_gate = node.get("human_gate_policy_ref")
            human_interaction = node.get("human_interaction_policy_ref")
            if human_gate:
                kind = ExecutionKind.HUMAN_GATE
            elif human_interaction == "FUNCTIONAL_RELEASE_CANDIDATE_REVIEW":
                kind = ExecutionKind.HUMAN_REVIEW_TASK
            elif human_interaction == "ENHANCED_SECURITY_OPTION":
                kind = ExecutionKind.HUMAN_OPTION_DECISION
            elif node_id == "DELIVERY_COMPLETE":
                kind = ExecutionKind.TERMINAL
            elif node_id in _HOST_TASK_NODES:
                kind = ExecutionKind.HOST_TASK
            else:
                kind = ExecutionKind.MACHINE
            self._items[node_id] = SharedDeliveryBinding(
                node_id=node_id,
                task_ref=node["task_ref"],
                execution_kind=kind,
                machine_gate_ids=_GATES.get(node_id, ()),
                authorization_requirement=node["authorization_requirement"],
                evidence_type="HUMAN_ACCEPTANCE_EVIDENCE" if human_gate else "MACHINE_GATE_EVIDENCE",
                human_gate_id=human_gate,
                human_interaction_kind=human_interaction,
            )
        self._validate(graph)

    def _validate(self, graph: dict) -> None:
        if len(self._items) != 24 or len(graph.get("nodes", [])) != 24:
            raise ValueError("SHARED_DELIVERY_BINDINGS_MUST_COVER_TWENTY_FOUR_NODES")
        if set(graph.get("mandatory_gates", [])) != {"HG-D1", "HG-D2"}:
            raise ValueError("SHARED_DELIVERY_GRAPH_GATE_SET_INVALID")
        bound_gates = {item.human_gate_id for item in self._items.values() if item.human_gate_id}
        if bound_gates != {"HG-D1", "HG-D2"}:
            raise ValueError("SHARED_DELIVERY_BINDING_GATE_SET_INVALID")
        interactions = {item.human_interaction_kind for item in self._items.values() if item.human_interaction_kind}
        if interactions != {"FUNCTIONAL_RELEASE_CANDIDATE_REVIEW", "ENHANCED_SECURITY_OPTION"}:
            raise ValueError("SHARED_DELIVERY_INTERACTION_SET_INVALID")
        declared_authorized = {
            item.node_id for item in self._items.values()
            if item.authorization_requirement == "AUTHORIZED_EXECUTION_ENVELOPE"
        }
        if declared_authorized != _AUTHORIZED_NODES:
            raise ValueError("SHARED_DELIVERY_AUTHORIZATION_MAPPING_INVALID")

    def resolve(self, node_id: str) -> SharedDeliveryBinding:
        try:
            return self._items[node_id]
        except KeyError as exc:
            raise KeyError(f"UNKNOWN_SHARED_DELIVERY_NODE:{node_id}") from exc

    def all(self) -> Iterable[SharedDeliveryBinding]:
        return tuple(self._items.values())
