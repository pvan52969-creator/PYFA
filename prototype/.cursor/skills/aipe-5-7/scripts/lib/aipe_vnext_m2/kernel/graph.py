"""Responsibility-level M2 graph topology validation."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

import yaml


FORMAL_GATES: Sequence[str] = ("HG-Q1", "HG-Q2", "HG-Q3", "HG-Q4", "HG-D1", "HG-D2")
STAGE_AND_GATE_LABELS = {
    "HG-Q1": ("业务需求梳理", "业务需求确认"),
    "HG-Q2": ("产品需求梳理", "产品需求确认"),
    "HG-Q3": ("界面需求梳理", "界面方案确认"),
    "HG-Q4": ("原型交互设计", "原型交互确认"),
    "HG-D1": ("研发方案规划", "研发启动确认"),
    "HG-D2": ("研发实现与验证", "交付验收"),
}
HISTORICAL_R0_GATES = tuple(g for g in FORMAL_GATES if g != "HG-Q4")
NODE_FAMILIES: Sequence[str] = (
    "SOURCE_BINDING",
    "CONVERGENCE_ENTRY",
    "Q1",
    "HG_Q1",
    "Q2",
    "HG_Q2",
    "COMPLETION",
    "HG_Q3",
    "PROMOTION",
    "SHARED_DELIVERY",
)


def validate_graph_data(data: Mapping[str, object]) -> None:
    if data.get("authority_level") != "NON_AUTHORITATIVE":
        raise ValueError("M2 R0 graph must be non-authoritative")
    if data.get("activation_state") != "NOT_ACTIVE":
        raise ValueError("M2 R0 graph must not be active")
    if data.get("registration_status") != "NOT_REGISTERED":
        raise ValueError("M2 R0 graph must not be registered")
    gates = data.get("formal_gates")
    if gates != list(HISTORICAL_R0_GATES):
        raise ValueError("Formal Gate topology must remain exactly Q1/Q2/Q3/D1/D2")
    if data.get("new_formal_gate_count") != 0:
        raise ValueError("R0 cannot add a Formal Gate")
    nodes = data.get("node_families")
    if not isinstance(nodes, list):
        raise ValueError("node_families must be a list")
    identities = [node.get("id") for node in nodes if isinstance(node, dict)]
    if identities != list(NODE_FAMILIES):
        raise ValueError("M2 graph must stay at the frozen responsibility level")
    if any(node.get("executable") is not False for node in nodes if isinstance(node, dict)):
        raise ValueError("R0 graph nodes cannot be executable")


def load_and_validate_graph(path: Path) -> Mapping[str, object]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Graph must be a mapping")
    validate_graph_data(data)
    return data

