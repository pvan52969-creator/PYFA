from __future__ import annotations

import copy
from typing import Any

from aipe_vnext_m2.product.contracts import create_candidate
from aipe_vnext_m2.projection import build_projection_context, canonical_hash
from tests.m2.r4_fixtures import AUTHORITY, DECISIONS, GOAL, SCOPE, content


def candidate(*, many_low_level_facts: bool = False) -> dict[str, Any]:
    value = content()
    if many_low_level_facts:
        for index in range(30):
            value["actions"].append({"action_id": f"ACTION::LOW_{index:02d}", "human_label": f"低层动作{index}", "aliases": [], "source_refs": [], "actor_refs": ["ROLE::STUDENT"], "task_value": "低层实现细节", "page_ref": "PAGE::APPLY"})
        for index in range(40):
            value["fields"].append({"field_id": f"FIELD::LOW_{index:02d}", "human_label": f"低层字段{index}", "aliases": [], "source_refs": [], "purpose": "低层记录细节", "page_refs": ["PAGE::APPLY"]})
    return create_candidate("R5_FIXTURE", {"created_by": "R5_FIXTURE", "authority": "NON_AUTHORITATIVE", "activation": "NOT_ACTIVE"}, value)


def finding(finding_id: str, *, severity: str = "MAJOR", category: str = "ROLE_TASK") -> dict[str, Any]:
    return {
        "finding_id": finding_id, "authority_class": "REVIEW_FINDING_NON_AUTHORITATIVE", "status": "OPEN",
        "severity": severity, "category": category,
        "problem_statement": "角色责任与核心任务之间存在结构性歧义。",
        "goal_impact": "可能削弱申请到结果闭环。", "user_impact": "用户不清楚自己的责任和下一步。",
        "recommendation": "明确角色责任区域。", "confidence": "HIGH",
    }


def finding_set(subject: dict[str, Any], *, grouped: bool = False, severe: bool = True) -> dict[str, Any]:
    findings = [finding("R5-FINDING-001", severity="MAJOR" if severe else "MODERATE")]
    if grouped:
        findings.append(finding("R5-FINDING-002", category="ACTION_ACTOR_USEFULNESS"))
    value = {
        "schema_version": "AIPE_M2_PRODUCT_CRITIC_FINDING_SET_V1", "authority_class": "REVIEW_FINDING_SET_NON_AUTHORITATIVE",
        "critic_run_id": "CRITIC::R5::FIXTURE", "candidate_id": subject["candidate_id"],
        "candidate_version": subject["candidate_version"], "candidate_hash": subject["candidate_hash"],
        "finding_count": len(findings), "findings": findings,
    }
    value["finding_set_hash"] = canonical_hash(value)
    return value


def args(*, many_low_level_facts: bool = False, grouped: bool = False, decision_gap: bool = False) -> dict[str, Any]:
    subject = candidate(many_low_level_facts=many_low_level_facts)
    assumptions = []
    if decision_gap:
        assumptions = [{"id": "ASSUME::REVIEW_OWNERSHIP", "statement": "暂定由集中审核团队处理全部申请。", "decision_gap": True}]
    return {
        "projection_run_id": "PROJECTION::R5::TEST", "projection_id": "R5_PROJECTION_TEST",
        "candidate_value": subject, "goal": copy.deepcopy(GOAL), "scope": list(SCOPE),
        "accepted_decisions": copy.deepcopy(DECISIONS), "finding_set": finding_set(subject, grouped=grouped),
        "authority_snapshot_ref": copy.deepcopy(AUTHORITY), "important_assumptions": assumptions,
        "capability_context": {"status": "ESTABLISHED"}, "source_paths": ["/accepted/r3", "/accepted/r4"],
    }


