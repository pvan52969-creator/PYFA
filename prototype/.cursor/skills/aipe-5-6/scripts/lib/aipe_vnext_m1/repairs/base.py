from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, FrozenSet, Tuple


@dataclass(frozen=True)
class RepairRequest:
    context: Any
    node_result: Dict[str, Any]
    gaps: Tuple[Dict[str, Any], ...]
    repair_round: int


@dataclass(frozen=True)
class RepairResult:
    status: str
    changed_refs: Tuple[str, ...] = ()
    evidence: Dict[str, Any] = None


@dataclass(frozen=True)
class RepairPolicy:
    policy_id: str
    supported_gap_classes: FrozenSet[str]
    supported_gap_codes: FrozenSet[str]
    allowed_scope: FrozenSet[str]
    protected_boundaries: FrozenSet[str]
    max_attempts: int = 3
    post_repair_gates: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 3:
            raise ValueError("REPAIR_MAX_ATTEMPTS_OUT_OF_RANGE")


@dataclass(frozen=True)
class Repairer:
    repairer_id: str
    execute: Callable[[RepairRequest], RepairResult]
    deterministic: bool = True
    reversible: bool = True
    local: bool = True
    idempotent: bool = True

    def safe(self) -> bool:
        return self.deterministic and self.reversible and self.local and self.idempotent


class RepairerRegistry:
    def __init__(self) -> None:
        self._policies: Dict[str, RepairPolicy] = {}
        self._repairers: Dict[str, Repairer] = {}
        self._bindings: Dict[str, str] = {}

    def register(self, policy: RepairPolicy, repairer: Repairer) -> None:
        if policy.policy_id in self._policies:
            raise ValueError(f"DUPLICATE_REPAIR_POLICY:{policy.policy_id}")
        if repairer.repairer_id in self._repairers:
            raise ValueError(f"DUPLICATE_REPAIRER:{repairer.repairer_id}")
        self._policies[policy.policy_id] = policy
        self._repairers[repairer.repairer_id] = repairer
        self._bindings[policy.policy_id] = repairer.repairer_id

    def resolve(self, policy_id: str) -> Tuple[RepairPolicy, Repairer]:
        try:
            policy = self._policies[policy_id]
            return policy, self._repairers[self._bindings[policy_id]]
        except KeyError as exc:
            raise KeyError(f"UNKNOWN_REPAIR_POLICY:{policy_id}") from exc

    def validate_support(self, policy: RepairPolicy, gaps: Tuple[Dict[str, Any], ...]) -> None:
        for gap in gaps:
            classification = gap.get("gap_type")
            code = gap.get("code", "")
            if classification not in policy.supported_gap_classes:
                raise ValueError(f"UNSUPPORTED_REPAIR_GAP_CLASS:{classification}")
            if policy.supported_gap_codes and code not in policy.supported_gap_codes:
                raise ValueError(f"UNSUPPORTED_REPAIR_GAP_CODE:{code}")
