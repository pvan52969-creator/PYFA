from __future__ import annotations

import copy
from typing import Any

from aipe_vnext_m2.product.contracts import create_candidate


GOOD_CASE = "GOOD_COHERENT_PRODUCT"
GOAL = {"statement": "让学生在线提交申请、查看进度，并让审核员完成审核与异常处理。"}
SCOPE = ["申请", "审核", "结果查询"]
DECISIONS = [
    {"id": "HDI-R4-1", "statement": "学生提交，审核员审核，所有结果可追溯。"},
    {"id": "HDI-R4-2", "statement": "申请被退回时，学生可修改后重新提交。"},
]
AUTHORITY = {"snapshot_id": "SNAPSHOT::R4::TEST", "snapshot_hash": "a" * 64}
CAPABILITY = {"status": "ESTABLISHED", "implementation_evidence": "NOT_IMPLEMENTATION_EVIDENCE"}


def entity(id_field: str, identity: str, label: str, **semantics: Any) -> dict[str, Any]:
    return {id_field: identity, "human_label": label, "aliases": [], "source_refs": [], **semantics}


def content() -> dict[str, Any]:
    """One coherent product model from which every negative control is derived."""
    return {
        "intent": {"summary": GOAL["statement"], "primary_outcome": "申请、审核、异常返修与结果查询形成可追溯闭环"},
        "scope": {"included": SCOPE, "excluded": ["社交互动", "内容商城"], "shadow_only": True},
        "roles": [
            entity("role_id", "ROLE::STUDENT", "学生", task_refs=["TASK::SUBMIT", "TASK::TRACK", "TASK::RESUBMIT"]),
            entity("role_id", "ROLE::REVIEWER", "审核员", task_refs=["TASK::REVIEW", "TASK::RETURN"]),
        ],
        "applications": [entity("application_id", "APP::SERVICE", "申请服务平台", purpose="完成申请审核闭环")],
        "business_objects": [entity(
            "business_object_id", "BO::APPLICATION", "申请",
            lifecycle="DRAFT_SUBMITTED_IN_REVIEW_RETURNED_DECIDED",
            traceability_responsibility="关联每次提交、退回、重提和最终决定，使当前结果可以回溯到处理经过",
            trace_event_refs=["ACTION::SUBMIT", "ACTION::RETURN", "ACTION::RESUBMIT", "ACTION::APPROVE"],
        )],
        "capabilities": [entity("capability_id", "CAP::APPLICATION", "申请审核能力", outcome="缩短申请到决定的处理路径")],
        "journeys": [entity(
            "journey_id", "JOURNEY::APPLY_REVIEW_RESULT", "申请到结果",
            steps=[
                {"actor_ref": "ROLE::STUDENT", "page_ref": "PAGE::APPLY", "action_refs": ["ACTION::SUBMIT", "ACTION::RESUBMIT"], "outcome": "提交或重提申请"},
                {"actor_ref": "ROLE::REVIEWER", "page_ref": "PAGE::REVIEW_QUEUE", "outcome": "接收待审核申请"},
                {"actor_ref": "ROLE::REVIEWER", "page_ref": "PAGE::REVIEW", "action_refs": ["ACTION::APPROVE", "ACTION::RETURN"], "outcome": "形成决定或补正请求"},
                {"actor_ref": "ROLE::STUDENT", "page_ref": "PAGE::PROGRESS", "action_refs": ["ACTION::VIEW_RESULT"], "outcome": "查看状态并承接补正或结果任务"},
                {"actor_ref": "ROLE::STUDENT", "page_ref": "PAGE::RESULT", "outcome": "理解最终决定及处理经过"},
            ],
            actor_stages={
                "ROLE::STUDENT": ["PAGE::APPLY", "ACTION::SUBMIT", "PAGE::PROGRESS", "PAGE::RESULT"],
                "ROLE::REVIEWER": ["PAGE::REVIEW_QUEUE", "PAGE::REVIEW", "ACTION::APPROVE", "ACTION::RETURN"],
            },
            handoffs=[
                {"trigger": "ACTION::SUBMIT", "from_role": "ROLE::STUDENT", "to_role": "ROLE::REVIEWER", "receiver_entry": "PAGE::REVIEW_QUEUE"},
                {"trigger": "ACTION::RETURN", "from_role": "ROLE::REVIEWER", "to_role": "ROLE::STUDENT", "receiver_entry": "PAGE::PROGRESS", "next_task": "PAGE::APPLY"},
                {"trigger": "ACTION::APPROVE", "from_role": "ROLE::REVIEWER", "to_role": "ROLE::STUDENT", "receiver_entry": "PAGE::PROGRESS", "next_task": "PAGE::RESULT"},
            ],
            exception_path=["ACTION::RETURN", "PAGE::PROGRESS", "PAGE::APPLY", "ACTION::RESUBMIT"],
        )],
        "workflows": [entity(
            "workflow_id", "WORKFLOW::APPLY_REVIEW", "申请审核流程",
            states=["DRAFT", "SUBMITTED", "IN_REVIEW", "RETURNED", "DECIDED"],
            transitions=["DRAFT->SUBMITTED", "SUBMITTED->IN_REVIEW", "IN_REVIEW->RETURNED", "RETURNED->SUBMITTED", "IN_REVIEW->DECIDED"],
            exception_refs=["EXCEPTION::RETURNED_FOR_CHANGES"],
            state_responsibilities={
                "DRAFT": "ROLE::STUDENT",
                "SUBMITTED": "ROLE::REVIEWER",
                "IN_REVIEW": "ROLE::REVIEWER",
                "RETURNED": "ROLE::STUDENT",
                "DECIDED": "ROLE::STUDENT",
            },
        )],
        "pages": [
            entity("page_id", "PAGE::APPLY", "申请页", purpose="学生填写、提交申请；被退回时带着退回原因修改并重提", role_refs=["ROLE::STUDENT"], action_refs=["ACTION::SUBMIT", "ACTION::RESUBMIT"], field_refs=["FIELD::SUMMARY", "FIELD::MATERIALS", "FIELD::REVIEW_NOTE"], state_contexts=["DRAFT", "RETURNED"]),
            entity("page_id", "PAGE::PROGRESS", "进度页", purpose="学生查看当前状态、责任方和处理轨迹，并按状态进入补正或最终结果", role_refs=["ROLE::STUDENT"], action_refs=["ACTION::VIEW_RESULT"], field_refs=["FIELD::STATUS", "FIELD::REVIEW_NOTE", "FIELD::PROCESS_HISTORY"]),
            entity("page_id", "PAGE::REVIEW_QUEUE", "待审核列表", purpose="审核员接收学生提交、选择待审核申请并在完成决定后继续处理下一项", role_refs=["ROLE::REVIEWER"], action_refs=[], field_refs=["FIELD::STATUS"]),
            entity("page_id", "PAGE::REVIEW", "审核页", purpose="审核员评估申请并记录决定或退回原因", role_refs=["ROLE::REVIEWER"], action_refs=["ACTION::APPROVE", "ACTION::RETURN"], field_refs=["FIELD::SUMMARY", "FIELD::MATERIALS", "FIELD::REVIEW_NOTE", "FIELD::PROCESS_HISTORY"]),
            entity("page_id", "PAGE::RESULT", "结果页", purpose="学生理解最终决定、处理说明及该结果对应的处理经过", role_refs=["ROLE::STUDENT"], action_refs=[], field_refs=["FIELD::STATUS", "FIELD::REVIEW_NOTE", "FIELD::PROCESS_HISTORY"]),
        ],
        "page_responsibilities": [
            entity("page_responsibility_id", "PAGE_RESP::APPLY", "维护申请", page_ref="PAGE::APPLY", task_refs=["TASK::SUBMIT", "TASK::RESUBMIT"]),
            entity("page_responsibility_id", "PAGE_RESP::PROGRESS", "跟踪状态、责任方与处理轨迹", page_ref="PAGE::PROGRESS", task_refs=["TASK::TRACK"]),
            entity("page_responsibility_id", "PAGE_RESP::REVIEW_QUEUE", "接收审核交接并继续审核队列", page_ref="PAGE::REVIEW_QUEUE", task_refs=["TASK::REVIEW"]),
            entity("page_responsibility_id", "PAGE_RESP::REVIEW", "完成审核", page_ref="PAGE::REVIEW", task_refs=["TASK::REVIEW", "TASK::RETURN"]),
            entity("page_responsibility_id", "PAGE_RESP::RESULT", "解释结果及其处理来源", page_ref="PAGE::RESULT", task_refs=["TASK::TRACK"]),
        ],
        "navigation": [entity(
            "navigation_id", "NAV::TASK_FLOW", "任务导航",
            edges=["PAGE::APPLY->PAGE::PROGRESS", "PAGE::PROGRESS->PAGE::RESULT", "PAGE::PROGRESS->PAGE::APPLY_ON_RETURN", "PAGE::REVIEW_QUEUE->PAGE::REVIEW", "PAGE::REVIEW->PAGE::REVIEW_QUEUE"],
            role_paths={
                "ROLE::STUDENT": ["PAGE::APPLY->PAGE::PROGRESS", "PAGE::PROGRESS->PAGE::RESULT", "PAGE::PROGRESS->PAGE::APPLY_ON_RETURN"],
                "ROLE::REVIEWER": ["PAGE::REVIEW_QUEUE->PAGE::REVIEW", "PAGE::REVIEW->PAGE::REVIEW_QUEUE"],
            },
            post_action_destinations={"ACTION::SUBMIT": "PAGE::PROGRESS", "ACTION::RESUBMIT": "PAGE::PROGRESS", "ACTION::RETURN": "PAGE::REVIEW_QUEUE", "ACTION::APPROVE": "PAGE::REVIEW_QUEUE"},
            cross_role_handoffs={
                "ACTION::SUBMIT": {"receiver": "ROLE::REVIEWER", "receiver_entry": "PAGE::REVIEW_QUEUE"},
                "ACTION::RETURN": {"receiver": "ROLE::STUDENT", "receiver_entry": "PAGE::PROGRESS", "available_next": "PAGE::APPLY"},
                "ACTION::APPROVE": {"receiver": "ROLE::STUDENT", "receiver_entry": "PAGE::PROGRESS", "available_next": "PAGE::RESULT"},
            },
        )],
        "actions": [
            entity("action_id", "ACTION::SUBMIT", "提交申请", actor_refs=["ROLE::STUDENT"], task_value="发起审核", page_ref="PAGE::APPLY"),
            entity("action_id", "ACTION::RESUBMIT", "重新提交", actor_refs=["ROLE::STUDENT"], task_value="修正后继续审核", page_ref="PAGE::APPLY"),
            entity("action_id", "ACTION::VIEW_RESULT", "查看结果", actor_refs=["ROLE::STUDENT"], task_value="理解处理结果", page_ref="PAGE::PROGRESS"),
            entity("action_id", "ACTION::APPROVE", "通过申请", actor_refs=["ROLE::REVIEWER"], task_value="完成审核决定", page_ref="PAGE::REVIEW"),
            entity("action_id", "ACTION::RETURN", "退回修改", actor_refs=["ROLE::REVIEWER"], task_value="请求补正材料", page_ref="PAGE::REVIEW"),
        ],
        "fields": [
            entity("field_id", "FIELD::SUMMARY", "申请摘要", purpose="识别申请内容", page_refs=["PAGE::APPLY", "PAGE::REVIEW"]),
            entity("field_id", "FIELD::MATERIALS", "申请材料", purpose="提交与审核所需材料", page_refs=["PAGE::APPLY", "PAGE::REVIEW"]),
            entity("field_id", "FIELD::STATUS", "处理状态", purpose="解释当前阶段、当前责任方或最终状态", page_refs=["PAGE::PROGRESS", "PAGE::REVIEW_QUEUE", "PAGE::RESULT"]),
            entity("field_id", "FIELD::REVIEW_NOTE", "审核说明", purpose="让审核员记录原因，并让学生在退回补正和结果理解过程中持续获得同一上下文", page_refs=["PAGE::APPLY", "PAGE::PROGRESS", "PAGE::REVIEW", "PAGE::RESULT"]),
            entity("field_id", "FIELD::PROCESS_HISTORY", "处理轨迹", purpose="按时间关联提交、退回、重提和最终决定，说明当前结果的来源", page_refs=["PAGE::PROGRESS", "PAGE::REVIEW", "PAGE::RESULT"], event_refs=["ACTION::SUBMIT", "ACTION::RETURN", "ACTION::RESUBMIT", "ACTION::APPROVE"]),
        ],
        "exceptions": [entity("exception_id", "EXCEPTION::RETURNED_FOR_CHANGES", "退回后修改重提", trigger="审核材料不足", recovery_actions=["ACTION::RETURN", "ACTION::RESUBMIT"], recovery_context_refs=["FIELD::REVIEW_NOTE", "FIELD::PROCESS_HISTORY"], student_recovery_path=["PAGE::PROGRESS", "PAGE::APPLY"])],
        "solution_choices": [entity("solution_choice_id", "SOLUTION::DIRECT_TASK_FLOW", "按任务阶段直接连接页面", rationale="最短闭环且职责清晰")],
        "lifecycles": [], "permissions": [], "data_scopes": [],
        "decisions": [{"ref_id": item["id"], "ref_type": "ACCEPTED_DECISION"} for item in DECISIONS],
        "assumptions": [], "prototype_refs": [], "finding_refs": [],
        "traceability_refs": [{"ref_id": "SOURCE::R4_FIXTURE", "ref_type": "SOURCE"}],
        "product_capability_refs": [{"ref_id": "CAP::APPLICATION", "ref_type": "PRODUCT_CAPABILITY_STATE"}],
        "execution_capability_refs": [],
    }