def response_for_args(run_args: dict[str, Any], *, attention: bool | None = None) -> dict[str, Any]:
    context = build_projection_context(
        candidate_value=run_args["candidate_value"], goal=run_args["goal"], scope=run_args["scope"],
        accepted_decisions=run_args["accepted_decisions"], finding_set=run_args["finding_set"],
        authority_snapshot_ref=run_args["authority_snapshot_ref"], important_assumptions=run_args["important_assumptions"],
        capability_context=run_args["capability_context"], source_paths=run_args["source_paths"],
    )
    expected = context["expected_recall"]
    atom_for = context["projection_support_index"]["source_to_atom"]
    def statements(text, kind, refs, level="PRIMARY", status="SUPPORTED"):
        if kind == "AGENT_RECOMMENDATION":
            statement_type = "AGENT_RECOMMENDATION"
        elif kind == "AGENT_INTERPRETATION":
            statement_type = "INFERRED_FOR_REVIEW"
        else:
            statement_type = "SUPPORTED_FACT"
        return {
            "text": "" if statement_type == "SUPPORTED_FACT" else text,
            "statement_type": statement_type,
            "statement_kind": kind,
            "support_status": status,
            "source_refs": refs,
            "support_atom_refs": [atom_for[ref] for ref in refs],
            "human_relevance": "用于判断当前产品方向。",
            "attention_level": level,
        }
    decisions = [statements(f"已确认：{context['source_catalog'][ref]['content']['statement']}", "ACCEPTED_DECISION", [ref], "SECONDARY") for ref in expected["accepted_decisions"]]
    findings = expected["critical_major_findings"] or context["all_finding_refs"]
    sections = [
        {"section_id": "WHAT", "title": "我们正在做什么", "statements": [statements(run_args["goal"]["statement"], "PRODUCT_CLAIM", expected["goal"] + ["INTENT::ACCEPTED_R3"])]},
        {"section_id": "ACTORS", "title": "核心用户与核心任务", "statements": [statements("学生负责提交、跟踪和补正；审核员负责审核与退回。", "PRODUCT_CLAIM", expected["core_actors"])]},
        {"section_id": "STRUCTURE", "title": "Agent 提议的整体产品结构", "statements": [statements("产品按申请、进度、审核队列、审核与结果职责组织。", "PRODUCT_CLAIM", expected["major_product_structure"])]},
        {"section_id": "JOURNEYS", "title": "核心用户旅程", "statements": [statements("发起申请 → 审核 → 必要时退回补正 → 状态反馈 → 查看结果。", "PRODUCT_CLAIM", expected["core_journeys"])]},
        {"section_id": "DIRECTION", "title": "重要产品设计方向", "statements": [statements("当前结构强调按任务阶段衔接责任。", "AGENT_INTERPRETATION", expected["core_journeys"] + expected["major_product_structure"][:1], status="INFERRED_FOR_REVIEW")]},
        {"section_id": "DECISIONS", "title": "已确认的关键决策", "statements": decisions},
        {"section_id": "ISSUES", "title": "当前仍存在的重要问题", "statements": [statements("角色责任与可执行任务需要作为一个根问题重点确认。", "FINDING_SUMMARY", findings)]},
    ]
    if context["assumption_refs"]:
        sections.append({"section_id": "ASSUMPTIONS", "title": "当前假设与待验证前提", "statements": [statements("集中审核团队承担全部申请的处理责任。", "WORKING_ASSUMPTION", context["assumption_refs"])]})
    use_attention = bool(context["expected_recall"]["decision_gaps"]) if attention is None else attention
    attention_items = []
    if use_attention:
        refs = context["expected_recall"]["decision_gaps"] or findings
        attention_items.append({
            "category": "DECISION_GAP" if context["expected_recall"]["decision_gaps"] else "CRITIC_MAJOR_CONCERN",
            "topic": "审核责任归属", "why_human_should_care": "责任归属会改变用户边界和主要工作流。",
            "current_agent_recommendation": "建议由明确的审核角色承担，并保留业务域差异。",
            "decision_needed": "确认集中审核还是按业务域分工。", "source_refs": refs,
            "premise_atom_refs": [atom_for[ref] for ref in refs],
            "confidence": "HIGH", "options": [{"label": "集中审核", "impact": "统一入口", "tradeoff": "领域差异较弱"}, {"label": "分域审核", "impact": "责任清晰", "tradeoff": "协作成本更高"}],
        })
    return {"executive_summary": "面向申请与审核闭环的产品方向审阅。", "sections": sections, "attention_items": attention_items}
