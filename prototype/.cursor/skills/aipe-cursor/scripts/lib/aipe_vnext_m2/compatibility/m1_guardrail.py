"""Narrow, read-only access to retained M1 hard-governance helpers.

This facade deliberately does not expose placement generation, expected binding
sets, Page Task generation, Human projection, or Product composition.
"""

from __future__ import annotations

import copy
from typing import Any, Iterable, Mapping, Sequence

from .m1_read import (
    m1_evaluate_record_action,
    m1_normalize_role_collection,
    m1_validate_action_effect_authority,
    m1_validate_action_execution_path,
    m1_validate_applicability,
    m1_validate_target_scope,
    m1_validate_trigger_context,
)


class M1HardGovernanceAdapter:
    """Expose facts/checks, never legacy solution expectations."""

    legacy_source_modules = {
        "C21": "profiles.quick.page_task_executability",
        "C22": "profiles.quick.action_placement_semantics",
        "C23": "profiles.quick.record_action_visibility",
        "C30": "profiles.quick.page_action_binding_integrity",
    }

    @staticmethod
    def c21_execution_authority(
        path: Mapping[str, Any],
        effect_authorities: Sequence[Mapping[str, Any]],
        field_write_authorities: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        safe_path = copy.deepcopy(dict(path))
        findings = m1_validate_action_execution_path(safe_path)
        findings.extend(m1_validate_action_effect_authority(
            safe_path,
            copy.deepcopy(list(effect_authorities)),
            copy.deepcopy(list(field_write_authorities)),
        ))
        return {"responsibility": "ACTION_EXECUTABILITY", "status": "BLOCK" if findings else "PASS", "findings": findings}

    @staticmethod
    def c22_scope_and_trigger(row: Mapping[str, Any]) -> dict[str, Any]:
        safe_row = copy.deepcopy(dict(row))
        findings = m1_validate_target_scope(safe_row) + m1_validate_trigger_context(safe_row)
        return {"responsibility": "ACTION_EXECUTABILITY", "status": "BLOCK" if findings else "PASS", "findings": findings}

    @staticmethod
    def c23_allowed(action: Mapping[str, Any], context: Mapping[str, Any]) -> dict[str, Any]:
        safe_action = copy.deepcopy(dict(action))
        findings = m1_validate_applicability(safe_action)
        runtime = m1_evaluate_record_action(safe_action, copy.deepcopy(dict(context))) if not findings else None
        return {
            "responsibility": "PERMISSION_DATA_SCOPE_LIFECYCLE_APPLICABILITY",
            "semantic": "APPLICABLE_EQUALS_ALLOWED",
            "status": "BLOCK" if findings else "PASS",
            "runtime_applicability": runtime,
            "findings": findings,
        }

    @staticmethod
    def c30_role_reference_collection(
        value: Any,
        canonical_roles: Iterable[str],
        aliases: Mapping[str, str] | None = None,
        *,
        public_semantics: bool = False,
    ) -> dict[str, Any]:
        result = m1_normalize_role_collection(value, tuple(canonical_roles), aliases, public_semantics=public_semantics)
        return {
            "responsibility": "REFERENCE",
            "verdict": result.verdict,
            "canonical_roles": list(result.canonical_roles),
            "findings": list(result.findings),
        }

    def __getattr__(self, name: str) -> Any:
        forbidden = ("placement", "expected_binding", "human", "page_task", "product")
        if any(token in name.casefold() for token in forbidden):
            raise AttributeError(f"Legacy solution responsibility is not exposed: {name}")
        raise AttributeError(name)
