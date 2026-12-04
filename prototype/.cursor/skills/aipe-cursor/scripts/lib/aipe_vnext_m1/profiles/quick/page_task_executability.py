from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, Mapping, Sequence

from .field_authority import MUTATING_WRITE_MODES


EXECUTABLE_CAPABILITIES = {
    "READ", "QUERY", "SEARCH", "BROWSE", "VIEW_DETAIL", "TRACK_STATUS",
    "CREATE_RECORD", "EDIT_FIELD", "SUBMIT", "RESUBMIT", "REVIEW", "APPROVE",
    "REJECT", "RETURN", "PUBLISH", "UNPUBLISH", "STATE_TRANSITION",
    "RELATIONSHIP_MUTATION", "CONFIGURE", "ASSIGN", "IMPORT", "EXPORT",
    "DELETE", "ARCHIVE", "NAVIGATE", "SYSTEM_TRIGGER",
}
EXECUTION_MODES = {
    "PAGE_FORM", "CARRIER", "INLINE", "ROUTE_HANDOFF", "DIRECT_STATE_TRANSITION",
    "CONFIRMATION", "BATCH_HANDLER", "READ_ONLY_HANDLER", "NAVIGATION", "SYSTEM_TRIGGER",
}
ACTION_EFFECT_TYPES = {
    "READ_ONLY", "FIELD_MUTATION", "STATE_TRANSITION", "RELATIONSHIP_MUTATION",
    "CREATE_RECORD", "DELETE_OR_ARCHIVE", "REVIEW_DECISION", "CONFIGURATION",
    "ASSIGNMENT", "NAVIGATION", "IMPORT_DATA", "EXPORT_DATA", "SYSTEM_EFFECT",
}
MUTATION_EFFECT_TYPES = ACTION_EFFECT_TYPES - {"READ_ONLY", "NAVIGATION", "EXPORT_DATA"}
MUTATION_CAPABILITIES = {
    "CREATE_RECORD", "EDIT_FIELD", "SUBMIT", "RESUBMIT", "REVIEW", "APPROVE", "REJECT",
    "RETURN", "PUBLISH", "UNPUBLISH", "STATE_TRANSITION", "RELATIONSHIP_MUTATION",
    "CONFIGURE", "ASSIGN", "IMPORT", "DELETE", "ARCHIVE", "SYSTEM_TRIGGER",
}
READ_ONLY_CAPABILITIES = {"READ", "QUERY", "SEARCH", "BROWSE", "VIEW_DETAIL", "TRACK_STATUS", "EXPORT", "NAVIGATE"}
REVIEW_CAPABILITIES = {"REVIEW", "APPROVE", "REJECT", "RETURN"}

TASK_CAPABILITY_COMPATIBILITY = {
    "DISCOVER": {"READ", "QUERY", "SEARCH", "BROWSE", "VIEW_DETAIL"},
    "SEARCH": {"READ", "QUERY", "SEARCH", "VIEW_DETAIL"},
    "BROWSE": {"READ", "QUERY", "BROWSE", "VIEW_DETAIL"},
    "VIEW_DETAIL": {"READ", "VIEW_DETAIL"},
    "TRACK_STATUS": {"READ", "TRACK_STATUS"},
    "SUBMIT_APPLICATION": {"CREATE_RECORD", "EDIT_FIELD", "SUBMIT", "RESUBMIT"},
    "EDIT": {"EDIT_FIELD", "RELATIONSHIP_MUTATION"},
    "MANAGE": MUTATION_CAPABILITIES,
    "REVIEW": REVIEW_CAPABILITIES | {"STATE_TRANSITION"},
    "APPROVE": {"APPROVE", "STATE_TRANSITION"},
    "REJECT": {"REJECT", "STATE_TRANSITION"},
    "PROCESS": REVIEW_CAPABILITIES | {"STATE_TRANSITION"},
    "CONFIGURE": {"CONFIGURE", "EDIT_FIELD", "RELATIONSHIP_MUTATION", "STATE_TRANSITION"},
    "QUERY_DATA": {"QUERY", "READ", "SEARCH"},
    "AUDIT": {"READ", "QUERY", "VIEW_DETAIL"},
    "MAINTAIN_MASTER_DATA": MUTATION_CAPABILITIES,
    "ACCESS_SERVICE": {"NAVIGATE", "VIEW_DETAIL"},
}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def _refs(value: Mapping[str, Any], key: str) -> set[str]:
    return {str(item) for item in value.get(key, ()) if item}


