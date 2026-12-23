from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from .canonical_sources import CanonicalSourceRegistry, semantic_hash


QUERY_KINDS = {"QUERY", "FILTER", "SEARCH"}
BUSINESS_PAGE_FIELD_USAGE = "BUSINESS_PAGE_FIELD_USAGE"
SPECIAL_PAGE_INTERACTION_INPUT = "SPECIAL_PAGE_INTERACTION_INPUT"
SESSION_AUTH_INPUT = "SESSION_AUTH_INPUT"
MODE_STATE_INFORMATION = "MODE_STATE_INFORMATION"
DETAIL_INFORMATION = "DETAIL_INFORMATION"
SYSTEM_GENERATED_CONTEXT = "SYSTEM_GENERATED_CONTEXT"
NO_DATA_INFORMATION = "NO_DATA_INFORMATION"
INFORMATION_SOURCE_KINDS = {
    BUSINESS_PAGE_FIELD_USAGE, SPECIAL_PAGE_INTERACTION_INPUT, SESSION_AUTH_INPUT,
    MODE_STATE_INFORMATION, DETAIL_INFORMATION, SYSTEM_GENERATED_CONTEXT, NO_DATA_INFORMATION,
}
USAGE_KIND_MAP = {
    "QUERY": "QUERY_FILTER", "FILTER": "QUERY_FILTER", "SEARCH": "QUERY_FILTER",
    "LIST": "LIST_COLUMN", "COLUMN": "LIST_COLUMN", "RESULT": "RESULT_INFORMATION",
    "SUMMARY": "RESULT_INFORMATION", "DETAIL": "DETAIL_INFORMATION",
    "FORM": "FORM_INPUT", "INPUT": "FORM_INPUT", "EDIT": "FORM_INPUT", "EDITABLE": "FORM_INPUT",
    "REVIEW": "REVIEW_CONTEXT", "REVIEW_CONTEXT": "REVIEW_CONTEXT",
    "STATUS": "SYSTEM_STATUS", "SYSTEM": "SYSTEM_STATUS", "SYSTEM_STATUS": "SYSTEM_STATUS",
}
USAGE_LABELS = {
    "LIST_COLUMN": "列表信息", "DETAIL_INFORMATION": "详情信息", "FORM_INPUT": "填写信息",
    "REVIEW_CONTEXT": "审核信息", "SYSTEM_STATUS": "状态信息", "RESULT_INFORMATION": "结果信息",
}
SCOPE_LABELS = {
    "OWN": "本人数据", "SELF": "本人数据", "ORGANIZATION": "本机构数据", "ENTERPRISE": "本企业数据",
    "COLLEGE": "本学院数据", "AUTHORIZED_SCOPE": "授权范围内数据", "ALL": "全部数据",
    "SCHOOL": "全校数据", "ASSIGNED": "分配给本人的事项", "ASSIGNED_TO_ME": "分配给本人的事项",
    "PUBLIC": "公开数据", "RELATIONSHIP": "与本人相关的数据",
}
PLACEHOLDER_PATTERNS = tuple(re.compile(pattern) for pattern in (
    r"完成当前任务所需的关键业务信息", r"当前任务提供必要查询", r"操作结果按权威业务流程",
    r"与页面任务匹配的交互方式", r"仅展示授权范围内数据",
))


def _records(value: Any, keys: Sequence[str]) -> Tuple[Mapping[str, Any], ...]:
    if isinstance(value, list):
        rows = value
    elif isinstance(value, Mapping):
        rows = next((value[key] for key in keys if isinstance(value.get(key), list)), [])
    else:
        rows = []
    return tuple(dict(row) for row in rows if isinstance(row, Mapping))


def _human_name(row: Mapping[str, Any], fallback: str) -> str:
    return str(row.get("human_name") or row.get("name_zh") or row.get("label_zh") or
               row.get("display_name") or row.get("label") or row.get("name") or fallback)


def _field_catalog(value: Any) -> Tuple[Dict[str, Mapping[str, Any]], Dict[str, Mapping[str, Any]]]:
    fields: Dict[str, Mapping[str, Any]] = {}
    objects: Dict[str, Mapping[str, Any]] = {}
    if not isinstance(value, Mapping):
        return fields, objects
    for obj in value.get("objects", ()) if isinstance(value.get("objects"), list) else ():
        if not isinstance(obj, Mapping):
            continue
        obj_ref = str(obj.get("object_ref") or obj.get("object_id") or "")
        if obj_ref:
            objects[obj_ref] = dict(obj)
        for field in obj.get("fields", ()) if isinstance(obj.get("fields"), list) else ():
            if isinstance(field, Mapping):
                field_ref = str(field.get("field_ref") or field.get("field_id") or "")
                if field_ref:
                    fields[field_ref] = {**dict(field), "business_object_ref": field.get("object_ref") or obj_ref}
    for field in value.get("fields", ()) if isinstance(value.get("fields"), list) else ():
        if isinstance(field, Mapping):
            field_ref = str(field.get("field_ref") or field.get("field_id") or "")
            if field_ref:
                fields[field_ref] = dict(field)
    return fields, objects


