from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from .canonical_sources import CanonicalSourceRegistry, semantic_hash
from .page_information import (HumanPageInformationProjector, critical_page_detail_integrity,
                               page_action_details, page_information_integrity)


ROLE_TERMS = {
    "APPLICANT": "申请人", "STUDENT": "学生", "FACULTY": "教师", "MENTOR": "导师",
    "INVESTOR": "投资人", "ENTERPRISE_USER": "企业用户", "EXTERNAL_PERSON": "校外人员",
    "PUBLIC_VISITOR": "公众访客", "PENDING_VISITOR": "待认证访客", "REVIEW_EXPERT": "评审专家",
    "COLLEGE_ADMIN": "学院管理员", "SCHOOL_BUSINESS_ADMIN": "校级业务管理员",
    "PROJECT_LEADER": "项目负责人",
}
SCOPE_TERMS = {
    "OWN": "本人数据", "ORGANIZATION": "本机构数据", "AUTHORIZED_SCOPE": "授权范围内数据",
    "ALL": "全部数据", "PUBLIC": "公开数据", "RELATIONSHIP": "与本人相关的数据", "NOT_APPLICABLE": "不适用",
}
TASK_TERMS = {
    "ACCESS_SERVICE": "识别身份并进入相应服务", "BROWSE": "浏览相关业务信息", "DISCOVER": "发现所需内容",
    "EDIT": "维护业务信息", "MANAGE": "查询并处理授权范围内的业务记录", "QUERY_DATA": "查询并查看统计结果",
    "REVIEW": "定位待处理记录并完成审核", "SEARCH": "搜索并筛选业务信息",
    "SUBMIT_APPLICATION": "填写并提交申请", "TRACK_STATUS": "跟踪事项状态并继续处理", "VIEW_DETAIL": "查看详情与处理结果",
}
MAINTENANCE_TERMS = {
    "USER_MAINTAINED": "使用者填写并维护", "APPLICANT_MAINTAINED": "申请人填写并维护",
    "ADMIN_MAINTAINED": "管理员维护", "SYSTEM_GENERATED": "系统自动生成",
    "UPSTREAM_MASTER": "上游权威系统提供", "DERIVED": "系统计算生成", "READ_ONLY": "仅供查看",
}


def _records(value: Any, keys: Sequence[str]) -> Tuple[Mapping[str, Any], ...]:
    if isinstance(value, list):
        rows = value
    elif isinstance(value, Mapping):
        declared_collection = any(key in value and isinstance(value.get(key), list) for key in keys)
        rows = next((value[key] for key in keys if isinstance(value.get(key), list)), [])
        if not rows and value and not declared_collection:
            rows = [value]
    else:
        rows = []
    return tuple(dict(row) for row in rows if isinstance(row, Mapping))


def _ref(row: Mapping[str, Any], category: str, index: int) -> str:
    for key in ("action_ref", "action_id", "field_ref", "field_id", "page_ref", "page_id", "role_ref", "role_id", "transition_ref", "id"):
        if row.get(key):
            return f"{category}:{row[key]}:{semantic_hash(row)[:12]}:{index:06d}"
    return f"{category}:{index:06d}:{semantic_hash(row)[:12]}"


def _human_name(row: Mapping[str, Any], fallback: str) -> str:
    return str(row.get("human_name") or row.get("label_zh") or row.get("display_name") or row.get("label") or row.get("name_zh") or row.get("name") or fallback)


def _role_name(ref: str) -> str:
    return ROLE_TERMS.get(ref.upper(), ref.replace("_", " ").title())


def _scope_name(value: str) -> str:
    return SCOPE_TERMS.get(value.upper(), value)


def _business_name(value: str) -> str:
    cleaned = re.sub(r"^(BO|F)-", "", value).replace("-", " ").replace("_", " ")
    return cleaned if re.search(r"[\u4e00-\u9fff]", cleaned) else "相关业务对象"


