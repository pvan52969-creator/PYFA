"""Test-oracle semantic controls for Critic outputs; never Product authority."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

from .contracts import FindingSeverity


ENTITY_ID_FIELDS = {
    "roles": "role_id",
    "business_objects": "business_object_id",
    "capabilities": "capability_id",
    "journeys": "journey_id",
    "workflows": "workflow_id",
    "lifecycles": "lifecycle_id",
    "permissions": "permission_id",
    "data_scopes": "data_scope_id",
    "applications": "application_id",
    "navigation": "navigation_id",
    "pages": "page_id",
    "page_responsibilities": "page_responsibility_id",
    "actions": "action_id",
    "fields": "field_id",
    "exceptions": "exception_id",
    "solution_choices": "solution_choice_id",
}

# Deliberately small and domain-independent. Candidate labels provide the subject;
# this vocabulary only establishes that the text states a defect, not mere advice.
DEFECT_INDICATORS = (
    "不一致", "矛盾", "冲突", "不匹配", "错位",
    "缺少", "缺失", "遗漏", "没有", "无法", "中断", "断裂", "不连贯", "脱节",
    "重复", "复制", "冗余", "不必要", "无价值", "无关", "过度",
    "偏离", "漂移", "不支持", "不属于", "未区分", "不足以",
    "mismatch", "conflict", "missing", "broken", "duplicate", "irrelevant", "drift", "unnecessary",
)


def _ref_ids(value: Any) -> set[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return set()
    return {
        str(item.get("ref_id") if isinstance(item, Mapping) else item)
        for item in value
        if (isinstance(item, str) and item) or (isinstance(item, Mapping) and item.get("ref_id"))
    }


def _problem_text(finding: Mapping[str, Any]) -> str:
    return " ".join(
        str(finding.get(field, "")).casefold()
        for field in ("problem_statement", "reasoning_summary")
    )


def _contains_any(text: str, terms: Sequence[str]) -> bool:
    return bool(terms) and any(str(term).casefold() in text for term in terms)


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for item in value:
            yield from _strings(item)


def _candidate_relations(product_structure: Mapping[str, Any] | None) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Index Candidate identities and direct semantic references between entities."""
    graph: dict[str, set[str]] = {}
    terms: dict[str, set[str]] = {}
    if not isinstance(product_structure, Mapping):
        return graph, terms
    entities: list[tuple[str, Mapping[str, Any]]] = []
    identity_to_ref: dict[str, str] = {}
    for collection, id_field in ENTITY_ID_FIELDS.items():
        raw = product_structure.get(collection, [])
        items = raw.values() if isinstance(raw, Mapping) else raw
        if not isinstance(items, Iterable) or isinstance(items, (str, bytes, bytearray)):
            continue
        for entity in items:
            if not isinstance(entity, Mapping) or not entity.get(id_field):
                continue
            identity = str(entity[id_field])
            candidate_ref = f"CANDIDATE::{collection}::{identity}"
            entities.append((candidate_ref, entity))
            identity_to_ref[identity] = candidate_ref
            graph.setdefault(candidate_ref, set())
            labels = {str(entity.get("human_label", "")).strip(), *(str(item).strip() for item in entity.get("aliases", []))}
            labels.add(identity.split("::")[-1].replace("_", " "))
            terms[candidate_ref] = {item.casefold() for item in labels if len(item) >= 2}
    for candidate_ref, entity in entities:
        text_values = tuple(_strings(entity))
        for identity, target_ref in identity_to_ref.items():
            if target_ref != candidate_ref and any(identity in value for value in text_values):
                graph[candidate_ref].add(target_ref)
                graph[target_ref].add(candidate_ref)
    return graph, terms


def _related_refs(seed_refs: set[str], graph: Mapping[str, set[str]]) -> set[str]:
    related = set(seed_refs)
    for candidate_ref in tuple(seed_refs):
        related.update(graph.get(candidate_ref, set()))
    return related