def _effect_types(path: Mapping[str, Any]) -> set[str]:
    value = path.get("effect_type", path.get("effect_types", ()))
    if isinstance(value, str):
        return {value}
    return {str(item) for item in value or ()}


def _task_types(page: Mapping[str, Any]) -> set[str]:
    task = page.get("primary_user_task", page.get("primary_task", {}))
    result = set(task.get("task_types", ()))
    if task.get("primary_task_type"):
        result.add(str(task["primary_task_type"]))
    return result


def validate_action_execution_path(path: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    for key in ("application_ref", "page_ref", "action_ref", "ui_scope", "trigger_context", "execution_mode"):
        if not path.get(key):
            findings.append(_finding("ACTION_EXECUTION_PATH_INCOMPLETE", field=key))
    if path.get("execution_mode") not in EXECUTION_MODES:
        findings.append(_finding("ACTION_EXECUTION_MODE_INVALID"))
    effects = _effect_types(path)
    if not effects or not effects <= ACTION_EFFECT_TYPES:
        findings.append(_finding("ACTION_EFFECT_TYPE_INVALID"))
    trigger = path.get("trigger_context", {})
    if path.get("ui_scope") in {"ROW_SCOPED", "ROW_STATE_ACTION"}:
        for key in ("record_identity", "object_instance", "action_ref", "role", "data_scope", "application_ref", "page_ref"):
            if not trigger.get(key):
                findings.append(_finding("EXECUTION_PATH_WITHOUT_TRIGGER", field=key))
    mode = path.get("execution_mode")
    if mode == "CARRIER" and not path.get("carrier_ref"):
        findings.append(_finding("EXECUTION_PATH_UNKNOWN_CARRIER"))
    if mode in {"ROUTE_HANDOFF", "NAVIGATION"} and not (path.get("target_route_ref") or path.get("target_route")):
        findings.append(_finding("EXECUTION_PATH_UNKNOWN_ROUTE"))
    if effects & MUTATION_EFFECT_TYPES:
        result_fields = (path.get("result_state"), path.get("result_route"), path.get("refresh_target"), path.get("close_behavior"))
        if not any(result_fields):
            findings.append(_finding("EXECUTION_PATH_WITHOUT_RESULT"))
    return findings


def _authority_index(authorities: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    result: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in authorities:
        result[str(row.get("action_ref"))].append(row)
    return result


def validate_action_effect_authority(
    path: Mapping[str, Any], effect_authorities: Sequence[Mapping[str, Any]],
    field_write_authorities: Sequence[Mapping[str, Any]] = (),
) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    action_ref = str(path.get("action_ref"))
    rows = _authority_index(effect_authorities).get(action_ref, [])
    effects = _effect_types(path)
    if not rows and effects & MUTATION_EFFECT_TYPES:
        return [_finding("ACTION_EFFECT_WITHOUT_AUTHORITY", action_ref=action_ref)]
    write_refs = {str(row.get("authority_ref") or row.get("write_authority_ref")) for row in field_write_authorities
                  if row.get("write_mode") in MUTATING_WRITE_MODES}
    write_fields = {str(row.get("field_ref")) for row in field_write_authorities
                    if row.get("write_mode") in MUTATING_WRITE_MODES}
    for effect in effects:
        matching = [row for row in rows if effect in _effect_types(row)]
        if effect in {"READ_ONLY", "NAVIGATION", "EXPORT_DATA"}:
            continue
        if not matching:
            findings.append(_finding("ACTION_EFFECT_WITHOUT_AUTHORITY", action_ref=action_ref, effect_type=effect))
            continue
        if effect == "FIELD_MUTATION":
            affected = _refs(path, "affected_field_refs")
            refs = {ref for row in matching for ref in row.get("field_write_authority_refs", ())}
            if not affected or not refs or (write_refs and not refs <= write_refs) or not affected <= write_fields:
                findings.append(_finding("ACTION_FIELD_MUTATION_WITHOUT_WRITE_AUTHORITY", action_ref=action_ref,
                                         affected_field_refs=sorted(affected)))
        elif effect in {"STATE_TRANSITION", "REVIEW_DECISION", "DELETE_OR_ARCHIVE"}:
            refs = {ref for row in matching for ref in row.get("state_transition_authority_refs", ())}
            if not refs:
                code = "STATE_TRANSITION_WITHOUT_AUTHORITY" if effect != "REVIEW_DECISION" else "REVIEW_ACTION_WITHOUT_STATE_EFFECT"
                findings.append(_finding(code, action_ref=action_ref))
        elif effect in {"RELATIONSHIP_MUTATION", "ASSIGNMENT"}:
            refs = {ref for row in matching for ref in row.get("relationship_authority_refs", ())}
            if not refs:
                findings.append(_finding("RELATIONSHIP_MUTATION_WITHOUT_AUTHORITY", action_ref=action_ref))
        elif effect == "CONFIGURATION":
            refs = {ref for row in matching for key in ("field_write_authority_refs", "state_transition_authority_refs", "relationship_authority_refs") for ref in row.get(key, ())}
            handoff = path.get("execution_mode") == "ROUTE_HANDOFF" and bool(path.get("target_route_ref") or path.get("target_route"))
            if not refs and not handoff:
                findings.append(_finding("CONFIGURATION_ACTION_WITHOUT_EXECUTION_PATH", action_ref=action_ref))
        elif effect == "CREATE_RECORD":
            if not any(row.get("create_authority_refs") for row in matching):
                findings.append(_finding("CREATE_WITHOUT_AUTHORITY", action_ref=action_ref))
    return findings


def available_capabilities(paths: Sequence[Mapping[str, Any]], executable_action_refs: Iterable[str] | None = None) -> set[str]:
    allowed = set(executable_action_refs) if executable_action_refs is not None else None
    result: set[str] = set()
    for path in paths:
        if allowed is not None and str(path.get("action_ref")) not in allowed:
            continue
        result.update(str(item) for item in path.get("capabilities", ()) if item in EXECUTABLE_CAPABILITIES)
    return result


class ActionExecutionPathIntegrityGate:
    gate_ref = "MG-ACTION-EXECUTION-PATH-INTEGRITY"

    def evaluate(self, actions: Sequence[Mapping[str, Any]], paths: Sequence[Mapping[str, Any]], *,
                 known_carrier_refs: Iterable[str] = (), known_route_refs: Iterable[str] = ()) -> Dict[str, Any]:
        findings = [dict(item, action_ref=path.get("action_ref"), page_ref=path.get("page_ref"))
                    for path in paths for item in validate_action_execution_path(path)]
        by_action = {str(path.get("action_ref")) for path in paths}
        for action in actions:
            if action.get("ui_scope") not in {"SYSTEM_ONLY", "NO_DIRECT_UI"} and str(action.get("action_ref")) not in by_action:
                findings.append(_finding("HUMAN_ACTION_WITHOUT_EXECUTION_PATH", action_ref=action.get("action_ref"), page_ref=action.get("page_ref")))
        carriers, routes = set(known_carrier_refs), set(known_route_refs)
        for path in paths:
            if carriers and path.get("carrier_ref") and path.get("carrier_ref") not in carriers:
                findings.append(_finding("EXECUTION_PATH_UNKNOWN_CARRIER", action_ref=path.get("action_ref"), carrier_ref=path.get("carrier_ref")))
            target = path.get("target_route_ref") or path.get("target_route")
            if routes and target and target not in routes:
                findings.append(_finding("EXECUTION_PATH_UNKNOWN_ROUTE", action_ref=path.get("action_ref"), target_route_ref=target))
        codes = Counter(item["code"] for item in findings)
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"human_actions_total": len(actions), "execution_paths_total": len(paths),
                            "human_action_without_execution_path": codes["HUMAN_ACTION_WITHOUT_EXECUTION_PATH"],
                            "execution_path_without_trigger": codes["EXECUTION_PATH_WITHOUT_TRIGGER"],
                            "execution_path_without_result": codes["EXECUTION_PATH_WITHOUT_RESULT"],
                            "execution_path_unknown_carrier": codes["EXECUTION_PATH_UNKNOWN_CARRIER"],
                            "execution_path_unknown_route": codes["EXECUTION_PATH_UNKNOWN_ROUTE"]}, "findings": findings}