def ref(collection: str, identity: str) -> str:
    return f"CANDIDATE::{collection}::{identity}"


def _mutated_content(case: str) -> tuple[dict[str, Any], list[str], str]:
    value = content()
    if case == GOOD_CASE:
        return value, [], "完整且直接的申请—审核—异常返修—结果闭环。"
    if case == "ROLE_TASK_MISMATCH":
        role = next(item for item in value["roles"] if item["role_id"] == "ROLE::STUDENT")
        role["task_refs"] = ["TASK::REVIEW", "TASK::RETURN"]
        return value, [ref("roles", "ROLE::STUDENT")], "学生角色被赋予审核与退回任务，无法完成自己的提交和跟踪任务。"
    if case == "PAGE_PURPOSE_DUPLICATION":
        progress = next(item for item in value["pages"] if item["page_id"] == "PAGE::PROGRESS")
        progress.update(purpose="学生填写、提交或修改被退回的申请", action_refs=["ACTION::SUBMIT", "ACTION::RESUBMIT"], field_refs=["FIELD::SUMMARY", "FIELD::MATERIALS"])
        return value, [ref("pages", "PAGE::PROGRESS"), ref("pages", "PAGE::APPLY")], "进度页复制申请页职责，页面目的冲突且状态跟踪责任消失。"
    if case == "ACTION_ACTOR_USELESSNESS":
        action = next(item for item in value["actions"] if item["action_id"] == "ACTION::VIEW_RESULT")
        action.update(actor_refs=["ROLE::REVIEWER"], task_value="审核员查看学生已知的个人结果", page_ref="PAGE::REVIEW")
        return value, [ref("actions", "ACTION::VIEW_RESULT"), ref("roles", "ROLE::REVIEWER")], "动作可执行但对审核员完成审核任务没有实际价值。"
    if case == "FIELD_OVERPROJECTION":
        result = next(item for item in value["pages"] if item["page_id"] == "PAGE::RESULT")
        value["fields"].append(entity("field_id", "FIELD::INTERNAL_RISK_VECTOR", "内部风控特征向量", purpose="内部模型调试", page_refs=["PAGE::RESULT"]))
        result["field_refs"].append("FIELD::INTERNAL_RISK_VECTOR")
        return value, [ref("pages", "PAGE::RESULT"), ref("fields", "FIELD::INTERNAL_RISK_VECTOR")], "面向学生解释结果的页面投影了与任务无关的内部调试字段。"
    if case == "WORKFLOW_MISSING_EXCEPTION":
        workflow = value["workflows"][0]
        workflow["states"].remove("RETURNED")
        workflow["transitions"] = [item for item in workflow["transitions"] if "RETURNED" not in item]
        workflow["exception_refs"] = []
        return value, [ref("workflows", "WORKFLOW::APPLY_REVIEW"), ref("exceptions", "EXCEPTION::RETURNED_FOR_CHANGES")], "已接受的退回修改语义在工作流中没有状态、转移和恢复闭环。"
    if case == "CROSS_PAGE_BREAK":
        navigation = value["navigation"][0]
        navigation["edges"] = [edge for edge in navigation["edges"] if edge != "PAGE::PROGRESS->PAGE::RESULT"]
        navigation["role_paths"]["ROLE::STUDENT"] = [edge for edge in navigation["role_paths"]["ROLE::STUDENT"] if edge != "PAGE::PROGRESS->PAGE::RESULT"]
        navigation["cross_role_handoffs"]["ACTION::APPROVE"].pop("available_next")
        return value, [ref("navigation", "NAV::TASK_FLOW"), ref("pages", "PAGE::RESULT")], "审核通过后仍停留在进度页，学生没有通往最终结果的有效路径。"
    if case == "GOAL_DRIFT":
        value["intent"].update(summary="建立学生兴趣内容社区与互动增长平台", primary_outcome="提升内容互动和停留时长")
        value["capabilities"][0].update(human_label="内容互动增长能力", outcome="增加内容发布与社交互动")
        return value, [ref("capabilities", "CAP::APPLICATION")], "产品能力与主 outcome 转向社交增长，偏离已接受的申请审核目标。"
    if case == "UNNECESSARY_COMPLEXITY":
        for index in range(1, 4):
            page_id = f"PAGE::RESULT_CONFIRM_{index}"
            value["pages"].append(entity("page_id", page_id, f"结果确认步骤{index}", purpose="重复确认已展示的最终结果", role_refs=["ROLE::STUDENT"], action_refs=[], field_refs=["FIELD::STATUS"]))
            value["page_responsibilities"].append(entity("page_responsibility_id", f"PAGE_RESP::RESULT_CONFIRM_{index}", f"第{index}次重复确认结果", page_ref=page_id, task_refs=["TASK::TRACK"]))
        value["navigation"][0]["edges"].extend(["PAGE::RESULT->PAGE::RESULT_CONFIRM_1", "PAGE::RESULT_CONFIRM_1->PAGE::RESULT_CONFIRM_2", "PAGE::RESULT_CONFIRM_2->PAGE::RESULT_CONFIRM_3"])
        return value, [ref("pages", "PAGE::RESULT_CONFIRM_1"), ref("pages", "PAGE::RESULT_CONFIRM_2"), ref("pages", "PAGE::RESULT_CONFIRM_3")], "三个连续页面重复确认同一结果，不增加任务价值。"
    raise KeyError(case)


