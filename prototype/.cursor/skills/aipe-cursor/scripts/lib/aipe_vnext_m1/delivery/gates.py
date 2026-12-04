from __future__ import annotations

from typing import Any, Dict

from aipe_vnext_m1.gates.base import MachineGate, MachineGateRegistry, MachineGateResult


def _status_gate(field: str):
    def check(_context: Any, result: Dict[str, Any]) -> MachineGateResult:
        status = result.get(field)
        if status == "PASS":
            return MachineGateResult("PASS", {"field": field, "status": status})
        return MachineGateResult(
            "FAIL",
            {"field": field, "status": status or "MISSING"},
            {"code": f"{field.upper()}_FAILED", "gap_type": "AUTO_FIXABLE_GAP"},
        )
    return check


def register_shared_delivery_gates(registry: MachineGateRegistry) -> None:
    definitions = {
        "DELIVERY_INTAKE_GATE": "intake_status",
        "DELIVERY_PRD_TRACE_GATE": "trace_status",
        "DELIVERY_PRD_DEVELOPMENT_READINESS_GATE": "prd_development_readiness_status",
        "DELIVERY_ENGINEERING_READINESS_GATE": "engineering_readiness_status",
        "DELIVERY_BASELINE_VALIDATION_GATE": "baseline_validation_status",
        "DELIVERY_SECURITY_REGRESSION_GATE": "security_regression_status",
        "DELIVERY_FULL_REGRESSION_GATE": "full_regression_status",
        "DELIVERY_AS_BUILT_GATE": "as_built_status",
    }
    for gate_id, field in definitions.items():
        registry.register(MachineGate(gate_id, _status_gate(field), retry_safe_on_error=True))
