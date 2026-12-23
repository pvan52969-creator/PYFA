from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from aipe_vnext_m2.completion import execution_binding
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.normal import build_agent_assistance_proposal
from aipe_vnext_m2.product import CandidateRepository
from tests.m2.product_fixtures import candidate_content


DECISIONS = [{"decision_item_id": "HDI-1", "decision_semantic_hash": "1" * 64}]


def repository(root: Path) -> tuple[CandidateRepository, dict[str, Any]]:
    repo = CandidateRepository(root, PathWritePolicy.create([root], [root.parent / "protected"]))
    candidate = repo.create(
        "NORMAL_CANDIDATE",
        {"fixture": True, "authorship": "HUMAN", "convergence_mode": "NORMAL"},
        candidate_content(),
    )
    from tests.m2.authority_lifecycle_fixtures import register
    register(repo, candidate)
    return repo, candidate


def binding(candidate: Mapping[str, Any], suffix: str = "CURRENT") -> dict[str, Any]:
    return execution_binding(
        binding_id=f"R9_NORMAL_ACTIVE_EXECUTION::{suffix}",
        candidate=candidate,
        decisions=DECISIONS,
        repository_identity="SHADOW_REPOSITORY::R9_NORMAL",
        lineage_identity=f"{candidate['candidate_id']}@{candidate['candidate_version']}",
    )


def proposal(candidate: Mapping[str, Any], proposal_id: str = "R9_AGENT_PROPOSAL") -> dict[str, Any]:
    return build_agent_assistance_proposal(
        candidate,
        proposal_id=proposal_id,
        suggested_changes=[
            {
                "operation": "additions",
                "collection": "pages",
                "entity": {
                    "page_id": "APPLICATION_WORKSPACE",
                    "human_label": "申请工作台",
                    "aliases": [],
                    "source_refs": [],
                },
            },
            {
                "operation": "additions",
                "collection": "workflows",
                "entity": {
                    "workflow_id": "APPLICATION_REVIEW",
                    "human_label": "申请与评审主流程",
                    "aliases": [],
                    "source_refs": [],
                },
            },
            {
                "operation": "additions",
                "collection": "solution_choices",
                "entity": {
                    "solution_choice_id": "OPTIONAL_VISUAL_STYLE",
                    "human_label": "可选视觉建议",
                    "aliases": [],
                    "source_refs": [],
                },
            },
        ],
        questions=["退回后是否允许再次提交？"],
        alternatives=["集中工作台", "按任务分区"],
        omission_analysis=["尚缺退回异常处理"],
        rationale="在不替换 Human 意图的前提下提出结构化补全建议。",
    )


def delta_kwargs(delta_id: str, *, completion: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {
        "delta_id": delta_id,
        "decision_dependencies": [{"ref_id": "HDI-1", "ref_type": "ACCEPTED_DECISION"}],
        "assumption_dependencies": [{"ref_id": "ASM-1", "ref_type": "WORKING_ASSUMPTION"}],
        "capability_dependencies": [
            {"ref_id": "CAP-P-1", "ref_type": "PRODUCT_CAPABILITY_STATE"},
            {"ref_id": "CAP-E-1", "ref_type": "EXECUTION_CAPABILITY_STATE"},
        ],
        "authority_refs": [{"ref_id": "SRC-1", "ref_type": "SOURCE"}],
        "affected_entities": ["PRODUCT::HUMAN_OWNED_DRAFT"],
        "rationale": "Human 选择并拥有这一批 Product 语义；Agent 仅保留协助 provenance。",
        "trace_refs": [{"ref_id": "TRACE::R9::NORMAL", "ref_type": "TRACE"}],
    }
    if completion:
        result["maturity_transition"] = {
            "from": "DIRECTION_ACCEPTED",
            "to": "FULL_PRODUCT_CANDIDATE",
            "authorization": "SHADOW_TEST_ONLY",
        }
    return result


def tamper(value: Mapping[str, Any], **updates: Any) -> dict[str, Any]:
    changed = deepcopy(dict(value))
    changed.update(updates)
    return changed
