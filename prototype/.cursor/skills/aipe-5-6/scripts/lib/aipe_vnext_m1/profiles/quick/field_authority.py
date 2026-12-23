from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, Mapping, Sequence


SOURCE_TYPES = {
    "LOCAL_BUSINESS_RECORD", "UPSTREAM_MASTER_DATA", "EXTERNAL_SYSTEM", "DERIVED",
    "AGGREGATED", "SYSTEM_GENERATED", "HUMAN_INPUT",
}
PRODUCTION_MODES = {
    "USER_ENTERED", "OPERATOR_ENTERED", "UPSTREAM_SYNC", "SYSTEM_GENERATED",
    "DERIVED", "AGGREGATED", "EXTERNAL_CALLBACK",
}
SYNCHRONIZATION_MODES = {
    "NONE", "PULL", "PUSH", "PERIODIC_SYNC", "EVENT_SYNC", "READ_THROUGH", "MIRROR_ONLY",
}
RESPONSIBILITY_TYPES = {
    "UPSTREAM_OWNED", "END_USER_OWNED", "EXTERNAL_USER_OWNED", "OPERATOR_OWNED",
    "SYSTEM_OWNED", "DERIVED", "SHARED_WITH_EXPLICIT_AUTHORITY",
}
WRITE_MODES = {
    "NONE", "CREATE_ONLY", "EDIT", "EDIT_BEFORE_SUBMIT", "EDIT_WHEN_RETURNED",
    "REVIEW_COMMENT_ONLY", "ADMIN_MAINTENANCE", "INLINE_EDIT",
}
USAGE_ROLES = {
    "QUERY", "FILTER", "SORT", "LIST", "CARD", "SUMMARY", "STATUS", "DETAIL", "FORM",
    "CONTEXT", "EVIDENCE", "RESULT", "HIDDEN_CONTEXT",
}
ACCESS_MODES = {"READ_ONLY", "EDITABLE", "DERIVED", "SYSTEM_CONTROLLED", "CONDITIONAL_EDIT", "HIDDEN"}
CONSISTENCY_RULE_TYPES = {
    "SINGLE_SOURCE_OF_TRUTH", "MIRRORED_READ_ONLY", "DERIVED_FROM", "MUST_MATCH",
    "STATE_DEPENDENT", "CROSS_OBJECT_REFERENCE",
}
READONLY_SOURCE_TYPES = {"UPSTREAM_MASTER_DATA", "DERIVED", "AGGREGATED", "SYSTEM_GENERATED"}
EDITABLE_ACCESS_MODES = {"EDITABLE", "CONDITIONAL_EDIT"}
MUTATING_WRITE_MODES = WRITE_MODES - {"NONE"}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def authority_set_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def canonical_field_refs(field_model: Mapping[str, Any]) -> set[str]:
    return {
        str(field["field_id"])
        for obj in field_model.get("objects", ())
        for field in obj.get("fields", ())
        if field.get("field_id")
    }