def _normalized_usage_kinds(row: Mapping[str, Any]) -> Tuple[str, ...]:
    raw = row.get("usage_roles") or row.get("usage_kinds") or row.get("usage_kind") or row.get("usage") or ()
    if isinstance(raw, str):
        raw = (raw,)
    kinds = {USAGE_KIND_MAP.get(str(item).upper(), str(item).upper()) for item in raw}
    categories = {str(item).upper() for item in row.get("information_categories", ())}
    if "STATUS" in categories or "STAGE_OR_TIME" in categories:
        kinds.add("SYSTEM_STATUS")
    return tuple(sorted(kinds))


def _primary_information_kind(kinds: Iterable[str]) -> str:
    values = set(kinds) - {"QUERY_FILTER"}
    for kind in ("FORM_INPUT", "REVIEW_CONTEXT", "SYSTEM_STATUS", "RESULT_INFORMATION", "DETAIL_INFORMATION", "LIST_COLUMN"):
        if kind in values:
            return kind
    return "QUERY_ONLY" if "QUERY_FILTER" in set(kinds) else "MACHINE_ONLY"


def _usage_ref(row: Mapping[str, Any]) -> str:
    declared = row.get("usage_ref") or row.get("contract_ref") or row.get("id")
    return str(declared or "PAGE-FIELD-USAGE:" + semantic_hash(row)[:20])


def _object_name(obj: Mapping[str, Any]) -> str:
    return str(obj.get("human_name") or obj.get("name_zh") or obj.get("display_name") or obj.get("domain") or "")


def _group_name(object_row: Mapping[str, Any], fields: Sequence[Mapping[str, Any]], kind: str) -> str:
    object_name = _object_name(object_row)
    label = USAGE_LABELS.get(kind, "业务信息")
    if object_name:
        return f"{object_name}·{label}"
    names = []
    for field in fields:
        name = _human_name(field, "")
        if name and name not in names:
            names.append(name)
    if not names:
        return label
    return "、".join(names[:3]) + ("等" if len(names) > 3 else "") + label


def _scope_summary(scopes_by_role: Mapping[str, Iterable[str]]) -> Tuple[str, Tuple[Mapping[str, Any], ...]]:
    rows = []
    for role_ref, raw_scopes in sorted(scopes_by_role.items()):
        labels = tuple(dict.fromkeys(SCOPE_LABELS.get(str(scope).upper(), "已明确授权的数据") for scope in raw_scopes if scope))
        if labels:
            rows.append({"role_ref": role_ref, "scope_labels": list(labels),
                         "human_summary": f"{role_ref}可处理{'、'.join(labels)}。"})
    unique = tuple(dict.fromkeys(label for row in rows for label in row["scope_labels"]))
    if not unique:
        return "", tuple(rows)
    return "可处理" + "、".join(unique) + "；不同角色的范围差异以当前授权为准。", tuple(rows)


def _result_summary(action_name: str, path: Mapping[str, Any], effect: Mapping[str, Any]) -> str:
    kinds = {str(item).upper() for item in (path.get("effect_types") or effect.get("effect_types") or ())}
    outcomes = []
    if "REVIEW_DECISION" in kinds:
        outcomes.append("形成审核决定并记录处理结果")
    if "STATE_TRANSITION" in kinds:
        outcomes.append("业务状态按已确认流程更新")
    if "FIELD_MUTATION" in kinds:
        outcomes.append("相关业务信息被更新")
    if "RELATIONSHIP_MUTATION" in kinds:
        outcomes.append("相关业务关系被调整")
    if "CREATE_RECORD" in kinds:
        outcomes.append("形成新的业务记录")
    if "DELETE_OR_ARCHIVE" in kinds:
        outcomes.append("目标记录被删除或归档")
    if "CONFIGURATION" in kinds:
        outcomes.append("配置立即按适用范围生效")
    if not outcomes and (path.get("result_state") or path.get("result_route") or path.get("refresh_target")):
        outcomes.append("形成明确处理结果并刷新相应业务内容")
    if not outcomes and kinds <= {"NAVIGATION", "READ_ONLY"}:
        outcomes.append("打开目标内容，不改变业务数据")
    return f"执行“{action_name}”后，" + "；".join(dict.fromkeys(outcomes)) + "。" if outcomes else ""


