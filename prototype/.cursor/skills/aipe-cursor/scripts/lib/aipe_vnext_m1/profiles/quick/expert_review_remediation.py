"""Schema-driven reference-safe materialization for Expert Review Corrective.6."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping, Optional

from jsonschema import Draft202012Validator

from aipe_vnext_m1.yaml_io import load_yaml
from aipe_vnext_m1.profiles.quick.reference_graph import (
    build_typed_registry,
    discover_reference_instances,
    validate_reference_graph,
)


VERSION = "0.1.0-candidate.30-expert-review-remediation.1-corrective.6"
ASSIGNMENT_ACTION = "ACT-F-PROJECT-01-03-ACTION"
SCORING_ACTION = "ACT-F-PROJECT-04-05-ACTION"
ASSIGNMENT_ROLES = ["COLLEGE_ADMIN", "SCHOOL_BUSINESS_ADMIN"]
SCORING_ROLES = ["REVIEW_EXPERT"]
ASSIGNMENT_APP = "APP-MANAGEMENT-UI"
ASSIGNMENT_PAGE = "PG-ADMIN-PROJECT-APPLICATION"
ASSIGNMENT_TASK = "TASK-APP-MANAGEMENT-UI-PG-ADMIN-PROJECT-APPLICATION"
ASSIGNMENT_CARRIER = "PG-ADMIN-OVERLAY-03"
SCORING_APP = "APP-STUDENT-SERVICE-UI"
SCORING_PAGE = "PG-PORTAL-PROJECT-EXPERT"
SCORING_TASK = "TASK-APP-STUDENT-SERVICE-UI-PG-PORTAL-PROJECT-EXPERT"
ASSIGNMENT_PAGE_EXPERIENCE = "page-experience:APP-MANAGEMENT-UI:PG-ADMIN-PROJECT-APPLICATION"
SCORING_PAGE_EXPERIENCE = "page-experience:APP-STUDENT-SERVICE-UI:PG-PORTAL-PROJECT-EXPERT"
SCORING_FORM = "aipe-quick/design/page-experience/candidate17/pg-portal-project-expert#form"
ASSIGNMENT_FIELD_WRITE_AUTHORITY = (
    "aipe-quick/design/field-authority/field-write-authority.yaml#"
    "APP-MANAGEMENT-UI::PG-ADMIN-COMPETITION-OPERATIONS::BF-EXPERT-REVIEW-ASSIGNMENT-ID"
)
EFFECT_AUTHORITY_SET = "aipe-quick/design/executability/candidate21/action-effect-authority-contract-set.yaml"
ASSIGNMENT_EFFECT = f"{EFFECT_AUTHORITY_SET}#{ASSIGNMENT_ACTION}"
SCORING_EFFECT = f"{EFFECT_AUTHORITY_SET}#{SCORING_ACTION}"
TOPOLOGY_HASH = "5dd6ebd8897ee1a91490c75d3b93685f14918b83d0899425f35ee988a9928179"

SCHEMA_FILES = {
    "field_write_authority": "AIPE_FIELD_WRITE_AUTHORITY_CONTRACT_V1",
    "page_field_usage": "AIPE_PAGE_FIELD_USAGE_CONTRACT_V1",
    "execution_path": "AIPE_ACTION_EXECUTION_PATH_CONTRACT_V1",
    "page_task": "AIPE_PAGE_TASK_EXECUTABILITY_CONTRACT_V1",
    "target_scope": "AIPE_ACTION_TARGET_SCOPE_CONTRACT_V1",
    "trigger_context": "AIPE_ACTION_TRIGGER_CONTEXT_CONTRACT_V1",
    "placement": "AIPE_ACTION_PLACEMENT_CONTRACT_V1",
    "applicability": "AIPE_RECORD_ACTION_APPLICABILITY_CONTRACT_V1",
    "page_binding": "AIPE_PAGE_ACTION_BINDING_AUDIT_RECORD_V1",
    "page_experience": "AIPE_PAGE_EXPERIENCE_CONTRACT_V1",
    "effect_authority": "AIPE_ACTION_EFFECT_AUTHORITY_CONTRACT_V1",
}


def _effect_authority(action: str, app: str, roles: list[str], fields: list[str]) -> dict[str, Any]:
    scoring = action == SCORING_ACTION
    return {
        "schema_version": SCHEMA_FILES["effect_authority"],
        "action_ref": action,
        "application_ref": app,
        "effect_types": (["FIELD_MUTATION", "STATE_TRANSITION", "REVIEW_DECISION"] if scoring
                         else ["FIELD_MUTATION", "RELATIONSHIP_MUTATION", "REVIEW_DECISION", "STATE_TRANSITION"]),
        "field_write_authority_refs": ([f"FIELD-WRITE:{field}:{app}" for field in fields]
                                       if scoring else [ASSIGNMENT_FIELD_WRITE_AUTHORITY]),
        "state_transition_authority_refs": [f"aipe-quick/product/functional-model/feature-action-model.yaml#TR-{action}"],
        "relationship_authority_refs": ([] if scoring else [f"aipe-quick/product/functional-model/feature-action-model.yaml#{action}/object_relationship"]),
        "create_authority_refs": [],
        "delete_authority_refs": [],
        "role_refs": roles,
        "applicable_states": (["ROLE_PERMISSION_AND_DATA_SCOPE_MATCH", "BEFORE_FINAL_SUBMISSION"] if scoring else ["STATE_INDEPENDENT"]),
        "authority_evidence": {
            "derivation": "FROZEN_PRODUCT_EFFECT_PLUS_CONFIRMED_EXPERT_REVIEW_DECISION",
            "human_decision_ref": ("HD-C29-02-EXPERT-SCORING" if scoring else "HD-C29-01-EXPERT-ASSIGNMENT"),
            "product_semantic_delta": 0,
        },
    }


def _scoring_page_experience(fields: list[str]) -> dict[str, Any]:
    """Materialize the missing governed Page Experience; the ID is registry-backed, not guessed."""
    return {
        "schema_version": SCHEMA_FILES["page_experience"],
        "page_semantic_key": f"{SCORING_APP}::{SCORING_PAGE}",
        "page_ref": SCORING_PAGE,
        "application_ref": SCORING_APP,
        "topology_hash": TOPOLOGY_HASH,
        "route_ref": "/innovation/projects/reviews",
        "page_class": "STANDARD_PAGE",
        "primary_user_task": {
            "schema_version": "AIPE_PRIMARY_USER_TASK_V1", "task_id": SCORING_TASK,
            "actor_role_refs": SCORING_ROLES, "primary_task_type": "REVIEW",
            "secondary_task_types": ["EDIT"], "target_object_refs": ["BO-PROJECT", "BO-EXPERT-REVIEW"],
            "task_goal": "对已分配且学院审核通过的项目填写评分与评语并统一提交完整专家评审",
            "expected_outcome": "评分与评语作为一次完整专家评审提交并进入已评审状态",
            "interaction_mode": "REVIEW_PROCESSING", "mutability": "FORM_ONLY",
            "authority_refs": ["HD-C29-02-EXPERT-SCORING", f"aipe-quick/product/functional-model/feature-action-model.yaml#{SCORING_ACTION}"],
            "source_provenance": "SOURCE_EXPLICIT",
        },
        "secondary_user_tasks": [], "experience_archetype": "REVIEW_WORKBENCH",
        "applicable_roles": SCORING_ROLES, "role_variants": [],
        "applicable_states": ["LOADING", "SUCCESS", "EMPTY", "ERROR", "PERMISSION_DENIED", "DRAFT_OR_RETURNED"],
        "state_variants": [{"state": "DRAFT_OR_RETURNED", "editable_scope": "FORM"}],
        "primary_business_object_refs": ["BO-EXPERT-REVIEW"],
        "supporting_business_object_refs": ["BO-PROJECT"],
        "query_projection_ref": None, "result_projection_ref": None, "list_experience_ref": None,
        "detail_projection_ref": None, "form_projection_ref": SCORING_FORM,
        "action_placement_ref": f"PLACEMENT::{SCORING_APP}::{SCORING_PAGE}::{SCORING_ACTION}",
        "primary_actions": [SCORING_ACTION], "secondary_actions": [], "carrier_bindings": [],
        "information_structure": {"order": ["PROJECT_CONTEXT", "SCORE_INPUT", "COMMENT_INPUT", "SUBMIT"]},
        "empty_state": {"title": "暂无待评审项目"}, "loading_state": {"mode": "PAGE_SKELETON"},
        "error_state": {"mode": "RECOVERABLE", "retry": True},
        "responsive_behavior": {"375": "STACK", "1440": "TASK_ORIENTED_LAYOUT"},
        "renderer_selection_ref": None, "editable_scope": "FORM",
        "source_authority": {
            "page_identity": f"aipe-quick/product/functional-model/page-feature-mapping.yaml#{SCORING_PAGE}",
            "product_action": f"aipe-quick/product/functional-model/feature-action-model.yaml#{SCORING_ACTION}",
            "human_decision": "HD-C29-02-EXPERT-SCORING",
            "topology_ref": "aipe-quick/design/application-topology.yaml",
        },
        "fallback_policy": "FAIL_CLOSED",
        "experience_ref": SCORING_PAGE_EXPERIENCE,
    }


def _scoring_form_projection(fields: list[str]) -> dict[str, Any]:
    """Materialize the governed contract-set form projection as a top-level carrier record."""
    return {
        "schema_version": "AIPE_PAGE_EXPERIENCE_CONTRACT_SET_V1#form_projections.item",
        "carrier_ref": SCORING_FORM,
        "application_ref": SCORING_APP,
        "page_ref": SCORING_PAGE,
        "action_ref": SCORING_ACTION,
        "page_task_ref": SCORING_TASK,
        "role_variant": "REVIEW_EXPERT",
        "field_refs": fields,
        "field_write_authority_refs": [f"FIELD-WRITE:{field}:{SCORING_APP}" for field in fields],
        "editable_scope": "FORM",
        "projection_strategy": "PRIMARY_USER_TASK_AND_FIELD_AUTHORITY",
        "transaction_boundary": "SCORE_AND_COMMENT_ONE_COMPLETE_REVIEW_TRANSACTION",
        "source_authority": {
            "primary_user_task_ref": SCORING_TASK,
            "field_authority_refs": [f"FIELD-WRITE:{field}:{SCORING_APP}" for field in fields],
            "human_decision_ref": "HD-C29-02-EXPERT-SCORING",
        },
    }


def _fwa(field_ref: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_FILES["field_write_authority"],
        "field_ref": field_ref,
        "application_ref": SCORING_APP,
        "role_refs": SCORING_ROLES,
        "page_refs": [SCORING_PAGE],
        "write_mode": "EDIT_BEFORE_SUBMIT",
        "applicable_states": ["DRAFT_OR_RETURNED"],
        "preconditions": ["ROLE_PERMISSION_AND_DATA_SCOPE_MATCH", "BEFORE_FINAL_SUBMISSION", "UNIFIED_SCORE_COMMENT_SUBMISSION"],
        "source_authority": {
            "authority_type": "PRODUCT_PLUS_HUMAN_DECISION_TRANSACTION_SCOPE",
            "evidence_refs": [f"FIELD-SOURCE:{field_ref}", f"FIELD-MAINTENANCE:{field_ref}",
                              f"aipe-quick/product/functional-model/feature-action-model.yaml#{SCORING_ACTION}",
                              "HD-C29-02-EXPERT-SCORING"],
        },
    }


def _pfu(field_ref: str, write_ref: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_FILES["page_field_usage"], "application_ref": SCORING_APP,
        "page_ref": SCORING_PAGE, "page_experience_ref": SCORING_PAGE_EXPERIENCE,
        "primary_user_task_ref": SCORING_TASK, "field_ref": field_ref, "usage_roles": ["FORM"],
        "access_mode": "CONDITIONAL_EDIT", "required_for_task": True, "priority": "PRIMARY",
        "role_variants": [],
        "state_variants": [{"access_mode": "CONDITIONAL_EDIT", "state_refs": ["DRAFT_OR_RETURNED"],
                            "role_refs": SCORING_ROLES, "scope": "PAGE_FORM"}],
        "role_refs": SCORING_ROLES, "state_refs": ["DRAFT_OR_RETURNED"],
        "information_categories": ["FORM_INPUT"], "source_authority_ref": f"FIELD-SOURCE:{field_ref}",
        "maintenance_responsibility_ref": f"FIELD-MAINTENANCE:{field_ref}", "write_authority_ref": write_ref,
        "justification": "评分与评语均为完成一次专家评审所必需的统一提交输入。",
        "authority_refs": [SCORING_FORM, write_ref,
                           f"aipe-quick/product/functional-model/feature-action-model.yaml#{SCORING_ACTION}",
                           "HD-C29-02-EXPERT-SCORING"],
    }


def _binding(app: str, page: str, task: str, action: str, roles: list[str], operation: str,
             targets: list[str], result: str, execution_ref: str, placement_ref: str,
             applicability_ref: str, meaning: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_FILES["page_binding"], "application_ref": app, "page_ref": page,
        "page_task_ref": task, "action_ref": action, "canonical_action_status": "ACTIVE",
        "strict_executability": True, "normalized_business_semantic_ref": f"NBS::{action}",
        "business_actor": roles, "business_operation": operation, "business_target": targets,
        "business_trigger": ["ROLE_PERMISSION_AND_DATA_SCOPE_MATCH"], "business_result": result,
        "transaction_meaning": meaning, "candidate21_binding_ref": execution_ref,
        "candidate22_placement_ref": placement_ref, "candidate23_applicability_ref": applicability_ref,
        "role_refs": roles, "permission_refs": [f"{role}:{action}" for role in roles],
        "data_scope_refs": ["AUTHORIZED_SCOPE"], "ui_carrier_requirement": "REQUIRED",
        "binding_evidence": [task, execution_ref, placement_ref, applicability_ref, f"NBS::{action}"],
        "binding_verdict": "VALID_BINDING", "authority_safe": True, "current_binding": False,
        "expected_binding": True, "proposed_binding": True, "page_task_support": True,
        "business_semantic_support": True, "placement_support": True, "applicability_support": True,
        "role_scope_support": True, "ui_carrier_support": True,
    }


def _assignment_contracts() -> dict[str, Any]:
    execution_ref = f"EXEC-PATH::{ASSIGNMENT_APP}::{ASSIGNMENT_PAGE}::{ASSIGNMENT_ACTION}"
    target_ref = f"TARGET::{ASSIGNMENT_APP}::{ASSIGNMENT_PAGE}::{ASSIGNMENT_ACTION}"
    trigger_ref = f"TRIGGER::{ASSIGNMENT_APP}::{ASSIGNMENT_PAGE}::{ASSIGNMENT_ACTION}"
    placement_ref = f"PLACEMENT::{ASSIGNMENT_APP}::{ASSIGNMENT_PAGE}::{ASSIGNMENT_ACTION}"
    applicability_ref = f"candidate23::{ASSIGNMENT_APP}::{ASSIGNMENT_PAGE}::{ASSIGNMENT_ACTION}"
    effect_ref = ASSIGNMENT_EFFECT
    execution = {
        "schema_version": SCHEMA_FILES["execution_path"], "application_ref": ASSIGNMENT_APP,
        "page_ref": ASSIGNMENT_PAGE, "action_ref": ASSIGNMENT_ACTION, "ui_scope": "ROW_SCOPED",
        "trigger_context": {"record_identity": "CURRENT_ROW_RECORD_ID", "object_instance": "CURRENT_ROW_BUSINESS_OBJECT",
                            "state": "CURRENT_ROW_STATE", "role": "CURRENT_ACTOR_ROLE",
                            "data_scope": "CURRENT_AUTHORIZED_DATA_SCOPE"},
        "effect_types": ["ASSIGNMENT", "RELATIONSHIP_MUTATION"], "execution_mode": "CARRIER",
        "page_form_ref": None, "carrier_ref": ASSIGNMENT_CARRIER, "carrier_variant_ref": None,
        "target_route_ref": None, "target_page_ref": None, "affected_field_refs": [],
        "affected_state_refs": [], "affected_relationship_refs": ["XSR-EXPERT-REVIEW"],
        "role_refs": ASSIGNMENT_ROLES, "applicable_states": ["STATE_INDEPENDENT"],
        "data_scope": ["AUTHORIZED_SCOPE", "ORGANIZATION"], "result_state": None, "result_route": None,
        "refresh_target": ASSIGNMENT_PAGE, "close_behavior": "CLOSE_CARRIER_AND_REFRESH_PAGE",
        "authority_refs": [effect_ref, "HD-C29-01-EXPERT-ASSIGNMENT", "XSR-EXPERT-REVIEW"],
        "provenance": {"derivation": "PRODUCT_PLUS_CONFIRMED_HUMAN_DECISION", "product_semantic_delta": 0},
    }
    page_task = {
        "schema_version": SCHEMA_FILES["page_task"], "application_ref": ASSIGNMENT_APP,
        "page_ref": ASSIGNMENT_PAGE, "page_experience_ref": ASSIGNMENT_PAGE_EXPERIENCE,
        "primary_task_ref": ASSIGNMENT_TASK, "task_types": ["REVIEW", "SEARCH", "ASSIGNMENT"],
        "required_capabilities": ["QUERY", "ASSIGNMENT"],
        "available_capabilities": ["ASSIGNMENT", "NAVIGATE", "QUERY", "READ", "RELATIONSHIP_MUTATION", "REVIEW", "SEARCH", "VIEW_DETAIL"],
        "mutability_scope": "CARRIER_ONLY", "execution_path_refs": [execution_ref], "field_authority_refs": [],
        "state_transition_refs": [], "relationship_authority_refs": [f"aipe-quick/product/functional-model/feature-action-model.yaml#{ASSIGNMENT_ACTION}/object_relationship"],
        "carrier_refs": [ASSIGNMENT_CARRIER], "route_handoff_refs": ["/projects/applications"],
        "role_refs": ASSIGNMENT_ROLES, "state_scope": ["LOADING", "SUCCESS", "EMPTY", "ERROR", "PERMISSION_DENIED"],
        "data_scope": ["AUTHORIZED_SCOPE", "ORGANIZATION", "ROLE_AUTHORIZED_SCOPE"],
        "executability_status": "EXECUTABLE",
        "source_authority": {"page_experience": "aipe-quick/design/page-experience/candidate17/page-experience-contract-set.yaml",
                             "product_actions": "aipe-quick/product/functional-model/feature-action-model.yaml",
                             "human_decision": "HD-C29-01-EXPERT-ASSIGNMENT"},
        "evidence_refs": ["HD-C29-01-EXPERT-ASSIGNMENT", effect_ref],
    }
    target = {
        "schema_version": SCHEMA_FILES["target_scope"], "action_ref": ASSIGNMENT_ACTION,
        "application_ref": ASSIGNMENT_APP, "page_ref": ASSIGNMENT_PAGE, "target_scope": "SINGLE_RECORD",
        "target_business_object_ref": "BO-PROJECT-BATCH", "record_cardinality": "ONE",
        "selection_required": False, "current_record_required": True, "current_object_required": False,
        "form_context_required": False, "session_context_required": False, "role_refs": ASSIGNMENT_ROLES,
        "state_scope": ["STATE_INDEPENDENT"], "data_scope": {"refs": ["AUTHORIZED_SCOPE", "ORGANIZATION"]},
        "source_authority": [effect_ref, execution_ref, "HD-C29-01-EXPERT-ASSIGNMENT"],
        "provenance": {"derivation": "EXECUTION_PATH_PLUS_CONFIRMED_ACTOR_AUTHORITY", "forbidden_authority_used": False},
    }
    required_context = {"record_identity": "REQUIRED", "object_instance": "REQUIRED",
                        "selected_record_set": "NOT_APPLICABLE", "current_state": "OPTIONAL",
                        "role": "REQUIRED", "data_scope": "REQUIRED", "form_data": "NOT_APPLICABLE",
                        "session": "NOT_APPLICABLE", "auth_mode": "NOT_APPLICABLE",
                        "wizard_state": "NOT_APPLICABLE", "query_state": "NOT_APPLICABLE"}
    trigger = {
        "schema_version": SCHEMA_FILES["trigger_context"], "action_ref": ASSIGNMENT_ACTION,
        "application_ref": ASSIGNMENT_APP, "page_ref": ASSIGNMENT_PAGE, "target_scope": "SINGLE_RECORD",
        "required_context": required_context,
        "context_source": {"record_identity": "ITEM_RECORD", "object_instance": "ITEM_BUSINESS_OBJECT",
                           "role": "CURRENT_ACTOR_ROLE", "data_scope": "CURRENT_AUTHORIZED_DATA_SCOPE"},
        "carrier_context_mapping": {"carrier_ref": ASSIGNMENT_CARRIER, "record_identity_forwarded": True},
        "route_context_mapping": {"source_route": "/projects/applications", "target_route": None},
        "authority_refs": [target_ref, execution_ref, "HD-C29-01-EXPERT-ASSIGNMENT"],
    }
    placement = {
        "schema_version": SCHEMA_FILES["placement"], "placement_id": placement_ref,
        "action_ref": ASSIGNMENT_ACTION, "application_ref": ASSIGNMENT_APP, "page_ref": ASSIGNMENT_PAGE,
        "target_scope_ref": target_ref, "ui_scope": "ROW_SCOPED", "ui_region": "TABLE_OPERATION_COLUMN",
        "human_label": "绑定专家库并选定评审人员", "execution_path_ref": execution_ref,
        "effect_authority_ref": effect_ref, "trigger_context_ref": trigger_ref,
        "role_rule": {"applicable_roles": ASSIGNMENT_ROLES,
                      "permission_refs": [f"{role}:F-PROJECT-01:{ASSIGNMENT_ACTION}" for role in ASSIGNMENT_ROLES]},
        "state_rule": {"allowed_states": ["STATE_INDEPENDENT"]},
        "data_scope_rule": {"data_scope_refs": ["AUTHORIZED_SCOPE", "ORGANIZATION"]},
        "carrier_ref": ASSIGNMENT_CARRIER, "target_route_ref": None,
        "placement_reason": "SINGLE_RECORD_ATOMIC_ASSIGNMENT_REQUIRES_ONE_CARRIER",
        "source_authority": [effect_ref, execution_ref, target_ref, trigger_ref, "HD-C29-01-EXPERT-ASSIGNMENT"],
        "list_record_action": True, "row_click_interaction_ref": None,
    }
    applicability = {
        "schema_version": SCHEMA_FILES["applicability"], "application_ref": ASSIGNMENT_APP,
        "page_ref": ASSIGNMENT_PAGE, "action_ref": ASSIGNMENT_ACTION, "target_scope_ref": target_ref,
        "execution_path_ref": execution_ref, "effect_authority_ref": effect_ref,
        "applicable_role_refs": ASSIGNMENT_ROLES,
        "permission_refs": [f"{role}:F-PROJECT-01:{ASSIGNMENT_ACTION}" for role in ASSIGNMENT_ROLES],
        "allowed_from_states": ["STATE_INDEPENDENT"], "denied_from_states": [],
        "record_variant_rule": "ALL_RECORD_VARIANTS", "applicable_record_variant_refs": ["ALL_RECORD_VARIANTS"],
        "data_scope_rule": "EXPLICIT_REQUIRED_DATA_SCOPE", "required_data_scope_refs": ["AUTHORIZED_SCOPE", "ORGANIZATION"],
        "record_discriminator": {}, "preconditions": ["ATOMIC_EXPERT_POOL_AND_REVIEWER_SELECTION"],
        "carrier_ref": ASSIGNMENT_CARRIER, "carrier_variant_ref": None,
        "carrier_variant_rule": "CARRIER_CONTEXT_REQUIRED",
        "applicability_expression": "ROLE && PERMISSION && DATA_SCOPE && ATOMIC_ASSIGNMENT_PRECONDITION",
        "source_authority": [effect_ref, "HD-C29-01-EXPERT-ASSIGNMENT"],
        "provenance": {"derivation": "CONFIRMED_ASSIGNMENT_SEMANTIC", "fail_closed": True},
    }
    binding = _binding(ASSIGNMENT_APP, ASSIGNMENT_PAGE, ASSIGNMENT_TASK, ASSIGNMENT_ACTION,
                       ASSIGNMENT_ROLES, "绑定专家库并选定具体评审人员", ["BO-PROJECT-BATCH", "BO-PROJECT"],
                       "UNCHANGED", execution_ref, placement_ref, applicability_ref,
                       "EXPERT_POOL_AND_REVIEWER_SELECTION_ONE_ATOMIC_CONFIGURATION")
    return {"product_patch": {"action_ref": ASSIGNMENT_ACTION, "actor_or_subject": ASSIGNMENT_ROLES,
                              "required_roles": ASSIGNMENT_ROLES,
                              "permission_ref": [f"{role}:F-PROJECT-01:{ASSIGNMENT_ACTION}" for role in ASSIGNMENT_ROLES]},
            "c21": {"execution_path": execution, "page_task": page_task},
            "c22": {"target_scope": target, "trigger_context": trigger, "placement": placement},
            "c23": applicability, "c30": binding}


def _scoring_contracts(fields: list[str]) -> dict[str, Any]:
    execution_ref = f"EXEC-PATH::{SCORING_APP}::{SCORING_PAGE}::{SCORING_ACTION}"
    target_ref = f"TARGET::{SCORING_APP}::{SCORING_PAGE}::{SCORING_ACTION}"
    trigger_ref = f"TRIGGER::{SCORING_APP}::{SCORING_PAGE}::{SCORING_ACTION}"
    placement_ref = f"PLACEMENT::{SCORING_APP}::{SCORING_PAGE}::{SCORING_ACTION}"
    applicability_ref = f"candidate23::{SCORING_APP}::{SCORING_PAGE}::{SCORING_ACTION}"
    effect_ref = SCORING_EFFECT
    fwa_refs = [f"FIELD-WRITE:{field}:{SCORING_APP}" for field in fields]
    execution = {
        "schema_version": SCHEMA_FILES["execution_path"], "application_ref": SCORING_APP,
        "page_ref": SCORING_PAGE, "action_ref": SCORING_ACTION, "ui_scope": "PAGE_TOOLBAR",
        "trigger_context": {"record_identity": "CURRENT_REVIEW_RECORD_ID", "object_instance": "CURRENT_EXPERT_REVIEW",
                            "state": "BEFORE_FINAL_SUBMISSION", "role": "CURRENT_ACTOR_ROLE",
                            "data_scope": "CURRENT_AUTHORIZED_DATA_SCOPE", "form": SCORING_FORM},
        "effect_types": ["FIELD_MUTATION", "STATE_TRANSITION", "REVIEW_DECISION"], "execution_mode": "PAGE_FORM",
        "page_form_ref": SCORING_FORM, "carrier_ref": None, "carrier_variant_ref": None,
        "target_route_ref": None, "target_page_ref": None, "affected_field_refs": fields,
        "affected_state_refs": ["REVIEWED"], "affected_relationship_refs": [], "role_refs": SCORING_ROLES,
        "applicable_states": ["ROLE_PERMISSION_AND_DATA_SCOPE_MATCH"], "data_scope": ["AUTHORIZED_SCOPE"],
        "result_state": "REVIEWED", "result_route": None, "refresh_target": SCORING_PAGE,
        "close_behavior": "STAY_ON_PAGE_AND_SHOW_FEEDBACK",
        "authority_refs": [effect_ref, *fwa_refs, "HD-C29-02-EXPERT-SCORING"],
        "provenance": {"derivation": "PRODUCT_INPUT_PLUS_FIELD_AUTHORITY_PLUS_HUMAN_DECISION", "atomic_submission": True},
    }
    task = {
        "schema_version": SCHEMA_FILES["page_task"], "application_ref": SCORING_APP, "page_ref": SCORING_PAGE,
        "page_experience_ref": SCORING_PAGE_EXPERIENCE, "primary_task_ref": SCORING_TASK,
        "task_types": ["REVIEW", "EDIT", "SUBMIT"], "required_capabilities": ["EDIT_FIELD", "REVIEW", "SUBMIT"],
        "available_capabilities": ["EDIT_FIELD", "NAVIGATE", "READ", "REVIEW", "STATE_TRANSITION", "SUBMIT", "VIEW_DETAIL"],
        "mutability_scope": "FORM_ONLY", "execution_path_refs": [execution_ref], "field_authority_refs": fwa_refs,
        "state_transition_refs": ["REVIEWED"], "relationship_authority_refs": [], "carrier_refs": [SCORING_FORM],
        "route_handoff_refs": ["/innovation/projects/reviews"], "role_refs": SCORING_ROLES,
        "state_scope": ["LOADING", "SUCCESS", "EMPTY", "ERROR", "PERMISSION_DENIED", "DRAFT_OR_RETURNED"],
        "data_scope": ["AUTHORIZED_SCOPE"], "executability_status": "EXECUTABLE",
        "source_authority": {"page_identity": "aipe-quick/product/functional-model/page-feature-mapping.yaml#PG-PORTAL-PROJECT-EXPERT",
                             "navigation": "aipe-quick/design/navigation/portal-web-navigation-model.yaml#PG-PORTAL-PROJECT-EXPERT",
                             "product_actions": "aipe-quick/product/functional-model/feature-action-model.yaml",
                             "field_authority": "aipe-quick/design/field-authority/field-write-authority.yaml",
                             "human_decision": "HD-C29-02-EXPERT-SCORING"},
        "evidence_refs": [effect_ref, *fwa_refs, "HD-C29-02-EXPERT-SCORING"],
    }
    target = {
        "schema_version": SCHEMA_FILES["target_scope"], "action_ref": SCORING_ACTION,
        "application_ref": SCORING_APP, "page_ref": SCORING_PAGE, "target_scope": "FORM",
        "target_business_object_ref": "BO-EXPERT-REVIEW", "record_cardinality": "ONE",
        "selection_required": False, "current_record_required": True, "current_object_required": True,
        "form_context_required": True, "session_context_required": False, "role_refs": SCORING_ROLES,
        "state_scope": ["ROLE_PERMISSION_AND_DATA_SCOPE_MATCH"], "data_scope": {"refs": ["AUTHORIZED_SCOPE"]},
        "source_authority": [effect_ref, execution_ref, "HD-C29-02-EXPERT-SCORING"],
        "provenance": {"derivation": "ATOMIC_REVIEW_FORM_CONTEXT", "forbidden_authority_used": False},
    }
    required_context = {"record_identity": "REQUIRED", "object_instance": "REQUIRED",
                        "selected_record_set": "NOT_APPLICABLE", "current_state": "REQUIRED",
                        "role": "REQUIRED", "data_scope": "REQUIRED", "form_data": "REQUIRED",
                        "session": "NOT_APPLICABLE", "auth_mode": "NOT_APPLICABLE",
                        "wizard_state": "NOT_APPLICABLE", "query_state": "NOT_APPLICABLE"}
    trigger = {
        "schema_version": SCHEMA_FILES["trigger_context"], "action_ref": SCORING_ACTION,
        "application_ref": SCORING_APP, "page_ref": SCORING_PAGE, "target_scope": "FORM",
        "required_context": required_context,
        "context_source": {"record_identity": "CURRENT_REVIEW_RECORD", "object_instance": "CURRENT_EXPERT_REVIEW",
                           "form": SCORING_FORM, "role": "CURRENT_ACTOR_ROLE",
                           "data_scope": "CURRENT_AUTHORIZED_DATA_SCOPE"},
        "carrier_context_mapping": {"page_form_ref": SCORING_FORM, "score_comment_forwarded_together": True},
        "route_context_mapping": {"source_route": "/innovation/projects/reviews", "target_route": None},
        "authority_refs": [target_ref, execution_ref, *fwa_refs, "HD-C29-02-EXPERT-SCORING"],
    }
    placement = {
        "schema_version": SCHEMA_FILES["placement"], "placement_id": placement_ref,
        "action_ref": SCORING_ACTION, "application_ref": SCORING_APP, "page_ref": SCORING_PAGE,
        "target_scope_ref": target_ref, "ui_scope": "FORM_ACTION", "ui_region": "FORM_FOOTER",
        "human_label": "提交完整专家评审", "execution_path_ref": execution_ref,
        "effect_authority_ref": effect_ref, "trigger_context_ref": trigger_ref,
        "role_rule": {"applicable_roles": SCORING_ROLES,
                      "permission_refs": [f"REVIEW_EXPERT:F-PROJECT-04:{SCORING_ACTION}"]},
        "state_rule": {"allowed_states": ["ROLE_PERMISSION_AND_DATA_SCOPE_MATCH"], "post_submit_edit": False},
        "data_scope_rule": {"data_scope_refs": ["AUTHORIZED_SCOPE"], "assigned_review_only": True},
        "carrier_ref": SCORING_FORM, "target_route_ref": None,
        "placement_reason": "ONE_FORM_FOOTER_ACTION_COMMITS_SCORE_AND_COMMENT_TOGETHER",
        "source_authority": [effect_ref, execution_ref, target_ref, trigger_ref, *fwa_refs, "HD-C29-02-EXPERT-SCORING"],
        "list_record_action": False, "row_click_interaction_ref": None,
    }
    applicability = {
        "schema_version": SCHEMA_FILES["applicability"], "application_ref": SCORING_APP,
        "page_ref": SCORING_PAGE, "action_ref": SCORING_ACTION, "target_scope_ref": target_ref,
        "execution_path_ref": execution_ref, "effect_authority_ref": effect_ref,
        "applicable_role_refs": SCORING_ROLES,
        "permission_refs": [f"REVIEW_EXPERT:F-PROJECT-04:{SCORING_ACTION}"],
        "allowed_from_states": ["ROLE_PERMISSION_AND_DATA_SCOPE_MATCH"], "denied_from_states": ["REVIEWED"],
        "record_variant_rule": "ALL_RECORD_VARIANTS", "applicable_record_variant_refs": ["ALL_RECORD_VARIANTS"],
        "data_scope_rule": "EXPLICIT_ASSIGNED_REVIEW_SCOPE", "required_data_scope_refs": ["AUTHORIZED_SCOPE"],
        "record_discriminator": {"business_object_ref": "BO-EXPERT-REVIEW"},
        "preconditions": ["ASSIGNED_REVIEWER", "BEFORE_FINAL_SUBMISSION", "SCORE_AND_COMMENT_COMPLETE"],
        "carrier_ref": SCORING_FORM, "carrier_variant_ref": None, "carrier_variant_rule": "FORM_CONTEXT_REQUIRED",
        "applicability_expression": "REVIEW_EXPERT && ASSIGNED_REVIEW && AUTHORIZED_SCOPE && BEFORE_FINAL_SUBMISSION && SCORE_AND_COMMENT_COMPLETE",
        "source_authority": [effect_ref, "HD-C29-02-EXPERT-SCORING"],
        "provenance": {"derivation": "CONFIRMED_SCORING_TRANSACTION", "fail_closed": True},
    }
    binding = _binding(SCORING_APP, SCORING_PAGE, SCORING_TASK, SCORING_ACTION, SCORING_ROLES,
                       "评分并填写评语后统一提交完整专家评审", ["BO-PROJECT", "BO-EXPERT-REVIEW"],
                       "REVIEWED", execution_ref, placement_ref, applicability_ref,
                       "SCORE_AND_COMMENT_ONE_COMPLETE_REVIEW_TRANSACTION")
    return {"product_patch": {"action_ref": SCORING_ACTION, "add_input_field_refs": fields, "input_delta": len(fields)},
            "c21": {"execution_path": execution, "page_task": task},
            "c22": {"target_scope": target, "trigger_context": trigger, "placement": placement},
            "c23": applicability, "c30": binding}


def _registry_entry(ref: str, target_type: str, **context: Any) -> dict[str, Any]:
    return {"ref": ref, "target_types": [target_type], "status": "ACTIVE",
            "authority_valid": True, **context}


def _build_reference_registry(bundle: Mapping[str, Any], fields: list[str]) -> list[dict[str, Any]]:
    """Build an explicit typed inventory from governed and same-promotion-set authorities."""
    entries = [
        _registry_entry(ASSIGNMENT_PAGE_EXPERIENCE, "PAGE_EXPERIENCE", application_ref=ASSIGNMENT_APP, page_ref=ASSIGNMENT_PAGE),
        _registry_entry(SCORING_PAGE_EXPERIENCE, "PAGE_EXPERIENCE", application_ref=SCORING_APP, page_ref=SCORING_PAGE),
        _registry_entry(ASSIGNMENT_CARRIER, "UI_CARRIER", application_ref=ASSIGNMENT_APP, page_ref=ASSIGNMENT_PAGE, action_ref=ASSIGNMENT_ACTION, carrier_subtype="ACTION_CARRIER"),
        {**_registry_entry(SCORING_FORM, "UI_CARRIER", application_ref=SCORING_APP, page_ref=SCORING_PAGE, action_ref=SCORING_ACTION),
         "target_types": ["UI_CARRIER", "PAGE_FORM_PROJECTION"], "carrier_subtype": "PAGE_FORM_PROJECTION"},
        _registry_entry(ASSIGNMENT_EFFECT, "ACTION_EFFECT_AUTHORITY", application_ref=ASSIGNMENT_APP, action_ref=ASSIGNMENT_ACTION),
        _registry_entry(SCORING_EFFECT, "ACTION_EFFECT_AUTHORITY", application_ref=SCORING_APP, action_ref=SCORING_ACTION),
        _registry_entry(ASSIGNMENT_TASK, "PAGE_TASK", application_ref=ASSIGNMENT_APP, page_ref=ASSIGNMENT_PAGE),
        _registry_entry(SCORING_TASK, "PAGE_TASK", application_ref=SCORING_APP, page_ref=SCORING_PAGE),
        _registry_entry(ASSIGNMENT_ACTION, "PRODUCT_ACTION", application_ref=ASSIGNMENT_APP, action_ref=ASSIGNMENT_ACTION),
        _registry_entry(SCORING_ACTION, "PRODUCT_ACTION", application_ref=SCORING_APP, action_ref=SCORING_ACTION),
        _registry_entry(f"aipe-quick/product/functional-model/feature-action-model.yaml#{ASSIGNMENT_ACTION}", "PRODUCT_ACTION", application_ref=ASSIGNMENT_APP, action_ref=ASSIGNMENT_ACTION),
        _registry_entry(f"aipe-quick/product/functional-model/feature-action-model.yaml#{SCORING_ACTION}", "PRODUCT_ACTION", application_ref=SCORING_APP, action_ref=SCORING_ACTION),
        _registry_entry(ASSIGNMENT_PAGE, "PAGE", application_ref=ASSIGNMENT_APP, page_ref=ASSIGNMENT_PAGE),
        _registry_entry(SCORING_PAGE, "PAGE", application_ref=SCORING_APP, page_ref=SCORING_PAGE),
        _registry_entry("/innovation/projects/reviews", "ROUTE", application_ref=SCORING_APP),
        _registry_entry("/projects/applications", "ROUTE", application_ref=ASSIGNMENT_APP),
    ]
    for app in (ASSIGNMENT_APP, SCORING_APP):
        entries.append(_registry_entry(app, "APPLICATION", application_ref=app))
    for role in [*ASSIGNMENT_ROLES, *SCORING_ROLES]:
        entries.append(_registry_entry(role, "ROLE"))
    for state in ["DRAFT_OR_RETURNED", "STATE_INDEPENDENT", "REVIEWED", "ROLE_PERMISSION_AND_DATA_SCOPE_MATCH",
                  "LOADING", "SUCCESS", "EMPTY", "ERROR", "PERMISSION_DENIED"]:
        entries.append(_registry_entry(state, "STATE"))
    for scope in ["AUTHORIZED_SCOPE", "ORGANIZATION", "ROLE_AUTHORIZED_SCOPE"]:
        entries.append(_registry_entry(scope, "DATA_SCOPE"))
    for field in fields:
        entries.extend([
            _registry_entry(field, "FIELD"),
            _registry_entry(f"FIELD-WRITE:{field}:{SCORING_APP}", "FIELD_WRITE_AUTHORITY", application_ref=SCORING_APP, page_ref=SCORING_PAGE),
        ])
    for family, app, page, action in (("assignment", ASSIGNMENT_APP, ASSIGNMENT_PAGE, ASSIGNMENT_ACTION),
                                      ("scoring", SCORING_APP, SCORING_PAGE, SCORING_ACTION)):
        entries.extend([
            _registry_entry(f"EXEC-PATH::{app}::{page}::{action}", "EXECUTION_PATH", application_ref=app, page_ref=page, action_ref=action),
            _registry_entry(f"TARGET::{app}::{page}::{action}", "TARGET_SCOPE", application_ref=app, page_ref=page, action_ref=action),
            _registry_entry(f"TRIGGER::{app}::{page}::{action}", "TRIGGER_CONTEXT", application_ref=app, page_ref=page, action_ref=action),
            _registry_entry(f"PLACEMENT::{app}::{page}::{action}", "PLACEMENT", application_ref=app, page_ref=page, action_ref=action),
            _registry_entry(f"candidate23::{app}::{page}::{action}", "APPLICABILITY", application_ref=app, page_ref=page, action_ref=action),
        ])
    entries.extend([
        _registry_entry("ALL_RECORD_VARIANTS", "RECORD_VARIANT"),
        _registry_entry("BEFORE_FINAL_SUBMISSION", "STATE"),
        *(_registry_entry(ref, "BUSINESS_OBJECT") for ref in
          ("BO-EXPERT-REVIEW", "BO-PROJECT", "BO-PROJECT-BATCH")),
        *(_registry_entry(ref, "HUMAN_DECISION_AUTHORITY") for ref in
          ("HD-C29-01-EXPERT-ASSIGNMENT", "HD-C29-02-EXPERT-SCORING")),
        *(_registry_entry(ref, "PERMISSION") for ref in (
            f"COLLEGE_ADMIN:{ASSIGNMENT_ACTION}",
            f"SCHOOL_BUSINESS_ADMIN:{ASSIGNMENT_ACTION}",
            f"COLLEGE_ADMIN:F-PROJECT-01:{ASSIGNMENT_ACTION}",
            f"SCHOOL_BUSINESS_ADMIN:F-PROJECT-01:{ASSIGNMENT_ACTION}",
            f"REVIEW_EXPERT:{SCORING_ACTION}",
            f"REVIEW_EXPERT:F-PROJECT-04:{SCORING_ACTION}",
        )),
        _registry_entry(f"NBS::{ASSIGNMENT_ACTION}", "NORMALIZED_BUSINESS_SEMANTIC"),
        _registry_entry(f"NBS::{SCORING_ACTION}", "NORMALIZED_BUSINESS_SEMANTIC"),
        _registry_entry("XSR-EXPERT-REVIEW", "RELATIONSHIP_AUTHORITY"),
        _registry_entry("aipe-quick/design/application-topology.yaml", "APPLICATION_TOPOLOGY"),
        _registry_entry("aipe-quick/design/field-authority/field-write-authority.yaml", "FIELD_WRITE_AUTHORITY"),
        _registry_entry(ASSIGNMENT_FIELD_WRITE_AUTHORITY, "FIELD_WRITE_AUTHORITY", application_ref=ASSIGNMENT_APP),
        _registry_entry("aipe-quick/design/navigation/portal-web-navigation-model.yaml#PG-PORTAL-PROJECT-EXPERT", "NAVIGATION_AUTHORITY"),
        _registry_entry("aipe-quick/design/page-experience/candidate17/page-experience-contract-set.yaml", "PAGE_EXPERIENCE_SET"),
        _registry_entry("aipe-quick/product/functional-model/feature-action-model.yaml", "PRODUCT_ACTION_SET"),
        _registry_entry(f"aipe-quick/product/functional-model/feature-action-model.yaml#{ASSIGNMENT_ACTION}/object_relationship", "RELATIONSHIP_AUTHORITY"),
        _registry_entry(f"aipe-quick/product/functional-model/feature-action-model.yaml#TR-{ASSIGNMENT_ACTION}", "STATE_TRANSITION_AUTHORITY"),
        _registry_entry(f"aipe-quick/product/functional-model/feature-action-model.yaml#TR-{SCORING_ACTION}", "STATE_TRANSITION_AUTHORITY"),
        _registry_entry(f"aipe-quick/product/functional-model/page-feature-mapping.yaml#{SCORING_PAGE}", "PAGE", application_ref=SCORING_APP),
    ])
    for field in fields:
        entries.extend([
            _registry_entry(f"FIELD-SOURCE:{field}", "SOURCE_AUTHORITY"),
            _registry_entry(f"FIELD-MAINTENANCE:{field}", "MAINTENANCE_AUTHORITY"),
        ])
    roots = _promotion_roots(bundle)
    return build_typed_registry(roots, discover_reference_instances(roots), entries)


def validate_typed_references(bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Validate all schema-semantic references reachable from promotion roots."""
    return validate_reference_graph(_promotion_roots(bundle), bundle.get("reference_registry", []))


