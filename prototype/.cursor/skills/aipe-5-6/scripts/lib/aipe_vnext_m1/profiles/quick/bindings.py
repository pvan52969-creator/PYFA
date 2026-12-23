from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping

from aipe_vnext_m1.adapters import NodeAdapter, RecoveryPolicy
from aipe_vnext_m1.yaml_io import load_graph_yaml, load_yaml


@dataclass(frozen=True)
class QuickNodeBinding:
    node_id: str
    task_ref: str
    execution_kind: str
    component_ref: str


class QuickBindingRegistry:
    """Validates canonical Quick bindings and legacy alias coverage."""

    def __init__(self, graph_path: Path, binding_path: Path, alias_path: Path) -> None:
        self.graph = load_graph_yaml(graph_path)
        data = load_yaml(binding_path)
        aliases = load_yaml(alias_path)
        self.expected_binding_count = data["expected_binding_count"]
        self.expected_alias_count = aliases["expected_state_count"] + aliases.get("expected_compatibility_alias_count", 0)
        self.bindings = {item["node_id"]: QuickNodeBinding(**item) for item in data["bindings"]}
        alias_items = aliases["aliases"] + aliases.get("compatibility_aliases", [])
        self.aliases = {item["legacy_state"]: item["canonical_node"] for item in alias_items}
        self.validate()

    def validate(self) -> None:
        nodes = {node["node_id"]: node for node in self.graph["nodes"]}
        if len(nodes) != self.expected_binding_count or set(nodes) != set(self.bindings):
            raise ValueError("QUICK_BINDING_CARDINALITY_OR_COVERAGE")
        if len(self.aliases) != self.expected_alias_count:
            raise ValueError("QUICK_LEGACY_ALIAS_CARDINALITY")
        for node_id, binding in self.bindings.items():
            if binding.task_ref != nodes[node_id]["task_ref"]:
                raise ValueError(f"QUICK_TASK_BINDING_MISMATCH:{node_id}")
        valid_targets = set(nodes) | {
            "DELIVERY_PRD_PROJECTION", "DELIVERY_PRD_RECONCILIATION", "DELIVERY_PRD_BASELINE_MATERIALIZATION",
            "DELIVERY_PRD_DEVELOPMENT_READINESS",
            "DELIVERY_ENGINEERING_READINESS", "DELIVERY_ENGINEERING_BASELINE_PREPARE",
            "DELIVERY_ENGINEERING_BASELINE_FINALIZE", "DELIVERY_BUILD_AUTHORIZATION", "DELIVERY_CONSTRUCTION",
            "DELIVERY_VERIFICATION", "DELIVERY_BASELINE_VALIDATION", "DELIVERY_HUMAN_FUNCTIONAL_REVIEW",
            "DELIVERY_ENHANCED_SECURITY_OPTION", "DELIVERY_ENHANCED_SECURITY_REVIEW",
            "DELIVERY_SECURITY_FINDING_HANDLING", "DELIVERY_SECURITY_REGRESSION",
            "DELIVERY_FULL_REGRESSION", "DELIVERY_AS_BUILT_RECONCILIATION",
            "DELIVERY_RELEASE_ACCEPTANCE", "DELIVERY_HANDOFF", "DELIVERY_COMPLETE",
        }
        invalid = sorted(set(self.aliases.values()) - valid_targets)
        if invalid:
            raise ValueError("QUICK_LEGACY_ALIAS_TARGET_UNKNOWN:" + ",".join(invalid))
        if self.graph.get("mandatory_gates") != ["HG-Q1", "HG-Q2", "HG-Q3"]:
            raise ValueError("QUICK_MANDATORY_GATE_SET_MISMATCH")

    def resolve_node(self, node_or_alias: str) -> QuickNodeBinding:
        return self.bindings[self.aliases.get(node_or_alias, node_or_alias)]


class HostTaskAdapter(NodeAdapter):
    """Host/Codex binding: invokes an injected task executor, never fabricates domain output."""

    recovery_policy = RecoveryPolicy.IDEMPOTENT

    def __init__(self, adapter_id: str, executor: Callable[[Any], Dict[str, Any]]) -> None:
        self.adapter_id = adapter_id
        self.executor = executor

    def execute(self, context: Any) -> Dict[str, Any]:
        result = self.executor(context)
        self.validate_result(result)
        return result