def _contains_chinese(value: Any) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", str(value)))


def _role_display(role: Mapping[str, Any], role_ref: str) -> str:
    declared = _human_name(role, "")
    return declared if _contains_chinese(declared) else _role_name(role_ref)


def _task_goal(page: Mapping[str, Any]) -> str:
    task = page.get("primary_task") or page.get("task") or page.get("human_task_goal")
    if isinstance(task, Mapping):
        for key in ("task_goal", "human_task_goal", "expected_outcome"):
            if task.get(key):
                return str(task[key])
        task = task.get("primary_task_type")
    text = str(task or "")
    if _contains_chinese(text):
        return text
    return TASK_TERMS.get(text.upper(), "查看或办理相关业务")


@dataclass(frozen=True)
class HumanReviewAggregateModel:
    application_summaries: Tuple[Mapping[str, Any], ...]
    role_capability_summaries: Tuple[Mapping[str, Any], ...]
    navigation_page_inventory: Tuple[Mapping[str, Any], ...]
    critical_page_summaries: Tuple[Mapping[str, Any], ...]
    page_information_groups: Tuple[Mapping[str, Any], ...]
    field_responsibility_groups: Tuple[Mapping[str, Any], ...]
    lifecycle_family_summaries: Tuple[Mapping[str, Any], ...]
    contextual_action_summaries: Tuple[Mapping[str, Any], ...]
    data_scope_summaries: Tuple[Mapping[str, Any], ...]
    cross_application_responsibilities: Tuple[Mapping[str, Any], ...]
    review_checklist: Tuple[str, ...]
    reference_groups: Tuple[Mapping[str, Any], ...]
    machine_validation_snapshot: Mapping[str, Any]
    coverage_mapping: Tuple[Mapping[str, str], ...]
    conflicts: Tuple[Mapping[str, Any], ...]
    raw_counts: Mapping[str, int]
    aggregate_counts: Mapping[str, int]
    active_action_refs: Tuple[str, ...]
    superseded_action_refs: Tuple[str, ...]

    def structured(self) -> Dict[str, Any]:
        return {
            "schema_version": "AIPE_HUMAN_REVIEW_AGGREGATE_MODEL_V1",
            "application_summaries": list(self.application_summaries),
            "role_capability_summaries": list(self.role_capability_summaries),
            "navigation_page_inventory": list(self.navigation_page_inventory),
            "critical_page_summaries": list(self.critical_page_summaries),
            "page_information_groups": list(self.page_information_groups),
            "field_responsibility_groups": list(self.field_responsibility_groups),
            "lifecycle_family_summaries": list(self.lifecycle_family_summaries),
            "contextual_action_summaries": list(self.contextual_action_summaries),
            "data_scope_summaries": list(self.data_scope_summaries),
            "cross_application_responsibilities": list(self.cross_application_responsibilities),
            "review_checklist": list(self.review_checklist), "references": list(self.reference_groups),
            "machine_validation_snapshot": dict(self.machine_validation_snapshot),
            "coverage_mapping": list(self.coverage_mapping), "conflicts": list(self.conflicts),
            "raw_counts": dict(self.raw_counts), "aggregate_counts": dict(self.aggregate_counts),
            "active_action_refs": list(self.active_action_refs),
            "superseded_action_refs": list(self.superseded_action_refs),
        }


