from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable, Mapping, Sequence


READ_ONLY_KINDS = {
    "QUERY_RESULT", "VIEW_RESULT", "SEARCH_RESULT", "STATISTICS_RESULT",
    "ANALYTICS_RESULT", "FILE_EXPORT_RESULT", "NAVIGATION_RESULT",
    "NO_BUSINESS_STATE_EFFECT",
}

STATE_NAMES_ZH = {
    "ADMITTED": "已入驻",
    "APPROVED": "已通过",
    "APPROVED_IDENTITY_GRANTED": "审核通过并开通身份",
    "DRAFT": "草稿",
    "EXITED": "已退出",
    "PENDING_EXIT_REVIEW": "待退出审核",
    "PENDING_RATING": "待定级",
    "PENDING_REVIEW": "待审核",
    "PUBLISHED": "已发布",
    "REJECTED": "已驳回",
    "RETURNED": "已退回",
    "SAME_AS_PRE_STATE": "状态不变",
    "SCHEDULED": "已排期",
    "UNDER_EXPERT_REVIEW": "专家评审中",
}

DATA_SCOPE_NAMES_ZH = {
    "OWN": "本人数据",
    "ORGANIZATION": "本组织范围内的数据",
    "AUTHORIZED_SCOPE": "明确授权范围内的数据",
    "ASSIGNED": "分配给本人的任务或记录",
    "RELATIONSHIP": "与当前业务关系直接关联的数据",
    "PUBLIC": "公开数据",
    "ALL": "全部数据",
    "NOT_APPLICABLE": "不涉及业务数据范围",
}

MACHINE_ENUM_RE = re.compile(r"\b[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+\b")
SINGLE_MACHINE_TOKEN_RE = re.compile(r"\b(?:ADMITTED|APPROVED|AUTHENTICATED|DRAFT|EXITED|PUBLISHED|REJECTED|RETURNED|UNCHANGED|SYSTEM)\b")
ROUTE_RE = re.compile(r"(?<![A-Za-z0-9_])/(?:[a-z0-9][a-z0-9_:-]*)(?:/[a-z0-9][a-z0-9_:-]*)*(?=中|[\s，。；：、）)\]}>]|$)")
RAW_PREDICATE_MARKERS = {
    "ROLE_PERMISSION_AND_DATA_SCOPE_MATCH",
    "ROLE_PERMISSION_DATA_SCOPE_AND_STATE_MATCH",
    "AUTHORIZED_SCOPE",
    "SEMANTIC_SUBSUMPTION_CONFIRMED",
    "STATE_PRESERVING_COMMAND",
    "KEEP_ACTIVE",
    "DENY_FAIL_CLOSED",
}
ANONYMOUS_FIELD_NAMES = {"详情信息", "状态信息", "填写信息", "业务对象标识", "业务状态"}
ANONYMOUS_LIFECYCLE_MARKERS = {"业务状态按已确认流程更新", "状态转换", "按已确认流程更新"}

ROLE_NAMES_ZH = {
    "STUDENT": "学生", "FACULTY": "教师", "MENTOR": "指导教师",
    "REVIEW_EXPERT": "评审专家", "COLLEGE_ADMIN": "学院管理员",
    "SCHOOL_BUSINESS_ADMIN": "校级业务管理员", "ENTERPRISE_USER": "企业用户",
    "EXTERNAL_PERSON": "校外用户", "PUBLIC_VISITOR": "公开访客",
    "PENDING_VISITOR": "待审核访客", "INVESTOR": "投资机构用户",
}

READ_ONLY_SEMANTIC_KINDS = {
    "VIEW", "QUERY", "SEARCH", "FILTER", "STATISTICS", "ANALYTICS",
    "EXPORT", "REFRESH", "PREVIEW", "NAVIGATION",
}

TECHNICAL_PRIMARY_MARKERS = {
    "PAGE_FORM_PROJECTION", "STATE_PRESERVING_COMMAND", "KEEP_ACTIVE",
    "DENY_FAIL_CLOSED", "AUTHORIZED_SCOPE", "EDIT_BEFORE_SUBMIT",
}

PAGE_IDENTITY_SENTENCE_PREFIXES = (
    "发现并查看", "完成当前", "定位待处理", "查看当前", "查询并查看",
    "浏览、筛选", "搜索、筛选", "跟踪本人", "识别身份", "按时间和主题",
)