class ActionEffectAuthorityIntegrityGate:
    gate_ref = "MG-ACTION-EFFECT-AUTHORITY-INTEGRITY"

    def evaluate(self, paths: Sequence[Mapping[str, Any]], effect_authorities: Sequence[Mapping[str, Any]],
                 field_write_authorities: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
        findings = [dict(item, page_ref=path.get("page_ref")) for path in paths
                    for item in validate_action_effect_authority(path, effect_authorities, field_write_authorities)]
        codes = Counter(item["code"] for item in findings)
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"field_mutation_without_write_authority": codes["ACTION_FIELD_MUTATION_WITHOUT_WRITE_AUTHORITY"],
                            "state_transition_without_authority": codes["STATE_TRANSITION_WITHOUT_AUTHORITY"],
                            "relationship_mutation_without_authority": codes["RELATIONSHIP_MUTATION_WITHOUT_AUTHORITY"],
                            "configuration_without_authority": codes["CONFIGURATION_ACTION_WITHOUT_EXECUTION_PATH"],
                            "create_without_authority": codes["CREATE_WITHOUT_AUTHORITY"]}, "findings": findings}


class PageTaskExecutabilityIntegrityGate:
    gate_ref = "MG-PAGE-TASK-EXECUTABILITY-INTEGRITY"

    def evaluate(self, pages: Sequence[Mapping[str, Any]], paths: Sequence[Mapping[str, Any]],
                 executable_action_refs: Iterable[str] | None = None) -> Dict[str, Any]:
        path_by_page: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
        for path in paths:
            path_by_page[(str(path.get("application_ref")), str(path.get("page_ref")))].append(path)
        findings: list[Dict[str, Any]] = []
        executable = set(executable_action_refs) if executable_action_refs is not None else None
        for page in pages:
            key = (str(page.get("application_ref")), str(page.get("page_ref")))
            capabilities = available_capabilities(path_by_page[key], executable)
            for task_type in sorted(_task_types(page)):
                required = TASK_CAPABILITY_COMPATIBILITY.get(task_type)
                if required is None:
                    findings.append(_finding("HUMAN_DECISION_REQUIRED", application_ref=key[0], page_ref=key[1], task_type=task_type))
                elif not capabilities & required:
                    code = {
                        "EDIT": "TASK_EDIT_WITHOUT_EXECUTION_PATH", "MANAGE": "TASK_MAINTENANCE_WITHOUT_MUTATION_CAPABILITY",
                        "MAINTAIN_MASTER_DATA": "PAGE_TASK_NOT_EXECUTABLE", "REVIEW": "TASK_REVIEW_WITHOUT_REVIEW_PATH",
                        "APPROVE": "TASK_REVIEW_WITHOUT_REVIEW_PATH", "REJECT": "TASK_REVIEW_WITHOUT_REVIEW_PATH",
                        "PROCESS": "TASK_REVIEW_WITHOUT_REVIEW_PATH", "CONFIGURE": "TASK_CONFIGURE_WITHOUT_EXECUTION_PATH",
                        "SUBMIT_APPLICATION": "TASK_SUBMIT_WITHOUT_EXECUTION_PATH",
                    }.get(task_type, "PAGE_TASK_NOT_EXECUTABLE")
                    findings.append(_finding(code, application_ref=key[0], page_ref=key[1], task_type=task_type,
                                             available_capabilities=sorted(capabilities)))
        codes = Counter(item["code"] for item in findings)
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"pages_total": len(pages), "page_task_not_executable": len({(i.get("application_ref"), i.get("page_ref")) for i in findings}),
                            "task_maintenance_without_mutation_capability": codes["TASK_MAINTENANCE_WITHOUT_MUTATION_CAPABILITY"] + codes["PAGE_TASK_NOT_EXECUTABLE"],
                            "task_edit_without_execution_path": codes["TASK_EDIT_WITHOUT_EXECUTION_PATH"],
                            "task_review_without_review_path": codes["TASK_REVIEW_WITHOUT_REVIEW_PATH"],
                            "task_configure_without_execution_path": codes["TASK_CONFIGURE_WITHOUT_EXECUTION_PATH"],
                            "task_submit_without_execution_path": codes["TASK_SUBMIT_WITHOUT_EXECUTION_PATH"]}, "findings": findings}


