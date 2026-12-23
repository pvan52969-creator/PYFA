from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

import yaml


SOURCE_KINDS: Tuple[str, ...] = (
    "product_intent", "product_scope", "product_roles", "business_objects", "constraints",
    "requirement_evidence", "human_decisions", "applications", "application_applicability",
    "navigation", "routes", "pages", "page_tasks", "page_experience", "special_page_experience", "field_usage",
    "business_fields", "field_authority", "product_actions", "product_lifecycle", "action_supersession",
    "action_effects", "action_execution_paths", "permissions", "data_scopes",
    "carriers", "action_placement", "record_action_applicability", "visibility_projection",
    "prototype_registry", "prototype_validation", "journeys", "runtime_consumption",
    "responsive_validation", "interaction_validation", "prototype_defects", "human_functional_review",
    "engineering_baseline", "architecture", "modules", "interfaces", "data_model", "dependencies",
    "security_baseline", "build_plan", "risks", "engineering_decisions", "build_result",
    "verification", "tests", "security", "delivery_package", "known_limitations", "release_evidence",
)

SCHEMA_KIND_HINTS: Mapping[str, str] = {
    "APPLICATION_TOPOLOGY": "applications", "APPLICATION_APPLICABILITY": "application_applicability",
    "CANONICAL_NAVIGATION": "navigation", "CANONICAL_ROUTE": "routes", "PAGE_EXPERIENCE": "page_experience",
    "PRIMARY_USER_TASK": "page_tasks", "PAGE_FIELD_USAGE": "field_usage", "BUSINESS_FIELD_MODEL": "business_fields",
    "FIELD_MAINTENANCE": "field_authority", "ACTION_EFFECT_AUTHORITY": "action_effects",
    "ACTION_EXECUTION_PATH": "action_execution_paths",
    "PRODUCT_ACTION_LIFECYCLE": "product_lifecycle", "RECORD_ACTION_VISIBILITY": "visibility_projection",
    "ACTION_SUPERSESSION_MAP": "action_supersession",
    "ROLE_FEATURE_PERMISSION": "permissions", "FULL_PROTOTYPE_PAGE_REGISTRY": "prototype_registry",
    "RUNTIME_CONTRACT_CONSUMPTION": "runtime_consumption", "ENGINEERING_BASELINE": "engineering_baseline",
}


def _schema_projections(schema: str, value: Mapping[str, Any]) -> Mapping[str, Any]:
    """Normalize known canonical schemas without relying on their file locations."""
    projected: Dict[str, Any] = {}
    hinted = next((candidate for hint, candidate in SCHEMA_KIND_HINTS.items() if hint in schema), None)
    if hinted:
        projected[hinted] = value
    if "SPECIAL_PAGE_EXPERIENCE_CONTRACT" in schema:
        projected["special_page_experience"] = {"items": [value]}
    if "ROLE_FEATURE_PERMISSION" in schema:
        rows = value.get("permissions", []) if isinstance(value.get("permissions"), list) else []
        role_refs = sorted({str(row.get("role_id") or row.get("role_ref")) for row in rows if row.get("role_id") or row.get("role_ref")})
        projected["product_roles"] = {"roles": [
            {"role_ref": ref, "human_name": ref,
             "human_facing": not any(token in ref.upper().replace("-", "_").split("_") for token in ("SYSTEM", "MACHINE", "SERVICE", "AUTOMATION")),
             "role_type": "MACHINE" if any(token in ref.upper().replace("-", "_").split("_") for token in ("SYSTEM", "MACHINE", "SERVICE", "AUTOMATION")) else "HUMAN"}
            for ref in role_refs
        ]}
    if "FULL_PROTOTYPE_PAGE_REGISTRY" in schema:
        projected["pages"] = {"pages": list(value.get("pages", []))}
    if "PAGE_TASK_EXECUTABILITY" in schema:
        projected["page_tasks"] = {"items": list(value.get("items", []))}
    if "FEATURE_ACTION_MODEL" in schema:
        projected["product_actions"] = {"actions": [dict(action) for feature in value.get("features", [])
                                                           if isinstance(feature, Mapping)
                                                           for action in feature.get("actions", [])
                                                           if isinstance(action, Mapping)]}
    if "PRODUCT_ACTION_LIFECYCLE" in schema:
        rows = next((value[key] for key in ("items", "classifications", "transitions", "lifecycles")
                     if isinstance(value.get(key), list)), [])
        projected["product_lifecycle"] = {"items": list(rows)}
    if "CANONICAL_NAVIGATION" in schema:
        application_ref = value.get("application_ref")
        items = []
        for key, depth in (("primary_navigation", 1), ("secondary_entries", 2), ("items", 1), ("nodes", 1)):
            for item in value.get(key, []) if isinstance(value.get(key), list) else []:
                normalized = dict(item)
                normalized.setdefault("application_ref", application_ref)
                normalized.setdefault("depth", depth)
                normalized.setdefault("label", normalized.get("label_zh") or normalized.get("name"))
                normalized.setdefault("path", normalized.get("route"))
                items.append(normalized)
        projected["navigation"] = {"items": items}
    return projected


def _merge_projected(kind: str, values: Sequence[Any]) -> Any:
    collection_keys = {
        "applications": "applications", "product_roles": "roles", "permissions": "permissions",
        "navigation": "items", "pages": "pages", "special_page_experience": "items",
        "field_usage": "items", "field_authority": "items",
        "page_tasks": "items", "product_lifecycle": "items", "product_actions": "actions", "visibility_projection": "items",
        "action_supersession": "items", "action_effects": "items", "action_execution_paths": "items",
    }
    key = collection_keys.get(kind)
    if key:
        rows = []
        for value in values:
            if isinstance(value, Mapping) and isinstance(value.get(key), list):
                rows.extend(copy.deepcopy(value[key]))
        return {key: rows}
    return copy.deepcopy(values[0])


