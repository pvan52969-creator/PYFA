from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Sequence, Tuple

import yaml


ACCOUNTED = {"COVERED", "DEFERRED_WITH_REASON", "OUT_OF_SCOPE_CONFIRMED", "HUMAN_DECISION_REQUIRED"}
FAIL_STATUSES = {"PARTIALLY_COVERED", "DISTORTED", "MISSING", "OVER_INFERRED"}
DEFER_TARGETS = {"POST_Q1_PRODUCT_FUNCTIONAL_MODEL", "PRE_HG_Q3", "PRE_HG_D1", "ENGINEERING_ONLY", "EXTERNAL_INTEGRATION_LATER"}
DIMENSION_KEYS = (
    "actors", "business_roles", "business_objects", "capabilities", "actions",
    "input_or_field_hints", "output_or_result_hints", "state_hints", "transition_hints",
    "business_rule_hints", "permission_hints", "data_scope_hints", "visibility_hints",
    "cross_role_interaction_hints", "cross_domain_relationship_hints", "external_dependency_hints",
    "negative_or_exception_hints", "statistics_or_export_hints", "audit_or_traceability_hints",
)
EXTRACTION_METRICS = {
    "actor_extraction": ("actors", "business_roles"),
    "business_object_extraction": ("business_objects",),
    "capability_action_extraction": ("capabilities", "actions"),
    "rule_hint_extraction": ("business_rule_hints", "permission_hints", "data_scope_hints", "visibility_hints"),
    "lifecycle_hint_extraction": ("state_hints", "transition_hints"),
}