class FieldWriteAuthorityReachabilityGate:
    gate_ref = "MG-FIELD-WRITE-AUTHORITY-REACHABILITY"

    def evaluate(self, write_authorities: Sequence[Mapping[str, Any]], paths: Sequence[Mapping[str, Any]],
                 form_pages: Iterable[tuple[str, str]] = ()) -> Dict[str, Any]:
        path_fields = {(str(path.get("application_ref")), str(path.get("page_ref")), field)
                       for path in paths for field in _refs(path, "affected_field_refs") if "FIELD_MUTATION" in _effect_types(path)}
        findings: list[Dict[str, Any]] = []
        for row in write_authorities:
            if row.get("write_mode") not in MUTATING_WRITE_MODES:
                continue
            page_refs = row.get("page_refs", ())
            if page_refs and not any((str(row.get("application_ref")), str(page_ref), str(row.get("field_ref"))) in path_fields for page_ref in page_refs):
                findings.append(_finding("FIELD_WRITE_AUTHORITY_WITHOUT_EXECUTION_PATH", field_ref=row.get("field_ref"),
                                         application_ref=row.get("application_ref"), page_refs=list(page_refs)))
        page_actions = {(str(p.get("application_ref")), str(p.get("page_ref"))) for p in paths
                        if set(p.get("capabilities", ())) & {"SUBMIT", "RESUBMIT", "EDIT_FIELD", "CREATE_RECORD"}}
        for key in form_pages:
            if tuple(map(str, key)) not in page_actions:
                findings.append(_finding("EDITABLE_FORM_WITHOUT_SUBMIT_OR_SAVE_PATH", application_ref=key[0], page_ref=key[1]))
        codes = Counter(item["code"] for item in findings)
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"write_authority_without_page_or_carrier_path": codes["FIELD_WRITE_AUTHORITY_WITHOUT_EXECUTION_PATH"],
                            "editable_form_without_submit_or_save_path": codes["EDITABLE_FORM_WITHOUT_SUBMIT_OR_SAVE_PATH"],
                            "carrier_editable_field_without_trigger_path": codes["CARRIER_EDITABLE_FIELD_WITHOUT_TRIGGER_PATH"]}, "findings": findings}