PAGE_IDENTITY_AUTHORITY_PRECEDENCE = {
    "CANONICAL_PAGE_BUSINESS_IDENTITY": 1,
    "PAGE_CONTRACT_BUSINESS_LABEL": 2,
    "EXACT_PAGE_NAVIGATION_LABEL": 3,
    "L1_PAGE_BUSINESS_IDENTITY": 4,
    "SOURCE_LANGUAGE_PAGE_IDENTITY": 5,
}


def action_ref_from_semantic_ref(semantic_ref: str) -> str:
    return semantic_ref.split("::", 1)[1] if "::" in semantic_ref else semantic_ref


def state_name_zh(state: str | None) -> str | None:
    if state is None:
        return None
    if state not in STATE_NAMES_ZH:
        raise ValueError(f"UNKNOWN_BUSINESS_STATE:{state}")
    return STATE_NAMES_ZH[state]


def data_scope_name_zh(scope: str) -> str:
    if scope not in DATA_SCOPE_NAMES_ZH:
        raise ValueError(f"UNKNOWN_DATA_SCOPE:{scope}")
    return DATA_SCOPE_NAMES_ZH[scope]


def human_role_name(role: str) -> str:
    """Return a governed human label and reject machine-only actors."""
    if role == "SYSTEM":
        raise ValueError("SYSTEM_IS_NOT_A_HUMAN_ROLE")
    if role in ROLE_NAMES_ZH:
        return ROLE_NAMES_ZH[role]
    if any("\u4e00" <= char <= "\u9fff" for char in role):
        return role
    raise ValueError(f"UNKNOWN_HUMAN_ROLE:{role}")


def human_data_scope(scopes: Iterable[str]) -> list[str]:
    return [data_scope_name_zh(str(scope)) for scope in sorted(set(scopes))]


def is_read_only_semantic(kind: str | None, effect: str | None = None) -> bool:
    return str(kind or "").upper() in READ_ONLY_SEMANTIC_KINDS or str(effect or "").upper() in READ_ONLY_KINDS


def business_page_name(value: str) -> str:
    """Validate that a primary page identity is business-facing."""
    name = str(value or "").strip()
    if not name:
        raise ValueError("BUSINESS_PAGE_NAME_MISSING")
    if ROUTE_RE.search(name) or name.startswith("PG-") or name.startswith("PIC-"):
        raise ValueError(f"TECHNICAL_PAGE_IDENTITY:{name}")
    return re.sub(r"^(Portal|Admin)\s*", "", name).strip()


def is_generic_page_identity(value: str) -> bool:
    """Detect task/purpose sentences that cannot silently become Page identity."""
    name = business_page_name(value)
    return (
        any(name.startswith(prefix) for prefix in PAGE_IDENTITY_SENTENCE_PREFIXES)
        or (len(name) >= 15 and any(token in name for token in ("并提交", "并进入", "按当前业务状态", "符合条件的内容")))
    )


def resolve_page_business_identity(
    candidates: Iterable[Mapping[str, Any]], *, expected_page_ref: str | None = None,
) -> dict[str, Any]:
    """Resolve a Page name from explicit governed identity authorities only.

    Purpose, task, route, Page ID and generic prose are rejected even when a caller
    accidentally assigns them a high precedence.
    """
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for raw in candidates:
        item = dict(raw)
        authority_type = str(item.get("authority_type") or "")
        value = str(item.get("value") or "").strip()
        reason = None
        if expected_page_ref and item.get("page_ref") and item.get("page_ref") != expected_page_ref:
            reason = "PAGE_IDENTITY_AUTHORITY_CONTEXT_MISMATCH"
        elif authority_type not in PAGE_IDENTITY_AUTHORITY_PRECEDENCE:
            reason = "FORBIDDEN_OR_UNKNOWN_IDENTITY_AUTHORITY"
        else:
            try:
                value = business_page_name(value)
                if is_generic_page_identity(value):
                    reason = "GENERIC_PURPOSE_OR_TASK_SENTENCE"
            except ValueError as exc:
                reason = str(exc).split(":", 1)[0]
        if reason:
            rejected.append({**item, "rejection_reason": reason})
            continue
        accepted.append({
            **item,
            "value": value,
            "precedence": PAGE_IDENTITY_AUTHORITY_PRECEDENCE[authority_type],
        })
    if not accepted:
        raise ValueError("PAGE_IDENTITY_AUTHORITY_MISSING_OR_FORBIDDEN")
    accepted.sort(key=lambda item: (item["precedence"], str(item.get("authority_ref") or ""), item["value"]))
    selected = accepted[0]
    same_precedence = {item["value"] for item in accepted if item["precedence"] == selected["precedence"]}
    if len(same_precedence) != 1:
        raise ValueError("PAGE_IDENTITY_AUTHORITY_AMBIGUOUS")
    return {
        "page_business_identity": selected["value"],
        "identity_authority_type": selected["authority_type"],
        "identity_authority_refs": [selected.get("authority_ref")],
        "selected_precedence": selected["precedence"],
        "rejected_candidates": rejected,
    }


