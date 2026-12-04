"""Deterministic Chinese-first Markdown renderer for a validated projection."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


def render_human_review(projection: Mapping[str, Any], attention_items: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 产品方向审阅稿", "", "> 这是 Agent 基于已接受机器事实生成的只读投影，不是产品权威，也不代表方向已被接受。", ""]
    for section in projection["sections"]:
        lines.extend([f"## {section['title']}", ""])
        for statement in section["statements"]:
            prefix = ""
            if statement["statement_kind"] == "WORKING_ASSUMPTION":
                prefix = "当前假设："
            elif statement["statement_kind"] == "AGENT_RECOMMENDATION":
                prefix = "Agent 推荐方向（非权威）："
            elif statement["statement_kind"] == "AGENT_INTERPRETATION":
                prefix = "Agent 解读（非权威）："
            lines.extend([f"- {prefix}{statement['text']}", ""])
    lines.extend(["## 建议你重点判断", ""])
    if not attention_items:
        lines.extend(["当前没有识别出必须由 Human 显式判断的新事项。", ""])
    for index, item in enumerate(attention_items, 1):
        lines.extend([
            f"### {index}. {item['topic']}", "",
            f"Agent 解读（非权威）：{item['why_human_should_care']}", "",
            f"需要判断：{item['decision_needed']}", "",
            f"Agent 推荐方向（非权威）：{item['current_agent_recommendation']}", "",
        ])
        if item.get("options"):
            lines.extend(["可选方向：", ""])
            for option in item["options"]:
                lines.extend([f"- {option['label']}：{option['impact']}；权衡：{option['tradeoff']}", ""])
    lines.extend([
        "## 证据与 Trace（按需展开）", "",
        "正文中的每个实质陈述均通过结构化投影中的 statement ID 连接到 Goal、Decision、Candidate 或 Finding 来源；机器 ID 不在正文展开。", "",
    ])
    return "\n".join(lines).rstrip() + "\n"