def expand_authority_groups(groups: Sequence[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Expand shared rules without hiding per-field exceptions or provenance."""
    expanded: Dict[str, Dict[str, Any]] = {}
    for group in groups:
        shared = copy.deepcopy(dict(group.get("shared_authority", {})))
        exceptions = {item["field_ref"]: item for item in group.get("exceptions", ())}
        for field_ref in group.get("field_refs", ()):
            value = copy.deepcopy(shared)
            value.update(copy.deepcopy(dict(exceptions.get(field_ref, {}).get("override", {}))))
            value.update({"field_ref": field_ref, "authority_group_ref": group.get("group_ref")})
            expanded[field_ref] = value
    return expanded


class FieldSourceAuthorityCompletenessGate:
    gate_ref = "MG-FIELD-SOURCE-AUTHORITY-COMPLETENESS"

    def evaluate(self, field_model: Mapping[str, Any], authorities: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        fields = canonical_field_refs(field_model)
        rows = {str(row.get("field_ref")): row for row in authorities if row.get("field_ref")}
        findings: list[Dict[str, Any]] = []
        for field_ref in sorted(fields - set(rows)):
            findings.append(_finding("FIELD_SOURCE_AUTHORITY_MISSING", field_ref=field_ref))
        for field_ref, row in rows.items():
            if field_ref not in fields:
                findings.append(_finding("SOURCE_AUTHORITY_UNKNOWN_FIELD", field_ref=field_ref))
            if row.get("source_type") not in SOURCE_TYPES:
                findings.append(_finding("FIELD_SOURCE_TYPE_INVALID", field_ref=field_ref))
            if row.get("production_mode") not in PRODUCTION_MODES:
                findings.append(_finding("FIELD_PRODUCTION_MODE_INVALID", field_ref=field_ref))
            if row.get("synchronization_mode") not in SYNCHRONIZATION_MODES:
                findings.append(_finding("FIELD_SYNCHRONIZATION_MODE_INVALID", field_ref=field_ref))
            if row.get("source_type") == "DERIVED" and not row.get("derivation_rule_ref"):
                findings.append(_finding("DERIVED_FIELD_RULE_MISSING", field_ref=field_ref))
            if not row.get("source_authority"):
                findings.append(_finding("FIELD_SOURCE_PROVENANCE_MISSING", field_ref=field_ref))
        return self._result(findings, len(fields), len(fields & set(rows)))

    def _result(self, findings: Sequence[Mapping[str, Any]], total: int, resolved: int) -> Dict[str, Any]:
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL",
                "metrics": {"canonical_fields_total": total, "source_authority_resolved": resolved,
                            "source_authority_missing": total - resolved}, "findings": list(findings)}


class FieldMaintenanceResponsibilityIntegrityGate:
    gate_ref = "MG-FIELD-MAINTENANCE-RESPONSIBILITY-INTEGRITY"

    def evaluate(self, field_model: Mapping[str, Any], responsibilities: Sequence[Mapping[str, Any]],
                 sources: Sequence[Mapping[str, Any]], topology: Mapping[str, Any], role_refs: Iterable[str] = ()) -> Dict[str, Any]:
        fields, source_by_field = canonical_field_refs(field_model), {row.get("field_ref"): row for row in sources}
        app_refs = {row.get("application_ref") for row in topology.get("applications", ())}
        known_roles = set(role_refs)
        rows = {row.get("field_ref"): row for row in responsibilities if row.get("field_ref")}
        findings: list[Dict[str, Any]] = []
        for field_ref in sorted(fields - set(rows)):
            findings.append(_finding("FIELD_MAINTENANCE_OWNER_MISSING", field_ref=field_ref))
        for field_ref, row in rows.items():
            source = source_by_field.get(field_ref)
            if source is None:
                findings.append(_finding("RESPONSIBILITY_WITHOUT_SOURCE", field_ref=field_ref))
            if row.get("responsibility_type") not in RESPONSIBILITY_TYPES:
                findings.append(_finding("RESPONSIBILITY_TYPE_INVALID", field_ref=field_ref))
            for app_ref in row.get("maintenance_application_refs", ()):
                if app_ref not in app_refs:
                    findings.append(_finding("MAINTENANCE_APPLICATION_UNKNOWN", field_ref=field_ref, application_ref=app_ref))
            for role_ref in row.get("maintenance_role_refs", ()):
                if known_roles and role_ref not in known_roles:
                    findings.append(_finding("MAINTENANCE_ROLE_UNKNOWN", field_ref=field_ref, role_ref=role_ref))
            if source and source.get("source_type") in {"UPSTREAM_MASTER_DATA", "EXTERNAL_SYSTEM"}:
                if row.get("responsibility_type") != "UPSTREAM_OWNED" or row.get("maintenance_application_refs"):
                    findings.append(_finding("UPSTREAM_OWNED_WITH_LOCAL_OWNER_CONFLICT", field_ref=field_ref))
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL",
                "metrics": {"canonical_fields_total": len(fields), "maintenance_responsibility_resolved": len(fields & set(rows)),
                            "maintenance_responsibility_missing": len(fields - set(rows))}, "findings": findings}


def _rules_overlap(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    def overlap(key: str) -> bool:
        a, b = set(left.get(key, ())), set(right.get(key, ()))
        return not a or not b or bool(a & b)
    return overlap("role_refs") and overlap("applicable_states") and overlap("page_refs")


class FieldWriteAuthorityIntegrityGate:
    gate_ref = "MG-FIELD-WRITE-AUTHORITY-INTEGRITY"

    def evaluate(self, authorities: Sequence[Mapping[str, Any]], responsibilities: Sequence[Mapping[str, Any]],
                 sources: Sequence[Mapping[str, Any]], topology: Mapping[str, Any], role_refs: Iterable[str] = ()) -> Dict[str, Any]:
        app_refs = {row.get("application_ref") for row in topology.get("applications", ())}
        known_roles, findings = set(role_refs), []
        responsibility = {row.get("field_ref"): row for row in responsibilities}
        source = {row.get("field_ref"): row for row in sources}
        by_key: Dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
        for row in authorities:
            field_ref, app_ref = row.get("field_ref"), row.get("application_ref")
            by_key[(str(field_ref), str(app_ref))].append(row)
            if app_ref not in app_refs:
                findings.append(_finding("WRITE_AUTHORITY_UNKNOWN_APPLICATION", field_ref=field_ref, application_ref=app_ref))
            if row.get("write_mode") not in WRITE_MODES:
                findings.append(_finding("WRITE_MODE_INVALID", field_ref=field_ref, application_ref=app_ref))
            for role_ref in row.get("role_refs", ()):
                if known_roles and role_ref not in known_roles:
                    findings.append(_finding("WRITE_AUTHORITY_UNKNOWN_ROLE", field_ref=field_ref, role_ref=role_ref))
            if row.get("write_mode") in MUTATING_WRITE_MODES:
                source_type = source.get(field_ref, {}).get("source_type")
                explicit_override = bool(row.get("explicit_override_authority"))
                if source_type in READONLY_SOURCE_TYPES and not explicit_override:
                    code = {"UPSTREAM_MASTER_DATA": "UPSTREAM_MASTER_FIELD_LOCALLY_EDITABLE",
                            "SYSTEM_GENERATED": "SYSTEM_FIELD_LOCALLY_EDITABLE",
                            "DERIVED": "DERIVED_FIELD_LOCALLY_EDITABLE",
                            "AGGREGATED": "DERIVED_FIELD_LOCALLY_EDITABLE"}[source_type]
                    findings.append(_finding(code, field_ref=field_ref, application_ref=app_ref))
                owner_apps = set(responsibility.get(field_ref, {}).get("maintenance_application_refs", ()))
                shared = responsibility.get(field_ref, {}).get("responsibility_type") == "SHARED_WITH_EXPLICIT_AUTHORITY"
                if app_ref not in owner_apps and not shared:
                    findings.append(_finding("WRITE_AUTHORITY_MAINTENANCE_OWNER_CONFLICT", field_ref=field_ref, application_ref=app_ref))
        for key, rows in by_key.items():
            for index, left in enumerate(rows):
                for right in rows[index + 1:]:
                    if _rules_overlap(left, right) and left.get("write_mode") != right.get("write_mode"):
                        findings.append(_finding("WRITE_AUTHORITY_STATE_OR_ROLE_CONFLICT", field_ref=key[0], application_ref=key[1]))
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL", "findings": findings}


class CrossApplicationFieldWriteConflictGate:
    gate_ref = "MG-CROSS-APPLICATION-FIELD-WRITE-CONFLICT"

    def evaluate(self, authorities: Sequence[Mapping[str, Any]], responsibilities: Sequence[Mapping[str, Any]],
                 consistency_rules: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        responsibility = {row.get("field_ref"): row for row in responsibilities}
        consistency = defaultdict(list)
        for row in consistency_rules:
            consistency[row.get("field_ref")].append(row)
        apps_by_field: Dict[str, set[str]] = defaultdict(set)
        for row in authorities:
            if row.get("write_mode") in MUTATING_WRITE_MODES:
                apps_by_field[str(row.get("field_ref"))].add(str(row.get("application_ref")))
        findings = []
        for field_ref, apps in apps_by_field.items():
            if len(apps) < 2:
                continue
            shared = responsibility.get(field_ref, {}).get("responsibility_type") == "SHARED_WITH_EXPLICIT_AUTHORITY"
            conflict_resolution = any(row.get("conflict_resolution") for row in consistency.get(field_ref, ()))
            if not shared or not conflict_resolution:
                findings.append(_finding("CROSS_APPLICATION_FIELD_WRITE_CONFLICT", field_ref=field_ref,
                                         application_refs=sorted(apps)))
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL",
                "metrics": {"same_field_multi_application_write_without_authority": len(findings)}, "findings": findings}


def _write_matches(usage: Mapping[str, Any], rules: Sequence[Mapping[str, Any]]) -> bool:
    roles, states = set(usage.get("role_refs", usage.get("applicable_role_refs", ()))), set(usage.get("state_refs", ()))
    for row in rules:
        if row.get("field_ref") != usage.get("field_ref") or row.get("application_ref") != usage.get("application_ref"):
            continue
        if row.get("write_mode") not in MUTATING_WRITE_MODES:
            continue
        if roles and set(row.get("role_refs", ())) and not roles <= set(row.get("role_refs", ())):
            continue
        if states and set(row.get("applicable_states", ())) and not states <= set(row.get("applicable_states", ())):
            continue
        if row.get("page_refs") and usage.get("page_ref") not in row.get("page_refs", ()):
            continue
        return True
    return False


class PageFieldUsageIntegrityGate:
    gate_ref = "MG-PAGE-FIELD-USAGE-INTEGRITY"

    def evaluate(self, usages: Sequence[Mapping[str, Any]], field_model: Mapping[str, Any],
                 topology: Mapping[str, Any], write_authorities: Sequence[Mapping[str, Any]],
                 visibility_authorities: Sequence[Mapping[str, Any]], projected_bindings: Iterable[tuple[str, str, str]] = ()) -> Dict[str, Any]:
        fields = canonical_field_refs(field_model)
        apps = {row.get("application_ref") for row in topology.get("applications", ()) if row.get("ui_surface")}
        visibility = {row.get("field_ref"): row for row in visibility_authorities}
        findings, seen = [], set()
        for row in usages:
            key = (str(row.get("application_ref")), str(row.get("page_ref")), str(row.get("field_ref")))
            seen.add(key)
            field_ref, app_ref = row.get("field_ref"), row.get("application_ref")
            if field_ref not in fields:
                findings.append(_finding("USAGE_UNKNOWN_FIELD", field_ref=field_ref, page_ref=row.get("page_ref")))
            if app_ref not in apps:
                findings.append(_finding("USAGE_WRONG_APPLICATION", field_ref=field_ref, application_ref=app_ref))
            if not set(row.get("usage_roles", ())) <= USAGE_ROLES or not row.get("usage_roles"):
                findings.append(_finding("PAGE_FIELD_USAGE_ROLE_INVALID", field_ref=field_ref, page_ref=row.get("page_ref")))
            if row.get("access_mode") not in ACCESS_MODES:
                findings.append(_finding("PAGE_FIELD_ACCESS_MODE_INVALID", field_ref=field_ref, page_ref=row.get("page_ref")))
            if not row.get("justification") or not row.get("primary_user_task_ref"):
                findings.append(_finding("PAGE_FIELD_WITHOUT_TASK_JUSTIFICATION", field_ref=field_ref, page_ref=row.get("page_ref")))
            rule = visibility.get(field_ref)
            if rule and app_ref not in rule.get("application_refs", ()):
                findings.append(_finding("FIELD_VISIBILITY_LEAKAGE", field_ref=field_ref, application_ref=app_ref))
            if row.get("access_mode") in EDITABLE_ACCESS_MODES and not _write_matches(row, write_authorities):
                findings.append(_finding("FORM_FIELD_WITHOUT_WRITE_AUTHORITY", field_ref=field_ref, page_ref=row.get("page_ref")))
            if set(row.get("usage_roles", ())) & {"LIST", "CARD"} and row.get("access_mode") in EDITABLE_ACCESS_MODES:
                findings.append(_finding("LIST_FIELD_RENDERED_EDITABLE", field_ref=field_ref, page_ref=row.get("page_ref")))
        for binding in projected_bindings:
            if tuple(map(str, binding)) not in seen:
                findings.append(_finding("PAGE_FIELD_WITHOUT_USAGE", application_ref=binding[0], page_ref=binding[1], field_ref=binding[2]))
        counts = Counter(role for row in usages for role in row.get("usage_roles", ()))
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL",
                "metrics": {"page_field_bindings_total": len(usages), **{f"{role.lower()}_field_bindings": counts[role] for role in USAGE_ROLES}},
                "findings": findings}


TASK_REQUIREMENTS = {
    "SEARCH_AND_DISCOVERY": {"IDENTITY", "SUMMARY", "FILTERABLE_ATTRIBUTE", "DETAIL_ENTRY"},
    "MANAGEMENT_LIST": {"IDENTITY", "STATUS", "OWNER_OR_RELATIONSHIP", "STAGE_OR_TIME", "ROW_ACTION_CONTEXT"},
    "REVIEW_QUEUE": {"IDENTITY", "APPLICANT_OR_OWNER", "STATUS", "SUBMISSION_TIME", "REVIEW_EVIDENCE_ENTRY"},
}


class PageFieldCompletenessGate:
    gate_ref = "MG-PAGE-FIELD-COMPLETENESS"

    def evaluate(self, pages: Sequence[Mapping[str, Any]], usages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        categories: Dict[tuple[str, str], set[str]] = defaultdict(set)
        for row in usages:
            categories[(str(row.get("application_ref")), str(row.get("page_ref")))].update(row.get("information_categories", ()))
        findings = []
        for page in pages:
            key = (str(page.get("application_ref")), str(page.get("page_ref")))
            required = set(page.get("required_information_categories", ())) or TASK_REQUIREMENTS.get(str(page.get("experience_archetype")), set())
            for category in sorted(required - categories[key]):
                findings.append(_finding("REQUIRED_INFORMATION_CATEGORY_MISSING", application_ref=key[0], page_ref=key[1], category=category))
            if required and not categories[key]:
                findings.append(_finding("PAGE_TASK_NOT_SUPPORTED_BY_FIELD_PROJECTION", application_ref=key[0], page_ref=key[1]))
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL",
                "metrics": {"required_page_field_missing": len(findings)}, "findings": findings}


class PageFieldReadonlyIntegrityGate:
    gate_ref = "MG-PAGE-FIELD-READONLY-INTEGRITY"

    def evaluate(self, usages: Sequence[Mapping[str, Any]], sources: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        source = {row.get("field_ref"): row.get("source_type") for row in sources}
        findings = []
        for row in usages:
            if row.get("access_mode") not in EDITABLE_ACCESS_MODES:
                continue
            field_ref, source_type = row.get("field_ref"), source.get(row.get("field_ref"))
            if set(row.get("usage_roles", ())) & {"CONTEXT", "LIST", "CARD", "SUMMARY", "STATUS"}:
                findings.append(_finding("READONLY_CONTEXT_FIELD_RENDERED_EDITABLE", field_ref=field_ref, page_ref=row.get("page_ref")))
            if source_type in READONLY_SOURCE_TYPES and not row.get("explicit_override_authority"):
                code = {"UPSTREAM_MASTER_DATA": "UPSTREAM_MASTER_FIELD_RENDERED_EDITABLE",
                        "SYSTEM_GENERATED": "SYSTEM_GENERATED_FIELD_RENDERED_EDITABLE",
                        "DERIVED": "DERIVED_FIELD_RENDERED_EDITABLE", "AGGREGATED": "DERIVED_FIELD_RENDERED_EDITABLE"}[source_type]
                findings.append(_finding(code, field_ref=field_ref, page_ref=row.get("page_ref")))
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL", "findings": findings}


class FieldConsistencyIntegrityGate:
    gate_ref = "MG-FIELD-CONSISTENCY-INTEGRITY"

    def evaluate(self, rules: Sequence[Mapping[str, Any]], sources: Sequence[Mapping[str, Any]],
                 write_authorities: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        source_counts = Counter(row.get("field_ref") for row in sources)
        for field_ref, count in source_counts.items():
            if count > 1:
                findings.append(_finding("MULTIPLE_SOURCE_OF_TRUTH", field_ref=field_ref))
        writable = {row.get("field_ref") for row in write_authorities if row.get("write_mode") in MUTATING_WRITE_MODES}
        for row in rules:
            field_ref, rule_type = row.get("field_ref"), row.get("rule_type")
            if rule_type not in CONSISTENCY_RULE_TYPES or not row.get("authority_refs"):
                findings.append(_finding("DECLARED_CONSISTENCY_RULE_UNRESOLVED", field_ref=field_ref))
            if rule_type == "MIRRORED_READ_ONLY" and field_ref in writable:
                findings.append(_finding("MIRROR_FIELD_LOCALLY_EDITABLE", field_ref=field_ref))
            if rule_type == "DERIVED_FROM" and field_ref in writable and not row.get("explicit_override_authority"):
                findings.append(_finding("DERIVED_FIELD_OVERRIDE_WITHOUT_AUTHORITY", field_ref=field_ref))
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL", "findings": findings}


def validate_carrier_field_authority(carriers: Sequence[Mapping[str, Any]], usages: Sequence[Mapping[str, Any]],
                                     write_authorities: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    usage_index = {(row.get("application_ref"), row.get("page_ref"), row.get("field_ref")): row for row in usages}
    findings = []
    for carrier in carriers:
        app_ref, page_ref = carrier.get("application_ref"), carrier.get("parent_page_ref")
        for variant in carrier.get("variants", ()):
            for group, expected_access in (("context_fields", "READ_ONLY"), ("readonly_fields", "READ_ONLY"), ("evidence_fields", "READ_ONLY")):
                for field_ref in variant.get(group, ()):
                    usage = usage_index.get((app_ref, page_ref, field_ref))
                    if usage and usage.get("access_mode") in EDITABLE_ACCESS_MODES:
                        findings.append(_finding("CARRIER_FIELD_AUTHORITY_MISMATCH", field_ref=field_ref, group=group))
            for field_ref in variant.get("editable_fields", ()):
                probe = {"field_ref": field_ref, "application_ref": app_ref, "page_ref": page_ref,
                         "role_refs": variant.get("applicable_roles", carrier.get("applicable_roles", ())),
                         "state_refs": variant.get("applicable_states", ())}
                if not _write_matches(probe, write_authorities):
                    findings.append(_finding("CARRIER_EDITABLE_FIELD_WITHOUT_WRITE_AUTHORITY", field_ref=field_ref,
                                             carrier_ref=carrier.get("carrier_id")))
    return {"status": "PASS" if not findings else "FAIL", "findings": findings}


def build_field_authority_trace(field_ref: str, application_ref: str, page_ref: str,
                                *, sources: Sequence[Mapping[str, Any]], responsibilities: Sequence[Mapping[str, Any]],
                                visibility: Sequence[Mapping[str, Any]], writes: Sequence[Mapping[str, Any]],
                                usages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    def matching(rows: Sequence[Mapping[str, Any]], app_scoped: bool = False, page_scoped: bool = False):
        return [copy.deepcopy(dict(row)) for row in rows if row.get("field_ref") == field_ref
                and (not app_scoped or row.get("application_ref") == application_ref)
                and (not page_scoped or row.get("page_ref") == page_ref)]
    trace = {"field_ref": field_ref, "application_ref": application_ref, "page_ref": page_ref,
             "source_authority": matching(sources), "maintenance_responsibility": matching(responsibilities),
             "visibility_authority": matching(visibility), "write_authority": matching(writes, app_scoped=True),
             "page_field_usage": matching(usages, app_scoped=True, page_scoped=True)}
    trace["trace_hash"] = authority_set_hash(trace)
    return trace


class HGQ2FieldAuthorityAndUsageIntegrityGate:
    gate_ref = "MG-HG-Q2-FIELD-AUTHORITY-AND-USAGE-INTEGRITY"

    def evaluate(self, gate_results: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        required = {
            "MG-FIELD-SOURCE-AUTHORITY-COMPLETENESS", "MG-FIELD-MAINTENANCE-RESPONSIBILITY-INTEGRITY",
            "MG-FIELD-WRITE-AUTHORITY-INTEGRITY", "MG-PAGE-FIELD-USAGE-INTEGRITY",
            "MG-PAGE-FIELD-COMPLETENESS", "MG-PAGE-FIELD-READONLY-INTEGRITY",
            "MG-CROSS-APPLICATION-FIELD-WRITE-CONFLICT", "MG-FIELD-CONSISTENCY-INTEGRITY",
        }
        by_ref = {row.get("gate_ref"): row for row in gate_results}
        missing = sorted(required - set(by_ref))
        failed = sorted(ref for ref in required if by_ref.get(ref, {}).get("status") != "PASS")
        findings = [_finding("FIELD_AUTHORITY_GATE_MISSING", gate_ref=ref) for ref in missing]
        findings.extend(_finding("FIELD_AUTHORITY_GATE_FAILED", gate_ref=ref) for ref in failed if ref not in missing)
        return {"gate_ref": self.gate_ref, "status": "PASS" if not findings else "FAIL", "findings": findings}
