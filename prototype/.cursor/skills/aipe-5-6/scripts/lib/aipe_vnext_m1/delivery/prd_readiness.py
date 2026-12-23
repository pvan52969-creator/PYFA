from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, Mapping, Sequence, Tuple


class PRDReadinessLevel(str, Enum):
    LEVEL_0_NOT_A_PRD = "LEVEL_0_NOT_A_PRD"
    LEVEL_1_PRODUCT_SUMMARY = "LEVEL_1_PRODUCT_SUMMARY"
    LEVEL_2_TRACEABLE_REQUIREMENTS = "LEVEL_2_TRACEABLE_REQUIREMENTS"
    LEVEL_3_DEVELOPMENT_READY = "LEVEL_3_DEVELOPMENT_READY"
    LEVEL_4_TEST_DERIVABLE = "LEVEL_4_TEST_DERIVABLE"


READINESS_DIMENSIONS = (
    "feature_coverage", "action_behavior", "permissions", "data_scope",
    "state_behavior", "business_rules", "page_behavior", "journey_behavior",
    "negative_scenarios", "acceptance_criteria", "test_derivability",
)
TEST_CATEGORIES = (
    "happy_path", "permission_negative", "data_scope", "state_transition",
    "business_rule", "negative_scenario", "concurrency",
)
_UNRESOLVED = frozenset({"", "INFERABLE", "UNKNOWN", "TBD", "DEFERRED", "MISSING"})


@dataclass(frozen=True)
class PRDDevelopmentReadiness:
    level: str
    status: str
    dimensions: Mapping[str, str]
    critical_blockers: Tuple[str, ...] = ()
    findings: Tuple[str, ...] = ()
    semantic_drift: Tuple[str, ...] = ()
    checks: Mapping[str, str] = field(default_factory=dict)

    @property
    def allows_hg_d1(self) -> bool:
        return self.status == "PASS" and self.level in {
            PRDReadinessLevel.LEVEL_3_DEVELOPMENT_READY.value,
            PRDReadinessLevel.LEVEL_4_TEST_DERIVABLE.value,
        }


