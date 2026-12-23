"""Responsibility-level Guardrail registry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .contracts import GuardrailResponsibility


class GuardrailRegistryError(ValueError):
    pass


@dataclass(frozen=True)
class GuardrailDefinition:
    guardrail_id: str
    responsibility: GuardrailResponsibility
    authority_source: str
    input_contract: str
    applicable_scope: str
    evaluation_result: str = "AIPE_M2_GUARDRAIL_VERDICT_V1"
    evidence_shape: str = "AIPE_M2_GUARDRAIL_FINDING_V1"
    blocking_behavior: str = "FAIL_CLOSED"
    policy_order: int = 0

    def __post_init__(self) -> None:
        forbidden = ("C21", "C22", "C23", "C30", "TOOLBAR", "ROW_ACTION", "PAGE_TASK", "HUMAN_WORDING")
        identity = self.guardrail_id.upper()
        if any(token in identity for token in forbidden):
            raise GuardrailRegistryError("Registry identity must describe a stable responsibility")


class GuardrailRegistry:
    def __init__(self, definitions: Iterable[GuardrailDefinition] = ()) -> None:
        self._definitions: dict[str, GuardrailDefinition] = {}
        self._responsibilities: dict[GuardrailResponsibility, str] = {}
        for definition in definitions:
            self.register(definition)

    def register(self, definition: GuardrailDefinition) -> None:
        if not isinstance(definition, GuardrailDefinition):
            raise GuardrailRegistryError("Unknown responsibility registration")
        if definition.guardrail_id in self._definitions:
            raise GuardrailRegistryError(f"Duplicate guardrail id: {definition.guardrail_id}")
        if definition.responsibility in self._responsibilities:
            raise GuardrailRegistryError(f"Duplicate responsibility: {definition.responsibility.value}")
        self._definitions[definition.guardrail_id] = definition
        self._responsibilities[definition.responsibility] = definition.guardrail_id

    def ordered(self) -> tuple[GuardrailDefinition, ...]:
        return tuple(sorted(self._definitions.values(), key=lambda item: (item.policy_order, item.guardrail_id)))

    def for_responsibility(self, responsibility: GuardrailResponsibility) -> GuardrailDefinition:
        guardrail_id = self._responsibilities.get(responsibility)
        if guardrail_id is None:
            raise GuardrailRegistryError(f"Unknown responsibility: {responsibility.value}")
        return self._definitions[guardrail_id]


def default_registry() -> GuardrailRegistry:
    definitions = []
    for order, responsibility in enumerate(GuardrailResponsibility, start=1):
        definitions.append(GuardrailDefinition(
            guardrail_id=f"M2-GR-{responsibility.value.replace('_', '-')}",
            responsibility=responsibility,
            authority_source=f"AUTHORITY_SNAPSHOT::{responsibility.value}",
            input_contract="AIPE_M2_PRODUCT_CANDIDATE_DELTA_V1 + AIPE_M2_AUTHORITY_SNAPSHOT_V1",
            applicable_scope="GOVERNANCE_DERIVED_HARD_CLAIMS",
            policy_order=order,
        ))
    return GuardrailRegistry(definitions)