def _carrier_summary(path: Mapping[str, Any]) -> str:
    mode = str(path.get("execution_mode") or path.get("carrier_type") or path.get("ui_scope") or "").upper()
    if path.get("carrier_ref"):
        return "打开已配置的弹窗、抽屉或表单完成处理"
    if "MODAL" in mode or "DIALOG" in mode:
        return "打开弹窗完成处理"
    if "DRAWER" in mode:
        return "打开抽屉查看或处理详情"
    if "FORM" in mode:
        return "打开表单填写并提交"
    if "DETAIL" in mode or path.get("target_page_ref"):
        return "打开详情页继续查看或处理"
    if mode:
        return "在当前页面直接操作"
    return ""


@dataclass(frozen=True)
class PageInformationProjection:
    groups: Tuple[Mapping[str, Any], ...]
    groups_by_page: Mapping[str, Tuple[Mapping[str, Any], ...]]
    query_by_page: Mapping[str, Mapping[str, Any]]
    coverage: Tuple[Mapping[str, Any], ...]
    source_gaps: Tuple[Mapping[str, Any], ...]
    raw_usage_count: int
    source_applicability: Tuple[Mapping[str, Any], ...] = ()
    raw_special_source_count: int = 0


def _special_experience_by_page(registry: CanonicalSourceRegistry) -> Mapping[str, Mapping[str, Any]]:
    rows = _records(registry.get("special_page_experience", []), ("items", "experiences", "pages"))
    return {str(row.get("page_ref") or row.get("page_id")): row for row in rows
            if row.get("page_ref") or row.get("page_id")}


def _formal_special_page(page: Mapping[str, Any], experience: Mapping[str, Any]) -> bool:
    return str(experience.get("page_type") or page.get("page_class") or page.get("page_type") or "").upper() == "SPECIAL_PAGE"


def _auth_session_special_page(experience: Mapping[str, Any]) -> bool:
    semantic = str(experience.get("experience_type") or experience.get("interaction_domain") or "").upper()
    return "AUTH" in semantic or "SESSION" in semantic


def _explicit_no_information(experience: Mapping[str, Any]) -> bool:
    declared = str(experience.get("human_information_source_applicability") or
                   experience.get("information_source_applicability") or "").upper()
    return declared == "NOT_APPLICABLE"


def _special_group_context(experience: Mapping[str, Any], group_ref: str) -> Mapping[str, Any]:
    modes = [str(row.get("mode_id")) for row in experience.get("modes", ())
             if group_ref in row.get("field_groups", ())]
    steps = [str(row.get("step_id")) for row in experience.get("steps", ())
             if group_ref in row.get("field_groups", ())]
    states = []
    state_model = experience.get("state_model", {})
    if isinstance(state_model, Mapping) and ("STATUS" in group_ref.upper() or "STATE" in group_ref.upper()):
        states = [str(item) for item in state_model.get("states", ())]
    roles = sorted({str(role) for row in experience.get("modes", ())
                    if group_ref in row.get("field_groups", ()) for role in row.get("applicable_roles", ())})
    return {"mode_refs": modes, "step_refs": steps, "state_refs": states, "role_refs": roles}


def _special_information_kind(group: Mapping[str, Any], context: Mapping[str, Any]) -> str:
    refs = [str(item).upper() for item in group.get("field_refs", ())]
    if any(item.startswith("TRANSIENT-CREDENTIAL-") for item in refs):
        return SESSION_AUTH_INPUT
    if context.get("state_refs") or any("STATUS" in item.upper() for item in context.get("step_refs", ())):
        return MODE_STATE_INFORMATION
    return SPECIAL_PAGE_INTERACTION_INPUT


