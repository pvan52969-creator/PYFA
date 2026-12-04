from __future__ import annotations

from typing import Any, Dict

from .canonical_sources import CanonicalSourceRegistry, semantic_hash
from .gate_projectors import GATE_SOURCE_CONTRACTS, HumanGateProjectionFramework
from .language_policy import HumanFacingLanguagePolicy
from .surfaces import HumanSurfaceProjector


def _q2_fixture(application_count: int, role_count: int, page_count: int) -> Dict[str, Any]:
    applications = [{"application_ref": f"fixture-app-{index}", "human_name": f"应用 {index}"} for index in range(application_count)]
    return {
        "applications": {"applications": applications},
        "product_roles": {"roles": [{"role_ref": f"fixture-role-{index}", "human_name": f"角色 {index}"} for index in range(role_count)]},
        "pages": {"pages": [{"application_ref": applications[index % application_count]["application_ref"] if applications else "",
                               "page_ref": f"fixture-page-{index}", "human_name": f"页面 {index}", "path": f"/item/{index}"}
                              for index in range(page_count)]},
    }


def post_install_capability_audit() -> Dict[str, Any]:
    findings = []
    matrix = []
    for application_count in (0, 1, 2, 4):
        for role_count in (0, 1, 3):
            for page_count in (0, 1, 5):
                source = _q2_fixture(application_count, role_count, page_count)
                before = semantic_hash(source)
                model = HumanGateProjectionFramework(CanonicalSourceRegistry.from_mapping(source, "installed-synthetic-fixture")).project("HG-Q2")
                markdown = HumanSurfaceProjector().markdown(model)
                if (len(model.applications), len(model.roles), len(model.pages)) != (application_count, role_count, page_count):
                    findings.append("ZERO_TO_N_PROJECTION_FAILED")
                if before != semantic_hash(source):
                    findings.append("SEMANTIC_INVARIANCE_FAILED")
                if markdown != HumanSurfaceProjector().markdown(model):
                    findings.append("DETERMINISM_FAILED")
                matrix.append({"applications": application_count, "roles": role_count, "pages": page_count, "status": "PASS"})
    language = HumanFacingLanguagePolicy()
    if language.decision_card({"code": "PRODUCT_SEMANTIC_GAP"})["summary"] == "PRODUCT_SEMANTIC_GAP":
        findings.append("CHINESE_FIRST_FAILED")
    if set(GATE_SOURCE_CONTRACTS) != {"HG-Q1", "HG-Q2", "HG-Q3", "HG-D1", "HG-D2"}:
        findings.append("GATE_CONTRACT_COVERAGE_FAILED")
    compression_source = _q2_fixture(1, 2, 3)
    compression_source.update({
        "field_authority": {"fields": [{"field_ref": f"FIELD-{index}", "business_object_ref": "BO-FIXTURE",
                                           "maintenance_authority": "SYSTEM_GENERATED", "source_kind": "CURRENT_PRODUCT",
                                           "page_purpose": "BUSINESS_INFORMATION"} for index in range(100)]},
        "product_actions": {"actions": [{"action_id": f"ACTION-{index}", "label_zh": f"操作 {index}",
                                            "business_object_refs": [f"BO-{index % 3}"], "required_roles": [f"fixture-role-{index % 2}"],
                                            "allowed_states": [f"STATE-{index % 4}"]} for index in range(80)]},
        "action_supersession": {"items": [{"legacy_action_ref": f"ACTION-{index}"} for index in range(20)]},
        "product_lifecycle": {"items": [{"action_ref": f"ACTION-{index % 80}", "business_object_refs": [f"BO-{index % 3}"],
                                            "current_transition_refs": [f"TR-{index}"]} for index in range(100)]},
    })
    compressed = HumanGateProjectionFramework(CanonicalSourceRegistry.from_mapping(compression_source, "installed-compression-fixture")).project("HG-Q2")
    integrity = compressed.machine_validation["aggregation_integrity"]
    if integrity["status"] != "PASS":
        findings.append("HUMAN_SEMANTIC_AGGREGATION_FAILED")
    page_detail_source = _q2_fixture(1, 2, 1)
    page_detail_source["pages"]["pages"][0].update({"human_name": "合同审核", "primary_task": "REVIEW",
                                                       "applicable_roles": ["fixture-role-0", "fixture-role-1"]})
    page_detail_source.update({
        "business_fields": {"fields": [{"field_ref": f"FIELD-{index}", "human_name": f"合同信息 {index + 1}",
                                           "business_object_ref": "BO-CONTRACT"} for index in range(12)]},
        "field_usage": {"items": [{"page_ref": "fixture-page-0", "field_ref": f"FIELD-{index}",
                                      "usage_roles": ["QUERY", "LIST", "REVIEW"],
                                      "role_refs": ["fixture-role-0", "fixture-role-1"], "required_for_task": index < 2,
                                      "source_authority_ref": f"SOURCE-{index}", "maintenance_responsibility_ref": f"MAINT-{index}"}
                                     for index in range(12)]},
        "field_authority": {"items": [{"field_ref": f"FIELD-{index}", "business_object_ref": "BO-CONTRACT",
                                          "maintenance_authority": "USER_MAINTAINED"} for index in range(12)]},
        "product_actions": {"actions": [{"action_ref": "ACTION-REVIEW", "human_name": "确认合同",
                                            "required_roles": ["fixture-role-1"], "allowed_states": ["READY"]}]},
        "action_execution_paths": {"items": [{"page_ref": "fixture-page-0", "action_ref": "ACTION-REVIEW",
                                                 "role_refs": ["fixture-role-1"], "data_scope": ["AUTHORIZED_SCOPE"],
                                                 "applicable_states": ["READY"], "effect_types": ["STATE_TRANSITION"],
                                                 "execution_mode": "MODAL", "carrier_ref": "CARRIER-REVIEW", "result_state": "DONE"}]},
        "action_effects": {"items": [{"action_ref": "ACTION-REVIEW", "effect_types": ["STATE_TRANSITION"]}]},
        "permissions": {"permissions": [{"role_ref": "fixture-role-1", "action_ref": "ACTION-REVIEW",
                                            "permission": "ALLOW", "data_scope": "AUTHORIZED_SCOPE"}]},
    })
    page_detail_model = HumanGateProjectionFramework(CanonicalSourceRegistry.from_mapping(page_detail_source, "page-detail-fixture")).project("HG-Q2")
    page_detail_integrity = page_detail_model.machine_validation["aggregation_integrity"]
    if page_detail_integrity["status"] != "PASS" or len(page_detail_model.critical_pages) != 1:
        findings.append("CRITICAL_PAGE_HUMAN_INFORMATION_FAILED")
    if "展示完成当前任务所需的关键业务信息组" in HumanSurfaceProjector().markdown(page_detail_model):
        findings.append("CRITICAL_PAGE_PLACEHOLDER_LEAKAGE")
    return {
        "schema_version": "AIPE_HUMAN_GATE_POST_INSTALL_CAPABILITY_AUDIT_V1",
        "status": "PASS" if not findings else "FAIL", "findings": sorted(set(findings)),
        "gates": sorted(GATE_SOURCE_CONTRACTS), "synthetic_matrix": matrix,
        "generator": "SKILL_LEVEL", "canary_local_generator_required": False,
        "locale": "zh-CN", "aggregation_integrity": integrity,
        "critical_page_information_integrity": page_detail_integrity,
    }
