from __future__ import annotations

import copy
from typing import Any, Mapping

from aipe_vnext_m2.governance import (
    create_authority_snapshot,
    create_trusted_test_repository_binding,
)
from aipe_vnext_m2.synthesis import ContextAssembler, ContextItem


def global_items():
    values = (
        ("G", "GOAL", "GOAL::TEST", "PRODUCT_GOAL_INTENT"),
        ("I", "ACCEPTED_INTENT", "INTENT::TEST", "PRODUCT_GOAL_INTENT"),
        ("D", "ACCEPTED_DECISIONS", "DECISION::TEST", "ACCEPTED_DECISION"),
        ("C", "CANDIDATE_SUMMARY", "CANDIDATE::TEST", "PRODUCT_CONTEXT"),
        ("P", "PRODUCT_CAPABILITY_ENVELOPE", "CAP::PRODUCT", "CAPABILITY"),
        ("H", "HARD_CONSTRAINT_SUMMARY", "AUTH::TEST", "HARD_AUTHORITY"),
        ("A", "APPLICATION_ROLE_SUMMARY", "APP::TEST", "PRODUCT_CONTEXT"),
        ("S", "DESIGN_SYSTEM_REF", "DESIGN::TEST", "DESIGN_GUIDANCE"),
    )
    return tuple(ContextItem(item_id, source_type, ref, authority, "test inclusion", {"summary": item_id})
                 for item_id, source_type, ref, authority in values)


def assembler():
    return ContextAssembler(global_items())


def trusted_binding(repository, test_runtime_id="R3_INTEGRATION_TEST"):
    return create_trusted_test_repository_binding(
        repository, test_runtime_id=test_runtime_id
    )


def candidate_content():
    return {
        "intent": {"summary": "accepted test intent"}, "scope": {"included": ["SHADOW"]},
        "roles": [], "business_objects": [], "capabilities": [], "journeys": [], "workflows": [],
        "lifecycles": [], "permissions": [], "data_scopes": [], "applications": [], "navigation": [],
        "pages": [], "page_responsibilities": [], "actions": [], "fields": [], "exceptions": [],
        "solution_choices": [],
        "decisions": [{"ref_id": "DECISION::ACCEPTED", "ref_type": "ACCEPTED_DECISION"}],
        "assumptions": [], "prototype_refs": [], "finding_refs": [],
        "traceability_refs": [{"ref_id": "SOURCE::ACTIVE", "ref_type": "SOURCE"}],
        "product_capability_refs": [{"ref_id": "CAP::PRODUCT", "ref_type": "PRODUCT_CAPABILITY_STATE"}],
        "execution_capability_refs": [],
    }


def responses(*, bad_first=False, requires_decision=False):
    skeleton_additions = [
        change("applications", "application_id", "APP::PORTAL", "服务门户"),
        change("roles", "role_id", "ROLE::LEARNER", "学习者"),
        change("business_objects", "business_object_id", "OBJECT::REQUEST", "业务申请"),
        change("capabilities", "capability_id", "CAPABILITY::UNKNOWN" if bad_first else "CAPABILITY::CORE", "核心办理能力"),
        change("journeys", "journey_id", "JOURNEY::APPLY", "申请到结果"),
        change("workflows", "workflow_id", "WORKFLOW::APPLY", "申请处理流程"),
        change("pages", "page_id", "PAGE::WORKBENCH", "业务工作台", purpose="完成当前角色的核心任务"),
        change("page_responsibilities", "page_responsibility_id", "RESPONSIBILITY::WORKBENCH", "工作台职责", responsibility_summary="按旅程组织待办与进度"),
        change("navigation", "navigation_id", "NAV::PRIMARY", "主导航", composition="home-driven"),
    ]
    stage_a = {
        "task_id": "TASK_1_WHOLE_PRODUCT_SKELETON", "task_type": "WHOLE_PRODUCT_SKELETON",
        "additions": skeleton_additions, "modifications": [], "removals": [],
        "rationale_summary": "从目标、角色任务与业务旅程形成整体骨架。",
        "synthesis_summary": "单一产品由门户角色围绕申请旅程完成核心业务。",
        "repairable": bad_first,
    }
    stage_b = {
        "task_id": "TASK_2_DIRECTION_SLICE_ELABORATION", "task_type": "DIRECTION_SLICE_ELABORATION",
        "additions": [
            change("actions", "action_id", "ACTION::SUBMIT", "提交申请", placement="toolbar"),
            change("fields", "field_id", "FIELD::SUMMARY", "申请摘要", usage="summary"),
            change("solution_choices", "solution_choice_id", "SOLUTION::DRAWER", "抽屉承载补充信息", carrier="drawer"),
        ], "modifications": [], "removals": [],
        "rationale_summary": "只选择完成工作台任务所需的动作和字段。",
        "synthesis_summary": "工作台突出提交与进度，不投影全部 allowed action 或 available field。",
        "requires_decision": ([{"code": "MATERIAL_DECISION_REQUIRED", "scope": "WHOLE_PRODUCT"}]
                              if requires_decision else []),
    }
    result = {"WHOLE_PRODUCT_SKELETON": [stage_a], "DIRECTION_SLICE_ELABORATION": [stage_b]}
    if bad_first:
        repaired = copy.deepcopy(stage_a)
        repaired["additions"][3]["entity"]["capability_id"] = "CAPABILITY::CORE"
        repaired["repairable"] = False
        result["WHOLE_PRODUCT_SKELETON"].append(repaired)
    return result


