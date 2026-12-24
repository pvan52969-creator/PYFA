"""HG-Q3 profile over the shared Gate Review Packet contract."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from aipe_vnext_m2.gates.contracts import PACKET_SCHEMA, bind_packet, canonical_hash
from aipe_vnext_m2.product.contracts import validate_candidate_artifact

from .contracts import candidate_ref, decision_bindings, validate_execution_binding


class Q3ReviewPacketBuilder:
    @staticmethod
    def build(
        candidate_value: Mapping[str, Any], *,
        accepted_decisions: Sequence[Mapping[str, Any]],
        completion_receipt: Mapping[str, Any],
        active_execution_binding: Mapping[str, Any],
        human_projection: Mapping[str, Any],
        reconciliation: Mapping[str, Any],
        unresolved_items: Sequence[Mapping[str, Any]] = (),
        r2_status: str = "PASS",
        mode: str = "SYNTHETIC_SHADOW",
        packet_id: str = "SHADOW_HG_Q3_REVIEW_PACKET",
    ) -> dict[str, Any]:
        candidate = validate_candidate_artifact(candidate_value)
        bindings = decision_bindings(accepted_decisions)
        reasons: list[str] = []
        if mode == "PRODUCTION":
            from aipe_vnext_m2.product.projection import q3_projection, reconciliation as assessed_reconciliation
            if dict(human_projection) != q3_projection(candidate):
                reasons.append("UNASSESSED_Q3_FACTUAL_PROJECTION")
            if dict(reconciliation) != assessed_reconciliation(candidate) or unresolved_items:
                reasons.append("UNASSESSED_Q3_AUXILIARY_PROJECTION")

        if candidate["maturity"] != "FULL_PRODUCT_CANDIDATE":
            reasons.append("Q3_REQUIRES_FULL_PRODUCT_CANDIDATE")
        try:
            binding = validate_execution_binding(active_execution_binding, candidate, accepted_decisions)
        except ValueError as exc:
            binding = dict(active_execution_binding)
            reasons.append(str(exc))
        if completion_receipt.get("completed_candidate_ref") != candidate_ref(candidate):
            reasons.append("COMPLETION_EVIDENCE_STALE")
        if completion_receipt.get("completion_authorized") is not True:
            reasons.append("COMPLETION_AUTHORIZATION_INVALID")
        if r2_status in {"BLOCK", "CONFLICT", "REQUIRES_DECISION"}:
            reasons.append(f"MATERIAL_R2_{r2_status}")
        conflicts = [
            item for item in reconciliation.get("entries", ())
            if item.get("category") == "SEMANTIC_CONFLICT"
            and item.get("semantic_impact") == "MATERIAL"
        ]
        if conflicts:
            reasons.append("MATERIAL_SEMANTIC_CONFLICT")
        blocking_decisions = [
            item for item in unresolved_items
            if item.get("classification") == "REQUIRES_DECISION"
            and item.get("materiality") == "MATERIAL"
            and item.get("blocks_complete_product_acceptance", True)
        ]
        if blocking_decisions:
            reasons.append("UNRESOLVED_MATERIAL_REQUIRES_DECISION")
        if not human_projection.get("product_goal") or not human_projection.get("major_areas"):
            reasons.append("Q3_HUMAN_REVIEW_EVIDENCE_INCOMPLETE")

        packet = {
            "schema_version": PACKET_SCHEMA,
            "packet_id": packet_id,
            "gate_id": "HG-Q3",
            "review_purpose": "PRODUCT_UI_DEFINITION_ACCEPTANCE" if mode == "PRODUCTION" else "COMPLETE_PRODUCT_ACCEPTANCE",
            "mode": mode,
            "lifecycle": "DRAFT",
            "activation_state": "NOT_ACTIVE",
            "real_human_acceptance": False,
            "authority_class": "DERIVED_NON_AUTHORITATIVE_VIEW",
            "candidate_ref": candidate_ref(candidate),
            "candidate_maturity": candidate["maturity"],
            "review_artifact_refs": [
                str(completion_receipt["completion_receipt_hash"]),
                str(human_projection.get("projection_id", "R8_Q3_HUMAN_PROJECTION")),
            ],
            "prototype_refs": list(reconciliation.get("prototype_refs", ())),
            "decision_refs": [item["decision_item_id"] for item in bindings],
            "attention_refs": [str(item.get("item_id", item.get("ref_id", ""))) for item in unresolved_items],
            "readiness": "READY_FOR_REVIEW" if not reasons else "NOT_READY",
            "transition_allowed": not reasons,
            "blocking_reasons": list(dict.fromkeys(reasons)),
            "trace_anchors": {
                "candidate_hash": candidate["candidate_hash"],
                "decision_set_hash": canonical_hash([item["decision_item_id"] for item in bindings]),
                "decision_item_bindings": bindings,
                "decision_content_set_hash": canonical_hash(bindings),
                "execution_mode": mode,
                "evidence_trust_domain": (
                    "TEST_RUNTIME" if mode == "SYNTHETIC_SHADOW"
                    else "PRODUCTION_RUNTIME" if mode == "PRODUCTION"
                    else "SHADOW_RUNTIME"
                ),
                "completion_receipt_hash": completion_receipt.get("completion_receipt_hash"),
                "active_execution_binding_id": binding.get("binding_id"),
                "active_execution_binding_hash": binding.get("binding_hash"),
                "source_repository_identity": binding.get("repository_identity"),
                "source_lineage_identity": binding.get("lineage_identity"),
                "r2_status": r2_status,
                "reconciliation_hash": canonical_hash(reconciliation),
            },
            "human_review": {
                "title": "完整产品验收",
                "decision_question": "这个完整产品，是不是我们最终要建设的产品？",
                "product_goal": human_projection.get("product_goal"),
                "users_and_responsibilities": human_projection.get("users_and_responsibilities", []),
                "major_areas": human_projection.get("major_areas", []),
                "main_journeys": human_projection.get("main_journeys", []),
                "key_business_behavior": human_projection.get("key_business_behavior", []),
                "states_and_exceptions": human_projection.get("states_and_exceptions", []),
                "permissions_and_data_scope": human_projection.get("permissions_and_data_scope", []),
                "working_assumptions": [
                    item for item in unresolved_items if item.get("classification") == "WORKING_ASSUMPTION"
                ],
                "remaining_human_decisions": blocking_decisions,
                "prototype_variations": reconciliation.get("category_counts", {}),
                "major_unresolved_concerns": human_projection.get("major_unresolved_concerns", []),
            },
            "effects": {
                "candidate_mutated": False,
                "decision_created": False,
                "maturity_advanced": False,
                "canonicalized": False,
                "hg_d1_executed": False,
            },
        }
        if mode == "PRODUCTION":
            from aipe_vnext_m2.product.projection import trace
            packet["trace_anchors"]["material_product_projection"] = trace(candidate)
        if mode == "PRODUCTION" and not reasons:
            from aipe_vnext_m2.product.formal_projection import bind_formal_projection
            return bind_formal_projection(packet, candidate)
        return bind_packet(packet)