def _present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().upper() not in _UNRESOLVED
    if isinstance(value, Mapping):
        return bool(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return bool(value) and all(_present(item) for item in value)
    return True


def _ids(items: Iterable[Mapping[str, Any]], key: str) -> set[str]:
    return {str(item.get(key)) for item in items if item.get(key)}


class PRDDevelopmentReadinessValidator:
    """Validates a derived PRD behavior projection without becoming Product authority."""

    FEATURE_FIELDS = ("feature_id", "name", "goal", "roles", "data_scope", "pages", "journeys", "actions", "business_rules", "acceptance")
    ACTION_FIELDS = (
        "action_id", "goal", "allowed_roles", "data_scope", "trigger", "preconditions",
        "state_condition", "inputs", "validation", "success_result", "resulting_state",
        "failure_behaviors", "business_rule_refs", "page_carriers", "journey_steps", "acceptance",
    )
    PERMISSION_FIELDS = ("role_id", "feature_id", "action_id", "permission", "data_scope", "state_condition", "denied_behavior")
    STATE_FIELDS = ("current_state", "allowed_roles", "allowed_action", "preconditions", "next_state", "invalid_behavior")
    RULE_FIELDS = ("rule_id", "applies_to_actions", "condition", "success_effect", "failure_effect")
    PAGE_FIELDS = (
        "page_id", "purpose", "roles", "entry_conditions", "primary_information",
        "feature_carriers", "business_actions", "action_conditions", "state_behavior",
        "data_scope", "validation", "empty_state", "error_state", "success_feedback",
        "navigation_result",
    )
    JOURNEY_STEP_FIELDS = (
        "step_id", "actor", "trigger", "feature_id", "action_id", "page_id",
        "pre_state", "post_state", "business_rule_refs", "success_result", "material_failure_result",
    )
    NEGATIVE_FIELDS = ("scenario_id", "trigger", "affected_action", "preserved_state", "product_outcome", "user_feedback")
    ACCEPTANCE_FIELDS = ("scenario_id", "kind", "feature_id", "action_id", "given", "when", "then")

    def validate(self, projection: Mapping[str, Any], *, canonical_inventory: Mapping[str, Sequence[str]] | None = None) -> PRDDevelopmentReadiness:
        findings: list[str] = []
        blockers: list[str] = []
        dimensions: Dict[str, str] = {key: "FAIL" for key in READINESS_DIMENSIONS}
        features = list(projection.get("features") or ())
        actions = [action for feature in features for action in (feature.get("actions") or ())]
        permissions = list(projection.get("permissions") or ())
        state_rows = list(projection.get("state_action_matrix") or ())
        rules = list(projection.get("business_rules") or ())
        pages = list(projection.get("pages") or ())
        journeys = list(projection.get("journeys") or ())
        journey_steps = [step for journey in journeys for step in (journey.get("steps") or ())]
        negatives = list(projection.get("negative_scenarios") or ())
        acceptance = list(projection.get("acceptance_criteria") or ())

        provenance = projection.get("provenance") if isinstance(projection.get("provenance"), Mapping) else {}
        required_provenance = ("product_baseline_id", "product_baseline_hash", "product_functional_model_hash", "prototype_reference", "prototype_hash", "projection_version", "validator_version")
        missing_provenance = [field for field in required_provenance if not _present(provenance.get(field))]
        findings.extend(f"PRD_PROVENANCE_MISSING:{field}" for field in missing_provenance)

        feature_gaps = self._field_gaps(features, self.FEATURE_FIELDS, "feature_id")
        action_gaps = self._field_gaps(actions, self.ACTION_FIELDS, "action_id")
        permission_gaps = self._field_gaps(permissions, self.PERMISSION_FIELDS, "action_id")
        state_gaps = self._field_gaps(state_rows, self.STATE_FIELDS, "allowed_action")
        rule_gaps = self._field_gaps(rules, self.RULE_FIELDS, "rule_id")
        page_gaps = self._field_gaps(pages, self.PAGE_FIELDS, "page_id")
        journey_gaps = self._field_gaps(journey_steps, self.JOURNEY_STEP_FIELDS, "step_id")
        permitted_actor_actions = {
            (str(row.get("role_id")), str(row.get("action_id")))
            for row in permissions if str(row.get("permission")) in {"ALLOW", "CONDITIONAL"}
        }
        for step in journey_steps:
            if (str(step.get("actor")), str(step.get("action_id"))) not in permitted_actor_actions:
                journey_gaps.append(f"PRD_JOURNEY_PERMISSION_CONFLICT:{step.get('step_id', 'UNKNOWN')}")
        negative_gaps = self._field_gaps(negatives, self.NEGATIVE_FIELDS, "scenario_id")
        acceptance_gaps = self._field_gaps(acceptance, self.ACCEPTANCE_FIELDS, "scenario_id")

        dimensions["feature_coverage"] = "PASS" if features and not feature_gaps else "FAIL"
        dimensions["action_behavior"] = "PASS" if actions and not action_gaps else "FAIL"
        dimensions["permissions"] = "PASS" if permissions and not permission_gaps else "FAIL"
        dimensions["data_scope"] = "PASS" if permissions and all(_present(row.get("data_scope")) for row in permissions) else "FAIL"
        dimensions["state_behavior"] = "PASS" if state_rows and not state_gaps and _ids(state_rows, "allowed_action") == _ids(actions, "action_id") else "FAIL"
        dimensions["business_rules"] = "PASS" if rules and not rule_gaps else "FAIL"
        dimensions["page_behavior"] = "PASS" if pages and not page_gaps else "FAIL"
        dimensions["journey_behavior"] = "PASS" if journey_steps and not journey_gaps else "FAIL"
        dimensions["negative_scenarios"] = "PASS" if negatives and not negative_gaps else "FAIL"
        dimensions["acceptance_criteria"] = "PASS" if acceptance and not acceptance_gaps and _ids(acceptance, "action_id") >= _ids(actions, "action_id") else "FAIL"

        derivability = projection.get("test_derivability") if isinstance(projection.get("test_derivability"), Mapping) else {}
        direct = all(derivability.get(key) == "DIRECTLY_DERIVABLE" for key in TEST_CATEGORIES)
        sufficient = all(derivability.get(key) in {"DIRECTLY_DERIVABLE", "PARTIALLY_DERIVABLE"} for key in TEST_CATEGORIES)
        dimensions["test_derivability"] = "PASS" if sufficient else "FAIL"

        for gaps in (feature_gaps, action_gaps, permission_gaps, state_gaps, rule_gaps, page_gaps, journey_gaps, negative_gaps, acceptance_gaps):
            findings.extend(gaps)
        if any(item.endswith(":inputs") for item in action_gaps):
            findings.append("PRODUCT_FIELD_SEMANTIC_GAP")
        drift = self._semantic_drift(projection.get("semantic_inventory", {}), canonical_inventory or {})
        findings.extend(drift)

        critical = {
            "action_behavior": "PRD_ACTION_BEHAVIOR_UNDERDEFINED",
            "permissions": "PRD_PERMISSION_UNDERDEFINED",
            "data_scope": "PRD_DATA_SCOPE_UNDERDEFINED",
            "state_behavior": "PRD_STATE_ACTION_MATRIX_GAP",
            "business_rules": "PRD_BUSINESS_RULE_PROJECTION_GAP",
            "page_behavior": "PRD_PAGE_BEHAVIOR_UNDERDEFINED",
            "journey_behavior": "PRD_JOURNEY_STEP_UNDERDEFINED",
            "negative_scenarios": "PRD_NEGATIVE_SCENARIO_UNDERDEFINED",
            "acceptance_criteria": "PRD_ACCEPTANCE_CRITERIA_TOO_HIGH_LEVEL",
        }
        blockers.extend(code for dimension, code in critical.items() if dimensions[dimension] != "PASS")
        if missing_provenance:
            blockers.append("PRD_PROVENANCE_INCOMPLETE")
        if drift:
            blockers.append("PRD_PRODUCT_SEMANTIC_DRIFT")

        traceable = bool(projection.get("traceability")) or bool(projection.get("semantic_inventory"))
        coherent = _present(projection.get("title")) and _present(projection.get("goal"))
        ready = not blockers and all(value == "PASS" for key, value in dimensions.items() if key != "test_derivability") and dimensions["test_derivability"] == "PASS"
        if ready and direct:
            level = PRDReadinessLevel.LEVEL_4_TEST_DERIVABLE.value
        elif ready:
            level = PRDReadinessLevel.LEVEL_3_DEVELOPMENT_READY.value
        elif traceable:
            level = PRDReadinessLevel.LEVEL_2_TRACEABLE_REQUIREMENTS.value
        elif coherent:
            level = PRDReadinessLevel.LEVEL_1_PRODUCT_SUMMARY.value
        else:
            level = PRDReadinessLevel.LEVEL_0_NOT_A_PRD.value
        checks = {
            "PRD_FEATURE_BEHAVIOR_COMPLETE": dimensions["feature_coverage"],
            "PRD_ACTION_BEHAVIOR_COMPLETE": dimensions["action_behavior"],
            "PRD_PERMISSION_COMPLETE": dimensions["permissions"],
            "PRD_DATA_SCOPE_COMPLETE": dimensions["data_scope"],
            "PRD_STATE_ACTION_COMPLETE": dimensions["state_behavior"],
            "PRD_RULE_PROJECTION_COMPLETE": dimensions["business_rules"],
            "PRD_PAGE_BEHAVIOR_COMPLETE": dimensions["page_behavior"],
            "PRD_JOURNEY_BEHAVIOR_COMPLETE": dimensions["journey_behavior"],
            "PRD_NEGATIVE_SCENARIO_COMPLETE": dimensions["negative_scenarios"],
            "PRD_ACCEPTANCE_CRITERIA_COMPLETE": dimensions["acceptance_criteria"],
        }
        return PRDDevelopmentReadiness(level, "PASS" if ready else "FAIL", dict(dimensions), tuple(dict.fromkeys(blockers)), tuple(findings), tuple(drift), checks)

    @staticmethod
    def _field_gaps(items: Sequence[Mapping[str, Any]], fields: Sequence[str], identity: str) -> list[str]:
        gaps: list[str] = []
        for index, item in enumerate(items):
            item_id = item.get(identity) or f"INDEX_{index}"
            for field in fields:
                if not _present(item.get(field)):
                    gaps.append(f"PRD_EXPLICIT_FIELD_MISSING:{item_id}:{field}")
        return gaps

    @staticmethod
    def _semantic_drift(actual: Any, canonical: Mapping[str, Sequence[str]]) -> list[str]:
        if not canonical:
            return []
        actual = actual if isinstance(actual, Mapping) else {}
        drift = []
        for kind, expected in canonical.items():
            actual_values = {str(item) for item in actual.get(kind, ())}
            expected_values = {str(item) for item in expected}
            if actual_values != expected_values:
                drift.append(f"PRD_SEMANTIC_SET_MISMATCH:{kind}")
        return drift


class PRDDevelopmentReadinessGuard:
    @staticmethod
    def evaluate(readiness: PRDDevelopmentReadiness, *, engineering_ready: bool) -> Tuple[bool, str]:
        if not readiness.allows_hg_d1:
            return False, "HG_D1_BLOCKED_PRD_DEVELOPMENT_READINESS"
        if not engineering_ready:
            return False, "HG_D1_BLOCKED_ENGINEERING_READINESS"
        return True, "HG_D1_READY"


@dataclass(frozen=True)
class PRDAuthorizationCompatibility:
    status: str
    semantic_delta: int
    revalidation_required: bool
    reauthorization_required: bool


class PRDProjectionCompatibilityValidator:
    """Preserves authorization history while classifying projection-hash lineage."""

    @staticmethod
    def assess(
        *,
        old_projection_hash: str,
        new_projection_hash: str,
        old_semantic_inventory: Mapping[str, Sequence[str]],
        new_semantic_inventory: Mapping[str, Sequence[str]],
        old_product_hash: str,
        new_product_hash: str,
        old_engineering_hash: str,
        new_engineering_hash: str,
    ) -> PRDAuthorizationCompatibility:
        semantic_delta = sum(
            1 for key in set(old_semantic_inventory) | set(new_semantic_inventory)
            if set(old_semantic_inventory.get(key, ())) != set(new_semantic_inventory.get(key, ()))
        )
        authority_changed = old_product_hash != new_product_hash or old_engineering_hash != new_engineering_hash
        if semantic_delta or authority_changed:
            return PRDAuthorizationCompatibility("NEEDS_REAUTHORIZATION", semantic_delta, False, True)
        if old_projection_hash != new_projection_hash:
            return PRDAuthorizationCompatibility("NEEDS_REVALIDATION", 0, True, False)
        return PRDAuthorizationCompatibility("VALID", 0, False, False)


class DevelopmentReadyPRDProjector:
    """Renders accepted structured semantics; it never fills missing Product decisions."""

    REQUIRED_SECTIONS = (
        "1. 建设目标与范围", "2. 用户角色与数据范围", "3. 功能清单", "4. 功能详细需求",
        "5. 状态模型", "6. 核心业务流程", "7. 页面行为要求", "8. 异常与边界场景",
        "9. 非功能与质量要求", "10. 验收标准", "11. 范围外内容",
    )

    def render_zh_cn(self, projection: Mapping[str, Any]) -> str:
        lines = ["# 产品需求说明", "", "## 1. 建设目标与范围", "", str(projection.get("goal", "")), "", "## 2. 用户角色与数据范围", ""]
        for row in projection.get("permissions", ()):
            lines.append(f"- {row['role_id']} 可在 `{row['state_condition']}` 下执行 `{row['action_id']}`，数据范围为 `{row['data_scope']}`；拒绝行为：{row['denied_behavior']}。")
        lines.extend(["", "## 3. 功能清单", ""])
        for feature in projection.get("features", ()):
            lines.append(f"- `{feature['feature_id']}` {feature['name']}：{feature['goal']}")
        lines.extend(["", "## 4. 功能详细需求", ""])
        for feature in projection.get("features", ()):
            lines.extend([f"### {feature['feature_id']} {feature['name']}", "", f"目标：{feature['goal']}  ", f"角色：{'、'.join(feature['roles'])}  ", f"数据范围：{feature['data_scope']}  ", f"页面：{'、'.join(feature['pages'])}", ""])
            for action in feature.get("actions", ()):
                lines.extend([
                    f"#### {action['action_id']} {action['goal']}", "",
                    f"- 触发：{action['trigger']}", f"- 前置条件：{'；'.join(action['preconditions'])}",
                    f"- 角色与范围：{'、'.join(action['allowed_roles'])}；{action['data_scope']}",
                    f"- 状态条件：{action['state_condition']} → {action['resulting_state']}",
                    f"- 校验：{'；'.join(action['validation'])}", f"- 成功结果：{action['success_result']}",
                    f"- 失败结果：{'；'.join(action['failure_behaviors'])}",
                    f"- 规则：{'、'.join(action.get('business_rule_refs') or ['无'])}",
                    f"- 验收：{'；'.join(action['acceptance'])}", "",
                ])
        lines.extend(["## 5. 状态模型", ""])
        for row in projection.get("state_action_matrix", ()):
            lines.append(f"- `{row['current_state']}`：{'、'.join(row['allowed_roles'])} 可执行 `{row['allowed_action']}`，满足{'；'.join(row['preconditions'])}后进入 `{row['next_state']}`；无效时{row['invalid_behavior']}。")
        lines.extend(["", "## 6. 核心业务流程", ""])
        for journey in projection.get("journeys", ()):
            lines.append(f"### {journey['journey_id']} {journey.get('name', '')}".rstrip())
            for step in journey.get("steps", ()):
                lines.append(f"- {step['step_id']}：{step['actor']}在{step['trigger']}时，于 `{step['page_id']}` 执行 `{step['action_id']}`，`{step['pre_state']}` → `{step['post_state']}`；成功：{step['success_result']}；失败：{step['material_failure_result']}。")
        lines.extend(["", "## 7. 页面行为要求", ""])
        for page in projection.get("pages", ()):
            lines.extend([f"### {page['page_id']} {page['purpose']}", "", f"- 角色与入口：{'、'.join(page['roles'])}；{page['entry_conditions']}", f"- 主要信息：{'、'.join(page['primary_information'])}", f"- 动作及条件：{page['action_conditions']}", f"- 状态与范围：{page['state_behavior']}；{page['data_scope']}", f"- 校验与反馈：{page['validation']}；空态：{page['empty_state']}；错误：{page['error_state']}；成功：{page['success_feedback']}", f"- 导航/结果：{page['navigation_result']}", ""])
        lines.extend(["## 8. 异常与边界场景", ""])
        for item in projection.get("negative_scenarios", ()):
            lines.append(f"- `{item['scenario_id']}`：{item['trigger']}；保持 `{item['preserved_state']}`；结果：{item['product_outcome']}；反馈：{item['user_feedback']}。")
        lines.extend(["", "## 9. 非功能与质量要求", "", *[f"- {item}" for item in projection.get("quality_requirements", ())], "", "## 10. 验收标准", ""])
        for item in projection.get("acceptance_criteria", ()):
            lines.append(f"- `{item['scenario_id']}`（{item['kind']}）：前置条件 {item['given']}；执行 {item['when']}；预期 {item['then']}。")
        lines.extend(["", "## 11. 范围外内容", "", *[f"- {item}" for item in projection.get("out_of_scope", ())]])
        return "\n".join(lines).rstrip() + "\n"