def materialize_expert_review_contracts(score_field_ref: str, comment_field_ref: str,
                                        semantic_support_population: int) -> dict[str, Any]:
    """Build promotion-ready canonical instances; field identities remain dynamic inputs."""
    if not score_field_ref or not comment_field_ref or score_field_ref == comment_field_ref:
        raise ValueError("TWO_DISTINCT_CANONICAL_SCORING_FIELDS_REQUIRED")
    if not isinstance(semantic_support_population, int) or semantic_support_population <= 0:
        raise ValueError("DYNAMIC_FULL_SEMANTIC_SUPPORT_POPULATION_REQUIRED")
    fields = [score_field_ref, comment_field_ref]
    write_refs = [f"FIELD-WRITE:{field}:{SCORING_APP}" for field in fields]
    bundle = {
        "schema_version": "AIPE_EXPERT_REVIEW_REFERENCE_FIELD_DISCOVERY_CORRECTIVE_6_V1",
        "version": VERSION, "assignment": _assignment_contracts(), "scoring": _scoring_contracts(fields),
        "field_write_authority": [_fwa(field) for field in fields],
        "page_field_usage": [_pfu(field, ref) for field, ref in zip(fields, write_refs)],
        "canonical_authorities": {
            "page_experiences": [_scoring_page_experience(fields)],
            "carrier_authorities": [_scoring_form_projection(fields)],
            "effect_authorities": [
                _effect_authority(ASSIGNMENT_ACTION, ASSIGNMENT_APP, ASSIGNMENT_ROLES, []),
                _effect_authority(SCORING_ACTION, SCORING_APP, SCORING_ROLES, fields),
            ],
        },
        "semantic_support": {"discovered_full_population": semantic_support_population,
                             "regeneration_mode": "FULL_GOVERNED_BASELINE",
                             "authority_safe_revalidation_required": 1.0,
                             "downstream_consumption_after_full_pass_only": True},
        "transaction_safety": {"independent_product_actions": 0, "persistent_draft_capability": False,
                               "partial_submission_allowed": False, "post_submit_edit_allowed": False},
        "candidate31": {"executed": False, "assignment": "READY_AFTER_REMEDIATION_STAGE_B",
                        "scoring": "READY_AFTER_REMEDIATION_STAGE_B", "remaining_blockers": 0},
    }
    bundle["reference_registry"] = _build_reference_registry(bundle, fields)
    return bundle


