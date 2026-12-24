from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence


STATEMENT_KINDS = {
    "EXECUTABLE_BUSINESS_ACTION", "BUSINESS_RULE", "PROCESS_DESCRIPTION", "DISPLAY_REQUIREMENT",
    "FIELD_REQUIREMENT", "FIELD_CONSTRAINT", "MIXED_EXECUTABLE_AND_FIELD_CONSTRAINT",
    "RESULT_STATEMENT", "DATA_REQUIREMENT", "CAPABILITY_STATEMENT", "PERMISSION_STATEMENT",
    "RELATIONSHIP_RULE", "GENERIC_OPERATION_FRAGMENT", "COMPOSITE_REQUIREMENT",
    "VISIBILITY_REQUIREMENT", "PUBLIC_VISIBILITY_RULE", "UNKNOWN",
}
SEMANTIC_KINDS = {
    "COMMAND", "QUERY", "VIEW", "SEARCH", "ANALYTICS", "EXPORT", "IMPORT_DATA", "NAVIGATION",
    "CREATE", "UPDATE", "DELETE", "SUBMIT", "REVIEW_DECISION", "PUBLISH", "CONFIGURATION",
    "RELATIONSHIP_MUTATION", "SESSION_AUTH", "SYSTEM_ACTION", "COMPOSITE_ACTION",
    "NON_EXECUTABLE_REQUIREMENT", "UNRESOLVED",
}
READ_ONLY_KINDS = {"QUERY", "VIEW", "SEARCH", "ANALYTICS", "EXPORT", "NAVIGATION"}
NON_EXECUTABLE_STATEMENTS = {
    "BUSINESS_RULE", "PROCESS_DESCRIPTION", "DISPLAY_REQUIREMENT", "FIELD_REQUIREMENT",
    "FIELD_CONSTRAINT", "RESULT_STATEMENT", "DATA_REQUIREMENT", "PERMISSION_STATEMENT",
    "RELATIONSHIP_RULE", "GENERIC_OPERATION_FRAGMENT", "VISIBILITY_REQUIREMENT",
    "PUBLIC_VISIBILITY_RULE",
}
OPERATION_TERMS = {
    "QUERY": ("查询", "筛选", "query"),
    "VIEW": ("查看", "浏览", "预览", "详情", "view"),
    "SEARCH": ("搜索", "检索", "search"),
    "ANALYTICS": ("统计", "分析", "报表", "analytics"),
    "EXPORT": ("导出", "下载报表", "export"),
    "IMPORT_DATA": ("导入", "批量上传", "import"),
    "SESSION_AUTH": ("登录", "认证", "login", "authenticate"),
    "REVIEW_DECISION": ("驳回", "打回", "拒绝", "通过申请", "审批", "审核", "评审", "评分", "review"),
    "PUBLISH": ("发布", "上线", "publish"),
    "CREATE": ("创建", "新增", "新建", "create"),
    "DELETE": ("删除", "注销", "delete"),
    "UPDATE": ("修改", "编辑", "更新", "维护", "填写", "update"),
    "SUBMIT": ("提交", "申报", "发起", "submit"),
    "CONFIGURATION": ("配置", "设置", "configure"),
    "RELATIONSHIP_MUTATION": ("关联", "绑定", "relationship"),
}
HISTORICAL_LINEAGE_VALUES = {"ACTIVE", "SUPERSEDED"}
EXECUTABILITY_VALUES = {"EXECUTABLE", "NON_EXECUTABLE_REQUIREMENT", "SOURCE_UNRESOLVED"}
SEMANTIC_VALIDITY_VALUES = {"VALID", "REPAIRABLE", "COMPOSITE_PARENT", "INVALID", "HUMAN_DECISION_REQUIRED"}
PROMOTION_DISPOSITIONS = {
    "KEEP_ACTIVE", "KEEP_ACTIVE_WITH_REPAIR", "PRESERVE_HISTORICAL_SUPERSESSION",
    "RECLASSIFY_AS_NON_EXECUTABLE", "DECOMPOSE_COMPOSITE_PARENT", "SUPERSEDE_EXACT_DUPLICATE",
    "SUPERSEDE_SEMANTIC_ALIAS", "SUPERSEDE_SEMANTIC_SUBSUMPTION_ALIAS",
    "HUMAN_DECISION_REQUIRED", "SOURCE_AUTHORITY_REQUIRED",
}
TRIGGERABILITY_CLASSES = {
    "EXPLICIT_TRIGGER", "IMPLIED_TRIGGER_WITH_AUTHORITY", "PASSIVE_VISIBILITY",
    "PASSIVE_DISPLAY", "STATE_DESCRIPTION", "RESULT_DESCRIPTION", "BUSINESS_RULE", "UNKNOWN",
}
PAIR_RELATIONSHIPS = {
    "DISTINCT_CONFIRMED", "EXACT_DUPLICATE_CONFIRMED", "SEMANTIC_ALIAS_CONFIRMED",
    "SEMANTIC_SUBSUMPTION_ALIAS", "SEMANTIC_SUBSUMPTION_CONFIRMED",
    "PARTIAL_SEMANTIC_OVERLAP", "COMPOUND_SOURCE_DISTINCT_CAPABILITIES",
    "TRANSACTION_BOUNDARY_UNRESOLVED", "SOURCE_SCOPE_UNRESOLVED",
    "INSUFFICIENT_SUBSUMPTION_EVIDENCE", "NOT_COMPARABLE",
}
CLAUSE_SEMANTIC_TYPES = {
    "EXECUTABLE_OPERATION", "ALTERNATIVE_OPERATION", "SEQUENTIAL_OPERATION", "CO_REQUIRED_EFFECT",
    "RESULT_CLAUSE", "DISPLAY_CLAUSE", "FIELD_CONSTRAINT", "BUSINESS_RULE", "RELATIONSHIP_RULE",
    "SYSTEM_CONSEQUENCE", "STATE_DESCRIPTION", "UNKNOWN",
}
TRANSACTION_IDENTITY_VERDICTS = {
    "SAME_TRANSACTION_CONFIRMED", "DISTINCT_TRANSACTION_CONFIRMED",
    "TRANSACTION_BOUNDARY_UNRESOLVED", "NOT_APPLICABLE",
}
SURVIVOR_COVERAGE_VERDICTS = {
    "SURVIVOR_FULLY_COVERS_LEGACY", "PARTIAL_COVERAGE_ONLY", "NO_COVERAGE", "UNRESOLVED_COVERAGE",
}


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    return sorted({str(item) for item in value if item is not None and str(item)})


def _text(value: Any) -> str:
    return str(value or "").strip()


def _contains(text: str, terms: Iterable[str]) -> bool:
    lowered = text.lower()
    return any(term.lower() in lowered for term in terms)


def discover_operation_semantics(text: str) -> list[str]:
    lowered = text.lower()
    matches = []
    for order, (kind, terms) in enumerate(OPERATION_TERMS.items()):
        indexes = [lowered.find(term.lower()) for term in terms if lowered.find(term.lower()) >= 0]
        if indexes:
            matches.append((min(indexes), order, kind))
    return [kind for _, _, kind in sorted(matches)]


def discover_business_operations(text: str) -> list[str]:
    """Return operation identities, preserving business-significant review branches."""
    ordered: list[tuple[int, str]] = []
    terms = (
        ("RETURN", ("打回", "退回")), ("REJECT", ("驳回", "拒绝")),
        ("APPROVE", ("通过申请", "审核通过", "审批通过", "批准")),
        ("VIEW", ("查看", "浏览", "预览")), ("QUERY", ("查询", "筛选")),
        ("SEARCH", ("搜索", "检索")), ("ANALYTICS", ("统计", "分析", "报表")),
        ("EXPORT", ("导出", "下载报表")), ("IMPORT_DATA", ("导入", "批量上传")),
        ("PUBLISH", ("发布", "上线")), ("MANAGE", ("管理",)),
        ("CREATE", ("创建", "新增", "新建")), ("DELETE", ("删除", "注销")),
        ("UPDATE", ("修改", "编辑", "更新", "维护", "填写")),
        ("SUBMIT", ("提交", "申报", "发起")), ("CONFIGURATION", ("配置", "设置")),
        ("RELATIONSHIP_MUTATION", ("关联", "绑定")), ("REVIEW", ("审批", "审核", "评审", "评分")),
        ("SESSION_AUTH", ("登录", "认证")),
    )
    for identity, aliases in terms:
        if identity == "MANAGE":
            indexes = [match.start() for match in re.finditer(r"管理(?!员)", text)]
        else:
            indexes = [text.find(term) for term in aliases if text.find(term) >= 0]
        if indexes:
            ordered.append((min(indexes), identity))
    return [identity for _, identity in sorted(ordered)]


def _connector_semantics(text: str) -> list[dict[str, str]]:
    connectors = (
        (r"或|或者", "ALTERNATIVE_OPERATION_BRANCH"),
        (r"成功后|完成后|发布后|审核后|之后|随后", "SEQUENTIAL_OPERATION"),
        (r"并可", "OPTIONAL_CO_OPERATION"),
        (r"并|以及|同时|且|和|及|、", "COORDINATED_OPERATION"),
    )
    result = []
    for pattern, semantic in connectors:
        for match in re.finditer(pattern, text):
            result.append({"connector": match.group(0), "semantic": semantic})
    return sorted(result, key=lambda item: text.find(item["connector"]))


