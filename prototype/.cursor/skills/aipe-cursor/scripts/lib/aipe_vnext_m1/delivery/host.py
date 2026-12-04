from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Mapping, Optional, Tuple


@dataclass(frozen=True)
class HostTaskRequest:
    node_id: str
    execution_id: str
    canonical_inputs: Mapping[str, str]
    protected_hashes: Mapping[str, str]
    authorized_scope: Mapping[str, Tuple[str, ...]]
    expected_outputs: Tuple[str, ...]
    task_ref: str = ""
    component_ref: str = ""
    input_artifact_refs: Tuple[str, ...] = ()
    execution_scope: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    idempotency_key: str = ""
    evidence_requirement: str = "REAL_HOST_EXECUTION_EVIDENCE_REQUIRED"


@dataclass(frozen=True)
class HostTaskResult:
    status: str
    artifacts: Tuple[Dict[str, Any], ...] = ()
    evidence_refs: Tuple[str, ...] = ()
    gaps: Tuple[Dict[str, Any], ...] = ()


class SharedHostTaskPort:
    """Compatibility wrapper for the legacy manual external-provider boundary."""

    def __init__(self, executor: Optional[Callable[[HostTaskRequest], HostTaskResult]] = None) -> None:
        self._executor = executor

    def execute(self, request: HostTaskRequest) -> HostTaskResult:
        if self._executor is None:
            return HostTaskResult(
                status="EXTERNAL_WAIT",
                gaps=({
                    "code": "SHARED_DELIVERY_HOST_TASK_ADAPTER_GAP",
                    "gap_type": "NON_BLOCKING_EXTERNAL_GAP",
                    "message": "A host task executor must be injected by the consuming profile.",
                },),
            )
        result = self._executor(request)
        # Local import avoids a delivery.host -> host_execution import cycle.
        from aipe_vnext_m1.host_execution import validate_host_task_result
        validate_host_task_result(result)
        return result
