from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import FrozenSet, Optional, Tuple


class ExecutionKind(str, Enum):
    MACHINE = "MACHINE"
    HOST_TASK = "HOST_TASK"
    HUMAN_GATE = "HUMAN_GATE"
    HUMAN_REVIEW_TASK = "HUMAN_REVIEW_TASK"
    HUMAN_OPTION_DECISION = "HUMAN_OPTION_DECISION"
    TERMINAL = "TERMINAL"


class PatternMaturity(str, Enum):
    CANDIDATE = "CANDIDATE"
    VERIFIED = "VERIFIED"
    BASELINED = "BASELINED"
    MATURE = "MATURE"


@dataclass(frozen=True)
class AcceptanceViewport:
    width: int
    viewport_type: str

    def validate(self) -> None:
        if self.width <= 0:
            raise ValueError("RESPONSIVE_VIEWPORT_WIDTH_INVALID")
        if not self.viewport_type:
            raise ValueError("RESPONSIVE_VIEWPORT_TYPE_REQUIRED")


@dataclass(frozen=True)
class AdditionalMachineSmokePolicy:
    allowed: bool
    mandatory: bool

    def validate(self) -> None:
        if self.mandatory and not self.allowed:
            raise ValueError("MANDATORY_RESPONSIVE_SMOKE_MUST_BE_ALLOWED")


@dataclass(frozen=True)
class ResponsiveAcceptancePolicy:
    required_viewports: Tuple[AcceptanceViewport, ...]
    additional_machine_smoke: AdditionalMachineSmokePolicy
    pixel_perfect_required: bool = False

    def validate(self) -> None:
        if not self.required_viewports:
            raise ValueError("RESPONSIVE_REQUIRED_VIEWPORTS_EMPTY")
        for viewport in self.required_viewports:
            viewport.validate()
        widths = tuple(viewport.width for viewport in self.required_viewports)
        if len(widths) != len(set(widths)):
            raise ValueError("RESPONSIVE_REQUIRED_VIEWPORT_WIDTH_DUPLICATED")
        self.additional_machine_smoke.validate()


@dataclass(frozen=True)
class SharedDeliveryPolicy:
    policy_id: str
    profile_id: str
    just_in_time_closure: bool
    defer_nonblocking_external_gaps: bool
    auto_resume_machine_gate_pass: bool
    auto_resume_human_acceptance: bool
    repair_max_rounds: int
    mandatory_human_gates: FrozenSet[str]
    responsive_acceptance: Optional[ResponsiveAcceptancePolicy] = None
    quality_reduction_allowed: bool = False

    def validate(self) -> None:
        if not self.policy_id or not self.profile_id:
            raise ValueError("DELIVERY_POLICY_IDENTITY_REQUIRED")
        if self.repair_max_rounds != 3:
            raise ValueError("DELIVERY_REPAIR_MAX_ROUNDS_MUST_BE_THREE")
        if self.mandatory_human_gates != frozenset({"HG-D1", "HG-D2"}):
            raise ValueError("SHARED_DELIVERY_MANDATORY_GATE_SET_INVALID")
        if self.quality_reduction_allowed:
            raise ValueError("DELIVERY_QUALITY_REDUCTION_FORBIDDEN")
        if self.responsive_acceptance is not None:
            self.responsive_acceptance.validate()