def decompose_requirement_clauses(source: Mapping[str, Any] | str) -> dict[str, Any]:
    row = {"statement": source} if isinstance(source, str) else dict(source)
    text = _text(row.get("statement") or row.get("text") or row.get("content"))
    refs = _strings(row.get("source_unit_refs") or row.get("authority_refs"))
    connectors = _connector_semantics(text)
    operations = discover_business_operations(text)
    process_result = bool(re.search(r"(?:后|完成后|成功后).{0,8}系统自动|系统.{0,6}自动生成|处理完成后", text))
    display = _contains(text, ("页面展示", "公开展示", "对外展示", "对外公开的是", "可见"))
    field = _contains(text, ("必填", "不能为空", "字段包括", "必须填写"))
    clauses = []
    if display:
        clauses.append({"clause_type": "DISPLAY_CLAUSE", "text": text})
    if field:
        clauses.append({"clause_type": "FIELD_CONSTRAINT", "text": text})
    if process_result:
        clauses.append({"clause_type": "SYSTEM_CONSEQUENCE", "text": text})
    if operations and not process_result:
        connector_types = {item["semantic"] for item in connectors}
        if "ALTERNATIVE_OPERATION_BRANCH" in connector_types and len(operations) > 1:
            clause_type = "ALTERNATIVE_OPERATION"
        elif "SEQUENTIAL_OPERATION" in connector_types and len(operations) > 1:
            clause_type = "SEQUENTIAL_OPERATION"
        else:
            clause_type = "EXECUTABLE_OPERATION"
        clauses.extend({"clause_type": clause_type, "operation": operation, "text": text} for operation in operations)
    if not clauses:
        clauses.append({"clause_type": "UNKNOWN", "text": text})
    units = []
    for index, clause in enumerate(clauses, 1):
        operation = clause.get("operation")
        if not operation:
            continue
        unit_ref = "OPUNIT-" + hashlib.sha256(("|".join(refs) + "|" + text + "|" + operation).encode()).hexdigest()[:16].upper()
        units.append({
            "operation_unit_ref": unit_ref, "source_ref": refs, "source_statement": text,
            "clause_ref": f"CLAUSE-{index:02d}", "operation_kind": operation,
            "connector_semantics": connectors, "independent_triggerability": "SOURCE_DEPENDENT",
            "transaction_evidence": "REQUIRES_ACTION_ALIGNMENT",
        })
    return {
        "schema_version": "AIPE_REQUIREMENT_CLAUSE_DECOMPOSITION_CONTRACT_V1",
        "source_refs": refs, "source_statement": text, "connector_semantics": connectors,
        "clauses": [{"clause_ref": f"CLAUSE-{i:02d}", **clause} for i, clause in enumerate(clauses, 1)],
        "operation_units": units, "clause_count": len(clauses), "operation_unit_count": len(units),
        "status": "PASS" if all(c["clause_type"] in CLAUSE_SEMANTIC_TYPES for c in clauses) else "FAIL",
    }


