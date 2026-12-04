from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional


@dataclass(frozen=True)
class MachineGateResult:
    status: str
    evidence: Dict[str, Any]
    gap: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class MachineGate:
    gate_id: str
    check: Callable[[Any, Dict[str, Any]], MachineGateResult]
    deterministic: bool = True
    retry_safe_on_error: bool = False


class MachineGateRegistry:
    def __init__(self) -> None:
        self._items: Dict[str, MachineGate] = {}

    def register(self, gate: MachineGate) -> None:
        if not gate.deterministic:
            raise ValueError("NON_DETERMINISTIC_MACHINE_GATE_FORBIDDEN")
        if gate.gate_id in self._items:
            raise ValueError(f"DUPLICATE_MACHINE_GATE:{gate.gate_id}")
        self._items[gate.gate_id] = gate

    def resolve(self, gate_id: str) -> MachineGate:
        try:
            return self._items[gate_id]
        except KeyError as exc:
            raise KeyError(f"UNKNOWN_MACHINE_GATE:{gate_id}") from exc

    def run(self, gate_id: str, context: Any, result: Dict[str, Any]) -> MachineGateResult:
        gate = self.resolve(gate_id)
        try:
            value = gate.check(context, result)
        except Exception as exc:
            gap_type = "AUTO_FIXABLE_GAP" if gate.retry_safe_on_error else "SECURITY_COMPLIANCE_BLOCKER"
            return MachineGateResult("ERROR", {"error_type": type(exc).__name__, "message": str(exc)},
                                     {"code": "MACHINE_GATE_ERROR", "gap_type": gap_type})
        if not isinstance(value, MachineGateResult) or value.status not in {"PASS", "FAIL", "NOT_RUN", "ERROR"}:
            raise ValueError("INVALID_MACHINE_GATE_RESULT")
        return value
