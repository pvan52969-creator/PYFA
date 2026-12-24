from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from .canonical_sources import CanonicalSourceRegistry
from .aggregation import HumanSemanticAggregator, validate_aggregate
from .semantic_model import HumanReviewModel


@dataclass(frozen=True)
class GateSourceContract:
    schema_version: str
    gate: str
    decision_goal: str
    required_sources: Tuple[str, ...]
    optional_sources: Tuple[str, ...]
    projection_sections: Tuple[str, ...]
    completeness_requirements: Tuple[str, ...]


GATE_SOURCE_CONTRACTS: Mapping[str, GateSourceContract] = {
    "HG-Q1": GateSourceContract(
        "AIPE_HG_Q1_SOURCE_CONTRACT_V1", "HG-Q1", "确认产品目标、目标用户、业务边界与关键约束",
        ("product_intent", "product_scope"), ("product_roles", "business_objects", "constraints", "requirement_evidence", "human_decisions"),
        ("当前需要确认什么", "建设目标", "目标用户", "业务范围", "不在范围", "核心业务能力", "关键约束", "已确认决策", "尚需判断的问题", "接受后下一步"),
        ("目标明确", "范围边界明确", "重大未决问题已披露")),
    "HG-Q2": GateSourceContract(
        "AIPE_HG_Q2_SOURCE_CONTRACT_V1", "HG-Q2", "确认产品结构、页面体验、权限和业务规则是否适合作为完整原型依据",
        ("applications", "product_roles", "pages"),
        ("application_applicability", "permissions", "data_scopes", "navigation", "routes", "page_tasks", "page_experience", "field_usage", "business_fields", "field_authority", "product_lifecycle", "product_actions", "action_supersession", "action_effects", "action_execution_paths", "action_placement", "visibility_projection", "carriers"),
        ("当前需要确认", "本轮关键变化", "产品整体结构", "角色与权限", "菜单与页面", "关键页面", "关键业务信息", "字段维护责任", "业务流程", "动态操作规则", "检查清单", "接受后下一步", "决定入口"),
        ("应用覆盖完整", "人工角色覆盖完整", "页面覆盖完整", "引用后置")),
    "HG-Q3": GateSourceContract(
        "AIPE_HG_Q3_SOURCE_CONTRACT_V1", "HG-Q3", "验收完整产品原型的实际页面、旅程、交互和响应式表现",
        ("prototype_registry", "prototype_validation"),
        ("pages", "journeys", "runtime_consumption", "responsive_validation", "interaction_validation", "prototype_defects", "human_functional_review"),
        ("产品当前实际形态", "关键旅程", "页面实现范围", "交互与表单", "响应式结果", "已验证场景", "已知缺陷", "验收检查项", "决定入口"),
        ("原型注册完整", "实际运行消费有证据", "响应式结果已披露")),
    "HG-D1": GateSourceContract(
        "AIPE_HG_D1_SOURCE_CONTRACT_V1", "HG-D1", "确认工程方案并授权在明确边界内构建",
        ("engineering_baseline",),
        ("architecture", "modules", "interfaces", "data_model", "dependencies", "security_baseline", "build_plan", "risks", "engineering_decisions"),
        ("工程边界", "总体架构", "关键技术方案", "数据与接口边界", "主要风险", "实施计划", "本次授权内容", "决定入口"),
        ("架构可决策", "实施边界明确", "主要风险已披露")),
    "HG-D2": GateSourceContract(
        "AIPE_HG_D2_SOURCE_CONTRACT_V1", "HG-D2", "验收最终构建、验证结果与交付物",
        ("build_result", "verification"),
        ("tests", "security", "delivery_package", "known_limitations", "release_evidence"),
        ("构建结果", "验证结果", "关键测试", "已知限制", "交付物", "交付条件判断", "决定入口"),
        ("构建结果明确", "验证证据完整", "限制和交付物已披露")),
}


def _records(value: Any, keys: Sequence[str]) -> Tuple[Mapping[str, Any], ...]:
    if isinstance(value, list):
        records = value
    elif isinstance(value, Mapping):
        declared_collection = any(key in value and isinstance(value.get(key), list) for key in keys)
        records = next((value[key] for key in keys if isinstance(value.get(key), list)), [])
        if not records and value and not declared_collection:
            records = [value]
    else:
        records = []
    normalized = [dict(item) for item in records if isinstance(item, Mapping)]
    return tuple(sorted(normalized, key=lambda item: tuple(str(item.get(key, "")) for key in ("application_ref", "parent_ref", "path", "route", "page_ref", "page_id", "role_ref", "role_id", "name", "label"))))


