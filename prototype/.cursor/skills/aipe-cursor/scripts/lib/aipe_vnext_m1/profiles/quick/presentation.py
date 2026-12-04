from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Sequence


PRODUCT_CLASSES = {"PRODUCT_CONTENT", "PRODUCT_HELP_TEXT"}
ANNOTATION_CLASSES = {"REVIEW_ANNOTATION", "DEVELOPER_METADATA", "MACHINE_EVIDENCE", "DEBUG_METADATA"}
ALL_PRESENTATION_CLASSES = PRODUCT_CLASSES | ANNOTATION_CLASSES
PRODUCT_MODE = "PRODUCT_PROTOTYPE_VIEW"
REVIEW_MODES = {"PROTOTYPE_REVIEW_VIEW", "DEVELOPER_INSPECTOR_VIEW"}
ALLOWED_ANNOTATION_CONTAINERS = {
    "OUTSIDE_PAGE_CANVAS", "RIGHT_INSPECTOR", "BOTTOM_REVIEW_PANEL",
    "SEPARATE_REVIEW_ROUTE", "DEV_OVERLAY",
}
FORBIDDEN_INLINE_CONTAINERS = {
    "INLINE_BUSINESS_CARD", "INLINE_FORM_SECTION", "INLINE_DATA_TABLE_SECTION",
    "INLINE_STATISTIC_CARD",
}
MACHINE_SOURCES = {"PAGE_CONTRACT_METADATA", "CONTRACT_REGISTRY", "MACHINE_GATE", "GENERATOR", "DEBUG"}
MACHINE_TOKENS = (
    "Page ID", "Feature ID", "Action ID", "Contract ID", "FULL_PAGE", "MODAL", "DRAWER",
    "INTERNAL_VIEW", "canonical Page Interaction Contract", "Business Field Model", "契约摘要",
    "状态覆盖", "Canonical Actions", "Feature count", "Action count", "Field count", "Role count",
    "Machine Gate", "Evidence", "provenance", "generator", "debug", "STATE_CONDITION_BLOCKED",
    "PERMISSION_DENIED",
)
ROUTE_TYPE_DEFAULTS = {
    "PRIMARY_HOME": "HIDDEN", "LANDING_PAGE": "HIDDEN", "NAVIGATION_PAGE": "SURFACE_POLICY",
    "DETAIL_PAGE": "VISIBLE", "FORM_PAGE": "INHERIT_OR_VISIBLE", "INTERNAL_VIEW": "HIDDEN",
    "HIDDEN_PAGE": "INHERIT",
}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def validate_presentation_contract(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    if value.get("mode") == PRODUCT_MODE:
        product = value.get("product_view", {})
        for key in ("annotations_visible", "machine_metadata_visible", "debug_metadata_visible", "review_metadata_visible"):
            if product.get(key) is not False:
                findings.append(_finding("PRODUCT_VIEW_METADATA_VISIBLE", field=key))
    route_rules = value.get("breadcrumb_policy", {}).get("route_type_rules", {})
    for route_type, expected in ROUTE_TYPE_DEFAULTS.items():
        if route_rules.get(route_type) != expected:
            findings.append(_finding("BREADCRUMB_ROUTE_DEFAULT_INVALID", route_type=route_type))
    boundary = value.get("annotation_boundary", {})
    if any(boundary.get(key) != "CLEAR" for key in ("visual_boundary", "semantic_boundary", "implementation_boundary")):
        findings.append(_finding("ANNOTATION_BOUNDARY_NOT_CLEAR"))
    if boundary.get("exclude_from_product_build") is not True:
        findings.append(_finding("ANNOTATION_PRODUCT_BUILD_EXCLUSION_MISSING"))
    return findings


def validate_breadcrumb_contract(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    breadcrumb = value.get("breadcrumb", {})
    findings: list[Dict[str, Any]] = []
    if breadcrumb.get("source") not in {"CANONICAL_NAVIGATION", "CANONICAL_ROUTE_MODEL", "NAVIGATION_AND_ROUTE"}:
        findings.append(_finding("BREADCRUMB_WRONG_SOURCE"))
    labels = [str(item.get("label", "")).strip() for item in breadcrumb.get("items", ())]
    if any(left == right for left, right in zip(labels, labels[1:])):
        findings.append(_finding("BREADCRUMB_DUPLICATE_SEGMENT"))
    return findings


def resolve_breadcrumb_visibility(*, application: str = "", route_type: str, page_role: str = "",
                                  navigation_placement: str = "", surface_override: str | None = None) -> str:
    if surface_override in {"HIDDEN", "VISIBLE"}:
        return surface_override
    if page_role in {"WORKBENCH", "PRIMARY_LANDING"}:
        return "HIDDEN"
    if page_role == "SECONDARY_NAVIGATION_PAGE":
        return "VISIBLE"
    if navigation_placement == "PRIMARY_ENTRY":
        return "HIDDEN"
    default = ROUTE_TYPE_DEFAULTS.get(route_type)
    if default is None:
        raise ValueError("BREADCRUMB_ROUTE_TYPE_UNKNOWN")
    return default


@dataclass(frozen=True)
class PresentationProjection:
    product_components: tuple[Dict[str, Any], ...]
    annotation_components: tuple[Dict[str, Any], ...]
    excluded_components: tuple[Dict[str, Any], ...]


class PrototypePresentationProjector:
    """Separates Page Contract product projection from review metadata projection."""

    @staticmethod
    def project(components: Sequence[Mapping[str, Any]], *, mode: str = PRODUCT_MODE) -> PresentationProjection:
        product: list[Dict[str, Any]] = []
        annotations: list[Dict[str, Any]] = []
        excluded: list[Dict[str, Any]] = []
        for raw in components:
            item = dict(raw)
            classification = item.get("presentation_class")
            if classification in PRODUCT_CLASSES:
                product.append(item)
            elif classification in ANNOTATION_CLASSES:
                if mode in REVIEW_MODES:
                    annotations.append(item)
                else:
                    excluded.append(item)
            else:
                # Ambiguous content is fail-closed and never enters Product View.
                excluded.append(item)
        return PresentationProjection(tuple(product), tuple(annotations), tuple(excluded))


def product_handoff_projection(components: Sequence[Mapping[str, Any]]) -> tuple[Dict[str, Any], ...]:
    """PRD and Engineering Handoff may consume product semantics only."""
    return PrototypePresentationProjector.project(components, mode=PRODUCT_MODE).product_components


class PrototypeAnnotationLeakageGate:
    gate_id = "MG-PROTOTYPE-ANNOTATION-LEAKAGE"

    def evaluate(self, rendered_sections: Sequence[Mapping[str, Any]], *, mode: str) -> Dict[str, Any]:
        findings: list[Dict[str, Any]] = []
        for index, section in enumerate(rendered_sections):
            classification = section.get("presentation_class")
            source = section.get("metadata_source")
            component_type = section.get("component_type")
            text = str(section.get("text", ""))
            if classification not in ALL_PRESENTATION_CLASSES:
                findings.append(_finding("PRESENTATION_CLASS_MISSING", section=index))
                continue
            if mode == PRODUCT_MODE and classification not in PRODUCT_CLASSES:
                findings.append(_finding("PROTOTYPE_ANNOTATION_LEAKAGE", section=index, presentation_class=classification))
            # Tokens are only evidence when the source/component classification also signals metadata.
            contextual_metadata = source in MACHINE_SOURCES or component_type in {"CONTRACT_SUMMARY", "DEBUG_CARD", "STATE_COVERAGE", "MACHINE_EVIDENCE"}
            if mode == PRODUCT_MODE and contextual_metadata and any(token.casefold() in text.casefold() for token in MACHINE_TOKENS):
                findings.append(_finding("MACHINE_METADATA_VISIBLE_IN_PRODUCT_VIEW", section=index))
            if mode == PRODUCT_MODE and section.get("machine_value_kind") in {"ROLE_CODE", "INTERNAL_ENUM", "CONTRACT_ID", "PAGE_ID", "ACTION_ID", "FEATURE_ID"}:
                findings.append(_finding("MACHINE_VALUE_VISIBLE_IN_PRODUCT_VIEW", section=index,
                                         machine_value_kind=section.get("machine_value_kind")))
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "findings": findings,
                "prototype_annotation_leakage": sum(item["code"] == "PROTOTYPE_ANNOTATION_LEAKAGE" for item in findings)}


class PrototypeAnnotationBoundaryGate:
    gate_id = "MG-PROTOTYPE-ANNOTATION-BOUNDARY"

    def evaluate(self, annotations: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings: list[Dict[str, Any]] = []
        for index, item in enumerate(annotations):
            if item.get("container") in FORBIDDEN_INLINE_CONTAINERS or item.get("container") not in ALLOWED_ANNOTATION_CONTAINERS:
                findings.append(_finding("ANNOTATION_CONTAINER_INVALID", annotation=index))
            if item.get("review_only") is not True or item.get("product_dom_separated") is not True:
                findings.append(_finding("ANNOTATION_IMPLEMENTATION_BOUNDARY_VIOLATION", annotation=index))
            if item.get("exclude_from_product_build") is not True:
                findings.append(_finding("ANNOTATION_PRODUCT_BUILD_EXCLUSION_MISSING", annotation=index))
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "findings": findings,
                "annotation_boundary_violation": len(findings)}


class PrototypeDevelopmentHandoffSafetyGate:
    gate_id = "MG-PROTOTYPE-DEVELOPMENT-HANDOFF-SAFETY"

    def evaluate(self, product_component_classes: Iterable[str], prd_input_classes: Iterable[str],
                 engineering_input_classes: Iterable[str]) -> Dict[str, Any]:
        promoted = [value for value in (*product_component_classes, *prd_input_classes, *engineering_input_classes)
                    if value in ANNOTATION_CLASSES]
        return {"gate_id": self.gate_id, "status": "FAIL" if promoted else "PASS",
                "annotation_promoted_to_product_requirement": len(promoted),
                "machine_metadata_promoted_to_ui_requirement": sum(value != "REVIEW_ANNOTATION" for value in promoted)}


class FullPrototypePresentationIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-PRESENTATION-INTEGRITY"

    def evaluate(self, *, rendered_sections: Sequence[Mapping[str, Any]], mode: str,
                 breadcrumb_contracts: Sequence[Mapping[str, Any]], annotations: Sequence[Mapping[str, Any]],
                 handoff: Mapping[str, Iterable[str]] | None = None) -> Dict[str, Any]:
        leakage = PrototypeAnnotationLeakageGate().evaluate(rendered_sections, mode=mode)
        boundary = PrototypeAnnotationBoundaryGate().evaluate(annotations)
        breadcrumb_findings: list[Dict[str, Any]] = []
        for item in breadcrumb_contracts:
            contract = item.get("contract", item)
            context = item.get("context", {})
            breadcrumb_findings.extend(validate_breadcrumb_contract(contract))
            visibility = contract.get("breadcrumb", {}).get("visibility")
            if context.get("route_type") in {"PRIMARY_HOME", "LANDING_PAGE"} and visibility != "HIDDEN":
                breadcrumb_findings.append(_finding("LANDING_PAGE_BREADCRUMB_VISIBLE",
                                                     route_ref=context.get("route_ref")))
        handoff_result = PrototypeDevelopmentHandoffSafetyGate().evaluate(
            *(tuple((handoff or {}).get(key, ())) for key in ("product", "prd", "engineering")))
        counts = {
            "landing_page_breadcrumb_violation": sum(item["code"] == "LANDING_PAGE_BREADCRUMB_VISIBLE" for item in breadcrumb_findings),
            "breadcrumb_duplicate_segment": sum(item["code"] == "BREADCRUMB_DUPLICATE_SEGMENT" for item in breadcrumb_findings),
            "breadcrumb_wrong_source": sum(item["code"] == "BREADCRUMB_WRONG_SOURCE" for item in breadcrumb_findings),
            "prototype_annotation_leakage": leakage["prototype_annotation_leakage"],
            "business_ui_annotation_mixed": sum(item["code"] == "PROTOTYPE_ANNOTATION_LEAKAGE" for item in leakage["findings"]),
            "debug_metadata_visible_in_product_view": sum(item.get("presentation_class") == "DEBUG_METADATA" for item in rendered_sections) if mode == PRODUCT_MODE else 0,
            "machine_evidence_visible_in_product_view": sum(item.get("presentation_class") == "MACHINE_EVIDENCE" for item in rendered_sections) if mode == PRODUCT_MODE else 0,
            "annotation_boundary_violation": boundary["annotation_boundary_violation"],
            "annotation_promoted_to_product_requirement": handoff_result["annotation_promoted_to_product_requirement"],
        }
        findings = [*leakage["findings"], *boundary["findings"], *breadcrumb_findings]
        if handoff_result["status"] == "FAIL":
            findings.append(_finding("ANNOTATION_PROMOTED_TO_PRODUCT_REQUIREMENT"))
        return {"gate_id": self.gate_id, "status": "FAIL" if findings or any(counts.values()) else "PASS",
                "counts": counts, "findings": findings}


def assess_legacy_presentation_baseline(*, candidate_version: str, hgq2_status: str,
                                        presentation_contract_present: bool, metadata_visible: bool,
                                        authority_candidates: int = 1) -> Dict[str, Any]:
    if candidate_version not in {f"0.1.0-candidate.{number}" for number in range(9, 13)}:
        return {"status": "FAIL", "classification": "UNSUPPORTED_SOURCE_VERSION"}
    if authority_candidates != 1:
        return {"status": "FAIL", "classification": "PRESENTATION_AUTHORITY_AMBIGUOUS", "silent_product_change": False}
    incomplete = not presentation_contract_present or metadata_visible
    if not incomplete:
        return {"status": "PASS", "classification": "PROTOTYPE_PRESENTATION_BASELINE_COMPLETE"}
    result = {"status": "MIGRATION_REQUIRED", "classification": "PROTOTYPE_PRESENTATION_BASELINE_INCOMPLETE",
              "silent_product_change": False, "invalidate_product_model": False,
              "invalidate_full_prototype": True, "invalidation": "INVALIDATED_BY_PRESENTATION_BASELINE_REVISION"}
    if hgq2_status in {"ACCEPTED", "HG-Q3_OPEN", "OPEN_HG-Q3"}:
        result["reopen"] = "HG-Q2_REVISION"
    else:
        result["target"] = "HG-Q2"
    return result
