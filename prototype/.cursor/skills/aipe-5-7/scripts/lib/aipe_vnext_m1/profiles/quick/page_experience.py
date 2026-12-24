from __future__ import annotations

import copy
from typing import Any, Dict, Mapping, Sequence


PAGE_ARCHETYPES = {
    "SEARCH_AND_DISCOVERY", "ENTITY_DIRECTORY", "CONTENT_DISCOVERY", "CONTENT_FEED",
    "PERSONAL_WORKSPACE", "APPLICATION_CENTER", "APPLICATION_LIST", "APPLICATION_FORM",
    "REVIEW_QUEUE", "REVIEW_WORKBENCH", "MANAGEMENT_LIST", "MANAGEMENT_CRUD",
    "GENERIC_MANAGEMENT_CRUD", "DATA_QUERY", "MASTER_DATA_DIRECTORY", "HISTORY_LIST",
    "DETAIL", "SERVICE_PORTAL", "SERVICE_ENTRY_PAGE", "CONFIGURATION_PAGE", "AUDIT_LOG",
}
LIST_ARCHETYPES = {
    "SEARCH_AND_DISCOVERY", "ENTITY_DIRECTORY", "CONTENT_DISCOVERY", "CONTENT_FEED",
    "APPLICATION_LIST", "REVIEW_QUEUE", "MANAGEMENT_LIST", "MANAGEMENT_CRUD",
    "GENERIC_MANAGEMENT_CRUD", "DATA_QUERY", "MASTER_DATA_DIRECTORY", "HISTORY_LIST", "AUDIT_LOG",
}
RESULT_MODES = {"TABLE", "CARD_LIST", "CONTENT_LIST", "FEED", "QUEUE", "DIRECTORY", "TIMELINE"}
ACTION_SCOPES = {
    "QUERY", "FILTER", "RESET", "PAGE_TOOLBAR", "CREATE", "IMPORT", "EXPORT", "BATCH",
    "ROW_SCOPED", "ROW_STATE_ACTION", "DETAIL_ENTRY", "INLINE", "NAVIGATION", "SYSTEM_ONLY", "NO_DIRECT_UI",
}
PAGE_RENDERERS = {
    "SEARCH_AND_DISCOVERY": "SearchDiscoveryRenderer", "ENTITY_DIRECTORY": "DirectoryRenderer",
    "CONTENT_DISCOVERY": "ContentDiscoveryRenderer", "CONTENT_FEED": "ContentFeedRenderer",
    "APPLICATION_LIST": "ApplicationListRenderer", "APPLICATION_FORM": "ApplicationFormRenderer",
    "REVIEW_QUEUE": "ReviewQueueRenderer", "REVIEW_WORKBENCH": "ReviewWorkbenchRenderer",
    "MANAGEMENT_LIST": "ManagementListRenderer", "MANAGEMENT_CRUD": "ManagementCrudRenderer",
    "GENERIC_MANAGEMENT_CRUD": "GenericManagementCrudRenderer", "DATA_QUERY": "DataQueryRenderer",
    "MASTER_DATA_DIRECTORY": "MasterDataDirectoryRenderer", "HISTORY_LIST": "HistoryListRenderer",
    "DETAIL": "DetailRenderer", "AUDIT_LOG": "AuditLogRenderer", "PERSONAL_WORKSPACE": "PersonalWorkspaceRenderer",
    "APPLICATION_CENTER": "ApplicationCenterRenderer", "SERVICE_PORTAL": "ServicePortalRenderer",
    "SERVICE_ENTRY_PAGE": "ServiceEntryRenderer", "CONFIGURATION_PAGE": "ConfigurationRenderer",
}
ACTUAL_VERIFICATION_SOURCES = {"COMPONENT_IMPORT", "ROUTE_BINDING", "REACT_COMPONENT_TREE", "BROWSER_DOM", "EVENT_WIRING"}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def _refs(value: Mapping[str, Any], key: str) -> list[str]:
    return [str(item) for item in value.get(key, ()) if item]


