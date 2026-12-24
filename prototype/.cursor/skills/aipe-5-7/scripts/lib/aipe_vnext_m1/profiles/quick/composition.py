from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Sequence

from .design_baseline import canonical_design_hash


COMPOSITE_PAGE_TYPES = {
    "LANDING_PAGE", "AGGREGATE_PAGE", "WORKBENCH", "DASHBOARD",
    "PORTAL_HOME", "PERSONAL_HOME", "MODULE_HOME",
}
GENERIC_COMPONENT_TYPES = {"GENERIC_TABLE", "GENERIC_FORM", "GENERIC_TIP", "GENERIC_ACTION_PANEL"}
GENERIC_TEXT = {"常用服务", "业务数据", "业务表单", "可执行操作", "办理提示"}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def _section_has_source(section: Mapping[str, Any]) -> bool:
    keys = ("source_refs", "feature_refs", "business_object_refs", "journey_refs")
    return any(section.get(key) for key in keys) or bool(section.get("user_context_projection"))


def validate_aggregate_page_composition(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    if value.get("page_type") not in COMPOSITE_PAGE_TYPES:
        findings.append(_finding("AGGREGATE_PAGE_TYPE_INVALID"))
    if value.get("fallback_policy") != "FAIL_CLOSED":
        findings.append(_finding("LANDING_PAGE_FALLBACK_POLICY_INVALID"))
    sections = list(value.get("content_sections", ()))
    ids = [section.get("section_id") for section in sections]
    orders = [section.get("order") for section in sections]
    if len(ids) != len(set(ids)):
        findings.append(_finding("DUPLICATE_COMPOSITION_SECTION"))
    if orders != list(range(1, len(sections) + 1)):
        findings.append(_finding("INVALID_SECTION_ORDERING", actual=orders))
    for section in sections:
        section_id = section.get("section_id")
        if not section.get("purpose"):
            findings.append(_finding("SECTION_WITHOUT_PURPOSE", section_id=section_id))
        if not _section_has_source(section):
            findings.append(_finding("SECTION_WITHOUT_SOURCE", section_id=section_id))
        if set(section.get("entry_actions", ())) - set(section.get("action_refs", ())):
            findings.append(_finding("SECTION_ACTION_BINDING_INVALID", section_id=section_id))
    responsive = value.get("responsive", {})
    expected = set(ids)
    for key in ("section_priority", "mobile_ordering"):
        if set(responsive.get(key, ())) != expected:
            findings.append(_finding("RESPONSIVE_SECTION_ORDER_INVALID", field=key))
    return findings


def promote_human_ia_home_content(source: Mapping[str, Any], composition: Mapping[str, Any], *,
                                  source_ref: str, target_page_ref: str,
                                  promoted_composition_ref: str, human_decision_ref: str,
                                  reconciliation_refs: Sequence[str]) -> Dict[str, Any]:
    if source.get("status") != "HUMAN_CONFIRMED" or not source.get("home", {}).get("content"):
        raise ValueError("HUMAN_CONFIRMED_IA_HOME_CONTENT_MISSING")
    if source.get("superseded_by") or source.get("freshness") in {"STALE", "SUPERSEDED"}:
        raise ValueError("SUPERSEDED_IA_REJECTED")
    if len(reconciliation_refs) != 1:
        raise ValueError("HUMAN_IA_CONTENT_MAPPING_AMBIGUOUS")
    if composition.get("page_id") != target_page_ref:
        raise ValueError("COMPOSITION_TARGET_PAGE_MISMATCH")
    findings = validate_aggregate_page_composition(composition)
    if findings:
        raise ValueError("INVALID_PROMOTED_COMPOSITION:" + ",".join(item["code"] for item in findings))
    return {
        "schema_version": "AIPE_AGGREGATE_PAGE_COMPOSITION_PROMOTION_V1",
        "source_human_ia_ref": source_ref,
        "source_hash": canonical_design_hash(source),
        "source_version": str(source.get("version", source.get("candidate_id", "UNKNOWN"))),
        "human_decision_ref": human_decision_ref,
        "target_page_ref": target_page_ref,
        "promoted_composition_ref": promoted_composition_ref,
        "promoted_hash": canonical_design_hash(composition),
        "supersedes": source.get("supersedes"),
        "reconciliation_refs": list(reconciliation_refs),
    }


@dataclass(frozen=True)
class RenderedAggregatePage:
    page_id: str
    page_type: str
    sections: tuple[Dict[str, Any], ...]
    responsive: Dict[str, Any]


class AggregatePageRenderer:
    """Renders only explicit section semantics; it never infers table/form/tip UI."""

    def render(self, composition: Mapping[str, Any], *, viewport: int,
               section_experiences: Mapping[str, Mapping[str, Any]] | None = None) -> RenderedAggregatePage:
        findings = validate_aggregate_page_composition(composition)
        if findings:
            raise ValueError("AGGREGATE_PAGE_COMPOSITION_INVALID:" + ",".join(item["code"] for item in findings))
        if viewport not in {375, 1440}:
            raise ValueError("UNSUPPORTED_ACCEPTANCE_VIEWPORT")
        from .experience_projection import select_section_renderer, validate_section_experience
        section_experiences = dict(section_experiences or {})
        sections = sorted(composition["content_sections"], key=lambda item: item["order"])
        if viewport == 375:
            mobile = composition["responsive"]["mobile_ordering"]
            by_id = {section["section_id"]: section for section in sections}
            sections = [by_id[section_id] for section_id in mobile]
        rendered_items = []
        for section in sections:
            experience = section_experiences.get(str(section["section_id"]))
            if not experience:
                raise ValueError("SECTION_EXPERIENCE_MISSING:" + str(section["section_id"]))
            experience_findings = validate_section_experience(experience)
            if experience_findings:
                raise ValueError("SECTION_EXPERIENCE_INVALID:" + ",".join(item["code"] for item in experience_findings))
            selection = select_section_renderer(experience, authority_ref="HG-Q2")
            rendered_items.append({
            "section_id": section["section_id"], "section_type": section["section_type"],
            "title": section["title"], "purpose": section["purpose"],
            "source_refs": tuple(section["source_refs"]),
            "field_refs": tuple(section["field_refs"]),
            "action_refs": tuple(section["action_refs"]),
            "entry_actions": tuple(section["entry_actions"]),
            "target_routes": tuple(section["target_routes"]),
            "visibility_rule": section["visibility_rule"],
            "states": {key: copy.deepcopy(section[key]) for key in ("empty_state", "loading_state", "error_state")},
            "experience_ref": selection["experience_ref"], "experience_role": experience["experience_role"],
            "renderer_pattern": selection["renderer_pattern"], "content_density": experience["content_density"],
            "priority": experience["priority"], "data_mode": experience["data_mode"], "max_items": experience["max_items"],
            "primary_action": experience.get("primary_action"), "presentation_hint": copy.deepcopy(section["presentation_hint"]),
        })
        rendered = tuple(rendered_items)
        return RenderedAggregatePage(str(composition["page_id"]), str(composition["page_type"]), rendered,
                                     copy.deepcopy(dict(composition["responsive"])))


class HGQ2PageCompositionCompletenessGate:
    gate_id = "MG-HG-Q2-PAGE-COMPOSITION-COMPLETENESS"

    def evaluate(self, pages: Sequence[Mapping[str, Any]], compositions: Mapping[str, Mapping[str, Any]], *,
                 human_ia_home_refs: Iterable[str] = (), promotion_page_refs: Iterable[str] = (),
                 stale_source_refs: Iterable[str] = ()) -> Dict[str, Any]:
        findings: list[Dict[str, Any]] = []
        composite_pages = [page for page in pages if page.get("page_type") in COMPOSITE_PAGE_TYPES]
        for page in composite_pages:
            page_id = str(page.get("page_id"))
            composition = compositions.get(page_id)
            if not composition:
                findings.append(_finding("LANDING_PAGE_COMPOSITION_MISSING", page_id=page_id))
                continue
            if not composition.get("source_authority", {}).get("authority_type"):
                findings.append(_finding("COMPOSITION_AUTHORITY_MISSING", page_id=page_id))
            findings.extend({**item, "page_id": page_id} for item in validate_aggregate_page_composition(composition))
        for source_ref in stale_source_refs:
            findings.append(_finding("COMPOSITION_SOURCE_STALE", source_ref=source_ref))
        promoted = set(promotion_page_refs)
        for page_id in human_ia_home_refs:
            if page_id not in promoted:
                findings.append(_finding("HUMAN_IA_CONTENT_UNPROMOTED", page_id=page_id))
        counts = {
            "aggregate_page_without_composition": sum(item["code"] == "LANDING_PAGE_COMPOSITION_MISSING" for item in findings),
            "landing_page_without_content_sections": sum(item["code"] == "SECTION_WITHOUT_SOURCE" for item in findings),
            "workbench_without_composition": sum(item["code"] == "LANDING_PAGE_COMPOSITION_MISSING" and next((p for p in composite_pages if p.get("page_id") == item.get("page_id")), {}).get("page_type") == "WORKBENCH" for item in findings),
            "dashboard_without_composition": sum(item["code"] == "LANDING_PAGE_COMPOSITION_MISSING" and next((p for p in composite_pages if p.get("page_id") == item.get("page_id")), {}).get("page_type") == "DASHBOARD" for item in findings),
            "human_ia_content_unpromoted": sum(item["code"] == "HUMAN_IA_CONTENT_UNPROMOTED" for item in findings),
            "composition_authority_missing": sum(item["code"] == "COMPOSITION_AUTHORITY_MISSING" for item in findings),
            "composition_source_stale": sum(item["code"] == "COMPOSITION_SOURCE_STALE" for item in findings),
            "generic_fallback_required": sum(item["code"] == "LANDING_PAGE_COMPOSITION_MISSING" for item in findings),
            "section_without_source": sum(item["code"] == "SECTION_WITHOUT_SOURCE" for item in findings),
            "section_without_purpose": sum(item["code"] == "SECTION_WITHOUT_PURPOSE" for item in findings),
            "section_field_union_leakage": sum(item["code"] == "SECTION_FIELD_UNION_LEAKAGE" for item in findings),
            "section_action_union_leakage": sum(item["code"] == "SECTION_ACTION_UNION_LEAKAGE" for item in findings),
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class FullPrototypeCompositionIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-COMPOSITION-INTEGRITY"

    def evaluate(self, registry_pages: Sequence[Mapping[str, Any]], rendered_pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        rendered = {str(page.get("page_id")): page for page in rendered_pages}
        findings: list[Dict[str, Any]] = []
        for page in registry_pages:
            if page.get("page_type") not in COMPOSITE_PAGE_TYPES:
                continue
            page_id = str(page.get("page_id"))
            if not page.get("composition_ref"):
                findings.append(_finding("AGGREGATE_PAGE_MISSING_COMPOSITION", page_id=page_id))
                continue
            actual = rendered.get(page_id, {})
            if actual.get("renderer") in {"ContractPage", "GENERIC_LANDING_FALLBACK"}:
                findings.append(_finding("GENERIC_LANDING_FALLBACK_USED", page_id=page_id))
            for component in actual.get("components", ()):
                if component.get("component_type") in GENERIC_COMPONENT_TYPES:
                    findings.append(_finding("UNAUTHORIZED_" + component["component_type"], page_id=page_id))
                if component.get("title") in GENERIC_TEXT and not component.get("section_ref"):
                    findings.append(_finding("UNAUTHORIZED_GENERIC_CONTENT", page_id=page_id))
            expected_sections = {item.get("section_id"): item for item in page.get("sections", ())}
            actual_sections = {item.get("section_id"): item for item in actual.get("sections", ())}
            for section_id, expected in expected_sections.items():
                if section_id not in actual_sections:
                    findings.append(_finding("COMPOSITION_SECTION_MISSING", page_id=page_id, section_id=section_id))
                    continue
                current = actual_sections[section_id]
                for key, code in (("source_refs", "SECTION_SOURCE_MISMATCH"), ("field_refs", "SECTION_FIELD_MISMATCH"),
                                  ("action_refs", "SECTION_ACTION_MISMATCH"), ("target_routes", "SECTION_ROUTE_MISMATCH")):
                    if tuple(current.get(key, ())) != tuple(expected.get(key, ())):
                        findings.append(_finding(code, page_id=page_id, section_id=section_id))
        codes = [item["code"] for item in findings]
        counts = {
            "aggregate_page_missing_composition": codes.count("AGGREGATE_PAGE_MISSING_COMPOSITION"),
            "composition_section_missing": codes.count("COMPOSITION_SECTION_MISSING"),
            "generic_landing_fallback_used": codes.count("GENERIC_LANDING_FALLBACK_USED"),
            "unauthorized_generic_table": codes.count("UNAUTHORIZED_GENERIC_TABLE"),
            "unauthorized_generic_form": codes.count("UNAUTHORIZED_GENERIC_FORM"),
            "unauthorized_generic_tip": codes.count("UNAUTHORIZED_GENERIC_TIP"),
            "section_source_mismatch": codes.count("SECTION_SOURCE_MISMATCH"),
            "section_field_mismatch": codes.count("SECTION_FIELD_MISMATCH"),
            "section_action_mismatch": codes.count("SECTION_ACTION_MISMATCH"),
            "section_route_mismatch": codes.count("SECTION_ROUTE_MISMATCH"),
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


def build_full_prototype_registry(pages: Sequence[Mapping[str, Any]],
                                  compositions: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    registry_pages = []
    for page in pages:
        page_id = str(page.get("page_id"))
        page_type = str(page.get("page_type"))
        composition = compositions.get(page_id)
        if page_type in COMPOSITE_PAGE_TYPES and not composition:
            raise ValueError("LANDING_PAGE_COMPOSITION_MISSING:" + page_id)
        sections = []
        for section in (composition or {}).get("content_sections", ()):
            sections.append({
                "section_id": section["section_id"], "section_type": section["section_type"],
                "source_refs": list(section["source_refs"]), "field_refs": list(section["field_refs"]),
                "action_refs": list(section["action_refs"]), "target_routes": list(section["target_routes"]),
                "states": {key: copy.deepcopy(section[key]) for key in ("empty_state", "loading_state", "error_state")},
            })
        registry_pages.append({"page_id": page_id, "page_type": page_type,
                               "composition_ref": f"composition:{page_id}" if composition else None,
                               "sections": sections})
    return {"schema_version": "AIPE_FULL_PROTOTYPE_PAGE_REGISTRY_V2", "pages": registry_pages}


class CanonicalProductCatalogConsistencyGate:
    gate_id = "MG-CANONICAL-PRODUCT-CATALOG-CONSISTENCY"

    def evaluate(self, catalog: Mapping[str, Any], action_model: Mapping[str, Any], *,
                 page_feature_refs: Iterable[str] = (), aggregate_action_refs: Iterable[str] = (),
                 normalized_feature_refs: Iterable[str] = ()) -> Dict[str, Any]:
        catalog_ids = {str(item.get("feature_id")) for item in catalog.get("features", ())}
        model_ids = {str(item.get("feature_id")) for item in action_model.get("features", ())}
        normalized = set(normalized_feature_refs)
        stale = (set(page_feature_refs) - model_ids) | (catalog_ids - model_ids)
        reintroduced = normalized & (catalog_ids | model_ids | set(page_feature_refs))
        preserve = {item for item in aggregate_action_refs if "PRESERVE_REQUIREMENT" in item}
        counts = {
            "feature_catalog_count_mismatch": int(len(catalog_ids) != len(model_ids)),
            "stale_feature_ref": len(stale),
            "normalized_feature_reintroduced": len(reintroduced),
            "preserve_requirement_stale_action": len(preserve),
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts,
                "findings": {"stale_feature_refs": sorted(stale), "normalized_feature_refs": sorted(reintroduced),
                             "preserve_requirement_actions": sorted(preserve)}}


def assess_legacy_page_composition(*, candidate_version: str, hgq2_status: str,
                                   aggregate_pages_present: bool, composition_present: bool,
                                   authority_candidates: int = 1) -> Dict[str, Any]:
    if candidate_version not in {f"0.1.0-candidate.{number}" for number in range(9, 14)}:
        return {"status": "FAIL", "classification": "UNSUPPORTED_SOURCE_VERSION"}
    if authority_candidates != 1:
        return {"status": "FAIL", "classification": "PAGE_COMPOSITION_AUTHORITY_AMBIGUOUS", "silent_product_change": False}
    if not aggregate_pages_present or composition_present:
        return {"status": "PASS", "classification": "PAGE_COMPOSITION_BASELINE_COMPLETE"}
    result = {"status": "MIGRATION_REQUIRED", "classification": "HG_Q2_PAGE_COMPOSITION_BASELINE_INCOMPLETE",
              "silent_product_change": False, "product_semantic_delta": 0, "invalidate_full_prototype": True,
              "invalidation": "INVALIDATED_BY_PAGE_COMPOSITION_BASELINE_REVISION", "reopen_hg_q1": False}
    if hgq2_status in {"ACCEPTED", "HG-Q3_OPEN", "OPEN_HG-Q3"}:
        result["reopen"] = "HG-Q2_REVISION"
    else:
        result["target"] = "HG-Q2"
    return result


def composition_human_view(compositions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {"标题": "首页由什么组成", "页面": [
        {"首页": item.get("page_title", item.get("page_id")),
         "首页目标": item.get("purpose"),
         "核心区块": [section.get("title") for section in sorted(item.get("content_sections", ()), key=lambda value: value.get("order", 0))],
         "主要入口": [action for section in item.get("content_sections", ()) for action in section.get("entry_actions", ())],
         "动态内容": list(item.get("dynamic_content_sources", ())),
         "用户相关内容": list(item.get("user_context_sources", ()))}
        for item in compositions]}
