"""Compact non-authoritative contracts for R5 human review projection."""

from __future__ import annotations

import copy
import hashlib
import json
from enum import Enum
from typing import Any, Mapping, Sequence

from .support import (
    ProjectionSupportError,
    render_supported_fact,
    resolve_support_atoms,
    validate_projection_support_index,
)


class ProjectionContractError(ValueError):
    pass


class AttentionCategory(str, Enum):
    PRODUCT_DIRECTION = "PRODUCT_DIRECTION"
    ROLE_RESPONSIBILITY = "ROLE_RESPONSIBILITY"
    SCOPE_BOUNDARY = "SCOPE_BOUNDARY"
    MAJOR_WORKFLOW_CHOICE = "MAJOR_WORKFLOW_CHOICE"
    ACCEPTED_ASSUMPTION_REVIEW = "ACCEPTED_ASSUMPTION_REVIEW"
    CRITIC_MAJOR_CONCERN = "CRITIC_MAJOR_CONCERN"
    DECISION_GAP = "DECISION_GAP"


SOURCE_TYPES = {"GOAL", "INTENT", "DECISION", "CANDIDATE", "FINDING", "AUTHORITY", "ASSUMPTION", "CAPABILITY"}
SUPPORT_STATUSES = {"SUPPORTED", "INFERRED_FOR_REVIEW"}
STATEMENT_TYPES = {"SUPPORTED_FACT", "INFERRED_FOR_REVIEW", "AGENT_RECOMMENDATION"}
STATEMENT_KINDS = {
    "PRODUCT_CLAIM", "ACCEPTED_DECISION", "WORKING_ASSUMPTION", "FINDING_SUMMARY",
    "AGENT_INTERPRETATION", "AGENT_RECOMMENDATION",
}
ATTENTION_LEVELS = {"PRIMARY", "SECONDARY", "DETAIL"}
_ESTABLISHED_STATE_MARKERS = ("已确认", "已建立", "已批准", "必然", "已经具备", "已决定")
_FACT_KIND_FAMILIES = {
    "PRODUCT_CLAIM": {"GOAL", "ACTOR", "TASK_OR_RESPONSIBILITY", "PRODUCT_STRUCTURE", "JOURNEY", "WORKFLOW_RELATION", "CAPABILITY_STATE"},
    "ACCEPTED_DECISION": {"ACCEPTED_DECISION"},
    "WORKING_ASSUMPTION": {"ASSUMPTION"},
    "FINDING_SUMMARY": {"R4_FINDING"},
}


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ProjectionContractError(message)


def _strings(value: Any, name: str, *, nonempty: bool = True) -> list[str]:
    _require(isinstance(value, Sequence) and not isinstance(value, (str, bytes)), f"{name} must be a list")
    result = list(value)
    _require(all(isinstance(item, str) and item for item in result), f"{name} contains invalid value")
    if nonempty:
        _require(bool(result), f"{name} must not be empty")
    _require(len(result) == len(set(result)), f"{name} contains duplicates")
    return result


def _validate_source_catalog(source_catalog: Mapping[str, Mapping[str, Any]]) -> None:
    _require(isinstance(source_catalog, Mapping) and source_catalog, "source catalog missing")
    for ref, source in source_catalog.items():
        _require(isinstance(ref, str) and ref, "source ref invalid")
        _require(isinstance(source, Mapping), f"source entry invalid: {ref}")
        _require(source.get("source_type") in SOURCE_TYPES, f"source type invalid: {ref}")