def _collect_human_role_refs(value: Any) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if key in {"allowed_role_refs", "applicable_roles", "actor_role_refs"} and isinstance(nested, list):
                refs.update(str(item) for item in nested)
            elif key == "canonical_role_id" and nested:
                refs.add(str(nested))
            refs.update(_collect_human_role_refs(nested))
    elif isinstance(value, list):
        for nested in value:
            refs.update(_collect_human_role_refs(nested))
    return refs


def semantic_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class CanonicalSource:
    kind: str
    value: Any
    reference: str
    schema_version: str = ""

    @property
    def sha256(self) -> str:
        return semantic_hash(self.value)


@dataclass(frozen=True)
class SourceResolution:
    kind: str
    status: str
    source: Optional[CanonicalSource] = None


class CanonicalSourceRegistry:
    """Project-independent registry for canonical machine truth."""

    schema_version = "AIPE_HUMAN_GATE_CANONICAL_SOURCE_REGISTRY_V1"

    def __init__(self, sources: Iterable[CanonicalSource] = ()) -> None:
        self._sources: Dict[str, CanonicalSource] = {}
        for source in sources:
            self.register(source)

    def register(self, source: CanonicalSource) -> None:
        if source.kind not in SOURCE_KINDS:
            raise ValueError("UNKNOWN_CANONICAL_SOURCE_KIND:" + source.kind)
        if source.kind in self._sources:
            raise ValueError("DUPLICATE_CANONICAL_SOURCE_KIND:" + source.kind)
        self._sources[source.kind] = source

    def resolve(self, kind: str, *, applicable: bool = True) -> SourceResolution:
        if not applicable:
            return SourceResolution(kind, "NOT_APPLICABLE")
        source = self._sources.get(kind)
        return SourceResolution(kind, "FOUND" if source else "SOURCE_GAP", source)

    def get(self, kind: str, default: Any = None) -> Any:
        source = self._sources.get(kind)
        return copy.deepcopy(source.value) if source else default

    def references(self, kinds: Iterable[str]) -> Tuple[Mapping[str, str], ...]:
        return tuple({"kind": kind, "reference": self._sources[kind].reference, "sha256": self._sources[kind].sha256}
                     for kind in kinds if kind in self._sources)

    def snapshot_hash(self) -> str:
        return semantic_hash({kind: source.value for kind, source in sorted(self._sources.items())})

    def kinds(self) -> Tuple[str, ...]:
        return tuple(sorted(self._sources))

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any], reference_prefix: str = "memory") -> "CanonicalSourceRegistry":
        return cls(CanonicalSource(kind, copy.deepcopy(value), f"{reference_prefix}:{kind}")
                   for kind, value in values.items() if kind in SOURCE_KINDS)

    @classmethod
    def discover(cls, project_root: Path) -> "CanonicalSourceRegistry":
        """Read-only schema-driven discovery; paths and application names are not assumed."""
        discovered: Dict[str, list[Tuple[Any, str, str]]] = {}
        for path in sorted(project_root.rglob("*.yaml")):
            relative_parts = path.relative_to(project_root).parts
            if set(relative_parts) & {"node_modules", ".git", "__pycache__", "history", "events", "evidence", "snapshots", "install-backups"}:
                continue
            try:
                if path.stat().st_size > 10 * 1024 * 1024:
                    continue
            except OSError:
                continue
            try:
                value = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, yaml.YAMLError):
                continue
            if not isinstance(value, Mapping):
                continue
            schema = str(value.get("schema_version", "")).upper()
            declared = str(value.get("human_gate_source_kind", ""))
            projections = dict(_schema_projections(schema, value))
            if declared in SOURCE_KINDS:
                projections[declared] = value
            for kind, projected in projections.items():
                discovered.setdefault(kind, []).append((projected, str(path.relative_to(project_root)), schema))
        merged_by_kind = {kind: _merge_projected(kind, [item[0] for item in parts]) for kind, parts in discovered.items()}
        pages = merged_by_kind.get("pages", {}).get("pages", [])
        experiences = merged_by_kind.get("page_experience", {}).get("page_experiences", [])
        experience_by_ref = {str(item.get("page_ref")): item for item in experiences if isinstance(item, Mapping) and item.get("page_ref")}
        for page in pages:
            if not isinstance(page, dict):
                continue
            experience = experience_by_ref.get(str(page.get("page_ref") or page.get("page_id")))
            if not experience:
                continue
            page.setdefault("application_ref", experience.get("application_ref"))
            page.setdefault("primary_task", experience.get("primary_user_task"))
            page.setdefault("experience_archetype", experience.get("experience_archetype"))
            page.setdefault("mutability_scope", experience.get("editable_scope", "NONE"))
            page.setdefault("effect_types", experience.get("action_semantics", []))
            page.setdefault("carrier_modes", [item.get("carrier_type", item) if isinstance(item, Mapping) else item
                                               for item in experience.get("carrier_bindings", [])])
        sources = []
        for kind, parts in discovered.items():
            merged = merged_by_kind[kind]
            reference = ",".join(item[1] for item in parts)
            schemas = ",".join(sorted({item[2] for item in parts if item[2]}))
            sources.append(CanonicalSource(kind, merged, reference, schemas))
        return cls(sources)