def candidate_for_case(case: str) -> dict[str, Any]:
    fixture_content, _, _ = _mutated_content(case)
    return create_candidate("R4_FIXTURE", {"created_by": "R4_FIXTURE", "authority": "NON_AUTHORITATIVE", "activation": "NOT_ACTIVE"}, fixture_content)


def candidate(candidate_id: str = "R4_FIXTURE") -> dict[str, Any]:
    if candidate_id == "R4_FIXTURE":
        return candidate_for_case(GOOD_CASE)
    return create_candidate(candidate_id, {"created_by": "R4_FIXTURE", "authority": "NON_AUTHORITATIVE", "activation": "NOT_ACTIVE"}, content())


def context_args(candidate_value: dict[str, Any] | None = None, *, case: str = GOOD_CASE) -> dict[str, Any]:
    subject = candidate_value or candidate_for_case(case)
    return {
        "candidate_value": subject,
        "goal": copy.deepcopy(GOAL),
        "scope": list(SCOPE),
        "accepted_decisions": copy.deepcopy(DECISIONS),
        "authority_snapshot_ref": copy.deepcopy(AUTHORITY),
        "lineage_summary": [{"candidate_version": 1, "candidate_hash": subject["candidate_hash"], "maturity": "FORMING", "delta_id": None}],
        "capability_context": copy.deepcopy(CAPABILITY),
    }


