"""R4 holistic Critic orchestration with a strict no-mutation boundary."""

from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

from aipe_vnext_m2.product.contracts import validate_candidate_artifact

from .context import build_critic_context
from .contracts import CriticContractError, canonical_hash, create_critic_run, create_finding, create_finding_set
from .host import CriticHostPort


class HolisticProductCriticRunner:
    def __init__(self, host: CriticHostPort, *, critic_contract_hash: str) -> None:
        self.host = host
        self.critic_contract_hash = critic_contract_hash

    def run(
        self,
        *,
        critic_run_id: str,
        candidate_value: Mapping[str, Any],
        goal: Mapping[str, Any],
        scope: Sequence[Any],
        accepted_decisions: Sequence[Mapping[str, Any]],
        authority_snapshot_ref: Mapping[str, Any],
        lineage_summary: Sequence[Mapping[str, Any]],
        capability_context: Mapping[str, Any],
    ) -> dict[str, Any]:
        source_before = canonical_hash(candidate_value)
        candidate = validate_candidate_artifact(copy.deepcopy(dict(candidate_value)))
        candidate_before = canonical_hash(candidate)
        context = build_critic_context(
            candidate_value=candidate, goal=goal, scope=scope,
            accepted_decisions=accepted_decisions, authority_snapshot_ref=authority_snapshot_ref,
            lineage_summary=lineage_summary, capability_context=capability_context,
        )
        request = {
            "schema_version": "AIPE_M2_PRODUCT_CRITIC_HOST_REQUEST_V1",
            "critic_run_id": critic_run_id,
            "candidate_ref": {
                "candidate_id": candidate["candidate_id"],
                "candidate_version": candidate["candidate_version"],
                "candidate_hash": candidate["candidate_hash"],
            },
            "critic_contract_hash": self.critic_contract_hash,
            "context": context,
            "instruction": {
                "mode": "HOLISTIC_PRODUCT_REVIEW",
                "whole_product_first": True,
                "output": "OPEN_NON_AUTHORITATIVE_REVIEW_FINDINGS_ONLY",
                "no_candidate_mutation": True,
                "no_decision_creation": True,
                "no_commit_authorization": True,
                "no_numeric_quality_score": True,
            },
        }
        response = self.host.review(request)
        evidence_catalog = context["evidence_catalog"]
        findings = []
        dedupe_keys = set()
        for index, proposed in enumerate(response.get("findings", []), 1):
            raw = copy.deepcopy(dict(proposed))
            raw.setdefault("finding_id", f"FINDING::{critic_run_id}::{index:03d}")
            finding = create_finding(raw, critic_run_id=critic_run_id, candidate=candidate, evidence_catalog=evidence_catalog)
            key = (finding["category"], tuple(sorted(finding["scope_refs"])), finding["problem_statement"].strip().casefold())
            if key in dedupe_keys:
                continue
            dedupe_keys.add(key)
            findings.append(finding)
        decision_set_hash = canonical_hash(list(accepted_decisions))
        finding_set = create_finding_set(
            critic_run_id=critic_run_id, candidate=candidate,
            goal_refs=("GOAL::ACCEPTED_R3", "INTENT::ACCEPTED_R3"),
            decision_set_hash=decision_set_hash, authority_snapshot_ref=authority_snapshot_ref,
            findings=findings, overall_review_summary=str(response["overall_review_summary"]),
        )
        candidate_after = canonical_hash(validate_candidate_artifact(copy.deepcopy(dict(candidate_value))))
        source_after = canonical_hash(candidate_value)
        if candidate_before != candidate_after or source_before != source_after:
            raise CriticContractError("CRITIC_MUTATED_CANDIDATE")
        critic_run = create_critic_run({
            "critic_run_id": critic_run_id,
            "candidate_id": candidate["candidate_id"],
            "candidate_version": candidate["candidate_version"],
            "candidate_hash": candidate["candidate_hash"],
            "goal_refs": ["GOAL::ACCEPTED_R3", "INTENT::ACCEPTED_R3"],
            "decision_set_hash": decision_set_hash,
            "authority_snapshot_ref": copy.deepcopy(dict(authority_snapshot_ref)),
            "critic_contract_hash": self.critic_contract_hash,
            "input_package_hash": context["context_hash"],
            "provider_identity": self.host.provider_identity,
            "model_identity": self.host.model_identity,
            "host_adapter_identity": self.host.adapter_identity,
            "host_adapter_version": self.host.adapter_version,
            "candidate_unchanged": True,
            "status": "PASS",
        }, finding_set)
        return {
            "status": "PASS",
            "request": request,
            "response": copy.deepcopy(dict(response)),
            "critic_run": critic_run,
            "finding_set": finding_set,
            "candidate_unchanged": True,
        }