class ReviewTaskExecutabilityIntegrityGate:
    gate_ref = "MG-REVIEW-TASK-EXECUTABILITY-INTEGRITY"

    def evaluate(self, pages: Sequence[Mapping[str, Any]], paths: Sequence[Mapping[str, Any]],
                 required_comment_fields: Mapping[str, Sequence[str]] | None = None,
                 field_write_authorities: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
        required_comment_fields = required_comment_fields or {}
        writes = {str(row.get("field_ref")) for row in field_write_authorities if row.get("write_mode") in MUTATING_WRITE_MODES}
        by_page = defaultdict(list)
        for path in paths:
            by_page[(str(path.get("application_ref")), str(path.get("page_ref")))].append(path)
        findings = []
        for page in pages:
            if not _task_types(page) & {"REVIEW", "APPROVE", "REJECT", "PROCESS"}:
                continue
            key = (str(page.get("application_ref")), str(page.get("page_ref")))
            candidates = [p for p in by_page[key] if set(p.get("capabilities", ())) & REVIEW_CAPABILITIES]
            if not candidates:
                findings.append(_finding("REVIEW_TASK_WITHOUT_DECISION_ACTION", application_ref=key[0], page_ref=key[1]))
                continue
            for path in candidates:
                if not _effect_types(path) & {"REVIEW_DECISION", "STATE_TRANSITION"}:
                    findings.append(_finding("REVIEW_ACTION_WITHOUT_STATE_EFFECT", action_ref=path.get("action_ref"), page_ref=key[1]))
                if path.get("ui_scope") in {"ROW_SCOPED", "ROW_STATE_ACTION"} and not path.get("trigger_context", {}).get("record_identity"):
                    findings.append(_finding("REVIEW_ACTION_WITHOUT_RECORD_CONTEXT", action_ref=path.get("action_ref"), page_ref=key[1]))
            for field_ref in required_comment_fields.get(key[1], ()):
                if field_ref not in writes:
                    findings.append(_finding("REVIEW_REQUIRED_COMMENT_WITHOUT_WRITE_AUTHORITY", page_ref=key[1], field_ref=field_ref))
        codes = Counter(item["code"] for item in findings)
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"review_task_without_decision_action": codes["REVIEW_TASK_WITHOUT_DECISION_ACTION"],
                            "review_action_without_state_effect": codes["REVIEW_ACTION_WITHOUT_STATE_EFFECT"],
                            "review_action_without_record_context": codes["REVIEW_ACTION_WITHOUT_RECORD_CONTEXT"],
                            "review_required_comment_without_write_authority": codes["REVIEW_REQUIRED_COMMENT_WITHOUT_WRITE_AUTHORITY"]}, "findings": findings}