def validate_page_experience(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    task = value.get("primary_user_task", {})
    task_fields = (("task_id", "actor_role_refs", "primary_task_type", "task_goal", "interaction_mode", "mutability")
                   if task.get("schema_version") == "AIPE_PRIMARY_USER_TASK_V1"
                   else ("role_ref", "entry_reason", "task_goal", "interaction_mode"))
    for key in task_fields:
        if not task.get(key):
            findings.append(_finding("PRIMARY_USER_TASK_INCOMPLETE", field=key))
    if len(str(task.get("task_goal", "")).strip()) < 8 or "承载本 Feature" in str(task.get("task_goal", "")):
        findings.append(_finding("PRIMARY_USER_TASK_GENERIC"))
    archetype = value.get("experience_archetype")
    if archetype not in PAGE_ARCHETYPES:
        findings.append(_finding("PAGE_EXPERIENCE_ARCHETYPE_MISSING_OR_INVALID"))
    if not value.get("page_ref") or not value.get("application") or not value.get("route_ref"):
        findings.append(_finding("PAGE_EXPERIENCE_IDENTITY_MISSING"))
    if not value.get("applicable_roles") or not value.get("source_authority"):
        findings.append(_finding("PAGE_EXPERIENCE_AUTHORITY_MISSING"))
    if archetype in LIST_ARCHETYPES:
        for key in ("query_projection_ref", "result_projection_ref", "list_experience_ref", "action_placement_ref"):
            if not value.get(key):
                findings.append(_finding("PAGE_SPECIFIC_PROJECTION_INCOMPLETE", field=key))
    if archetype in {"SEARCH_AND_DISCOVERY", "CONTENT_DISCOVERY", "ENTITY_DIRECTORY", "HISTORY_LIST", "AUDIT_LOG"}:
        if value.get("editable_scope") not in {"NONE", "EXPLICIT_INLINE_EDIT"}:
            findings.append(_finding("READ_ONLY_EDITABLE_SCOPE_VIOLATION"))
        if value.get("form_projection_ref") and value.get("editable_scope") != "EXPLICIT_INLINE_EDIT":
            findings.append(_finding("READ_ONLY_PAGE_WITH_FORM"))
    return findings


def validate_query_projection(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings = []
    if not value.get("page_ref") or not value.get("source_authority"):
        findings.append(_finding("QUERY_PROJECTION_AUTHORITY_MISSING"))
    if not (_refs(value, "keyword_fields") or _refs(value, "filter_fields") or _refs(value, "advanced_filters")):
        findings.append(_finding("QUERY_FIELDS_MISSING"))
    if not value.get("search_action") or not value.get("reset_action"):
        findings.append(_finding("QUERY_ACTION_MISSING"))
    return findings


def validate_result_projection(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings = []
    if value.get("presentation_mode") not in RESULT_MODES:
        findings.append(_finding("RESULT_PRESENTATION_MODE_INVALID"))
    if not _refs(value, "item_identity_fields"):
        findings.append(_finding("RESULT_IDENTITY_FIELD_MISSING"))
    if not value.get("source_authority"):
        findings.append(_finding("RESULT_PROJECTION_AUTHORITY_MISSING"))
    return findings


def validate_action_placement(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings = []
    if value.get("ui_scope") not in ACTION_SCOPES:
        findings.append(_finding("ACTION_UI_SCOPE_INVALID"))
    if not value.get("action_ref") or not value.get("page_ref") or not value.get("source_authority"):
        findings.append(_finding("ACTION_PLACEMENT_AUTHORITY_MISSING"))
    if value.get("ui_scope") not in {"SYSTEM_ONLY", "NO_DIRECT_UI"} and not str(value.get("human_label", "")).strip():
        findings.append(_finding("MISSING_HUMAN_UI_LABEL"))
    if value.get("ui_scope") in {"ROW_SCOPED", "ROW_STATE_ACTION"}:
        context = value.get("trigger_context", {})
        for key in ("record_identity", "object_instance", "action_ref", "role", "data_scope", "page_ref"):
            if not context.get(key):
                findings.append(_finding("TRIGGER_WITHOUT_RECORD_CONTEXT", field=key))
        if not value.get("carrier_ref") and not value.get("target_route"):
            findings.append(_finding("ROW_ACTION_WITHOUT_CARRIER_OR_ROUTE"))
    return findings


def validate_action_ui_label(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    label = str(value.get("human_ui_label", "")).strip()
    meaning = str(value.get("business_meaning", "")).strip()
    findings = []
    if not label:
        findings.append(_finding("MISSING_HUMAN_UI_LABEL"))
    if label and meaning and label == meaning:
        findings.append(_finding("BUSINESS_DESCRIPTION_USED_AS_BUTTON"))
    if label.startswith(("ACT-", "ACTION_", "SYS-")):
        findings.append(_finding("MACHINE_ACTION_ID_VISIBLE"))
    if not value.get("source_authority"):
        findings.append(_finding("ACTION_UI_LABEL_AUTHORITY_MISSING"))
    return findings


def validate_list_experience(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings = []
    columns = list(value.get("list_columns", ()))
    if not value.get("primary_user_task") or not value.get("source_authority"):
        findings.append(_finding("LIST_EXPERIENCE_AUTHORITY_MISSING"))
    if not columns:
        findings.append(_finding("LIST_COLUMNS_WITHOUT_PAGE_AUTHORITY"))
    if value.get("projection_strategy") in {"BUSINESS_OBJECT_FIELD_UNION", "FIRST_N_FIELDS"}:
        findings.append(_finding("GENERIC_LIST_PROJECTION_FORBIDDEN"))
    if columns and not any(c.get("purpose") == "IDENTITY" for c in columns):
        findings.append(_finding("REQUIRED_IDENTITY_FIELD_MISSING"))
    row_actions = list(value.get("row_actions", ()))
    required = bool(row_actions or value.get("detail_entry"))
    policy = value.get("operation_column_policy")
    if required and policy != "REQUIRED":
        findings.append(_finding("OPERATION_COLUMN_MISSING_WHEN_REQUIRED"))
    if not required and policy == "REQUIRED":
        findings.append(_finding("OPERATION_COLUMN_PRESENT_WITHOUT_ACTION"))
    toolbar = list(value.get("page_toolbar_actions", ()))
    for action in toolbar:
        if action.get("ui_scope") not in {"PAGE_TOOLBAR", "CREATE", "IMPORT", "EXPORT"}:
            findings.append(_finding("ILLEGAL_ACTION_IN_TOOLBAR", action_ref=action.get("action_ref")))
    for action in row_actions:
        if action.get("ui_scope") not in {"ROW_SCOPED", "ROW_STATE_ACTION", "DETAIL_ENTRY"}:
            findings.append(_finding("ROW_ACTION_SCOPE_MISMATCH", action_ref=action.get("action_ref")))
    return findings


def derive_page_experience(page: Mapping[str, Any], *, primary_user_task: Mapping[str, Any],
                           experience_archetype: str, source_authority: Mapping[str, Any],
                           projections: Mapping[str, Any]) -> Dict[str, Any]:
    if experience_archetype not in PAGE_ARCHETYPES:
        raise ValueError("HUMAN_DECISION_REQUIRED:PAGE_EXPERIENCE_ARCHETYPE")
    from aipe_vnext_m1.profiles.quick.page_semantic_coherence import page_semantic_key
    value = {
        "schema_version": "AIPE_PAGE_EXPERIENCE_CONTRACT_V1", "page_ref": page.get("page_id"),
        "page_semantic_key": page_semantic_key(str(page.get("application", "")), str(page.get("page_id", ""))),
        "application": page.get("application"), "route_ref": page.get("route_ref"),
        "page_class": page.get("page_class", "STANDARD_PAGE"), "primary_user_task": copy.deepcopy(dict(primary_user_task)),
        "secondary_user_tasks": list(page.get("secondary_user_tasks", ())), "experience_archetype": experience_archetype,
        "applicable_roles": list(page.get("applicable_roles", ())), "role_variants": copy.deepcopy(list(page.get("role_variants", ()))),
        "applicable_states": list(page.get("applicable_states", ())), "state_variants": copy.deepcopy(list(page.get("state_variants", ()))),
        "primary_business_object_refs": list(page.get("primary_business_object_refs", ())),
        "supporting_business_object_refs": list(page.get("supporting_business_object_refs", ())),
        "query_projection_ref": projections.get("query_projection_ref"), "result_projection_ref": projections.get("result_projection_ref"),
        "list_experience_ref": projections.get("list_experience_ref"), "detail_projection_ref": projections.get("detail_projection_ref"),
        "form_projection_ref": projections.get("form_projection_ref"), "action_placement_ref": projections.get("action_placement_ref"),
        "primary_actions": list(page.get("primary_actions", ())), "secondary_actions": list(page.get("secondary_actions", ())),
        "carrier_bindings": copy.deepcopy(list(page.get("carrier_bindings", ()))), "information_structure": copy.deepcopy(page.get("information_structure", {})),
        "empty_state": copy.deepcopy(page.get("empty_state", {})), "loading_state": copy.deepcopy(page.get("loading_state", {})),
        "error_state": copy.deepcopy(page.get("error_state", {})), "responsive_behavior": copy.deepcopy(page.get("responsive_behavior", {"375": "STACK", "1440": "CONTRACT_DEFINED"})),
        "renderer_selection_ref": projections.get("renderer_selection_ref"), "editable_scope": page.get("editable_scope", "NONE"),
        "source_authority": copy.deepcopy(dict(source_authority)), "fallback_policy": "FAIL_CLOSED",
    }
    findings = validate_page_experience(value)
    if findings:
        raise ValueError("PAGE_EXPERIENCE_INVALID:" + ",".join(item["code"] for item in findings))
    return value


def select_standard_page_renderer(experience: Mapping[str, Any], *, authority_ref: str) -> Dict[str, Any]:
    if validate_page_experience(experience):
        raise ValueError("PAGE_EXPERIENCE_MISSING_OR_INVALID")
    renderer = PAGE_RENDERERS.get(str(experience.get("experience_archetype")))
    if not renderer:
        raise ValueError("UNKNOWN_PAGE_EXPERIENCE_RENDERER")
    return {"schema_version": "AIPE_PAGE_RENDERER_SELECTION_CONTRACT_V1", "page_id": experience["page_ref"],
            "page_class": "STANDARD_PAGE", "experience_ref": f"page-experience:{experience['page_ref']}",
            "composition_ref": None, "experience_archetype": experience["experience_archetype"],
            "renderer_type": renderer, "selection_reason": ["ACCEPTED_PAGE_EXPERIENCE"], "authority_ref": authority_ref}


class PageExperienceIntegrityGate:
    gate_id = "MG-HG-Q2-PAGE-EXPERIENCE-COMPLETENESS"

    def evaluate(self, pages: Sequence[Mapping[str, Any]], experiences: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        for page in pages:
            page_id = str(page.get("page_id"))
            experience = experiences.get(page_id)
            if not experience:
                findings.append(_finding("PAGE_EXPERIENCE_MISSING", page_id=page_id))
            else:
                findings.extend({**item, "page_id": page_id} for item in validate_page_experience(experience))
        codes = [item["code"] for item in findings]
        counts = {"canonical_page_without_primary_user_task": codes.count("PRIMARY_USER_TASK_INCOMPLETE") + codes.count("PRIMARY_USER_TASK_GENERIC"),
                  "canonical_page_without_experience": codes.count("PAGE_EXPERIENCE_MISSING"),
                  "list_page_without_list_experience": sum(item.get("field") == "list_experience_ref" for item in findings),
                  "role_variant_missing_when_required": sum(bool(page.get("role_variant_required")) and not experiences.get(str(page.get("page_id")), {}).get("role_variants") for page in pages)}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings or counts["role_variant_missing_when_required"] else "PASS", "counts": counts, "findings": findings}


class ListProjectionIntegrityGate:
    gate_id = "MG-LIST-PROJECTION-INTEGRITY"

    def evaluate(self, lists: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for value in lists for item in validate_list_experience(value)]
        codes = [item["code"] for item in findings]
        counts = {"list_columns_without_page_authority": codes.count("LIST_COLUMNS_WITHOUT_PAGE_AUTHORITY"),
                  "business_object_union_used_as_list": sum(v.get("projection_strategy") == "BUSINESS_OBJECT_FIELD_UNION" for v in lists),
                  "generic_first_n_projection": sum(v.get("projection_strategy") == "FIRST_N_FIELDS" for v in lists),
                  "required_identity_field_missing": codes.count("REQUIRED_IDENTITY_FIELD_MISSING")}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class ActionPlacementIntegrityGate:
    gate_id = "MG-PAGE-TOOLBAR-ACTION-INTEGRITY"

    def evaluate(self, placements: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for value in placements for item in validate_action_placement(value)]
        toolbar = [v for v in placements if v.get("rendered_scope") == "PAGE_TOOLBAR"]
        for value in toolbar:
            if value.get("ui_scope") not in {"PAGE_TOOLBAR", "CREATE", "IMPORT", "EXPORT"}:
                findings.append(_finding("ACTION_UNION_TO_TOOLBAR", action_ref=value.get("action_ref")))
        codes = [item["code"] for item in findings]
        counts = {"page_action_union_to_toolbar": codes.count("ACTION_UNION_TO_TOOLBAR"),
                  "row_action_in_toolbar": sum(v.get("ui_scope") in {"ROW_SCOPED", "ROW_STATE_ACTION"} for v in toolbar),
                  "query_action_in_toolbar": sum(v.get("ui_scope") in {"QUERY", "FILTER", "RESET"} for v in toolbar),
                  "system_action_in_toolbar": sum(v.get("ui_scope") in {"SYSTEM_ONLY", "NO_DIRECT_UI"} for v in toolbar)}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class RuntimeConsumptionIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-RUNTIME-CONSUMPTION-INTEGRITY"

    def evaluate(self, evidence: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        for item in evidence:
            ref = item.get("contract_ref")
            source = item.get("verification_source")
            if source not in ACTUAL_VERIFICATION_SOURCES:
                findings.append(_finding("CONTRACT_SELF_PROOF_FORBIDDEN", contract_ref=ref))
            for key, code in (("registry_ref", "REGISTRY_BINDING_MISSING"), ("renderer_selection_ref", "RENDERER_SELECTION_MISSING"),
                              ("actual_renderer", "ACTUAL_RENDERER_MISSING"), ("actual_component", "ACTUAL_COMPONENT_MISSING"),
                              ("rendered_markers", "RENDERED_MARKERS_MISSING")):
                if not item.get(key):
                    findings.append(_finding(code, contract_ref=ref))
            if item.get("expected_renderer") != item.get("actual_renderer"):
                findings.append(_finding("EXPECTED_ACTUAL_RENDERER_MISMATCH", contract_ref=ref))
            if item.get("expected_pattern") and item.get("expected_pattern") not in item.get("rendered_markers", ()):
                findings.append(_finding("EXPECTED_PATTERN_NOT_RENDERED", contract_ref=ref))
        codes = [item["code"] for item in findings]
        counts = {"contract_self_proof": codes.count("CONTRACT_SELF_PROOF_FORBIDDEN"),
                  "runtime_binding_missing": sum(code.endswith("MISSING") for code in codes),
                  "renderer_mismatch": codes.count("EXPECTED_ACTUAL_RENDERER_MISMATCH"),
                  "pattern_mismatch": codes.count("EXPECTED_PATTERN_NOT_RENDERED")}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class CrossApplicationPageBindingIntegrityGate:
    gate_id = "MG-CROSS-APPLICATION-PAGE-BINDING-INTEGRITY"

    def evaluate(self, bindings: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        for item in bindings:
            route_application_ref = str(item.get("route_application_ref") or item.get("route_surface") or "")
            page_application_ref = str(item.get("page_application_ref") or item.get("page_surface") or "")
            if route_application_ref and page_application_ref and route_application_ref != page_application_ref:
                findings.append(_finding("CROSS_APPLICATION_PAGE_BINDING", route_ref=item.get("route_ref"), page_ref=item.get("page_ref")))
            if set(item.get("route_roles", ())) - set(item.get("page_roles", ())):
                findings.append(_finding("APPLICATION_ROLE_PROJECTION_MISMATCH", route_ref=item.get("route_ref")))
        codes = [item["code"] for item in findings]
        counts = {"application_ref_mismatch": codes.count("CROSS_APPLICATION_PAGE_BINDING"),
                  "application_role_projection_mismatch": codes.count("APPLICATION_ROLE_PROJECTION_MISMATCH")}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


CrossSurfacePageBindingIntegrityGate = CrossApplicationPageBindingIntegrityGate


class RoleSpecificPageProjectionIntegrityGate:
    gate_id = "MG-ROLE-SPECIFIC-PAGE-PROJECTION-INTEGRITY"

    def evaluate(self, projections: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        counts = {"admin_field_visible_on_student_page": sum(bool(p.get("admin_field_visible")) for p in projections),
                  "enterprise_edit_action_visible_on_student_page": sum(bool(p.get("enterprise_edit_action_visible")) for p in projections),
                  "cross_role_page_binding": sum(bool(p.get("cross_role_page_binding")) for p in projections),
                  "wrong_role_page_ref": sum(bool(p.get("wrong_role_page_ref")) for p in projections),
                  "data_scope_not_applied": sum(not p.get("data_scope_applied", False) for p in projections)}
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


class QueryUIProjectionIntegrityGate:
    gate_id = "MG-QUERY-UI-PROJECTION-INTEGRITY"

    def evaluate(self, actions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        query = [a for a in actions if a.get("ui_scope") in {"QUERY", "FILTER", "RESET"}]
        keys = [(a.get("page_ref"), a.get("ui_scope"), a.get("human_label")) for a in query]
        counts = {"duplicate_query_action": len(keys) - len(set(keys)),
                  "query_action_in_toolbar": sum(a.get("rendered_scope") == "PAGE_TOOLBAR" for a in query),
                  "business_query_description_as_button": sum(bool(a.get("business_description_as_button")) for a in query)}
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


class RowActionOperationColumnIntegrityGate:
    gate_id = "MG-ROW-ACTION-OPERATION-COLUMN-INTEGRITY"

    def evaluate(self, lists: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        counts = {"operation_column_missing_when_required": 0, "operation_column_present_without_action": 0,
                  "row_action_rendered_in_toolbar": 0}
        for value in lists:
            row = list(value.get("row_actions", ()))
            required = bool(row or value.get("detail_entry"))
            counts["operation_column_missing_when_required"] += int(required and value.get("operation_column_policy") != "REQUIRED")
            counts["operation_column_present_without_action"] += int(not required and value.get("operation_column_policy") == "REQUIRED")
            counts["row_action_rendered_in_toolbar"] += sum(a.get("rendered_scope") == "PAGE_TOOLBAR" for a in row)
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


class ActionUILabelIntegrityGate:
    gate_id = "MG-ACTION-UI-LABEL-INTEGRITY"

    def evaluate(self, labels: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for value in labels for item in validate_action_ui_label(value)]
        keys = [(v.get("surface"), v.get("context"), v.get("human_ui_label")) for v in labels]
        counts = {"business_description_used_as_button": sum(i["code"] == "BUSINESS_DESCRIPTION_USED_AS_BUTTON" for i in findings),
                  "machine_action_id_visible": sum(i["code"] == "MACHINE_ACTION_ID_VISIBLE" for i in findings),
                  "duplicate_ui_label_same_scope": len(keys) - len(set(keys)),
                  "missing_human_ui_label": sum(i["code"] == "MISSING_HUMAN_UI_LABEL" for i in findings)}
        return {"gate_id": self.gate_id, "status": "FAIL" if findings or counts["duplicate_ui_label_same_scope"] else "PASS",
                "counts": counts, "findings": findings}


class ActionCarrierReachabilityGate:
    gate_id = "MG-ACTION-CARRIER-REACHABILITY"

    def evaluate(self, carriers: Sequence[Mapping[str, Any]], triggers: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        by_carrier = {t.get("carrier_ref"): t for t in triggers if t.get("carrier_ref")}
        carrier_ids = {c.get("carrier_id", c.get("carrier_ref")) for c in carriers}
        counts = {"carrier_without_trigger": sum(cid not in by_carrier for cid in carrier_ids),
                  "trigger_without_record_context": sum(not t.get("trigger_context", {}).get("record_identity") for t in triggers),
                  "carrier_not_reachable_from_page": sum(t.get("carrier_ref") not in carrier_ids for t in triggers if t.get("carrier_ref")),
                  "carrier_action_scope_mismatch": sum(t.get("ui_scope") not in {"ROW_SCOPED", "ROW_STATE_ACTION"} for t in triggers if t.get("carrier_ref"))}
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


class ReadOnlyPageExperienceIntegrityGate:
    gate_id = "MG-READ-ONLY-PAGE-EXPERIENCE-INTEGRITY"

    def evaluate(self, pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        readonly = [p for p in pages if p.get("editable_scope") == "NONE"]
        counts = {"read_only_page_with_editable_form": sum(bool(p.get("editable_form")) for p in readonly),
                  "discovery_page_with_edit_form": sum(p.get("experience_archetype") in {"SEARCH_AND_DISCOVERY", "CONTENT_DISCOVERY"} and bool(p.get("editable_form")) for p in pages),
                  "unauthorized_editable_field": sum(int(p.get("unauthorized_editable_fields", 0)) for p in pages)}
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


class ProductHelpTextAuthorityGate:
    gate_id = "MG-PRODUCT-HELP-TEXT-AUTHORITY"

    def evaluate(self, help_texts: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        counts = {"generic_help_without_authority": sum(not h.get("product_or_page_authority_ref") for h in help_texts),
                  "generator_help_visible": sum(bool(h.get("generator_authored")) and bool(h.get("visible")) for h in help_texts)}
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


class FullPrototypePageExperienceIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-PAGE-EXPERIENCE-INTEGRITY"

    def evaluate(self, registry_pages: Sequence[Mapping[str, Any]], runtime: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        actual = {p.get("page_id"): p for p in runtime}
        counts = {"page_without_experience": 0, "wrong_page_archetype": 0, "page_experience_not_consumed": 0,
                  "wrong_renderer": 0, "role_projection_mismatch": 0, "editable_scope_violation": 0,
                  "generic_standard_fallback": 0}
        for page in registry_pages:
            current = actual.get(page.get("page_id"), {})
            counts["page_without_experience"] += int(not page.get("page_experience_ref"))
            counts["wrong_page_archetype"] += int(bool(current) and current.get("experience_archetype") != page.get("experience_archetype"))
            counts["page_experience_not_consumed"] += int(not current.get("data_aipe_page_experience"))
            counts["wrong_renderer"] += int(current.get("renderer_selection_ref") != page.get("renderer_selection_ref"))
            counts["role_projection_mismatch"] += int(bool(current.get("role_projection_mismatch")))
            counts["editable_scope_violation"] += int(bool(current.get("editable_scope_violation")))
            counts["generic_standard_fallback"] += int(current.get("actual_renderer") in {"ContractPage", "StandardRenderer"})
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


class FullPrototypeListExperienceIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-LIST-EXPERIENCE-INTEGRITY"

    def evaluate(self, runtime_lists: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        counts = {"list_projection_mismatch": sum(bool(v.get("list_projection_mismatch")) for v in runtime_lists),
                  "operation_column_missing": sum(bool(v.get("operation_column_missing")) for v in runtime_lists),
                  "wrong_toolbar_action": sum(int(v.get("wrong_toolbar_actions", 0)) for v in runtime_lists),
                  "query_action_duplicate": sum(int(v.get("duplicate_query_actions", 0)) for v in runtime_lists),
                  "row_action_missing": sum(bool(v.get("row_action_missing")) for v in runtime_lists),
                  "carrier_trigger_missing": sum(bool(v.get("carrier_trigger_missing")) for v in runtime_lists),
                  "generic_first_n_projection": sum(bool(v.get("generic_first_n_projection")) for v in runtime_lists)}
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS", "counts": counts}


def build_page_experience_registry(pages: Sequence[Mapping[str, Any]], experiences: Mapping[str, Mapping[str, Any]],
                                   renderer_selections: Mapping[str, Mapping[str, Any]],
                                   action_placements: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    placements: Dict[str, list[str]] = {}
    for item in action_placements:
        placements.setdefault(str(item.get("page_ref")), []).append(str(item.get("action_ref")))
    result = []
    for page in pages:
        page_id = str(page.get("page_id"))
        experience = experiences.get(page_id)
        selection = renderer_selections.get(page_id)
        if not experience:
            raise ValueError("PAGE_EXPERIENCE_MISSING:" + page_id)
        if not selection:
            raise ValueError("PAGE_RENDERER_SELECTION_MISSING:" + page_id)
        result.append({"page_id": page_id, "page_experience_ref": f"page-experience:{page_id}",
                       "primary_user_task": copy.deepcopy(experience["primary_user_task"]),
                       "experience_archetype": experience["experience_archetype"],
                       "query_projection_ref": experience.get("query_projection_ref"), "result_projection_ref": experience.get("result_projection_ref"),
                       "list_experience_ref": experience.get("list_experience_ref"), "action_placement_refs": placements.get(page_id, []),
                       "renderer_selection_ref": f"renderer-selection:{page_id}", "renderer_component_module": selection.get("component_module"),
                       "actual_route_binding": page.get("route_ref"), "role_variants": copy.deepcopy(experience.get("role_variants", [])),
                       "row_action_carrier_bindings": copy.deepcopy(experience.get("carrier_bindings", []))})
    return {"schema_version": "AIPE_FULL_PROTOTYPE_PAGE_REGISTRY_V5", "pages": result}
