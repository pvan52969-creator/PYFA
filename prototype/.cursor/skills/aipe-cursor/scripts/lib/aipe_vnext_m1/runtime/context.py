from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from typing import Dict, Tuple


@dataclass(frozen=True)
class ExecutionContext:
    execution_id: str
    correlation_id: str
    causation_id: str
    project_id: str
    profile: str
    graph_id: str
    graph_version: str
    current_node: str
    attempt: int
    project_root: str
    snapshot_ref: str
    registry_ref: str
    input_refs: Tuple[str, ...]
    input_hashes: Dict[str, str]
    authorization_ref: str
    idempotency_key: str

    @classmethod
    def create(cls, *, project_id: str, profile: str, graph_id: str, graph_version: str, node_id: str,
               attempt: int, project_root: str, input_refs: Tuple[str, ...], input_hashes: Dict[str, str],
               authorization_ref: str = "", correlation_id: str = "", causation_id: str = "") -> "ExecutionContext":
        material = json.dumps([project_id, graph_id, graph_version, node_id, attempt, sorted(input_hashes.items())], separators=(",", ":"))
        key = hashlib.sha256(material.encode()).hexdigest()
        execution_id = f"exec-{key[:32]}"
        return cls(execution_id, correlation_id or str(uuid.uuid4()), causation_id or "ROOT", project_id, profile,
                   graph_id, graph_version, node_id, attempt, project_root, "runtime-snapshot.yaml", "registry.yaml",
                   tuple(input_refs), dict(input_hashes), authorization_ref, key)

    def to_dict(self) -> Dict[str, object]:
        value = asdict(self)
        value["schema_version"] = "AIPE_RUNTIME_EXECUTION_CONTEXT_RECORD_V1"
        value["input_refs"] = list(self.input_refs)
        return value
