from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from jsonschema import Draft202012Validator

from aipe_vnext_m1.yaml_io import load_yaml


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    findings: List[str]


class ContractValidator:
    def __init__(self, schema_dir: Path) -> None:
        self.schema_dir = schema_dir

    def validate_file(self, contract_id: str, instance_path: Path) -> ValidationResult:
        return self.validate(contract_id, load_yaml(instance_path))

    def validate(self, contract_id: str, instance: Any) -> ValidationResult:
        schema_path = self.schema_dir / f"{contract_id}.yaml"
        if not schema_path.is_file():
            return ValidationResult(False, [f"UNKNOWN_CONTRACT:{contract_id}"])
        schema = load_yaml(schema_path)
        findings = [error.message for error in sorted(Draft202012Validator(schema).iter_errors(instance), key=str)]
        if not findings and isinstance(instance, dict):
            findings.extend(self._invariants(contract_id, instance))
        return ValidationResult(not findings, findings)

    @staticmethod
    def _invariants(contract_id: str, value: Dict[str, Any]) -> List[str]:
        findings: List[str] = []
        if contract_id == "AIPE_NODE_RESULT_V1":
            outcome = value.get("control_outcome")
            result = value.get("business_result")
            if result == "PASS_WITH_GAPS" and outcome == "HUMAN_REQUIRED" and not value.get("human_gate"):
                findings.append("PASS_WITH_GAPS_MUST_NOT_IMPLY_HUMAN_REQUIRED")
            if outcome == "REPAIR" and not any(g.get("gap_type") == "AUTO_FIXABLE_GAP" for g in value.get("gaps", [])):
                findings.append("REPAIR_REQUIRES_AUTO_FIXABLE_GAP")
            if outcome == "REPAIR" and value.get("repair_round", 0) >= 3:
                findings.append("REPAIR_ROUND_EXHAUSTED")
            if outcome == "EXTERNAL_WAIT" and value.get("human_gate") is not None:
                findings.append("EXTERNAL_WAIT_IS_NOT_HUMAN_GATE")
            if value.get("human_gate") is not None and value.get("human_interaction") is not None:
                findings.append("HUMAN_GATE_AND_INTERACTION_MUST_NOT_BE_OVERLOADED")
        elif contract_id == "AIPE_PRODUCT_CONVERGENCE_ENTRY_V1_1":
            acceptance = value.get("acceptance", {})
            if value.get("entry_allowed") is True and (value.get("blocking_reasons") or acceptance.get("status") != "ACCEPTED"):
                findings.append("ENTRY_ALLOWED_REQUIRES_ACCEPTANCE_AND_ZERO_BLOCKERS")
            prototype = value.get("prototype", {})
            if prototype.get("profile_uses_prototype_expression") and not prototype.get("baseline_reference"):
                findings.append("PROTOTYPE_REFERENCE_REQUIRED_FOR_PROFILE")
            product_intent = value.get("product_intent")
            if product_intent and value.get("entry_allowed") is True:
                if product_intent.get("completeness_gate") != "MG-Q1_PRODUCT_INTENT_COMPLETENESS":
                    findings.append("PRODUCT_INTENT_COMPLETENESS_GATE_REQUIRED")
                if not product_intent.get("atomic_intent_catalog_ref"):
                    findings.append("ATOMIC_INTENT_CATALOG_REFERENCE_REQUIRED")
        elif contract_id == "AIPE_AUTHORIZED_EXECUTION_ENVELOPE_V1":
            scope = value.get("execution_scope", {})
            if not any(scope.get(key) for key in ("goals", "slices", "modules")):
                findings.append("EXECUTION_SCOPE_MUST_BE_NON_EMPTY")
        elif contract_id == "AIPE_CANONICAL_NAVIGATION_MODEL_V1":
            from aipe_vnext_m1.profiles.quick.design_baseline import validate_navigation_model
            findings.extend(item["code"] for item in validate_navigation_model(value))
        elif contract_id == "AIPE_CANONICAL_ROUTE_MODEL_V1":
            from aipe_vnext_m1.profiles.quick.design_baseline import validate_route_model
            findings.extend(item["code"] for item in validate_route_model(value))
        elif contract_id == "AIPE_APPLICATION_SHELL_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.design_baseline import validate_shell_contract
            findings.extend(item["code"] for item in validate_shell_contract(value))
        elif contract_id == "AIPE_PROTOTYPE_PRESENTATION_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.presentation import validate_presentation_contract
            findings.extend(item["code"] for item in validate_presentation_contract(value))
        elif contract_id == "AIPE_BREADCRUMB_PRESENTATION_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.presentation import validate_breadcrumb_contract
            findings.extend(item["code"] for item in validate_breadcrumb_contract(value))
        elif contract_id == "AIPE_AGGREGATE_PAGE_COMPOSITION_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.composition import validate_aggregate_page_composition
            findings.extend(item["code"] for item in validate_aggregate_page_composition(value))
        elif contract_id == "AIPE_SPECIAL_PAGE_EXPERIENCE_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.special_experience import validate_special_page_experience
            findings.extend(item["code"] for item in validate_special_page_experience(value))
        elif contract_id == "AIPE_PAGE_RENDERER_SELECTION_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.special_experience import PageRendererSelectionIntegrityGate
            result = PageRendererSelectionIntegrityGate().evaluate([value])
            findings.extend(item["code"] for item in result["findings"])
        elif contract_id == "AIPE_AGGREGATE_SECTION_EXPERIENCE_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.experience_projection import validate_section_experience
            findings.extend(item["code"] for item in validate_section_experience(value))
        elif contract_id == "AIPE_ACTION_CARRIER_EXPERIENCE_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.experience_projection import validate_carrier_experience
            findings.extend(item["code"] for item in validate_carrier_experience(value))
        elif contract_id == "AIPE_PAGE_EXPERIENCE_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.page_experience import validate_page_experience
            findings.extend(item["code"] for item in validate_page_experience(value))
        elif contract_id == "AIPE_PAGE_QUERY_PROJECTION_V1":
            from aipe_vnext_m1.profiles.quick.page_experience import validate_query_projection
            findings.extend(item["code"] for item in validate_query_projection(value))
        elif contract_id == "AIPE_PAGE_RESULT_PROJECTION_V1":
            from aipe_vnext_m1.profiles.quick.page_experience import validate_result_projection
            findings.extend(item["code"] for item in validate_result_projection(value))
        elif contract_id == "AIPE_LIST_EXPERIENCE_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.page_experience import validate_list_experience
            findings.extend(item["code"] for item in validate_list_experience(value))
        elif contract_id == "AIPE_ACTION_PLACEMENT_CONTRACT_V1":
            from aipe_vnext_m1.profiles.quick.page_experience import validate_action_placement
            findings.extend(item["code"] for item in validate_action_placement(value))
        elif contract_id == "AIPE_ACTION_UI_LABEL_PROJECTION_V1":
            from aipe_vnext_m1.profiles.quick.page_experience import validate_action_ui_label
            findings.extend(item["code"] for item in validate_action_ui_label(value))
        elif contract_id == "AIPE_RUNTIME_CONTRACT_CONSUMPTION_V1":
            from aipe_vnext_m1.profiles.quick.page_experience import RuntimeConsumptionIntegrityGate
            findings.extend(item["code"] for item in RuntimeConsumptionIntegrityGate().evaluate([value])["findings"])
        elif contract_id == "AIPE_PRIMARY_USER_TASK_V1":
            from aipe_vnext_m1.profiles.quick.page_semantic_coherence import validate_primary_user_task
            findings.extend(item["code"] for item in validate_primary_user_task(value))
        elif contract_id == "AIPE_ROLE_VARIANT_V1":
            from aipe_vnext_m1.profiles.quick.page_semantic_coherence import validate_role_variants
            page = {"applicable_roles": [value.get("role_ref")], "role_variants": [value]}
            findings.extend(item["code"] for item in validate_role_variants(page))
        return findings
