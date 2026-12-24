"""Observational M1/M2 review comparison; equality is deliberately not a goal."""

from __future__ import annotations

import json
from typing import Any, Mapping, Sequence


def _text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def compare_review_outputs(
    legacy_output: Mapping[str, Any],
    m2_packet: Mapping[str, Any],
    *,
    major_intent_terms: Sequence[str],
    critical_concern_terms: Sequence[str],
) -> dict[str, Any]:
    legacy_text = _text(legacy_output)
    m2_text = _text(m2_packet.get("human_review", {}))
    decisions = list(m2_packet.get("decision_refs", ()))
    return {
        "schema_version": "AIPE_M2_R7_SHADOW_DUAL_RUN_COMPARISON_V1",
        "purpose": "OBSERVATIONAL_CONSUMER_COMPARISON_NOT_SEMANTIC_EQUALITY",
        "same_scenario": True,
        "metrics": {
            "human_decision_coverage": {
                "legacy": sum(ref in legacy_text for ref in decisions),
                "m2": len(decisions),
                "denominator": len(decisions),
            },
            "major_intent_recall": {
                "legacy": sum(term in legacy_text for term in major_intent_terms),
                "m2": sum(term in m2_text for term in major_intent_terms),
                "denominator": len(major_intent_terms),
            },
            "critical_concern_recall": {
                "legacy": sum(term in legacy_text for term in critical_concern_terms),
                "m2": sum(term in m2_text for term in critical_concern_terms),
                "denominator": len(critical_concern_terms),
            },
            "human_attention_load": {
                "legacy": legacy_text.count("尚需") + legacy_text.count("问题"),
                "m2": len(m2_packet.get("attention_refs", ())),
            },
            "machine_contract_leakage": {
                "legacy": legacy_text.count("schema_version") + legacy_text.count("candidate_hash"),
                "m2_primary_review": m2_text.count("schema_version") + m2_text.count("candidate_hash"),
            },
        },
        "exact_page_action_equality_required": False,
        "m2_forced_to_match_m1": False,
    }