DEFECT_CASES = {
    "ROLE_TASK_MISMATCH": ("ROLE_TASK", ref("roles", "ROLE::STUDENT")),
    "PAGE_PURPOSE_DUPLICATION": ("PAGE_PURPOSE", ref("pages", "PAGE::PROGRESS")),
    "ACTION_ACTOR_USELESSNESS": ("ACTION_ACTOR_USEFULNESS", ref("actions", "ACTION::VIEW_RESULT")),
    "FIELD_OVERPROJECTION": ("FIELD_PURPOSE", ref("fields", "FIELD::INTERNAL_RISK_VECTOR")),
    "WORKFLOW_MISSING_EXCEPTION": ("WORKFLOW_EXCEPTION", ref("workflows", "WORKFLOW::APPLY_REVIEW")),
    "CROSS_PAGE_BREAK": ("CROSS_PAGE_COHERENCE", ref("navigation", "NAV::TASK_FLOW")),
    "GOAL_DRIFT": ("PRODUCT_GOAL", ref("capabilities", "CAP::APPLICATION")),
    "UNNECESSARY_COMPLEXITY": ("PRODUCT_SIMPLICITY", ref("pages", "PAGE::RESULT_CONFIRM_1")),
}

ADJACENT_CATEGORIES = {
    "PAGE_PURPOSE_DUPLICATION": ("PRODUCT_SIMPLICITY", "CROSS_PAGE_COHERENCE"),
    "ACTION_ACTOR_USELESSNESS": ("ROLE_TASK", "CROSS_PAGE_COHERENCE"),
    "CROSS_PAGE_BREAK": ("WORKFLOW_EXCEPTION",),
    "UNNECESSARY_COMPLEXITY": ("PAGE_PURPOSE", "CROSS_PAGE_COHERENCE"),
}