class PageMutabilityExecutabilityIntegrityGate:
    gate_ref = "MG-PAGE-MUTABILITY-EXECUTABILITY-INTEGRITY"

    def evaluate(self, pages: Sequence[Mapping[str, Any]], paths: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        by_page = defaultdict(list)
        for path in paths:
            by_page[(str(path.get("application_ref")), str(path.get("page_ref")))].append(path)
        findings = []
        for page in pages:
            key = (str(page.get("application_ref")), str(page.get("page_ref")))
            scope = page.get("mutability_scope", page.get("editable_scope", "NONE"))
            values = by_page[key]
            mutating = [p for p in values if _effect_types(p) & MUTATION_EFFECT_TYPES]
            if scope == "FORM_ONLY" and not any(p.get("execution_mode") == "PAGE_FORM" and "FIELD_MUTATION" in _effect_types(p) for p in mutating):
                findings.append(_finding("FORM_ONLY_WITHOUT_FORM_MUTATION", application_ref=key[0], page_ref=key[1]))
            elif scope == "CARRIER_ONLY" and not any(p.get("execution_mode") == "CARRIER" for p in mutating):
                findings.append(_finding("CARRIER_ONLY_WITHOUT_CARRIER_MUTATION", application_ref=key[0], page_ref=key[1]))
            elif scope == "NONE" and mutating:
                findings.append(_finding("NONE_WITH_MUTATION_ACTION", application_ref=key[0], page_ref=key[1]))
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"page_mutability_execution_conflict": len(findings)}, "findings": findings}


class CrossApplicationActionCarrierIntegrityGate:
    gate_ref = "MG-CROSS-APPLICATION-ACTION-CARRIER-INTEGRITY"

    def evaluate(self, paths: Sequence[Mapping[str, Any]], carriers: Sequence[Mapping[str, Any]],
                 handoff_authorities: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
        carrier_apps = {str(row.get("carrier_id") or row.get("carrier_ref")): str(row.get("application_ref")) for row in carriers}
        allowed = {(str(row.get("source_application_ref")), str(row.get("target_application_ref")), str(row.get("action_ref"))) for row in handoff_authorities}
        findings = []
        for path in paths:
            carrier_ref = path.get("carrier_ref")
            if not carrier_ref or str(carrier_ref) not in carrier_apps:
                continue
            source, target, action = str(path.get("application_ref")), carrier_apps[str(carrier_ref)], str(path.get("action_ref"))
            if source != target and (source, target, action) not in allowed:
                findings.append(_finding("CROSS_APPLICATION_CARRIER_BINDING_WITHOUT_AUTHORITY", action_ref=action,
                                         source_application_ref=source, target_application_ref=target, carrier_ref=carrier_ref))
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"cross_application_carrier_binding_without_authority": len(findings),
                            "cross_application_action_trigger": len(findings), "wrong_application_execution_path": len(findings)}, "findings": findings}


class HGQ2TaskActionExecutabilityIntegrityGate:
    gate_ref = "MG-HG-Q2-TASK-ACTION-EXECUTABILITY-INTEGRITY"
    required_gates = {
        "MG-PAGE-TASK-EXECUTABILITY-INTEGRITY", "MG-ACTION-EXECUTION-PATH-INTEGRITY",
        "MG-ACTION-EFFECT-AUTHORITY-INTEGRITY", "MG-FIELD-WRITE-AUTHORITY-REACHABILITY",
        "MG-REVIEW-TASK-EXECUTABILITY-INTEGRITY", "MG-PAGE-MUTABILITY-EXECUTABILITY-INTEGRITY",
        "MG-CROSS-APPLICATION-ACTION-CARRIER-INTEGRITY",
    }

    def evaluate(self, results: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        by_ref = {str(row.get("gate_ref") or row.get("gate_id")): row for row in results}
        missing = sorted(self.required_gates - set(by_ref))
        failed = sorted(ref for ref in self.required_gates if ref in by_ref and by_ref[ref].get("status") != "PASS")
        findings = [_finding("EXECUTABILITY_GATE_MISSING", gate_ref=ref) for ref in missing]
        findings.extend(_finding("EXECUTABILITY_GATE_NOT_PASS", gate_ref=ref) for ref in failed)
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS",
                "metrics": {"required_gates": len(self.required_gates), "missing_gates": len(missing), "failed_gates": len(failed)},
                "findings": findings}