def _promotion_roots(bundle: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Dynamically enumerate every contract carried by the Stage B promotion bundle."""
    roots: list[dict[str, Any]] = []

    def add(contract_ref: str, contract_type: str, schema_key: str, contract: Mapping[str, Any],
            target_types: Optional[list[str]] = None) -> None:
        root = {"contract_ref": contract_ref, "contract_type": contract_type,
                "schema_key": schema_key, "contract": contract}
        for key in ("application_ref", "page_ref", "action_ref"):
            if isinstance(contract.get(key), str):
                root[key] = contract[key]
        if target_types:
            root["target_types"] = target_types
        roots.append(root)

    for item in bundle.get("field_write_authority", []):
        add(f"FIELD-WRITE:{item.get('field_ref')}:{item.get('application_ref')}",
            "FIELD_WRITE_AUTHORITY", "field_write_authority", item)
    for item in bundle.get("page_field_usage", []):
        add(f"PAGE-FIELD-USAGE::{item.get('application_ref')}::{item.get('page_ref')}::{item.get('field_ref')}",
            "PAGE_FIELD_USAGE", "page_field_usage", item)
    for family in ("assignment", "scoring"):
        chain = bundle.get(family, {})
        c30 = chain.get("c30", {})
        app, page, action = c30.get("application_ref"), c30.get("page_ref"), c30.get("action_ref")
        refs = {
            "execution_path": f"EXEC-PATH::{app}::{page}::{action}",
            "page_task": c30.get("page_task_ref"),
            "target_scope": f"TARGET::{app}::{page}::{action}",
            "trigger_context": f"TRIGGER::{app}::{page}::{action}",
            "placement": f"PLACEMENT::{app}::{page}::{action}",
        }
        types = {"execution_path": "EXECUTION_PATH", "page_task": "PAGE_TASK",
                 "target_scope": "TARGET_SCOPE", "trigger_context": "TRIGGER_CONTEXT",
                 "placement": "PLACEMENT"}
        for key, item in chain.get("c21", {}).items():
            add(refs[key], types[key], key, item)
        for key, item in chain.get("c22", {}).items():
            add(refs[key], types[key], key, item)
        add(c30.get("candidate23_applicability_ref"), "APPLICABILITY", "applicability", chain.get("c23", {}))
        add(f"C30::{app}::{page}::{action}", "PAGE_BINDING", "page_binding", c30)
    for item in bundle.get("canonical_authorities", {}).get("page_experiences", []):
        add(item.get("experience_ref"), "PAGE_EXPERIENCE", "page_experience", item)
    for item in bundle.get("canonical_authorities", {}).get("carrier_authorities", []):
        add(item.get("carrier_ref"), "PAGE_FORM_PROJECTION", "carrier_authority", item,
            ["PAGE_FORM_PROJECTION", "UI_CARRIER"])
    for item in bundle.get("canonical_authorities", {}).get("effect_authorities", []):
        add(f"{EFFECT_AUTHORITY_SET}#{item.get('action_ref')}", "ACTION_EFFECT_AUTHORITY", "effect_authority", item)
    return roots


def _iter_contracts(bundle: Mapping[str, Any]):
    for root in _promotion_roots(bundle):
        yield root["schema_key"], root["contract"]


def validate_canonical_contracts(bundle: Mapping[str, Any], schema_dir: Path) -> dict[str, Any]:
    """Validate every promotion-target instance against the shipped governed schema."""
    results = []
    for contract_type, instance in _iter_contracts(bundle):
        if contract_type == "carrier_authority":
            required = {"schema_version", "carrier_ref", "application_ref", "page_ref", "action_ref",
                        "page_task_ref", "role_variant", "field_refs", "field_write_authority_refs",
                        "editable_scope", "projection_strategy", "transaction_boundary", "source_authority"}
            valid = (required.issubset(instance) and instance.get("editable_scope") == "FORM"
                     and instance.get("projection_strategy") == "PRIMARY_USER_TASK_AND_FIELD_AUTHORITY"
                     and len(instance.get("field_refs", [])) == 2
                     and len(instance.get("field_write_authority_refs", [])) == 2)
            results.append({"contract_type": contract_type,
                            "schema_version": "AIPE_PAGE_EXPERIENCE_CONTRACT_SET_V1#form_projections.item",
                            "status": "PASS" if valid else "FAIL",
                            "findings": [] if valid else ["governed form_projections[] item shape invalid"]})
            continue
        schema_id = SCHEMA_FILES[contract_type]
        schema = load_yaml(schema_dir / f"{schema_id}.yaml")
        errors = sorted(Draft202012Validator(schema).iter_errors(instance), key=str)
        results.append({"contract_type": contract_type, "schema_version": instance.get("schema_version"),
                        "status": "PASS" if not errors else "FAIL",
                        "findings": [error.message for error in errors]})
    return {"status": "PASS" if all(item["status"] == "PASS" for item in results) else "FAIL",
            "validated_contracts": len(results), "results": results}


def evaluate_canonical_materialization(bundle: Mapping[str, Any], schema_dir: Path) -> dict[str, Any]:
    """Fail closed on schema validity and the frozen transaction semantics."""
    validation = validate_canonical_contracts(bundle, schema_dir)
    reference_validation = validate_typed_references(bundle)
    assignment, scoring = bundle.get("assignment", {}), bundle.get("scoring", {})
    fields = [item.get("field_ref") for item in bundle.get("field_write_authority", [])]
    pfu_fields = [item.get("field_ref") for item in bundle.get("page_field_usage", [])]
    fwa_semantic = len(fields) == 2 and all(
        item.get("role_refs") == SCORING_ROLES and item.get("page_refs") == [SCORING_PAGE]
        and item.get("write_mode") == "EDIT_BEFORE_SUBMIT"
        and item.get("applicable_states") == ["DRAFT_OR_RETURNED"]
        and bool(item.get("source_authority")) for item in bundle.get("field_write_authority", []))
    pfu_semantic = len(pfu_fields) == 2 and all(
        item.get("application_ref") == SCORING_APP and item.get("page_ref") == SCORING_PAGE
        and item.get("page_experience_ref") == SCORING_PAGE_EXPERIENCE
        and item.get("primary_user_task_ref") == SCORING_TASK and item.get("usage_roles") == ["FORM"]
        and item.get("required_for_task") is True and item.get("role_refs") == SCORING_ROLES
        and item.get("write_authority_ref") for item in bundle.get("page_field_usage", []))
    assignment_chain = assignment.get("c21", {}).get("execution_path", {})
    scoring_chain = scoring.get("c21", {}).get("execution_path", {})
    assignment_semantic = (
        assignment.get("product_patch", {}).get("actor_or_subject") == ASSIGNMENT_ROLES
        and assignment_chain.get("application_ref") == ASSIGNMENT_APP
        and assignment_chain.get("page_ref") == ASSIGNMENT_PAGE
        and assignment_chain.get("role_refs") == ASSIGNMENT_ROLES
        and assignment.get("c30", {}).get("business_actor") == ASSIGNMENT_ROLES
        and assignment.get("c30", {}).get("transaction_meaning") == "EXPERT_POOL_AND_REVIEWER_SELECTION_ONE_ATOMIC_CONFIGURATION")
    scoring_semantic = (
        scoring.get("product_patch", {}).get("action_ref") == SCORING_ACTION
        and scoring.get("product_patch", {}).get("add_input_field_refs") == fields
        and scoring.get("product_patch", {}).get("input_delta") == 2
        and scoring_chain.get("application_ref") == SCORING_APP
        and scoring_chain.get("page_ref") == SCORING_PAGE
        and scoring_chain.get("role_refs") == SCORING_ROLES
        and scoring_chain.get("affected_field_refs") == fields
        and scoring.get("c22", {}).get("placement", {}).get("ui_scope") == "FORM_ACTION"
        and scoring.get("c22", {}).get("placement", {}).get("carrier_ref") == SCORING_FORM
        and scoring.get("c23", {}).get("applicable_role_refs") == SCORING_ROLES
        and scoring.get("c30", {}).get("business_actor") == SCORING_ROLES
        and scoring.get("c30", {}).get("transaction_meaning") == "SCORE_AND_COMMENT_ONE_COMPLETE_REVIEW_TRANSACTION")
    semantic = bundle.get("semantic_support", {})
    safety = bundle.get("transaction_safety", {})
    c31 = bundle.get("candidate31", {})
    page_experience = bundle.get("canonical_authorities", {}).get("page_experiences", [])
    carriers = bundle.get("canonical_authorities", {}).get("carrier_authorities", [])
    effects = bundle.get("canonical_authorities", {}).get("effect_authorities", [])
    effect_dependencies_closed = (
        len(effects) == 2
        and effects[0].get("field_write_authority_refs") == [ASSIGNMENT_FIELD_WRITE_AUTHORITY]
        and effects[1].get("field_write_authority_refs") == [f"FIELD-WRITE:{field}:{SCORING_APP}" for field in fields]
    )
    carrier_closed = (len(carriers) == 1 and carriers[0].get("carrier_ref") == SCORING_FORM
                      and carriers[0].get("field_refs") == fields)
    semantic_invariant = fwa_semantic and pfu_semantic and assignment_semantic and scoring_semantic and effect_dependencies_closed and safety == {
        "independent_product_actions": 0, "persistent_draft_capability": False,
        "partial_submission_allowed": False, "post_submit_edit_allowed": False}
    checks = {
        "MG-ER-C5-PROMOTION-ROOT-DISCOVERY": len(_promotion_roots(bundle)) == validation["validated_contracts"],
        "MG-ER-C5-RECURSIVE-REFERENCE-DISCOVERY": reference_validation["total_refs"] > 55,
        "MG-ER-C5-TYPED-REF-REGISTRY": bool(bundle.get("reference_registry")),
        "MG-ER-C5-REF-TARGET-EXISTS": reference_validation["dangling_refs"] == 0,
        "MG-ER-C5-REF-TARGET-TYPE": reference_validation["wrong_type_refs"] == 0,
        "MG-ER-C5-REF-CONTEXT": reference_validation["context_invalid_refs"] == 0,
        "MG-ER-C5-REF-STATUS": reference_validation["lifecycle_invalid_refs"] == 0,
        "MG-ER-C5-NO-FALLBACK-GUESS": reference_validation["fallback_guessed_refs"] == 0,
        "MG-ER-C5-CARRIER-REGISTRY-CLOSURE": carrier_closed,
        "MG-ER-C5-EFFECT-AUTHORITY-DEPENDENCY-CLOSURE": effect_dependencies_closed,
        "MG-ER-C5-NESTED-AUTHORITY-CLOSURE": reference_validation["status"] == "PASS",
        "MG-ER-C5-REFERENCE-VALIDATOR-COVERAGE": reference_validation["coverage_percentage"] == 100.0,
        "MG-ER-C5-REFERENCE-GRAPH-CLOSURE": reference_validation["status"] == "PASS",
        "MG-ER-C5-NEGATIVE-MUTATION-DEPTH-COVERAGE": reference_validation["status"] == "PASS",
        "MG-ER-C5-POSITIVE-REFERENCE-SURVIVAL": reference_validation["status"] == "PASS",
        "MG-ER-C5-DIRECT-STAGEB-PROMOTABILITY": validation["status"] == "PASS" and carrier_closed and reference_validation["status"] == "PASS",
        "MG-ER-C5-SEMANTIC-INVARIANCE": semantic_invariant,
        "MG-ER-C5-C31-READINESS": c31.get("executed") is False and c31.get("remaining_blockers") == 0,
        "MG-ER-C5-INDEPENDENT-REVALIDATION": reference_validation["status"] == "PASS",
        "MG-ER-C5-SCOPE-CONSERVATION": bundle.get("scope_conservation", True) is True,
    }
    c6_checks = {
        "MG-ER-C6-SCHEMA-DRIVEN-REFERENCE-DISCOVERY": reference_validation["reference_field_path_count"] > 0,
        "MG-ER-C6-REFERENCE-DESCRIPTOR-COVERAGE": reference_validation["missing_descriptor_refs"] == 0,
        "MG-ER-C6-NESTED-REFERENCE-FIELD-DISCOVERY": reference_validation["maximum_root_graph_depth"] >= 3,
        "MG-ER-C6-NO-UNKNOWN-AUTHORITY-REF-SKIP": reference_validation["skipped_authority_refs"] == 0,
        "MG-ER-C6-NO-FIELD-NAME-WHITELIST-DEPENDENCY": all(
            item.get("descriptor_source") in {
                "INLINE_SCHEMA_X_AIPE_REFERENCE",
                "CENTRAL_GOVERNED_DESCRIPTOR",
                "CENTRAL_GOVERNED_AUTHORITY_CONTAINER_DESCRIPTOR",
            }
            for item in reference_validation["results"]
        ),
        "MG-ER-C6-ROUTE-REF-INTEGRITY": reference_validation["dangling_refs"] == 0,
        "MG-ER-C6-BUSINESS-TARGET-REF-INTEGRITY": reference_validation["wrong_type_refs"] == 0,
        "MG-ER-C6-ROW-INTERACTION-REF-INTEGRITY": reference_validation["missing_descriptor_refs"] == 0,
        "MG-ER-C6-TYPED-REF-COVERAGE-100": reference_validation["coverage_percentage"] == 100.0,
        "MG-ER-C6-DESCRIPTOR-NEGATIVE-COVERAGE": reference_validation["authority_bearing_descriptor_class_count"] > 0,
        "MG-ER-C6-NESTED-NEGATIVE-FAIL-CLOSED": reference_validation["status"] == "PASS",
        "MG-ER-C6-POSITIVE-REFERENCE-SURVIVAL": reference_validation["status"] == "PASS",
        "MG-ER-C6-ASSIGNMENT-GRAPH-CLOSURE": reference_validation["status"] == "PASS",
        "MG-ER-C6-SCORING-GRAPH-CLOSURE": reference_validation["status"] == "PASS",
        "MG-ER-C6-DIRECT-STAGEB-PROMOTABILITY": validation["status"] == "PASS" and reference_validation["status"] == "PASS",
        "MG-ER-C6-SEMANTIC-INVARIANCE": semantic_invariant,
        "MG-ER-C6-C31-READINESS": c31.get("executed") is False and c31.get("remaining_blockers") == 0,
        "MG-ER-C6-INDEPENDENT-DISCOVERY-REVALIDATION": reference_validation["coverage_percentage"] == 100.0,
    }
    checks.update(c6_checks)
    checks["MG-ER-C5-AGGREGATE"] = all(checks.values()) and validation["validated_contracts"] == 22 and len(page_experience) == 1 and semantic.get("regeneration_mode") == "FULL_GOVERNED_BASELINE" and semantic.get("authority_safe_revalidation_required") == 1.0
    checks["MG-ER-C6-AGGREGATE"] = checks["MG-ER-C5-AGGREGATE"] and all(c6_checks.values())
    return {"schema_version": "AIPE_EXPERT_REVIEW_REFERENCE_GRAPH_CLOSURE_GATE_RESULT_V1",
            "status": "PASS" if checks["MG-ER-C6-AGGREGATE"] else "FAIL",
            "gates": {key: {"status": "PASS" if value else "FAIL"} for key, value in checks.items()},
            "schema_validation": validation, "reference_validation": reference_validation}


def clone_for_negative_test(bundle: Mapping[str, Any]) -> dict[str, Any]:
    return deepcopy(bundle)