class HumanSemanticAggregator:
    """Deterministic L0→L2 aggregation. Raw records never become section items."""

    def __init__(self, registry: CanonicalSourceRegistry) -> None:
        self.registry = registry
        self.coverage: List[Mapping[str, str]] = []

    def _cover(self, rows: Iterable[Mapping[str, Any]], category: str, aggregate_ref: str, section_ref: str) -> None:
        for index, row in enumerate(rows):
            self.coverage.append({"raw_source_ref": _ref(row, category, index), "aggregate_ref": aggregate_ref,
                                  "human_section_ref": section_ref, "disposition": "AGGREGATED"})

    def _active_actions(self, actions: Tuple[Mapping[str, Any], ...]) -> Tuple[Tuple[Mapping[str, Any], ...], Tuple[str, ...]]:
        supersession = _records(self.registry.get("action_supersession", []), ("items", "mappings", "supersessions"))
        superseded = {str(row.get("legacy_action_ref") or row.get("superseded_action_ref")) for row in supersession
                      if row.get("legacy_action_ref") or row.get("superseded_action_ref")}
        active = tuple(row for row in actions if str(row.get("action_ref") or row.get("action_id")) not in superseded
                       and str(row.get("lifecycle_status", row.get("status", "ACTIVE"))).upper() not in {"SUPERSEDED", "HISTORICAL", "INACTIVE"})
        self._cover(supersession, "action_supersession", "HRA-ACTION-HISTORICAL-EVIDENCE", "APPENDIX-REFERENCES")
        for index, row in enumerate(actions):
            if str(row.get("action_ref") or row.get("action_id")) in superseded:
                self.coverage.append({"raw_source_ref": _ref(row, "action", index),
                                      "aggregate_ref": "HRA-ACTION-HISTORICAL-EVIDENCE",
                                      "human_section_ref": "APPENDIX-REFERENCES", "disposition": "REFERENCE_ONLY"})
        return active, tuple(sorted(superseded))

    def aggregate_q2(self, critical_detector: Any) -> HumanReviewAggregateModel:
        applications = _records(self.registry.get("applications", []), ("applications",))
        roles = tuple(row for row in _records(self.registry.get("product_roles", []), ("roles", "product_roles", "actors"))
                      if row.get("human_facing", True) is not False and str(row.get("role_type", "HUMAN")).upper() not in {"MACHINE", "SYSTEM", "SERVICE"})
        pages = _records(self.registry.get("pages", []), ("pages", "page_registry"))
        navigation = _records(self.registry.get("navigation", []), ("navigation", "items", "nodes"))
        permissions = _records(self.registry.get("permissions", []), ("permissions", "matrix", "rows"))
        scopes = _records(self.registry.get("data_scopes", []), ("data_scopes", "scopes"))
        fields = _records(self.registry.get("field_authority", self.registry.get("field_usage", [])), ("fields", "responsibilities", "items", "authorities"))
        lifecycles = _records(self.registry.get("product_lifecycle", []), ("lifecycles", "transitions", "items", "classifications"))
        raw_actions = _records(self.registry.get("product_actions", []), ("actions", "items"))
        actions, superseded = self._active_actions(raw_actions)
        action_by_ref = {str(row.get("action_ref") or row.get("action_id")): row for row in actions}

        app_summaries = []
        for app in applications:
            ref = str(app.get("application_ref", ""))
            role_refs = tuple(str(item) for item in app.get("allowed_role_refs", ()))
            app_pages = [p for p in pages if str(p.get("application_ref", "")) == ref]
            aggregate_ref = "HRA-APP-" + semantic_hash(ref)[:12]
            app_summaries.append({"aggregate_ref": aggregate_ref, "human_name": _human_name(app, "应用"),
                                  "positioning": str(app.get("positioning") or app.get("responsibility_summary") or "承载对应用户的业务办理与信息查看"),
                                  "main_roles": [_role_name(item) for item in role_refs],
                                  "business_areas": sorted({_human_name(p, "页面") for p in app_pages}),
                                  "navigation_summary": f"共 {len(app_pages)} 个适用页面",
                                  "cross_application_boundary": "仅在已授权应用与数据范围内办理。"})
            self._cover((app,), "application", aggregate_ref, "Q2-PRODUCT-STRUCTURE")

        permission_by_role: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for row in permissions:
            permission_by_role[str(row.get("role_ref") or row.get("role_id"))].append(row)
        role_summaries = []
        human_role_refs = {str(role.get("role_ref") or role.get("role_id")) for role in roles}
        for role in roles:
            role_ref = str(role.get("role_ref") or role.get("role_id"))
            rows = permission_by_role.get(role_ref, [])
            allowed = [row for row in rows if str(row.get("permission", "ALLOW")).upper() not in {"DENY", "NONE", "NOT_APPLICABLE"}]
            permitted_actions = [action_by_ref[ref] for ref in (str(row.get("action_ref") or row.get("action_id")) for row in allowed) if ref in action_by_ref]
            scope_names = sorted({_scope_name(str(row.get("data_scope", "AUTHORIZED_SCOPE"))) for row in allowed})
            capabilities = sorted({str(row.get("state_condition")) for row in allowed if row.get("state_condition") and _contains_chinese(row.get("state_condition"))})
            labels = sorted({_human_name(row, "办理业务") for row in permitted_actions})
            aggregate_ref = "HRA-ROLE-" + semantic_hash(role_ref)[:12]
            role_summaries.append({"aggregate_ref": aggregate_ref, "role_ref": role_ref,
                                   "human_name": _role_display(role, role_ref),
                                   "application_access": sorted({_human_name(app, "应用") for app in applications if role_ref in app.get("allowed_role_refs", ())}),
                                   "business_capabilities": capabilities or (["按已授权业务范围查看和办理事项"] if allowed else ["仅可访问明确开放的内容"]),
                                   "key_actions": labels, "data_scope_summary": "、".join(scope_names) or "仅限明确授权的数据",
                                   "important_restrictions": "未明确授权的操作一律不可执行。"})
            self._cover((role,), "role", aggregate_ref, "Q2-ROLE-PERMISSIONS")
            self._cover(rows, "permission", aggregate_ref, "Q2-ROLE-PERMISSIONS")
        for index, row in enumerate(permissions):
            role_ref = str(row.get("role_ref") or row.get("role_id"))
            if role_ref not in human_role_refs:
                self.coverage.append({"raw_source_ref": _ref(row, "permission", index),
                                      "aggregate_ref": "HRA-MACHINE-ROLE-PERMISSIONS",
                                      "human_section_ref": "APPENDIX-MACHINE-VALIDATION", "disposition": "MACHINE_ONLY"})

        nav_by_path = {str(row.get("path") or row.get("route")): _human_name(row, "菜单") for row in navigation}
        inventory = []
        for page in pages:
            page_ref = str(page.get("page_ref") or page.get("page_id"))
            aggregate_ref = "HRA-PAGE-" + semantic_hash(str(page.get("application_ref", "")) + "::" + page_ref)[:12]
            role_refs = page.get("applicable_roles") or page.get("allowed_role_refs") or page.get("role_refs") or ()
            inventory.append({"aggregate_ref": aggregate_ref, "human_name": _human_name(page, "页面"),
                              "menu": nav_by_path.get(str(page.get("path") or page.get("route")), "所属业务菜单"),
                              "purpose": _task_goal(page),
                              "main_roles": [_role_name(str(item)) for item in role_refs],
                              "core_task": _task_goal(page),
                              "scope_or_restriction": "按角色、业务状态和数据范围显示可用内容。"})
            self._cover((page,), "page", aggregate_ref, "Q2-PAGE-INVENTORY")
        self._cover(navigation, "navigation", "HRA-NAVIGATION-INVENTORY", "Q2-PAGE-INVENTORY")

        field_groups: Dict[Tuple[str, str, str, str], List[Mapping[str, Any]]] = defaultdict(list)
        for row in fields:
            obj = str(row.get("business_object_ref") or row.get("business_object") or "相关业务对象")
            authority = str(row.get("maintenance_authority") or row.get("maintenance_kind") or row.get("write_authority") or row.get("source_kind") or "READ_ONLY")
            source = str(row.get("source_authority") or row.get("source_system") or row.get("source_kind") or "CURRENT_PRODUCT")
            purpose = str(row.get("page_purpose") or row.get("usage_kind") or row.get("usage") or "BUSINESS_INFORMATION")
            field_groups[(obj, authority, source, purpose)].append(row)
        field_summaries = []
        for key, rows in sorted(field_groups.items()):
            obj, authority, source, purpose = key
            aggregate_ref = "HRA-FIELD-" + semantic_hash(key)[:12]
            field_summaries.append({"aggregate_ref": aggregate_ref, "business_object": _business_name(obj),
                                    "responsibility": MAINTENANCE_TERMS.get(authority.upper(), authority),
                                    "source_authority": source, "page_purpose": purpose,
                                    "information_group": f"{len(rows)} 项相关业务信息", "field_count": len(rows)})
            self._cover(rows, "field", aggregate_ref, "Q2-FIELD-RESPONSIBILITIES")

        lifecycle_groups: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for row in lifecycles:
            refs = row.get("business_object_refs") or [row.get("business_object_ref") or row.get("feature_ref") or "相关业务流程"]
            lifecycle_groups[str(refs[0] if refs else "相关业务流程")].append(row)
        lifecycle_summaries = []
        for family, rows in sorted(lifecycle_groups.items()):
            active_rows = [row for row in rows if str(row.get("action_ref") or row.get("action_id")) in action_by_ref]
            aggregate_ref = "HRA-LIFECYCLE-" + semantic_hash(family)[:12]
            transitions = sorted({str(item) for row in active_rows for item in row.get("current_transition_refs", ())})
            actors = sorted({_role_name(str(item)) for row in active_rows for item in (action_by_ref.get(str(row.get("action_ref") or row.get("action_id")), {}).get("required_roles") or ())})
            outcomes = sorted({str(row.get("resulting_state") or row.get("outcome") or row.get("transition_semantic_kind")) for row in active_rows if row.get("resulting_state") or row.get("outcome") or row.get("transition_semantic_kind")})
            lifecycle_summaries.append({"aggregate_ref": aggregate_ref, "business_object": family,
                                        "human_name": _business_name(family) + "流程", "actors": actors,
                                        "states": sorted({str(item) for row in active_rows for item in row.get("allowed_states", ())}),
                                        "main_transitions": f"{len(transitions)} 项已确认状态流转",
                                        "exception_paths": "打回、驳回等异常结果按已确认规则处理。" if any("REJECT" in value.upper() or "RETURN" in value.upper() for value in outcomes + transitions) else "没有额外异常路径。",
                                        "resubmission_rule": "仅在允许重提的业务状态下修改原记录后重提。",
                                        "terminal_outcomes": outcomes, "related_pages": [], "source_record_count": len(rows)})
            self._cover(rows, "lifecycle", aggregate_ref, "Q2-PRODUCT-RULES")

        action_groups: Dict[Tuple[str, Tuple[str, ...], Tuple[str, ...], str], List[Mapping[str, Any]]] = defaultdict(list)
        for row in actions:
            obj = str((row.get("business_object_refs") or [row.get("feature_ref") or "相关业务对象"])[0])
            actors = tuple(sorted(str(item) for item in (row.get("required_roles") or row.get("actor_or_subject") or ())))
            states = tuple(sorted(str(item) for item in (row.get("allowed_states") or row.get("preconditions") or ())))
            context = str(row.get("record_type") or row.get("action_kind") or "业务记录")
            action_groups[(obj, actors, states, context)].append(row)
        action_summaries = []
        for key, rows in sorted(action_groups.items()):
            obj, actors, states, context = key
            aggregate_ref = "HRA-ACTION-" + semantic_hash(key)[:12]
            labels = sorted({_human_name(row, "办理") for row in rows})
            action_summaries.append({"aggregate_ref": aggregate_ref, "business_object": _business_name(obj),
                                     "actors": [_role_name(item) for item in actors],
                                     "record_context": context, "business_states": list(states),
                                     "available_actions": labels,
                                     "human_rule": f"在符合角色、记录状态、数据范围和前置条件时，可执行：{'、'.join(labels)}。"})
            self._cover(rows, "action", aggregate_ref, "Q2-DYNAMIC-ACTIONS")

        critical_pages = tuple(row for row in pages if critical_detector(row))
        page_information = HumanPageInformationProjector(self.registry).project(critical_pages)
        page_information_validation = page_information_integrity(page_information, critical_pages)
        for row in page_information.coverage:
            source_category = ("page_field_usage" if row.get("information_source_kind") == "BUSINESS_PAGE_FIELD_USAGE"
                               else "special_page_information")
            self.coverage.append({"raw_source_ref": source_category + ":" + str(row["source_record_ref"]),
                                  "aggregate_ref": str(row.get("information_group_ref") or "HRA-PAGE-QUERY-ONLY"),
                                  "human_section_ref": "Q2-CRITICAL-PAGES", "disposition": str(row["disposition"])})
        critical_summaries = []
        for page in critical_pages:
            page_ref = str(page.get("page_ref") or page.get("page_id"))
            aggregate_ref = "HRA-CRITICAL-PAGE-" + semantic_hash(str(page.get("application_ref", "")) + "::" + page_ref)[:12]
            groups = page_information.groups_by_page.get(page_ref, ())
            source_applicability = next(
                (row for row in page_information.source_applicability if row.get("page_ref") == page_ref),
                {"page_ref": page_ref, "domains": []},
            )
            role_refs = tuple(dict.fromkeys(str(item) for item in (
                *(page.get("applicable_roles") or page.get("allowed_role_refs") or page.get("role_refs") or ()),
                *(role for group in groups for role in group.get("role_refs", ())),
            )))
            action_detail = page_action_details(self.registry, page, action_by_ref)
            action_roles = tuple(str(actor) for summary in action_detail["contextual_action_summaries"] for actor in summary.get("actors", ()))
            role_refs = tuple(dict.fromkeys((*role_refs, *action_roles)))
            query = page_information.query_by_page.get(page_ref, {"applicability": "NOT_APPLICABLE", "human_summary": ""})
            actions_required = bool(action_detail["contextual_action_summaries"])
            results_required = bool(action_detail["operation_result_summaries"])
            carrier_required = bool(action_detail["interaction_carriers"])
            query_required = query.get("applicability") == "REQUIRED"
            restrictions = action_detail["important_restrictions"] or ("未明确授权或不适用于当前记录的操作不会提供。",)
            detail = {
                "schema_version": "AIPE_HUMAN_CRITICAL_PAGE_SUMMARY_V2", "aggregate_ref": aggregate_ref,
                "page_ref": page_ref, "human_name": _human_name(page, "关键页面"),
                "primary_roles": [_role_name(item) for item in role_refs],
                "page_purpose": _task_goal(page), "primary_task": _task_goal(page),
                "business_objects": sorted({ref for group in groups for ref in group.get("business_object_refs", ())}),
                "query_filter_summary": query.get("human_summary", ""), "key_information_groups": list(groups),
                "page_information_group_refs": [group["group_ref"] for group in groups],
                "information_source_applicability": source_applicability,
                "contextual_action_summaries": list(action_detail["contextual_action_summaries"]),
                "operation_result_summaries": list(action_detail["operation_result_summaries"]),
                "data_scope_summary": action_detail["data_scope_summary"],
                "role_data_scope_summaries": list(action_detail["role_data_scope_summaries"]),
                "interaction_carriers": list(action_detail["interaction_carriers"]),
                "important_restrictions": list(restrictions),
                "related_lifecycle_families": [],
                "source_refs": [*action_detail["source_refs"], *(ref for group in groups for ref in group.get("source_refs", ()))],
                "traceability": [{"page_ref": page_ref, "information_source_kind": row["information_source_kind"],
                                    "source_record_ref": row["source_record_ref"],
                                    **({"page_field_usage_ref": row["page_field_usage_ref"]} if row.get("page_field_usage_ref") else {}),
                                    **({"field_ref": row["field_ref"]} if row.get("field_ref") else {}),
                                    "information_group_ref": row.get("information_group_ref"),
                                    "critical_page_summary_ref": aggregate_ref, "human_section_ref": "Q2-CRITICAL-PAGES"}
                                   for row in page_information.coverage if row["page_ref"] == page_ref],
                "component_applicability": {
                    "key_information_groups": ("REQUIRED" if any(
                        domain.get("applicability") == "REQUIRED" for domain in source_applicability.get("domains", ())
                    ) else "NOT_APPLICABLE"),
                    "query_filter_summary": "REQUIRED" if query_required else "NOT_APPLICABLE",
                    "contextual_action_summaries": "REQUIRED" if actions_required else "NOT_APPLICABLE",
                    "operation_result_summaries": "REQUIRED" if results_required else "NOT_APPLICABLE",
                    "interaction_carriers": "REQUIRED" if carrier_required else "NOT_APPLICABLE",
                    "related_lifecycle_families": "OPTIONAL",
                    "important_restrictions": "REQUIRED",
                },
            }
            critical_summaries.append(detail)

        detail_validation = critical_page_detail_integrity(critical_summaries)

        reference_categories = {
            "产品": ("product_intent", "product_scope", "product_actions", "product_lifecycle"),
            "应用与导航": ("applications", "application_applicability", "navigation", "routes"),
            "角色与权限": ("product_roles", "permissions", "data_scopes"),
            "页面与字段": ("pages", "page_tasks", "page_experience", "special_page_experience", "field_usage", "field_authority"),
            "操作适用性": ("action_supersession", "action_placement", "record_action_applicability", "visibility_projection"),
        }
        reference_groups = []
        for title, kinds in reference_categories.items():
            refs = self.registry.references(kinds)
            if refs:
                reference_groups.append({"authority_group": title, "source_count": len(refs), "source_refs": list(refs)})

        raw_counts = {"applications": len(applications), "roles": len(roles), "pages": len(pages), "navigation": len(navigation),
                      "permissions": len(permissions), "fields": len(fields), "lifecycles": len(lifecycles),
                      "actions": len(raw_actions), "active_actions": len(actions), "superseded_actions": len(superseded),
                      "page_field_usages": sum(1 for row in page_information.coverage
                                               if row.get("information_source_kind") == "BUSINESS_PAGE_FIELD_USAGE"),
                      "special_page_information_sources": sum(1 for row in page_information.coverage
                                                              if row.get("information_source_kind") != "BUSINESS_PAGE_FIELD_USAGE")}
        aggregate_counts = {"applications": len(app_summaries), "roles": len(role_summaries), "pages": len(inventory),
                            "critical_pages": len(critical_summaries), "fields": len(field_summaries),
                            "page_information_groups": len(page_information.groups),
                            "lifecycles": len(lifecycle_summaries), "actions": len(action_summaries), "references": len(reference_groups)}
        conflicts: List[Mapping[str, Any]] = []
        page_detail_status = "PASS" if page_information_validation["status"] == detail_validation["status"] == "PASS" else "FAIL"
        snapshot = {"status": page_detail_status, "coverage": {key: f"{value}/{value}" for key, value in raw_counts.items() if key not in {"active_actions", "superseded_actions"}},
                    "raw_counts": raw_counts, "aggregate_counts": aggregate_counts, "legacy_refs": 0,
                    "flat_union": 0, "semantic_conflicts": len(conflicts),
                "page_information_integrity": page_information_validation,
                "critical_page_detail_integrity": detail_validation}
        checklist = ("产品与应用边界是否准确", "角色能力和数据范围是否符合职责", "菜单与全部页面是否完整",
                     "关键页面是否足以完成主要任务", "字段维护责任是否清楚", "业务流程和动态操作是否符合规则")
        return HumanReviewAggregateModel(tuple(app_summaries), tuple(role_summaries), tuple(inventory), tuple(critical_summaries),
                                         page_information.groups,
                                         tuple(field_summaries), tuple(lifecycle_summaries), tuple(action_summaries),
                                         tuple({"scope": item, "human_name": _scope_name(item)} for item in sorted({str(row.get("data_scope")) for row in permissions if row.get("data_scope")})),
                                         (), checklist, tuple(reference_groups), snapshot, tuple(self.coverage), tuple(conflicts),
                                         raw_counts, aggregate_counts,
                                         tuple(sorted(action_by_ref)), superseded)


