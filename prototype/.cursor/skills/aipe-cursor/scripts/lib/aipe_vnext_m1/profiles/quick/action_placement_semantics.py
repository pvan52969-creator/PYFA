from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, Mapping, Sequence


TARGET_SCOPES = {"PAGE", "SINGLE_RECORD", "MULTI_RECORD", "CURRENT_OBJECT", "FORM", "SESSION", "GLOBAL", "NO_RECORD_CONTEXT"}
RECORD_CARDINALITIES = {"ZERO", "ONE", "MANY", "ONE_OR_MANY", "NOT_APPLICABLE"}
UI_SCOPES = {"QUERY", "FILTER", "RESET", "PAGE_TOOLBAR", "CREATE", "IMPORT", "EXPORT", "BATCH", "ROW_SCOPED", "ROW_STATE_ACTION", "DETAIL_ENTRY", "INLINE", "FORM_ACTION", "SPECIAL_PAGE_ACTION", "NAVIGATION", "SYSTEM_ONLY", "NO_DIRECT_UI"}
UI_REGIONS = {"QUERY_AREA", "PAGE_PRIMARY_ACTION", "PAGE_SECONDARY_TOOLBAR", "BATCH_ACTION_BAR", "TABLE_OPERATION_COLUMN", "CARD_ITEM_ACTION", "DETAIL_ACTION_BAR", "FORM_FOOTER", "FORM_INLINE", "SPECIAL_PAGE_PRIMARY", "SPECIAL_PAGE_SECONDARY", "INLINE_CONTENT", "HIDDEN_SYSTEM"}
ROW_SCOPES = {"ROW_SCOPED", "ROW_STATE_ACTION", "DETAIL_ENTRY"}
ROW_REGIONS = {"TABLE_OPERATION_COLUMN", "CARD_ITEM_ACTION"}
FORM_REGIONS = {"FORM_FOOTER", "FORM_INLINE", "INLINE_CONTENT"}
SPECIAL_REGIONS = {"SPECIAL_PAGE_PRIMARY", "SPECIAL_PAGE_SECONDARY", "FORM_FOOTER", "FORM_INLINE"}
STATE_EFFECTS = {"STATE_TRANSITION", "REVIEW_DECISION", "DELETE_OR_ARCHIVE", "PUBLISH", "UNPUBLISH"}


def _finding(code: str, row: Mapping[str, Any], **detail: Any) -> Dict[str, Any]:
    return {"code": code, "action_ref": row.get("action_ref"), "application_ref": row.get("application_ref"), "page_ref": row.get("page_ref"), **detail}


def _effects(row: Mapping[str, Any]) -> set[str]:
    value = row.get("effect_types", row.get("effect_type", ()))
    return {value} if isinstance(value, str) else {str(item) for item in value or ()}


def _required(trigger: Mapping[str, Any], key: str) -> bool:
    return trigger.get(key) in {True, "REQUIRED"}


def derive_list_single_record_action(row: Mapping[str, Any], page: Mapping[str, Any]) -> bool:
    presentation = str(page.get("result_presentation", page.get("presentation", "")))
    archetype = str(page.get("experience_archetype", ""))
    has_list = bool(page.get("list_experience_ref")) or presentation in {"TABLE", "CARD_LIST", "CONTENT_LIST"} or archetype in {"MANAGEMENT_LIST", "REVIEW_QUEUE", "SEARCH_AND_DISCOVERY"}
    return row.get("target_scope") == "SINGLE_RECORD" and has_list