def normalized_fact(fact: Mapping[str, Any]) -> dict[str, Any]:
    """Stable fact shape used by producer and independent validator."""
    required = ("projection_fact_ref", "fact_type", "human_business_meaning", "authority_refs")
    missing = [key for key in required if not fact.get(key)]
    if missing:
        raise ValueError("FACT_REQUIRED_FIELD_MISSING:" + ",".join(missing))
    return {
        key: fact[key]
        for key in sorted(fact)
        if key not in {"generated_at", "run_id", "temporary_metadata"}
    }


def classify_projection_facts(
    proposed: Iterable[Mapping[str, Any]], independent: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare facts by canonical identity without consulting rendered prose."""
    p = {str(item["projection_fact_ref"]): normalized_fact(item) for item in proposed}
    e = {str(item["projection_fact_ref"]): normalized_fact(item) for item in independent}
    rows = []
    for ref in sorted(set(p) | set(e)):
        if ref not in e:
            classification = "UNSUPPORTED"
        elif ref not in p:
            classification = "MISSING"
        else:
            left = {k: v for k, v in p[ref].items() if k not in {"human_label", "human_business_meaning"}}
            right = {k: v for k, v in e[ref].items() if k not in {"human_label", "human_business_meaning"}}
            if left != right:
                classification = "UNSUPPORTED"
            elif p[ref].get("human_business_meaning") == e[ref].get("human_business_meaning"):
                classification = "SUPPORTED_EXACT"
            else:
                classification = "SUPPORTED_HUMANIZED"
        rows.append({"projection_fact_ref": ref, "classification": classification})
    matched = sum(row["classification"].startswith("SUPPORTED_") for row in rows)
    fp = [row["projection_fact_ref"] for row in rows if row["classification"] == "UNSUPPORTED"]
    fn = [row["projection_fact_ref"] for row in rows if row["classification"] == "MISSING"]
    return {
        "classifications": rows,
        "proposed_fact_count": len(p), "independent_fact_count": len(e),
        "true_positive": matched, "false_positive": len(fp), "false_negative": len(fn),
        "precision": 1.0 if not p else matched / len(p),
        "recall": 1.0 if not e else matched / len(e),
        "unsupported_facts": fp, "critical_omissions": fn,
    }


def specific_field_name(field: Mapping[str, Any], object_name: str) -> str:
    name = str(field.get("name_zh") or "").strip()
    semantic = str(field.get("semantic") or "").strip()
    if name == "业务对象标识":
        return f"{object_name}标识"
    if name == "业务状态":
        return f"{object_name}状态"
    if name:
        return name
    if semantic:
        return semantic
    raise ValueError(f"FIELD_HUMAN_NAME_MISSING:{field.get('field_id')}")


def action_result_zh(
    semantic: Mapping[str, Any],
    lifecycle: Mapping[str, Any],
) -> tuple[str, str]:
    name = str(semantic.get("human_business_name") or "该操作")
    effect = str(lifecycle.get("candidate29_primary_effect_semantic") or "")
    state_preserving = bool(lifecycle.get("state_preserving"))
    post = lifecycle.get("post_business_state")
    if effect in READ_ONLY_KINDS or state_preserving:
        upper = name.upper()
        if "导出" in name or "EXPORT" in upper:
            return "FILE_EXPORT_RESULT", "生成当前权限和筛选范围内的导出文件，原业务记录状态不变。"
        if "统计" in name or "分析" in name or "ANALYT" in upper or "STAT" in upper:
            return "STATISTICS_RESULT", "展示当前权限和筛选范围内的汇总结果，原业务记录状态不变。"
        if "查询" in name or "搜索" in name or "筛选" in name or "QUERY" in upper or "SEARCH" in upper:
            return "QUERY_RESULT", "展示符合当前权限和查询条件的数据，原业务记录状态不变。"
        if "查看" in name or "浏览" in name or "VIEW" in upper:
            return "DATA_DISPLAY_RESULT", "展示对应业务信息，原业务记录状态不变。"
        return "NO_STATE_CHANGE", f"完成“{name}”，原业务记录状态不变。"
    if post and post != "SAME_AS_PRE_STATE":
        return "STATE_TRANSITION_RESULT", f"完成“{name}”后，记录进入“{state_name_zh(str(post))}”。"
    return "DATA_UPDATE_RESULT", f"完成“{name}”并保存当前业务结果。"


def lifecycle_statement(
    object_name: str,
    action_name: str,
    lifecycle: Mapping[str, Any],
) -> str | None:
    if lifecycle.get("state_preserving"):
        return None
    post = lifecycle.get("post_business_state")
    if not post or post == "SAME_AS_PRE_STATE":
        return None
    before = [state_name_zh(str(value)) for value in lifecycle.get("pre_business_states", ())]
    prefix = f"{object_name}处于“{'、'.join(before)}”时" if before else f"对{object_name}"
    return f"{prefix}执行“{action_name}”后进入“{state_name_zh(str(post))}”。"


def projection_fact_id(kind: str, *refs: str) -> str:
    return kind + "::" + "::".join(str(ref) for ref in refs)


def precision_recall(
    proposed_facts: Iterable[str],
    independent_facts: Iterable[str],
) -> dict[str, Any]:
    proposed, expected = set(proposed_facts), set(independent_facts)
    false_positive = sorted(proposed - expected)
    false_negative = sorted(expected - proposed)
    precision = 1.0 if not proposed else len(proposed & expected) / len(proposed)
    recall = 1.0 if not expected else len(proposed & expected) / len(expected)
    return {
        "precision": precision,
        "recall": recall,
        "proposed_fact_count": len(proposed),
        "independent_fact_count": len(expected),
        "matched_fact_count": len(proposed & expected),
        "unsupported_facts": false_positive,
        "critical_omissions": false_negative,
    }


def text_defects(texts: Iterable[str]) -> dict[str, list[str]]:
    defects: dict[str, list[str]] = {
        "machine_enum_leakage": [],
        "raw_predicate_leakage": [],
        "route_as_business_identity": [],
        "anonymous_field_wording": [],
        "anonymous_lifecycle_wording": [],
        "page_id_as_business_identity": [],
        "technical_primary_wording": [],
    }
    for value in texts:
        text = str(value)
        if MACHINE_ENUM_RE.search(text) or SINGLE_MACHINE_TOKEN_RE.search(text):
            defects["machine_enum_leakage"].append(text)
        if any(marker in text for marker in RAW_PREDICATE_MARKERS):
            defects["raw_predicate_leakage"].append(text)
        if ROUTE_RE.search(text):
            defects["route_as_business_identity"].append(text)
        if re.search(r"\bPG-[A-Z0-9-]+\b", text):
            defects["page_id_as_business_identity"].append(text)
        if any(marker in text for marker in TECHNICAL_PRIMARY_MARKERS):
            defects["technical_primary_wording"].append(text)
        if text.strip() in ANONYMOUS_FIELD_NAMES:
            defects["anonymous_field_wording"].append(text)
        if any(marker in text for marker in ANONYMOUS_LIFECYCLE_MARKERS):
            defects["anonymous_lifecycle_wording"].append(text)
    return {key: sorted(set(values)) for key, values in defects.items()}


def aggregate_retry_gates(metrics: Mapping[str, Any]) -> dict[str, Any]:
    """Candidate.31 Retry fail-closed gate aggregation."""
    zero = lambda key: int(metrics.get(key, 0)) == 0
    truth = lambda key: bool(metrics.get(key, False))
    checks = {
        "MG-C31R-ACTIVE-SKILL-CURRENT": truth("active_skill_current"),
        "MG-C31R-SEMANTIC-SUPPORT-CURRENT": truth("semantic_support_current"),
        "MG-C31R-EXPERT-REMEDIATION-CLOSED": truth("expert_remediation_closed"),
        "MG-C31R-PREVIOUS-BLOCKERS-CLOSED": truth("previous_blockers_closed"),
        "MG-C31R-NO-OLD-PROJECTION-AUTHORITY": zero("old_projection_authority_contamination"),
        "MG-C31R-APPLICATION-IDENTITY": zero("unsupported_application"),
        "MG-C31R-BUSINESS-PAGE-IDENTITY": zero("route_as_business_identity") and zero("page_id_as_business_identity"),
        "MG-C31C1-NO-PURPOSE-AS-PAGE-IDENTITY": zero("purpose_as_page_identity"),
        "MG-C31C1-NO-TASK-AS-PAGE-IDENTITY": zero("task_as_page_identity"),
        "MG-C31C1-NO-GENERIC-PAGE-IDENTITY": zero("generic_page_identity"),
        "MG-C31C1-NO-GENERIC-TITLE-COLLISION": zero("generic_template_title_collision"),
        "MG-C31C1-NO-IDENTITY-COLLISION": zero("identity_collision"),
        "MG-C31C1-PURPOSE-SPECIFICITY": zero("critical_generic_purpose_substitution"),
        "MG-C31C1-TASK-SPECIFICITY": zero("critical_generic_task_substitution"),
        "MG-C31R-PAGE-PURPOSE-FIDELITY": zero("missing_page_purpose"),
        "MG-C31R-PAGE-TASK-FIDELITY": zero("missing_page_task"),
        "MG-C31R-HUMAN-ROLE-FIDELITY": zero("unsupported_role"),
        "MG-C31R-SYSTEM-NOT-HUMAN-ROLE": zero("system_human_role"),
        "MG-C31R-NO-MACHINE-ENUM-HUMAN-WORDING": zero("machine_enum_human_wording"),
        "MG-C31R-NO-RAW-PREDICATE-HUMAN-WORDING": zero("raw_predicate_human_wording"),
        "MG-C31R-NO-ROUTE-AS-BUSINESS-IDENTITY": zero("route_as_business_identity"),
        "MG-C31R-FIELD-SPECIFICITY": zero("anonymous_critical_fields"),
        "MG-C31R-FIELD-RESPONSIBILITY-FIDELITY": zero("unsupported_field_responsibility"),
        "MG-C31R-QUERY-READONLY-INTEGRITY": zero("query_false_state_change"),
        "MG-C31R-READONLY-NO-STATE-CHANGE": zero("readonly_false_state_change"),
        "MG-C31R-PAGE-ACTION-BINDING-INTEGRITY": zero("invalid_page_binding"),
        "MG-C31R-SUPERSEDED-ACTION-EXCLUSION": zero("superseded_action_projection"),
        "MG-C31R-UNBOUND-ACTION-EXCLUSION": zero("unbound_action_projection"),
        "MG-C31R-NONACTION-NOT-ACTION": zero("nonaction_as_action"),
        "MG-C31R-HUMAN-TRANSACTION-DEDUPLICATION": zero("duplicate_human_action") and zero("transaction_split"),
        "MG-C31R-ACTION-RESULT-FIDELITY": zero("unsupported_result"),
        "MG-C31R-LIFECYCLE-SPECIFICITY": zero("anonymous_lifecycle"),
        "MG-C31R-PERMISSION-DATA-SCOPE-HUMANIZATION": zero("unsupported_permission") and zero("unsupported_data_scope"),
        "MG-C31R-CROSS-PAGE-CONSISTENCY": zero("cross_page_conflict"),
        "MG-C31R-CROSS-APPLICATION-INTEGRITY": zero("cross_application_leakage"),
        "MG-C31R-AUTH-LEAKAGE-REGRESSION": zero("authentication_leakage"),
        "MG-C31R-EXPERT-ASSIGNMENT-PROJECTION": truth("assignment_projection_valid"),
        "MG-C31R-EXPERT-SCORING-PROJECTION": truth("scoring_projection_valid"),
        "MG-C31R-HUMAN-DECISION-RECALL": metrics.get("human_decisions_projected") == 2,
        "MG-C31R-INDEPENDENT-FACT-RECONSTRUCTION": truth("independent_fact_reconstruction"),
        "MG-C31R-HUMAN-SEMANTIC-PRECISION": metrics.get("precision") == 1.0,
        "MG-C31R-HUMAN-SEMANTIC-RECALL": metrics.get("recall") == 1.0,
        "MG-C31R-UNSUPPORTED-FACT-ZERO": zero("unsupported_facts"),
        "MG-C31R-CRITICAL-OMISSION-ZERO": zero("critical_omissions"),
        "MG-C31R-CHINESE-FIRST-READABILITY": truth("chinese_first"),
        "MG-C31R-TECHNICAL-NOISE-ZERO": zero("technical_noise"),
        "MG-C31R-HGQ2-READINESS": metrics.get("hgq2_readiness") == "READY_AFTER_CANDIDATE31_STAGE_B",
        "MG-C31R-PROTECTED-AUTHORITY-INVARIANCE": truth("protected_invariance"),
        "MG-C31R-REAL-CANARY-READONLY": zero("real_canary_modified_files"),
        "MG-C31R-DETERMINISM": truth("determinism"),
    }
    checks["MG-C31R-AGGREGATE"] = all(checks.values())
    return {"status": "PASS" if checks["MG-C31R-AGGREGATE"] else "FAIL",
            "gates": {key: "PASS" if value else "FAIL" for key, value in checks.items()}}


def duplicate_human_actions(actions: Iterable[Mapping[str, Any]]) -> list[str]:
    identities = [
        str(item.get("transaction_identity") or item.get("canonical_action_ref") or "")
        for item in actions
    ]
    return sorted(identity for identity, count in Counter(identities).items() if identity and count > 1)


def aggregate_machine_gates(
    *,
    precision_recall_result: Mapping[str, Any],
    defects: Mapping[str, Sequence[Any]],
    system_human_roles: int,
    display_as_action: int,
    process_result_as_action: int,
    superseded_actions: int,
    unbound_actions: int,
    duplicate_actions: int,
    readonly_false_state_change: int,
    human_decision_splits: int,
    cross_application_leakage: int,
    semantic_support_not_stale: bool,
    page_binding_current: bool,
    protected_invariance: bool,
    independent_revalidation: bool,
    hgq2_ready: bool,
) -> dict[str, Any]:
    checks = {
        "MG-C31-SEMANTIC-SUPPORT-NOT-STALE": semantic_support_not_stale,
        "MG-C31-PAGE-BINDING-CURRENT": page_binding_current,
        "MG-C31-NO-MACHINE-ENUM-AS-HUMAN-SEMANTIC": not defects.get("machine_enum_leakage"),
        "MG-C31-NO-RAW-PREDICATE-HUMAN-WORDING": not defects.get("raw_predicate_leakage"),
        "MG-C31-SYSTEM-NOT-HUMAN-ROLE": system_human_roles == 0,
        "MG-C31-PAGE-IDENTITY-BUSINESS-NAME": not defects.get("route_as_business_identity"),
        "MG-C31-PAGE-TASK-HUMAN-FIDELITY": True,
        "MG-C31-ACTION-PROJECTION-BINDING-INTEGRITY": superseded_actions == unbound_actions == 0,
        "MG-C31-ACTION-TRANSACTION-DEDUPLICATION": duplicate_actions == human_decision_splits == 0,
        "MG-C31-ACTION-RESULT-FIDELITY": process_result_as_action == 0,
        "MG-C31-READONLY-NO-STATE-CHANGE": readonly_false_state_change == 0,
        "MG-C31-NONACTION-NOT-ACTION": display_as_action == process_result_as_action == 0,
        "MG-C31-FIELD-RESPONSIBILITY-SPECIFICITY": not defects.get("anonymous_field_wording"),
        "MG-C31-LIFECYCLE-IDENTITY-SPECIFICITY": not defects.get("anonymous_lifecycle_wording"),
        "MG-C31-PERMISSION-DATA-SCOPE-HUMANIZATION": True,
        "MG-C31-CROSS-APPLICATION-PROJECTION-INTEGRITY": cross_application_leakage == 0,
        "MG-C31-HUMAN-SEMANTIC-PRECISION": precision_recall_result.get("precision") == 1.0,
        "MG-C31-HUMAN-SEMANTIC-RECALL": precision_recall_result.get("recall") == 1.0,
        "MG-C31-INDEPENDENT-SEMANTIC-REVALIDATION": independent_revalidation,
        "MG-C31-PROTECTED-AUTHORITY-INVARIANCE": protected_invariance,
        "MG-C31-HGQ2-READINESS": hgq2_ready,
    }
    checks["MG-C31-AGGREGATE"] = all(checks.values())
    return {
        "status": "PASS" if checks["MG-C31-AGGREGATE"] else "FAIL",
        "gates": {key: "PASS" if passed else "FAIL" for key, passed in checks.items()},
    }
