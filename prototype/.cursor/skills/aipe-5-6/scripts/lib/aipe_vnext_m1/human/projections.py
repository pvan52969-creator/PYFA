from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

import yaml


PROJECTION_MARKER = "AIPE_HUMAN_READABLE_PROJECTION"


@dataclass(frozen=True)
class HumanReadableProjection:
    projection_kind: str
    source_reference: str
    source_sha256: str
    source_version: str
    language: str
    facts: Mapping[str, Any]
    content: str


@dataclass(frozen=True)
class ProjectionValidationResult:
    valid: bool
    findings: Tuple[str, ...] = ()


def _source_bytes(source: Mapping[str, Any]) -> bytes:
    return yaml.safe_dump(dict(source), allow_unicode=True, sort_keys=True).encode("utf-8")


def _source_hash(source: Mapping[str, Any]) -> str:
    return hashlib.sha256(_source_bytes(source)).hexdigest()


def _source_version(source: Mapping[str, Any]) -> str:
    return str(source.get("version") or source.get("candidate_version") or source.get("schema_version") or "UNKNOWN")


def _metadata_block(kind: str, source_reference: str, source: Mapping[str, Any], facts: Mapping[str, Any],
                    source_sha256: Optional[str] = None) -> str:
    metadata = {
        "projection_kind": kind,
        "source_reference": source_reference,
        "source_sha256": source_sha256 or _source_hash(source),
        "source_version": _source_version(source),
        "language": "zh-CN",
        "facts": dict(facts),
    }
    body = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=True).rstrip()
    return f"<!-- {PROJECTION_MARKER}\n{body}\n-->"


def _projection(kind: str, source_reference: str, source: Mapping[str, Any], facts: Mapping[str, Any], body: str,
                *, source_sha256: Optional[str] = None) -> HumanReadableProjection:
    digest = source_sha256 or _source_hash(source)
    metadata = _metadata_block(kind, source_reference, source, facts, digest)
    content = f"{body.rstrip()}\n\n---\n\n来源基线：`{source_reference}`  \n基线版本：`{_source_version(source)}`  \n生成状态：与机器基线一致\n\n{metadata}\n"
    return HumanReadableProjection(kind, source_reference, digest, _source_version(source),
                                   "zh-CN", dict(facts), content)


def _items(values: Iterable[str]) -> str:
    values = [str(value) for value in values if str(value).strip()]
    return "\n".join(f"- {value}" for value in values) if values else "- 无"


