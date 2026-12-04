from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Tuple

from .canonical_sources import semantic_hash


@dataclass(frozen=True)
class HumanReviewModel:
    gate: str
    decision_goal: str
    status: str
    sections: Mapping[str, Any]
    applications: Tuple[Mapping[str, Any], ...] = ()
    roles: Tuple[Mapping[str, Any], ...] = ()
    permissions: Tuple[Mapping[str, Any], ...] = ()
    data_scopes: Tuple[Mapping[str, Any], ...] = ()
    navigation: Tuple[Mapping[str, Any], ...] = ()
    pages: Tuple[Mapping[str, Any], ...] = ()
    critical_pages: Tuple[Mapping[str, Any], ...] = ()
    field_responsibilities: Tuple[Mapping[str, Any], ...] = ()
    business_rules: Tuple[Mapping[str, Any], ...] = ()
    lifecycles: Tuple[Mapping[str, Any], ...] = ()
    key_actions: Tuple[Mapping[str, Any], ...] = ()
    review_checklist: Tuple[str, ...] = ()
    next_step: str = ""
    references: Tuple[Mapping[str, str], ...] = ()
    machine_validation: Mapping[str, Any] = field(default_factory=dict)
    source_gaps: Tuple[Mapping[str, str], ...] = ()
    aggregate_model: Mapping[str, Any] = field(default_factory=dict)
    locale: str = "zh-CN"

    @property
    def header(self) -> Mapping[str, str]:
        return {"gate": self.gate, "status": self.status, "decision_goal": self.decision_goal,
                "review_scope": str(self.sections.get("本次审阅范围", self.decision_goal)),
                "prototype_boundary": str(self.sections.get("原型边界", "本次只确认当前 Gate 的人类审阅内容。"))}

    @property
    def decision_context(self) -> Mapping[str, Any]:
        return {"decision_goal": self.decision_goal,
                "key_changes": self.sections.get("本轮关键变化", self.sections.get("关键变化", "按当前权威来源形成决策材料。"))}

    @property
    def main_sections(self) -> Tuple[Mapping[str, Any], ...]:
        appendix_names = {"依据与追溯", "机器校验信息"}
        return tuple({"section_ref": f"{self.gate}-{index:02d}", "title": title, "content": value}
                     for index, (title, value) in enumerate(self.sections.items(), 1) if title not in appendix_names)

    @property
    def appendices(self) -> Tuple[Mapping[str, Any], ...]:
        return ({"appendix_ref": "REFERENCES", "title": "依据与追溯", "content": list(self.references)},
                {"appendix_ref": "MACHINE_VALIDATION", "title": "机器校验摘要", "content": dict(self.machine_validation)})

    def structured(self) -> Dict[str, Any]:
        return copy.deepcopy({
            "schema_version": "AIPE_HUMAN_REVIEW_MODEL_V1", "gate": self.gate,
            "decision_goal": self.decision_goal, "status": self.status, "locale": self.locale,
            "header": dict(self.header), "decision_context": dict(self.decision_context),
            "main_sections": list(self.main_sections), "appendices": list(self.appendices),
            "sections": dict(self.sections), "applications": list(self.applications), "roles": list(self.roles),
            "permissions": list(self.permissions), "data_scopes": list(self.data_scopes),
            "navigation": list(self.navigation), "pages": list(self.pages), "critical_pages": list(self.critical_pages),
            "field_responsibilities": list(self.field_responsibilities), "business_rules": list(self.business_rules),
            "lifecycles": list(self.lifecycles), "key_actions": list(self.key_actions),
            "review_checklist": list(self.review_checklist), "next_step": self.next_step,
            "references": list(self.references), "machine_validation": dict(self.machine_validation),
            "source_gaps": list(self.source_gaps), "aggregate_model": dict(self.aggregate_model),
        })

    @property
    def semantic_sha256(self) -> str:
        return semantic_hash(self.structured())
