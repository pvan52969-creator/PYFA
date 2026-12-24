from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Sequence

from .design_baseline import canonical_design_hash


SECTION_EXPERIENCE_ROLES = {
    "PRIMARY_WORK_CONTEXT", "CONTENT_DISCOVERY", "PERSONAL_CONTEXT", "TASK_CONTEXT",
    "APPLICATION_PROGRESS", "SERVICE_ENTRY", "ENTITY_DISCOVERY", "STATUS_SUMMARY",
    "CONTENT_FEED", "QUICK_ACTION_GROUP", "ALERT_CONTEXT", "RECENT_ACTIVITY",
    "RECOMMENDED_CONTENT", "WORK_QUEUE",
}
SECTION_PRESENTATION_PATTERNS = {
    "SUMMARY_CARD", "SUMMARY_METRICS", "RECENT_ITEM_LIST", "ENTITY_CARDS",
    "FEATURED_ENTITY_CARDS", "CONTENT_CARDS", "CONTENT_FEED", "STATUS_LIST",
    "TASK_LIST", "APPLICATION_PROGRESS_LIST", "SERVICE_ENTRY_GRID", "QUICK_ACTION_GRID",
    "WORK_QUEUE", "TIMELINE", "COMPACT_LIST", "HERO_SUMMARY",
}
SECTION_DATA_MODES = {
    "SUMMARY", "DYNAMIC_LIST", "RECENT_ITEMS", "FEATURED_ITEMS", "STATUS_AGGREGATE",
    "COUNT_AND_PREVIEW", "ENTRY_ONLY", "STATIC_CONTENT", "USER_CONTEXT",
}
CARRIER_TYPES = {"MODAL", "DRAWER", "CONFIRMATION", "INLINE_PANEL", "POPOVER", "FULL_PAGE_HANDOFF"}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def validate_section_experience(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    role, pattern, mode = value.get("experience_role"), value.get("presentation_pattern"), value.get("data_mode")
    if role not in SECTION_EXPERIENCE_ROLES:
        findings.append(_finding("SECTION_EXPERIENCE_ROLE_MISSING_OR_INVALID"))
    if pattern not in SECTION_PRESENTATION_PATTERNS:
        findings.append(_finding("SECTION_PRESENTATION_PATTERN_MISSING_OR_INVALID"))
    if mode not in SECTION_DATA_MODES:
        findings.append(_finding("SECTION_DATA_MODE_MISSING_OR_INVALID"))
    if value.get("content_density") not in {"SPARSE", "STANDARD", "DENSE"}:
        findings.append(_finding("SECTION_CONTENT_DENSITY_MISSING_OR_INVALID"))
    if value.get("priority") not in {"PRIMARY", "SECONDARY", "TERTIARY"}:
        findings.append(_finding("SECTION_PRIORITY_MISSING_OR_INVALID"))
    if not value.get("action_projection"):
        findings.append(_finding("SECTION_ACTION_PROJECTION_MISSING"))
    if not value.get("source_authority"):
        findings.append(_finding("SECTION_EXPERIENCE_AUTHORITY_MISSING"))
    if pattern in {"SUMMARY_CARD", "SUMMARY_METRICS", "HERO_SUMMARY"} and not value.get("summary_projection"):
        findings.append(_finding("SUMMARY_SECTION_WITHOUT_SUMMARY_PROJECTION"))
    if pattern in {"CONTENT_FEED", "CONTENT_CARDS"} and not value.get("item_projection"):
        findings.append(_finding("FEED_SECTION_WITHOUT_FEED_PROJECTION"))
    if pattern in {"ENTITY_CARDS", "FEATURED_ENTITY_CARDS"} and not value.get("item_projection"):
        findings.append(_finding("ENTITY_SECTION_WITHOUT_ENTITY_PROJECTION"))
    if mode in {"DYNAMIC_LIST", "RECENT_ITEMS", "FEATURED_ITEMS", "COUNT_AND_PREVIEW"} and pattern == "SUMMARY_CARD":
        findings.append(_finding("DYNAMIC_SECTION_RENDERED_AS_STATIC_ENTRY"))
    if pattern in {"ENTRY_CARD", "SECTION_CARD"}:
        findings.append(_finding("SECTION_DEFAULT_ENTRY_CARD_FALLBACK"))
    return findings


SAFE_SECTION_PATTERNS = {
    "TASK_SUMMARY": ("TASK_CONTEXT", "TASK_LIST", "COUNT_AND_PREVIEW"),
    "CONTENT_DISCOVERY": ("CONTENT_DISCOVERY", "FEATURED_ENTITY_CARDS", "FEATURED_ITEMS"),
    "PERSONAL_CONTEXT": ("PERSONAL_CONTEXT", "SUMMARY_CARD", "USER_CONTEXT"),
    "CONTENT_FEED": ("CONTENT_FEED", "CONTENT_FEED", "RECENT_ITEMS"),
    "SERVICE_ENTRY": ("SERVICE_ENTRY", "SERVICE_ENTRY_GRID", "ENTRY_ONLY"),
}


def derive_section_experience(section: Mapping[str, Any], *, page_ref: str,
                              source_authority: Mapping[str, Any]) -> Dict[str, Any]:
    purpose = str(section.get("experience_role") or section.get("section_type") or "")
    candidates = section.get("presentation_candidates", ())
    if len(candidates) > 1 or purpose not in SAFE_SECTION_PATTERNS:
        raise ValueError("HUMAN_DECISION_REQUIRED:SECTION_EXPERIENCE")
    role, pattern, data_mode = SAFE_SECTION_PATTERNS[purpose]
    value = {
        "schema_version": "AIPE_AGGREGATE_SECTION_EXPERIENCE_CONTRACT_V1",
        "page_ref": page_ref, "section_ref": str(section["section_id"]),
        "experience_role": role, "presentation_pattern": pattern,
        "content_density": section.get("content_density", "STANDARD"),
        "priority": section.get("priority", "SECONDARY"), "data_mode": data_mode,
        "source_mode": section.get("source_mode", "CANONICAL_SECTION_SOURCE"),
        "item_projection": copy.deepcopy(section.get("item_projection", section.get("data_projection", {}))),
        "summary_projection": copy.deepcopy(section.get("summary_projection", {})),
        "status_projection": copy.deepcopy(section.get("status_projection", {})),
        "max_items": int(section.get("max_items", 6)), "ordering_rule": str(section.get("ordering_rule", "CONTRACT_DEFINED")),
        "primary_action": section.get("primary_action"), "secondary_actions": list(section.get("secondary_actions", ())),
        "action_projection": list(section.get("action_refs", ())),
        "empty_behavior": copy.deepcopy(section.get("empty_state", {})),
        "loading_behavior": copy.deepcopy(section.get("loading_state", {})),
        "error_behavior": copy.deepcopy(section.get("error_state", {})),
        "responsive_behavior": copy.deepcopy(section.get("responsive_behavior", {"375": "PRIORITY_STACK", "1440": "CONTRACT_DEFINED"})),
        "source_authority": copy.deepcopy(dict(source_authority)), "fallback_policy": "FAIL_CLOSED",
    }
    findings = validate_section_experience(value)
    if findings:
        raise ValueError("SECTION_EXPERIENCE_INVALID:" + ",".join(item["code"] for item in findings))
    return value


def promote_section_experience(composition: Mapping[str, Any], experience: Mapping[str, Any], *,
                               composition_ref: str, human_decision_refs: Sequence[str],
                               inferred_from: Sequence[str], promoted_experience_ref: str) -> Dict[str, Any]:
    if experience.get("section_ref") not in {s.get("section_id") for s in composition.get("content_sections", ())}:
        raise ValueError("SECTION_EXPERIENCE_COMPOSITION_REF_MISMATCH")
    if validate_section_experience(experience):
        raise ValueError("SECTION_EXPERIENCE_PROMOTION_INVALID")
    return {"schema_version": "AIPE_AGGREGATE_SECTION_EXPERIENCE_PROMOTION_V1",
            "composition_ref": composition_ref, "section_ref": experience["section_ref"],
            "source_hash": canonical_design_hash(composition), "human_decision_refs": list(human_decision_refs),
            "inferred_from": list(inferred_from), "promoted_experience_ref": promoted_experience_ref,
            "promoted_hash": canonical_design_hash(experience), "supersedes": experience.get("supersedes"),
            "provenance": list(experience.get("source_authority", {}).get("provenance_refs", ()))}


def select_section_renderer(experience: Mapping[str, Any], *, authority_ref: str) -> Dict[str, Any]:
    findings = validate_section_experience(experience)
    if findings:
        raise ValueError("SECTION_EXPERIENCE_MISSING_OR_INVALID")
    return {"schema_version": "AIPE_SECTION_RENDERER_SELECTION_CONTRACT_V1",
            "section_ref": experience["section_ref"],
            "experience_ref": f"section-experience:{experience['page_ref']}:{experience['section_ref']}",
            "renderer_pattern": experience["presentation_pattern"],
            "selection_reason": "ACCEPTED_SECTION_EXPERIENCE", "authority_ref": authority_ref}


def validate_carrier_experience(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    if not value.get("trigger_action_ref"):
        findings.append(_finding("CARRIER_TRIGGER_ACTION_MISSING"))
    if value.get("carrier_type") not in CARRIER_TYPES:
        findings.append(_finding("CARRIER_TYPE_MISSING_OR_INVALID"))
    if not value.get("purpose"):
        findings.append(_finding("CARRIER_PURPOSE_MISSING"))
    if not value.get("applicable_roles"):
        findings.append(_finding("CARRIER_ROLE_SCOPE_MISSING"))
    variants = list(value.get("variants", ()))
    if not variants:
        findings.append(_finding("CARRIER_VARIANT_MISSING"))
    if len(value.get("business_object_refs", ())) > 1 and len(variants) < 2:
        findings.append(_finding("CARRIER_MULTI_OBJECT_UNION_WITHOUT_VARIANT"))
    parent_fields, parent_actions = set(value.get("parent_page_field_refs", ())), set(value.get("parent_page_action_refs", ()))
    for variant in variants:
        variant_id = variant.get("variant_id")
        groups = [variant.get(key) for key in ("context_fields", "evidence_fields", "editable_fields", "readonly_fields")]
        if any(group is None for group in groups):
            findings.append(_finding("CARRIER_FIELD_GROUPS_MISSING", variant_id=variant_id))
        if not variant.get("available_actions"):
            findings.append(_finding("CARRIER_AVAILABLE_ACTIONS_MISSING", variant_id=variant_id))
        if not variant.get("pre_state") or not variant.get("result_state"):
            findings.append(_finding("CARRIER_STATE_TRANSITION_MISSING", variant_id=variant_id))
        if not all(key in variant for key in ("success_refresh_target", "close_behavior", "cancel_behavior", "confirmation_behavior")):
            findings.append(_finding("CARRIER_RESULT_BEHAVIOR_MISSING", variant_id=variant_id))
        fields = set().union(*(set(group or ()) for group in groups))
        actions = set(variant.get("available_actions", ()))
        if parent_fields and fields == parent_fields:
            findings.append(_finding("CARRIER_PARENT_FIELD_UNION", variant_id=variant_id))
        if parent_actions and actions == parent_actions:
            findings.append(_finding("CARRIER_PARENT_ACTION_UNION", variant_id=variant_id))
        if set(variant.get("editable_fields", ())) & set(variant.get("readonly_fields", ())):
            findings.append(_finding("CARRIER_FIELD_GROUP_OVERLAP", variant_id=variant_id))
    return findings


def derive_action_carrier_experience(action: Mapping[str, Any], interaction: Mapping[str, Any], *,
                                     variants: Sequence[Mapping[str, Any]], source_authority: Mapping[str, Any]) -> Dict[str, Any]:
    if not action.get("action_ref") or interaction.get("carrier_type") not in CARRIER_TYPES:
        raise ValueError("ACTION_CARRIER_SOURCE_INCOMPLETE")
    if len(interaction.get("business_object_refs", ())) > 1 and len(variants) < 2:
        raise ValueError("HUMAN_DECISION_REQUIRED:CARRIER_VARIANT")
    value = {"schema_version": "AIPE_ACTION_CARRIER_EXPERIENCE_CONTRACT_V1",
             "trigger_action_ref": action["action_ref"], "parent_page_ref": interaction["parent_page_ref"],
             "carrier_id": interaction["carrier_id"], "carrier_type": interaction["carrier_type"],
             "purpose": action.get("purpose", interaction.get("purpose")),
             "applicable_roles": list(action.get("applicable_roles", ())),
             "data_scope_rules": list(action.get("data_scope_rules", ())),
             "business_object_refs": list(interaction.get("business_object_refs", ())),
             "target_object_ref": action.get("target_object_ref"),
             "preconditions": list(action.get("preconditions", ())), "pre_state": action.get("pre_state"),
             "variants": copy.deepcopy(list(variants)), "source_authority": copy.deepcopy(dict(source_authority)),
             "fallback_policy": "FAIL_CLOSED"}
    findings = validate_carrier_experience(value)
    if findings:
        raise ValueError("ACTION_CARRIER_EXPERIENCE_INVALID:" + ",".join(item["code"] for item in findings))
    return value


def select_carrier_renderer(experience: Mapping[str, Any], *, authority_ref: str) -> Dict[str, Any]:
    if validate_carrier_experience(experience):
        raise ValueError("ACTION_CARRIER_EXPERIENCE_MISSING_OR_INVALID")
    return {"schema_version": "AIPE_CARRIER_RENDERER_SELECTION_CONTRACT_V1",
            "carrier_ref": experience["carrier_id"], "carrier_type": experience["carrier_type"],
            "renderer_type": experience["carrier_type"] + "_RENDERER",
            "variant_strategy": "TRIGGER_ACTION_THEN_CONDITION", "authority_ref": authority_ref}


@dataclass(frozen=True)
class RenderedCarrier:
    carrier_id: str
    carrier_type: str
    variant_id: str
    field_groups: Dict[str, tuple[str, ...]]
    actions: tuple[str, ...]
    transition: Dict[str, Any]
    result_behavior: Dict[str, Any]


class ActionCarrierRenderer:
    def render(self, experience: Mapping[str, Any], *, trigger_action_ref: str,
               role: str, state: str, facts: Mapping[str, Any] | None = None) -> RenderedCarrier:
        findings = validate_carrier_experience(experience)
        if findings:
            raise ValueError("ACTION_CARRIER_EXPERIENCE_INVALID:" + ",".join(item["code"] for item in findings))
        if trigger_action_ref != experience["trigger_action_ref"] or role not in experience["applicable_roles"]:
            raise ValueError("ACTION_CARRIER_NOT_APPLICABLE")
        facts = dict(facts or {})
        matching = []
        for variant in experience["variants"]:
            condition = dict(variant.get("condition", {}))
            condition_ok = all(facts.get(key) == expected for key, expected in condition.items())
            if condition_ok and role in variant.get("applicable_roles", ()) and state in variant.get("applicable_states", ()):
                matching.append(variant)
        if len(matching) != 1:
            raise ValueError("CARRIER_VARIANT_RESOLUTION_NOT_UNIQUE")
        variant = matching[0]
        groups = {key: tuple(variant[key]) for key in ("context_fields", "evidence_fields", "editable_fields", "readonly_fields")}
        return RenderedCarrier(experience["carrier_id"], experience["carrier_type"], variant["variant_id"], groups,
                               tuple(variant["available_actions"]),
                               {"pre_state": variant["pre_state"], "trigger_action": trigger_action_ref,
                                "post_state": variant["result_state"]},
                               {key: variant.get(key) for key in ("result_route", "success_refresh_target", "close_behavior", "cancel_behavior", "confirmation_behavior")})


class SectionExperienceProjectionIntegrityGate:
    gate_id = "MG-SECTION-EXPERIENCE-PROJECTION-INTEGRITY"

    def evaluate(self, sections: Sequence[Mapping[str, Any]], experiences: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        for section in sections:
            section_id = str(section.get("section_id"))
            experience = experiences.get(section_id)
            if not experience:
                findings.append(_finding("SECTION_EXPERIENCE_MISSING", section_id=section_id))
            else:
                findings.extend({**item, "section_id": section_id} for item in validate_section_experience(experience))
        codes = [item["code"] for item in findings]
        counts = {"aggregate_section_without_experience": codes.count("SECTION_EXPERIENCE_MISSING"),
                  "section_pattern_undefined": codes.count("SECTION_PRESENTATION_PATTERN_MISSING_OR_INVALID"),
                  "section_role_undefined": codes.count("SECTION_EXPERIENCE_ROLE_MISSING_OR_INVALID"),
                  "section_data_mode_undefined": codes.count("SECTION_DATA_MODE_MISSING_OR_INVALID"),
                  "section_default_entry_card_fallback": codes.count("SECTION_DEFAULT_ENTRY_CARD_FALLBACK"),
                  "dynamic_section_rendered_as_static_entry": codes.count("DYNAMIC_SECTION_RENDERED_AS_STATIC_ENTRY"),
                  "summary_section_without_summary_projection": codes.count("SUMMARY_SECTION_WITHOUT_SUMMARY_PROJECTION"),
                  "feed_section_without_feed_projection": codes.count("FEED_SECTION_WITHOUT_FEED_PROJECTION"),
                  "entity_section_without_entity_projection": codes.count("ENTITY_SECTION_WITHOUT_ENTITY_PROJECTION")}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class HGQ2SectionExperienceCompletenessGate(SectionExperienceProjectionIntegrityGate):
    gate_id = "MG-HG-Q2-SECTION-EXPERIENCE-COMPLETENESS"


class HGQ2ActionCarrierExperienceCompletenessGate:
    gate_id = "MG-HG-Q2-ACTION-CARRIER-EXPERIENCE-COMPLETENESS"

    def evaluate(self, carriers: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for carrier in carriers for item in validate_carrier_experience(carrier)]
        codes = [item["code"] for item in findings]
        counts = {"carrier_without_trigger_action": codes.count("CARRIER_TRIGGER_ACTION_MISSING"),
                  "carrier_without_purpose": codes.count("CARRIER_PURPOSE_MISSING"),
                  "carrier_without_variant_when_required": codes.count("CARRIER_VARIANT_MISSING") + codes.count("CARRIER_MULTI_OBJECT_UNION_WITHOUT_VARIANT"),
                  "carrier_without_field_groups": codes.count("CARRIER_FIELD_GROUPS_MISSING"),
                  "carrier_without_state_transition": codes.count("CARRIER_STATE_TRANSITION_MISSING"),
                  "carrier_without_result_behavior": codes.count("CARRIER_RESULT_BEHAVIOR_MISSING"),
                  "carrier_without_role_scope": codes.count("CARRIER_ROLE_SCOPE_MISSING"),
                  "carrier_using_parent_action_union": codes.count("CARRIER_PARENT_ACTION_UNION"),
                  "carrier_using_parent_field_union": codes.count("CARRIER_PARENT_FIELD_UNION")}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class CarrierTypeIntegrityGate:
    gate_id = "MG-CARRIER-TYPE-INTEGRITY"

    def evaluate(self, expected: Sequence[Mapping[str, Any]], rendered: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        actual = {item.get("carrier_ref", item.get("carrier_id")): item for item in rendered}
        findings = []
        for carrier in expected:
            item = actual.get(carrier.get("carrier_id"), {})
            if item.get("carrier_type") != carrier.get("carrier_type"):
                findings.append(_finding("CARRIER_TYPE_IGNORED", carrier_ref=carrier.get("carrier_id")))
        codes = [item["code"] for item in findings]
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": {
            "modal_rendered_as_drawer": sum(c.get("carrier_type") == "MODAL" and actual.get(c.get("carrier_id"), {}).get("carrier_type") == "DRAWER" for c in expected),
            "drawer_rendered_as_modal": sum(c.get("carrier_type") == "DRAWER" and actual.get(c.get("carrier_id"), {}).get("carrier_type") == "MODAL" for c in expected),
            "carrier_type_ignored": codes.count("CARRIER_TYPE_IGNORED")}, "findings": findings}


class ActionCarrierUnionLeakageGate(HGQ2ActionCarrierExperienceCompletenessGate):
    gate_id = "MG-ACTION-CARRIER-UNION-LEAKAGE"


class FullPrototypeSectionExperienceIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-SECTION-EXPERIENCE-INTEGRITY"

    def evaluate(self, registry_sections: Sequence[Mapping[str, Any]], rendered_sections: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        rendered = {item.get("section_ref", item.get("section_id")): item for item in rendered_sections}
        findings = []
        for section in registry_sections:
            current = rendered.get(section.get("section_ref"), {})
            if not section.get("experience_ref"):
                findings.append(_finding("SECTION_EXPERIENCE_NOT_CONSUMED"))
            if current.get("renderer_pattern") != section.get("presentation_pattern"):
                findings.append(_finding("SECTION_PATTERN_MISMATCH"))
            if current.get("renderer_pattern") in {"SectionCard", "ENTRY_CARD", "SECTION_CARD"}:
                findings.append(_finding("STATIC_ENTRY_FALLBACK"))
        codes = [item["code"] for item in findings]
        counts = {"wrong_section_renderer": codes.count("SECTION_PATTERN_MISMATCH"),
                  "section_experience_not_consumed": codes.count("SECTION_EXPERIENCE_NOT_CONSUMED"),
                  "section_pattern_mismatch": codes.count("SECTION_PATTERN_MISMATCH"),
                  "static_entry_fallback": codes.count("STATIC_ENTRY_FALLBACK"),
                  "section_dynamic_content_missing": codes.count("SECTION_DYNAMIC_CONTENT_MISSING")}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class FullPrototypeActionCarrierIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-ACTION-CARRIER-INTEGRITY"

    def evaluate(self, registry_carriers: Sequence[Mapping[str, Any]], rendered_carriers: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        rendered = {item.get("carrier_ref", item.get("carrier_id")): item for item in rendered_carriers}
        findings = []
        for carrier in registry_carriers:
            actual = rendered.get(carrier.get("carrier_ref"), {})
            if not carrier.get("experience_ref") or not actual:
                findings.append(_finding("CARRIER_CONTRACT_NOT_CONSUMED"))
                continue
            if actual.get("carrier_type") != carrier.get("carrier_type"):
                findings.append(_finding("WRONG_CARRIER_RENDERER"))
            if actual.get("variant_id") not in carrier.get("variants", ()):
                findings.append(_finding("WRONG_VARIANT"))
            if set(actual.get("actions", ())) - set(carrier.get("available_actions", ())):
                findings.append(_finding("ILLEGAL_ACTION_VISIBLE"))
        codes = [item["code"] for item in findings]
        count_keys = {"carrier_contract_not_consumed": "CARRIER_CONTRACT_NOT_CONSUMED", "wrong_carrier_renderer": "WRONG_CARRIER_RENDERER",
                      "wrong_variant": "WRONG_VARIANT", "wrong_field_group": "WRONG_FIELD_GROUP", "unauthorized_editable_field": "UNAUTHORIZED_EDITABLE_FIELD",
                      "missing_evidence_field": "MISSING_EVIDENCE_FIELD", "illegal_action_visible": "ILLEGAL_ACTION_VISIBLE", "state_transition_mismatch": "STATE_TRANSITION_MISMATCH"}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS",
                "counts": {key: codes.count(code) for key, code in count_keys.items()}, "findings": findings}


class DesignExperienceProjectionIntegrityGate:
    gate_id = "MG-DESIGN-EXPERIENCE-PROJECTION-INTEGRITY"

    def evaluate(self, *results: Mapping[str, Any]) -> Dict[str, Any]:
        failures = [result.get("gate_id") for result in results if result.get("status") != "PASS"]
        return {"gate_id": self.gate_id, "status": "FAIL" if failures else "PASS", "failed_gates": failures}


def build_experience_registry(pages: Sequence[Mapping[str, Any]], section_experiences: Mapping[str, Mapping[str, Any]],
                              carriers: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    registry_pages = []
    for page in pages:
        sections = []
        for section in page.get("sections", ()):
            experience = section_experiences.get(str(section.get("section_id")))
            if not experience:
                raise ValueError("SECTION_EXPERIENCE_MISSING:" + str(section.get("section_id")))
            sections.append({"section_ref": experience["section_ref"],
                             "experience_ref": f"section-experience:{experience['page_ref']}:{experience['section_ref']}",
                             "experience_role": experience["experience_role"], "presentation_pattern": experience["presentation_pattern"],
                             "content_density": experience["content_density"], "priority": experience["priority"], "data_mode": experience["data_mode"],
                             "max_items": experience["max_items"], "primary_action": experience.get("primary_action"),
                             "field_projection": copy.deepcopy(experience.get("item_projection", {})),
                             "action_projection": list(experience["action_projection"]),
                             "state_behavior": {key: copy.deepcopy(experience[key]) for key in ("empty_behavior", "loading_behavior", "error_behavior")}})
        registry_pages.append({"page_id": page["page_id"], "sections": sections})
    registry_carriers = []
    for carrier in carriers:
        if validate_carrier_experience(carrier):
            raise ValueError("ACTION_CARRIER_EXPERIENCE_MISSING_OR_INVALID:" + str(carrier.get("carrier_id")))
        field_groups = {variant["variant_id"]: {key: list(variant[key]) for key in ("context_fields", "evidence_fields", "editable_fields", "readonly_fields")} for variant in carrier["variants"]}
        actions = sorted({action for variant in carrier["variants"] for action in variant["available_actions"]})
        registry_carriers.append({"carrier_ref": carrier["carrier_id"], "experience_ref": "carrier-experience:" + carrier["carrier_id"],
                                  "trigger_action_ref": carrier["trigger_action_ref"], "carrier_type": carrier["carrier_type"],
                                  "variants": [variant["variant_id"] for variant in carrier["variants"]], "field_groups": field_groups,
                                  "available_actions": actions, "state_transition": [{"pre_state": v["pre_state"], "result_state": v["result_state"]} for v in carrier["variants"]],
                                  "result_behavior": [{key: v.get(key) for key in ("result_route", "success_refresh_target", "close_behavior", "cancel_behavior", "confirmation_behavior")} for v in carrier["variants"]]})
    return {"schema_version": "AIPE_FULL_PROTOTYPE_PAGE_REGISTRY_V4", "pages": registry_pages, "action_carriers": registry_carriers}


def assess_legacy_experience_projection(*, candidate_version: str, hgq2_status: str,
                                        section_experience_complete: bool, carrier_experience_complete: bool) -> Dict[str, Any]:
    supported = {f"0.1.0-candidate.{number}" for number in range(9, 16)}
    if candidate_version not in supported:
        return {"status": "FAIL", "classification": "UNSUPPORTED_SOURCE_VERSION"}
    classifications = []
    if not section_experience_complete:
        classifications.append("HG_Q2_SECTION_EXPERIENCE_BASELINE_INCOMPLETE")
    if not carrier_experience_complete:
        classifications.append("HG_Q2_ACTION_CARRIER_BASELINE_INCOMPLETE")
    if not classifications:
        return {"status": "PASS", "classification": "DESIGN_EXPERIENCE_PROJECTION_BASELINE_COMPLETE"}
    result = {"status": "MIGRATION_REQUIRED", "classifications": classifications,
              "semantic_delta": {"product": 0, "navigation": 0, "route": 0, "field": 0},
              "invalidation": "INVALIDATED_BY_DESIGN_EXPERIENCE_PROJECTION_REVISION", "reopen_hg_q1": False}
    result["reopen" if hgq2_status in {"ACCEPTED", "HG-Q3_OPEN", "CLOSED"} else "target"] = "HG-Q2_REVISION" if hgq2_status in {"ACCEPTED", "HG-Q3_OPEN", "CLOSED"} else "HG-Q2"
    return result


def experience_projection_human_view(section_experiences: Sequence[Mapping[str, Any]],
                                     carriers: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {"标题": "设计体验投影", "页面区块体验": [
        {"页面": item.get("page_ref"), "区块": item.get("section_ref"), "体验角色": item.get("experience_role"),
         "信息主次": item.get("priority"), "内容展示方式": item.get("presentation_pattern"), "主要操作": item.get("primary_action")}
        for item in section_experiences], "审核弹窗 / 抽屉": [
        {"业务用途": item.get("purpose"), "载体": item.get("carrier_type"),
         "审核类型": [v.get("variant_id") for v in item.get("variants", ())],
         "显示信息": sorted({field for v in item.get("variants", ()) for field in v.get("context_fields", ()) + v.get("evidence_fields", ()) + v.get("readonly_fields", ())}),
         "可编辑信息": sorted({field for v in item.get("variants", ()) for field in v.get("editable_fields", ())}),
         "审核操作": sorted({action for v in item.get("variants", ()) for action in v.get("available_actions", ())})}
        for item in carriers]}
