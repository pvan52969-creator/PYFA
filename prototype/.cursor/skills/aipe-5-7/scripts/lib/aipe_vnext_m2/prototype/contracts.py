"""Compact R6 manifest, trace, and reconciliation contracts."""

from __future__ import annotations

import copy
import hashlib
import json
from enum import Enum
from pathlib import PurePosixPath
from typing import Any, Mapping, Sequence


class PrototypeContractError(ValueError):
    pass


class ReconciliationCategory(str, Enum):
    SPEC_ONLY = "SPEC_ONLY"
    PROTOTYPE_ONLY = "PROTOTYPE_ONLY"
    SEMANTIC_CONFLICT = "SEMANTIC_CONFLICT"
    SOLUTION_VARIATION = "SOLUTION_VARIATION"
    IMPLEMENTATION_DETAIL_ONLY = "IMPLEMENTATION_DETAIL_ONLY"


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sealed(value: Mapping[str, Any], hash_field: str) -> dict[str, Any]:
    result = copy.deepcopy(dict(value))
    result.pop(hash_field, None)
    result[hash_field] = canonical_hash(result)
    return result


def _require_text(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PrototypeContractError(code)
    return value.strip()


def _artifact_ref(value: Any) -> str:
    ref = _require_text(value, "PROTOTYPE_ARTIFACT_REF_INVALID")
    path = PurePosixPath(ref)
    if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != "prototype":
        raise PrototypeContractError("PROTOTYPE_ARTIFACT_REF_OUTSIDE_BUNDLE")
    return path.as_posix()


def derive_route_id(route_or_surface_locator: str) -> str:
    """Derive governance identity from an inspected artifact locator."""
    locator = _require_text(route_or_surface_locator, "PROTOTYPE_ROUTE_PATH_MISSING")
    if not locator.startswith("#/"):
        raise PrototypeContractError("PROTOTYPE_ROUTE_MUST_BE_HASH_ROUTE")
    readable = locator[2:].strip("/").replace("/", "-") or "root"
    safe = "".join(character if character.isalnum() or character == "-" else "-" for character in readable)
    digest = hashlib.sha256(locator.encode("utf-8")).hexdigest()[:12]
    return f"route-{safe[:48]}-{digest}"


def create_manifest(
    *, prototype_run_id: str, candidate_ref: Mapping[str, Any], routes: Sequence[Mapping[str, Any]],
    journey_coverage: Sequence[Mapping[str, Any]], fixtures: Sequence[Mapping[str, Any]],
    design_context_refs: Sequence[str], artifact_refs: Sequence[str],
) -> dict[str, Any]:
    seen_ids: set[str] = set(); seen_paths: set[str] = set(); normalized_routes = []
    for route in routes:
        route_id = _require_text(route.get("route_id"), "PROTOTYPE_ROUTE_ID_MISSING")
        path = _require_text(route.get("path"), "PROTOTYPE_ROUTE_PATH_MISSING")
        if route_id in seen_ids or path in seen_paths:
            raise PrototypeContractError("PROTOTYPE_ROUTE_NOT_UNIQUE")
        if not path.startswith("#/") and path != "#/":
            raise PrototypeContractError("PROTOTYPE_ROUTE_MUST_BE_HASH_ROUTE")
        refs = route.get("semantic_refs")
        if not isinstance(refs, list) or not refs:
            raise PrototypeContractError("PROTOTYPE_ROUTE_TRACE_MISSING")
        seen_ids.add(route_id); seen_paths.add(path)
        normalized_routes.append({
            "route_id": route_id, "path": path,
            "surface_label": _require_text(route.get("surface_label"), "PROTOTYPE_SURFACE_LABEL_MISSING"),
            "semantic_refs": sorted({_require_text(item, "PROTOTYPE_ROUTE_REF_INVALID") for item in refs}),
        })
    if not normalized_routes:
        raise PrototypeContractError("PROTOTYPE_ROUTES_MISSING")
    normalized_journeys = []
    for journey in journey_coverage:
        steps = journey.get("route_ids")
        if not isinstance(steps, list) or not steps or any(step not in seen_ids for step in steps):
            raise PrototypeContractError("PROTOTYPE_JOURNEY_ROUTE_CLOSURE_FAILED")
        normalized_journeys.append({
            "journey_ref": _require_text(journey.get("journey_ref"), "PROTOTYPE_JOURNEY_REF_MISSING"),
            "route_ids": list(steps), "primary": bool(journey.get("primary", False)),
        })
    if not normalized_journeys or not any(item["primary"] for item in normalized_journeys):
        raise PrototypeContractError("PROTOTYPE_PRIMARY_JOURNEY_MISSING")
    normalized_fixtures = []
    for fixture in fixtures:
        if fixture.get("authority_class") != "PROTOTYPE_FIXTURE_ONLY":
            raise PrototypeContractError("FIXTURE_AUTHORITY_INVALID")
        normalized_fixtures.append({
            "fixture_id": _require_text(fixture.get("fixture_id"), "FIXTURE_ID_MISSING"),
            "authority_class": "PROTOTYPE_FIXTURE_ONLY",
            "description": _require_text(fixture.get("description"), "FIXTURE_DESCRIPTION_MISSING"),
        })
    value = {
        "schema_version": "AIPE_M2_PROTOTYPE_MANIFEST_V1",
        "prototype_run_id": _require_text(prototype_run_id, "PROTOTYPE_RUN_ID_MISSING"),
        "source_candidate_ref": copy.deepcopy(dict(candidate_ref)),
        "source_candidate_hash": _require_text(candidate_ref.get("candidate_hash"), "CANDIDATE_HASH_MISSING"),
        "mode": "QUICK_SHADOW_NON_AUTHORITATIVE",
        "routes": normalized_routes,
        "journey_coverage": normalized_journeys,
        "fixture_declarations": normalized_fixtures,
        "design_context_refs": sorted({_require_text(item, "DESIGN_CONTEXT_REF_INVALID") for item in design_context_refs}),
        "prototype_artifact_refs": sorted({_artifact_ref(item) for item in artifact_refs}),
        "authority": "NON_AUTHORITATIVE_PROTOTYPE",
        "activation": "NOT_ACTIVE",
    }
    return _sealed(value, "manifest_hash")


def create_semantic_trace(*, prototype_run_id: str, entries: Sequence[Mapping[str, Any]], source_catalog: Mapping[str, Any]) -> dict[str, Any]:
    normalized = []
    for entry in entries:
        kind = _require_text(entry.get("kind"), "TRACE_KIND_MISSING")
        if kind not in {"ROUTE", "JOURNEY", "INTERACTION", "WORKFLOW_STATE"}:
            raise PrototypeContractError("TRACE_KIND_INVALID")
        prototype_ref = _require_text(entry.get("prototype_ref"), "TRACE_PROTOTYPE_REF_MISSING")
        refs = entry.get("semantic_refs")
        if not isinstance(refs, list) or not refs:
            raise PrototypeContractError("TRACE_SEMANTIC_REFS_MISSING")
        for ref in refs:
            if ref not in source_catalog and not str(ref).startswith("PROTOTYPE_SOLUTION::"):
                raise PrototypeContractError(f"TRACE_SOURCE_UNKNOWN:{ref}")
        normalized.append({"kind": kind, "prototype_ref": prototype_ref, "semantic_refs": sorted(set(refs))})
    kinds = {item["kind"] for item in normalized}
    if not {"ROUTE", "JOURNEY", "INTERACTION", "WORKFLOW_STATE"}.issubset(kinds):
        raise PrototypeContractError("MATERIAL_TRACE_FAMILY_INCOMPLETE")
    return _sealed({
        "schema_version": "AIPE_M2_PROTOTYPE_SEMANTIC_TRACE_V1",
        "prototype_run_id": prototype_run_id, "entries": normalized,
        "authority": "DERIVED_NON_AUTHORITATIVE",
    }, "trace_hash")


def create_reconciliation(*, source_candidate: Mapping[str, Any], prototype_run_id: str, entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    normalized = []
    for entry in entries:
        try:
            category = ReconciliationCategory(str(entry.get("category")))
        except ValueError as error:
            raise PrototypeContractError("RECONCILIATION_CATEGORY_INVALID") from error
        candidate_refs = entry.get("candidate_or_decision_refs", [])
        prototype_refs = entry.get("prototype_refs", [])
        if not isinstance(candidate_refs, list) or not isinstance(prototype_refs, list) or not prototype_refs:
            raise PrototypeContractError("RECONCILIATION_REFS_INVALID")
        impact = str(entry.get("semantic_impact", "NON_MATERIAL"))
        if impact not in {"NONE", "NON_MATERIAL", "MATERIAL"}:
            raise PrototypeContractError("RECONCILIATION_IMPACT_INVALID")
        entry_identity = entry.get("entry_id") or f"reconciliation-{canonical_hash(entry)[:16]}"
        normalized.append({
            "entry_id": _require_text(entry_identity, "RECONCILIATION_ENTRY_ID_MISSING"),
            "category": category.value,
            "prototype_refs": sorted({_require_text(item, "RECONCILIATION_PROTOTYPE_REF_INVALID") for item in prototype_refs}),
            "candidate_or_decision_refs": sorted({_require_text(item, "RECONCILIATION_SOURCE_REF_INVALID") for item in candidate_refs}),
            "reason": _require_text(entry.get("reason"), "RECONCILIATION_REASON_MISSING"),
            "semantic_impact": impact,
            "requires_human_attention": bool(entry.get("requires_human_attention", False)),
            "authority_invention": bool(entry.get("authority_invention", False)),
        })
    conflicts = [item for item in normalized if item["category"] == ReconciliationCategory.SEMANTIC_CONFLICT.value and item["semantic_impact"] == "MATERIAL"]
    authority_inventions = [item for item in normalized if item["authority_invention"]]
    counts = {category.value: sum(item["category"] == category.value for item in normalized) for category in ReconciliationCategory}
    value = {
        "schema_version": "AIPE_M2_PROTOTYPE_RECONCILIATION_V1",
        "source_candidate": copy.deepcopy(dict(source_candidate)), "prototype_run": prototype_run_id,
        "entries": normalized, "category_counts": counts,
        "unresolved_material_semantic_conflict_count": len(conflicts),
        "prototype_only_authority_semantic_count": len(authority_inventions),
        "status": "FAIL" if conflicts or authority_inventions else "PASS",
        "effect": "DESCRIBES_DIFFERENCE_DOES_NOT_PATCH_PRODUCT",
    }
    return _sealed(value, "reconciliation_hash")