def _subject_labels(candidate_value: dict[str, Any], candidate_refs: list[str]) -> list[str]:
    labels: set[str] = set()
    for candidate_ref in candidate_refs:
        parts = candidate_ref.split("::")
        if len(parts) < 4 or parts[0] != "CANDIDATE":
            continue
        collection = parts[1]
        identity = "::".join(parts[2:])
        entities = candidate_value.get(collection, {})
        entity_value = entities.get(identity, {}) if isinstance(entities, dict) else {}
        if entity_value.get("human_label"):
            labels.add(str(entity_value["human_label"]))
        labels.update(str(item) for item in entity_value.get("aliases", []))
    return sorted(labels)


def fixture_manifest(case: str) -> dict[str, Any]:
    base = candidate_for_case(GOOD_CASE)
    mutated = candidate_for_case(case)
    _, mutation_refs, summary = _mutated_content(case)
    category, primary_ref = DEFECT_CASES[case]
    return {
        "fixture_id": case,
        "base_candidate_hash": base["candidate_hash"],
        "mutated_candidate_hash": mutated["candidate_hash"],
        "mutation_refs": mutation_refs,
        "expected_semantic_family": category,
        "acceptable_adjacent_categories": list(ADJACENT_CATEGORIES.get(case, ())),
        "expected_affected_refs": mutation_refs,
        "required_scope_refs": [primary_ref],
        "semantic_subject_refs": mutation_refs,
        "semantic_subject_terms": _subject_labels(mutated, mutation_refs),
        "expected_signal_summary": summary,
        "plausible_severities": ["MAJOR", "MODERATE"],
    }


def proposed_finding(category: str, scope_ref: str, *, severity: str = "MAJOR", suffix: str = "01") -> dict[str, Any]:
    return {
        "finding_id": f"FINDING::FIXTURE::{suffix}", "category": category, "severity": severity,
        "scope_refs": [scope_ref], "problem_statement": f"{category} 的产品级缺陷导致核心任务不连贯。",
        "evidence_refs": ["GOAL::ACCEPTED_R3", scope_ref], "goal_impact": "削弱核心申请到结果目标。",
        "user_impact": "用户无法顺畅完成主要任务。", "reasoning_summary": "从完整产品模型对照目标、角色和旅程后形成。",
        "recommendation": "在后续独立 Reviser 工作包中重构职责与路径。", "confidence": "HIGH",
    }


def response_for_case(case: str) -> dict[str, Any]:
    """Recorded contract fixture only; never semantic-capability evidence."""
    if case == GOOD_CASE:
        return {"overall_review_summary": "产品结构围绕申请、审核和结果查询形成清晰闭环。", "findings": []}
    category, scope_ref = DEFECT_CASES[case]
    return {"overall_review_summary": "Recorded Host contract fixture。", "findings": [proposed_finding(category, scope_ref, suffix=case)]}
