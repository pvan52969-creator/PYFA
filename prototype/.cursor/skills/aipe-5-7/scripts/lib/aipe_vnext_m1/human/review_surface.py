from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence, Tuple

from .canonical_sources import CanonicalSourceRegistry
from .gate_projectors import HumanGateProjectionFramework
from .semantic_model import HumanReviewModel
from .surfaces import HumanSurfaceProjector


REFERENCE_TITLE = "# 附录 A · 依据与追溯"
MACHINE_SNAPSHOT_TITLE = "# 附录 B · 机器校验快照"
MACHINE_TERMS = ("canonical", "superseded", "variant", "renderer", "state-independent", "contract set", "hash", "schema")


GATE_SECTION_POLICY = {
    "HG-Q1": ("当前需要确认什么", "产品目标", "业务范围", "用户与约束", "重大未决问题", "你的决定"),
    "HG-Q2": ("本次需要确认什么", "本轮关键变化", "产品整体结构", "角色与权限", "菜单与页面清单", "关键页面设计", "关键业务信息与维护责任", "当前核心业务规则", "页面操作与动态权限规则", "建议重点检查", "确认后会发生什么", "你的决定"),
    "HG-Q3": ("本次需要确认什么", "完整实际原型", "主要业务旅程", "页面与交互", "响应式验收", "端到端体验", "你的决定"),
    "HG-D1": ("本次需要确认什么", "工程架构", "实现计划", "系统边界", "技术决策", "构建授权", "你的决定"),
    "HG-D2": ("本次需要确认什么", "构建结果", "验证结果", "交付内容", "已知限制", "验收证据", "你的决定"),
}


@dataclass(frozen=True)
class ReviewSurfaceValidation:
    valid: bool
    findings: Tuple[str, ...]
    checks: Mapping[str, str]


class HumanGateReviewSurfaceGenerator:
    """Builds deterministic, gate-specific, human-first decision documents."""

    @staticmethod
    def critical_page(page: Mapping[str, Any]) -> bool:
        archetype = str(page.get("experience_archetype", ""))
        mutability = str(page.get("mutability_scope", page.get("mutability", "NONE")))
        effects = set(page.get("effect_types", ()))
        carriers = set(page.get("carrier_modes", ()))
        return (
            archetype in {"APPLICATION_FORM", "REVIEW_QUEUE", "REVIEW_WORKBENCH", "MANAGEMENT_LIST", "SERVICE_ENTRY_PAGE"}
            or mutability != "NONE"
            or bool(effects & {"FIELD_MUTATION", "STATE_TRANSITION", "RELATIONSHIP_MUTATION", "CREATE_RECORD", "DELETE_OR_ARCHIVE", "REVIEW_DECISION", "CONFIGURATION", "ASSIGNMENT", "IMPORT_DATA", "SYSTEM_EFFECT"})
            or bool(carriers & {"CARRIER", "PAGE_FORM", "CONFIRMATION"})
        )

    @staticmethod
    def project(*, gate_id: str, canonical_sources: Mapping[str, Any], locale: str = "zh-CN") -> HumanReviewModel:
        registry = CanonicalSourceRegistry.from_mapping(canonical_sources)
        return HumanGateProjectionFramework(registry).project(gate_id)

    @staticmethod
    def render_model(model: HumanReviewModel) -> str:
        return HumanSurfaceProjector(model.locale).markdown(model)

    @staticmethod
    def render_markdown(*, gate_id: str, title: str, status_lines: Sequence[str], sections: Mapping[str, str], references: Sequence[str], machine_snapshot: Sequence[str]) -> str:
        required = GATE_SECTION_POLICY.get(gate_id)
        if required is None:
            raise ValueError("UNKNOWN_HUMAN_GATE")
        missing = [section for section in required if not str(sections.get(section, "")).strip()]
        if missing:
            raise ValueError("HUMAN_REVIEW_PROJECTION_SOURCE_GAP:" + ",".join(missing))
        lines = [f"# {gate_id} · {title}", "", *status_lines, ""]
        for index, section in enumerate(required, 1):
            lines.extend([f"## {index}、{section}", "", str(sections[section]).strip(), ""])
        lines.extend([REFERENCE_TITLE, "", *[f"- {item}" for item in references], "", MACHINE_SNAPSHOT_TITLE, "", *[f"- {item}" for item in machine_snapshot], ""])
        return "\n".join(lines)

    @staticmethod
    def projection_metadata(*, gate_id: str, authority_revision: int, candidate_version: str, source_bindings: Mapping[str, Any], coverage: Mapping[str, Any], generated_sections: Iterable[str], human_view_sha256: str, validation: Mapping[str, str]) -> Mapping[str, Any]:
        return {
            "schema_version": "AIPE_HUMAN_GATE_REVIEW_PROJECTION_V1",
            "gate_id": gate_id,
            "authority_revision": authority_revision,
            "candidate_version": candidate_version,
            "language": "zh-CN",
            "source_bindings": dict(source_bindings),
            "coverage": dict(coverage),
            "generated_sections": list(generated_sections),
            "human_view_sha256": human_view_sha256,
            "validation": dict(validation),
        }