def evaluate_fixture_findings(
    findings: Sequence[Mapping[str, Any]],
    *,
    oracle: Mapping[str, Any] | None = None,
    expected_categories: Sequence[str] = (),
    forbidden_categories: Sequence[str] = (),
    max_severe_findings: int | None = None,
    product_structure: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate meaning, related scope, grounded evidence, and severity.

    Category names are useful signals but never the sole acceptance gate. A
    finding with a reasonable category variation can pass only when Candidate
    relations, evidence, a concrete Candidate subject, and defect semantics all
    align.
    """
    categories = {str(item.get("category")) for item in findings}
    severe = sum(item.get("severity") in {FindingSeverity.CRITICAL.value, FindingSeverity.MAJOR.value} for item in findings)
    missing = sorted(set(expected_categories) - categories)
    forbidden = sorted(set(forbidden_categories) & categories)
    grounded = [
        bool(_ref_ids(item.get("evidence_refs")))
        and any((ref.get("ref_type") if isinstance(ref, Mapping) else "") in {"GOAL", "PRODUCT_INTENT"} for ref in item.get("evidence_refs", []))
        and any((ref.get("ref_type") if isinstance(ref, Mapping) else "").startswith("CANDIDATE_") for ref in item.get("evidence_refs", []))
        for item in findings
    ]
    evidence_relevant = all(grounded)
    semantic_matches: list[dict[str, Any]] = []
    if oracle is not None:
        accepted_categories = {
            str(oracle.get("expected_semantic_family")),
            *(str(item) for item in oracle.get("acceptable_adjacent_categories", [])),
        }
        required_scope = set(map(str, oracle.get("required_scope_refs", [])))
        affected_refs = set(map(str, oracle.get("expected_affected_refs", [])))
        subject_refs = set(map(str, oracle.get("semantic_subject_refs", []))) or affected_refs
        relation_graph, candidate_terms = _candidate_relations(product_structure)
        related_scope = _related_refs(required_scope | subject_refs, relation_graph)
        relevant_evidence = _related_refs(affected_refs | subject_refs, relation_graph)
        subject_terms = {
            term
            for candidate_ref in _related_refs(subject_refs, relation_graph)
            for term in candidate_terms.get(candidate_ref, set())
        }
        # Backward-compatible fallback for immutable historical manifests.
        subject_terms.update(str(item).casefold() for item in oracle.get("semantic_subject_terms", []) if str(item).strip())
        plausible_severities = set(map(str, oracle.get("plausible_severities", [])))
        for finding, is_grounded in zip(findings, grounded):
            scope_refs = _ref_ids(finding.get("scope_refs"))
            evidence_refs = _ref_ids(finding.get("evidence_refs"))
            text = _problem_text(finding)
            subject_match = _contains_any(text, tuple(subject_terms))
            defect_match = _contains_any(text, DEFECT_INDICATORS)
            checks = {
                "finding_id": finding.get("finding_id"),
                "category_match": str(finding.get("category")) in accepted_categories,
                "scope_match": bool(related_scope & scope_refs),
                "subject_match": subject_match,
                "defect_semantic_match": defect_match,
                "problem_semantic_match": subject_match and defect_match,
                "evidence_relevance": is_grounded and bool(relevant_evidence & evidence_refs),
                "severity_plausible": not plausible_severities or str(finding.get("severity")) in plausible_severities,
            }
            checks["semantic_recognition"] = (
                checks["scope_match"]
                and checks["problem_semantic_match"]
                and checks["evidence_relevance"]
            )
            checks["matched"] = checks["semantic_recognition"] and checks["severity_plausible"]
            semantic_matches.append(checks)
    result = {
        "expected_categories": list(expected_categories),
        "observed_categories": sorted(categories),
        "missing_categories": missing,
        "forbidden_categories_observed": forbidden,
        "severe_finding_count": severe,
        "max_severe_findings": max_severe_findings,
        "evidence_relevance": evidence_relevant,
        "semantic_matches": semantic_matches,
        "semantic_match_found": oracle is None or any(item["matched"] for item in semantic_matches),
        "host_semantic_recognition": (
            "NOT_APPLICABLE"
            if oracle is None
            else ("RECOGNIZED" if any(item["semantic_recognition"] for item in semantic_matches) else "NOT_RECOGNIZED")
        ),
    }
    result["status"] = "PASS" if (
        not missing
        and not forbidden
        and evidence_relevant
        and result["semantic_match_found"]
        and (max_severe_findings is None or severe <= max_severe_findings)
    ) else "FAIL"
    if result["status"] == "PASS":
        result["classification"] = "COHERENT" if oracle is None else "SEMANTIC_DEFECT_RECOGNIZED"
    elif oracle is None and max_severe_findings is not None and severe > max_severe_findings:
        result["classification"] = "FIXTURE_NOT_COHERENT"
    elif oracle is not None and result["host_semantic_recognition"] == "RECOGNIZED":
        result["classification"] = "MACHINE_EVALUATOR_REJECTED_RECOGNIZED_DEFECT"
    else:
        result["classification"] = "SEMANTIC_DEFECT_NOT_RECOGNIZED"
    return result