def _text(value: Any, keys: Sequence[str], empty: str = "当前权威来源未列出具体内容。") -> Any:
    if isinstance(value, Mapping):
        for key in keys:
            if key in value and value[key] not in (None, "", [], {}):
                return value[key]
    if value not in (None, "", [], {}):
        return value
    return empty


def _human_roles(value: Any) -> Tuple[Mapping[str, Any], ...]:
    roles = _records(value, ("roles", "product_roles", "actors"))
    return tuple(role for role in roles if role.get("human_facing", True) is not False
                 and str(role.get("role_type", role.get("actor_type", "HUMAN"))).upper() not in {"MACHINE", "SYSTEM", "SERVICE"})


def _critical(page: Mapping[str, Any]) -> bool:
    archetype = str(page.get("experience_archetype", "")).upper()
    task = " ".join(str(page.get(key, "")).upper() for key in ("primary_task", "task", "task_type", "experience_archetype"))
    mutability = str(page.get("mutability_scope", page.get("mutability", "NONE"))).upper()
    effects = {str(item).upper() for item in page.get("effect_types", ())}
    carriers = {str(item).upper() for item in page.get("carrier_modes", ())}
    semantic_words = ("REVIEW", "PUBLISH", "CONFIGURATION", "FORM", "WORKBENCH", "APPROVAL")
    material_effects = {"FIELD_MUTATION", "STATE_TRANSITION", "RELATIONSHIP_MUTATION", "CREATE_RECORD", "DELETE_OR_ARCHIVE", "REVIEW_DECISION", "CONFIGURATION", "ASSIGNMENT", "IMPORT_DATA", "SYSTEM_EFFECT"}
    return (archetype in {"APPLICATION_FORM", "REVIEW_QUEUE", "REVIEW_WORKBENCH", "MANAGEMENT_LIST", "SERVICE_ENTRY_PAGE"}
            or any(word in task for word in semantic_words) or mutability != "NONE"
            or bool(effects & material_effects) or bool(carriers & {"CARRIER", "PAGE_FORM", "CONFIRMATION"}))


def _topic(title: str, value: Any) -> Mapping[str, Any]:
    """One authority-backed human aggregate per decision topic; never return raw records."""
    if value in (None, "", [], {}, ()):
        return {"human_name": title, "summary": "当前权威来源没有适用内容。", "item_count": 0}
    if isinstance(value, str):
        return {"human_name": title, "summary": value, "item_count": 1}
    if isinstance(value, Mapping):
        summary = next((str(value[key]) for key in ("human_summary", "summary_zh", "summary", "goal", "result", "human_description", "description")
                        if value.get(key) not in (None, "", [], {})), "")
        collections = [item for item in value.values() if isinstance(item, list)]
        count = sum(len(item) for item in collections) or 1
        return {"human_name": title, "summary": summary or f"已汇总 {count} 项权威信息，供本次决策核对。", "item_count": count}
    if isinstance(value, (list, tuple)):
        summaries = [str(item) for item in value if isinstance(item, str)]
        return {"human_name": title, "summary": "；".join(summaries) if summaries else f"已汇总 {len(value)} 项权威信息，供本次决策核对。", "item_count": len(value)}
    return {"human_name": title, "summary": str(value), "item_count": 1}


