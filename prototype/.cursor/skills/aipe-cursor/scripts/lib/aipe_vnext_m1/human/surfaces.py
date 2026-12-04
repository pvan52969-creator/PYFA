from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping

from .language_policy import HumanFacingLanguagePolicy
from .semantic_model import HumanReviewModel


def _human_name(item: Mapping[str, Any]) -> str:
    return str(item.get("human_name") or item.get("name_zh") or item.get("display_name") or item.get("label") or item.get("name") or "未命名项")


def _render_value(value: Any, depth: int = 0) -> List[str]:
    if value in (None, "", [], {}, ()):
        return ["- 当前没有适用内容。"]
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        if value.get("schema_version") == "AIPE_HUMAN_CRITICAL_PAGE_SUMMARY_V2":
            lines = [f"### {_human_name(value)}", ""]
            roles = "、".join(str(item) for item in value.get("primary_roles", ()))
            lines.extend([f"- 使用角色：{roles}", f"- 页面目的：{value.get('page_purpose', '')}",
                          f"- 主要任务：{value.get('primary_task', '')}"])
            groups = value.get("key_information_groups", ())
            lines.append("- 关键业务信息：" + "；".join(
                f"{item.get('human_name', '业务信息')}（{item.get('human_summary', '')}）" for item in groups))
            if value.get("query_filter_summary"):
                lines.append("- 查询与筛选：" + str(value["query_filter_summary"]))
            actions = value.get("contextual_action_summaries", ())
            if actions:
                lines.append("- 关键操作：" + "；".join(str(item.get("human_rule", "")) for item in actions))
            results = value.get("operation_result_summaries", ())
            if results:
                lines.append("- 操作结果：" + "；".join(str(item.get("human_summary", "")) for item in results))
            lines.append("- 数据范围：" + str(value.get("data_scope_summary", "")))
            carriers = value.get("interaction_carriers", ())
            if carriers:
                lines.append("- 交互方式：" + "；".join(str(item) for item in carriers))
            restrictions = value.get("important_restrictions", ())
            if restrictions:
                lines.append("- 重要限制：" + "；".join(str(item) for item in restrictions))
            lines.append("")
            return lines
        if value.get("summary"):
            return [f"- {value.get('human_name', '摘要')}：{value['summary']}"]
        if value.get("human_rule"):
            return ["- " + str(value["human_rule"])]
        if value.get("responsibility"):
            return [f"- {value.get('business_object', '相关业务信息')}：{value['responsibility']}（{value.get('information_group', '关键业务信息')}）。"]
        if value.get("data_scope_summary"):
            capabilities = "；".join(str(item) for item in value.get("business_capabilities", ()))
            return [f"- {_human_name(value)}：{capabilities}；数据范围为{value['data_scope_summary']}；{value.get('important_restrictions', '')}"]
        if value.get("main_transitions"):
            return [f"- {value.get('human_name', '业务流程')}：{value['main_transitions']}；{value.get('exception_paths', '')}{value.get('resubmission_rule', '')}"]
        if value.get("positioning"):
            return [f"- {_human_name(value)}：{value['positioning']}；{value.get('navigation_summary', '')}"]
        if value.get("purpose") and value.get("action_context"):
            return [f"- {_human_name(value)}：{value['purpose']}。{value['action_context']} {value.get('important_restrictions', '')}"]
        if any(key in value for key in ("human_name", "display_name", "label", "name", "name_zh")):
            summary = _human_name(value)
            ref = value.get("application_ref") or value.get("page_ref") or value.get("page_id") or value.get("role_ref") or value.get("role_id")
            return [f"- {summary}" + (f"（依据标识：{ref}）" if ref else "")]
        lines: List[str] = []
        for key, nested in value.items():
            lines.append(f"- {key}：")
            lines.extend("  " + line for line in _render_value(nested, depth + 1))
        return lines
    if isinstance(value, (list, tuple)):
        lines = []
        for item in value:
            if isinstance(item, Mapping):
                lines.extend(_render_value(item, depth))
            else:
                lines.append("- " + str(item))
        return lines or ["- 当前没有适用内容。"]
    return [str(value)]


