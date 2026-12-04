"""R5 Agent-led projection orchestration with deterministic validation."""

from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

from .context import build_projection_context
from .contracts import ProjectionContractError, canonical_hash, create_attention_item, create_projection
from .host import HumanReviewProjectionHostPort, build_host_result_schema, preflight_host_schema
from .renderer import render_human_review


class HumanReviewProjectionRunner:
    def __init__(self, host: HumanReviewProjectionHostPort, *, projection_contract_hash: str) -> None:
        self.host = host
        self.projection_contract_hash = projection_contract_hash

    def run(
        self, *, projection_run_id: str, projection_id: str, candidate_value: Mapping[str, Any],
        goal: Mapping[str, Any], scope: Sequence[Any], accepted_decisions: Sequence[Mapping[str, Any]],
        finding_set: Mapping[str, Any], authority_snapshot_ref: Mapping[str, Any],
        important_assumptions: Sequence[Mapping[str, Any]] = (), capability_context: Mapping[str, Any] | None = None,
        source_paths: Sequence[str] = (),
    ) -> dict[str, Any]:
        candidate_before = canonical_hash(candidate_value)
        finding_before = canonical_hash(finding_set)
        decisions_before = canonical_hash(accepted_decisions)
        authority_before = canonical_hash(authority_snapshot_ref)
        context = build_projection_context(
            candidate_value=candidate_value, goal=goal, scope=scope,
            accepted_decisions=accepted_decisions, finding_set=finding_set,
            authority_snapshot_ref=authority_snapshot_ref, important_assumptions=important_assumptions,
            capability_context=capability_context, source_paths=source_paths,
        )
        schema = build_host_result_schema(
            sorted(context["source_catalog"]),
            sorted(context["projection_support_index"]["atoms"]),
        )
        schema_preflight = preflight_host_schema(schema)
        request = {
            "schema_version": "AIPE_M2_HUMAN_REVIEW_PROJECTION_HOST_REQUEST_V1",
            "projection_run_id": projection_run_id,
            "projection_contract_hash": self.projection_contract_hash,
            "host_schema_hash": schema_preflight["schema_hash"],
            "context": context,
            "instruction": {
                "mode": "QUICK_HUMAN_REVIEW_PROJECTION", "language": "zh-CN",
                "human_is_decision_maker_not_router": True, "attention_over_fact_coverage": True,
                "no_candidate_mutation": True, "no_accepted_decision_creation": True,
                "critical_recall_required": True, "unsupported_claims_forbidden": True,
            },
        }
        response = self.host.project(request)
        candidate_ref = context["candidate_ref"]
        attention_items = [
            create_attention_item(
                item, source_catalog=context["source_catalog"],
                support_index=context["projection_support_index"],
                candidate_ref=candidate_ref, sequence=index,
            )
            for index, item in enumerate(response.get("attention_items", []), 1)
        ]
        projection = create_projection(
            {"projection_id": projection_id, "executive_summary": response["executive_summary"], "sections": response["sections"]},
            source_catalog=context["source_catalog"], support_index=context["projection_support_index"],
            candidate_ref=candidate_ref,
            attention_items=attention_items, expected_recall=context["expected_recall"],
        )
        if (
            candidate_before != canonical_hash(candidate_value)
            or finding_before != canonical_hash(finding_set)
            or decisions_before != canonical_hash(accepted_decisions)
            or authority_before != canonical_hash(authority_snapshot_ref)
        ):
            raise ProjectionContractError("R5_MUTATED_ACCEPTED_INPUT")
        action_total = sum(1 for source in context["source_catalog"].values() if source.get("collection") == "actions")
        field_total = sum(1 for source in context["source_catalog"].values() if source.get("collection") == "fields")
        visible_refs = {ref for anchor in projection["trace_anchors"] for ref in anchor["source_refs"]}
        action_visible = sum(1 for ref in visible_refs if context["source_catalog"][ref].get("collection") == "actions")
        field_visible = sum(1 for ref in visible_refs if context["source_catalog"][ref].get("collection") == "fields")
        metrics = {
            "machine_source_element_count": len(context["source_catalog"]),
            "human_attention_item_count": len(attention_items),
            "candidate_action_total": action_total, "candidate_action_refs_in_review": action_visible,
            "candidate_field_total": field_total, "candidate_field_refs_in_review": field_visible,
            "interpretation": "DESCRIPTIVE_ONLY_NOT_PRODUCT_QUALITY_SCORE",
        }
        return {
            "status": "PASS", "request": request, "response": copy.deepcopy(dict(response)),
            "projection": projection, "attention_items": attention_items,
            "human_review_markdown": render_human_review(projection, attention_items),
            "schema_preflight": schema_preflight, "attention_compression": metrics,
            "claim_support_validation": {
                "status": "PASS",
                "unsupported_product_claim_count": 0,
                "attention_factual_premise_failures": 0,
                "support_index_hash": context["projection_support_index"]["support_index_hash"],
            },
            "accepted_inputs_unchanged": True,
        }