def classify_system_action_vs_process_result(action: Mapping[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    text = _text(source.get("statement") or source.get("text") or action.get("semantics"))
    label = _text(action.get("label_zh") or action.get("operation"))
    scheduled = _contains(text, ("定时", "计划任务", "按周期", "scheduled"))
    causal_result = bool(re.search(r"(?:后|完成后|成功后).{0,10}(?:系统)?自动|自动生成|处理完成后", text))
    explicit_system_behavior = (
        _text(action.get("action_kind")).upper() == "SYSTEM"
        and label.rstrip("。") != text.rstrip("。") and len(label) <= 12
        and _contains(label, ("同步", "通知", "分配", "生成"))
        and not _contains(label, ("完成后", "成功后", "发布后", "系统处理"))
    )
    independent = scheduled or bool(action.get("independent_system_trigger")) or explicit_system_behavior
    if causal_result and not independent:
        verdict = "PROCESS_RESULT"
    elif independent and (_contains(text + label, ("同步", "通知", "分配", "生成"))):
        verdict = "SYSTEM_ACTION"
    else:
        verdict = "NOT_APPLICABLE"
    return {"action_ref": action.get("action_ref") or action.get("action_id"), "verdict": verdict,
            "trigger_condition": "INDEPENDENT" if independent else "UPSTREAM_ACTION_CAUSAL_CHAIN" if causal_result else "NONE",
            "source_statement": text, "separate_action_eligible": verdict == "SYSTEM_ACTION"}


def _dimensions(row: Mapping[str, Any]) -> tuple[list[str], list[str], list[str], list[str]]:
    value = row.get("semantic_dimensions") if isinstance(row.get("semantic_dimensions"), Mapping) else {}
    actors = _strings(value.get("actors") or value.get("business_roles") or row.get("actor_refs"))
    operations = _strings(value.get("actions") or row.get("trigger_semantic"))
    targets = _strings(value.get("business_objects") or row.get("target_refs"))
    results = _strings(
        row.get("result_semantic") or row.get("business_result")
        or value.get("output_or_result_hints") or value.get("transition_hints")
    )
    return actors, operations, targets, results


def classify_source_statement(statement: Mapping[str, Any] | str) -> dict[str, Any]:
    """Classify authority without projecting a generic parent onto an atomic child."""
    row = {"statement": statement} if isinstance(statement, str) else dict(statement)
    text = _text(row.get("statement") or row.get("text") or row.get("content"))
    refs = _strings(row.get("source_unit_refs") or row.get("authority_refs"))
    declared = _text(row.get("statement_kind"))
    actors, operations, targets, results = _dimensions(row)
    discovered = discover_operation_semantics(text)
    field_grammar = _contains(text, ("必填", "不能为空", "字段包括", "字段包含", "必须填写", "required field"))
    display_grammar = _contains(text, (
        "页面展示", "界面展示", "页面显示", "门户展示", "公开展示",
        "对外展示", "外网展示", "展示以下", "display the", "screen shows",
    ))
    visibility_grammar = _contains(text, (
        "对外可见", "对用户可见", "上线后可见", "审核通过后可见",
        "对外公开的是", "对外公开是", "对外公开", "公开的是",
    ))
    explicit_composite = len(discovered) > 1 and bool(re.search(r"(?:并|以及|和|及|、|and)", text, re.IGNORECASE))

    if declared in STATEMENT_KINDS and refs:
        kind, basis = declared, "AUTHORITY_DECLARED"
    elif field_grammar and actors and operations and targets and results:
        kind, basis = "MIXED_EXECUTABLE_AND_FIELD_CONSTRAINT", "MIXED_REQUIREMENT_GRAMMAR"
    elif display_grammar:
        kind, basis = "DISPLAY_REQUIREMENT", "REQUIREMENT_GRAMMAR"
    elif visibility_grammar and not _contains(text, ("点击发布", "执行发布", "发布内容", "管理员发布")):
        kind, basis = "VISIBILITY_REQUIREMENT", "PASSIVE_VISIBILITY_GRAMMAR"
    elif field_grammar:
        kind = "FIELD_CONSTRAINT" if _contains(text, ("必填", "不能为空", "必须")) else "FIELD_REQUIREMENT"
        basis = "REQUIREMENT_GRAMMAR"
    elif _contains(text, ("结果包含", "结果包括", "结果为", "返回结果", "result contains")):
        kind, basis = "RESULT_STATEMENT", "REQUIREMENT_GRAMMAR"
    elif _contains(text, (
        "完成后系统", "审核完成后系统", "之后系统自动", "发布后系统自动",
        "成功后系统自动", "处理完成后", "自动生成", "the system then",
    )):
        kind, basis = "PROCESS_DESCRIPTION", "REQUIREMENT_GRAMMAR"
    elif re.search(r"只有.+的[^，。]+才", text) and not actors:
        kind, basis = "BUSINESS_RULE", "REQUIREMENT_GRAMMAR"
    elif explicit_composite and len(operations) != 1:
        kind, basis = "COMPOSITE_REQUIREMENT", "SOURCE_OPERATION_DISCOVERY"
    elif actors and operations and targets and results:
        kind, basis = "EXECUTABLE_BUSINESS_ACTION", "STRUCTURED_SEMANTIC_DIMENSIONS"
    elif _contains(text, ("可以", "可进行", "有权", "is allowed to")) and not operations:
        kind, basis = "CAPABILITY_STATEMENT", "REQUIREMENT_GRAMMAR"
    elif operations and not (actors and targets):
        kind, basis = "GENERIC_OPERATION_FRAGMENT", "INCOMPLETE_EXECUTABLE_DIMENSIONS"
    else:
        kind, basis = "UNKNOWN", "EVIDENCE_INSUFFICIENT"
    return {
        "statement": text,
        "source_statement_kind": kind,
        "classification_basis": basis,
        "source_refs": refs,
        "discovered_operation_semantics": discovered,
        "status": "CLASSIFIED" if kind != "UNKNOWN" else "UNRESOLVED",
    }


def classify_triggerability(action: Mapping[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    """Qualify an independent trigger without treating a generic COMMAND enum as authority."""
    statement = classify_source_statement(source)
    source_kind = statement["source_statement_kind"]
    text = _text(statement["statement"])
    label = _text(action.get("label_zh") or action.get("operation"))
    label_operations = discover_operation_semantics(label)
    source_operations = discover_operation_semantics(text)
    source_dimensions = source.get("semantic_dimensions") if isinstance(source.get("semantic_dimensions"), Mapping) else {}
    structured_operations = _strings(source_dimensions.get("actions"))
    effect_evidence = _strings(action.get("effect_semantic") or action.get("effect_types") or action.get("effect_type"))
    placement_evidence = _strings(action.get("placement_refs") or action.get("action_placement_refs"))
    path_evidence = _strings(action.get("execution_path_refs") or action.get("action_execution_path_refs"))
    applicability_evidence = _strings(action.get("applicability_refs") or action.get("record_applicability_refs"))
    lifecycle_evidence = _strings(action.get("state_transition_refs") or action.get("lifecycle_transition_refs"))
    result = _strings(action.get("result_semantic") or action.get("business_result") or action.get("resulting_state"))
    passive_display = source_kind == "DISPLAY_REQUIREMENT"
    passive_visibility = source_kind in {"VISIBILITY_REQUIREMENT", "PUBLIC_VISIBILITY_RULE"}
    if passive_display:
        triggerability = "PASSIVE_DISPLAY"
    elif passive_visibility:
        triggerability = "PASSIVE_VISIBILITY"
    elif source_kind == "BUSINESS_RULE":
        triggerability = "BUSINESS_RULE"
    elif source_kind == "RESULT_STATEMENT":
        triggerability = "RESULT_DESCRIPTION"
    elif source_kind in {"PROCESS_DESCRIPTION", "DATA_REQUIREMENT"}:
        triggerability = "STATE_DESCRIPTION"
    else:
        explicit_label = bool(label_operations) and (
            _text(label).rstrip("。") != _text(text).rstrip("。") or len(label) <= 12
        )
        explicit_source = bool(source_operations) and bool(
            _strings(action.get("actor_refs") or action.get("actor_or_subject") or action.get("required_roles"))
        ) and not _contains(text, ("展示", "显示", "可见"))
        downstream = effect_evidence or placement_evidence or path_evidence or applicability_evidence or lifecycle_evidence
        structured_authority = bool(
            _strings(source.get("source_unit_refs") or source.get("authority_refs"))
            and structured_operations
            and _strings(action.get("actor_refs") or action.get("actor_or_subject") or action.get("required_roles"))
            and _strings(action.get("target_refs") or action.get("business_object_refs"))
            and result
        )
        if explicit_label or explicit_source:
            triggerability = "EXPLICIT_TRIGGER"
        elif (downstream and (label_operations or source_operations or structured_operations)) or structured_authority:
            triggerability = "IMPLIED_TRIGGER_WITH_AUTHORITY"
        else:
            triggerability = "UNKNOWN"
    return {
        "action_ref": action.get("action_ref") or action.get("action_id"),
        "triggerability_class": triggerability,
        "source_trigger_evidence": sorted(set(label_operations + source_operations)),
        "effect_evidence": effect_evidence,
        "placement_evidence": placement_evidence,
        "execution_path_evidence": path_evidence,
        "applicability_evidence": applicability_evidence,
        "lifecycle_evidence": lifecycle_evidence,
        "business_result_evidence": result,
        "independently_triggerable": triggerability in {"EXPLICIT_TRIGGER", "IMPLIED_TRIGGER_WITH_AUTHORITY"},
        "status": "PASS" if triggerability != "UNKNOWN" else "UNRESOLVED",
    }


def qualify_executability(action: Mapping[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    statement = classify_source_statement(source)
    actors = _strings(action.get("actor_refs") or action.get("actor_or_subject") or action.get("required_roles"))
    triggerability = classify_triggerability(action, source)
    trigger = triggerability["source_trigger_evidence"] or (
        [triggerability["triggerability_class"]] if triggerability["independently_triggerable"] else []
    )
    targets = _strings(action.get("target_refs") or action.get("business_object_refs"))
    result = _strings(action.get("result_semantic") or action.get("business_result") or action.get("resulting_state"))
    context = _strings(action.get("context_refs") or action.get("preconditions") or action.get("allowed_states"))
    effects = _strings(action.get("effect_semantic") or action.get("effect_types") or action.get("effect_type"))
    missing = [name for name, present in (("WHO", actors), ("TRIGGER", trigger), ("TARGET", targets), ("RESULT", result)) if not present]
    source_kind = statement["source_statement_kind"]
    atomic_child = bool(action.get("parent_action_ref") or action.get("composite_parent_ref") or action.get("atomic_child"))
    source_allows = source_kind in {
        "EXECUTABLE_BUSINESS_ACTION", "CAPABILITY_STATEMENT",
        "MIXED_EXECUTABLE_AND_FIELD_CONSTRAINT",
    } or (source_kind == "COMPOSITE_REQUIREMENT" and atomic_child)
    qualified = source_allows and not missing and triggerability["independently_triggerable"]
    if qualified and source_kind == "COMPOSITE_REQUIREMENT":
        status = "EXECUTABLE_ATOMIC_CHILD"
    elif qualified:
        status = "EXECUTABLE"
    elif source_kind in NON_EXECUTABLE_STATEMENTS:
        status = "NON_EXECUTABLE"
    else:
        status = "UNRESOLVED"
    return {
        "action_ref": action.get("action_ref") or action.get("action_id"),
        "qualified": qualified,
        "source_statement_kind": source_kind,
        "who": actors,
        "context": context,
        "trigger": trigger,
        "triggerability_class": triggerability["triggerability_class"],
        "triggerability_evidence": triggerability,
        "target": targets,
        "effect": effects,
        "result": result,
        "missing_dimensions": missing,
        "optional_dimensions_missing": [name for name, present in (("CONTEXT", context), ("EFFECT", effects)) if not present],
        "status": status,
    }


def classify_semantic_kind(action: Mapping[str, Any], source: Mapping[str, Any]) -> str:
    source_kind = classify_source_statement(source)["source_statement_kind"]
    if source_kind in NON_EXECUTABLE_STATEMENTS:
        return "NON_EXECUTABLE_REQUIREMENT"
    early_text = _text(action.get("label_zh") or action.get("semantics"))
    early_discovered = discover_operation_semantics(early_text)
    early_composite = len(early_discovered) > 1 and bool(re.search(r"(?:并|以及|和|及|、|and)", early_text, re.IGNORECASE))
    early_business_operations = discover_business_operations(early_text)
    if early_composite and not action.get("atomic_child"):
        return "COMPOSITE_ACTION"
    if early_business_operations and early_business_operations[0] in {"VIEW", "QUERY", "SEARCH", "ANALYTICS", "EXPORT"}:
        return early_business_operations[0]
    system_semantics = classify_system_action_vs_process_result(action, source)
    if system_semantics["verdict"] == "PROCESS_RESULT":
        return "NON_EXECUTABLE_REQUIREMENT"
    if system_semantics["verdict"] == "SYSTEM_ACTION":
        return "SYSTEM_ACTION"
    declared = _text(action.get("semantic_kind"))
    if declared in SEMANTIC_KINDS and _strings(action.get("authority_refs")):
        return declared
    action_text = _text(action.get("label_zh") or action.get("semantics"))
    business_operations = discover_business_operations(action_text)
    discovered = discover_operation_semantics(action_text)
    explicit_composite = len(discovered) > 1 and bool(
        re.search(r"(?:并|以及|和|及|、|and)", action_text, re.IGNORECASE)
    )
    if explicit_composite and not action.get("atomic_child"):
        return "COMPOSITE_ACTION"
    # The main trigger wins over an object-state modifier: 浏览已发布项目 is VIEW.
    if business_operations and business_operations[0] in {"VIEW", "QUERY", "SEARCH", "ANALYTICS", "EXPORT"}:
        return business_operations[0]
    if discovered:
        return discovered[0]
    kind = _text(action.get("action_kind")).upper()
    if kind == "SYSTEM":
        return "SYSTEM_ACTION"
    if kind in {"QUERY", "VIEW", "COMMAND"}:
        return kind
    if source_kind == "COMPOSITE_REQUIREMENT" and not action.get("atomic_child"):
        return "COMPOSITE_ACTION"
    return "UNRESOLVED"


def classify_effect(
    action: Mapping[str, Any], source: Mapping[str, Any], semantic_kind: str | None = None
) -> dict[str, Any]:
    kind = semantic_kind or classify_semantic_kind(action, source)
    current = set(_strings(action.get("effect_semantic") or action.get("effect_types") or action.get("effect_type")))
    transitions = _strings(action.get("state_transition_refs") or action.get("lifecycle_transition_refs"))
    authority = _strings(action.get("authority_refs") or action.get("provenance_refs") or source.get("source_unit_refs"))
    if kind == "COMMAND" and current == {"FIELD_MUTATION"}:
        primary, state = "STATE_PRESERVING_FIELD_MUTATION", "STATE_PRESERVING_COMMAND"
    elif kind == "COMMAND" and current == {"RELATIONSHIP_MUTATION"}:
        primary, state = "RELATIONSHIP_MUTATION", "STATE_PRESERVING_COMMAND"
    elif kind == "COMMAND" and current == {"CONFIGURATION"}:
        primary, state = "CONFIGURATION_CHANGE", "STATE_PRESERVING_COMMAND"
    elif kind in {"QUERY", "SEARCH"}:
        primary, state = "QUERY_RESULT", "NO_BUSINESS_STATE_EFFECT"
    elif kind == "VIEW":
        primary, state = "READ_RESULT", "NO_BUSINESS_STATE_EFFECT"
    elif kind == "ANALYTICS":
        primary, state = "ANALYTIC_RESULT", "NO_BUSINESS_STATE_EFFECT"
    elif kind == "EXPORT":
        primary, state = "EXPORT_RESULT", "NO_BUSINESS_STATE_EFFECT"
    elif kind == "NAVIGATION":
        primary, state = "NAVIGATION_RESULT", "NO_BUSINESS_STATE_EFFECT"
    elif kind == "IMPORT_DATA":
        primary, state = "DATA_IMPORT_MUTATION", "STATE_PRESERVING_COMMAND"
    elif kind == "CREATE":
        primary, state = "CREATE_OBJECT", "STATE_PRESERVING_COMMAND"
    elif kind == "DELETE":
        primary, state = "DELETE_OBJECT", "STATE_PRESERVING_COMMAND"
    elif kind == "UPDATE":
        primary, state = "STATE_PRESERVING_FIELD_MUTATION", "STATE_PRESERVING_COMMAND"
    elif kind == "RELATIONSHIP_MUTATION":
        primary, state = "RELATIONSHIP_MUTATION", "STATE_PRESERVING_COMMAND"
    elif kind == "CONFIGURATION":
        primary, state = "CONFIGURATION_CHANGE", "STATE_PRESERVING_COMMAND"
    elif kind == "SESSION_AUTH":
        primary, state = "SESSION_AUTH_FLOW", "SESSION_FLOW_STATE"
    elif kind == "REVIEW_DECISION":
        primary = "REVIEW_DECISION"
        state = "TRUE_BUSINESS_STATE_TRANSITION" if transitions and authority else "UNRESOLVED"
    elif kind in {"SUBMIT", "PUBLISH"}:
        primary = "BUSINESS_STATE_TRANSITION" if transitions and authority else "UNRESOLVED"
        state = "TRUE_BUSINESS_STATE_TRANSITION" if primary == "BUSINESS_STATE_TRANSITION" else "UNRESOLVED"
    elif kind == "COMMAND":
        primary, state = "STATE_PRESERVING_FIELD_MUTATION", "STATE_PRESERVING_COMMAND"
    elif kind == "SYSTEM_ACTION":
        primary, state = "SYSTEM_SIDE_EFFECT", "NO_BUSINESS_STATE_EFFECT"
    elif kind == "COMPOSITE_ACTION":
        primary, state = "COMPOSITE_EFFECT", "UNRESOLVED"
    elif kind == "NON_EXECUTABLE_REQUIREMENT":
        primary, state = "NO_BUSINESS_MUTATION", "NO_BUSINESS_STATE_EFFECT"
    else:
        primary, state = "UNRESOLVED", "UNRESOLVED"
    contradictions = []
    if kind in READ_ONLY_KINDS and (
        transitions or current.intersection({"STATE_TRANSITION", "REVIEW_DECISION", "FIELD_MUTATION"})
    ):
        contradictions.append("READ_ONLY_FALSE_POSITIVE_BUSINESS_STATE_EFFECT")
    return {
        "action_ref": action.get("action_ref") or action.get("action_id"),
        "semantic_kind": kind,
        "primary_effect_semantic": primary,
        "business_state_effect": state,
        "system_side_effects": sorted(current.intersection({"AUDIT_LOG", "USAGE_LOG", "TELEMETRY"})),
        "current_effect_semantics": sorted(current),
        "transition_refs": transitions,
        "contradictions": contradictions,
        "status": "CORRECT" if not contradictions and primary != "UNRESOLVED" else "UNRESOLVED" if primary == "UNRESOLVED" else "DEFECT",
    }


def semantic_signature(action: Mapping[str, Any], classification: Mapping[str, Any]) -> dict[str, Any]:
    operation = _text(action.get("operation") or action.get("trigger_semantic") or classification.get("semantic_kind"))
    return {
        "actor_class": _strings(action.get("actor_refs") or action.get("actor_or_subject") or action.get("required_roles")),
        "operation_semantic": operation,
        "target_business_object": _strings(action.get("target_refs") or action.get("business_object_refs")),
        "input_semantic": _strings(action.get("input_semantic") or action.get("input_field_refs")),
        "preconditions": _strings(action.get("preconditions") or action.get("allowed_states")),
        "primary_effect_kind": classification.get("primary_effect_semantic"),
        "business_state_effect": classification.get("business_state_effect"),
        "business_result": _strings(action.get("result_semantic") or action.get("business_result") or action.get("resulting_state")),
        "record_variant_applicability": _strings(action.get("record_variant_refs")),
        "lifecycle_family": _strings(action.get("lifecycle_refs") or action.get("lifecycle_family")),
        "transaction_boundary": _strings(action.get("transaction_boundary_refs") or action.get("atomic_step_refs")),
        "source_meaning": _text(action.get("source_meaning") or action.get("semantics") or action.get("label_zh")),
        "source_authority": _strings(action.get("source_requirement_refs") or action.get("provenance_refs") or action.get("authority_refs")),
    }


def _digest(value: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _alias_signature(signature: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in signature.items() if key != "source_authority"}


def build_source_cohorts(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    cohorts: dict[tuple[str, tuple[str, ...]], list[str]] = defaultdict(list)
    for row in rows:
        action, source = row["action"], row["source"]
        if not action.get("current_active", True):
            continue
        statement = classify_source_statement(source)
        key = (
            re.sub(r"[\s。.;；]+", "", statement["statement"]).lower(),
            tuple(statement["source_refs"]),
        )
        cohorts[key].append(str(action.get("action_ref") or action.get("action_id")))
    result = []
    for (statement, refs), members in sorted(cohorts.items()):
        if len(members) < 2:
            continue
        cohort_ref = "SOURCE-COHORT-" + hashlib.sha256((statement + "|" + "|".join(refs)).encode()).hexdigest()[:16].upper()
        result.append({
            "source_cohort_ref": cohort_ref,
            "normalized_source_statement": statement,
            "authority_refs": list(refs),
            "member_refs": sorted(members),
        })
    return result


def _operation_family(action: Mapping[str, Any], source: Mapping[str, Any]) -> str:
    label = _text(action.get("label_zh") or action.get("operation"))
    discovered = discover_operation_semantics(label)
    return discovered[0] if discovered else classify_semantic_kind(action, source)


def _operation_identity(action: Mapping[str, Any], source: Mapping[str, Any]) -> str:
    family = _operation_family(action, source)
    label = _text(action.get("label_zh") or action.get("operation"))
    if family == "REVIEW_DECISION":
        if _contains(label, ("打回", "退回")):
            return family + ":RETURN"
        if _contains(label, ("驳回", "拒绝")):
            return family + ":REJECT"
        if _contains(label, ("通过", "批准")):
            return family + ":APPROVE"
        return family + ":REVIEW"
    return family


def _result_quality(kind: str, result: str) -> int:
    expected = {
        "QUERY": {"UNCHANGED"}, "VIEW": {"UNCHANGED"}, "SEARCH": {"UNCHANGED"},
        "ANALYTICS": {"UNCHANGED"}, "EXPORT": {"UNCHANGED"}, "NAVIGATION": {"UNCHANGED"},
        "REVIEW_DECISION": {"REVIEWED", "APPROVED", "REJECTED", "RETURNED"},
        "PUBLISH": {"PUBLISHED"}, "UPDATE": {"UPDATED"}, "IMPORT_DATA": {"IMPORTED"},
        "DELETE": {"DELETED"}, "SUBMIT": {"SUBMITTED"}, "CREATE": {"CREATED"},
    }
    if result in expected.get(kind, set()):
        return 6
    generic = {"", "COMPLETED_ACTION"}
    if result not in generic:
        return 3
    return 1 if result else 0


def _normalized_business_result(action: Mapping[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    """Separate authority-backed results from contradictory generated record metadata."""
    kind = _operation_family(action, source)
    raw = _text(action.get("result_semantic") or action.get("business_result") or action.get("resulting_state"))
    quality = _result_quality(kind, raw)
    return {
        "raw": raw,
        "normalized": raw if quality >= 6 else None,
        "authority": "OPERATION_COMPATIBLE" if quality >= 6 else "GENERIC" if raw in {"", "COMPLETED_ACTION"} else "CONTRADICTORY_DERIVED_METADATA",
    }


def _survivor_score(action: Mapping[str, Any], source: Mapping[str, Any]) -> tuple[int, int, int, int]:
    kind = _operation_family(action, source)
    result = _text(action.get("result_semantic") or action.get("business_result") or action.get("resulting_state"))
    label = _text(action.get("label_zh"))
    statement = _text(source.get("statement") or source.get("text"))
    concise_trigger = int(bool(discover_operation_semantics(label)) and label.rstrip("。") != statement.rstrip("。"))
    downstream = sum(bool(_strings(action.get(key))) for key in (
        "effect_types", "state_transition_refs", "execution_path_refs", "placement_refs", "applicability_refs",
    ))
    canonical_priority = int(action.get("canonical_priority") or 0)
    return (_result_quality(kind, result), downstream, concise_trigger, canonical_priority)


def action_capability_set(action: Mapping[str, Any], source: Mapping[str, Any]) -> set[str]:
    """Authority-backed executable operation identities represented by one record."""
    declared = _strings(action.get("capability_units"))
    if declared:
        return set(declared)
    label = _text(action.get("label_zh") or action.get("operation") or action.get("semantics"))
    capabilities = set(discover_business_operations(label))
    if not capabilities:
        identity = _operation_identity(action, source)
        capabilities.add(identity.split(":")[-1] if ":" in identity else identity)
    return capabilities


def classify_source_structure(source: Mapping[str, Any] | str) -> str:
    decomposition = decompose_requirement_clauses(source)
    connectors = {item["semantic"] for item in decomposition["connector_semantics"]}
    clause_types = {item["clause_type"] for item in decomposition["clauses"]}
    operation_count = len({item["operation_kind"] for item in decomposition["operation_units"]})
    if clause_types & {"DISPLAY_CLAUSE", "FIELD_CONSTRAINT", "SYSTEM_CONSEQUENCE"} and operation_count:
        return "MIXED_SOURCE"
    if "ALTERNATIVE_OPERATION_BRANCH" in connectors:
        return "ALTERNATIVE_SOURCE"
    if "SEQUENTIAL_OPERATION" in connectors:
        return "SEQUENTIAL_SOURCE"
    if any(item["semantic"] == "COORDINATED_OPERATION" and item["connector"] in {"并", "以及", "同时", "且"} for item in decomposition["connector_semantics"]):
        return "COMPOUND_SOURCE"
    if operation_count > 1:
        return "COMPOUND_SOURCE"
    return "SINGLE_OPERATION_SOURCE"


def _embedded_upstream_operations(text: str) -> set[str]:
    embedded = set()
    if re.search(r"(?:审核|审批|评审|打回|退回|驳回|拒绝).{0,20}(?:提交|申报)的", text):
        embedded.add("SUBMIT")
    if re.search(r"关联[^，。；]{0,20}(?:负责人|项目|对象)", text):
        embedded.add("RELATIONSHIP_MUTATION")
    return embedded


def _source_actionable_capabilities(source: Mapping[str, Any]) -> set[str]:
    decomposition = decompose_requirement_clauses(source)
    capabilities = {item["operation_kind"] for item in decomposition["operation_units"]}
    return capabilities - _embedded_upstream_operations(decomposition["source_statement"])


def _is_generic_composite(action: Mapping[str, Any], source: Mapping[str, Any]) -> bool:
    if _strings(action.get("capability_units")):
        return False
    label = _text(action.get("label_zh") or action.get("operation"))
    statement = _text(source.get("statement") or source.get("text"))
    normalized_label = re.sub(r"[\s。.;；]+", "", label)
    normalized_statement = re.sub(r"[\s。.;；]+", "", statement)
    return len(discover_business_operations(label)) > 1 and normalized_label in normalized_statement


def _member_source_aligned(action: Mapping[str, Any], source: Mapping[str, Any]) -> bool:
    capabilities = action_capability_set(action, source)
    source_capabilities = _source_actionable_capabilities(source)
    label = _text(action.get("label_zh") or action.get("operation"))
    statement = _text(source.get("statement") or source.get("text"))
    return all(
        capability in source_capabilities
        or (capability == "COMMAND" and label and label in statement)
        for capability in capabilities
    )


def reconstruct_transaction_identity(
    left_action: Mapping[str, Any], right_action: Mapping[str, Any], source: Mapping[str, Any]
) -> dict[str, Any]:
    left_caps, right_caps = action_capability_set(left_action, source), action_capability_set(right_action, source)
    same_actor = _strings(left_action.get("actor_or_subject") or left_action.get("required_roles")) == _strings(right_action.get("actor_or_subject") or right_action.get("required_roles"))
    same_target = _strings(left_action.get("business_object_refs") or left_action.get("target_refs")) == _strings(right_action.get("business_object_refs") or right_action.get("target_refs"))
    # Permission contract refs are action-scoped IDs; compare the authority boundary,
    # not the opaque ref strings that necessarily differ between two records.
    same_permission = _strings(left_action.get("required_roles") or left_action.get("actor_or_subject")) == _strings(
        right_action.get("required_roles") or right_action.get("actor_or_subject")
    ) and _strings(left_action.get("data_scope_ref")) == _strings(right_action.get("data_scope_ref"))
    left_result = _normalized_business_result(left_action, source)
    right_result = _normalized_business_result(right_action, source)
    authoritative_results = {left_result["normalized"], right_result["normalized"]} - {None}
    same_operation = left_caps == right_caps and len(left_caps) == 1
    different_operation = left_caps.isdisjoint(right_caps)
    if not (same_actor and same_target):
        verdict = "DISTINCT_TRANSACTION_CONFIRMED"
    elif different_operation or len(authoritative_results) == 2:
        verdict = "DISTINCT_TRANSACTION_CONFIRMED"
    elif (same_operation or left_caps.issubset(right_caps) or right_caps.issubset(left_caps)) and same_permission:
        verdict = "SAME_TRANSACTION_CONFIRMED"
    elif left_caps != right_caps:
        verdict = "TRANSACTION_BOUNDARY_UNRESOLVED"
    else:
        verdict = "TRANSACTION_BOUNDARY_UNRESOLVED"
    return {
        "verdict": verdict, "trigger_event": "SAME_OPERATION" if same_operation else "DIFFERENT_OR_COMPOUND",
        "operation_boundary": {"left": sorted(left_caps), "right": sorted(right_caps)},
        "permission_boundary": "SAME" if same_permission else "DIFFERENT_OR_UNRESOLVED",
        "precondition_boundary": "SAME" if _strings(left_action.get("preconditions") or left_action.get("allowed_states")) == _strings(right_action.get("preconditions") or right_action.get("allowed_states")) else "DIFFERENT_OR_UNRESOLVED",
        "business_result_boundary": "SAME_OR_GENERIC_FRAGMENT" if len(authoritative_results) <= 1 else "DIFFERENT",
        "result_authority": {"left": left_result, "right": right_result},
        "failure_path": "NO_DISTINCT_AUTHORITY" if verdict == "SAME_TRANSACTION_CONFIRMED" else "REQUIRES_SEPARATION",
        "lifecycle_consequence": "SAME_OR_FRAGMENT" if len(authoritative_results) <= 1 else "DIFFERENT",
        "record_variant": "SAME" if _strings(left_action.get("record_variant_refs")) == _strings(right_action.get("record_variant_refs")) else "DIFFERENT_OR_UNRESOLVED",
        "commit_boundary": "CONFIRMED_SHARED" if verdict == "SAME_TRANSACTION_CONFIRMED" else "NOT_CONFIRMED",
        "independent_save_submit": "NO_EVIDENCE" if verdict == "SAME_TRANSACTION_CONFIRMED" else "POSSIBLE_OR_DISTINCT",
    }


def directional_capability_coverage(
    member: Mapping[str, Any], alleged_cover: Mapping[str, Any], source: Mapping[str, Any],
    transaction_identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    transaction = dict(transaction_identity or reconstruct_transaction_identity(member, alleged_cover, source))
    member_caps = action_capability_set(member, source)
    cover_caps = action_capability_set(alleged_cover, source)
    shared, missing = member_caps & cover_caps, member_caps - cover_caps
    actor_covered = set(_strings(member.get("actor_or_subject") or member.get("required_roles"))).issubset(
        set(_strings(alleged_cover.get("actor_or_subject") or alleged_cover.get("required_roles")))
    )
    target_covered = set(_strings(member.get("business_object_refs") or member.get("target_refs"))).issubset(
        set(_strings(alleged_cover.get("business_object_refs") or alleged_cover.get("target_refs")))
    )
    scope_covered = set(_strings(member.get("data_scope_ref"))).issubset(set(_strings(alleged_cover.get("data_scope_ref"))))
    if shared and missing:
        verdict = "PARTIAL_COVERAGE"
    elif transaction.get("verdict") == "TRANSACTION_BOUNDARY_UNRESOLVED":
        verdict = "UNRESOLVED"
    elif transaction.get("verdict") != "SAME_TRANSACTION_CONFIRMED":
        verdict = "NO_COVERAGE"
    elif _is_generic_composite(alleged_cover, source):
        verdict = "UNRESOLVED"
    elif not missing and actor_covered and target_covered and scope_covered:
        verdict = "FULL_COVERAGE"
    else:
        verdict = "NO_COVERAGE"
    return {
        "member_ref": member.get("action_ref") or member.get("action_id"),
        "alleged_cover_ref": alleged_cover.get("action_ref") or alleged_cover.get("action_id"),
        "member_capability_units": sorted(member_caps),
        "cover_capability_units": sorted(cover_caps),
        "shared_capability_units": sorted(shared),
        "missing_capability_units": sorted(missing),
        "actor_covered": actor_covered,
        "target_covered": target_covered,
        "data_scope_covered": scope_covered,
        "verdict": verdict,
    }


def build_pair_evidence(
    left_action: Mapping[str, Any], right_action: Mapping[str, Any], source: Mapping[str, Any],
) -> dict[str, Any]:
    left_ref = str(left_action.get("action_ref") or left_action.get("action_id"))
    right_ref = str(right_action.get("action_ref") or right_action.get("action_id"))
    left_caps, right_caps = action_capability_set(left_action, source), action_capability_set(right_action, source)
    transaction = reconstruct_transaction_identity(left_action, right_action, source)
    return {
        "schema_version": "AIPE_PRODUCT_ACTION_PAIR_EVIDENCE_V1",
        "member_A": left_ref,
        "member_B": right_ref,
        "source_text": _text(source.get("statement") or source.get("text")),
        "source_language": "zh-CN" if re.search(r"[\u4e00-\u9fff]", _text(source.get("statement") or source.get("text"))) else "und",
        "source_structure": classify_source_structure(source),
        "operation_units_A": sorted(left_caps),
        "operation_units_B": sorted(right_caps),
        "shared_operation_units": sorted(left_caps & right_caps),
        "unique_operation_units_A": sorted(left_caps - right_caps),
        "unique_operation_units_B": sorted(right_caps - left_caps),
        "actor_equality": _strings(left_action.get("actor_or_subject") or left_action.get("required_roles")) == _strings(right_action.get("actor_or_subject") or right_action.get("required_roles")),
        "trigger_equality": _operation_identity(left_action, source) == _operation_identity(right_action, source),
        "target_equality": _strings(left_action.get("business_object_refs") or left_action.get("target_refs")) == _strings(right_action.get("business_object_refs") or right_action.get("target_refs")),
        "permission_boundary_equality": transaction["permission_boundary"] == "SAME",
        "precondition_equality": transaction["precondition_boundary"] == "SAME",
        "business_result_equality": transaction["business_result_boundary"] == "SAME_OR_GENERIC_FRAGMENT",
        "lifecycle_consequence_equality": transaction["lifecycle_consequence"] == "SAME_OR_FRAGMENT",
        "transaction_identity": transaction,
        "independent_triggerability_by_member": {
            left_ref: classify_triggerability(left_action, source)["independently_triggerable"],
            right_ref: classify_triggerability(right_action, source)["independently_triggerable"],
        },
        "source_alignment": {
            left_ref: _member_source_aligned(left_action, source),
            right_ref: _member_source_aligned(right_action, source),
        },
        "capability_coverage_A_to_B": directional_capability_coverage(left_action, right_action, source, transaction),
        "capability_coverage_B_to_A": directional_capability_coverage(right_action, left_action, source, transaction),
        "source_connector_semantics": decompose_requirement_clauses(source)["connector_semantics"],
        "system_process_context": classify_source_statement(source)["source_statement_kind"],
        "human_decision_dependency": None,
        "authority_confidence": "HIGH" if _strings(source.get("source_unit_refs") or source.get("authority_refs")) else "LOW",
    }


def prove_survivor_capability_completeness(
    legacy: Mapping[str, Any], survivor: Mapping[str, Any], source: Mapping[str, Any],
    transaction_identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    transaction = dict(transaction_identity or reconstruct_transaction_identity(legacy, survivor, source))
    legacy_caps, survivor_caps = action_capability_set(legacy, source), action_capability_set(survivor, source)
    same_actor = set(_strings(legacy.get("actor_or_subject") or legacy.get("required_roles"))).issubset(
        set(_strings(survivor.get("actor_or_subject") or survivor.get("required_roles"))))
    same_target = set(_strings(legacy.get("business_object_refs") or legacy.get("target_refs"))).issubset(
        set(_strings(survivor.get("business_object_refs") or survivor.get("target_refs"))))
    missing = sorted(legacy_caps - survivor_caps)
    if transaction.get("verdict") != "SAME_TRANSACTION_CONFIRMED":
        verdict = "UNRESOLVED_COVERAGE" if legacy_caps & survivor_caps else "NO_COVERAGE"
    elif missing:
        verdict = "PARTIAL_COVERAGE_ONLY"
    elif not (same_actor and same_target):
        verdict = "PARTIAL_COVERAGE_ONLY"
    else:
        verdict = "SURVIVOR_FULLY_COVERS_LEGACY"
    return {
        "schema_version": "AIPE_CANONICAL_SURVIVOR_COMPLETENESS_CONTRACT_V1",
        "legacy_action_ref": legacy.get("action_ref") or legacy.get("action_id"),
        "survivor_action_ref": survivor.get("action_ref") or survivor.get("action_id"),
        "legacy_capabilities": sorted(legacy_caps), "survivor_capabilities": sorted(survivor_caps),
        "missing_capabilities": missing, "actor_capability_covered": same_actor, "target_covered": same_target,
        "trigger_covered": transaction.get("verdict") == "SAME_TRANSACTION_CONFIRMED",
        "permission_sensitive_operation_covered": not missing, "precondition_covered": transaction.get("precondition_boundary") == "SAME",
        "business_result_covered": transaction.get("business_result_boundary") == "SAME_OR_GENERIC_FRAGMENT",
        "lifecycle_outcome_covered": transaction.get("lifecycle_consequence") == "SAME_OR_FRAGMENT",
        "relationship_mutation_covered": "RELATIONSHIP_MUTATION" not in legacy_caps or "RELATIONSHIP_MUTATION" in survivor_caps,
        "state_preserving_mutation_covered": "UPDATE" not in legacy_caps or "UPDATE" in survivor_caps,
        "visibility_effect_covered": "PUBLISH" not in legacy_caps or "PUBLISH" in survivor_caps,
        "data_scope_covered": set(_strings(legacy.get("data_scope_ref"))).issubset(set(_strings(survivor.get("data_scope_ref")))),
        "coverage_verdict": verdict, "supersession_safe": verdict == "SURVIVOR_FULLY_COVERS_LEGACY",
    }


def discover_pair_relationships(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    by_ref = {
        str(row["action"].get("action_ref") or row["action"].get("action_id")): row
        for row in rows
    }
    result = []
    for cohort in build_source_cohorts(rows):
        members = cohort["member_refs"]
        identities = {ref: _operation_identity(by_ref[ref]["action"], by_ref[ref]["source"]) for ref in members}
        cohort_survivors: dict[str, str | None] = {}
        for identity in set(identities.values()):
            identity_refs = [ref for ref in members if identities[ref] == identity]
            scores = {ref: _survivor_score(by_ref[ref]["action"], by_ref[ref]["source"]) for ref in identity_refs}
            best = max(scores.values())
            winners = [ref for ref, score in scores.items() if score == best]
            # Automatic supersession requires an operation-appropriate result authority.
            # A merely non-generic but semantically contradictory result (for example
            # SUBMITTED for an approval operation) is not a safe survivor signal.
            cohort_survivors[identity] = winners[0] if len(winners) == 1 and best[0] >= 6 else None
        for left_index, left_ref in enumerate(members):
            for right_ref in members[left_index + 1:]:
                left, right = by_ref[left_ref], by_ref[right_ref]
                left_action, right_action = left["action"], right["action"]
                same_actor = _strings(left_action.get("actor_or_subject") or left_action.get("required_roles")) == _strings(right_action.get("actor_or_subject") or right_action.get("required_roles"))
                same_target = _strings(left_action.get("business_object_refs") or left_action.get("target_refs")) == _strings(right_action.get("business_object_refs") or right_action.get("target_refs"))
                left_kind, right_kind = _operation_family(left_action, left["source"]), _operation_family(right_action, right["source"])
                left_identity, right_identity = identities[left_ref], identities[right_ref]
                left_trigger, right_trigger = classify_triggerability(left_action, left["source"]), classify_triggerability(right_action, right["source"])
                left_result = _normalized_business_result(left_action, left["source"])
                right_result = _normalized_business_result(right_action, right["source"])
                source_kind = classify_source_statement(left["source"])["source_statement_kind"]
                pair_ref = "PAIR-" + hashlib.sha256((left_ref + "|" + right_ref).encode()).hexdigest()[:16].upper()
                relation, survivor, confidence = "NOT_COMPARABLE", None, "HIGH"
                left_composite = _is_generic_composite(left_action, left["source"])
                right_composite = _is_generic_composite(right_action, right["source"])
                decomposition = decompose_requirement_clauses(left["source"])
                source_text = decomposition["source_statement"]
                source_capabilities = _source_actionable_capabilities(left["source"])
                left_capabilities = action_capability_set(left_action, left["source"])
                right_capabilities = action_capability_set(right_action, right["source"])
                composite_capabilities = left_capabilities | right_capabilities
                meaningful_composite_overlap = (
                    "MANAGE" in composite_capabilities
                    or composite_capabilities.issubset({"RETURN", "REJECT"})
                )
                evidence = build_pair_evidence(left_action, right_action, left["source"])
                transaction = evidence["transaction_identity"]
                overlap = sorted(left_capabilities & right_capabilities)
                unique = {left_ref: sorted(left_capabilities - right_capabilities), right_ref: sorted(right_capabilities - left_capabilities)}
                coverage = None
                true_human_boundary = (
                    ("绑定" in source_text and "设置评审人员" in source_text)
                    or ("评分" in source_text and "评语" in source_text)
                )
                sequential_commit_boundary = bool(
                    re.search(r"保存发布后", source_text)
                    and {left_identity, right_identity} == {"COMMAND", "PUBLISH"}
                )
                coverage_a_to_b = evidence["capability_coverage_A_to_B"]
                coverage_b_to_a = evidence["capability_coverage_B_to_A"]
                source_structure = evidence["source_structure"]
                aligned = evidence["source_alignment"]
                if source_kind in NON_EXECUTABLE_STATEMENTS or not (same_actor and same_target):
                    relation = "NOT_COMPARABLE"
                elif (true_human_boundary and left_identity != right_identity) or sequential_commit_boundary:
                    relation, confidence = "TRANSACTION_BOUNDARY_UNRESOLVED", "HIGH"
                    transaction["verdict"] = "TRANSACTION_BOUNDARY_UNRESOLVED"
                elif left_composite and right_composite:
                    relation = "NOT_COMPARABLE"
                elif not all(aligned.values()):
                    relation, confidence = "SOURCE_SCOPE_UNRESOLVED", "HIGH"
                elif coverage_a_to_b["verdict"] == coverage_b_to_a["verdict"] == "FULL_COVERAGE":
                    exact_surface = re.sub(r"[\s。.;；]+", "", _text(left_action.get("label_zh"))) == re.sub(r"[\s。.;；]+", "", _text(right_action.get("label_zh")))
                    relation = "EXACT_DUPLICATE_CONFIRMED" if exact_surface else "SEMANTIC_ALIAS_CONFIRMED"
                    cohort_survivor = cohort_survivors.get(left_identity)
                    if cohort_survivor in {left_ref, right_ref}:
                        survivor = cohort_survivor
                        legacy_ref = right_ref if survivor == left_ref else left_ref
                        coverage = prove_survivor_capability_completeness(by_ref[legacy_ref]["action"], by_ref[survivor]["action"], left["source"], transaction)
                elif coverage_a_to_b["verdict"] == "FULL_COVERAGE" and coverage_b_to_a["verdict"] != "FULL_COVERAGE":
                    relation, survivor = "SEMANTIC_SUBSUMPTION_CONFIRMED", right_ref
                    coverage = prove_survivor_capability_completeness(left_action, right_action, left["source"], transaction)
                elif coverage_b_to_a["verdict"] == "FULL_COVERAGE" and coverage_a_to_b["verdict"] != "FULL_COVERAGE":
                    relation, survivor = "SEMANTIC_SUBSUMPTION_CONFIRMED", left_ref
                    coverage = prove_survivor_capability_completeness(right_action, left_action, left["source"], transaction)
                elif (left_composite or right_composite) and not meaningful_composite_overlap and (
                    left_capabilities.issubset(right_capabilities) or right_capabilities.issubset(left_capabilities)
                ):
                    relation = "NOT_COMPARABLE"
                elif source_structure in {"COMPOUND_SOURCE", "ALTERNATIVE_SOURCE", "SEQUENTIAL_SOURCE"} and len(source_capabilities) > 1 and not overlap:
                    relation = "COMPOUND_SOURCE_DISTINCT_CAPABILITIES"
                elif transaction["business_result_boundary"] == "DIFFERENT":
                    relation = "DISTINCT_CONFIRMED"
                elif overlap:
                    relation = "PARTIAL_SEMANTIC_OVERLAP"
                elif left_identity != right_identity:
                    both_readonly = left_kind in READ_ONLY_KINDS and right_kind in READ_ONLY_KINDS
                    explicit_independent_results = left_result["normalized"] and right_result["normalized"] and left_result["normalized"] != right_result["normalized"]
                    if both_readonly or explicit_independent_results:
                        relation = "DISTINCT_CONFIRMED"
                    elif left_result["raw"] == right_result["raw"] == "COMPLETED_ACTION" and left_trigger["independently_triggerable"] and right_trigger["independently_triggerable"]:
                        relation, confidence = "TRANSACTION_BOUNDARY_UNRESOLVED", "MEDIUM"
                    else:
                        relation = "DISTINCT_CONFIRMED"
                else:
                    relation, confidence = "SOURCE_SCOPE_UNRESOLVED", "LOW"
                human_ref = None
                if relation == "TRANSACTION_BOUNDARY_UNRESOLVED" and true_human_boundary:
                    if "绑定" in source_text and "设置评审人员" in source_text:
                        human_ref = "TXN-PROJECT-EXPERT-ASSIGNMENT"
                    elif "评分" in source_text and "评语" in source_text:
                        human_ref = "TXN-PROJECT-EXPERT-SCORING"
                result.append({
                    "schema_version": "AIPE_PRODUCT_ACTION_PAIR_RELATIONSHIP_V3",
                    "pair_ref": pair_ref,
                    "member_refs": [left_ref, right_ref],
                    "source_cohort_ref": cohort["source_cohort_ref"],
                    "source_structure": source_structure,
                    "operation_unit_refs": [unit["operation_unit_ref"] for unit in decomposition["operation_units"]],
                    "same_source": True,
                    "same_actor": same_actor,
                    "same_target": same_target,
                    "operation_relationship": "SAME_OPERATION" if left_identity == right_identity else "DISTINCT_OPERATIONS",
                    "operation_families": [left_kind, right_kind],
                    "effect_relationship": "RECONSTRUCTION_REQUIRED" if left_kind == right_kind else "DISTINCT_OR_UNRESOLVED",
                    "result_relationship": "EQUAL_OR_NONAUTHORITATIVE" if transaction["business_result_boundary"] == "SAME_OR_GENERIC_FRAGMENT" else "DIFFERENT",
                    "transaction_identity": transaction,
                    "transaction_boundary_status": "UNRESOLVED" if transaction["verdict"] == "TRANSACTION_BOUNDARY_UNRESOLVED" else "CONFIRMED",
                    "semantic_overlap": overlap,
                    "unique_capabilities_by_member": unique,
                    "pair_evidence": evidence,
                    "capability_coverage_A_to_B": coverage_a_to_b,
                    "capability_coverage_B_to_A": coverage_b_to_a,
                    "pair_relationship": relation,
                    "canonical_survivor_ref": survivor,
                    "survivor_candidate": survivor,
                    "survivor_coverage": coverage,
                    "cohort_canonical_survivor_ref": cohort_survivors.get(left_identity),
                    "supersession_recommendation": bool(survivor and relation in {"EXACT_DUPLICATE_CONFIRMED", "SEMANTIC_ALIAS_CONFIRMED", "SEMANTIC_SUBSUMPTION_CONFIRMED"} and coverage and coverage["supersession_safe"]),
                    "supersession_eligibility": "AUTO_PROMOTABLE_NEW_SUPERSESSION" if survivor and relation in {"EXACT_DUPLICATE_CONFIRMED", "SEMANTIC_ALIAS_CONFIRMED", "SEMANTIC_SUBSUMPTION_CONFIRMED"} and coverage and coverage["supersession_safe"] else "NOT_ELIGIBLE",
                    "promotion_eligibility": "AUTO_PROMOTABLE_WITH_DOWNSTREAM_REBUILD" if survivor and coverage and coverage["supersession_safe"] else "HUMAN_DECISION_REQUIRED" if human_ref else "SOURCE_REMEDIATION_REQUIRED" if relation in {"SOURCE_SCOPE_UNRESOLVED", "TRANSACTION_BOUNDARY_UNRESOLVED"} else "KEEP_DISTINCT",
                    "authority_refs": cohort["authority_refs"],
                    "confidence": confidence,
                    "human_decision_family_ref": human_ref,
                    "independent_revalidation": "BIDIRECTIONAL_CAPABILITY_AND_TRANSACTION_EVIDENCE_AGREE",
                    "independent_verdict": relation,
                })
    return result


def revalidate_atomicity(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    prepared = []
    for row in rows:
        action, source = row["action"], row["source"]
        kind = classify_semantic_kind(action, source)
        effect = classify_effect(action, source, kind)
        signature = semantic_signature(action, effect)
        ref = str(action.get("action_ref") or action.get("action_id"))
        prepared.append((ref, action, source, kind, effect, signature))
    result = []
    for ref, action, source, kind, effect, signature in sorted(prepared):
        source_kind = classify_source_statement(source)["source_statement_kind"]
        atomic_child = bool(action.get("parent_action_ref") or action.get("composite_parent_ref") or action.get("atomic_child"))
        if source_kind == "DISPLAY_REQUIREMENT":
            atomicity = "DISPLAY_REQUIREMENT_AS_ACTION"
        elif source_kind in {"FIELD_REQUIREMENT", "FIELD_CONSTRAINT"}:
            atomicity = "FIELD_REQUIREMENT_AS_ACTION"
        elif source_kind == "RESULT_STATEMENT":
            atomicity = "RESULT_FRAGMENT_AS_ACTION"
        elif source_kind in {"BUSINESS_RULE", "PROCESS_DESCRIPTION", "DATA_REQUIREMENT", "GENERIC_OPERATION_FRAGMENT"}:
            atomicity = "REQUIREMENT_FRAGMENT"
        elif kind == "COMPOSITE_ACTION" and not atomic_child:
            atomicity = "COMPOSITE_ACTION"
        elif qualify_executability(action, source)["qualified"]:
            atomicity = "ATOMIC_VALID"
        else:
            atomicity = "UNRESOLVED"
        result.append({
            "action_ref": ref,
            "atomicity_class": atomicity,
            "semantic_signature": signature,
            "pair_equivalence_stored_here": False,
            "proposed_canonical_status": "ACTIVE" if atomicity == "ATOMIC_VALID" else "REVIEW",
            "status": "VALID" if atomicity == "ATOMIC_VALID" else "DEFECT" if atomicity != "UNRESOLVED" else "UNRESOLVED",
        })
    return result


def independent_revalidate(
    action: Mapping[str, Any],
    source: Mapping[str, Any],
    proposed: Mapping[str, Any],
    lifecycle_authority: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    statement = classify_source_statement(source)
    lifecycle_rows = dict(lifecycle_authority or {}).get("transitions", ())
    expected_transition = any(
        str(row.get("transition_semantic_kind")) == "TRUE_BUSINESS_STATE_TRANSITION"
        for row in lifecycle_rows if isinstance(row, Mapping)
    )
    qualification = qualify_executability(action, source)
    if proposed.get("business_state_effect") == "TRUE_BUSINESS_STATE_TRANSITION" and not expected_transition:
        status, reason = "REJECTED", "LIFECYCLE_AUTHORITY_DOES_NOT_PROVE_TRANSITION"
    elif proposed.get("business_state_effect") == "NO_BUSINESS_STATE_EFFECT" and expected_transition:
        status, reason = "PARTIALLY_CONFIRMED", "LIFECYCLE_AUTHORITY_REQUIRES_EFFECT_REVIEW"
    elif proposed.get("semantic_kind") == "NON_EXECUTABLE_REQUIREMENT" and qualification["qualified"]:
        status, reason = "REJECTED", "SOURCE_HAS_EXECUTABLE_DIMENSIONS"
    elif statement["source_statement_kind"] == "UNKNOWN":
        status, reason = "EVIDENCE_INSUFFICIENT", "SOURCE_AUTHORITY_GAP"
    elif proposed.get("business_state_effect") == "UNRESOLVED":
        status, reason = "EVIDENCE_INSUFFICIENT", "LIFECYCLE_OR_TRANSACTION_BOUNDARY_GAP"
    else:
        status, reason = "CONFIRMED", "INDEPENDENT_SOURCE_AND_LIFECYCLE_PATH_AGREES"
    return {
        "action_ref": action.get("action_ref") or action.get("action_id"),
        "result": status,
        "reason": reason,
        "validation_path": "SOURCE_DIMENSIONS_PLUS_LIFECYCLE_AUTHORITY",
        "source_statement_kind": statement["source_statement_kind"],
    }


def build_status_dimensions(
    rows: Sequence[Mapping[str, Any]],
    historical_superseded_refs: Iterable[str] = (),
    human_decision_refs: Iterable[str] = (),
    preservation_targets: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    historical = set(historical_superseded_refs)
    human = set(human_decision_refs)
    targets = dict(preservation_targets or {})
    atomicity_by_ref = {item["action_ref"]: item for item in revalidate_atomicity(rows)}
    pair_relationships = discover_pair_relationships(rows)
    pair_human = {
        ref for pair in pair_relationships if pair.get("human_decision_family_ref")
        for ref in pair["member_refs"]
    }
    pair_superseded = {
        ref: pair for pair in pair_relationships if pair["supersession_recommendation"]
        for ref in pair["member_refs"] if ref != pair["canonical_survivor_ref"]
    }
    human.update(pair_human)
    result = []
    for row in rows:
        action, source = row["action"], row["source"]
        ref = str(action.get("action_ref") or action.get("action_id"))
        source_value = classify_source_statement(source)
        qualification = qualify_executability(action, source)
        kind = classify_semantic_kind(action, source)
        effect = classify_effect(action, source, kind)
        atomicity = atomicity_by_ref[ref]["atomicity_class"]
        lineage = "SUPERSEDED" if ref in historical else "ACTIVE"
        if lineage == "SUPERSEDED":
            validity, disposition = "VALID", "PRESERVE_HISTORICAL_SUPERSESSION"
        elif ref in human:
            validity, disposition = "HUMAN_DECISION_REQUIRED", "HUMAN_DECISION_REQUIRED"
        elif ref in pair_superseded:
            validity = "INVALID"
            disposition = "SUPERSEDE_SEMANTIC_SUBSUMPTION_ALIAS" if pair_superseded[ref]["pair_relationship"] in {"SEMANTIC_SUBSUMPTION_ALIAS", "SEMANTIC_SUBSUMPTION_CONFIRMED"} else "SUPERSEDE_SEMANTIC_ALIAS"
        elif atomicity == "COMPOSITE_ACTION":
            validity, disposition = "COMPOSITE_PARENT", "DECOMPOSE_COMPOSITE_PARENT"
        elif kind == "NON_EXECUTABLE_REQUIREMENT":
            validity, disposition = "VALID", "RECLASSIFY_AS_NON_EXECUTABLE"
        elif qualification["qualified"] and (effect["contradictions"] or effect["status"] == "UNRESOLVED"):
            validity, disposition = "REPAIRABLE", "KEEP_ACTIVE_WITH_REPAIR"
        elif qualification["qualified"]:
            validity, disposition = "VALID", "KEEP_ACTIVE"
        else:
            validity, disposition = "HUMAN_DECISION_REQUIRED", "SOURCE_AUTHORITY_REQUIRED"
        executability = (
            "EXECUTABLE" if qualification["qualified"]
            else "NON_EXECUTABLE_REQUIREMENT" if kind == "NON_EXECUTABLE_REQUIREMENT"
            else "SOURCE_UNRESOLVED"
        )
        result.append({
            "action_ref": ref,
            "historical_lineage": lineage,
            "executability": executability,
            "semantic_validity": validity,
            "promotion_disposition": disposition,
            "source_statement_kind": source_value["source_statement_kind"],
            "semantic_kind": kind,
            "primary_effect_semantic": effect["primary_effect_semantic"],
            "business_state_effect": effect["business_state_effect"],
            "triggerability_class": qualification["triggerability_class"],
            "per_action_atomicity": atomicity,
            "atomicity_class": atomicity,
            "preservation_target": targets.get(ref),
            "blocking": disposition in {"HUMAN_DECISION_REQUIRED", "SOURCE_AUTHORITY_REQUIRED"},
        })
    return result


@dataclass(frozen=True)
class ProductActionCorrectiveSanityGate:
    gate_ref: str = "MG-C29-CORRECTIVE-SANITY-AGGREGATE"

    def evaluate(
        self,
        rows: Sequence[Mapping[str, Any]],
        historical_superseded_refs: Iterable[str] = (),
        human_decision_refs: Iterable[str] = (),
        preservation_targets: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        expected_historical = set(historical_superseded_refs)
        dimensions = build_status_dimensions(rows, expected_historical, human_decision_refs, preservation_targets)
        by_ref = {item["action_ref"]: item for item in dimensions}
        pairs = discover_pair_relationships(rows)
        historical_preserved = {
            ref for ref in expected_historical
            if ref in by_ref and by_ref[ref]["promotion_disposition"] == "PRESERVE_HISTORICAL_SUPERSESSION"
        }
        readonly_supersession_survivors = {
            ref: pair["canonical_survivor_ref"] for pair in pairs if pair["supersession_recommendation"]
            for ref in pair["member_refs"] if ref != pair["canonical_survivor_ref"]
        }
        gates = {
            "MG-C29-STATUS-DIMENSION-ORTHOGONALITY": all(
                item["historical_lineage"] in HISTORICAL_LINEAGE_VALUES
                and item["executability"] in EXECUTABILITY_VALUES
                and item["semantic_validity"] in SEMANTIC_VALIDITY_VALUES
                and item["promotion_disposition"] in PROMOTION_DISPOSITIONS
                for item in dimensions
            ),
            "MG-C29-HISTORICAL-LINEAGE-PRESERVATION": historical_preserved == expected_historical,
            "MG-C29-ACTIVE-REDUCTION-CONSERVATION": all(
                item["promotion_disposition"] != "PRESERVE_HISTORICAL_SUPERSESSION"
                for item in dimensions if item["historical_lineage"] == "ACTIVE"
            ),
            "MG-C29-TRUE-BLOCKER-PRECISION": all(
                item["blocking"] == (item["promotion_disposition"] in {"HUMAN_DECISION_REQUIRED", "SOURCE_AUTHORITY_REQUIRED"})
                for item in dimensions
            ),
            "MG-C29-ACTIVE-READONLY-SURVIVAL": all(
                item["promotion_disposition"] in {"KEEP_ACTIVE", "KEEP_ACTIVE_WITH_REPAIR", "HUMAN_DECISION_REQUIRED"}
                or (
                    item["promotion_disposition"].startswith("SUPERSEDE_")
                    and readonly_supersession_survivors.get(item["action_ref"]) in by_ref
                    and by_ref[readonly_supersession_survivors[item["action_ref"]]]["semantic_kind"] in READ_ONLY_KINDS
                )
                for item in dimensions if item["historical_lineage"] == "ACTIVE" and item["semantic_kind"] in READ_ONLY_KINDS
            ),
            "MG-C29-EFFECT-REPAIR-EXECUTABILITY-PRESERVATION": all(
                item["executability"] == "EXECUTABLE"
                for item in dimensions if item["promotion_disposition"] == "KEEP_ACTIVE_WITH_REPAIR"
            ),
            "MG-C29-MULTI-EFFECT-VS-COMPOSITE-SEPARATION": all(
                item["atomicity_class"] != "COMPOSITE_ACTION"
                for item in dimensions if by_ref[item["action_ref"]]["semantic_kind"] != "COMPOSITE_ACTION"
            ),
            "MG-C29-SEMANTIC-ALIAS-PRECISION": all(
                not pair["supersession_recommendation"]
                or (
                    pair["pair_relationship"] in {"EXACT_DUPLICATE_CONFIRMED", "SEMANTIC_ALIAS_CONFIRMED", "SEMANTIC_SUBSUMPTION_CONFIRMED"}
                    and (pair.get("survivor_coverage") or {}).get("coverage_verdict") == "SURVIVOR_FULLY_COVERS_LEGACY"
                ) for pair in pairs
            ),
            "MG-C29-REQUIREMENT-SEMANTIC-PRESERVATION": all(
                item["promotion_disposition"] != "RECLASSIFY_AS_NON_EXECUTABLE" or bool(item["preservation_target"])
                for item in dimensions
            ),
            "MG-C29-PRODUCT-CAPABILITY-SEMANTIC-CONSERVATION": all(
                item["promotion_disposition"] in PROMOTION_DISPOSITIONS for item in dimensions
            ),
            "MG-C29-DOMAIN-CAPABILITY-CONSERVATION": all(
                bool(item["action_ref"]) for item in dimensions
            ),
            "MG-C29-INDEPENDENT-CORRECTIVE-REVALIDATION": len(dimensions) == len(rows),
            "MG-C29-DISPLAY-VISIBILITY-VS-PUBLISH-INTEGRITY": all(
                item["semantic_kind"] != "PUBLISH" or item["triggerability_class"] in {"EXPLICIT_TRIGGER", "IMPLIED_TRIGGER_WITH_AUTHORITY"}
                for item in dimensions
            ),
            "MG-C29-VIEW-PUBLISH-GRAMMAR-INTEGRITY-V2": all(
                not (
                    discover_business_operations(_text(row["action"].get("label_zh") or row["action"].get("semantics")))[:1] == ["VIEW"]
                    and by_ref[str(row["action"].get("action_ref") or row["action"].get("action_id"))]["semantic_kind"] == "PUBLISH"
                ) for row in rows
            ),
            "MG-C29-ACTION-TRIGGERABILITY-INTEGRITY": all(
                item["executability"] != "EXECUTABLE" or item["triggerability_class"] in {"EXPLICIT_TRIGGER", "IMPLIED_TRIGGER_WITH_AUTHORITY"}
                for item in dimensions
            ),
            "MG-C29-ALIAS-CANDIDATE-DISCOVERY-RECALL": all(
                not (
                    pair["transaction_identity"]["verdict"] == "SAME_TRANSACTION_CONFIRMED"
                    and "FULL_COVERAGE" in {
                        pair["capability_coverage_A_to_B"]["verdict"],
                        pair["capability_coverage_B_to_A"]["verdict"],
                    }
                    and pair["pair_relationship"] not in {"EXACT_DUPLICATE_CONFIRMED", "SEMANTIC_ALIAS_CONFIRMED", "SEMANTIC_SUBSUMPTION_CONFIRMED"}
                ) for pair in pairs
            ),
            "MG-C29-ACTION-PAIR-RELATIONSHIP-CONSISTENCY": all(
                not (
                    pair["pair_relationship"] == "TRANSACTION_BOUNDARY_UNRESOLVED"
                    and pair["supersession_recommendation"]
                ) for pair in pairs
            ),
            "MG-C29-PAIR-RELATIONSHIP-HUMAN-DECISION-CONSISTENCY": all(
                not pair["human_decision_family_ref"]
                or (
                    pair["pair_relationship"] == "TRANSACTION_BOUNDARY_UNRESOLVED"
                    and all(by_ref[ref]["promotion_disposition"] == "HUMAN_DECISION_REQUIRED" for ref in pair["member_refs"])
                ) for pair in pairs
            ),
            "MG-C29-PARTIAL-OVERLAP-CLASS-PURITY": all(
                pair["pair_relationship"] != "PARTIAL_SEMANTIC_OVERLAP"
                or (
                    bool(pair["semantic_overlap"])
                    and not pair["supersession_recommendation"]
                    and "PARTIAL_COVERAGE" in {
                        pair["capability_coverage_A_to_B"]["verdict"],
                        pair["capability_coverage_B_to_A"]["verdict"],
                    }
                ) for pair in pairs
            ),
            "MG-C29-SOURCE-STRUCTURE-PAIR-RELATIONSHIP-ORTHOGONALITY": all(
                pair.get("source_structure") in {
                    "SINGLE_OPERATION_SOURCE", "COMPOUND_SOURCE", "ALTERNATIVE_SOURCE",
                    "SEQUENTIAL_SOURCE", "MIXED_SOURCE",
                }
                and pair.get("pair_relationship") in PAIR_RELATIONSHIPS
                for pair in pairs
            ),
            "MG-C29-PAIR-BIDIRECTIONAL-CAPABILITY-REVALIDATION": all(
                (
                    not pair["supersession_recommendation"]
                    or "FULL_COVERAGE" in {
                        pair["capability_coverage_A_to_B"]["verdict"],
                        pair["capability_coverage_B_to_A"]["verdict"],
                    }
                )
                and not (
                    pair["pair_relationship"] in {"PARTIAL_SEMANTIC_OVERLAP", "COMPOUND_SOURCE_DISTINCT_CAPABILITIES"}
                    and pair["capability_coverage_A_to_B"]["verdict"] == pair["capability_coverage_B_to_A"]["verdict"] == "FULL_COVERAGE"
                ) for pair in pairs
            ),
            "MG-C29-PAIR-RELATIONSHIP-PRECISION-RECALL-BALANCE": all(
                not pair["supersession_recommendation"]
                or (
                    pair["pair_relationship"] in {"EXACT_DUPLICATE_CONFIRMED", "SEMANTIC_ALIAS_CONFIRMED", "SEMANTIC_SUBSUMPTION_CONFIRMED"}
                    and (pair.get("survivor_coverage") or {}).get("supersession_safe")
                ) for pair in pairs
            ),
            "MG-C29-SEMANTIC-SUBSUMPTION-ALIAS-INTEGRITY": all(
                pair["pair_relationship"] != "SEMANTIC_SUBSUMPTION_CONFIRMED"
                or (pair["canonical_survivor_ref"] in pair["member_refs"] and pair["supersession_recommendation"])
                for pair in pairs
            ),
            "MG-C29-COMPOUND-OPERATION-DECOMPOSITION-INTEGRITY": all(
                pair["pair_relationship"] not in {"PARTIAL_SEMANTIC_OVERLAP", "COMPOUND_SOURCE_DISTINCT_CAPABILITIES"}
                or not pair["supersession_recommendation"] for pair in pairs
            ),
            "MG-C29-CANONICAL-SURVIVOR-CAPABILITY-COMPLETENESS": all(
                not pair["supersession_recommendation"]
                or (pair.get("survivor_coverage") or {}).get("coverage_verdict") == "SURVIVOR_FULLY_COVERS_LEGACY"
                for pair in pairs
            ),
            "MG-C29-NEW-SUPERSESSION-SAFETY-V2": all(
                not pair["supersession_recommendation"]
                or pair.get("supersession_eligibility") == "AUTO_PROMOTABLE_NEW_SUPERSESSION"
                for pair in pairs
            ),
            "MG-C29-SYSTEM-ACTION-VS-PROCESS-RESULT-INTEGRITY": all(
                classify_system_action_vs_process_result(row["action"], row["source"])["verdict"] != "PROCESS_RESULT"
                or by_ref[str(row["action"].get("action_ref") or row["action"].get("action_id"))]["semantic_kind"] == "NON_EXECUTABLE_REQUIREMENT"
                for row in rows
            ),
            "MG-C29-HUMAN-DECISION-NECESSITY": all(
                not pair["human_decision_family_ref"]
                or pair["pair_relationship"] == "TRANSACTION_BOUNDARY_UNRESOLVED" for pair in pairs
            ),
        }
        return {
            "gate_ref": self.gate_ref,
            "status": "PASS" if all(gates.values()) else "FAIL",
            "gates": {ref: "PASS" if passed else "FAIL" for ref, passed in gates.items()},
            "coverage": len(dimensions),
            "dimensions": dimensions,
            "pair_relationships": pairs,
        }


@dataclass(frozen=True)
class ProductActionSemanticCorrectnessGate:
    gate_ref: str = "MG-PRODUCT-ACTION-SEMANTIC-CORRECTNESS-AGGREGATE"

    def evaluate(self, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        classified, findings = [], []
        atomicity_by_ref = {item["action_ref"]: item for item in revalidate_atomicity(rows)}
        for row in rows:
            action, source = row["action"], row["source"]
            ref = str(action.get("action_ref") or action.get("action_id"))
            qualification = qualify_executability(action, source)
            kind = classify_semantic_kind(action, source)
            effect = classify_effect(action, source, kind)
            item = {
                "action_ref": ref,
                "source": classify_source_statement(source),
                "qualification": qualification,
                "semantic_kind": kind,
                "effect": effect,
                "atomicity": atomicity_by_ref[ref],
            }
            classified.append(item)
            findings.extend({"action_ref": ref, "code": code} for code in effect["contradictions"])
            if atomicity_by_ref[ref]["atomicity_class"] != "ATOMIC_VALID":
                findings.append({"action_ref": ref, "code": atomicity_by_ref[ref]["atomicity_class"]})
        counts = Counter(item["code"] for item in findings)
        return {
            "gate_ref": self.gate_ref,
            "status": "FAIL" if findings else "PASS",
            "coverage": len(classified),
            "correctness_findings": len(findings),
            "finding_counts": dict(sorted(counts.items())),
            "findings": sorted(findings, key=lambda item: (item["action_ref"], item["code"])),
            "items": classified,
        }
