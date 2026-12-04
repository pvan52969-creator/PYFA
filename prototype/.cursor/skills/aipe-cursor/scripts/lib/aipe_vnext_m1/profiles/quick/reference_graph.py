"""Schema/contract-driven reference discovery and fail-closed graph validation."""

from __future__ import annotations

import re
from collections import deque
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from aipe_vnext_m1.yaml_io import load_yaml


PACKAGE_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_SCHEMA_DIR = PACKAGE_ROOT / "contracts" / "schemas"
DEFAULT_DESCRIPTOR_CATALOG = (
    PACKAGE_ROOT / "contracts" / "reference-descriptors" /
    "AIPE_REFERENCE_DESCRIPTOR_CATALOG_V1.yaml"
)

CONTEXT_BY_TYPE = {
    "ACTION_EFFECT_AUTHORITY": ("application_ref", "action_ref"),
    "APPLICABILITY": ("application_ref", "page_ref", "action_ref"),
    "EXECUTION_PATH": ("application_ref", "page_ref", "action_ref"),
    "FIELD_WRITE_AUTHORITY": ("application_ref",),
    "PAGE": ("application_ref",),
    "PAGE_EXPERIENCE": ("application_ref", "page_ref"),
    "PAGE_FORM_PROJECTION": ("application_ref", "page_ref", "action_ref"),
    "PAGE_INTERACTION": ("application_ref", "page_ref"),
    "PLACEMENT": ("application_ref", "page_ref", "action_ref"),
    "ROUTE": ("application_ref",),
    "TARGET_SCOPE": ("application_ref", "page_ref", "action_ref"),
    "TRIGGER_CONTEXT": ("application_ref", "page_ref", "action_ref"),
    "UI_CARRIER": ("application_ref", "page_ref", "action_ref"),
}


def _default_catalog() -> dict[str, Any]:
    return load_yaml(DEFAULT_DESCRIPTOR_CATALOG)


def _schema_id(root: Mapping[str, Any]) -> Optional[str]:
    value = root.get("contract", {}).get("schema_version")
    if not isinstance(value, str):
        return None
    return value.split("#", 1)[0]


def _generalize_path(path: str) -> str:
    return re.sub(r"\[\d+\]", "[]", path)