class HumanSurfaceProjector:
    """All human-facing surfaces consume one semantic model and one language policy."""

    def __init__(self, locale: str = "zh-CN") -> None:
        self.language = HumanFacingLanguagePolicy(locale)

    def markdown(self, model: HumanReviewModel, title: str = "") -> str:
        lines = [f"# {model.gate} · {title or model.decision_goal}", "",
                 f"当前状态：{self.language.term(model.status)}", "", "本次确认目标：" + model.decision_goal, "",
                 "本次审阅范围：只审阅当前 Gate 的产品设计决策材料。", "", "原型边界：本阶段不恢复 Runtime、不重放完整原型。", ""]
        for index, section in enumerate(model.main_sections, 1):
            heading, value = section["title"], section["content"]
            lines.extend([f"## {index}、{heading}", ""])
            if heading == "菜单与页面" and isinstance(value, (list, tuple)):
                lines.extend(["| 页面 | 所属菜单 | 主要用途 | 主要角色 | 核心任务 | 数据范围 / 限制 |",
                              "|---|---|---|---|---|---|"])
                for row in value:
                    roles = "、".join(str(item) for item in row.get("main_roles", ())) or "按授权角色"
                    cells = (_human_name(row), row.get("menu", ""), row.get("purpose", ""), roles,
                             row.get("core_task", ""), row.get("scope_or_restriction", ""))
                    lines.append("| " + " | ".join(str(cell).replace("|", "｜").replace("\n", " ") for cell in cells) + " |")
                lines.append("")
            else:
                lines.extend([*_render_value(value), ""])
        explanations = self.language.decision_explanations()
        lines.extend(["## 决定说明", "", *[f"- {text}" for text in explanations.values()], ""])
        lines.extend(["# 依据与追溯（附录）", ""])
        for item in model.references:
            lines.append(f"- {item.get('authority_group', '权威来源')}：共 {item.get('source_count', 1)} 组来源（完整引用保存在 structured projection）。")
        lines.extend(["", "# 附录：机器校验摘要", "", f"- 投影校验：{model.machine_validation.get('projection_status', 'UNKNOWN')}"])
        raw_counts = model.machine_validation.get("raw_counts", {})
        aggregate_counts = model.machine_validation.get("aggregate_counts", {})
        if raw_counts:
            lines.append("- 覆盖：" + "；".join(f"{key} {value}" for key, value in raw_counts.items()))
        if aggregate_counts:
            lines.append("- 人类审阅聚合：" + "；".join(f"{key} {value}" for key, value in aggregate_counts.items()))
        if model.source_gaps:
            lines.append("- HUMAN_REVIEW_PROJECTION_SOURCE_GAP：" + ", ".join(item["missing_source"] for item in model.source_gaps))
        lines.append("")
        return "\n".join(lines)

    def decision_card(self, model: HumanReviewModel, machine_reason: Mapping[str, Any] = None) -> Dict[str, Any]:
        reason = self.language.decision_card(machine_reason or {"code": "UNKNOWN", "human_description": model.decision_goal})
        return {
            "card_type": "DECISION_CARD", "title": reason["title"], "summary": reason["summary"],
            "required_action": reason["required_action"], "choices": self.language.decision_explanations(),
            "machine_metadata": {**reason["machine_metadata"], "gate": model.gate, "model_sha256": model.semantic_sha256},
        }

    def decision_package(self, model: HumanReviewModel, *, known_facts: Iterable[str] = (),
                         recommended_option: str = "ACCEPT", alternatives: Iterable[str] = (),
                         business_impact: str = "") -> Dict[str, Any]:
        return {
            "schema_version": "AIPE_HUMAN_DECISION_PACKAGE_V1", "gate": model.gate,
            "question": model.decision_goal, "known_facts": list(known_facts) or [f"已按 {len(model.references)} 项权威来源生成当前决策材料。"],
            "source_evidence": list(model.references), "recommended_option": recommended_option,
            "alternatives": list(alternatives) or ["RETURN_WITH_NOTES", "REJECT"],
            "business_impact": business_impact or model.next_step,
            "human_response": self.language.decision_explanations(),
        }

    def checklist(self, model: HumanReviewModel) -> Mapping[str, Any]:
        return {"gate": model.gate, "items": list(model.review_checklist), "generated_from_model_sha256": model.semantic_sha256}

    def blocker(self, blocker: Mapping[str, Any], *, model: HumanReviewModel = None, waiting: bool = False) -> Dict[str, Any]:
        errors = blocker.get("errors", ()) if isinstance(blocker.get("errors", ()), (list, tuple)) else ()
        families: Dict[str, List[Mapping[str, Any]]] = {}
        for error in errors:
            if isinstance(error, Mapping):
                families.setdefault(str(error.get("root_cause") or error.get("family") or error.get("code") or "未分类问题"), []).append(error)
        projected = self.language.blocker(blocker, waiting=waiting)
        if families:
            projected["problem_families"] = [{"human_name": family, "occurrence_count": len(items)} for family, items in sorted(families.items())]
        if model is not None:
            projected["decision_context"] = model.decision_goal
            projected["agent_next_step"] = model.next_step or projected["agent_next_step"]
            projected["machine_metadata"]["model_sha256"] = model.semantic_sha256
        return projected

    def stage_summary(self, model: HumanReviewModel = None, **values: Any) -> Dict[str, Any]:
        if model is not None:
            values.setdefault("status", model.status)
            values.setdefault("work_done", "已形成当前 Gate 的人类审阅聚合材料。")
            values.setdefault("result", self.language.term(model.status))
            values.setdefault("next_step", model.next_step)
        result = self.language.stage_summary(**values)
        if model is not None:
            result["machine_metadata"]["model_sha256"] = model.semantic_sha256
        return result