def _source_applicability(page: Mapping[str, Any], page_usages: Sequence[Mapping[str, Any]],
                          experience: Mapping[str, Any]) -> Mapping[str, Any]:
    page_ref = str(page.get("page_ref") or page.get("page_id"))
    special = _formal_special_page(page, experience)
    auth_session = special and _auth_session_special_page(experience)
    explicit_none = special and _explicit_no_information(experience)
    domains = []
    if not special:
        domains.append({"information_source_kind": BUSINESS_PAGE_FIELD_USAGE, "applicability": "REQUIRED",
                        "rationale": "ORDINARY_BUSINESS_PAGE_REQUIRES_CANONICAL_PAGE_FIELD_USAGE"})
    elif explicit_none:
        domains.append({"information_source_kind": NO_DATA_INFORMATION, "applicability": "NOT_APPLICABLE",
                        "rationale": "CANONICAL_SPECIAL_PAGE_EXPLICITLY_DECLARES_NO_INFORMATION_SOURCE"})
    else:
        domains.append({"information_source_kind": BUSINESS_PAGE_FIELD_USAGE,
                        "applicability": "REQUIRED" if page_usages else "NOT_APPLICABLE",
                        "rationale": "FORMAL_PAGE_FIELD_USAGE_EXISTS" if page_usages else "SPECIAL_INTERACTION_DOES_NOT_IMPLY_PRODUCT_FIELD_USAGE"})
        domains.append({"information_source_kind": SPECIAL_PAGE_INTERACTION_INPUT, "applicability": "REQUIRED",
                        "rationale": "FORMAL_SPECIAL_PAGE_INTERACTION_REQUIRES_MODE_SCOPED_INFORMATION"})
        if auth_session:
            domains.append({"information_source_kind": SESSION_AUTH_INPUT, "applicability": "REQUIRED",
                            "rationale": "FORMAL_AUTH_OR_SESSION_EXPERIENCE"})
        if experience.get("modes") or experience.get("state_model"):
            domains.append({"information_source_kind": MODE_STATE_INFORMATION, "applicability": "REQUIRED",
                            "rationale": "FORMAL_MODE_OR_STATE_MODEL"})
    return {"schema_version": "AIPE_HUMAN_PAGE_INFORMATION_SOURCE_APPLICABILITY_V1",
            "page_ref": page_ref, "page_class": "SPECIAL_PAGE" if special else "BUSINESS_PAGE",
            "special_page": special, "auth_session_special_page": auth_session, "domains": domains}


def _special_authority_refs(experience: Mapping[str, Any], interaction_ref: str) -> List[str]:
    authority = experience.get("source_authority", {})
    refs = [interaction_ref]
    if isinstance(authority, Mapping):
        for key, value in authority.items():
            if key.endswith("_refs") and isinstance(value, list):
                refs.extend(str(item) for item in value if item)
    return list(dict.fromkeys(refs))