def validate_target_scope(row: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    scope, cardinality = row.get("target_scope"), row.get("record_cardinality")
    if scope not in TARGET_SCOPES:
        return [_finding("MISSING_TARGET_SCOPE", row)]
    if cardinality not in RECORD_CARDINALITIES:
        findings.append(_finding("TARGET_SCOPE_ACTION_EFFECT_CONFLICT", row, field="record_cardinality"))
    if scope == "SINGLE_RECORD" and (cardinality != "ONE" or not row.get("current_record_required") or not row.get("target_business_object_ref")):
        findings.append(_finding("SINGLE_RECORD_WITHOUT_RECORD_TARGET", row))
    if scope == "MULTI_RECORD" and (cardinality not in {"MANY", "ONE_OR_MANY"} or not row.get("selection_required")):
        findings.append(_finding("MULTI_RECORD_WITHOUT_SELECTION", row))
    if scope in {"PAGE", "NO_RECORD_CONTEXT", "GLOBAL"} and row.get("current_record_required"):
        findings.append(_finding("PAGE_ACTION_WITH_RECORD_DEPENDENCY", row))
    if scope == "FORM" and not row.get("form_context_required"):
        findings.append(_finding("FORM_ACTION_WITHOUT_FORM_CONTEXT", row))
    if scope == "CURRENT_OBJECT" and not row.get("current_object_required"):
        findings.append(_finding("TARGET_SCOPE_ACTION_EFFECT_CONFLICT", row, field="current_object_required"))
    if scope == "SESSION" and (not row.get("session_context_required") or row.get("current_record_required")):
        findings.append(_finding("SESSION_ACTION_WITH_BUSINESS_ROW_CONTEXT", row))
    return findings


def validate_trigger_context(row: Mapping[str, Any]) -> list[Dict[str, Any]]:
    trigger = row.get("required_context", row.get("trigger_context", {})) or {}
    scope, ui_scope, effects = row.get("target_scope"), row.get("ui_scope"), _effects(row)
    findings: list[Dict[str, Any]] = []
    if ui_scope in ROW_SCOPES and not _required(trigger, "record_identity"):
        findings.append(_finding("ROW_ACTION_WITHOUT_RECORD_IDENTITY", row))
    if ui_scope == "ROW_STATE_ACTION" and effects & STATE_EFFECTS and not _required(trigger, "current_state"):
        findings.append(_finding("ROW_STATE_ACTION_WITHOUT_STATE_CONTEXT", row))
    if ui_scope in {"PAGE_TOOLBAR", "CREATE", "IMPORT", "EXPORT", "QUERY", "FILTER", "RESET"} and _required(trigger, "record_identity"):
        findings.append(_finding("PAGE_ACTION_WITH_CURRENT_ROW_REQUIREMENT", row))
    if scope == "MULTI_RECORD" and not _required(trigger, "selected_record_set"):
        findings.append(_finding("BATCH_ACTION_WITHOUT_SELECTION_CONTEXT", row))
    if scope in {"FORM", "CURRENT_OBJECT"} and _required(trigger, "record_identity") and not row.get("inline_row_edit_authority"):
        findings.append(_finding("FORM_ACTION_WITH_ROW_CONTEXT_LEAKAGE", row))
    if scope == "SESSION" and (_required(trigger, "record_identity") or _required(trigger, "current_state")):
        findings.append(_finding("SPECIAL_ACTION_WITH_ROW_CONTEXT_LEAKAGE", row))
    if scope == "SINGLE_RECORD" and not _required(trigger, "record_identity"):
        findings.append(_finding("TRIGGER_CONTEXT_TARGET_SCOPE_CONFLICT", row))
    if scope in {"PAGE", "GLOBAL", "NO_RECORD_CONTEXT"} and _required(trigger, "record_identity"):
        findings.append(_finding("TRIGGER_CONTEXT_TARGET_SCOPE_CONFLICT", row))
    return findings


def validate_placement_semantics(row: Mapping[str, Any], page: Mapping[str, Any] | None = None) -> list[Dict[str, Any]]:
    page = page or {}
    scope, ui_scope, region, effects = row.get("target_scope"), row.get("ui_scope"), row.get("ui_region"), _effects(row)
    findings: list[Dict[str, Any]] = []
    if ui_scope not in UI_SCOPES or region not in UI_REGIONS:
        return [_finding("ACTION_WITHOUT_PLACEMENT", row)]
    if ui_scope in {"QUERY", "FILTER", "RESET"} and (scope not in {"PAGE", "NO_RECORD_CONTEXT"} or region != "QUERY_AREA"):
        findings.append(_finding("QUERY_ACTION_WRONG_PLACEMENT", row))
    if ui_scope == "IMPORT" and "IMPORT_DATA" not in effects:
        findings.append(_finding("IMPORT_WITHOUT_IMPORT_EFFECT", row))
    if ui_scope == "EXPORT" and "EXPORT_DATA" not in effects:
        findings.append(_finding("EXPORT_WITHOUT_EXPORT_EFFECT", row))
    if ui_scope == "CREATE" and "CREATE_RECORD" not in effects:
        findings.append(_finding("CREATE_ACTION_WRONG_PLACEMENT", row))
    if ui_scope in ROW_SCOPES and scope != "SINGLE_RECORD":
        findings.append(_finding("ROW_ACTION_WITHOUT_SINGLE_RECORD_SCOPE", row))
    if ui_scope == "ROW_STATE_ACTION" and not effects & STATE_EFFECTS:
        findings.append(_finding("STATE_ACTION_NOT_ROW_OR_VALID_CONTEXT", row))
    if scope == "SINGLE_RECORD" and derive_list_single_record_action(row, page) and region not in ROW_REGIONS and not row.get("row_click_interaction_ref"):
        findings.extend((_finding("SINGLE_RECORD_ACTION_WRONGLY_IN_PAGE_TOOLBAR", row), _finding("SINGLE_RECORD_ACTION_MISSING_ITEM_ACTION_REGION", row)))
    if scope == "MULTI_RECORD" and (ui_scope != "BATCH" or region != "BATCH_ACTION_BAR"):
        findings.append(_finding("BATCH_ACTION_IN_OPERATION_COLUMN", row))
    if scope in {"FORM", "CURRENT_OBJECT"} and ui_scope != "FORM_ACTION":
        findings.append(_finding("FORM_ACTION_WRONG_PLACEMENT", row))
    if scope == "FORM" and region not in FORM_REGIONS:
        findings.append(_finding("FORM_ACTION_OUTSIDE_FORM_CONTEXT", row))
    if scope == "SESSION" and (ui_scope != "SPECIAL_PAGE_ACTION" or region not in SPECIAL_REGIONS):
        findings.append(_finding("SPECIAL_PAGE_ACTION_WRONG_PLACEMENT", row))
    if ui_scope in {"SYSTEM_ONLY", "NO_DIRECT_UI"} and region != "HIDDEN_SYSTEM":
        findings.append(_finding("SYSTEM_ACTION_VISIBLE", row))
    if region == "QUERY_AREA" and ui_scope not in {"QUERY", "FILTER", "RESET"}:
        findings.append(_finding("QUERY_ACTION_OUTSIDE_QUERY_AREA", row))
    if region in ROW_REGIONS and scope in {"PAGE", "GLOBAL", "NO_RECORD_CONTEXT"}:
        findings.append(_finding("PAGE_PRIMARY_ACTION_INSIDE_ROW_REGION", row))
    if region in ROW_REGIONS and scope == "SESSION":
        findings.append(_finding("SPECIAL_PAGE_ACTION_IN_TABLE_REGION", row))
    return findings


class _Gate:
    gate_ref = ""
    def _result(self, findings: Sequence[Mapping[str, Any]], metrics: Mapping[str, Any]) -> Dict[str, Any]:
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS", "metrics": dict(metrics), "findings": list(findings)}


class ActionTargetScopeIntegrityGate(_Gate):
    gate_ref = "MG-ACTION-TARGET-SCOPE-INTEGRITY"
    def evaluate(self, rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for row in rows for item in validate_target_scope(row)]; c = Counter(item["code"] for item in findings)
        return self._result(findings, {"missing_target_scope": c["MISSING_TARGET_SCOPE"], "target_scope_action_effect_conflict": c["TARGET_SCOPE_ACTION_EFFECT_CONFLICT"], "single_record_without_record_target": c["SINGLE_RECORD_WITHOUT_RECORD_TARGET"], "multi_record_without_selection": c["MULTI_RECORD_WITHOUT_SELECTION"], "page_action_with_record_dependency": c["PAGE_ACTION_WITH_RECORD_DEPENDENCY"], "form_action_without_form_context": c["FORM_ACTION_WITHOUT_FORM_CONTEXT"], "session_action_with_business_row_context": c["SESSION_ACTION_WITH_BUSINESS_ROW_CONTEXT"]})


class ActionTriggerContextIntegrityGate(_Gate):
    gate_ref = "MG-ACTION-TRIGGER-CONTEXT-INTEGRITY"
    def evaluate(self, rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for row in rows for item in validate_trigger_context(row)]; c = Counter(item["code"] for item in findings)
        keys = ("ROW_ACTION_WITHOUT_RECORD_IDENTITY", "ROW_STATE_ACTION_WITHOUT_STATE_CONTEXT", "PAGE_ACTION_WITH_CURRENT_ROW_REQUIREMENT", "BATCH_ACTION_WITHOUT_SELECTION_CONTEXT", "FORM_ACTION_WITH_ROW_CONTEXT_LEAKAGE", "SPECIAL_ACTION_WITH_ROW_CONTEXT_LEAKAGE", "TRIGGER_CONTEXT_TARGET_SCOPE_CONFLICT")
        return self._result(findings, {key.lower(): c[key] for key in keys})


class ActionPlacementSemanticIntegrityGate(_Gate):
    gate_ref = "MG-ACTION-PLACEMENT-SEMANTIC-INTEGRITY"
    def evaluate(self, rows: Sequence[Mapping[str, Any]], pages: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
        index = {(str(p.get("application_ref")), str(p.get("page_ref"))): p for p in pages}
        findings = [item for row in rows for item in validate_placement_semantics(row, index.get((str(row.get("application_ref")), str(row.get("page_ref"))), {}))]; c = Counter(item["code"] for item in findings)
        return self._result(findings, {"action_without_placement": c["ACTION_WITHOUT_PLACEMENT"], "query_action_wrong_placement": c["QUERY_ACTION_WRONG_PLACEMENT"], "create_action_wrong_placement": c["CREATE_ACTION_WRONG_PLACEMENT"], "import_without_import_effect": c["IMPORT_WITHOUT_IMPORT_EFFECT"], "export_without_export_effect": c["EXPORT_WITHOUT_EXPORT_EFFECT"], "row_action_without_single_record_scope": c["ROW_ACTION_WITHOUT_SINGLE_RECORD_SCOPE"], "single_record_action_wrongly_in_page_toolbar": c["SINGLE_RECORD_ACTION_WRONGLY_IN_PAGE_TOOLBAR"], "state_action_not_row_or_valid_context": c["STATE_ACTION_NOT_ROW_OR_VALID_CONTEXT"], "form_action_wrong_placement": c["FORM_ACTION_WRONG_PLACEMENT"], "special_page_action_wrong_placement": c["SPECIAL_PAGE_ACTION_WRONG_PLACEMENT"], "system_action_visible": c["SYSTEM_ACTION_VISIBLE"]})


class ListSingleRecordActionIntegrityGate(_Gate):
    gate_ref = "MG-LIST-SINGLE-RECORD-ACTION-INTEGRITY"
    def evaluate(self, rows: Sequence[Mapping[str, Any]], pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        index = {(str(p.get("application_ref")), str(p.get("page_ref"))): p for p in pages}; findings = []
        for row in rows:
            derived = derive_list_single_record_action(row, index.get((str(row.get("application_ref")), str(row.get("page_ref"))), {}))
            if row.get("list_record_action") is not None and bool(row.get("list_record_action")) != derived: findings.append(_finding("LIST_SINGLE_RECORD_ACTION_UNMARKED", row))
            if derived and not row.get("current_record_required"): findings.append(_finding("LIST_RECORD_ACTION_WITHOUT_RECORD_CONTEXT", row))
            if derived and row.get("ui_region") not in ROW_REGIONS and not row.get("row_click_interaction_ref"): findings.extend((_finding("LIST_RECORD_ACTION_NOT_REACHABLE_FROM_ITEM", row), _finding("SINGLE_RECORD_ACTION_MISSING_ITEM_ACTION_REGION", row)))
            if row.get("target_scope") == "MULTI_RECORD" and row.get("list_record_action"): findings.append(_finding("BATCH_ACTION_MISCLASSIFIED_AS_SINGLE_RECORD", row))
            if row.get("target_scope") in {"PAGE", "GLOBAL", "NO_RECORD_CONTEXT"} and row.get("list_record_action"): findings.append(_finding("PAGE_ACTION_MISCLASSIFIED_AS_SINGLE_RECORD", row))
        c = Counter(item["code"] for item in findings); keys = ("LIST_SINGLE_RECORD_ACTION_UNMARKED", "LIST_RECORD_ACTION_WITHOUT_RECORD_CONTEXT", "LIST_RECORD_ACTION_NOT_REACHABLE_FROM_ITEM", "SINGLE_RECORD_ACTION_MISSING_ITEM_ACTION_REGION", "BATCH_ACTION_MISCLASSIFIED_AS_SINGLE_RECORD", "PAGE_ACTION_MISCLASSIFIED_AS_SINGLE_RECORD")
        return self._result(findings, {key.lower(): c[key] for key in keys})


class ActionUIRegionIntegrityGate(_Gate):
    gate_ref = "MG-ACTION-UI-REGION-INTEGRITY"
    def evaluate(self, rows: Sequence[Mapping[str, Any]], pages: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
        all_findings = ActionPlacementSemanticIntegrityGate().evaluate(rows, pages)["findings"]
        codes = {"SINGLE_RECORD_ACTION_MISSING_ITEM_ACTION_REGION", "BATCH_ACTION_IN_OPERATION_COLUMN", "QUERY_ACTION_WRONG_PLACEMENT", "FORM_ACTION_OUTSIDE_FORM_CONTEXT", "SPECIAL_PAGE_ACTION_IN_TABLE_REGION", "PAGE_PRIMARY_ACTION_INSIDE_ROW_REGION"}
        findings = [f for f in all_findings if f["code"] in codes]; c = Counter(f["code"] for f in findings)
        return self._result(findings, {"single_record_table_action_outside_operation_column": c["SINGLE_RECORD_ACTION_MISSING_ITEM_ACTION_REGION"], "batch_action_in_operation_column": c["BATCH_ACTION_IN_OPERATION_COLUMN"], "query_action_outside_query_area": c["QUERY_ACTION_WRONG_PLACEMENT"], "form_action_outside_form_context": c["FORM_ACTION_OUTSIDE_FORM_CONTEXT"], "special_page_action_in_table_region": c["SPECIAL_PAGE_ACTION_IN_TABLE_REGION"], "page_primary_action_inside_row_region": c["PAGE_PRIMARY_ACTION_INSIDE_ROW_REGION"]})


class RowActionOperationColumnIntegrityGateV2(ListSingleRecordActionIntegrityGate):
    gate_ref = "MG-ROW-ACTION-OPERATION-COLUMN-INTEGRITY"


class HGQ2ActionPlacementSemanticIntegrityGate(_Gate):
    gate_ref = "MG-HG-Q2-ACTION-PLACEMENT-SEMANTIC-INTEGRITY"
    def evaluate(self, rows: Sequence[Mapping[str, Any]], pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        gates = [ActionTargetScopeIntegrityGate().evaluate(rows), ActionTriggerContextIntegrityGate().evaluate(rows), ActionPlacementSemanticIntegrityGate().evaluate(rows, pages), ListSingleRecordActionIntegrityGate().evaluate(rows, pages), ActionUIRegionIntegrityGate().evaluate(rows, pages), RowActionOperationColumnIntegrityGateV2().evaluate(rows, pages)]
        return {"gate_ref": self.gate_ref, "status": "PASS" if all(g["status"] == "PASS" for g in gates) else "FAIL", "upstream_gate_ref": "MG-HG-Q2-TASK-ACTION-EXECUTABILITY-INTEGRITY", "gate_results": gates, "metrics": {"failed_gate_count": sum(g["status"] != "PASS" for g in gates)}}


def placement_signature(rows: Iterable[Mapping[str, Any]]) -> tuple[tuple[str, str, str, str], ...]:
    return tuple(sorted((str(r.get("action_ref")), str(r.get("target_scope")), str(r.get("ui_scope")), str(r.get("ui_region"))) for r in rows))