def change(collection, id_field, entity_id, label, **values):
    entity = {id_field: entity_id, "human_label": label, "aliases": [], "source_refs": []}
    entity.update(values)
    return {"collection": collection, "entity": entity}


def snapshot_factory(base: Mapping[str, Any], info: Mapping[str, Any]):
    execution_id = str(info.get("shadow_execution_id", "SHADOW::R3::UNIT"))
    snapshot_id = f"SNAPSHOT::{execution_id}::RUN"
    facts = [
        fact("FACT::SOURCE", "SOURCE", "SOURCE::ACTIVE", entity_type="SOURCE"),
        fact("FACT::DECISION", "DECISION", "DECISION::ACCEPTED", decision_status="ACCEPTED"),
        fact("FACT::PRODUCT", "CAPABILITY", "CAP::PRODUCT", capability_status="ESTABLISHED"),
        fact("FACT::CORE", "CAPABILITY", "CAPABILITY::CORE", capability_status="ESTABLISHED"),
    ]
    delta_ids = tuple(info.get("delta_ids", ())) or ((info["delta_id"],) if info.get("delta_id") else ())
    for index, delta_id in enumerate(delta_ids, 1):
        target = "INTENT_ACCEPTED" if delta_id == "R3::ACCEPTED_INPUT_BINDING" else "DIRECTION_ACCEPTED"
        facts.append(fact(
            f"FACT::MATURITY::{index}", "CANDIDATE_STATE", str(delta_id),
            allowed_maturities=[target],
        ))
    if info.get("shadow_execution_id"):
        facts.extend((
            fact("FACT::RUN::EXECUTION", "SOURCE", str(execution_id), entity_type="SHADOW_EXECUTION"),
            fact("FACT::RUN::FREEZE", "SOURCE", f"RUN_AUTHORITY_FREEZE::{execution_id}", entity_type="RUN_AUTHORITY_FREEZE"),
            fact("FACT::RUN::SNAPSHOT", "SOURCE", snapshot_id, entity_type="AUTHORITY_SNAPSHOT"),
            fact("FACT::RUN::POLICY", "SOURCE", "AIPE_M2_R2_MACHINE_GUARDRAIL", entity_type="GUARDRAIL_POLICY"),
        ))
    payload = {
        "snapshot_id": snapshot_id, "snapshot_version": "1",
        "candidate_id": base["candidate_id"], "candidate_version": base["candidate_version"],
        "facts": facts,
    }
    if info.get("shadow_execution_id"):
        payload["shadow_execution_id"] = execution_id
    return create_authority_snapshot(payload)


def fact(fact_id, responsibility, subject_ref, **values):
    result = {"fact_id": fact_id, "responsibility": responsibility, "subject_ref": subject_ref,
              "authority_ref": f"AUTH::{fact_id}", "status": "ACTIVE", "effect": "ALLOW"}
    result.update(values)
    return result