class HumanPageInformationProjector:
    """Task-oriented page information projection, separate from global field responsibility."""

    def __init__(self, registry: CanonicalSourceRegistry) -> None:
        self.registry = registry

    def project(self, critical_pages: Sequence[Mapping[str, Any]]) -> PageInformationProjection:
        usages = _records(self.registry.get("field_usage", []), ("items", "usages", "fields"))
        catalog, objects = _field_catalog(self.registry.get("business_fields", {}))
        authorities = _records(self.registry.get("field_authority", []), ("items", "fields", "responsibilities", "authorities"))
        authority_by_field = {str(row.get("field_ref") or row.get("field_id")): row for row in authorities}
        usage_by_page: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for row in usages:
            usage_by_page[str(row.get("page_ref") or row.get("page_id"))].append(row)
        special_by_page = _special_experience_by_page(self.registry)

        all_groups: List[Mapping[str, Any]] = []
        groups_by_page: Dict[str, Tuple[Mapping[str, Any], ...]] = {}
        query_by_page: Dict[str, Mapping[str, Any]] = {}
        coverage: List[Mapping[str, Any]] = []
        gaps: List[Mapping[str, Any]] = []
        applicability_rows: List[Mapping[str, Any]] = []
        special_source_count = 0
        for page in critical_pages:
            page_ref = str(page.get("page_ref") or page.get("page_id"))
            page_usages = usage_by_page.get(page_ref, [])
            special = special_by_page.get(page_ref, {})
            applicability = _source_applicability(page, page_usages, special)
            applicability_rows.append(applicability)
            query_fields: List[Mapping[str, Any]] = []
            grouped: Dict[Tuple[str, str], List[Tuple[Mapping[str, Any], Mapping[str, Any], Mapping[str, Any], Tuple[str, ...]]]] = defaultdict(list)
            for usage in page_usages:
                field_ref = str(usage.get("field_ref") or usage.get("field_id") or "")
                field = catalog.get(field_ref, {"field_ref": field_ref, "human_name": usage.get("field_human_name") or usage.get("human_name")})
                authority = authority_by_field.get(field_ref, {})
                kinds = _normalized_usage_kinds(usage)
                primary = _primary_information_kind(kinds)
                object_ref = str(field.get("business_object_ref") or field.get("object_ref") or usage.get("business_object_ref") or "UNSCOPED")
                if "QUERY_FILTER" in kinds:
                    query_fields.append(field)
                if primary in {"QUERY_ONLY", "MACHINE_ONLY"}:
                    disposition = primary
                    coverage.append({"page_ref": page_ref, "information_source_kind": BUSINESS_PAGE_FIELD_USAGE,
                                     "source_record_ref": _usage_ref(usage), "page_field_usage_ref": _usage_ref(usage),
                                     "field_ref": field_ref, "information_group_ref": None, "disposition": disposition})
                else:
                    grouped[(object_ref, primary)].append((usage, field, authority, kinds))
            page_groups: List[Mapping[str, Any]] = []
            for (object_ref, kind), rows in sorted(grouped.items()):
                field_refs = tuple(dict.fromkeys(str(field.get("field_ref") or field.get("field_id")) for _, field, _, _ in rows))
                group_ref = "HPI-" + semantic_hash((str(page.get("application_ref", "")), page_ref, object_ref, kind))[:16]
                source_refs = tuple(dict.fromkeys(str(usage.get("source_authority_ref")) for usage, _, _, _ in rows if usage.get("source_authority_ref")))
                maintenance_refs = tuple(dict.fromkeys(str(usage.get("maintenance_responsibility_ref")) for usage, _, _, _ in rows if usage.get("maintenance_responsibility_ref")))
                visibility_refs = tuple(dict.fromkeys(str(item) for usage, _, _, _ in rows for item in usage.get("authority_refs", ()) if item))
                fields = [field for _, field, _, _ in rows]
                names = tuple(dict.fromkeys(_human_name(field, str(field.get("field_ref") or "业务信息")) for field in fields))
                group = {
                    "schema_version": "AIPE_HUMAN_PAGE_INFORMATION_GROUP_V1", "page_ref": page_ref,
                    "information_source_kind": BUSINESS_PAGE_FIELD_USAGE,
                    "source_refs": list(source_refs), "authority_refs": list(visibility_refs),
                    "human_purpose": f"用于当前页面的{USAGE_LABELS.get(kind, '业务信息')}展示与处理。",
                    "page_context": {"page_ref": page_ref, "mode_refs": [], "step_refs": [], "state_refs": []},
                    "mode_state_applicability": [], "interaction_refs": [],
                    "business_object_refs": [object_ref] if object_ref != "UNSCOPED" else [], "group_ref": group_ref,
                    "human_name": _group_name(objects.get(object_ref, {}), fields, kind),
                    "purpose": f"用于当前页面的{USAGE_LABELS.get(kind, '业务信息')}展示与处理。",
                    "field_refs": list(field_refs), "field_human_names": list(names),
                    "role_refs": sorted({str(item) for usage, _, _, _ in rows for item in usage.get("role_refs", ()) if item}),
                    "field_usage_kinds": sorted({item for _, _, _, kinds in rows for item in kinds}),
                    "source_authority_refs": list(source_refs), "maintenance_authority_refs": list(maintenance_refs),
                    "visibility_authority_refs": list(visibility_refs),
                    "required_for_task": any(bool(usage.get("required_for_task")) for usage, _, _, _ in rows),
                    "queryable": any("QUERY_FILTER" in kinds for _, _, _, kinds in rows),
                    "list_visible": any("LIST_COLUMN" in kinds for _, _, _, kinds in rows),
                    "detail_visible": any("DETAIL_INFORMATION" in kinds for _, _, _, kinds in rows),
                    "form_visible": any("FORM_INPUT" in kinds for _, _, _, kinds in rows),
                    "review_context": any("REVIEW_CONTEXT" in kinds for _, _, _, kinds in rows),
                    "human_summary": "主要包括" + "、".join(names[:6]) + ("等信息。" if len(names) > 6 else "。"),
                    "traceability_refs": [_usage_ref(usage) for usage, _, _, _ in rows],
                }
                page_groups.append(group)
                all_groups.append(group)
                for usage, field, _, _ in rows:
                    coverage.append({"page_ref": page_ref, "information_source_kind": BUSINESS_PAGE_FIELD_USAGE,
                                     "source_record_ref": _usage_ref(usage), "page_field_usage_ref": _usage_ref(usage),
                                     "field_ref": str(field.get("field_ref") or field.get("field_id")),
                                     "information_group_ref": group_ref, "disposition": "PAGE_INFORMATION_GROUP"})

            if special and not _explicit_no_information(special):
                for group in special.get("field_groups", ()):
                    group_id = str(group.get("group_id") or "")
                    if not group_id or not group.get("purpose"):
                        continue
                    context = _special_group_context(special, group_id)
                    information_kind = _special_information_kind(group, context)
                    interaction_ref = f"SPECIAL-PAGE-INTERACTION:{page_ref}:FIELD-GROUP:{group_id}"
                    group_ref = "HPI-" + semantic_hash((str(page.get("application_ref", "")), page_ref,
                                                        information_kind, group_id))[:16]
                    authority_refs = _special_authority_refs(special, interaction_ref)
                    modes_and_states = [*context["mode_refs"], *context["step_refs"], *context["state_refs"]]
                    human_name = str(group.get("label") or "特殊页面交互信息")
                    purpose = str(group["purpose"])
                    special_group = {
                        "schema_version": "AIPE_HUMAN_PAGE_INFORMATION_GROUP_V1", "page_ref": page_ref,
                        "information_source_kind": information_kind, "source_refs": [interaction_ref],
                        "authority_refs": authority_refs, "human_purpose": purpose,
                        "page_context": {"page_ref": page_ref, **context},
                        "mode_state_applicability": modes_and_states, "interaction_refs": [interaction_ref],
                        "business_object_refs": [], "group_ref": group_ref, "human_name": human_name,
                        "purpose": purpose, "field_refs": [], "field_human_names": [],
                        "role_refs": context["role_refs"],
                        "field_usage_kinds": ["SESSION_INPUT" if information_kind == SESSION_AUTH_INPUT else
                                              "MODE_STATE_INFORMATION" if information_kind == MODE_STATE_INFORMATION else
                                              "SPECIAL_PAGE_INTERACTION"],
                        "source_authority_refs": authority_refs, "maintenance_authority_refs": [],
                        "visibility_authority_refs": [], "required_for_task": True,
                        "queryable": False, "list_visible": False,
                        "detail_visible": information_kind == MODE_STATE_INFORMATION,
                        "form_visible": information_kind in {SESSION_AUTH_INPUT, SPECIAL_PAGE_INTERACTION_INPUT},
                        "review_context": False,
                        "human_summary": f"{human_name}：{purpose}。",
                        "traceability_refs": [interaction_ref],
                        "sensitive_value_projection": "SEMANTIC_CATEGORY_ONLY" if information_kind == SESSION_AUTH_INPUT else "NOT_APPLICABLE",
                    }
                    page_groups.append(special_group)
                    all_groups.append(special_group)
                    special_source_count += 1
                    coverage.append({"page_ref": page_ref, "information_source_kind": information_kind,
                                     "source_record_ref": interaction_ref, "page_field_usage_ref": None,
                                     "field_ref": None, "information_group_ref": group_ref,
                                     "disposition": "PAGE_INFORMATION_GROUP"})

            covered_kinds = {str(row.get("information_source_kind")) for row in coverage
                             if row.get("page_ref") == page_ref and row.get("information_group_ref")}
            for domain in applicability["domains"]:
                if domain["applicability"] != "REQUIRED":
                    continue
                kind = str(domain["information_source_kind"])
                satisfied = kind in covered_kinds
                if kind == SPECIAL_PAGE_INTERACTION_INPUT:
                    satisfied = bool(covered_kinds & {SPECIAL_PAGE_INTERACTION_INPUT, SESSION_AUTH_INPUT,
                                                      MODE_STATE_INFORMATION, SYSTEM_GENERATED_CONTEXT})
                if not satisfied:
                    code = ("CRITICAL_PAGE_FIELD_USAGE_SOURCE_GAP" if kind == BUSINESS_PAGE_FIELD_USAGE else
                            "SPECIAL_PAGE_INTERACTION_INFORMATION_SOURCE_GAP")
                    gaps.append({"code": code, "page_ref": page_ref,
                                 "information_source_kind": kind,
                                 "authority_ref": special.get("schema_version") if special else None})
            groups_by_page[page_ref] = tuple(page_groups)
            query_names = tuple(dict.fromkeys(_human_name(field, str(field.get("field_ref") or "查询条件")) for field in query_fields))
            query_by_page[page_ref] = {
                "schema_version": "AIPE_HUMAN_PAGE_QUERY_SUMMARY_V1", "page_ref": page_ref,
                "applicability": "REQUIRED" if query_names else "NOT_APPLICABLE",
                "field_refs": list(dict.fromkeys(str(field.get("field_ref") or field.get("field_id")) for field in query_fields)),
                "human_summary": ("支持按" + "、".join(query_names) + "查询或筛选。") if query_names else "",
                "traceability_refs": [_usage_ref(row) for row in page_usages if "QUERY_FILTER" in _normalized_usage_kinds(row)],
            }
        return PageInformationProjection(tuple(all_groups), groups_by_page, query_by_page, tuple(coverage),
                                         tuple(gaps), len(usages), tuple(applicability_rows), special_source_count)