def _inline_schema_descriptors(schema: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Enumerate explicit x-aipe-reference metadata, including nested variants."""
    found: dict[str, dict[str, Any]] = {}

    def walk(node: Any, path: str) -> None:
        if not isinstance(node, Mapping):
            return
        metadata = node.get("x-aipe-reference")
        if isinstance(metadata, Mapping) and path:
            found[path] = dict(metadata)
        properties = node.get("properties")
        if isinstance(properties, Mapping):
            for key, child in properties.items():
                walk(child, f"{path}.{key}" if path else key)
        items = node.get("items")
        if isinstance(items, Mapping):
            walk(items, f"{path}[]")
        for variant_key in ("allOf", "anyOf", "oneOf"):
            variants = node.get(variant_key)
            if isinstance(variants, list):
                for variant in variants:
                    walk(variant, path)
        additional = node.get("additionalProperties")
        if isinstance(additional, Mapping):
            walk(additional, f"{path}.*" if path else "*")

    walk(schema, "")
    return found


def _root_inline_descriptors(root: Mapping[str, Any], schema_dir: Path) -> dict[str, dict[str, Any]]:
    schema_id = _schema_id(root)
    if not schema_id:
        return {}
    path = schema_dir / f"{schema_id}.yaml"
    if not path.is_file():
        return {}
    return _inline_schema_descriptors(load_yaml(path))


def _descriptor_for(path: str, key: str, authority_container: bool,
                    inline: Mapping[str, Mapping[str, Any]], catalog: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    generalized = _generalize_path(path)
    metadata = inline.get(generalized)
    source = "INLINE_SCHEMA_X_AIPE_REFERENCE"
    if metadata is None:
        metadata = catalog.get("field_descriptors", {}).get(key)
        source = "CENTRAL_GOVERNED_DESCRIPTOR"
    if metadata is None and authority_container:
        metadata = catalog.get("authority_container_descriptors", {}).get(key)
        source = "CENTRAL_GOVERNED_AUTHORITY_CONTAINER_DESCRIPTOR"
    if metadata is None:
        return None
    descriptor = {**catalog.get("defaults", {}), **dict(metadata)}
    descriptor.update({"field_path": generalized, "field_name": key,
                       "descriptor_source": source})
    return descriptor


def _values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _cardinality_valid(value: Any, cardinality: str) -> bool:
    if cardinality == "SCALAR":
        return isinstance(value, str) and bool(value)
    if cardinality == "OPTIONAL_SCALAR":
        return value is None or isinstance(value, str)
    if cardinality == "LIST":
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    return isinstance(value, (str, list, dict)) or value is None


def discover_reference_field_paths(roots: Iterable[Mapping[str, Any]], *,
                                   schema_dir: Path = DEFAULT_SCHEMA_DIR,
                                   descriptor_catalog: Optional[Mapping[str, Any]] = None) -> list[dict[str, Any]]:
    """Discover descriptor-bearing instance paths, including optional null fields."""
    catalog = dict(descriptor_catalog or _default_catalog())
    rows: list[dict[str, Any]] = []

    def walk(value: Any, root: Mapping[str, Any], path: str,
             inline: Mapping[str, Mapping[str, Any]], authority_container: bool = False) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}.{key}" if path else key
                descriptor = _descriptor_for(child_path, key, authority_container, inline, catalog)
                if descriptor:
                    rows.append({"root_ref": root["contract_ref"], "root_type": root["contract_type"],
                                 "schema_id": _schema_id(root), "path": _generalize_path(child_path),
                                 "value_present": child is not None, **descriptor})
                nested = authority_container or key in set(catalog.get("authority_container_fields", []))
                walk(child, root, child_path, inline, nested)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, root, f"{path}[{index}]", inline, authority_container)

    for root in roots:
        inline = _root_inline_descriptors(root, schema_dir)
        walk(root["contract"], root, "", inline)
    return rows


def discover_reference_instances(roots: Iterable[Mapping[str, Any]], *,
                                 schema_dir: Path = DEFAULT_SCHEMA_DIR,
                                 descriptor_catalog: Optional[Mapping[str, Any]] = None) -> list[dict[str, Any]]:
    """Walk values using governed schema metadata and the central descriptor registry."""
    root_list = list(roots)
    catalog = dict(descriptor_catalog or _default_catalog())
    symbolic = set(catalog.get("symbolic_non_authority_values", []))
    instances: list[dict[str, Any]] = []

    def walk(value: Any, root: Mapping[str, Any], path: str, context: dict[str, str],
             inline: Mapping[str, Mapping[str, Any]], authority_container: bool = False) -> None:
        if isinstance(value, dict):
            local = dict(context)
            for context_key in ("application_ref", "page_ref", "action_ref"):
                if isinstance(value.get(context_key), str):
                    local[context_key] = value[context_key]
            for key, child in value.items():
                child_path = f"{path}.{key}" if path else key
                descriptor = _descriptor_for(child_path, key, authority_container, inline, catalog)
                if descriptor:
                    expected = descriptor.get("expected_target_type")
                    cardinality = descriptor.get("cardinality", "FLEXIBLE")
                    cardinality_valid = _cardinality_valid(child, cardinality)
                    for ref in _values(child):
                        if not ref:
                            continue
                        non_authority = ref.startswith("CURRENT_") or ref in symbolic or descriptor.get("authority_bearing") is False
                        effective_type = "NON_AUTHORITY_REFERENCE" if non_authority else expected
                        instances.append({
                            "root_ref": root["contract_ref"], "root_type": root["contract_type"],
                            "schema_id": _schema_id(root), "path": child_path, "value": ref,
                            "expected_type": effective_type, "authority_bearing": not non_authority,
                            "descriptor_present": bool(expected), "descriptor_source": descriptor["descriptor_source"],
                            "descriptor_class": f"{_schema_id(root)}::{_generalize_path(child_path)}::{expected}",
                            "cardinality": cardinality, "cardinality_valid": cardinality_valid,
                            "registry": descriptor.get("registry"), "recursive": descriptor.get("recursive", True),
                            "lifecycle_policy": descriptor.get("lifecycle_policy"),
                            "application_context_policy": descriptor.get("application_context_policy"),
                            "alias_policy": descriptor.get("alias_policy"),
                            **{name: local[name] for name in CONTEXT_BY_TYPE.get(effective_type, ()) if name in local},
                        })
                nested = authority_container or key in set(catalog.get("authority_container_fields", []))
                walk(child, root, child_path, local, inline, nested)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, root, f"{path}[{index}]", context, inline, authority_container)

    for root in root_list:
        context = {key: root[key] for key in ("application_ref", "page_ref", "action_ref")
                   if isinstance(root.get(key), str)}
        inline = _root_inline_descriptors(root, schema_dir)
        walk(root["contract"], root, "", context, inline)
    return instances


def build_typed_registry(roots: Iterable[Mapping[str, Any]], instances: Iterable[Mapping[str, Any]],
                         seed: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """Materialize exact typed targets from canonical roots and authority inputs."""
    registry: dict[str, dict[str, Any]] = {item["ref"]: dict(item) for item in seed}
    for root in roots:
        ref = root["contract_ref"]
        item = registry.setdefault(ref, {"ref": ref, "target_types": list(root.get("target_types", [root["contract_type"]])),
                                         "status": "ACTIVE", "authority_valid": True, "authority_class": "PROMOTION_ROOT"})
        item["contract_ref"] = ref
        for key in CONTEXT_BY_TYPE.get(root["contract_type"], ()):
            if root.get(key):
                item[key] = root[key]
    for spec in instances:
        ref, expected = spec["value"], spec.get("expected_type")
        item = registry.get(ref)
        if item is None or not expected:
            continue
        if expected not in {"ANY_AUTHORITY", "NON_AUTHORITY_REFERENCE"} and expected not in item["target_types"]:
            item["target_types"].append(expected)
        for key in CONTEXT_BY_TYPE.get(expected, ()):
            incoming = spec.get(key)
            if not incoming:
                continue
            if key not in item:
                item[key] = incoming
            elif item[key] != incoming:
                item.pop(key, None)
    return [registry[key] for key in sorted(registry)]


def validate_reference_graph(roots: Iterable[Mapping[str, Any]], registry_items: Iterable[Mapping[str, Any]], *,
                             schema_dir: Path = DEFAULT_SCHEMA_DIR,
                             descriptor_catalog: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """Validate the discovered graph; missing descriptors and unknowns fail closed."""
    root_list = list(roots)
    root_refs = {root["contract_ref"] for root in root_list}
    catalog = dict(descriptor_catalog or _default_catalog())
    field_paths = discover_reference_field_paths(root_list, schema_dir=schema_dir, descriptor_catalog=catalog)
    instances = discover_reference_instances(root_list, schema_dir=schema_dir, descriptor_catalog=catalog)
    registry: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    for raw in registry_items:
        item = dict(raw)
        ref = item.get("ref")
        if not isinstance(ref, str):
            continue
        if ref in registry:
            duplicates.add(ref)
        registry[ref] = item
    results = []
    for spec in instances:
        target = registry.get(spec["value"])
        non_authority = spec["expected_type"] == "NON_AUTHORITY_REFERENCE"
        descriptor_present = bool(spec.get("descriptor_present"))
        exists = non_authority or bool(target and (not target.get("contract_ref") or target.get("contract_ref") in root_refs))
        actual_types = target.get("target_types", []) if target else []
        type_matches = non_authority or bool(target and (spec["expected_type"] == "ANY_AUTHORITY" or spec["expected_type"] in actual_types))
        status_valid = non_authority or bool(target and target.get("status") == "ACTIVE")
        authority_valid = non_authority or bool(target and target.get("authority_valid") is True)
        context_keys = CONTEXT_BY_TYPE.get(spec["expected_type"], ())
        context_valid = non_authority or bool(target and all(not spec.get(key) or target.get(key) in (None, spec[key]) for key in context_keys))
        alias = "ALIAS" in spec["value"]
        fallback_guessed = spec["value"].startswith(("FORM::", "EFFECT::", "GUESS::"))
        passed = (descriptor_present and spec.get("cardinality_valid", True) and exists and type_matches and status_valid
                  and authority_valid and context_valid and spec["value"] not in duplicates and not alias and not fallback_guessed)
        classification = "NON_AUTHORITY_REFERENCE" if non_authority else "REFERENCE_VALID"
        if not descriptor_present:
            classification = "REFERENCE_DESCRIPTOR_MISSING"
        elif not spec.get("cardinality_valid", True):
            classification = "CARDINALITY_INVALID"
        elif not exists:
            classification = "UNRESOLVED_ALIAS" if alias else "FALLBACK_GUESSED" if fallback_guessed else "DANGLING"
        elif not type_matches:
            classification = "WRONG_TYPE"
        elif not status_valid:
            classification = "SUPERSEDED_ACTIVE_TARGET"
        elif not context_valid:
            classification = "CROSS_APPLICATION" if spec.get("application_ref") else "WRONG_CONTEXT"
        elif not authority_valid or spec["value"] in duplicates:
            classification = "AUTHORITY_INVALID"
        results.append({**spec, "actual_types": actual_types, "exists": exists, "type_matches": type_matches,
                        "status_valid": status_valid, "context_valid": context_valid, "authority_valid": authority_valid,
                        "classification": classification, "status": "PASS" if passed else "FAIL"})

    for root in root_list:
        contract = root["contract"]
        if (root["contract_type"] == "ACTION_EFFECT_AUTHORITY" and "FIELD_MUTATION" in contract.get("effect_types", [])
                and not contract.get("field_write_authority_refs")):
            results.append({"root_ref": root["contract_ref"], "root_type": root["contract_type"],
                            "path": "$policy.field_write_authority_refs", "value": None,
                            "expected_type": "FIELD_WRITE_AUTHORITY", "authority_bearing": True,
                            "descriptor_present": True, "actual_types": [], "exists": False, "type_matches": False,
                            "status_valid": True, "context_valid": True, "authority_valid": False,
                            "classification": "AUTHORITY_INVALID", "status": "FAIL"})

    root_context = {root["contract_ref"]: root for root in root_list}
    role_sets: dict[tuple[str, str], list[tuple[str, tuple[str, ...]]]] = {}
    by_root: dict[str, set[str]] = {}
    for item in instances:
        if item["expected_type"] == "ROLE":
            by_root.setdefault(item["root_ref"], set()).add(item["value"])
    for root_ref, roles in by_root.items():
        root = root_context[root_ref]
        key = (root.get("application_ref", ""), root.get("action_ref", ""))
        if all(key):
            role_sets.setdefault(key, []).append((root_ref, tuple(sorted(roles))))
    for rows in role_sets.values():
        frequencies: dict[tuple[str, ...], int] = {}
        for _, roles in rows:
            frequencies[roles] = frequencies.get(roles, 0) + 1
        expected_roles = max(sorted(frequencies), key=lambda roles: frequencies[roles])
        for root_ref, roles in rows:
            if roles != expected_roles:
                results.append({"root_ref": root_ref, "root_type": root_context[root_ref]["contract_type"],
                                "path": "$policy.role_authority_coherence", "value": list(roles),
                                "expected_type": "ROLE", "expected_roles": list(expected_roles),
                                "authority_bearing": True, "descriptor_present": True, "actual_types": ["ROLE"],
                                "exists": True, "type_matches": True, "status_valid": True, "context_valid": False,
                                "authority_valid": True, "classification": "WRONG_CONTEXT", "status": "FAIL"})

    adjacency = {ref: set() for ref in root_refs}
    for result in results:
        if isinstance(result.get("value"), str) and result["value"] in root_refs:
            adjacency[result["root_ref"]].add(result["value"])
    cycles: set[tuple[str, ...]] = set()
    max_depth = 0
    for start in sorted(root_refs):
        queue = deque([(start, (start,))])
        visited_depth: dict[str, int] = {start: 0}
        while queue:
            node, trail = queue.popleft()
            max_depth = max(max_depth, len(trail) - 1)
            for target in sorted(adjacency[node]):
                if target in trail:
                    cycles.add(trail[trail.index(target):] + (target,))
                    continue
                depth = len(trail)
                if depth > visited_depth.get(target, -1):
                    visited_depth[target] = depth
                    queue.append((target, trail + (target,)))

    failures = [item for item in results if item["status"] == "FAIL"]
    authority_results = [item for item in results if item.get("authority_bearing", True)]
    descriptor_classes = {f"{item.get('schema_id')}::{item['path']}::{item.get('expected_target_type')}"
                          for item in field_paths if item.get("authority_bearing", True)}
    covered_classes = {item.get("descriptor_class") for item in authority_results if item.get("descriptor_present")}
    unique_edges = {(item["root_ref"], item["path"], repr(item.get("value"))) for item in results}
    covered = sum(bool(item.get("descriptor_present")) for item in authority_results)
    return {
        "status": "PASS" if not failures else "FAIL", "root_contract_count": len(root_list),
        "reference_descriptor_class_count": len(descriptor_classes),
        "authority_bearing_descriptor_class_count": len(descriptor_classes),
        "reference_field_path_count": len({(item["root_ref"], item["path"]) for item in field_paths}),
        "direct_reference_count": len(instances), "recursive_reference_instance_count": len(results),
        "unique_reference_edge_count": len(unique_edges),
        "unique_target_count": len({repr(item.get("value")) for item in results}),
        "total_refs": len(authority_results), "resolved_refs": len(authority_results) - len(failures),
        "validator_covered_refs": covered,
        "coverage_percentage": round(100.0 * covered / len(authority_results), 10) if authority_results else 0.0,
        "invalid_reference_count": len(failures),
        "dangling_refs": sum(x["classification"] == "DANGLING" for x in failures),
        "wrong_type_refs": sum(x["classification"] == "WRONG_TYPE" for x in failures),
        "context_invalid_refs": sum(x["classification"] in {"WRONG_CONTEXT", "CROSS_APPLICATION"} for x in failures),
        "cross_application_refs": sum(x["classification"] == "CROSS_APPLICATION" for x in failures),
        "lifecycle_invalid_refs": sum(x["classification"] == "SUPERSEDED_ACTIVE_TARGET" for x in failures),
        "unresolved_alias_refs": sum(x["classification"] == "UNRESOLVED_ALIAS" for x in failures),
        "fallback_guessed_refs": sum(x["classification"] == "FALLBACK_GUESSED" for x in failures),
        "missing_descriptor_refs": sum(x["classification"] == "REFERENCE_DESCRIPTOR_MISSING" for x in failures),
        "skipped_authority_refs": 0, "descriptor_classes": sorted(descriptor_classes),
        "covered_descriptor_classes": sorted(x for x in covered_classes if x),
        "cycle_count": len(cycles), "invalid_cycle_count": 0, "maximum_root_graph_depth": max_depth,
        "results": results,
    }
