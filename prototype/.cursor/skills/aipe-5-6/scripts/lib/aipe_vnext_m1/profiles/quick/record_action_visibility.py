from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from typing import Any, Dict, Mapping, Sequence


DECISIONS = {"VISIBLE", "HIDDEN", "DISABLED", "NOT_APPLICABLE"}
DIMENSIONS = ("ROLE", "PERMISSION", "STATE", "RECORD_VARIANT", "DATA_SCOPE", "PRECONDITION")
ANY_ROLE = "ALL_PAGE_APPLICABLE_ROLES"
ANY_STATE = "ANY_VISIBLE_RECORD_STATE"
ANY_VARIANT = "ALL_RECORD_VARIANTS"
INHERIT_SCOPE = "INHERIT_RECORD_VISIBILITY_SCOPE"
CANONICAL_ID = re.compile(r"^[A-Z][A-Z0-9_.:-]*$")


def _finding(code: str, action: Mapping[str, Any], **detail: Any) -> Dict[str, Any]:
    return {"code": code, "application_ref": action.get("application_ref"), "page_ref": action.get("page_ref"),
            "action_ref": action.get("action_ref"), **detail}


def _values(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value}
    return {str(item) for item in value or ()}


def _explicit(rule: Any) -> bool:
    return rule is not None and rule != "" and rule != [] and rule != {}


def _canonical_states(action: Mapping[str, Any]) -> bool:
    states = _values(action.get("allowed_from_states"))
    return bool(states) and all(state == ANY_STATE or CANONICAL_ID.fullmatch(state) for state in states)


