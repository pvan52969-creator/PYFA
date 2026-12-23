from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict


class RecoveryPolicy(str, Enum):
    IDEMPOTENT = "IDEMPOTENT"
    RETRY_SAFE = "RETRY_SAFE"
    NON_IDEMPOTENT = "NON_IDEMPOTENT"


class NodeAdapter(ABC):
    adapter_id: str
    recovery_policy: RecoveryPolicy

    def validate_input(self, context: Any) -> None:
        return None

    @abstractmethod
    def execute(self, context: Any) -> Dict[str, Any]:
        raise NotImplementedError

    def validate_result(self, result: Dict[str, Any]) -> None:
        if result.get("schema_version") != "AIPE_NODE_RESULT_V1":
            raise ValueError("INVALID_NODE_RESULT")


class NodeAdapterRegistry:
    def __init__(self) -> None:
        self._adapters: Dict[str, NodeAdapter] = {}

    def register(self, adapter: NodeAdapter) -> None:
        if adapter.adapter_id in self._adapters:
            raise ValueError(f"DUPLICATE_ADAPTER:{adapter.adapter_id}")
        self._adapters[adapter.adapter_id] = adapter

    def resolve(self, adapter_id: str) -> NodeAdapter:
        try:
            return self._adapters[adapter_id]
        except KeyError as exc:
            raise KeyError(f"UNKNOWN_ADAPTER:{adapter_id}") from exc

    def ids(self):
        return tuple(sorted(self._adapters))
