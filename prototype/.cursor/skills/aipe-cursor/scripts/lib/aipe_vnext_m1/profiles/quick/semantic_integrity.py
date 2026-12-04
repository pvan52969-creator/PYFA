from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, MutableMapping, Sequence, Tuple

import yaml


CANONICAL_ACTION_KINDS = {"COMMAND", "QUERY", "SYSTEM"}
FORBIDDEN_ACTION_CLASSES = {
    "PRESERVE_REQUIREMENT", "PLACEHOLDER", "GENERIC_MANAGE", "UI_ONLY_ACTION",
    "FIELD_DESCRIPTION", "UNRESOLVED_SOURCE_VERB",
}
HUMAN_CARRIERS = {
    "PRIMARY_BUTTON", "SECONDARY_BUTTON", "ROW_ACTION", "BATCH_ACTION", "FORM_SUBMIT",
    "LINK", "TAB_ACTION", "MODAL_ACTION", "DRAWER_ACTION", "INLINE_ACTION",
}
ALL_CARRIERS = HUMAN_CARRIERS | {"SYSTEM_TRIGGER", "NONE"}
CONTAINERS = {"INLINE", "MODAL", "DRAWER", "FULL_PAGE", "MULTI_STEP_PAGE"}
PAGE_OBJECT_TYPES = {"PAGE", "INTERNAL_VIEW", "MODAL", "DRAWER", "EMBEDDED_SECTION"}


def _slug(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "-", value.upper()).strip("-")


def canonical_field_id(object_ref: str, legacy_field_name: str) -> str:
    """Stable global ID; physical persistence names intentionally stay out of scope."""
    return f"BF-{_slug(object_ref.removeprefix('BO-'))}-{_slug(legacy_field_name)}"


@dataclass(frozen=True)
class FieldResolution:
    status: str
    references: Tuple[str, ...]
    candidates: Tuple[str, ...] = ()


class BusinessFieldReferenceResolver:
    """READ OLD / WRITE NEW resolver. Ambiguous singular reads fail closed."""

    def __init__(self, field_model: Mapping[str, Any]) -> None:
        self.by_object: Dict[str, Dict[str, str]] = {}
        self.canonical: set[str] = set()
        for obj in field_model.get("objects", ()):
            object_ref = str(obj.get("object_id", obj.get("object_ref", "")))
            index: Dict[str, str] = {}
            for field in obj.get("fields", ()):
                legacy = str(field.get("legacy_field_name", field.get("field_id", "")))
                canonical = str(field.get("field_id", ""))
                if not canonical.startswith("BF-"):
                    canonical = canonical_field_id(object_ref, legacy)
                index[legacy] = canonical
                self.canonical.add(canonical)
            self.by_object[object_ref] = index

    def resolve(self, reference: str, object_context: Sequence[str], *, expand: bool = False) -> FieldResolution:
        if reference in self.canonical:
            return FieldResolution("RESOLVED", (reference,))
        matches = tuple(dict.fromkeys(
            self.by_object[obj][reference]
            for obj in object_context
            if obj in self.by_object and reference in self.by_object[obj]
        ))
        if not matches:
            return FieldResolution("UNRESOLVED_FIELD_REFERENCE", (), ())
        if len(matches) > 1 and not expand:
            return FieldResolution("AMBIGUOUS_FIELD_REFERENCE", (), matches)
        return FieldResolution("RESOLVED", matches, matches)