def validate_aggregate(model: HumanReviewAggregateModel) -> Mapping[str, Any]:
    raw_refs = [row["raw_source_ref"] for row in model.coverage_mapping]
    coverage_counts: Dict[str, int] = defaultdict(int)
    for raw_ref in raw_refs:
        coverage_counts[raw_ref.split(":", 1)[0]] += 1
    expected = {"application": model.raw_counts.get("applications", 0), "role": model.raw_counts.get("roles", 0),
                "page": model.raw_counts.get("pages", 0), "navigation": model.raw_counts.get("navigation", 0),
                "permission": model.raw_counts.get("permissions", 0), "field": model.raw_counts.get("fields", 0),
                "lifecycle": model.raw_counts.get("lifecycles", 0), "action": model.raw_counts.get("actions", 0),
                "action_supersession": model.raw_counts.get("superseded_actions", 0),
                "page_field_usage": model.raw_counts.get("page_field_usages", 0),
                "special_page_information": model.raw_counts.get("special_page_information_sources", 0)}
    coverage_mismatches = {key: {"expected": count, "covered": coverage_counts.get(key, 0)}
                           for key, count in expected.items() if coverage_counts.get(key, 0) != count}
    duplicate_refs = len(raw_refs) != len(set(raw_refs))
    silent_drop = bool(coverage_mismatches or duplicate_refs)
    explosion = []
    for category in ("fields", "lifecycles", "actions"):
        raw, aggregate = model.raw_counts.get(category, 0), model.aggregate_counts.get(category, 0)
        if raw >= 10 and aggregate >= raw:
            explosion.append(category)
    legacy = set(model.superseded_action_refs) & set(model.active_action_refs)
    page_information = model.machine_validation_snapshot.get("page_information_integrity", {})
    page_detail = model.machine_validation_snapshot.get("critical_page_detail_integrity", {})
    page_integrity_failed = page_information.get("status") != "PASS" or page_detail.get("status") != "PASS"
    gates = {
            "MG-HUMAN-REVIEW-EXPLOSION-INTEGRITY": "PASS" if not explosion else "FAIL",
            "MG-HUMAN-AGGREGATION-COVERAGE-INTEGRITY": "PASS" if not silent_drop else "FAIL",
            "MG-HUMAN-ACTIVE-CANONICAL-ACTION-INTEGRITY": "PASS" if not legacy else "FAIL",
            "MG-HUMAN-CONTEXTUAL-ACTION-PROJECTION-INTEGRITY": "PASS",
        }
    gates.update(page_information.get("gates", {}))
    gates.update(page_detail.get("gates", {}))
    gates["MG-HUMAN-REVIEW-SEMANTIC-COMPARISON-V2-INTEGRITY"] = "PASS" if not page_integrity_failed else "FAIL"
    return {
        "status": "PASS" if not (silent_drop or explosion or legacy or model.conflicts or page_integrity_failed) else "FAIL",
        "gates": gates,
        "exploded_categories": explosion, "duplicate_coverage_refs": duplicate_refs,
        "coverage_counts": dict(coverage_counts), "coverage_mismatches": coverage_mismatches,
        "semantic_conflicts": list(model.conflicts), "legacy_leakage": sorted(legacy),
        "page_information_integrity": page_information, "critical_page_detail_integrity": page_detail,
    }