def create_attention_item(
    value: Mapping[str, Any], *, source_catalog: Mapping[str, Mapping[str, Any]],
    support_index: Mapping[str, Any], candidate_ref: Mapping[str, Any], sequence: int,
) -> dict[str, Any]:
    _validate_source_catalog(source_catalog)
    try:
        validate_projection_support_index(support_index, source_catalog)
    except ProjectionSupportError as error:
        raise ProjectionContractError(str(error)) from error
    item = copy.deepcopy(dict(value))
    forbidden = {"accepted_decision", "authority_change", "candidate_delta", "commit_authorization"}
    _require(not (forbidden & set(item)), "Attention Item cannot create Product Authority")
    item.pop("attention_hash", None)
    item.setdefault("schema_version", "AIPE_M2_HUMAN_ATTENTION_ITEM_V1")
    item.setdefault("authority_class", "NON_AUTHORITATIVE_HUMAN_REVIEW_ITEM")
    item.setdefault("status", "OPEN_FOR_REVIEW")
    item.setdefault("attention_id", f"ATTENTION::{sequence:03d}")
    item["candidate_refs"] = [copy.deepcopy(dict(candidate_ref))]
    _require(item["schema_version"] == "AIPE_M2_HUMAN_ATTENTION_ITEM_V1", "Attention schema mismatch")
    _require(item["authority_class"] == "NON_AUTHORITATIVE_HUMAN_REVIEW_ITEM", "Attention cannot become Authority")
    _require(item["status"] == "OPEN_FOR_REVIEW", "Attention status invalid")
    _require(item.get("category") in {entry.value for entry in AttentionCategory}, "Attention category invalid")
    _require(item.get("machine_resolvable") is not True, "Machine-resolvable issue cannot be routed to Human")
    for name in ("attention_id", "topic", "why_human_should_care", "current_agent_recommendation", "decision_needed", "confidence"):
        _require(isinstance(item.get(name), str) and item[name].strip(), f"Attention {name} missing")
    _require(item["confidence"] in {"HIGH", "MEDIUM", "LOW"}, "Attention confidence invalid")
    refs = _strings(item.get("source_refs"), "attention source_refs")
    unknown = sorted(set(refs) - set(source_catalog))
    _require(not unknown, f"Unknown Attention source ref: {unknown[0] if unknown else ''}")
    item["source_refs"] = refs
    atom_refs = _strings(item.get("premise_atom_refs"), "attention premise_atom_refs")
    try:
        atoms = resolve_support_atoms(atom_refs, support_index)
    except ProjectionSupportError as error:
        raise ProjectionContractError(str(error)) from error
    atom_sources = {atom["source_ref"] for atom in atoms}
    _require(atom_sources == set(refs), "Attention premise atoms do not close source refs")
    item["premise_atom_refs"] = atom_refs
    canonical_premise = render_supported_fact(atom_refs, support_index)
    _require(item.get("factual_premise", canonical_premise) == canonical_premise, "ATTENTION_FACTUAL_PREMISE_NOT_CANONICAL")
    _require(item.get("support_index_hash", support_index["support_index_hash"]) == support_index["support_index_hash"], "Attention Support Index hash mismatch")
    item["factual_premise"] = canonical_premise
    item["support_index_hash"] = support_index["support_index_hash"]
    options = item.get("options", [])
    _require(isinstance(options, list) and len(options) <= 4, "Attention options invalid")
    item["options"] = copy.deepcopy(options)
    item["machine_resolvable"] = False
    item["attention_hash"] = canonical_hash(item)
    return item


def validate_attention_item(
    value: Mapping[str, Any], *, source_catalog: Mapping[str, Mapping[str, Any]],
    support_index: Mapping[str, Any], candidate_ref: Mapping[str, Any],
) -> dict[str, Any]:
    raw = copy.deepcopy(dict(value))
    expected = raw.get("attention_hash")
    attention_id = str(raw.get("attention_id", ""))
    try:
        sequence = int(attention_id.rsplit("::", 1)[-1])
    except ValueError as error:
        raise ProjectionContractError("Attention id invalid") from error
    result = create_attention_item(
        raw, source_catalog=source_catalog, support_index=support_index,
        candidate_ref=candidate_ref, sequence=sequence,
    )
    _require(result["attention_hash"] == expected, "Attention hash mismatch")
    return result


