from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass(frozen=True)
class ExternalRequest:
    execution_id: str
    provider_ref: str
    request_artifact_ref: str
    expected_result_types: Tuple[str, ...]


class ExternalExecutionPort(ABC):
    @abstractmethod
    def prepare(self, request: ExternalRequest) -> Dict[str, object]: ...

    @abstractmethod
    def intake(self, execution_id: str, artifact_refs: Tuple[str, ...]) -> Dict[str, object]: ...


class TestExternalExecutionPort(ExternalExecutionPort):
    def __init__(self) -> None:
        self.requests: Dict[str, ExternalRequest] = {}

    def prepare(self, request: ExternalRequest) -> Dict[str, object]:
        self.requests[request.execution_id] = request
        return {"schema_version": "AIPE_EXTERNAL_EXECUTION_V1", "execution_id": request.execution_id,
                "provider_ref": request.provider_ref, "request_artifact_ref": request.request_artifact_ref,
                "status": "WAITING", "result_artifact_refs": []}

    def intake(self, execution_id: str, artifact_refs: Tuple[str, ...]) -> Dict[str, object]:
        if execution_id not in self.requests:
            raise KeyError("UNKNOWN_EXTERNAL_EXECUTION")
        if not artifact_refs:
            raise ValueError("EMPTY_EXTERNAL_RESULT")
        request = self.requests[execution_id]
        return {"schema_version": "AIPE_EXTERNAL_EXECUTION_V1", "execution_id": execution_id,
                "provider_ref": request.provider_ref, "request_artifact_ref": request.request_artifact_ref,
                "status": "COMPLETED", "result_artifact_refs": list(artifact_refs)}
