from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Sequence

from .composition import COMPOSITE_PAGE_TYPES
from .design_baseline import canonical_design_hash


SPECIAL_EXPERIENCE_TYPES = {
    "AUTH_ENTRY", "AUTH_AND_REGISTRATION", "MULTI_MODE_FORM", "WIZARD",
    "MULTI_STEP_APPLICATION", "STATEFUL_ONBOARDING", "SPECIAL_INDEPENDENT_PAGE",
    "FLOW_ORIENTED_PAGE", "COMPLEX_REVIEW_PAGE",
}
MODE_REQUIRED_TYPES = {"AUTH_ENTRY", "AUTH_AND_REGISTRATION", "MULTI_MODE_FORM"}
STEP_REQUIRED_TYPES = {"WIZARD", "MULTI_STEP_APPLICATION", "STATEFUL_ONBOARDING"}
MODE_AND_STEP_REQUIRED_TYPES = {"AUTH_AND_REGISTRATION"}
GENERIC_RENDERERS = {"ContractPage", "GenericRenderer", "GENERIC_CONTRACT_PAGE"}
GENERIC_COMPONENT_TYPES = {"GENERIC_TABLE", "GENERIC_FORM", "GENERIC_TIP", "GENERIC_ACTION_PANEL"}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def classify_page(page: Mapping[str, Any]) -> Dict[str, Any]:
    """Classify from structural evidence; names are supporting evidence only."""
    page_type = str(page.get("page_type", ""))
    if page_type in COMPOSITE_PAGE_TYPES or page.get("composition_ref"):
        return {"page_id": page.get("page_id"), "page_class": "COMPOSITE_PAGE",
                "reasons": ["AGGREGATE_OR_COMPOSITION_STRUCTURE"]}
    evidence = {
        "MUTUALLY_EXCLUSIVE_MODES": len(page.get("modes", ())) > 1 or bool(page.get("has_mutually_exclusive_modes")),
        "MULTI_STEP_FLOW": len(page.get("steps", ())) > 1 or bool(page.get("has_multi_step_flow")),
        "EXPLICIT_STATE_MACHINE": bool(page.get("state_model") or page.get("has_state_machine")),
        "ROLE_DEPENDENT_FIELDS": bool(page.get("role_dependent_fields")),
        "STATE_OR_MODE_DEPENDENT_ACTIONS": bool(page.get("state_dependent_actions") or page.get("mode_dependent_actions")),
        "FLOW_OR_JOURNEY_RESPONSIBILITY": bool(page.get("flow_responsibility") or page.get("journey_responsibility")),
        "ROUTE_OR_VIEW_TRANSITIONS": bool(page.get("route_transitions") or page.get("state_transitions")),
        "NON_CRUD_PRIMARY_TASK": bool(page.get("non_crud_primary_task")),
    }
    reasons = [key for key, present in evidence.items() if present]
    explicit = page_type == "SPECIAL_PAGE" or page.get("page_class") == "SPECIAL_PAGE"
    if explicit or reasons:
        return {"page_id": page.get("page_id"), "page_class": "SPECIAL_PAGE",
                "reasons": reasons or ["EXPLICIT_SPECIAL_PAGE_CLASS"]}
    return {"page_id": page.get("page_id"), "page_class": "STANDARD_PAGE",
            "reasons": ["NO_MATERIALLY_DIFFERENT_MODE_OR_FLOW"]}