def _create_statement(
    value: Mapping[str, Any], *, source_catalog: Mapping[str, Mapping[str, Any]],
    support_index: Mapping[str, Any], statement_id: str,
) -> dict[str, Any]:
    statement = copy.deepcopy(dict(value))
    statement["statement_id"] = statement_id
    _require(statement.get("support_status") in SUPPORT_STATUSES, "Statement support status invalid")
    _require(statement.get("statement_type") in STATEMENT_TYPES, "Statement type invalid")
    _require(statement.get("statement_kind") in STATEMENT_KINDS, "Statement kind invalid")
    _require(statement.get("attention_level") in ATTENTION_LEVELS, "Statement attention level invalid")
    _require(isinstance(statement.get("text"), str), "Statement text missing")
    _require(isinstance(statement.get("human_relevance"), str) and statement["human_relevance"].strip(), "Statement human_relevance missing")
    refs = _strings(statement.get("source_refs"), "statement source_refs")
    unknown = sorted(set(refs) - set(source_catalog))
    _require(not unknown, f"Unknown Statement source ref: {unknown[0] if unknown else ''}")
    source_types = {source_catalog[ref]["source_type"] for ref in refs}
    kind = statement["statement_kind"]
    statement_type = statement["statement_type"]
    atom_refs = _strings(statement.get("support_atom_refs"), "statement support_atom_refs")
    try:
        atoms = resolve_support_atoms(atom_refs, support_index)
    except ProjectionSupportError as error:
        raise ProjectionContractError(str(error)) from error
    atom_sources = {atom["source_ref"] for atom in atoms}
    _require(atom_sources == set(refs), "Statement support atoms do not close source refs")
    if kind == "ACCEPTED_DECISION":
        _require("DECISION" in source_types, "Accepted Decision statement lacks Decision source")
        _require("ASSUMPTION" not in source_types, "Assumption misrepresented as Accepted Decision")
    if kind == "WORKING_ASSUMPTION":
        _require("ASSUMPTION" in source_types, "Working Assumption statement lacks Assumption source")
        _require("DECISION" not in source_types, "Accepted Decision misrepresented as assumption")
    if statement_type == "SUPPORTED_FACT":
        _require(statement["support_status"] == "SUPPORTED", "Supported Fact must use SUPPORTED status")
        _require(kind in {"PRODUCT_CLAIM", "ACCEPTED_DECISION", "WORKING_ASSUMPTION", "FINDING_SUMMARY"}, "Supported Fact kind invalid")
        _require(all(atom["claim_family"] in _FACT_KIND_FAMILIES[kind] for atom in atoms), "Claim support family does not match statement kind")
        canonical_text = render_supported_fact(atom_refs, support_index)
        _require(statement["text"] in {"", canonical_text}, "SUPPORTED_PRODUCT_CLAIM_NOT_CANONICAL")
        statement["text"] = canonical_text
    elif statement_type == "INFERRED_FOR_REVIEW":
        _require(statement["support_status"] == "INFERRED_FOR_REVIEW" and kind == "AGENT_INTERPRETATION", "Inference must remain non-authoritative")
        _require(statement["text"].strip(), "Inference text missing")
        _require(not any(marker in statement["text"] for marker in _ESTABLISHED_STATE_MARKERS), "Inference claims established fact")
    else:
        _require(statement["support_status"] == "INFERRED_FOR_REVIEW" and kind == "AGENT_RECOMMENDATION", "Recommendation must remain non-authoritative")
        _require(statement["text"].strip(), "Recommendation text missing")
    statement["source_refs"] = refs
    statement["support_atom_refs"] = atom_refs
    return statement