class HumanGateReviewSurfaceValidator:
    """Validates readability and review completeness without treating prose as authority."""

    def validate(self, *, gate_id: str, markdown: str, expected_coverage: Mapping[str, int], projected_coverage: Mapping[str, int], required_tokens: Sequence[str] = ()) -> ReviewSurfaceValidation:
        required = GATE_SECTION_POLICY.get(gate_id)
        if required is None:
            return ReviewSurfaceValidation(False, ("UNKNOWN_HUMAN_GATE",), {})
        findings = []
        headings = [f"## {index}、{section}" for index, section in enumerate(required, 1)]
        positions = [markdown.find(heading) for heading in headings]
        decision_index = markdown.find(headings[-1])
        reference_index = markdown.find(REFERENCE_TITLE)
        machine_index = markdown.find(MACHINE_SNAPSHOT_TITLE)
        if any(position < 0 for position in positions) or positions != sorted(positions):
            findings.append("HUMAN_VIEW_SECTION_ORDER_INVALID")
        if not (0 <= decision_index < reference_index < machine_index):
            findings.append("HG_HUMAN_VIEW_REFERENCE_PLACEMENT_FAILED")
        first_screen = markdown[:1200]
        if "确认" not in first_screen or "<!--" in first_screen or "sha256" in first_screen.lower():
            findings.append("HG_HUMAN_VIEW_FIRST_SCREEN_CLARITY_FAILED")
        main = markdown[:reference_index]
        found_terms = [term for term in MACHINE_TERMS if re.search(rf"\b{re.escape(term)}\b", main, re.IGNORECASE)]
        if found_terms:
            findings.append("HG_HUMAN_VIEW_CHINESE_FIRST_TERMINOLOGY_FAILED")
        for key, expected in expected_coverage.items():
            if projected_coverage.get(key) != expected:
                findings.append(f"HG_HUMAN_VIEW_COVERAGE_FAILED:{key}")
        for token in required_tokens:
            if token not in markdown:
                findings.append(f"HG_HUMAN_VIEW_REQUIRED_CONTENT_MISSING:{token}")
        checks = {
            "human_readability": "PASS" if not any("CLARITY" in item for item in findings) else "FAIL",
            "chinese_first": "PASS" if not found_terms else "FAIL",
            "reference_placement": "PASS" if 0 <= decision_index < reference_index < machine_index else "FAIL",
            "coverage": "PASS" if all(projected_coverage.get(key) == value for key, value in expected_coverage.items()) else "FAIL",
            "machine_metadata_separation": "PASS" if "<!--" not in first_screen else "FAIL",
        }
        return ReviewSurfaceValidation(not findings, tuple(findings), checks)
