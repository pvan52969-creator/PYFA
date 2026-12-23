from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional


ZH_CN_TERMS: Mapping[str, str] = {
    "SUPERSEDED": "已归并的历史操作",
    "RECORD_VARIANT": "记录类型 / 申请类型",
    "STATE_INDEPENDENT": "不依赖当前业务状态的操作",
    "DATA_SCOPE": "数据范围",
    "PASS": "已通过",
    "FAIL": "未通过",
    "BLOCKED": "已阻塞",
    "WAITING_FOR_HUMAN_DECISION": "等待人工决定",
    "NOT_APPLICABLE": "不适用",
    "SOURCE_GAP": "来源不足",
    "READY_FOR_HUMAN_REVIEW": "等待人工审阅",
}

ZH_CN_PHRASES: Mapping[str, str] = {
    "decision.accept": "接受（ACCEPT）：确认当前内容可作为后续工作的依据，Agent 将按已确认范围继续。",
    "decision.return": "带意见退回（RETURN_WITH_NOTES）：保留方向，但需按意见修订后再次提交确认。",
    "decision.reject": "拒绝（REJECT）：当前方向不可继续，需要重新收敛方案或范围。",
    "reason.PRODUCT_SEMANTIC_GAP": "当前仍有业务规则无法从已有需求确定，需要补充确认后才能继续。",
    "reason.HUMAN_REVIEW_PROJECTION_SOURCE_GAP": "当前决策材料缺少必要的权威来源，补齐并重新投影后才能继续。",
    "reason.UNKNOWN": "当前条件尚不足以继续，需要先完成原因核对。",
    "card.title": "需要你的决定",
    "card.summary": "当前已整理出一项需要人工判断的业务问题。",
    "card.action": "请查看已知事实、影响与选项后作出决定。",
    "blocker.title": "当前流程已暂停",
    "waiting.title": "当前正在等待人工决定",
}


@dataclass(frozen=True)
class HumanFacingLanguagePolicy:
    """Projection-only language policy; canonical machine values stay unchanged."""

    locale: str = "zh-CN"

    def __post_init__(self) -> None:
        if self.locale != "zh-CN":
            raise ValueError("UNSUPPORTED_HUMAN_LOCALE:" + self.locale)

    def term(self, value: Any) -> str:
        text = str(value)
        return ZH_CN_TERMS.get(text, text)

    def phrase(self, key: str, fallback: Optional[str] = None) -> str:
        return ZH_CN_PHRASES.get(key, fallback or ZH_CN_PHRASES["reason.UNKNOWN"])

    def reason(self, code: str, human_description: Optional[str] = None) -> Dict[str, str]:
        summary = (human_description or "").strip() or self.phrase("reason." + code)
        return {"summary": summary, "machine_code": code}

    def decision_explanations(self) -> Mapping[str, str]:
        return {
            "ACCEPT": self.phrase("decision.accept"),
            "RETURN_WITH_NOTES": self.phrase("decision.return"),
            "REJECT": self.phrase("decision.reject"),
        }

    def decision_card(self, machine_reason: Mapping[str, Any]) -> Dict[str, Any]:
        code = str(machine_reason.get("code", "UNKNOWN"))
        projected = self.reason(code, machine_reason.get("human_description") or machine_reason.get("description"))
        return {
            "title": self.phrase("card.title"),
            "summary": projected["summary"],
            "required_action": self.phrase("card.action"),
            "machine_metadata": {"reason_code": code},
        }

    def blocker(self, blocker: Mapping[str, Any], *, waiting: bool = False) -> Dict[str, Any]:
        code = str(blocker.get("code", "UNKNOWN"))
        projected = self.reason(code, blocker.get("human_description") or blocker.get("summary"))
        needs_human = bool(blocker.get("human_decision_required", waiting))
        return {
            "title": self.phrase("waiting.title" if waiting else "blocker.title"),
            "what_happened": projected["summary"],
            "why_stopped": str(blocker.get("why_stopped") or "继续处理前必须先满足当前缺失条件。"),
            "human_decision_required": needs_human,
            "human_question": str(blocker.get("human_question") or ("请补充或确认上述业务信息。" if needs_human else "")),
            "agent_next_step": str(blocker.get("agent_next_step") or ("收到决定后重新校验并继续。" if needs_human else "Agent 将补齐可自动处理的条件后重试。")),
            "machine_metadata": {"code": code},
        }

    def stage_summary(self, *, status: str, work_done: str, result: str,
                      blocker: Optional[Mapping[str, Any]] = None, next_step: str = "") -> Dict[str, Any]:
        projected_blocker = self.blocker(blocker or {}) if blocker else None
        return {
            "work_done": work_done,
            "result": result,
            "human_needed": status == "WAITING_FOR_HUMAN_DECISION" or bool(projected_blocker and projected_blocker["human_decision_required"]),
            "current_blocker": projected_blocker,
            "next_step": next_step,
            "machine_metadata": {"status": status},
        }
