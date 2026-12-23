from __future__ import annotations

from typing import Any, Dict, Iterable, List


def validate_runtime_consistency(snapshot: Dict[str, Any], result: Dict[str, Any], events: Iterable[Dict[str, Any]]) -> List[str]:
    findings: List[str] = []
    for field in ("execution_id", "graph_id"):
        if snapshot.get(field) != result.get(field) and field in result:
            findings.append(f"{field.upper()}_MISMATCH")
    if snapshot.get("current_node") != result.get("node_id"):
        findings.append("NODE_MISMATCH")
    types = {item.get("event_type") for item in events if item.get("execution_id") == result.get("execution_id")}
    for required in ("NODE_STARTED", "RESULT_COMMITTED", "SNAPSHOT_UPDATED"):
        if required not in types:
            findings.append(f"MISSING_EVENT:{required}")
    return findings