def canonicalize_business_field_model(value: Mapping[str, Any],
                                      normalization_authority: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    result = copy.deepcopy(dict(value))
    result["schema_version"] = "AIPE_BUSINESS_FIELD_MODEL_V1"
    for obj in result.get("objects", ()):
        object_ref = obj.get("object_id", obj.get("object_ref"))
        obj["object_id"] = object_ref
        obj.setdefault("name_zh", obj.pop("name", object_ref))
        obj.setdefault("source_refs", obj.pop("feature_refs", []))
        for field in obj.get("fields", ()):
            legacy = field.get("legacy_field_name", field.get("field_id"))
            field["legacy_field_name"] = legacy
            field["field_id"] = canonical_field_id(object_ref, legacy)
            field.setdefault("object_ref", object_ref)
            field.setdefault("name_zh", field.pop("name", legacy))
            field.setdefault("semantic", field.pop("business_meaning", legacy))
            field.setdefault("authority", field.pop("maintainer", "SYSTEM"))
            source = field.pop("authority_source", field.get("source_type", "SYSTEM_GENERATED"))
            field["source_type"] = "RELATED_OBJECT" if source == "ASSOCIATED_OBJECT" else source
            required = field.pop("required_rule", field.get("requiredness", "OPTIONAL"))
            if str(required).startswith("CONDITIONAL_REQUIRED"):
                required = "CONDITIONALLY_REQUIRED"
            field["requiredness"] = required
            editability = str(field.get("editability", "READ_ONLY"))
            canonical_editability = {
                "READ_ONLY": "READ_ONLY", "STATE_MACHINE_ONLY": "SYSTEM_ONLY",
                "APPEND_ONLY": "SYSTEM_ONLY", "CREATE_ONLY": "CREATE_EDITABLE",
            }.get(editability, "STATE_CONDITIONAL")
            field["editability"] = canonical_editability
            field.setdefault("editable_states", [] if canonical_editability in {"READ_ONLY", "SYSTEM_ONLY"} else [editability])
            field.setdefault("visibility", field.pop("role_visibility", "ROLE_PERMISSION_DATA_SCOPE_MATCH"))
            field.setdefault("sensitivity", "NORMAL")
            validation = field.pop("validation", [])
            field["validation_rules"] = validation if isinstance(validation, list) else [validation]
            field.setdefault("relation_ref", None)
            field.pop("provenance_class", None)
        obj["field_count"] = len(obj.get("fields", ()))
    result["object_count"] = len(result.get("objects", ()))
    result["field_count"] = sum(len(obj.get("fields", ())) for obj in result.get("objects", ()))
    normalizations = list((normalization_authority or {}).get("model_normalizations", ()))
    records = []
    objects = {obj["object_id"]: obj for obj in result.get("objects", ())}
    for item in normalizations:
        object_ref = item["target_object_ref"]
        obj = objects.get(object_ref)
        if obj is None:
            raise ValueError(f"NORMALIZATION_OBJECT_UNKNOWN:{object_ref}")
        fields = {field["legacy_field_name"]: field for field in obj.get("fields", ())}
        missing = sorted(set(item.get("target_field_refs", ())) - set(fields))
        if missing:
            raise ValueError(f"NORMALIZATION_FIELD_UNKNOWN:{object_ref}:{','.join(missing)}")
        for field_ref, update in item.get("field_updates", {}).items():
            if field_ref not in fields or not isinstance(update, Mapping):
                raise ValueError(f"NORMALIZATION_FIELD_UPDATE_UNKNOWN:{object_ref}:{field_ref}")
            for key, updated_value in update.items():
                if isinstance(updated_value, list) and isinstance(fields[field_ref].get(key), list):
                    fields[field_ref][key] = list(dict.fromkeys([*fields[field_ref][key], *updated_value]))
                else:
                    fields[field_ref][key] = copy.deepcopy(updated_value)
        record = copy.deepcopy(dict(item))
        record["status"] = "APPLIED"
        records.append(record)
    result["model_normalization"] = {
        "delta_count": len(records),
        "product_semantic_delta": 0,
        "records": records,
    }
    return result


def canonicalize_page_contracts(value: Mapping[str, Any], field_model: Mapping[str, Any],
                                page_mapping: Mapping[str, Any],
                                normalization_authority: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    result = copy.deepcopy(dict(value))
    result["schema_version"] = "AIPE_PAGE_INTERACTION_CONTRACT_V1"
    authority = normalization_authority or {}
    resolver = BusinessFieldReferenceResolver(field_model)
    mappings: Dict[str, list[Mapping[str, Any]]] = {}
    for row in page_mapping.get("pages", ()):
        mappings.setdefault(row["page_id"], []).append(row)
    canonical_page_ids = set(mappings)
    crosswalk = dict(authority.get("page_crosswalk", {}))
    internal_views = dict(authority.get("internal_views", {}))
    aggregate_pages = set(authority.get("aggregate_pages", ()))
    aggregate_excluded_feature_refs = set(authority.get("aggregate_excluded_feature_refs", ()))
    object_features = {
        obj["object_id"]: list(obj.get("source_refs", obj.get("feature_refs", ())))
        for obj in field_model.get("objects", ())
    }
    contracts = result.pop("contracts", result.get("pages", []))
    result["pages"] = contracts
    purpose_to_id: Dict[str, str] = {}
    for page in contracts:
        purpose_to_id[str(page.get("page_name", page["page_id"]))] = page["page_id"]
    for page in contracts:
        page.setdefault("surface", page.pop("application", "unknown"))
        page.setdefault("purpose", page.pop("page_name", page["page_id"]))
        page_id = page["page_id"]
        raw_container = str(page.get("interaction_container", "FULL_PAGE"))
        if page_id in internal_views:
            object_type = "INTERNAL_VIEW"
            parent_page_ref = internal_views[page_id]
        elif raw_container in {"MODAL", "DRAWER"}:
            object_type = raw_container
            parent_page_ref = purpose_to_id.get(str(page.get("route_or_parent", "")))
        elif raw_container == "INLINE":
            object_type = "EMBEDDED_SECTION"
            parent_page_ref = purpose_to_id.get(str(page.get("route_or_parent", "")))
        else:
            object_type = "PAGE"
            parent_page_ref = None
        if object_type not in PAGE_OBJECT_TYPES:
            raise ValueError(f"INVALID_PAGE_OBJECT_TYPE:{page_id}:{object_type}")
        canonical_page_ref = crosswalk.get(page_id)
        if object_type == "PAGE" and page_id in canonical_page_ids:
            canonical_page_ref = page_id
        if object_type == "PAGE" and page_id in aggregate_pages:
            canonical_page_ref = page_id
        if object_type != "PAGE" and not canonical_page_ref and parent_page_ref:
            canonical_page_ref = crosswalk.get(parent_page_ref, parent_page_ref if parent_page_ref in canonical_page_ids or parent_page_ref in aggregate_pages else None)
        page["object_type"] = object_type
        page["canonical_page_ref"] = canonical_page_ref
        page["parent_page_ref"] = parent_page_ref
        rows = mappings.get(canonical_page_ref, []) if canonical_page_ref else []
        page["feature_refs"] = list(dict.fromkeys(row["feature_id"] for row in rows))
        page["action_refs"] = list(dict.fromkeys(action for row in rows for action in row.get("actions", ())))
        objects = page.get("business_object_refs", ())
        if object_type == "PAGE" and page_id in aggregate_pages:
            page["feature_refs"] = list(dict.fromkeys(
                feature_ref for object_ref in objects for feature_ref in object_features.get(object_ref, ())
                if feature_ref not in aggregate_excluded_feature_refs
            ))
            page["action_refs"] = list(dict.fromkeys(
                action for row in page_mapping.get("pages", ())
                if row.get("feature_id") in set(page["feature_refs"])
                for action in row.get("actions", ())
            ))
        projection = page.get("field_projection", {})
        normalized: Dict[str, list[str]] = {}
        key_map = {"list_or_card_fields": "list_fields", "state_and_trace_fields": "readonly_fields"}
        for key, refs in projection.items():
            target = key_map.get(key, key)
            canonical: list[str] = []
            for ref in refs:
                resolution = resolver.resolve(ref, objects, expand=True)
                if resolution.status != "RESOLVED":
                    raise ValueError(f"{resolution.status}:{page['page_id']}:{ref}")
                canonical.extend(resolution.references)
            normalized[target] = list(dict.fromkeys(canonical))
        for key in ("form_fields", "list_fields", "card_fields", "detail_fields", "readonly_fields", "hidden_fields"):
            normalized.setdefault(key, [])
        page["field_projection"] = normalized
        selected = {"MULTI_STEP": "MULTI_STEP_PAGE"}.get(raw_container, raw_container)
        if selected not in CONTAINERS:
            selected = "FULL_PAGE"
        factors = []
        if normalized["form_fields"]: factors.append("field_count")
        if any("ATTACHMENT" in ref or "MATERIAL" in ref for ref in normalized["form_fields"]): factors.append("attachment")
        if selected in {"DRAWER", "MODAL"}: factors.append("context_continuity")
        page["interaction_container"] = {"selected": selected, "reasons": ["preserve accepted interaction pattern"],
                                         "complexity_factors": factors or ["read_only_projection"]}
        page["journey_refs"] = page.get("journey_refs", [])
        page["action_projection"] = []
    pages_by_id = {page["page_id"]: page for page in contracts}
    for _ in range(3):
        changed = False
        for page in contracts:
            if page.get("canonical_page_ref") or not page.get("parent_page_ref"):
                continue
            parent = pages_by_id.get(page["parent_page_ref"])
            if parent and parent.get("canonical_page_ref"):
                page["canonical_page_ref"] = parent["canonical_page_ref"]
                changed = True
        if not changed:
            break
    for page in contracts:
        if page.get("object_type") == "PAGE" or not page.get("canonical_page_ref"):
            continue
        rows = mappings.get(page["canonical_page_ref"], [])
        page["feature_refs"] = list(dict.fromkeys(row["feature_id"] for row in rows))
        page["action_refs"] = list(dict.fromkeys(action for row in rows for action in row.get("actions", ())))
        if not page["action_refs"] and page.get("parent_page_ref") in pages_by_id:
            parent = pages_by_id[page["parent_page_ref"]]
            page["feature_refs"] = list(parent.get("feature_refs", ()))
            page["action_refs"] = list(parent.get("action_refs", ()))
    result["contract_count"] = len(contracts)
    records = []
    for page in contracts:
        records.append({
            "contract_page_id": page["page_id"],
            "object_type": page["object_type"],
            "canonical_page_ref": page.get("canonical_page_ref"),
            "parent_page_ref": page.get("parent_page_ref"),
            "mapping_basis": "TRUTH_AUDIT_CONFIRMED" if page["page_id"] in crosswalk or page["page_id"] in internal_views or page["page_id"] in aggregate_pages else "EXISTING_EXACT_REFERENCE",
            "mapping_confidence": "HUMAN_CONFIRMED" if page["page_id"] in crosswalk or page["page_id"] in internal_views or page["page_id"] in aggregate_pages else "DETERMINISTIC",
            "provenance_refs": list(authority.get("provenance_refs", ())) or [str(page.get("source_ref", "PAGE_INTERACTION_CONTRACT"))],
        })
    result["canonical_crosswalk"] = {
        "schema_version": "AIPE_PAGE_CONTRACT_CANONICAL_CROSSWALK_V1",
        "record_count": len(records),
        "records": records,
    }
    projections = []
    for page in contracts:
        if page["page_id"] not in aggregate_pages:
            continue
        projections.append({
            "page_id": page["page_id"],
            "projection_kind": "EXISTING_CAPABILITY_AGGREGATION",
            "feature_refs": page["feature_refs"],
            "action_refs": page["action_refs"],
            "source_contract_ref": page["page_id"],
            "provenance_refs": list(authority.get("provenance_refs", ())),
        })
    result["aggregate_page_projections"] = {
        "schema_version": "AIPE_AGGREGATE_PAGE_PROJECTION_V1",
        "projection_count": len(projections),
        "projections": projections,
    }
    return result


def canonicalize_actions(action_model: Mapping[str, Any], field_model: Mapping[str, Any],
                         permissions: Mapping[str, Any], page_mapping: Mapping[str, Any],
                         page_contracts: MutableMapping[str, Any],
                         normalization_authority: Mapping[str, Any] | None = None,
                         human_projection_decision: Mapping[str, Any] | None = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    result = copy.deepcopy(dict(action_model))
    result["schema_version"] = "AIPE_FEATURE_ACTION_MODEL_V2"
    authority = normalization_authority or {}
    normalized_feature_refs = {
        item["source_feature_ref"] for item in authority.get("model_normalizations", ())
    }
    object_by_feature: Dict[str, list[str]] = {}
    for obj in field_model.get("objects", ()):
        for feature_ref in obj.get("source_refs", obj.get("feature_refs", ())):
            object_by_feature.setdefault(feature_ref, []).append(obj["object_id"])
    permission_by_action: Dict[str, list[Mapping[str, Any]]] = {}
    for item in permissions.get("permissions", ()):
        if item.get("permission") != "DENY": permission_by_action.setdefault(item["action_id"], []).append(item)
    pages_by_action: Dict[str, list[MutableMapping[str, Any]]] = {}
    page_by_canonical: Dict[str, list[MutableMapping[str, Any]]] = {}
    for page in page_contracts.get("pages", ()):
        canonical_ref = page.get("canonical_page_ref")
        if canonical_ref:
            page_by_canonical.setdefault(canonical_ref, []).append(page)
    canonical_pages_by_action: Dict[str, list[str]] = {}
    for row in page_mapping.get("pages", ()):
        for action_ref in row.get("actions", ()):
            canonical_pages_by_action.setdefault(action_ref, []).append(row["page_id"])
            pages_by_action.setdefault(action_ref, []).extend(page_by_canonical.get(row["page_id"], ()))
    for page in page_contracts.get("pages", ()):
        for action_ref in page.get("action_refs", ()):
            bucket = pages_by_action.setdefault(action_ref, [])
            if page not in bucket:
                bucket.append(page)
    decisions = {
        item["action_id"]: item for item in (human_projection_decision or {}).get("decisions", ())
    }
    auto_projection_actions = set(authority.get("auto_query_output_actions", ()))
    known_field_ids = {
        field["field_id"] for obj in field_model.get("objects", ()) for field in obj.get("fields", ())
    }
    fields_by_object = {
        obj["object_id"]: {field["field_id"] for field in obj.get("fields", ())}
        for obj in field_model.get("objects", ())
    }
    normalization = {"schema_version": "AIPE_ACTION_CANONICALIZATION_V1", "records": []}
    metadata_action_ids: set[str] = set()
    canonical_groups = []
    for group in result.get("features", ()):
        feature_ref = group["feature_id"]
        if feature_ref in normalized_feature_refs:
            for action in group.get("actions", ()):
                metadata_action_ids.add(action["action_id"])
                normalization["records"].append({
                    "source_phrase": str(action.get("name", feature_ref)),
                    "source_intent_ref": feature_ref,
                    "canonical_action_ref": f"METADATA-{action['action_id']}",
                    "normalization_reason": "FEATURE_LEVEL_FIELD_CONSTRAINT_MOVED_TO_BUSINESS_FIELD_MODEL",
                    "classification": "MODEL_NORMALIZATION",
                })
            continue
        canonical_actions = []
        for action in group.get("actions", ()):
            action_id, label = action["action_id"], action.pop("name")
            normalized_label = label.strip()
            if normalized_label == "PRESERVE_REQUIREMENT" or "PRESERVE-REQUIREMENT" in action_id:
                metadata_action_ids.add(action_id)
                normalization["records"].append({"source_phrase": label, "source_intent_ref": feature_ref,
                    "canonical_action_ref": f"METADATA-{action_id}",
                    "normalization_reason": "REQUIREMENT_PRESERVATION_METADATA_MOVED_OUT_OF_ACTION_CATALOG",
                    "classification": "REQUIREMENT_PRESERVATION_METADATA"})
                continue
            if normalized_label in {"管理", "申请", "通过", "展示"}:
                semantic_label = str(action.get("semantics", "")).strip().rstrip("。")
                if len(semantic_label) < 4:
                    raise ValueError(f"UNRESOLVED_SOURCE_VERB:{action_id}:{normalized_label}")
                normalized_label = semantic_label
                normalization_reason = "GENERIC_SOURCE_VERB_EXPANDED_FROM_ACCEPTED_SEMANTICS"
            else:
                normalization_reason = "STABLE_EXISTING_BUSINESS_INTENT"
            intent = f"{action_id} {label}".upper()
            source_label = label.strip().upper()
            resulting_state = str(action.get("resulting_state", ""))
            command_tokens = ("CREATE", "APPLY", "SUBMIT", "MODIFY", "UPDATE", "APPROVE", "REJECT", "申请", "提交", "修改", "通过", "拒绝")
            query_tokens = ("VIEW", "QUERY", "LIST", "SEARCH", "查看", "查询", "浏览", "列表")
            if "SYSTEM" in intent or "系统自动" in action.get("semantics", ""):
                kind = "SYSTEM"
            elif any(source_label.startswith(token) for token in command_tokens):
                kind = "COMMAND"
            elif any(source_label.startswith(token) for token in query_tokens) or re.search(r"-(VIEW|QUERY|LIST|SEARCH)(-|$)", action_id):
                kind = "QUERY"
            elif resulting_state not in {"", "UNCHANGED"}:
                kind = "COMMAND"
            else:
                kind = "COMMAND"
            related_pages = pages_by_action.get(action_id, [])
            input_refs = list(dict.fromkeys(ref for page in related_pages for ref in page["field_projection"]["form_fields"]))
            output_refs = list(dict.fromkeys(ref for page in related_pages for key in ("list_fields", "card_fields", "detail_fields", "readonly_fields") for ref in page["field_projection"][key]))
            output_projection: Dict[str, Any] = {"source": "NOT_APPLICABLE"}
            decision = decisions.get(action_id)
            if decision is not None:
                output_refs = list(decision.get("output_field_refs", ()))
                unknown = sorted(set(output_refs) - known_field_ids)
                if unknown:
                    raise ValueError(f"HUMAN_DECISION_UNKNOWN_FIELD:{action_id}:{','.join(unknown)}")
                output_projection = {
                    "source": "HUMAN_CONFIRMED",
                    "decision_ref": decision["decision_id"],
                    "human_confirmed": True,
                    "primary_object_ref": decision["primary_output_object"],
                    "related_projection_refs": [item["object_ref"] for item in decision.get("related_readonly_projections", ())],
                    "page_contract_refs": list(decision.get("page_contract_refs", ())),
                }
            elif kind == "QUERY" and action_id in auto_projection_actions:
                output_refs = []
                object_refs = object_by_feature.get(feature_ref, [])
                canonical_refs = list(dict.fromkeys(canonical_pages_by_action.get(action_id, ())))
                if len(object_refs) == 1 and len(canonical_refs) == 1:
                    object_ref = object_refs[0]
                    candidates = [
                        page for page in related_pages
                        if page.get("canonical_page_ref") == canonical_refs[0]
                        and object_ref in page.get("business_object_refs", ())
                    ]
                    projected = list(dict.fromkeys(
                        ref for page in candidates
                        for key in ("list_fields", "card_fields", "detail_fields", "readonly_fields")
                        for ref in page["field_projection"][key]
                        if ref in fields_by_object.get(object_ref, set())
                    ))
                    if projected:
                        output_refs = projected
                        output_projection = {
                            "source": "AUTO_DERIVED_OUTPUT_PROJECTION",
                            "derivation_basis": "SINGLE_FEATURE_OBJECT_AND_CANONICAL_PAGE_FIELD_INTERSECTION",
                            "page_contract_refs": [page["page_id"] for page in candidates],
                            "business_object_ref": object_ref,
                            "field_intersection": projected,
                            "provenance": ["PAGE_INTERACTION_CONTRACT", "BUSINESS_FIELD_MODEL", "PAGE_FEATURE_MAPPING"],
                        }
            grants = permission_by_action.get(action_id, [])
            action.update({
                "label_zh": normalized_label, "feature_ref": feature_ref,
                "business_object_refs": object_by_feature.get(feature_ref, []), "action_kind": kind,
                "actor_or_subject": list(dict.fromkeys(item["role_id"] for item in grants)) or (["SYSTEM"] if kind == "SYSTEM" else []),
                "required_roles": list(dict.fromkeys(item["role_id"] for item in grants)),
                "object_relationship": "ROLE_PERMISSION_DATA_SCOPE_MATCH",
                "allowed_states": list(action.get("preconditions", ())),
                "input_field_refs": input_refs, "output_field_refs": output_refs,
                "output_projection": output_projection,
                "permission_ref": [f"{item['role_id']}:{feature_ref}:{action_id}" for item in grants],
                "data_scope_ref": list(dict.fromkeys(item.get("data_scope", "") for item in grants if item.get("data_scope"))),
                "audit_required": kind != "QUERY", "ui_carrier_required": kind != "SYSTEM",
                "provenance_refs": list(action.get("business_rule_refs", ())),
            })
            normalization["records"].append({"source_phrase": label, "source_intent_ref": feature_ref,
                "canonical_action_ref": action_id, "normalization_reason": normalization_reason,
                "classification": "CANONICAL_ACTION"})
            carrier = "SYSTEM_TRIGGER" if kind == "SYSTEM" else "PRIMARY_BUTTON" if kind == "COMMAND" else "LINK"
            for page in related_pages:
                page["action_projection"].append({"action_ref": action_id, "carrier": {"type": carrier,
                    "component_ref": f"{page['page_id'].lower()}-{action_id.lower()}"},
                    "interaction": {"container": page["interaction_container"]["selected"]},
                    "input_field_refs": input_refs, "allowed_states": action["allowed_states"],
                    "result": {"state": action.get("resulting_state", "UNCHANGED")}})
            canonical_actions.append(action)
        group["actions"] = canonical_actions
        canonical_groups.append(group)
    result["features"] = canonical_groups
    if metadata_action_ids:
        for page in page_contracts.get("pages", ()):
            page["action_refs"] = [ref for ref in page.get("action_refs", ()) if ref not in metadata_action_ids]
    return result, normalization


def canonicalize_cross_surface(value: Mapping[str, Any], field_model: Mapping[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(dict(value))
    result["schema_version"] = "AIPE_CROSS_SURFACE_DATA_RESPONSIBILITY_V1"
    resolver = BusinessFieldReferenceResolver(field_model)
    rows = result.pop("rows", result.get("objects", []))
    result["objects"] = rows
    for row in rows:
        object_ref = row.pop("object_id", row.get("object_ref"))
        row["object_ref"] = object_ref
        row["consumers"] = row.pop("consumer", row.get("consumers", []))
        row["page_refs"] = row.pop("result_projection", row.get("page_refs", []))
        actions = row.pop("actions", [])
        row.setdefault("create_actions", actions)
        for key in ("edit_actions", "review_actions", "publish_actions", "view_actions", "journey_refs"):
            row.setdefault(key, [])
        row.setdefault("field_overrides", {})
        canonical = []
        for ref in row.pop("key_field_refs", []):
            resolved = resolver.resolve(ref, [object_ref])
            if resolved.status != "RESOLVED": raise ValueError(f"{resolved.status}:{object_ref}:{ref}")
            canonical.extend(resolved.references)
        row["canonical_field_refs"] = canonical
        row.setdefault("default", {"producer": row.get("producer", []), "maintainer": row.get("maintainer", [])})
        for key in ("single_authority_check", "upstream_write_check", "object_name", "reconciliation_id"):
            row.pop(key, None)
    result["object_count"] = len(rows)
    return result


class ProductToDesignSemanticIntegrityGate:
    def evaluate(self, artifacts: Mapping[str, Any]) -> Dict[str, Any]:
        findings: list[Dict[str, str]] = []
        fields = artifacts["AIPE_BUSINESS_FIELD_MODEL_V1"]
        actions = artifacts["AIPE_FEATURE_ACTION_MODEL_V2"]
        pages = artifacts["AIPE_PAGE_INTERACTION_CONTRACT_V1"]
        cross = artifacts["AIPE_CROSS_SURFACE_DATA_RESPONSIBILITY_V1"]
        field_ids: set[str] = set()
        for obj in fields.get("objects", ()):
            for field in obj.get("fields", ()):
                fid = field["field_id"]
                if fid in field_ids: findings.append({"code": "DUPLICATE_FIELD_ID", "subject": fid})
                field_ids.add(fid)
                if not field.get("provenance_refs"): findings.append({"code": "FIELD_WITHOUT_PROVENANCE", "subject": fid})
        actions_by_id: Dict[str, Mapping[str, Any]] = {}
        for group in actions.get("features", ()):
            if not group.get("actions"):
                findings.append({"code": "FEATURE_WITHOUT_ACTION", "subject": group.get("feature_id", "UNKNOWN")})
            for action in group.get("actions", ()):
                action_id = action["action_id"]
                actions_by_id[action_id] = action
                if action.get("action_kind") not in CANONICAL_ACTION_KINDS: findings.append({"code": "UNCANONICAL_ACTION", "subject": action_id})
                if action.get("classification") in FORBIDDEN_ACTION_CLASSES or action.get("label_zh") in {"管理", "申请", "通过", "展示", "PRESERVE_REQUIREMENT"}:
                    findings.append({"code": "ACTION_PLACEHOLDER_CONTAMINATION", "subject": action_id})
                if action.get("action_kind") != "SYSTEM" and not action.get("permission_ref"):
                    findings.append({"code": "HUMAN_ACTION_WITHOUT_PERMISSION", "subject": action_id})
                if action.get("action_kind") == "COMMAND" and not action.get("resulting_state"):
                    findings.append({"code": "COMMAND_WITHOUT_STATE_OR_EFFECT", "subject": action_id})
                if action.get("action_kind") == "QUERY" and not action.get("output_field_refs"):
                    findings.append({"code": "QUERY_WITHOUT_OUTPUT_PROJECTION", "subject": action_id})
        projected: set[str] = set()
        page_ids: set[str] = set()
        all_page_ids = {page["page_id"] for page in pages.get("pages", ())}
        projection_ids = {
            row["page_id"] for row in artifacts.get("PAGE_FEATURE_MAPPING_V1", {}).get("pages", ())
        }
        projection_ids.update(
            row["page_id"] for row in pages.get("aggregate_page_projections", {}).get("projections", ())
        )
        if not projection_ids:
            projection_ids.update(
                page.get("canonical_page_ref") for page in pages.get("pages", ())
                if page.get("object_type", "PAGE") == "PAGE" and page.get("canonical_page_ref")
            )
        for page in pages.get("pages", ()):
            if page["page_id"] in page_ids: findings.append({"code": "DUPLICATE_PAGE_PROJECTION", "subject": page["page_id"]})
            page_ids.add(page["page_id"])
            object_type = page.get("object_type", "PAGE")
            if object_type not in PAGE_OBJECT_TYPES:
                findings.append({"code": "INVALID_PAGE_OBJECT_TYPE", "subject": page["page_id"]})
            if object_type == "PAGE":
                if not page.get("feature_refs"):
                    findings.append({"code": "PAGE_WITHOUT_FEATURE", "subject": page["page_id"]})
                if not page.get("canonical_page_ref"):
                    findings.append({"code": "PAGE_WITHOUT_CANONICAL_PROJECTION", "subject": page["page_id"]})
                elif page["canonical_page_ref"] not in projection_ids:
                    findings.append({"code": "ORPHAN_PAGE_PROJECTION", "subject": page["page_id"]})
            else:
                parent = page.get("parent_page_ref")
                if not parent:
                    findings.append({"code": "MISSING_PARENT_PAGE_REF", "subject": page["page_id"]})
                elif parent not in all_page_ids:
                    findings.append({"code": "INVALID_INTERNAL_VIEW_PARENT", "subject": page["page_id"]})
            projected.update(ref for refs in page.get("field_projection", {}).values() for ref in refs)
            carrier_actions = {item["action_ref"] for item in page.get("action_projection", ()) if item.get("carrier", {}).get("type") in ALL_CARRIERS}
            if object_type != "PAGE" and page.get("action_refs") and not carrier_actions:
                findings.append({"code": "MISSING_CARRIER_ACTION", "subject": page["page_id"]})
            for ref in page.get("action_refs", ()):
                if ref not in carrier_actions and actions_by_id.get(ref, {}).get("ui_carrier_required", True):
                    findings.append({"code": "ACTION_WITHOUT_UI_CARRIER", "subject": f"{page['page_id']}:{ref}"})
            for ref in projected - field_ids:
                findings.append({"code": "UNRESOLVED_FIELD_REFERENCE", "subject": ref})
        for obj in cross.get("objects", ()):
            if not obj.get("producer") and not obj.get("default", {}).get("producer"):
                findings.append({"code": "UNOWNED_BUSINESS_FIELD", "subject": obj["object_ref"]})
            if "UPSTREAM_MASTER_DATA" in obj.get("authority_sources", ()):
                overrides = obj.get("field_overrides", {})
                if any(item.get("editable") is True for item in overrides.values()):
                    findings.append({"code": "INVALID_MASTER_DATA_WRITE", "subject": obj["object_ref"]})
        codes = {
            "DUPLICATE_FIELD_ID", "UNRESOLVED_FIELD_REFERENCE", "AMBIGUOUS_FIELD_REFERENCE",
            "FIELD_WITHOUT_PROVENANCE", "UNCANONICAL_ACTION", "ACTION_WITHOUT_UI_CARRIER",
            "UNOWNED_BUSINESS_FIELD", "INVALID_MASTER_DATA_WRITE", "DUPLICATE_PAGE_PROJECTION",
            "FEATURE_WITHOUT_ACTION", "QUERY_WITHOUT_OUTPUT_PROJECTION", "PAGE_WITHOUT_FEATURE",
            "PAGE_WITHOUT_CANONICAL_PROJECTION", "ORPHAN_PAGE_PROJECTION", "INVALID_PAGE_OBJECT_TYPE",
            "MISSING_PARENT_PAGE_REF", "INVALID_INTERNAL_VIEW_PARENT", "MISSING_CARRIER_ACTION",
        }
        counts = {code: sum(1 for item in findings if item["code"] == code) for code in codes}
        return {"gate_id": "MG-PRODUCT-TO-DESIGN-SEMANTIC-INTEGRITY",
                "status": "PASS" if not findings else "FAIL", "blocking": bool(findings),
                "counts": counts, "findings": findings}


def representative_reconciliation(queue: Mapping[str, Any]) -> Dict[str, Any]:
    allowed = {"NO_CHANGE", "NON_MATERIAL_FIELD_DELTA", "MATERIAL_PAGE_CONTRACT_DELTA", "PATTERN_BREAK"}
    findings = []
    classifications = []
    for item in queue.get("items", ()):
        classification = "PATTERN_BREAK" if item.get("pattern_break") else item.get("classification", "NO_CHANGE")
        if classification not in allowed: findings.append(f"UNKNOWN_RECONCILIATION_CLASS:{item.get('page_id')}")
        classifications.append({"page_id": item.get("page_id"), "classification": classification})
    pattern_break = bool(queue.get("pattern_break")) or any(item["classification"] == "PATTERN_BREAK" for item in classifications)
    return {"schema_version": "AIPE_REPRESENTATIVE_DESIGN_RECONCILIATION_V1",
            "status": "FAIL" if findings else "PASS", "pattern_break": pattern_break,
            "route": "HG_Q2_REVISION" if pattern_break else "REVISION_QUEUE_BEFORE_BATCH",
            "items": classifications, "findings": findings}


def semantic_hash(value: Mapping[str, Any]) -> str:
    material = yaml.safe_dump(dict(value), allow_unicode=True, sort_keys=True).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def human_surface_feature_view(feature: Mapping[str, Any], actions: Iterable[Mapping[str, Any]],
                               permissions: Iterable[Mapping[str, Any]], surface_roles: Iterable[str]) -> Dict[str, Any]:
    """Chinese-first projection containing only permissions relevant to one surface."""
    roles = set(surface_roles)
    relevant_permissions = [dict(item) for item in permissions
                            if item.get("feature_id") == feature.get("feature_id") and item.get("role_id") in roles]
    allowed_action_ids = {item.get("action_id") for item in relevant_permissions if item.get("permission") != "DENY"}
    relevant_actions = [dict(item) for item in actions if item.get("action_id") in allowed_action_ids]
    return {"feature_id": feature.get("feature_id"), "功能": feature.get("name", feature.get("name_zh")),
            "本页面角色": sorted(roles), "本页面Action": relevant_actions,
            "本页面Permission": relevant_permissions,
            "完整PermissionMatrix": "MACHINE_ASSET_ONLY"}
