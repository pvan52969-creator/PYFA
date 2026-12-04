"""Governance-owned hard-claim derivation and coverage closure."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from aipe_vnext_m2.product.contracts import ENTITY_COLLECTIONS, content_hash

from .contracts import GuardrailResponsibility


_SOLUTION_FIELDS = {
    "toolbar", "row", "footer", "modal", "drawer", "page", "tab", "placement",
    "ui_scope", "ui_region", "carrier", "carrier_ref", "field_priority", "priority",
    "page_task", "page_task_wording", "wording", "layout", "information_density",
    "action_grouping", "product_simplicity", "human_label", "aliases",
}
_PERMISSION_FIELDS = {
    "actor_ref", "actor_refs", "role_ref", "role_refs", "applicable_role_refs",
    "permission_ref", "permission_refs", "current_user_role", "current_user_permissions",
}
_DATA_SCOPE_FIELDS = {
    "data_scope", "data_scopes", "data_scope_ref", "data_scope_refs",
    "required_data_scope_refs", "scope_context_refs", "allowed_scope_refs",
}
_LIFECYCLE_FIELDS = {
    "lifecycle_ref", "lifecycle_refs", "state", "state_ref", "state_refs",
    "allowed_from_states", "denied_from_states", "result_state", "state_dependent",
    "pre_state", "post_state",
}
_EXECUTION_FIELDS = {
    "execution_mode", "execution_path_ref", "effect_type", "effect_types", "target_scope",
    "record_cardinality", "required_context", "trigger_context", "required_inputs",
    "input_field_refs", "established_inputs", "mutation", "mutation_authority",
    "target_business_object_ref",
}
_CAPABILITY_FIELDS = {
    "capability_ref", "capability_refs", "capability_status", "product_capability_ref",
    "execution_capability_ref",
}
_CROSS_APPLICATION_FIELDS = {
    "source_application_ref", "target_application_ref", "allowed_pairs",
    "cross_application_path_ref", "handoff_application_ref",
}
_REFERENCE_EXCLUDED_FIELDS = {
    "source_refs", "trace_refs", "prototype_refs", "finding_refs", "carrier_ref",
    "page_task_ref", "placement_ref", "provenance_refs",
}


@dataclass(frozen=True)
class DerivedHardClaim:
    claim_id: str
    responsibility: str | None
    subject_ref: str
    source_path: str
    claim: Mapping[str, Any]
    contract_reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "responsibility": self.responsibility,
            "subject_ref": self.subject_ref,
            "source_path": self.source_path,
            "claim": copy.deepcopy(dict(self.claim)),
            "contract_reason": self.contract_reason,
        }


def _values(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return [value]


def _claim(
    responsibility: GuardrailResponsibility | None,
    subject_ref: str,
    source_path: str,
    contract_reason: str,
    **values: Any,
) -> DerivedHardClaim:
    responsibility_value = responsibility.value if responsibility is not None else None
    material = {
        "responsibility": responsibility_value or "UNMAPPED",
        "subject_ref": subject_ref,
        "source_path": source_path,
        **copy.deepcopy(values),
    }
    claim_id = f"HC::{content_hash(material)[:24].upper()}"
    runtime_claim = {
        "responsibility": responsibility_value,
        "subject_ref": subject_ref,
        "affected_delta_item": source_path,
        **copy.deepcopy(values),
    }
    return DerivedHardClaim(
        claim_id, responsibility_value, subject_ref, source_path, runtime_claim, contract_reason
    )


def _entity_subject(collection: str, payload: Mapping[str, Any], change: Mapping[str, Any]) -> str:
    id_field = ENTITY_COLLECTIONS[collection]
    value = payload.get(id_field) or change.get("entity_id")
    return str(value or f"{collection.upper()}::UNKNOWN")


def _field_claims(
    collection: str,
    payload: Mapping[str, Any],
    change: Mapping[str, Any],
    path: str,
) -> list[DerivedHardClaim]:
    subject = _entity_subject(collection, payload, change)
    result: list[DerivedHardClaim] = []
    keys = set(map(str, payload))

    role_values = [item for key in sorted(keys & _PERMISSION_FIELDS) for item in _values(payload[key])]
    if role_values:
        result.append(_claim(
            GuardrailResponsibility.PERMISSION,
            subject,
            path,
            "ACTOR_ROLE_PERMISSION_FIELD_CHANGED",
            value=role_values if len(role_values) > 1 else role_values[0],
        ))

    scope_values = [item for key in sorted(keys & _DATA_SCOPE_FIELDS) for item in _values(payload[key])]
    if scope_values:
        result.append(_claim(
            GuardrailResponsibility.DATA_SCOPE,
            subject,
            path,
            "DATA_SCOPE_FIELD_CHANGED",
            value=scope_values,
        ))

    lifecycle_values = [item for key in sorted(keys & _LIFECYCLE_FIELDS) for item in _values(payload[key])]
    if lifecycle_values:
        result.append(_claim(
            GuardrailResponsibility.LIFECYCLE,
            subject,
            path,
            "LIFECYCLE_STATE_FIELD_CHANGED",
            value=lifecycle_values if len(lifecycle_values) > 1 else lifecycle_values[0],
        ))

    if keys & _EXECUTION_FIELDS:
        execution_values: dict[str, Any] = {}
        for key in ("required_inputs", "mutation", "target_scope"):
            if key in payload:
                execution_values[key if key != "target_scope" else "value"] = copy.deepcopy(payload[key])
        result.append(_claim(
            GuardrailResponsibility.ACTION_EXECUTABILITY,
            subject,
            path,
            "ACTION_EXECUTION_SEMANTIC_CHANGED",
            **execution_values,
        ))

    if collection == "capabilities" or keys & _CAPABILITY_FIELDS:
        status = payload.get("capability_status")
        view = "EXECUTION" if str(status).endswith("AVAILABLE") or "execution_capability_ref" in keys else "PRODUCT"
        result.append(_claim(
            GuardrailResponsibility.CAPABILITY,
            subject,
            path,
            "CAPABILITY_AUTHORITY_FIELD_CHANGED",
            capability_view=view,
        ))

    source_app = payload.get("source_application_ref")
    target_app = payload.get("target_application_ref") or payload.get("handoff_application_ref")
    if source_app is not None and target_app is not None:
        result.append(_claim(
            GuardrailResponsibility.CROSS_APPLICATION,
            subject,
            path,
            "CROSS_APPLICATION_PATH_CHANGED",
            source_application_ref=source_app,
            target_application_ref=target_app,
        ))

    for key in sorted(keys):
        if key in _SOLUTION_FIELDS or key in _REFERENCE_EXCLUDED_FIELDS:
            continue
        if key.endswith("_ref") or key.endswith("_refs"):
            if key in _PERMISSION_FIELDS | _DATA_SCOPE_FIELDS | _LIFECYCLE_FIELDS \
                    | _CAPABILITY_FIELDS | _CROSS_APPLICATION_FIELDS | _EXECUTION_FIELDS:
                continue
            for reference in _values(payload[key]):
                if isinstance(reference, str) and reference:
                    result.append(_claim(
                        GuardrailResponsibility.REFERENCE,
                        reference,
                        f"{path}.{key}",
                        "TYPED_REFERENCE_FIELD_CHANGED",
                    ))

    authority_tokens = (
        "authority", "authorization", "permission", "scope", "lifecycle", "state", "actor",
        "role", "capability", "application", "execution", "mutation", "decision", "source",
        "reference", "maturity",
    )
    known = (
        _PERMISSION_FIELDS | _DATA_SCOPE_FIELDS | _LIFECYCLE_FIELDS | _EXECUTION_FIELDS
        | _CAPABILITY_FIELDS | _CROSS_APPLICATION_FIELDS | _SOLUTION_FIELDS
        | _REFERENCE_EXCLUDED_FIELDS | {ENTITY_COLLECTIONS[collection], "source_refs", "human_label", "aliases"}
    )
    for key in sorted(keys - known):
        if any(token in key.casefold() for token in authority_tokens):
            result.append(_claim(
                None,
                subject,
                f"{path}.{key}",
                "UNKNOWN_AUTHORITY_BEARING_FIELD",
                field=key,
            ))
    return result


def derive_hard_claims(
    candidate: Mapping[str, Any],
    delta: Mapping[str, Any],
) -> tuple[DerivedHardClaim, ...]:
    from aipe_vnext_m2.product.provenance import material_operations
    material_targets = set(material_operations(candidate, delta))
    claims: list[DerivedHardClaim] = []
    claims.append(_claim(
        GuardrailResponsibility.VERSION,
        str(delta["delta_id"]),
        "base_candidate_version",
        "DELTA_BASE_VERSION_BINDING",
        value=delta["base_candidate_version"],
        preflight_only=True,
    ))
    for index, reference in enumerate(delta.get("authority_refs", ())):
        claims.append(_claim(
            GuardrailResponsibility.SOURCE,
            str(reference["ref_id"]),
            f"authority_refs[{index}]",
            "SOURCE_AUTHORITY_DEPENDENCY",
            entity_type=reference.get("ref_type"),
        ))
    for index, reference in enumerate(delta.get("decision_dependencies", ())):
        claims.append(_claim(
            GuardrailResponsibility.DECISION,
            str(reference["ref_id"]),
            f"decision_dependencies[{index}]",
            "DECISION_DEPENDENCY",
            dependency_only=True,
            **({"basis_integrity": True} if reference.get("ref_type") == "INFERRED_DECISION" else {}),
        ))
    for index, reference in enumerate(delta.get("capability_dependencies", ())):
        claims.append(_claim(
            GuardrailResponsibility.CAPABILITY,
            str(reference["ref_id"]),
            f"capability_dependencies[{index}]",
            "CAPABILITY_DEPENDENCY",
            capability_view=(
                "EXECUTION" if reference.get("ref_type") == "EXECUTION_CAPABILITY_STATE" else "PRODUCT"
            ),
        ))
    if delta.get("maturity_transition") is not None:
        claims.append(_claim(
            GuardrailResponsibility.CANDIDATE_STATE,
            str(delta["delta_id"]),
            "maturity_transition",
            "CANDIDATE_MATURITY_TRANSITION",
            value=delta["maturity_transition"].get("to"),
        ))

    for operation in ("additions", "modifications", "removals"):
        for index, change in enumerate(delta.get(operation, ())):
            collection = str(change["collection"])
            if operation == "additions":
                payload = change.get("entity", {})
            elif operation == "modifications":
                payload = change.get("changes", {})
            else:
                existing = candidate.get(collection, {})
                payload = existing.get(change.get("entity_id"), {}) if isinstance(existing, Mapping) else {}
            if isinstance(payload, Mapping):
                field_claims = _field_claims(collection, payload, change, f"{operation}[{index}]")
                if delta.get("claim_provenance") and collection == "capabilities" and not set(payload) & _CAPABILITY_FIELDS:
                    field_claims = [c for c in field_claims if c.contract_reason != "CAPABILITY_AUTHORITY_FIELD_CHANGED"]
                claims.extend(field_claims)
                if f"{operation}[{index}]" in material_targets:
                    claims.append(_claim(
                        GuardrailResponsibility.SOURCE, _entity_subject(collection, payload, change),
                        f"{operation}[{index}]", "MATERIAL_AUTHORITY_BASIS_REQUIRED", basis_integrity=True,
                    ))
                for source_index, reference in enumerate(payload.get("source_refs", ())):
                    ref_id = reference.get("ref_id") if isinstance(reference, Mapping) else reference
                    if isinstance(ref_id, str) and ref_id:
                        claims.append(_claim(
                            GuardrailResponsibility.SOURCE,
                            ref_id,
                            f"{operation}[{index}].source_refs[{source_index}]",
                            "ENTITY_SOURCE_REFERENCE",
                            entity_type=(reference.get("ref_type", "SOURCE") if isinstance(reference, Mapping) else "SOURCE"),
                        ))

    unique: dict[str, DerivedHardClaim] = {item.claim_id: item for item in claims}
    return tuple(sorted(unique.values(), key=lambda item: item.claim_id))


def producer_claim_hints(delta: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    hints: list[dict[str, Any]] = []
    scope_claims = delta.get("scope", {}).get("guardrail_claims", [])
    if isinstance(scope_claims, list):
        hints.extend(copy.deepcopy(scope_claims))
    for operation in ("additions", "modifications"):
        for index, change in enumerate(delta.get(operation, ())):
            payload = change.get("entity", change.get("changes", {}))
            if not isinstance(payload, Mapping):
                continue
            for raw in payload.get("guardrail_claims", ()):
                if isinstance(raw, Mapping):
                    hint = copy.deepcopy(dict(raw))
                    hint.setdefault("affected_delta_item", f"{operation}[{index}]")
                    hints.append(hint)
    return tuple(hints)


def coverage_evidence(
    claims: Iterable[DerivedHardClaim],
    registered_responsibilities: Iterable[str],
    evaluated_responsibilities: Iterable[str],
) -> dict[str, Any]:
    derived = [item.to_dict() for item in claims]
    registered = set(registered_responsibilities)
    evaluated = set(evaluated_responsibilities)
    required = sorted({item["responsibility"] for item in derived if item["responsibility"] is not None})
    uncovered = [
        item for item in derived
        if item["responsibility"] is None
        or item["responsibility"] not in registered
        or item["responsibility"] not in evaluated
    ]
    material = {
        "derived_claims": derived,
        "required_responsibilities": required,
        "evaluated_responsibilities": sorted(evaluated),
        "uncovered_claims": uncovered,
    }
    return {
        **material,
        "coverage_status": "COMPLETE" if not uncovered else "INCOMPLETE",
        "coverage_evidence_hash": content_hash(material),
    }