class ChineseHumanProjectionGenerator:
    """Deterministic zh-CN projections derived from authoritative mappings."""

    language = "zh-CN"

    def product_baseline(
        self,
        source: Mapping[str, Any],
        *,
        source_reference: str,
        feature_catalog: Optional[Mapping[str, Any]] = None,
        action_model: Optional[Mapping[str, Any]] = None,
        page_contracts: Optional[Mapping[str, Any]] = None,
        permission_matrix: Optional[Mapping[str, Any]] = None,
        source_sha256: Optional[str] = None,
    ) -> HumanReadableProjection:
        scope = source.get("product_scope", {})
        features = list((feature_catalog or {}).get("features", ()))
        actions = [action for feature in (action_model or {}).get("features", ()) for action in feature.get("actions", ())]
        rules = list((action_model or {}).get("business_rules", ()))
        transitions = list((action_model or {}).get("state_transitions", ()))
        pages = list((page_contracts or {}).get("pages", ()))
        permissions = list((permission_matrix or {}).get("permissions", ()))
        roles = scope.get("roles") or sorted({str(item.get("role_id")) for item in permissions if item.get("role_id")})
        feature_count = int(scope.get("features", len(features)))
        page_count = int(scope.get("pages", len(pages)))
        facts = {
            "feature_count": feature_count,
            "page_count": page_count,
            "role_count": len(roles),
            "action_count": len(actions),
            "business_rule_count": len(rules),
        }
        body = f"""# 产品基线

## 1. 产品目标

{scope.get('goal') or scope.get('project') or '以已接受产品范围为准。'}

## 2. 用户与角色

{_items(roles)}

## 3. 核心功能

{_items(f"{item.get('name')}（{item.get('feature_id')}）" for item in features) if features else f'- 已确认 {feature_count} 项核心功能，详见功能清单。'}

## 4. 角色与权限摘要

权限按角色、操作、数据范围和状态条件共同约束；任何实现都不得扩大已接受权限。当前机器权限记录共 {len(permissions)} 条。

## 5. 核心业务流程

从产品功能模型与页面映射形成完整闭环；具体步骤以 Journey 与 Action 映射为准。

## 6. 关键业务规则

{_items(f"{item.get('name')}：{item.get('effect')}" for item in rules)}

## 7. 页面范围

{_items(f"{item.get('page_name')}（{item.get('page_id')}）" for item in pages) if pages else f'- 已确认 {page_count} 个页面。'}

## 8. 状态与流转

{_items(f"{item.get('pre_state')} → {item.get('post_state')}" for item in transitions)}

## 9. 原型验收结果

产品与原型对账：{source.get('quality_gates', {}).get('product_prototype_reconciliation', '以机器证据为准')}；完整性检查：{source.get('quality_gates', {}).get('MG_Q3_PRODUCT_COMPLETENESS', '以机器证据为准')}。

## 10. 已冻结的产品边界

{_items(source.get('protected_boundaries', ()))}
"""
        return _projection("PRODUCT_BASELINE", source_reference, source, facts, body,
                           source_sha256=source_sha256)

    def product_convergence(self, source: Mapping[str, Any], *, source_reference: str,
                            source_sha256: Optional[str] = None) -> HumanReadableProjection:
        scope = source.get("product_scope", {})
        facts = {
            "feature_count": int(scope.get("feature_count", scope.get("features", 0))),
            "page_count": int(scope.get("page_count", scope.get("pages", 0))),
            "entry_allowed": bool(source.get("entry_allowed")),
        }
        body = f"""# 产品阶段交接说明

## 当前阶段

产品设计与完整产品验收已完成，当前交接状态为：{'允许进入工程阶段' if source.get('entry_allowed') else '暂不可进入工程阶段'}。

## 已确认内容

- 产品目标与功能范围
- 角色、操作与数据权限
- 页面范围与核心业务流程
- 关键业务规则和状态流转
- 完整产品原型

本次交接包含 {facts['feature_count']} 项功能和 {facts['page_count']} 个页面。

## 进入工程阶段后的约束

- 不得擅自扩大产品范围或角色权限
- 不得新增未确认业务规则
- 不得弱化已接受的安全与数据边界
- 产品变化必须重新进入产品收敛流程

## 后续阶段

产品需求说明 → 工程方案 → 构建授权 → 开发与自动验证 → 最终构建与交付验收
"""
        return _projection("PRODUCT_CONVERGENCE", source_reference, source, facts, body,
                           source_sha256=source_sha256)

    def prd(self, source: Mapping[str, Any], *, source_reference: str, content: str,
            feature_ids: Sequence[str], source_sha256: Optional[str] = None) -> HumanReadableProjection:
        if not content.lstrip().startswith("#"):
            raise ValueError("PRD_HUMAN_PROJECTION_TITLE_REQUIRED")
        facts = {
            "feature_count": len(tuple(feature_ids)),
            "trace_status": source.get("reconciliation", {}).get("status", "UNKNOWN"),
        }
        return _projection("PRD", source_reference, source, facts, content,
                           source_sha256=source_sha256)

    def development_ready_prd(
        self,
        source: Mapping[str, Any],
        *,
        source_reference: str,
        contract: Mapping[str, Any],
        canonical_inventory: Mapping[str, Sequence[str]],
        source_sha256: Optional[str] = None,
    ) -> HumanReadableProjection:
        from aipe_vnext_m1.delivery.prd_readiness import (
            DevelopmentReadyPRDProjector,
            PRDDevelopmentReadinessValidator,
        )
        readiness = PRDDevelopmentReadinessValidator().validate(
            contract, canonical_inventory=canonical_inventory
        )
        if not readiness.allows_hg_d1:
            raise ValueError(
                "PRD_DEVELOPMENT_READINESS_FAILED:" + ";".join(readiness.critical_blockers)
            )
        content = DevelopmentReadyPRDProjector().render_zh_cn(contract)
        facts = {
            "feature_count": len(contract.get("features", ())),
            "trace_status": source.get("reconciliation", {}).get("status", "UNKNOWN"),
            "development_readiness_level": readiness.level,
            "development_readiness_status": readiness.status,
            "product_semantic_drift": len(readiness.semantic_drift),
        }
        return _projection("PRD", source_reference, source, facts, content,
                           source_sha256=source_sha256)

    def engineering_baseline(self, source: Mapping[str, Any], *, source_reference: str,
                             source_sha256: Optional[str] = None) -> HumanReadableProjection:
        decisions = source.get("engineering_decisions", {})
        scope = source.get("implementation_scope", {})
        modules = source.get("architecture", {}).get("modules") or scope.get("backend_modules", ())
        quality = source.get("quality_gates", {})
        risks = source.get("risk_summary", {})
        authorization = source.get("authorization_scope", source.get("authorization_boundary", {}))

        def selected(key: str) -> str:
            value = decisions.get(key, {})
            if isinstance(value, Mapping):
                return str(value.get("selection") or value.get("decision") or value.get("value") or value.get("status") or "未明确")
            return str(value or "未明确")

        pages = list(scope.get("frontend_pages", ()))
        facts = {
            "page_count": len(pages),
            "module_count": len(modules),
            "quality_gate_count": len(quality),
            "build_authorized": bool(authorization.get("build_authorized", False)),
            "decision_statuses": {
                key: (value.get("status") if isinstance(value, Mapping) else value)
                for key, value in decisions.items()
            },
        }
        allowed = authorization.get("allowed_after_authorize") or authorization.get("permitted_after_HG_D1") or ()
        forbidden = authorization.get("forbidden") or authorization.get("forbidden_after_HG_D1") or ()
        body = f"""# 工程方案与构建授权

## 1. 本轮准备开发什么

本轮计划实现 {len(pages)} 个页面，覆盖已接受产品范围内的完整业务闭环。

用户端与管理端页面：
{_items(pages)}

## 2. 总体技术方案

- 应用形态：{selected('application_architecture')}
- 前端：{selected('frontend_framework')}
- 后端：{selected('backend_framework')}
- 数据存储：{selected('persistence_strategy')}
- 认证：{selected('authentication_strategy')}
- 权限：{selected('authorization_strategy')}
- 本地构建与运行：{selected('runtime_local_build')}

## 3. 系统模块与数据设计

{_items(modules)}

模块边界：{selected('module_boundaries')}

## 4. 权限与安全边界

权限按角色、操作和数据范围在服务端强制执行；产品权限、安全边界与审计要求不得因实现选择而弱化。

## 5. 授权后 AIPE 可以执行什么

{_items(allowed)}

## 6. 明确禁止的操作

{_items(forbidden)}

## 7. 测试与完成标准

{_items(key for key, value in quality.items() if value == 'REQUIRED' or value is True)}

测试策略：{selected('test_strategy')}

## 8. 风险、未决项与范围外内容

当前阻断项：{'无' if not source.get('blocking_findings') else '存在，详见机器基线'}。

非阻断风险：{risks.get('non_blocking') or '无'}  
外部集成：{risks.get('external_integrations') or '本轮不包含'}  
部署：{risks.get('deployment') or '本轮不包含生产部署'}  
环境约束：{risks.get('environment') or '以本地构建与自动测试环境为准'}
"""
        return _projection("ENGINEERING_BASELINE", source_reference, source, facts, body,
                           source_sha256=source_sha256)


