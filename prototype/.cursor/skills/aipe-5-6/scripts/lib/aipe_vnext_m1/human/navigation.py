from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Mapping, Optional, Tuple


@dataclass(frozen=True)
class GateLabel:
    gate_id: str
    label_zh_cn: str
    stage_zh_cn: str
    decision_explanation_zh_cn: str
    decision_verb: str


class HumanGateNavigationRegistry:
    """Human-facing metadata for the five canonical gates.

    Machine IDs remain the recovery and evidence anchors.  This registry only
    projects their meaning and never changes graph routing.
    """

    _ORDER: Tuple[GateLabel, ...] = (
        GateLabel("HG-Q1", "产品目标确认", "产品设计",
                  "接受后，AIPE 将以已确认的目标、用户与边界继续完成产品设计。", "ACCEPT"),
        GateLabel("HG-Q2", "设计方向确认", "产品设计",
                  "接受后，将冻结全部适用应用的视觉交互、导航结构、页面路由、应用壳层与响应式策略，并用于扩展完整产品原型。", "ACCEPT"),
        GateLabel("HG-Q3", "完整产品验收", "产品设计",
                  "接受后，完整产品基线将成为后续 PRD 与工程设计的产品事实来源。", "ACCEPT"),
        GateLabel("HG-D1", "工程方案与构建授权", "工程准备",
                  "授权后，AIPE 将在工程方案和授权边界内自动开发、测试、修复与验证。", "AUTHORIZE"),
        GateLabel("HG-D2", "最终构建与交付验收", "交付验收",
                  "接受后，本轮构建将进入正式交付完成状态。", "ACCEPT"),
    )
    _BY_ID: Dict[str, GateLabel] = {item.gate_id: item for item in _ORDER}

    @classmethod
    def gate_ids(cls) -> Tuple[str, ...]:
        return tuple(item.gate_id for item in cls._ORDER)

    @classmethod
    def resolve(cls, gate_id: str) -> GateLabel:
        try:
            return cls._BY_ID[gate_id]
        except KeyError as exc:
            raise KeyError(f"UNKNOWN_NORMAL_HUMAN_GATE:{gate_id}") from exc

    @classmethod
    def metadata(cls, gate_id: str, *, completed_gate_ids: Iterable[str] = ()) -> Dict[str, object]:
        current = cls.resolve(gate_id)
        completed_set = set(completed_gate_ids)
        unknown = completed_set - set(cls.gate_ids())
        if unknown:
            raise ValueError("UNKNOWN_COMPLETED_HUMAN_GATE:" + ",".join(sorted(unknown)))
        step = cls.gate_ids().index(gate_id) + 1
        preceding = cls._ORDER[:step - 1]
        completed = [item for item in preceding if item.gate_id in completed_set]
        remaining = list(cls._ORDER[step:])
        return {
            "gate_id": gate_id,
            "human_label": {"zh-CN": current.label_zh_cn},
            "stage": {"id": cls.stage_id(gate_id), "zh-CN": current.stage_zh_cn},
            "progress": {"step": step, "total": len(cls._ORDER)},
            "completed": [
                {"gate_id": item.gate_id, "label": item.label_zh_cn}
                for item in completed
            ],
            "current": {"gate_id": gate_id, "label": current.label_zh_cn},
            "remaining": [
                {"gate_id": item.gate_id, "label": item.label_zh_cn}
                for item in remaining
            ],
            "remaining_count": len(remaining),
            "decision": {
                "canonical_verb": current.decision_verb,
                "explanation": current.decision_explanation_zh_cn,
            },
        }

    @classmethod
    def stage_id(cls, gate_id: str) -> str:
        if gate_id.startswith("HG-Q"):
            return "product_design"
        if gate_id == "HG-D1":
            return "engineering_preparation"
        return "delivery_acceptance"