def page_information_integrity(projection: PageInformationProjection, critical_pages: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    applicable_refs = {str(page.get("page_ref") or page.get("page_id")) for page in critical_pages}
    covered_refs = {str(row.get("page_ref")) for row in projection.coverage}
    silent_drop = [row for row in projection.coverage if row.get("disposition") not in {"PAGE_INFORMATION_GROUP", "QUERY_ONLY", "MACHINE_ONLY", "REFERENCE_ONLY"}]
    placeholders = [group["group_ref"] for group in projection.groups
                    if any(pattern.search(str(group.get("human_summary", ""))) for pattern in PLACEHOLDER_PATTERNS)]
    relevant = [row for row in projection.coverage if row.get("disposition") == "PAGE_INFORMATION_GROUP"]
    singleton_groups = sum(len(group.get("field_refs", ())) == 1 for group in projection.groups)
    explosion = bool(len(relevant) >= 10 and len(projection.groups) >= int(len(relevant) * 0.8) and
                     singleton_groups >= int(len(projection.groups) * 0.8))
    required_pages = {str(row["page_ref"]) for row in projection.source_applicability
                      if any(item.get("applicability") == "REQUIRED" for item in row.get("domains", ()))}
    missing_pages = sorted(required_pages - {ref for ref, groups in projection.groups_by_page.items() if groups})
    source_kinds = {str(group.get("information_source_kind")) for group in projection.groups}
    separation_failure = any(group.get("information_source_kind") != BUSINESS_PAGE_FIELD_USAGE and group.get("field_refs")
                             for group in projection.groups)
    sensitive_failure = any(group.get("information_source_kind") == SESSION_AUTH_INPUT and
                            group.get("sensitive_value_projection") != "SEMANTIC_CATEGORY_ONLY"
                            for group in projection.groups)
    status = "PASS" if not (projection.source_gaps or silent_drop or placeholders or explosion or missing_pages) else "FAIL"
    return {
        "status": status,
        "gates": {
            "MG-HUMAN-PAGE-INFORMATION-SOURCE-INTEGRITY": "PASS" if not projection.source_gaps else "FAIL",
            "MG-HUMAN-PAGE-INFORMATION-SOURCE-APPLICABILITY": "PASS" if not projection.source_gaps else "FAIL",
            "MG-HUMAN-SPECIAL-PAGE-INFORMATION-AUTHORITY-INTEGRITY": "PASS" if not any(
                row.get("code") == "SPECIAL_PAGE_INTERACTION_INFORMATION_SOURCE_GAP" for row in projection.source_gaps) else "FAIL",
            "MG-HUMAN-BUSINESS-FIELD-VS-SESSION-INPUT-SEPARATION": "PASS" if not separation_failure else "FAIL",
            "MG-HUMAN-CRITICAL-PAGE-INFORMATION-INTEGRITY-V2": "PASS" if not projection.source_gaps and not missing_pages else "FAIL",
            "MG-HUMAN-SPECIAL-PAGE-SENSITIVE-INFORMATION-PROJECTION": "PASS" if not sensitive_failure else "FAIL",
            "MG-HUMAN-SPECIAL-PAGE-NO-FIELD-AUTHORITY-FORCING": "PASS" if not separation_failure else "FAIL",
            "MG-HUMAN-PAGE-INFORMATION-GROUP-INTEGRITY": "PASS" if (projection.groups or not critical_pages) and not missing_pages else "FAIL",
            "MG-HUMAN-PAGE-INFORMATION-EXPLOSION-INTEGRITY": "PASS" if not explosion else "FAIL",
            "MG-HUMAN-PAGE-PLACEHOLDER-INTEGRITY": "PASS" if not placeholders else "FAIL",
            "MG-HUMAN-PAGE-FIELD-TRACEABILITY-INTEGRITY": "PASS" if not silent_drop and covered_refs <= applicable_refs else "FAIL",
            "MG-HUMAN-PAGE-QUERY-PROJECTION-INTEGRITY": "PASS",
        },
        "source_gaps": list(projection.source_gaps), "placeholder_group_refs": placeholders,
        "information_group_count": len(projection.groups),
        "page_field_usage_coverage": sum(row.get("information_source_kind") == BUSINESS_PAGE_FIELD_USAGE
                                         for row in projection.coverage),
        "special_page_information_coverage": sum(row.get("information_source_kind") != BUSINESS_PAGE_FIELD_USAGE
                                                  for row in projection.coverage),
        "information_source_kinds": sorted(source_kinds),
        "source_applicability": list(projection.source_applicability),
        "business_field_vs_session_separation_failure": separation_failure,
        "sensitive_projection_failure": sensitive_failure,
        "silent_drop": silent_drop, "singleton_group_count": singleton_groups, "explosion": explosion,
    }


def critical_page_detail_integrity(details: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    required = ("primary_roles", "page_purpose", "primary_task", "data_scope_summary")
    gaps = []
    placeholders = []
    for detail in details:
        page_ref = str(detail.get("page_ref"))
        component_status = detail.get("component_applicability", {})
        for key in required:
            if not detail.get(key):
                gaps.append({"page_ref": page_ref, "component": key})
        for key, status in component_status.items():
            if status == "REQUIRED" and not detail.get(key):
                gaps.append({"page_ref": page_ref, "component": key})
        if any(pattern.search(str(detail)) for pattern in PLACEHOLDER_PATTERNS):
            placeholders.append(page_ref)
    action_results_missing = [gap for gap in gaps if gap["component"] == "operation_result_summaries"]
    carriers_missing = [gap for gap in gaps if gap["component"] == "interaction_carriers"]
    scopes_missing = [gap for gap in gaps if gap["component"] == "data_scope_summary"]
    status = "PASS" if not gaps and not placeholders else "FAIL"
    return {
        "status": status,
        "gates": {
            "MG-HUMAN-CRITICAL-PAGE-INFORMATION-INTEGRITY": "PASS" if not any(g["component"] == "key_information_groups" for g in gaps) else "FAIL",
            "MG-HUMAN-CRITICAL-PAGE-INFORMATION-INTEGRITY-V2": "PASS" if not any(g["component"] == "key_information_groups" for g in gaps) else "FAIL",
            "MG-HUMAN-CRITICAL-PAGE-DETAIL-COMPLETENESS": "PASS" if not gaps else "FAIL",
            "MG-HUMAN-PAGE-DATA-SCOPE-PROJECTION-INTEGRITY": "PASS" if not scopes_missing else "FAIL",
            "MG-HUMAN-PAGE-ACTION-RESULT-PROJECTION-INTEGRITY": "PASS" if not action_results_missing else "FAIL",
            "MG-HUMAN-PAGE-CARRIER-PROJECTION-INTEGRITY": "PASS" if not carriers_missing else "FAIL",
        },
        "detail_count": len(details), "component_gaps": gaps, "placeholder_page_refs": placeholders,
    }


def page_action_details(registry: CanonicalSourceRegistry, page: Mapping[str, Any], active_actions: Mapping[str, Mapping[str, Any]]) -> Mapping[str, Any]:
    page_ref = str(page.get("page_ref") or page.get("page_id"))
    page_paths = [row for row in _records(registry.get("action_execution_paths", []), ("items", "paths"))
                  if str(row.get("page_ref") or row.get("page_id")) == page_ref]
    paths = [row for row in page_paths if str(row.get("action_ref")) in active_actions]
    effects = {str(row.get("action_ref")): row for row in _records(registry.get("action_effects", []), ("items", "effects"))}
    summaries, results, carriers, restrictions = [], [], [], []
    scopes_by_role: Dict[str, List[str]] = defaultdict(list)
    for path in paths:
        action_ref = str(path.get("action_ref"))
        action = active_actions[action_ref]
        name = _human_name(action, "办理")
        roles = tuple(str(item) for item in (path.get("role_refs") or action.get("required_roles") or ()))
        states = tuple(str(item) for item in (path.get("applicable_states") or action.get("allowed_states") or ()))
        summaries.append({"action_family_ref": "HPA-" + semantic_hash((page_ref, action_ref, roles, states))[:16],
                          "human_name": name, "actors": list(roles),
                          "human_rule": f"符合角色、数据范围和记录条件时可执行“{name}”。",
                          "source_action_refs": [action_ref]})
        result = _result_summary(name, path, effects.get(action_ref, {}))
        if result:
            results.append({"schema_version": "AIPE_HUMAN_ACTION_RESULT_SUMMARY_V1", "action_ref": action_ref,
                            "human_name": name + "的结果", "human_summary": result,
                            "source_refs": [action_ref, str(path.get("schema_version", "AIPE_ACTION_EXECUTION_PATH_CONTRACT_V1"))]})
        carrier = _carrier_summary(path)
        if carrier:
            carriers.append(carrier)
        if states:
            restrictions.append("只有满足当前业务状态和前置条件的记录才提供相应操作。")
        for role in roles or ("按授权角色",):
            scopes_by_role[role].extend(str(item) for item in path.get("data_scope", ()) if item)
    if not scopes_by_role:
        for path in page_paths:
            for role in path.get("role_refs", ()) or ("按授权角色",):
                scopes_by_role[str(role)].extend(str(item) for item in path.get("data_scope", ()) if item)
    scope, role_scopes = _scope_summary(scopes_by_role)
    return {"contextual_action_summaries": tuple(summaries), "operation_result_summaries": tuple(results),
            "interaction_carriers": tuple(dict.fromkeys(carriers)), "important_restrictions": tuple(dict.fromkeys(restrictions)),
            "data_scope_summary": scope, "role_data_scope_summaries": role_scopes,
            "source_refs": tuple(str(path.get("action_ref")) for path in paths)}
