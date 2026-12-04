"""Draft binding contracts that cannot become Current in R0."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

from .protected_paths import PathWritePolicy


class BindingValidationError(ValueError):
    """Raised when a binding lacks explicit shadow/non-active semantics."""


class ShadowActivationForbidden(PermissionError):
    """Raised for every R0 attempt to activate or route a Shadow binding."""


class ValueState(str, Enum):
    BOUND = "BOUND"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NOT_AVAILABLE = "NOT_AVAILABLE"
    UNBOUND = "UNBOUND"


@dataclass(frozen=True)
class BindingValue:
    state: ValueState
    value: Optional[str] = None
    evidence_source: Optional[str] = None

    def validate(self) -> None:
        if self.state is ValueState.BOUND and not self.value:
            raise BindingValidationError("BOUND values require a value")
        if self.state is not ValueState.BOUND and self.value is not None:
            raise BindingValidationError("Only BOUND values may carry a value")


@dataclass(frozen=True)
class ShadowExecutionBinding:
    binding_id: str
    skill_package_identity: BindingValue
    skill_tree_hash: BindingValue
    graph_identity: BindingValue
    policy_identity: BindingValue
    runtime_execution_identity: BindingValue
    product_candidate_identity: BindingValue
    gate_candidate_ref: BindingValue
    shadow_root: str
    current_observation_digest: str
    mode: str = "SHADOW"
    assurance_profile: str = "R0_FOUNDATION"
    authority_level: str = "NON_AUTHORITATIVE"
    activation_state: str = "NOT_ACTIVE"
    lifecycle: str = "DRAFT"

    def validate(
        self,
        policy: PathWritePolicy,
        *,
        current_skill_tree_hash: Optional[str] = None,
        candidate_resolver: Optional[Callable[[str, int], Mapping[str, Any]]] = None,
    ) -> None:
        if not self.binding_id:
            raise BindingValidationError("binding_id is required")
        expected = {
            "mode": (self.mode, "SHADOW"),
            "authority_level": (self.authority_level, "NON_AUTHORITATIVE"),
            "activation_state": (self.activation_state, "NOT_ACTIVE"),
            "lifecycle": (self.lifecycle, "DRAFT"),
        }
        for field_name, (actual, required) in expected.items():
            if actual != required:
                raise BindingValidationError(f"{field_name} must be {required}")
        for value in (
            self.skill_package_identity,
            self.skill_tree_hash,
            self.graph_identity,
            self.policy_identity,
            self.runtime_execution_identity,
            self.product_candidate_identity,
            self.gate_candidate_ref,
        ):
            value.validate()
        if not self.current_observation_digest:
            raise BindingValidationError("Current observation digest is required")
        policy.validate_write_target(Path(self.shadow_root))
        if self.skill_tree_hash.state is ValueState.BOUND:
            if current_skill_tree_hash is None:
                raise BindingValidationError("BOUND skill_tree_hash requires current tree identity")
            if self.skill_tree_hash.value != current_skill_tree_hash:
                raise BindingValidationError("BOUND skill_tree_hash is stale")
        if self.product_candidate_identity.state is ValueState.BOUND:
            if candidate_resolver is None:
                raise BindingValidationError("BOUND Product Candidate requires a closure-validating resolver")
            candidate_id, separator, version_text = (self.product_candidate_identity.value or "").rpartition("@")
            if not separator or not candidate_id or not version_text.isdigit() or int(version_text) < 1:
                raise BindingValidationError("BOUND Product Candidate identity must be CANDIDATE_ID@VERSION")
            version = int(version_text)
            try:
                candidate = candidate_resolver(candidate_id, version)
            except Exception as error:
                raise BindingValidationError("BOUND Product Candidate is missing or transaction-invalid") from error
            if candidate.get("candidate_id") != candidate_id or candidate.get("candidate_version") != version:
                raise BindingValidationError("BOUND Product Candidate resolver returned a different identity")

    def request_activation(self) -> None:
        raise ShadowActivationForbidden("R0 Shadow bindings cannot be activated")

    def write_current_pointer(self, _target: Path) -> None:
        raise ShadowActivationForbidden("R0 Shadow bindings cannot modify a Current pointer")

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        for field_name in (
            "skill_package_identity",
            "skill_tree_hash",
            "graph_identity",
            "policy_identity",
            "runtime_execution_identity",
            "product_candidate_identity",
            "gate_candidate_ref",
        ):
            result[field_name]["state"] = getattr(self, field_name).state.value
        return result
