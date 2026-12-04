from __future__ import annotations

from typing import Any, Dict, Mapping

from aipe_vnext_m1.human import AcceptanceCard, ContextForm, DecisionCard


class QuickHumanInteractionFactory:
    MANDATORY = ("HG-Q1", "HG-Q2", "HG-Q3")
    CONTEXT_FIELDS = (
        ("organization_context", "客户/组织上下文", True),
        ("project_goal", "项目目标", True),
        ("primary_users", "主要用户", True),
        ("scope_assumptions", "范围假设", True),
        ("business_constraints", "业务约束", True),
        ("known_data_sources", "已知数据源", False),
        ("delivery_constraints", "交付约束", True),
        ("visual_preference", "视觉偏好", False),
        ("reference_products", "参考产品", False),
        ("special_business_rules", "特殊业务规则", False),
    )
    CONDITIONAL_REASONS = {
        "HUMAN_INFORMATION_REQUIRED",
        "HUMAN_DECISION_GAP",
        "PRODUCT_CHANGE_REQUIRED",
        "SECURITY_COMPLIANCE_BLOCKER",
        "PATTERN_BREAK",
        "AUTO_REPAIR_EXHAUSTED",
        "HIGH_COST_ENGINEERING",
    }

    @staticmethod
    def context_scope(fields: Mapping[str, Any], candidate_hashes: Mapping[str, str]) -> Dict[str, Any]:
        rendered_fields = tuple({"field_id": field_id, "label": label, "required": required,
                                 "value": fields.get(field_id)}
                                for field_id, label, required in QuickHumanInteractionFactory.CONTEXT_FIELDS)
        return {
            "gate_id": "HG-Q1", "gate_type": "CONTEXT",
            "reason": "PRODUCT_SCOPE_REQUIRES_HUMAN_CONTEXT_ACCEPTANCE", "resume_node": "PRODUCT_SCOPE_ACCEPTANCE",
            "card": ContextForm("第 1/5 个关键确认 · 产品目标确认", "确认完整性机器校验后的产品目标、范围、角色、对象、规则与待决事项", "填写或确认范围",
                                rendered_fields),
            "allowed_decisions": ("PROVIDE_INFORMATION", "ACCEPT", "RETURN_WITH_NOTES"),
            "candidate_hashes": dict(candidate_hashes),
        }

    @staticmethod
    def design_calibration(summary: Mapping[str, Any], candidate_hashes: Mapping[str, str]) -> Dict[str, Any]:
        return {
            "gate_id": "HG-Q2", "gate_type": "DECISION",
            "reason": "REPRESENTATIVE_DESIGN_REQUIRES_HUMAN_CALIBRATION",
            "resume_node": "DESIGN_CALIBRATION_ACCEPTANCE",
            "card": DecisionCard("代表性设计校准", "接受设计基线或定向退回", "选择处理结论",
                                 tuple(summary.get("candidates", ())), tuple(summary.get("evidence_refs", ()))),
            "allowed_decisions": ("ACCEPT", "RETURN_WITH_NOTES"), "candidate_hashes": dict(candidate_hashes),
        }

    @staticmethod
    def product_baseline_acceptance(summary: Mapping[str, Any], candidate_hashes: Mapping[str, str]) -> Dict[str, Any]:
        return {
            "gate_id": "HG-Q3", "gate_type": "ACCEPTANCE",
            "reason": "FULL_PRODUCT_BASELINE_REQUIRES_HUMAN_ACCEPTANCE",
            "resume_node": "FULL_PRODUCT_BASELINE_ACCEPTANCE",
            "card": AcceptanceCard("完整产品基线验收", "确认产品功能模型、聚合原型与跨端旅程的一致性", "给出验收结论",
                                   tuple(summary.get("evidence_refs", ()))),
            "allowed_decisions": ("ACCEPT", "ACCEPT_WITH_NOTES", "RETURN_WITH_NOTES", "REJECT"),
            "candidate_hashes": dict(candidate_hashes),
        }

    @staticmethod
    def prototype_acceptance(summary: Mapping[str, Any], candidate_hashes: Mapping[str, str]) -> Dict[str, Any]:
        """Compatibility method; HG-Q3 canonical semantics are product-baseline acceptance."""
        return QuickHumanInteractionFactory.product_baseline_acceptance(summary, candidate_hashes)

    @staticmethod
    def conditional(reason: str, summary: Mapping[str, Any],
                    candidate_hashes: Mapping[str, str]) -> Dict[str, Any]:
        if reason not in QuickHumanInteractionFactory.CONDITIONAL_REASONS:
            raise ValueError("UNKNOWN_CONDITIONAL_HUMAN_REASON")
        gate_id = str(summary.get("gate_id", "")).strip()
        if not gate_id:
            raise ValueError("CONDITIONAL_GATE_ID_REQUIRED")
        common = {
            "gate_id": gate_id,
            "reason": reason,
            "resume_node": str(summary.get("resume_node", "")),
            "candidate_hashes": dict(candidate_hashes),
        }
        if reason == "HUMAN_INFORMATION_REQUIRED":
            return {
                **common,
                "gate_type": "CONTEXT",
                "card": ContextForm(
                    str(summary.get("title", "补充必要信息")),
                    str(summary.get("description", "提供当前执行无法可靠推断的事实")),
                    str(summary.get("action_label", "提交信息")),
                    tuple(summary.get("fields", ())),
                ),
                "allowed_decisions": ("PROVIDE_INFORMATION",),
            }
        return {
            **common,
            "gate_type": "DECISION",
            "card": DecisionCard(
                str(summary.get("title", "条件决策")),
                str(summary.get("description", reason)),
                str(summary.get("action_label", "提交决定")),
                tuple(summary.get("candidates", ())),
                tuple(summary.get("evidence_refs", ())),
            ),
            "allowed_decisions": tuple(summary.get(
                "allowed_decisions", ("ACCEPT", "RETURN_WITH_NOTES", "REJECT")
            )),
        }