def discover_special_page_candidates(pages: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    return [result for page in pages if (result := classify_page(page))["page_class"] == "SPECIAL_PAGE"]


def validate_special_page_experience(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    experience_type = str(value.get("experience_type", ""))
    if value.get("page_type") != "SPECIAL_PAGE":
        findings.append(_finding("SPECIAL_PAGE_TYPE_INVALID"))
    if experience_type not in SPECIAL_EXPERIENCE_TYPES:
        findings.append(_finding("SPECIAL_EXPERIENCE_TYPE_INVALID"))
    if not value.get("purpose"):
        findings.append(_finding("SPECIAL_PAGE_PURPOSE_MISSING"))
    if not value.get("primary_user_task"):
        findings.append(_finding("SPECIAL_PAGE_PRIMARY_USER_TASK_MISSING"))
    if value.get("fallback_policy") != "FAIL_CLOSED":
        findings.append(_finding("SPECIAL_PAGE_FALLBACK_POLICY_INVALID"))

    modes = list(value.get("modes", ()))
    steps = list(value.get("steps", ()))
    field_groups = list(value.get("field_groups", ()))
    carriers = list(value.get("action_carriers", ()))
    mode_ids = [item.get("mode_id") for item in modes]
    step_ids = [item.get("step_id") for item in steps]
    group_ids = [item.get("group_id") for item in field_groups]
    action_refs = [item.get("action_ref") for item in carriers]
    for ids, code in ((mode_ids, "DUPLICATE_MODE"), (step_ids, "DUPLICATE_STEP"),
                      (group_ids, "DUPLICATE_FIELD_GROUP"), (action_refs, "DUPLICATE_ACTION_CARRIER")):
        if len(ids) != len(set(ids)):
            findings.append(_finding(code))
    if not field_groups:
        findings.append(_finding("SPECIAL_PAGE_FIELD_GROUP_MISSING"))
    if not carriers:
        findings.append(_finding("SPECIAL_PAGE_ACTION_CARRIER_MISSING"))
    if experience_type in MODE_REQUIRED_TYPES | MODE_AND_STEP_REQUIRED_TYPES and not modes:
        findings.append(_finding("SPECIAL_PAGE_MODE_MISSING"))
    if experience_type in STEP_REQUIRED_TYPES | MODE_AND_STEP_REQUIRED_TYPES and not steps:
        findings.append(_finding("SPECIAL_PAGE_STEP_MISSING"))
    if not modes and not steps and experience_type != "SPECIAL_INDEPENDENT_PAGE":
        findings.append(_finding("SPECIAL_PAGE_EXPERIENCE_STRUCTURE_MISSING"))
    if not value.get("state_model"):
        findings.append(_finding("SPECIAL_PAGE_STATE_MODEL_MISSING"))
    if (len(modes) > 1 and not value.get("mode_transition_rules")) or (
            len(steps) > 1 and not value.get("step_transition_rules")):
        findings.append(_finding("SPECIAL_PAGE_TRANSITION_MISSING"))

    group_set, carrier_set = set(group_ids), set(action_refs)
    for mode in modes:
        mode_id = mode.get("mode_id")
        unknown_groups = set(mode.get("field_groups", ())) - group_set
        unknown_actions = set(mode.get("action_refs", ())) - carrier_set
        if unknown_groups:
            findings.append(_finding("MODE_FIELD_GROUP_BINDING_INVALID", mode_id=mode_id,
                                     field_groups=sorted(unknown_groups)))
        if unknown_actions:
            findings.append(_finding("MODE_ACTION_CARRIER_BINDING_INVALID", mode_id=mode_id,
                                     action_refs=sorted(unknown_actions)))
    for step in steps:
        step_id = step.get("step_id")
        unknown_groups = set(step.get("field_groups", ())) - group_set
        unknown_actions = set(step.get("actions", ())) - carrier_set
        if unknown_groups:
            findings.append(_finding("STEP_FIELD_GROUP_BINDING_INVALID", step_id=step_id,
                                     field_groups=sorted(unknown_groups)))
        if unknown_actions:
            findings.append(_finding("STEP_ACTION_CARRIER_BINDING_INVALID", step_id=step_id,
                                     action_refs=sorted(unknown_actions)))
    for carrier in carriers:
        if carrier.get("mode_ref") and carrier.get("mode_ref") not in set(mode_ids):
            findings.append(_finding("ACTION_CARRIER_MODE_INVALID", action_ref=carrier.get("action_ref")))
        if carrier.get("step_ref") and carrier.get("step_ref") not in set(step_ids):
            findings.append(_finding("ACTION_CARRIER_STEP_INVALID", action_ref=carrier.get("action_ref")))
    return findings


def promote_human_special_page_intent(source: Mapping[str, Any], experience: Mapping[str, Any], *,
                                      source_ref: str, target_page_ref: str,
                                      promoted_experience_ref: str, human_decision_ref: str,
                                      reconciliation_refs: Sequence[str]) -> Dict[str, Any]:
    if source.get("status") != "HUMAN_CONFIRMED":
        raise ValueError("HUMAN_CONFIRMED_SPECIAL_PAGE_INTENT_MISSING")
    if source.get("superseded_by") or source.get("freshness") in {"STALE", "SUPERSEDED"}:
        raise ValueError("SUPERSEDED_SPECIAL_PAGE_INTENT_REJECTED")
    if len(reconciliation_refs) != 1:
        raise ValueError("SPECIAL_PAGE_INTENT_MAPPING_AMBIGUOUS")
    if experience.get("page_id") != target_page_ref:
        raise ValueError("SPECIAL_EXPERIENCE_TARGET_PAGE_MISMATCH")
    findings = validate_special_page_experience(experience)
    if findings:
        raise ValueError("INVALID_PROMOTED_SPECIAL_EXPERIENCE:" + ",".join(item["code"] for item in findings))
    return {
        "schema_version": "AIPE_SPECIAL_PAGE_EXPERIENCE_PROMOTION_V1",
        "source_ref": source_ref,
        "source_hash": canonical_design_hash(source),
        "source_version": str(source.get("version", source.get("candidate_id", "UNKNOWN"))),
        "human_decision_ref": human_decision_ref,
        "target_page_ref": target_page_ref,
        "promoted_experience_ref": promoted_experience_ref,
        "promoted_hash": canonical_design_hash(experience),
        "supersedes": source.get("supersedes"),
        "reconciliation_refs": list(reconciliation_refs),
    }


@dataclass(frozen=True)
class RenderedSpecialPage:
    page_id: str
    experience_type: str
    active_mode: str | None
    active_step: str | None
    field_groups: tuple[Dict[str, Any], ...]
    actions: tuple[Dict[str, Any], ...]
    state: str | None
    responsive: Dict[str, Any]


class SpecialPageRenderer:
    """Projects only field groups/actions explicitly bound to the active mode, step and state."""

    def render(self, experience: Mapping[str, Any], *, viewport: int, mode_id: str | None = None,
               step_id: str | None = None, state: str | None = None,
               roles: Iterable[str] = ()) -> RenderedSpecialPage:
        findings = validate_special_page_experience(experience)
        if findings:
            raise ValueError("SPECIAL_PAGE_EXPERIENCE_INVALID:" + ",".join(item["code"] for item in findings))
        if viewport not in {375, 1440}:
            raise ValueError("UNSUPPORTED_ACCEPTANCE_VIEWPORT")
        modes, steps = list(experience.get("modes", ())), list(experience.get("steps", ()))
        selected_mode = mode_id or self._default_mode(experience, state)
        selected_step = step_id or next((item.get("step_id") for item in steps
                                         if not item.get("applicable_modes") or selected_mode in item.get("applicable_modes", ())), None)
        mode = next((item for item in modes if item.get("mode_id") == selected_mode), None)
        step = next((item for item in steps if item.get("step_id") == selected_step), None)
        if selected_mode and not mode:
            raise ValueError("SPECIAL_PAGE_MODE_UNKNOWN:" + selected_mode)
        if selected_step and not step:
            raise ValueError("SPECIAL_PAGE_STEP_UNKNOWN:" + selected_step)
        role_set = set(roles)
        if mode and mode.get("applicable_roles") and role_set and not role_set.intersection(mode["applicable_roles"]):
            raise ValueError("SPECIAL_PAGE_MODE_ROLE_FORBIDDEN:" + selected_mode)

        allowed_groups = set(mode.get("field_groups", ())) if mode else set()
        if step:
            step_groups = set(step.get("field_groups", ()))
            allowed_groups = allowed_groups & step_groups if allowed_groups else step_groups
        groups = tuple(copy.deepcopy(item) for item in experience.get("field_groups", ())
                       if item.get("group_id") in allowed_groups)
        step_actions = set(step.get("actions", ())) if step else set()
        actions = []
        for carrier in experience.get("action_carriers", ()):
            if carrier.get("mode_ref") and carrier.get("mode_ref") != selected_mode:
                continue
            if carrier.get("step_ref") and carrier.get("step_ref") != selected_step:
                continue
            if step_actions and carrier.get("action_ref") not in step_actions:
                continue
            if carrier.get("state_refs") and state not in carrier.get("state_refs", ()):
                continue
            actions.append(copy.deepcopy(carrier))
        return RenderedSpecialPage(str(experience["page_id"]), str(experience["experience_type"]),
                                   selected_mode, selected_step, groups, tuple(actions), state,
                                   copy.deepcopy(dict(experience["responsive_policy"])))

    @staticmethod
    def _default_mode(experience: Mapping[str, Any], state: str | None) -> str | None:
        state_defaults = experience.get("state_model", {}).get("default_mode_by_state", {})
        if state and state in state_defaults:
            return str(state_defaults[state])
        modes = list(experience.get("modes", ()))
        return str(modes[0]["mode_id"]) if modes else None


def select_page_renderer(page: Mapping[str, Any], *, experience_ref: str | None = None,
                         composition_ref: str | None = None, experience_archetype: str | None = None,
                         authority_ref: str) -> Dict[str, Any]:
    classification = classify_page(page)
    page_class = classification["page_class"]
    if page_class == "SPECIAL_PAGE":
        if not experience_ref:
            raise ValueError("SPECIAL_PAGE_EXPERIENCE_MISSING:" + str(page.get("page_id")))
        renderer = "SpecialPageRenderer"
    elif page_class == "COMPOSITE_PAGE":
        if not composition_ref:
            raise ValueError("LANDING_PAGE_COMPOSITION_MISSING:" + str(page.get("page_id")))
        renderer = "AggregatePageRenderer"
    elif page_class == "STANDARD_PAGE":
        if not experience_ref or not experience_archetype:
            raise ValueError("PAGE_EXPERIENCE_MISSING:" + str(page.get("page_id")))
        from .page_experience import PAGE_RENDERERS
        renderer = PAGE_RENDERERS.get(experience_archetype)
        if not renderer:
            raise ValueError("UNKNOWN_PAGE_EXPERIENCE_RENDERER:" + str(page.get("page_id")))
    else:
        raise ValueError("UNKNOWN_PAGE_CLASS:" + str(page.get("page_id")))
    return {"schema_version": "AIPE_PAGE_RENDERER_SELECTION_CONTRACT_V1",
            "page_id": page.get("page_id"), "page_class": page_class,
            "experience_ref": experience_ref, "composition_ref": composition_ref,
            "experience_archetype": experience_archetype,
            "renderer_type": renderer, "selection_reason": classification["reasons"],
            "authority_ref": authority_ref}


class HGQ2SpecialPageExperienceCompletenessGate:
    gate_id = "MG-HG-Q2-SPECIAL-PAGE-EXPERIENCE-COMPLETENESS"

    def evaluate(self, pages: Sequence[Mapping[str, Any]], experiences: Mapping[str, Mapping[str, Any]], *,
                 human_intent_page_refs: Iterable[str] = (), promotion_page_refs: Iterable[str] = ()) -> Dict[str, Any]:
        findings: list[Dict[str, Any]] = []
        special = [page for page in pages if classify_page(page)["page_class"] == "SPECIAL_PAGE"]
        for page in special:
            page_id = str(page.get("page_id"))
            experience = experiences.get(page_id)
            if not experience:
                findings.append(_finding("SPECIAL_PAGE_EXPERIENCE_MISSING", page_id=page_id))
                continue
            findings.extend({**item, "page_id": page_id} for item in validate_special_page_experience(experience))
        promoted = set(promotion_page_refs)
        for page_id in human_intent_page_refs:
            if page_id not in promoted:
                findings.append(_finding("HUMAN_SPECIAL_PAGE_INTENT_UNPROMOTED", page_id=page_id))
        codes = [item["code"] for item in findings]
        counts = {
            "special_page_without_experience": codes.count("SPECIAL_PAGE_EXPERIENCE_MISSING"),
            "special_page_without_modes_or_steps": codes.count("SPECIAL_PAGE_EXPERIENCE_STRUCTURE_MISSING") + codes.count("SPECIAL_PAGE_MODE_MISSING") + codes.count("SPECIAL_PAGE_STEP_MISSING"),
            "special_page_without_primary_user_task": codes.count("SPECIAL_PAGE_PRIMARY_USER_TASK_MISSING"),
            "special_page_field_group_missing": codes.count("SPECIAL_PAGE_FIELD_GROUP_MISSING"),
            "special_page_action_carrier_missing": codes.count("SPECIAL_PAGE_ACTION_CARRIER_MISSING"),
            "special_page_state_model_missing": codes.count("SPECIAL_PAGE_STATE_MODEL_MISSING"),
            "special_page_transition_missing": codes.count("SPECIAL_PAGE_TRANSITION_MISSING"),
            "human_special_page_intent_unpromoted": codes.count("HUMAN_SPECIAL_PAGE_INTENT_UNPROMOTED"),
            "generic_fallback_required": codes.count("SPECIAL_PAGE_EXPERIENCE_MISSING"),
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS",
                "counts": counts, "findings": findings}


class SpecialPageGenericFallbackGate:
    gate_id = "MG-SPECIAL-PAGE-GENERIC-FALLBACK"

    def evaluate(self, rendered_pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        special = [page for page in rendered_pages if page.get("page_class") == "SPECIAL_PAGE"]
        counts = {
            "special_page_generic_renderer_used": sum(page.get("renderer") in GENERIC_RENDERERS for page in special),
            "multi_flow_field_union_rendered": sum(bool(page.get("flat_field_union")) for page in special),
            "multi_flow_action_union_rendered": sum(bool(page.get("flat_action_union")) for page in special),
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS",
                "counts": counts}


class FullPrototypeSpecialPageIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-SPECIAL-PAGE-INTEGRITY"

    def evaluate(self, registry_pages: Sequence[Mapping[str, Any]], rendered_pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        rendered = {str(page.get("page_id")): page for page in rendered_pages}
        findings: list[Dict[str, Any]] = []
        for page in registry_pages:
            if page.get("page_class") != "SPECIAL_PAGE":
                continue
            page_id = str(page.get("page_id"))
            if not page.get("experience_ref"):
                findings.append(_finding("SPECIAL_PAGE_MISSING_EXPERIENCE", page_id=page_id))
                continue
            actual = rendered.get(page_id, {})
            if actual.get("renderer") != "SpecialPageRenderer":
                findings.append(_finding("SPECIAL_PAGE_WRONG_RENDERER", page_id=page_id))
            for key, code in (("flat_field_union", "SPECIAL_PAGE_FIELD_GROUP_FLATTENED"),
                              ("flat_action_union", "SPECIAL_PAGE_ACTION_GROUP_FLATTENED"),
                              ("state_transition_missing", "SPECIAL_PAGE_STATE_TRANSITION_MISSING"),
                              ("mode_visibility_mismatch", "SPECIAL_PAGE_MODE_VISIBILITY_MISMATCH"),
                              ("unauthorized_field_visible", "SPECIAL_PAGE_UNAUTHORIZED_FIELD_VISIBLE")):
                if actual.get(key):
                    findings.append(_finding(code, page_id=page_id))
        codes = [item["code"] for item in findings]
        counts = {
            "special_page_missing_experience": codes.count("SPECIAL_PAGE_MISSING_EXPERIENCE"),
            "wrong_renderer": codes.count("SPECIAL_PAGE_WRONG_RENDERER"),
            "field_group_flattened": codes.count("SPECIAL_PAGE_FIELD_GROUP_FLATTENED"),
            "action_group_flattened": codes.count("SPECIAL_PAGE_ACTION_GROUP_FLATTENED"),
            "state_transition_missing": codes.count("SPECIAL_PAGE_STATE_TRANSITION_MISSING"),
            "mode_visibility_mismatch": codes.count("SPECIAL_PAGE_MODE_VISIBILITY_MISMATCH"),
            "unauthorized_field_visible": codes.count("SPECIAL_PAGE_UNAUTHORIZED_FIELD_VISIBLE"),
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS",
                "counts": counts, "findings": findings}


class PageRendererSelectionIntegrityGate:
    gate_id = "MG-PAGE-RENDERER-SELECTION-INTEGRITY"
    EXPECTED = {"COMPOSITE_PAGE": "AggregatePageRenderer", "SPECIAL_PAGE": "SpecialPageRenderer"}

    def evaluate(self, selections: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings: list[Dict[str, Any]] = []
        for item in selections:
            page_class = item.get("page_class")
            if page_class == "STANDARD_PAGE":
                from .page_experience import PAGE_RENDERERS
                expected = PAGE_RENDERERS.get(item.get("experience_archetype"))
            else:
                expected = self.EXPECTED.get(page_class)
            if not expected:
                findings.append(_finding("UNKNOWN_PAGE_CLASS", page_id=item.get("page_id")))
                continue
            if item.get("renderer_type") != expected:
                findings.append(_finding("WRONG_RENDERER", page_id=item.get("page_id")))
            if page_class == "SPECIAL_PAGE" and not item.get("experience_ref"):
                findings.append(_finding("MISSING_REQUIRED_CONTRACT", page_id=item.get("page_id")))
            if page_class == "COMPOSITE_PAGE" and not item.get("composition_ref"):
                findings.append(_finding("MISSING_REQUIRED_CONTRACT", page_id=item.get("page_id")))
            if page_class == "STANDARD_PAGE" and (not item.get("experience_ref") or not item.get("experience_archetype")):
                findings.append(_finding("MISSING_REQUIRED_CONTRACT", page_id=item.get("page_id")))
            if page_class == "SPECIAL_PAGE" and item.get("renderer_type") in GENERIC_RENDERERS:
                findings.append(_finding("GENERIC_FALLBACK_FOR_SPECIAL", page_id=item.get("page_id")))
            if page_class == "COMPOSITE_PAGE" and item.get("renderer_type") in GENERIC_RENDERERS:
                findings.append(_finding("GENERIC_FALLBACK_FOR_COMPOSITE", page_id=item.get("page_id")))
        codes = [item["code"] for item in findings]
        counts = {"wrong_renderer": codes.count("WRONG_RENDERER"),
                  "unknown_page_class": codes.count("UNKNOWN_PAGE_CLASS"),
                  "missing_required_contract": codes.count("MISSING_REQUIRED_CONTRACT"),
                  "generic_fallback_for_special": codes.count("GENERIC_FALLBACK_FOR_SPECIAL"),
                  "generic_fallback_for_composite": codes.count("GENERIC_FALLBACK_FOR_COMPOSITE")}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS",
                "counts": counts, "findings": findings}


def build_full_prototype_registry_v3(pages: Sequence[Mapping[str, Any]], *,
                                     compositions: Mapping[str, Mapping[str, Any]],
                                     experiences: Mapping[str, Mapping[str, Any]],
                                     authority_ref: str) -> Dict[str, Any]:
    registry_pages = []
    for page in pages:
        page_id = str(page.get("page_id"))
        composition, experience = compositions.get(page_id), experiences.get(page_id)
        selection = select_page_renderer(
            page, experience_ref=f"experience:{page_id}" if experience else None,
            composition_ref=f"composition:{page_id}" if composition else None,
            authority_ref=authority_ref)
        registry_pages.append({
            "page_id": page_id, "page_type": page.get("page_type"), "page_class": selection["page_class"],
            "experience_ref": selection["experience_ref"], "experience_type": (experience or {}).get("experience_type"),
            "composition_ref": selection["composition_ref"], "renderer_selection": selection,
            "modes": [item.get("mode_id") for item in (experience or {}).get("modes", ())],
            "steps": [item.get("step_id") for item in (experience or {}).get("steps", ())],
            "field_groups": [item.get("group_id") for item in (experience or {}).get("field_groups", ())],
            "action_carriers": [item.get("action_ref") for item in (experience or {}).get("action_carriers", ())],
            "state_model": copy.deepcopy((experience or {}).get("state_model")),
            "transition_refs": list((experience or {}).get("mode_transition_rules", ())) + list((experience or {}).get("step_transition_rules", ())),
            "sections": [item.get("section_id") for item in (composition or {}).get("content_sections", ())],
        })
    return {"schema_version": "AIPE_FULL_PROTOTYPE_PAGE_REGISTRY_V3", "pages": registry_pages}


def assess_legacy_special_page_experience(*, candidate_version: str, hgq2_status: str,
                                          special_pages_present: bool, experience_present: bool,
                                          authority_candidates: int = 1) -> Dict[str, Any]:
    if candidate_version not in {f"0.1.0-candidate.{number}" for number in range(9, 15)}:
        return {"status": "FAIL", "classification": "UNSUPPORTED_SOURCE_VERSION"}
    if authority_candidates != 1:
        return {"status": "FAIL", "classification": "SPECIAL_PAGE_EXPERIENCE_AUTHORITY_AMBIGUOUS",
                "silent_product_change": False}
    if not special_pages_present or experience_present:
        return {"status": "PASS", "classification": "SPECIAL_PAGE_EXPERIENCE_BASELINE_COMPLETE"}
    result = {"status": "MIGRATION_REQUIRED", "classification": "HG_Q2_SPECIAL_PAGE_EXPERIENCE_BASELINE_INCOMPLETE",
              "silent_product_change": False, "product_semantic_delta": 0, "navigation_semantic_delta": 0,
              "route_semantic_delta": 0, "field_semantic_delta": 0, "invalidate_full_prototype": True,
              "invalidation": "INVALIDATED_BY_SPECIAL_PAGE_EXPERIENCE_BASELINE_REVISION", "reopen_hg_q1": False}
    if hgq2_status in {"ACCEPTED", "HG-Q3_OPEN", "OPEN_HG-Q3"}:
        result["reopen"] = "HG-Q2_REVISION"
    else:
        result["target"] = "HG-Q2"
    return result


def special_page_human_view(experiences: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {"标题": "特殊页面体验", "页面": [{
        "页面": item.get("page_title", item.get("page_id")),
        "用户任务": item.get("primary_user_task"),
        "登录方式或模式": [mode.get("label") for mode in item.get("modes", ())],
        "流程步骤": [step.get("label") for step in item.get("steps", ())],
        "状态处理": list(item.get("state_model", {}).get("states", ())),
        "用户可见入口": [carrier.get("label", carrier.get("action_ref")) for carrier in item.get("action_carriers", ())],
    } for item in experiences]}