class GateProjector:
    def __init__(self, registry: CanonicalSourceRegistry) -> None:
        self.registry = registry

    def project(self, gate: str) -> HumanReviewModel:
        contract = GATE_SOURCE_CONTRACTS.get(gate)
        if contract is None:
            raise ValueError("UNKNOWN_HUMAN_GATE:" + gate)
        before = self.registry.snapshot_hash()
        gaps = tuple({"missing_source": kind, "affected_section": contract.projection_sections[0], "gate_impact": "HUMAN_REVIEW_PROJECTION_SOURCE_GAP"}
                     for kind in contract.required_sources if self.registry.resolve(kind).status == "SOURCE_GAP")
        method = getattr(self, "_project_" + gate.lower().replace("-", "_"))
        model = method(contract, gaps)
        if before != self.registry.snapshot_hash():
            raise RuntimeError("HUMAN_PROJECTION_MACHINE_TRUTH_MUTATED")
        return model

    def _base(self, contract: GateSourceContract, gaps: Tuple[Mapping[str, str], ...], **values: Any) -> HumanReviewModel:
        used = tuple(dict.fromkeys((*contract.required_sources, *contract.optional_sources)))
        validation = {
            "source_contract": contract.schema_version,
            "projection_status": "HUMAN_REVIEW_PROJECTION_SOURCE_GAP" if gaps else "PASS",
            "completeness_requirements": list(contract.completeness_requirements),
        }
        values.setdefault("status", "SOURCE_GAP" if gaps else "READY_FOR_HUMAN_REVIEW")
        values.setdefault("references", self.registry.references(used))
        values.setdefault("machine_validation", validation)
        values.setdefault("source_gaps", gaps)
        return HumanReviewModel(gate=contract.gate, decision_goal=contract.decision_goal, **values)

    def _project_hg_q1(self, contract: GateSourceContract, gaps: Tuple[Mapping[str, str], ...]) -> HumanReviewModel:
        intent, scope = self.registry.get("product_intent", {}), self.registry.get("product_scope", {})
        roles = _human_roles(self.registry.get("product_roles", []))
        sections = {
            "当前需要确认什么": contract.decision_goal,
            "建设目标": _topic("建设目标", _text(intent, ("goal", "goals", "intent", "positioning"))),
            "目标用户": roles,
            "业务范围": _topic("业务范围", _text(scope, ("in_scope", "scope", "capabilities"))),
            "不在范围": _topic("不在范围", _text(scope, ("out_of_scope", "excluded"))),
            "核心业务能力": _topic("核心业务能力", self.registry.get("business_objects", {})),
            "关键约束": _topic("关键约束", self.registry.get("constraints", {})),
            "已确认决策": _topic("已确认决策", self.registry.get("human_decisions", {})),
            "尚需判断的问题": _topic("尚需判断的问题", _text(intent, ("open_questions", "human_questions"), "当前没有额外未决问题。")),
            "接受后下一步": "继续建立产品功能模型与设计方向。",
        }
        return self._base(contract, gaps, sections=sections, roles=roles, next_step="进入产品功能建模与设计准备。")

    def _project_hg_q2(self, contract: GateSourceContract, gaps: Tuple[Mapping[str, str], ...]) -> HumanReviewModel:
        aggregate = HumanSemanticAggregator(self.registry).aggregate_q2(_critical)
        integrity = validate_aggregate(aggregate)
        if integrity["status"] != "PASS":
            validation_gap = ({"missing_source": "HUMAN_AGGREGATION_INTEGRITY", "affected_section": "聚合校验",
                               "gate_impact": "HUMAN_REVIEW_PROJECTION_VALIDATION_FAILED"},)
            gaps = tuple((*gaps, *validation_gap))
        sections = {
            "当前需要确认": contract.decision_goal,
            "本轮关键变化": _text(self.registry.get("human_decisions", {}), ("changes", "design_changes"), "本轮按当前权威来源生成完整设计决策视图。"),
            "产品整体结构": aggregate.application_summaries,
            "角色与权限": aggregate.role_capability_summaries,
            "菜单与页面": aggregate.navigation_page_inventory,
            "关键页面": aggregate.critical_page_summaries,
            "字段维护责任": aggregate.field_responsibility_groups,
            "业务流程": aggregate.lifecycle_family_summaries,
            "动态操作规则": aggregate.contextual_action_summaries,
            "检查清单": aggregate.review_checklist,
            "接受后下一步": "按已确认设计基线生成并验证完整产品原型。",
            "决定入口": "请选择接受、带意见退回或拒绝。",
        }
        model = self._base(contract, gaps, sections=sections,
                          applications=aggregate.application_summaries, roles=aggregate.role_capability_summaries,
                          data_scopes=aggregate.data_scope_summaries,
                          navigation=tuple({"human_name": str(row.get("human_name") or row.get("label") or row.get("name") or "菜单入口"), "application_ref": row.get("application_ref", "")}
                                           for row in _records(self.registry.get("navigation", []), ("navigation", "items", "nodes"))),
                          pages=aggregate.navigation_page_inventory,
                          critical_pages=aggregate.critical_page_summaries,
                          field_responsibilities=aggregate.field_responsibility_groups,
                          lifecycles=aggregate.lifecycle_family_summaries, key_actions=aggregate.contextual_action_summaries,
                          review_checklist=aggregate.review_checklist, next_step="生成完整产品原型并进入 HG-Q3。",
                          references=aggregate.reference_groups,
                          aggregate_model=aggregate.structured())
        validation = dict(model.machine_validation)
        validation.update(aggregate.machine_validation_snapshot)
        validation["aggregation_integrity"] = integrity
        return HumanReviewModel(**{**model.__dict__, "machine_validation": validation})

    def _project_hg_q3(self, contract: GateSourceContract, gaps: Tuple[Mapping[str, str], ...]) -> HumanReviewModel:
        pages = _records(self.registry.get("pages", self.registry.get("prototype_registry", [])), ("pages", "page_registry", "entries"))
        journeys = _records(self.registry.get("journeys", []), ("journeys", "items"))
        defects = _records(self.registry.get("prototype_defects", []), ("defects", "items"))
        checklist = ("逐条走查关键业务旅程", "核对页面、弹窗、抽屉和表单交互", "检查 375px 与 1440px 响应式结果", "确认已知缺陷是否可接受")
        sections = {
            "产品当前实际形态": _topic("产品当前实际形态", self.registry.get("prototype_registry", {})),
            "关键旅程": _topic("关键旅程", journeys), "页面实现范围": _topic("页面实现范围", pages),
            "交互与表单": _topic("交互与表单", self.registry.get("interaction_validation", {})),
            "响应式结果": _topic("响应式结果", self.registry.get("responsive_validation", {})),
            "已验证场景": _topic("已验证场景", self.registry.get("prototype_validation", {})),
            "已知缺陷": _topic("已知缺陷", defects or "当前来源未记录已知缺陷。"), "验收检查项": checklist,
            "决定入口": "请选择接受、带意见退回或拒绝。",
        }
        return self._base(contract, gaps, sections=sections, pages=pages, review_checklist=checklist,
                          next_step="形成产品基线并准备 PRD 与工程方案。")

    def _project_hg_d1(self, contract: GateSourceContract, gaps: Tuple[Mapping[str, str], ...]) -> HumanReviewModel:
        sections = {
            "工程边界": _topic("工程边界", self.registry.get("engineering_baseline", {})),
            "总体架构": _topic("总体架构", self.registry.get("architecture", {})),
            "关键技术方案": _topic("关键技术方案", self.registry.get("modules", {})),
            "数据与接口边界": _topic("数据与接口边界", self.registry.get("interfaces", {})),
            "主要风险": _topic("主要风险", self.registry.get("risks", {})),
            "实施计划": _topic("实施计划", self.registry.get("build_plan", {})), "本次授权内容": contract.decision_goal,
            "决定入口": "请选择授权、带意见退回或拒绝。",
        }
        return self._base(contract, gaps, sections=sections, next_step="在授权边界内构建、测试和验证。")

    def _project_hg_d2(self, contract: GateSourceContract, gaps: Tuple[Mapping[str, str], ...]) -> HumanReviewModel:
        tests = _records(self.registry.get("tests", []), ("tests", "results", "items"))
        sections = {
            "构建结果": _topic("构建结果", self.registry.get("build_result", {})),
            "验证结果": _topic("验证结果", self.registry.get("verification", {})),
            "关键测试": _topic("关键测试", tests),
            "已知限制": _topic("已知限制", self.registry.get("known_limitations", "当前来源未记录已知限制。")),
            "交付物": _topic("交付物", self.registry.get("delivery_package", {})),
            "交付条件判断": _topic("交付条件判断", self.registry.get("release_evidence", {})),
            "决定入口": "请选择接受、带意见退回或拒绝。",
        }
        return self._base(contract, gaps, sections=sections, review_checklist=("构建结果与范围一致", "关键测试通过", "安全结果已披露", "交付物可用", "已知限制可接受"), next_step="完成交付或按意见修订。")


class HumanGateProjectionFramework:
    schema_version = "AIPE_HUMAN_GATE_PROJECTION_FRAMEWORK_V1"

    def __init__(self, registry: CanonicalSourceRegistry) -> None:
        self.registry = registry

    def project(self, gate: str) -> HumanReviewModel:
        return GateProjector(self.registry).project(gate)