def validate_applicability(action: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    if action.get("target_scope") != "SINGLE_RECORD":
        return findings
    if not action.get("applicability_contract_ref"):
        findings.append(_finding("RECORD_ACTION_WITHOUT_APPLICABILITY_CONTRACT", action))
    for field, code in (("role_rule", "ACTION_ROLE_RULE_MISSING"), ("permission_rule", "PERMISSION_RULE_MISSING"),
                        ("state_rule", "STATE_VISIBILITY_RULE_MISSING"), ("variant_rule", "VARIANT_RULE_MISSING"),
                        ("data_scope_rule", "ACTION_SCOPE_RULE_MISSING"), ("visibility_rule", "VISIBILITY_RULE_MISSING")):
        if not _explicit(action.get(field)):
            findings.append(_finding(code, action))
    if action.get("state_dependent") and not _explicit(action.get("allowed_from_states")):
        findings.append(_finding("STATE_DEPENDENT_ACTION_WITHOUT_ALLOWED_FROM_STATES", action))
    if _explicit(action.get("allowed_from_states")) and not _canonical_states(action):
        findings.append(_finding("STATE_PREDICATE_NOT_MACHINE_READABLE", action))
    if action.get("result_state") and action.get("allowed_from_states") == action.get("result_state"):
        findings.append(_finding("RESULT_STATE_USED_AS_PRE_STATE", action))
    if action.get("role_rule") == "INHERIT_PAGE_ROLE_UNION" or action.get("applicable_role_refs") == action.get("page_role_refs") and action.get("role_dependent"):
        findings.append(_finding("PAGE_ROLE_UNION_USED_AS_ACTION_ROLE_RULE", action))
    if action.get("variant_dependent") and action.get("variant_rule") in {None, "", "ALL_RECORD_VARIANTS"}:
        findings.append(_finding("VARIANT_DEPENDENT_ACTION_WITHOUT_VARIANT_RULE", action))
    if action.get("carrier_variant_ref") and not _explicit(action.get("carrier_variant_rule")):
        findings.append(_finding("CARRIER_VARIANT_ACTION_WITHOUT_VARIANT_BINDING", action))
    return findings


def required_context_fields(action: Mapping[str, Any]) -> set[str]:
    required = {"record_id", "business_object_ref", "current_user_role", "current_user_permissions",
                "application_ref", "page_ref"}
    if action.get("state_rule") != ANY_STATE:
        required.add("record_state")
    if action.get("variant_rule") != ANY_VARIANT:
        required.add("record_variant")
    if action.get("data_scope_rule") != INHERIT_SCOPE:
        required.update(_values(action.get("scope_context_refs")))
    required.update(_values(action.get("precondition_context_refs")))
    return required


def evaluate_record_action(action: Mapping[str, Any], context: Mapping[str, Any]) -> Dict[str, Any]:
    structural = validate_applicability(action)
    if structural:
        return {"action_ref": action.get("action_ref"), "decision": "NOT_APPLICABLE",
                "reason_codes": ["APPLICABILITY_RULE_INVALID", *sorted({item["code"] for item in structural})]}
    missing = sorted(field for field in required_context_fields(action) if context.get(field) is None)
    if missing:
        return {"action_ref": action.get("action_ref"), "decision": "NOT_APPLICABLE",
                "reason_codes": ["RECORD_CONTEXT_INCOMPLETE"], "missing_context": missing}
    reasons: list[str] = []
    roles = _values(action.get("applicable_role_refs"))
    if action.get("role_rule") != ANY_ROLE and context.get("current_user_role") not in roles:
        reasons.append("ROLE_NOT_APPLICABLE")
    permissions = _values(action.get("permission_refs"))
    granted = _values(context.get("current_user_permissions"))
    if action.get("permission_rule") != "NO_ADDITIONAL_PERMISSION" and not permissions.issubset(granted):
        reasons.append("PERMISSION_DENIED")
    allowed = _values(action.get("allowed_from_states"))
    denied = _values(action.get("denied_from_states"))
    if action.get("state_rule") != ANY_STATE and (context.get("record_state") not in allowed or context.get("record_state") in denied):
        reasons.append("STATE_NOT_ALLOWED")
    variants = _values(action.get("applicable_record_variant_refs"))
    if action.get("variant_rule") != ANY_VARIANT and context.get("record_variant") not in variants:
        reasons.append("VARIANT_NOT_APPLICABLE")
    if action.get("data_scope_rule") != INHERIT_SCOPE:
        required_scopes = _values(action.get("required_data_scope_refs"))
        actual_scopes = _values(context.get("current_user_data_scope"))
        if not required_scopes.issubset(actual_scopes):
            reasons.append("DATA_SCOPE_DENIED")
    failed_preconditions = [ref for ref in _values(action.get("preconditions")) if not context.get("precondition_results", {}).get(ref, False)]
    if failed_preconditions:
        reasons.append("PRECONDITION_FAILED")
    return {"action_ref": action.get("action_ref"), "decision": "HIDDEN" if reasons else "VISIBLE",
            "reason_codes": reasons or ["ROLE_MATCH", "PERMISSION_MATCH", "STATE_MATCH", "VARIANT_MATCH", "DATA_SCOPE_MATCH", "VISIBLE"]}


def resolve_record_actions(actions: Sequence[Mapping[str, Any]], context: Mapping[str, Any]) -> Dict[str, Any]:
    evidence = sorted((evaluate_record_action(action, context) for action in actions), key=lambda item: str(item["action_ref"]))
    visible = [item["action_ref"] for item in evidence if item["decision"] == "VISIBLE"]
    disabled = [item["action_ref"] for item in evidence if item["decision"] == "DISABLED"]
    hidden = [item["action_ref"] for item in evidence if item["decision"] in {"HIDDEN", "NOT_APPLICABLE"}]
    material = json.dumps({"visible": visible, "disabled": disabled, "hidden": hidden, "evidence": evidence}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {"visible_action_refs": visible, "disabled_action_refs": disabled, "hidden_action_refs": hidden,
            "decision_evidence": evidence, "visible_set_hash": hashlib.sha256(material.encode()).hexdigest()}


class _Gate:
    gate_ref = ""
    def _result(self, findings: Sequence[Mapping[str, Any]], metrics: Mapping[str, Any]) -> Dict[str, Any]:
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS", "metrics": dict(metrics), "findings": list(findings)}


class RecordActionApplicabilityCompletenessGate(_Gate):
    gate_ref = "MG-RECORD-ACTION-APPLICABILITY-COMPLETENESS"
    def evaluate(self, actions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for action in actions for item in validate_applicability(action)]; counts = Counter(item["code"] for item in findings)
        return self._result(findings, {"record_action_without_applicability_contract": counts["RECORD_ACTION_WITHOUT_APPLICABILITY_CONTRACT"],
            "state_dependent_action_without_allowed_from_states": counts["STATE_DEPENDENT_ACTION_WITHOUT_ALLOWED_FROM_STATES"],
            "role_dependent_action_without_role_rule": counts["ACTION_ROLE_RULE_MISSING"],
            "variant_dependent_action_without_variant_rule": counts["VARIANT_DEPENDENT_ACTION_WITHOUT_VARIANT_RULE"],
            "data_scope_dependent_action_without_scope_rule": counts["ACTION_SCOPE_RULE_MISSING"],
            "carrier_variant_action_without_variant_binding": counts["CARRIER_VARIANT_ACTION_WITHOUT_VARIANT_BINDING"]})


class RecordActionStateVisibilityIntegrityGate(RecordActionApplicabilityCompletenessGate):
    gate_ref = "MG-RECORD-ACTION-STATE-VISIBILITY-INTEGRITY"
    def evaluate(self, actions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        codes = {"STATE_VISIBILITY_RULE_MISSING", "STATE_DEPENDENT_ACTION_WITHOUT_ALLOWED_FROM_STATES", "STATE_PREDICATE_NOT_MACHINE_READABLE", "RESULT_STATE_USED_AS_PRE_STATE"}
        findings = [item for action in actions for item in validate_applicability(action) if item["code"] in codes]; counts = Counter(item["code"] for item in findings)
        return self._result(findings, {code.lower(): counts[code] for code in sorted(codes)})


class RecordActionRoleVisibilityIntegrityGate(RecordActionStateVisibilityIntegrityGate):
    gate_ref = "MG-RECORD-ACTION-ROLE-VISIBILITY-INTEGRITY"
    def evaluate(self, actions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        codes = {"ACTION_ROLE_RULE_MISSING", "PERMISSION_RULE_MISSING", "PAGE_ROLE_UNION_USED_AS_ACTION_ROLE_RULE"}
        findings = [item for action in actions for item in validate_applicability(action) if item["code"] in codes]; counts = Counter(item["code"] for item in findings)
        return self._result(findings, {code.lower(): counts[code] for code in sorted(codes)})


class RecordActionVariantVisibilityIntegrityGate(RecordActionStateVisibilityIntegrityGate):
    gate_ref = "MG-RECORD-ACTION-VARIANT-VISIBILITY-INTEGRITY"
    def evaluate(self, actions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        codes = {"VARIANT_RULE_MISSING", "VARIANT_DEPENDENT_ACTION_WITHOUT_VARIANT_RULE", "CARRIER_VARIANT_ACTION_WITHOUT_VARIANT_BINDING"}
        findings = [item for action in actions for item in validate_applicability(action) if item["code"] in codes]; counts = Counter(item["code"] for item in findings)
        return self._result(findings, {code.lower(): counts[code] for code in sorted(codes)})


class RecordActionDataScopeVisibilityIntegrityGate(RecordActionStateVisibilityIntegrityGate):
    gate_ref = "MG-RECORD-ACTION-DATA-SCOPE-VISIBILITY-INTEGRITY"
    def evaluate(self, actions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [item for action in actions for item in validate_applicability(action) if item["code"] == "ACTION_SCOPE_RULE_MISSING"]
        return self._result(findings, {"action_scope_rule_missing": len(findings)})


class RecordActionContextProjectionIntegrityGate(_Gate):
    gate_ref = "MG-RECORD-ACTION-CONTEXT-PROJECTION-INTEGRITY"
    def evaluate(self, actions: Sequence[Mapping[str, Any]], projected_fields: Sequence[str]) -> Dict[str, Any]:
        available = set(projected_fields); findings = []
        for action in actions:
            missing = sorted(required_context_fields(action) - available)
            if missing:
                findings.append(_finding("REQUIRED_RECORD_CONTEXT_NOT_PROJECTED", action, missing_context=missing))
        return self._result(findings, {"required_record_context_not_projected": len(findings)})


class RecordActionVisibleSetProjectionIntegrityGate(_Gate):
    gate_ref = "MG-RECORD-ACTION-VISIBLE-SET-PROJECTION-INTEGRITY"
    def evaluate(self, bindings: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        for binding in bindings:
            if binding.get("target_scope") != "SINGLE_RECORD":
                continue
            if not binding.get("applicability_contract_ref") or not binding.get("visibility_projection_ref"):
                findings.append(_finding("RENDERER_INPUT_MISSING_VISIBILITY_BINDING", binding))
            if binding.get("renderer_input_mode") == "FLAT_CANONICAL_ACTION_UNION":
                findings.append(_finding("FLAT_PAGE_ACTION_UNION_SENT_TO_RENDERER", binding))
            if not binding.get("evaluator_ref"):
                findings.append(_finding("VISIBILITY_EVALUATOR_MISSING", binding))
        counts = Counter(item["code"] for item in findings)
        return self._result(findings, {"flat_page_action_union_sent_to_renderer": counts["FLAT_PAGE_ACTION_UNION_SENT_TO_RENDERER"],
            "visibility_evaluator_missing": counts["VISIBILITY_EVALUATOR_MISSING"],
            "renderer_input_missing_visibility_binding": counts["RENDERER_INPUT_MISSING_VISIBILITY_BINDING"]})


class HGQ2RecordActionVisibilityIntegrityGate(_Gate):
    gate_ref = "MG-HG-Q2-RECORD-ACTION-VISIBILITY-INTEGRITY"
    def evaluate(self, actions: Sequence[Mapping[str, Any]], bindings: Sequence[Mapping[str, Any]], projected_fields: Sequence[str]) -> Dict[str, Any]:
        gates = [RecordActionApplicabilityCompletenessGate().evaluate(actions), RecordActionStateVisibilityIntegrityGate().evaluate(actions),
                 RecordActionRoleVisibilityIntegrityGate().evaluate(actions), RecordActionVariantVisibilityIntegrityGate().evaluate(actions),
                 RecordActionDataScopeVisibilityIntegrityGate().evaluate(actions), RecordActionContextProjectionIntegrityGate().evaluate(actions, projected_fields),
                 RecordActionVisibleSetProjectionIntegrityGate().evaluate(bindings)]
        return {"gate_ref": self.gate_ref, "status": "PASS" if all(g["status"] == "PASS" for g in gates) else "FAIL",
                "upstream_gate_ref": "MG-HG-Q2-ACTION-PLACEMENT-SEMANTIC-INTEGRITY", "gate_results": gates,
                "metrics": {"failed_gate_count": sum(g["status"] != "PASS" for g in gates)}}