def canonical_hash(value: Mapping[str, Any]) -> str:
    raw = yaml.safe_dump(dict(value), allow_unicode=True, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def deterministic_source_unit_id(requirement_source_id: str, locator: Mapping[str, Any], content: str) -> str:
    material = json.dumps({"source": requirement_source_id, "locator": dict(locator), "content": content},
                          ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "RSU-" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:20]


@dataclass(frozen=True)
class CompletenessResult:
    status: str
    metrics: Mapping[str, Any]
    findings: Tuple[str, ...]


class ProductIntentCompletenessValidator:
    """Deterministic accounting authority; it never performs semantic extraction."""

    @staticmethod
    def _material(intents: Iterable[Mapping[str, Any]]) -> Tuple[Mapping[str, Any], ...]:
        return tuple(item for item in intents if item.get("materiality") == "MATERIAL"
                     and not item.get("duplicate_of"))

    @staticmethod
    def _extraction(intents: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> str:
        relevant = [item for item in intents if any(item.get("semantic_dimensions", {}).get(key) for key in keys)]
        return "PASS" if relevant and all(item.get("accounting_status") not in FAIL_STATUSES for item in relevant) else "FAIL"

    def validate(self, catalog: Mapping[str, Any], reconciliation: Mapping[str, Any], *,
                 requirement_group_total: int, requirement_group_mapped: int,
                 hidden_material_ambiguities: int = 0,
                 unclassified_material_unknowns: int = 0) -> CompletenessResult:
        findings = []
        intents = self._material(catalog.get("atomic_intents", ()))
        source_units = {item.get("source_unit_id") for item in catalog.get("source_units", ())}
        product_elements = {item.get("product_element_id"): item for item in catalog.get("product_elements", ())}
        intent_ids = {item.get("atomic_intent_id") for item in catalog.get("atomic_intents", ())}
        if len(intent_ids) != len(catalog.get("atomic_intents", ())): findings.append("DUPLICATE_ATOMIC_INTENT_ID")
        if not source_units: findings.append("Q1_PRODUCT_INTENT_SOURCE_NOT_RELIABLY_PARSED")
        for item in catalog.get("atomic_intents", ()):
            if not set(item.get("source_unit_refs", ())) <= source_units: findings.append("SOURCE_TO_ATOMIC_TRACE_BROKEN")
            status = item.get("accounting_status")
            if status == "DEFERRED_WITH_REASON" and (item.get("defer_target") not in DEFER_TARGETS or not item.get("reason")):
                findings.append("INVALID_DEFERRED_ACCOUNTING")
            if status == "OUT_OF_SCOPE_CONFIRMED" and not item.get("out_of_scope_ref"):
                findings.append("OUT_OF_SCOPE_CONFIRMATION_REQUIRED")
            if status == "HUMAN_DECISION_REQUIRED" and not item.get("human_decision_ref"):
                findings.append("HUMAN_DECISION_ITEM_PROVENANCE_REQUIRED")
            for ref in item.get("product_element_refs", ()):
                if ref not in product_elements: findings.append("ATOMIC_TO_PRODUCT_TRACE_BROKEN")
            if item.get("materiality") == "MATERIAL":
                dims = item.get("semantic_dimensions", {})
                if not (dims.get("actors") or dims.get("business_roles")): findings.append("MISSING_ACTOR")
                if not dims.get("business_objects"): findings.append("OBJECT_LOSS")
                if not (dims.get("capabilities") or dims.get("actions")): findings.append("ACTION_LOSS")
        orphan = 0
        over_inferred = 0
        for element_id, element in product_elements.items():
            refs = set(element.get("atomic_intent_refs", ()))
            provenance = element.get("provenance_classification")
            decision = element.get("human_decision_ref", {})
            if refs - intent_ids: findings.append("PRODUCT_TO_ATOMIC_TRACE_BROKEN")
            if not refs and not (provenance == "HUMAN_CONFIRMED" and decision.get("decision_item_id")):
                orphan += 1
                over_inferred += 1
            for ref in refs:
                source = next((item for item in catalog.get("atomic_intents", ()) if item.get("atomic_intent_id") == ref), {})
                if element_id not in source.get("product_element_refs", ()): findings.append("REVERSE_PRODUCT_PROVENANCE_BROKEN")
        unresolved_conflicts = sum(item.get("materiality") == "MATERIAL" and item.get("classification") in {"UNRESOLVED_CONFLICT", "AMBIGUOUS"}
                                   for item in reconciliation.get("source_conflicts", ()))
        unresolved_entities = sum(item.get("materiality") == "MATERIAL" and item.get("classification") == "UNKNOWN"
                                  for item in reconciliation.get("entity_groups", ()))
        hidden = hidden_material_ambiguities + unresolved_entities
        counts = {status: sum(item.get("accounting_status") == status for item in intents)
                  for status in ACCOUNTED | FAIL_STATUSES}
        accounted = sum(counts[status] for status in ACCOUNTED)
        total = len(intents)
        group_rate = 1.0 if requirement_group_total == 0 else requirement_group_mapped / requirement_group_total
        metrics: Dict[str, Any] = {
            "source_requirement_group_coverage": group_rate,
            "atomic_intent_total": total,
            "atomic_intent_accounted_for": accounted,
            "atomic_intent_accounted_for_rate": 1.0 if total == 0 else accounted / total,
            "unmapped_material_atomic_intents": counts["MISSING"],
            "partially_covered_material_atomic_intents": counts["PARTIALLY_COVERED"],
            "distorted_material_atomic_intents": counts["DISTORTED"],
            "over_inferred_material_product_intents": counts["OVER_INFERRED"] + over_inferred,
            "hidden_material_ambiguities": hidden,
            "unresolved_source_conflicts": unresolved_conflicts,
            "unclassified_material_unknowns": unclassified_material_unknowns,
            "orphan_product_intents": orphan,
            "cross_domain_entity_reconciliation": "PASS" if not unresolved_entities else "FAIL",
        }
        for name, keys in EXTRACTION_METRICS.items(): metrics[name] = self._extraction(intents, keys)
        strict_zero = ("unmapped_material_atomic_intents", "partially_covered_material_atomic_intents",
                       "distorted_material_atomic_intents", "over_inferred_material_product_intents",
                       "hidden_material_ambiguities", "unresolved_source_conflicts",
                       "unclassified_material_unknowns", "orphan_product_intents")
        passes = (group_rate == 1.0 and metrics["atomic_intent_accounted_for_rate"] == 1.0
                  and all(metrics[key] == 0 for key in strict_zero)
                  and all(metrics[key] == "PASS" for key in (*EXTRACTION_METRICS, "cross_domain_entity_reconciliation"))
                  and not findings)
        return CompletenessResult("PASS" if passes else "FAIL", metrics, tuple(sorted(set(findings))))


class ProductIntentProjectionPolicy:
    MATERIAL_FIELDS = {"positioning", "scope", "applications", "actors", "business_objects", "business_loops",
                       "rules", "reconciliations", "source_constraints", "safe_inferences", "human_decisions",
                       "deferrals", "out_of_scope", "upstream_dependencies", "provenance_summary"}

    @staticmethod
    def bind(catalog: Mapping[str, Any], product_candidate: Mapping[str, Any], details: Mapping[str, Any]) -> Dict[str, Any]:
        unsupported = set(details) - ProductIntentProjectionPolicy.MATERIAL_FIELDS
        if unsupported: raise ValueError("HUMAN_VIEW_UNSUPPORTED_SEMANTIC:" + ",".join(sorted(unsupported)))
        authority = _scalar_strings({"catalog": catalog, "product_candidate": product_candidate})
        invented = _scalar_strings(details) - authority
        if invented: raise ValueError("HUMAN_VIEW_UNSUPPORTED_SEMANTIC:" + ",".join(sorted(invented)))
        return {"schema_version": "AIPE_Q1_HUMAN_VIEW_V1", "display_name": "第 1/5 个关键确认 · 产品目标确认",
                "machine_id": "HG-Q1", "catalog_hash": canonical_hash(catalog),
                "product_candidate_hash": canonical_hash(product_candidate), "details": dict(details)}

    @staticmethod
    def validate_fresh(view: Mapping[str, Any], catalog: Mapping[str, Any], product_candidate: Mapping[str, Any]) -> Tuple[str, ...]:
        findings = []
        if view.get("catalog_hash") != canonical_hash(catalog): findings.append("ATOMIC_INTENT_CATALOG_STALE")
        if view.get("product_candidate_hash") != canonical_hash(product_candidate): findings.append("PRODUCT_CANDIDATE_OR_HUMAN_VIEW_STALE")
        return tuple(findings)


def source_staleness(catalog: Mapping[str, Any], current_source_hashes: Mapping[str, str]) -> Tuple[str, ...]:
    expected = {item["requirement_source_id"]: item["source_sha256"] for item in catalog.get("source_bindings", ())}
    return () if expected == dict(current_source_hashes) else ("ATOMIC_INTENT_CATALOG_STALE", "PRODUCT_CANDIDATE_STALE", "HUMAN_VIEW_STALE")


def downstream_intent_handoff(catalog_ref: str, catalog_hash: str, accepted_candidate_ref: str,
                              deferred_target: str = "POST_Q1_PRODUCT_FUNCTIONAL_MODEL") -> Dict[str, Any]:
    if not catalog_ref or len(catalog_hash) != 64: raise ValueError("ATOMIC_INTENT_HANDOFF_INVALID")
    return {"accepted_product_candidate_ref": accepted_candidate_ref, "atomic_intent_catalog_ref": catalog_ref,
            "atomic_intent_catalog_hash": catalog_hash, "resolve_deferred_target": deferred_target}


def validate_deferred_resolution(catalog: Mapping[str, Any], stage: str) -> Tuple[str, ...]:
    unresolved = [item.get("atomic_intent_id", "UNKNOWN") for item in catalog.get("atomic_intents", ())
                  if item.get("materiality") == "MATERIAL"
                  and item.get("accounting_status") == "DEFERRED_WITH_REASON"
                  and item.get("defer_target") == stage]
    return tuple("DEFERRED_INTENT_UNRESOLVED_AT_TARGET:" + str(item) for item in unresolved)


def apply_human_decision_items(catalog: Mapping[str, Any], *, gate_id: str, response_ref: str,
                               revision: int, decision_items: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Returns a refreshed catalog with item-granular provenance; never applies a response file globally."""
    updated = deepcopy_mapping(catalog)
    by_id = {item.get("atomic_intent_id"): item for item in updated.get("atomic_intents", ())}
    seen = set()
    for decision in decision_items:
        decision_item_id = str(decision.get("decision_item_id", "")).strip()
        refs = tuple(decision.get("atomic_intent_refs", ()))
        if not decision_item_id or not refs: raise ValueError("HUMAN_DECISION_ITEM_MAPPING_REQUIRED")
        for ref in refs:
            if ref not in by_id: raise ValueError("HUMAN_DECISION_ATOMIC_INTENT_UNKNOWN:" + str(ref))
            if ref in seen: raise ValueError("HUMAN_DECISION_ATOMIC_INTENT_DUPLICATE:" + str(ref))
            seen.add(ref)
            by_id[ref]["human_decision_ref"] = {"gate_id": gate_id, "response_ref": response_ref,
                                                  "decision_item_id": decision_item_id, "revision": revision}
            by_id[ref]["provenance_classification"] = "HUMAN_CONFIRMED"
            if by_id[ref].get("accounting_status") == "HUMAN_DECISION_REQUIRED":
                by_id[ref]["accounting_status"] = "COVERED"
    return updated


def deepcopy_mapping(value: Mapping[str, Any]) -> Dict[str, Any]:
    return json.loads(json.dumps(value, ensure_ascii=False))


def _scalar_strings(value: Any) -> set:
    if isinstance(value, Mapping):
        return set().union(*(_scalar_strings(item) for item in value.values()), set())
    if isinstance(value, (list, tuple, set)):
        return set().union(*(_scalar_strings(item) for item in value), set())
    return {str(value)} if isinstance(value, (str, int, float, bool)) else set()


def candidate9_q1_upgrade_plan(snapshot: Mapping[str, Any]) -> Dict[str, Any]:
    if snapshot.get("current_node") == "DELIVERY_COMPLETE" or snapshot.get("status") in {"COMPLETE", "DELIVERY_COMPLETE"}:
        return {"terminal": True, "target_node": "DELIVERY_COMPLETE", "mutate": False}
    if snapshot.get("profile") in {"CURRENT_QUICK", "CURRENT_NORMAL"}: return {"applicable": False, "mutate": False}
    if snapshot.get("current_node") == "PRODUCT_SCOPE_ACCEPTANCE" and snapshot.get("status") == "SUSPENDED":
        return {"applicable": True, "preserve_human_decisions": True, "preserve_open_gate": True,
                "target_node": "REQUIREMENT_SOURCE_NORMALIZATION", "fresh_source_read_required": True}
    return {"applicable": False, "requires_explicit_revalidation": True, "mutate": False}