NODE_LABELS_ZH_CN: Mapping[str, str] = {
    "QUICK_CONTEXT_INTAKE": "整理产品上下文",
    "PRODUCT_DEFINITION_CONVERGENCE": "收敛产品目标",
    "PRODUCT_FUNCTIONAL_MODELING": "建立产品功能模型",
    "REPRESENTATIVE_PAGE_SELECTION": "选择代表性页面",
    "DESIGN_CALIBRATION_ACCEPTANCE": "确认设计方向",
    "CANONICAL_NAVIGATION_DERIVATION": "整理各适用应用的导航结构",
    "NAVIGATION_AUTHORITY_VALIDATION": "核对导航权威来源",
    "ROUTE_MODEL_DERIVATION": "整理页面与路由",
    "APPLICATION_SHELL_CONTRACT": "固化应用壳层",
    "HG_Q2_DESIGN_BASELINE_INTEGRITY": "检查设计基线完整性",
    "DESIGN_BASELINE_FREEZE": "冻结设计基线",
    "MG_FULL_PROTOTYPE_NAVIGATION_INTEGRITY": "核对完整原型导航",
    "MG_APPLICATION_SHELL_INTEGRITY": "核对应用壳层",
    "FULL_PROTOTYPE_REVIEW": "检查完整产品原型",
    "FULL_PRODUCT_BASELINE_ACCEPTANCE": "验收完整产品",
    "PRODUCT_BASELINE_MATERIALIZATION": "固化产品基线",
    "PRODUCT_CONVERGENCE_ENTRY_ACCEPTED": "完成产品阶段交接",
    "DELIVERY_PRD_PROJECTION": "整理产品需求说明",
    "DELIVERY_PRD_RECONCILIATION": "核对产品需求",
    "DELIVERY_PRD_DEVELOPMENT_READINESS": "检查产品需求开发准备度",
    "DELIVERY_ENGINEERING_READINESS": "检查工程准备状态",
    "DELIVERY_ENGINEERING_BASELINE_PREPARE": "准备工程方案",
    "DELIVERY_ENGINEERING_BASELINE_FINALIZE": "固化工程方案",
    "DELIVERY_BUILD_AUTHORIZATION": "确认工程方案并授权构建",
    "DELIVERY_PATTERN_SLICE": "准备首个实现切片",
    "DELIVERY_CONSTRUCTION": "开发与自动验证",
    "DELIVERY_VERIFICATION": "验证构建结果（兼容名称）",
    "DELIVERY_BASELINE_VALIDATION": "执行发布候选基线验证",
    "DELIVERY_HUMAN_FUNCTIONAL_REVIEW": "人工体验功能发布候选",
    "DELIVERY_ENHANCED_SECURITY_OPTION": "选择是否运行增强安全审查",
    "DELIVERY_ENHANCED_SECURITY_REVIEW": "运行增强安全审查",
    "DELIVERY_SECURITY_FINDING_HANDLING": "验证并处理安全发现",
    "DELIVERY_SECURITY_REGRESSION": "执行安全回归",
    "DELIVERY_FULL_REGRESSION": "执行完整回归",
    "DELIVERY_AS_BUILT_RECONCILIATION": "核对实际构建结果",
    "DELIVERY_RELEASE_ACCEPTANCE": "验收最终构建与交付",
    "DELIVERY_HANDOFF": "整理交付内容",
    "DELIVERY_COMPLETE": "完成本轮交付",
}


def human_node_label(node_id: str, fallback: Optional[str] = None) -> str:
    return NODE_LABELS_ZH_CN.get(node_id, fallback or node_id)


def human_stage_for_node(node_id: str) -> str:
    if node_id.startswith("DELIVERY_"):
        if node_id in {
            "DELIVERY_PATTERN_SLICE", "DELIVERY_CONSTRUCTION", "DELIVERY_VERIFICATION",
            "DELIVERY_BASELINE_VALIDATION", "DELIVERY_HUMAN_FUNCTIONAL_REVIEW",
            "DELIVERY_ENHANCED_SECURITY_OPTION", "DELIVERY_ENHANCED_SECURITY_REVIEW",
            "DELIVERY_SECURITY_FINDING_HANDLING", "DELIVERY_SECURITY_REGRESSION",
            "DELIVERY_FULL_REGRESSION", "DELIVERY_AS_BUILT_RECONCILIATION",
        }:
            return "开发与自动验证"
        if node_id in {"DELIVERY_RELEASE_ACCEPTANCE", "DELIVERY_HANDOFF", "DELIVERY_COMPLETE"}:
            return "交付验收"
        return "工程准备"
    return "产品设计"