class HumanProjectionConsistencyValidator:
    """Detect stale or semantically unsupported human projections."""

    _META_RE = re.compile(rf"<!-- {PROJECTION_MARKER}\n(.*?)\n-->", re.DOTALL)
    _FEATURE_ID_RE = re.compile(r"\bF-[A-Z0-9-]+\b")

    @classmethod
    def _metadata(cls, content: str) -> Mapping[str, Any]:
        match = cls._META_RE.search(content)
        if not match:
            raise ValueError("HUMAN_PROJECTION_PROVENANCE_MISSING")
        value = yaml.safe_load(match.group(1)) or {}
        if not isinstance(value, Mapping):
            raise ValueError("HUMAN_PROJECTION_PROVENANCE_INVALID")
        return value

    def validate(
        self,
        projection: HumanReadableProjection,
        source: Mapping[str, Any],
        *,
        feature_ids: Sequence[str] = (),
        required_sections: Sequence[str] = (),
        required_tokens: Sequence[str] = (),
        expected_facts: Optional[Mapping[str, Any]] = None,
        source_sha256: Optional[str] = None,
    ) -> ProjectionValidationResult:
        findings = []
        try:
            metadata = self._metadata(projection.content)
        except ValueError as exc:
            return ProjectionValidationResult(False, (str(exc),))
        if metadata.get("source_sha256") != (source_sha256 or _source_hash(source)):
            findings.append("HUMAN_PROJECTION_STALE")
        if str(metadata.get("source_version")) != _source_version(source):
            findings.append("HUMAN_PROJECTION_SOURCE_VERSION_MISMATCH")
        if metadata.get("language") != "zh-CN":
            findings.append("HUMAN_PROJECTION_LANGUAGE_NOT_ZH_CN")
        facts = metadata.get("facts", {}) if isinstance(metadata.get("facts"), Mapping) else {}
        for key, expected in (expected_facts or {}).items():
            if facts.get(key) != expected:
                findings.append(f"HUMAN_PROJECTION_FACT_MISMATCH:{key}")
        for section in required_sections:
            if f"## {section}" not in projection.content:
                findings.append(f"HUMAN_PROJECTION_SECTION_MISSING:{section}")
        for token in required_tokens:
            if token not in projection.content:
                findings.append(f"HUMAN_PROJECTION_DECISION_FIELD_MISSING:{token}")
        allowed_features = set(feature_ids)
        projected_features = set(self._FEATURE_ID_RE.findall(projection.content))
        unsupported = sorted(projected_features - allowed_features) if allowed_features else []
        findings.extend(f"HUMAN_PROJECTION_UNSUPPORTED_FEATURE:{item}" for item in unsupported)
        return ProjectionValidationResult(not findings, tuple(findings))