def create_projection(
    value: Mapping[str, Any], *, source_catalog: Mapping[str, Mapping[str, Any]],
    support_index: Mapping[str, Any], candidate_ref: Mapping[str, Any], attention_items: Sequence[Mapping[str, Any]],
    expected_recall: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    _validate_source_catalog(source_catalog)
    try:
        validate_projection_support_index(support_index, source_catalog)
    except ProjectionSupportError as error:
        raise ProjectionContractError(str(error)) from error
    projection = copy.deepcopy(dict(value))
    forbidden = {"candidate_delta", "accepted_decision", "commit_authorization", "gate_transition", "authority_change"}
    _require(not (forbidden & set(projection)), "Projection exceeds read-only authority")
    projection.pop("projection_hash", None)
    projection.setdefault("schema_version", "AIPE_M2_HUMAN_REVIEW_PROJECTION_V1")
    projection.setdefault("authority_class", "DERIVED_NON_AUTHORITATIVE_HUMAN_PROJECTION")
    projection.setdefault("mode", "QUICK")
    projection.setdefault("lifecycle", "DRAFT")
    projection.setdefault("activation_state", "NOT_ACTIVE")
    projection["candidate_ref"] = copy.deepcopy(dict(candidate_ref))
    _require(projection["schema_version"] == "AIPE_M2_HUMAN_REVIEW_PROJECTION_V1", "Projection schema mismatch")
    _require(projection["authority_class"] == "DERIVED_NON_AUTHORITATIVE_HUMAN_PROJECTION", "Projection cannot become Product Authority")
    _require(projection["mode"] == "QUICK", "R5 v0.1 implements QUICK only")
    _require(projection["lifecycle"] == "DRAFT" and projection["activation_state"] == "NOT_ACTIVE", "Projection must remain Shadow Draft")
    _require(isinstance(projection.get("projection_id"), str) and projection["projection_id"], "Projection id missing")
    sections = projection.get("sections")
    _require(isinstance(sections, list) and sections, "Projection sections missing")
    normalized_sections = []
    all_refs: set[str] = set()
    trace_anchors: list[dict[str, Any]] = []
    statement_ids: set[str] = set()
    for section_index, section_value in enumerate(sections, 1):
        section = copy.deepcopy(dict(section_value))
        section_id = str(section.get("section_id") or f"SECTION::{section_index:02d}")
        _require(section_id not in {item["section_id"] for item in normalized_sections}, "Duplicate section id")
        _require(isinstance(section.get("title"), str) and section["title"].strip(), "Section title missing")
        raw_statements = section.get("statements")
        _require(isinstance(raw_statements, list) and raw_statements, "Section statements missing")
        statements = []
        for statement_index, raw in enumerate(raw_statements, 1):
            statement_id = str(raw.get("statement_id") or f"STATEMENT::{section_index:02d}::{statement_index:03d}")
            _require(statement_id not in statement_ids, "Duplicate statement id")
            statement_ids.add(statement_id)
            statement = _create_statement(
                raw, source_catalog=source_catalog, support_index=support_index,
                statement_id=statement_id,
            )
            statements.append(statement)
            all_refs.update(statement["source_refs"])
            trace_anchors.append({
                "statement_id": statement_id,
                "source_refs": statement["source_refs"],
                "support_atom_refs": statement["support_atom_refs"],
            })
        normalized_sections.append({"section_id": section_id, "title": section["title"], "statements": statements})
    validated_attention = [
        validate_attention_item(
            item, source_catalog=source_catalog, support_index=support_index,
            candidate_ref=candidate_ref,
        )
        for item in attention_items
    ]
    attention_refs = {ref for item in validated_attention for ref in item["source_refs"]}
    represented_refs = all_refs | attention_refs
    omissions: dict[str, list[str]] = {}
    for family, refs in expected_recall.items():
        missing = sorted(set(refs) - represented_refs)
        if missing:
            omissions[str(family)] = missing
    _require(not omissions, f"CRITICAL_HUMAN_REVIEW_OMISSION:{json.dumps(omissions, sort_keys=True)}")
    projection["sections"] = normalized_sections
    projection["decision_refs"] = sorted(ref for ref in all_refs if source_catalog[ref]["source_type"] == "DECISION")
    projection["finding_refs"] = sorted(ref for ref in all_refs if source_catalog[ref]["source_type"] == "FINDING")
    projection["attention_item_refs"] = [item["attention_id"] for item in validated_attention]
    projection["trace_anchors"] = trace_anchors
    support_index_ref = {
        "schema_version": support_index["schema_version"],
        "support_index_hash": support_index["support_index_hash"],
    }
    _require(projection.get("support_index_ref", support_index_ref) == support_index_ref, "Projection Support Index ref mismatch")
    projection["support_index_ref"] = support_index_ref
    projection["projection_hash"] = canonical_hash(projection)
    return projection


def validate_projection(
    value: Mapping[str, Any], *, source_catalog: Mapping[str, Mapping[str, Any]],
    support_index: Mapping[str, Any], candidate_ref: Mapping[str, Any], attention_items: Sequence[Mapping[str, Any]],
    expected_recall: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    expected = value.get("projection_hash")
    result = create_projection(
        value, source_catalog=source_catalog, support_index=support_index, candidate_ref=candidate_ref,
        attention_items=attention_items, expected_recall=expected_recall,
    )
    _require(result["projection_hash"] == expected, "Projection hash mismatch")
    return result
