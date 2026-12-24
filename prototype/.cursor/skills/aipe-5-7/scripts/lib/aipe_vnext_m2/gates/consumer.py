"""Q1/Q2 consumers over accepted M2 artifacts; no Product writes occur here."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping, Sequence

from .contracts import PACKET_SCHEMA, bind_packet, canonical_hash
from .evidence import (
    GateEvidenceBindingVerifier,
    ProductionGateEvidenceContext,
    TrustedGateEvidenceContext,
    decision_binding_reasons,
    decision_bindings,
    resolve_gate_runtime_trust,
)


class GateReviewNotReady(ValueError):
    def __init__(self, reasons: Sequence[str]):
        self.reasons = tuple(dict.fromkeys(reasons))
        super().__init__(";".join(self.reasons))


def _labels(records: Mapping[str, Any]) -> list[str]:
    from aipe_vnext_m2.product.projection import qualified
    return [qualified(str(item.get("human_label", key)), item.get("provenance_refs", [])) for key, item in records.items()]


def _candidate_ref(candidate: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": candidate["candidate_id"],
        "candidate_version": candidate["candidate_version"],
        "candidate_hash": candidate["candidate_hash"],
    }


def _decision_refs(candidate: Mapping[str, Any]) -> list[str]:
    return sorted(str(item["ref_id"]) for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION")


def _decision_bindings(
    candidate: Mapping[str, Any], supplied: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    values = supplied or decision_bindings(candidate)
    return sorted(
        [
            {
                "decision_item_id": str(item["decision_item_id"]),
                "decision_semantic_hash": item.get("decision_semantic_hash", item.get("sha256")),
            }
            for item in values
        ],
        key=lambda item: item["decision_item_id"],
    )


def _base_packet(candidate: Mapping[str, Any], *, gate_id: str, mode: str) -> dict[str, Any]:
    decisions = _decision_refs(candidate)
    all_bindings = decision_bindings(candidate)
    bindings = [
        item for item in all_bindings
        if isinstance(item.get("decision_semantic_hash"), str)
        and len(item["decision_semantic_hash"]) == 64
        and all(character in "0123456789abcdef" for character in item["decision_semantic_hash"])
    ]
    return {
        "schema_version": PACKET_SCHEMA,
        "gate_id": gate_id,
        "mode": mode,
        "lifecycle": "DRAFT",
        "activation_state": "NOT_ACTIVE",
        "real_human_acceptance": False,
        "authority_class": "DERIVED_NON_AUTHORITATIVE_VIEW",
        "candidate_ref": _candidate_ref(candidate),
        "candidate_maturity": candidate["maturity"],
        "review_artifact_refs": [],
        "prototype_refs": [],
        "decision_refs": decisions,
        "attention_refs": [],
        "readiness": "NOT_READY",
        "transition_allowed": False,
        "blocking_reasons": [],
        "trace_anchors": {
            "candidate_hash": candidate["candidate_hash"],
            "decision_set_hash": canonical_hash(decisions),
            "decision_item_bindings": bindings,
            "decision_content_set_hash": canonical_hash(bindings),
            "incomplete_decision_refs": [
                item["decision_item_id"] for item in all_bindings if item not in bindings
            ],
        },
        "human_review": {},
        "effects": {
            "candidate_mutated": False,
            "decision_created": False,
            "maturity_advanced": False,
            "canonicalized": False,
        },
    }


class GateReviewConsumer:
    """Create compact Chinese-first Q1/Q2 packets without becoming authority."""

    @staticmethod
    def q1(
        candidate: Mapping[str, Any],
        *,
        trusted_evidence_context: TrustedGateEvidenceContext | ProductionGateEvidenceContext | None = None,
        mode: str = "SHADOW",
        convergence_mode: str = "QUICK",
        agent_assistance: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        reasons: list[str] = []
        resolved_context: TrustedGateEvidenceContext | None = None
        try:
            resolved_context = resolve_gate_runtime_trust(mode, trusted_evidence_context)
        except ValueError as exc:
            reasons.append(str(exc))
        verifier = GateEvidenceBindingVerifier(resolved_context)
        if candidate.get("maturity") != "FORMING" and mode != "PRODUCTION":
            reasons.append("Q1_REQUIRES_FORMING_CANDIDATE")
        intent = candidate.get("intent", {})
        if not intent.get("summary"):
            reasons.append("PRODUCT_GOAL_MISSING")
        if not candidate.get("scope", {}).get("included"):
            reasons.append("PRODUCT_SCOPE_MISSING")
        reasons.extend(verifier.q1_reasons(candidate))
        packet = _base_packet(candidate, gate_id="HG-Q1", mode=mode)
        packet["trace_anchors"].update({
            "execution_mode": mode,
            "convergence_mode": convergence_mode,
            "evidence_trust_domain": (
                resolved_context.trust_domain if resolved_context is not None else "UNRESOLVED"
            ),
            **verifier.trace_anchors(),
        })
        packet["review_artifact_refs"] = verifier.q1_artifact_refs(candidate)
        assumptions = [
            item.get("statement", item) if isinstance(item, Mapping) else item
            for item in candidate.get("assumptions", ())
        ]
        packet["human_review"] = {
            "title": "产品意图评审",
            "decision_question": "我们是否同意正在构建什么产品？",
            "goal": intent.get("summary", ""),
            "scope": list(candidate.get("scope", {}).get("included", ())),
            "core_actors": _labels(candidate.get("roles", {})),
            "core_tasks": _labels(candidate.get("actions", {})),
            "major_constraints": list(candidate.get("constraints", ())),
            "working_assumptions": assumptions,
            "major_intent": list(candidate.get("major_intent", ())),
            "human_decision_gaps": [
                item for item in candidate.get("human_attention", ())
                if not item.get("machine_resolvable", False)
            ],
            "product_authorship": "Human owns Product definition" if convergence_mode == "NORMAL" else "Agent proposes; Human steers",
            "agent_assistance": deepcopy(dict(agent_assistance or {})),
        }
        if mode == "PRODUCTION":
            from aipe_vnext_m2.product.projection import trace, q2_projection
            packet["human_review"]["product_narrative"] = q2_projection(candidate)["executive_summary"]
            packet["trace_anchors"]["material_product_projection"] = trace(candidate)
            if agent_assistance:
                reasons.append("UNASSESSED_AGENT_ASSISTANCE_PROJECTION")
        packet["attention_refs"] = [
            str(item["attention_id"]) for item in packet["human_review"]["human_decision_gaps"]
            if "attention_id" in item
        ]
        packet["readiness"] = "READY_FOR_REVIEW" if not reasons else "NOT_READY"
        packet["transition_allowed"] = packet["readiness"] == "READY_FOR_REVIEW"
        packet["blocking_reasons"] = reasons
        if mode == "PRODUCTION" and not reasons:
            from aipe_vnext_m2.product.formal_projection import bind_formal_projection
            return bind_formal_projection(packet, candidate)
        return bind_packet(packet)

    @staticmethod
    def q2(
        candidate: Mapping[str, Any],
        *,
        projection: Mapping[str, Any],
        projection_binding: Mapping[str, Any],
        prototype_evidence: Mapping[str, Any],
        reconciliation: Mapping[str, Any],
        attention_items: Sequence[Mapping[str, Any]] = (),
        accepted_decisions: Sequence[Mapping[str, Any]] = (),
        accepted_decision_content: Sequence[Mapping[str, Any]] = (),
        trusted_evidence_context: TrustedGateEvidenceContext | None = None,
        mode: str = "SHADOW",
        convergence_mode: str = "QUICK",
        agent_assistance: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        reasons: list[str] = []
        if mode == "PRODUCTION":
            from aipe_vnext_m2.product.projection import q2_projection, reconciliation as assessed_reconciliation
            if dict(projection) != q2_projection(candidate):
                reasons.append("UNASSESSED_Q2_FACTUAL_PROJECTION")
            if dict(reconciliation) != assessed_reconciliation(candidate) or attention_items or agent_assistance:
                reasons.append("UNASSESSED_Q2_AUXILIARY_PROJECTION")

        resolved_context: TrustedGateEvidenceContext | None = None
        try:
            resolved_context = resolve_gate_runtime_trust(mode, trusted_evidence_context)
        except ValueError as exc:
            reasons.append(str(exc))
        verifier = GateEvidenceBindingVerifier(resolved_context)
        maturity = candidate.get("maturity")
        replay = mode == "SHADOW_REPLAY" and maturity == "DIRECTION_ACCEPTED"
        if maturity != "INTENT_ACCEPTED" and not replay and mode != "PRODUCTION":
            reasons.append("Q2_REQUIRES_INTENT_ACCEPTED")
        candidate_hash = candidate.get("candidate_hash")
        decisions = _decision_refs(candidate)
        decision_bindings = _decision_bindings(candidate, accepted_decisions)
        if [item["decision_item_id"] for item in decision_bindings] != decisions:
            reasons.append("ACCEPTED_DECISION_BINDING_MISMATCH")
        reasons.extend(decision_binding_reasons(decision_bindings))
        r5_decision_set_hash = canonical_hash(accepted_decision_content or decisions)
        expected_projection_hash = projection_binding.get("projection_hash")
        reasons.extend(verifier.q2_source_reasons(
            candidate,
            projection=projection,
            projection_binding=projection_binding,
            prototype_evidence=prototype_evidence,
            accepted_decision_bindings=decision_bindings,
            r5_decision_semantic_set_hash=r5_decision_set_hash,
        ))
        conflicts = [
            item for item in reconciliation.get("entries", ())
            if item.get("category") == "SEMANTIC_CONFLICT" and item.get("semantic_impact") == "MATERIAL"
        ]
        if conflicts:
            reasons.append("MATERIAL_SEMANTIC_CONFLICT")

        packet = _base_packet(candidate, gate_id="HG-Q2", mode=mode)
        if verifier.context is not None:
            packet["review_artifact_refs"], packet["prototype_refs"] = verifier.q2_artifact_refs(candidate)
        packet["attention_refs"] = [str(item["attention_id"]) for item in attention_items]
        packet["trace_anchors"].update({
            "execution_mode": mode,
            "convergence_mode": convergence_mode,
            "evidence_trust_domain": (
                resolved_context.trust_domain if resolved_context is not None else "UNRESOLVED"
            ),
            "r5_projection_hash": expected_projection_hash,
            "r5_binding_hash": projection_binding.get("binding_hash"),
            "r6_evidence_binding_hash": prototype_evidence.get("binding_hash"),
            "r6_reconciliation_hash": prototype_evidence.get("runtime_validation", {}).get("reconciliation_hash"),
            "decision_item_bindings": decision_bindings,
            "decision_content_set_hash": canonical_hash(decision_bindings),
            "incomplete_decision_refs": [],
            "r5_decision_semantic_set_hash": r5_decision_set_hash,
            "r6_current_runtime_tree": prototype_evidence.get("current_runtime_tree"),
            "r6_immutable_artifact_tree": prototype_evidence.get("immutable_artifact", {}).get("tree_hash"),
            **verifier.trace_anchors(),
        })
        if mode == "PRODUCTION":
            from aipe_vnext_m2.product.projection import trace
            packet["trace_anchors"]["material_product_projection"] = trace(candidate)
        category_counts = reconciliation.get("category_counts", {})
        packet["human_review"] = {
            "title": "产品规格与设计方向评审",
            "decision_question": "我们是否同意这个产品方向将如何运作？",
            "direction_summary": projection.get("executive_summary", ""),
            "accepted_product_semantics": [
                {
                    "title": section.get("title"),
                    "statements": [
                        {
                            "text": statement.get("text"),
                            "review_class": "已确认事实" if statement.get("statement_type") == "SUPPORTED_FACT" else "非权威审阅解释",
                            "human_relevance": statement.get("human_relevance"),
                        }
                        for statement in section.get("statements", ())
                    ],
                }
                for section in projection.get("sections", ())
                if section.get("section_id") in {"S1_PRODUCT_DIRECTION", "S2_ACCEPTED_BOUNDARIES"}
            ],
            "prototype_evidence": {
                "role": "帮助理解方向的支持证据，不是规格或产品权威",
                "surface_count": prototype_evidence.get("runtime_validation", {}).get("surface_total"),
                "status": prototype_evidence.get("runtime_validation", {}).get("status"),
            },
            "prototype_variation": {
                "solution_variation_count": category_counts.get("SOLUTION_VARIATION", 0),
                "prototype_only_count": category_counts.get("PROTOTYPE_ONLY", 0),
                "implementation_detail_count": category_counts.get("IMPLEMENTATION_DETAIL_ONLY", 0),
                "notice": "这些选择不会随 Q2 接受而成为 Product Authority。",
            },
            "review_topics": [
                {
                    "topic": item.get("topic"),
                    "recommendation": item.get("current_agent_recommendation"),
                    "性质": "供 Human 判断的非权威审阅主题",
                }
                for item in attention_items if not item.get("machine_resolvable", False)
            ],
            "product_authorship": "Human owns Product direction" if convergence_mode == "NORMAL" else "Agent proposes; Human steers",
            "agent_assistance": deepcopy(dict(agent_assistance or {})),
        }
        packet["readiness"] = "READY_FOR_REVIEW" if not reasons else "NOT_READY"
        packet["transition_allowed"] = packet["readiness"] == "READY_FOR_REVIEW" and not replay
        packet["blocking_reasons"] = reasons
        if mode == "PRODUCTION" and not reasons:
            from aipe_vnext_m2.product.formal_projection import bind_formal_projection
            return bind_formal_projection(packet, candidate)
        return bind_packet(packet)
