"""Typed non-authoritative contracts for R4 holistic product critique."""

from __future__ import annotations

import copy
import hashlib
import json
from enum import Enum
from typing import Any, Mapping, Sequence

from aipe_vnext_m2.product.contracts import validate_candidate_artifact


class CriticContractError(ValueError):
    pass


class FindingCategory(str, Enum):
    ROLE_TASK = "ROLE_TASK"
    PAGE_PURPOSE = "PAGE_PURPOSE"
    ACTION_ACTOR_USEFULNESS = "ACTION_ACTOR_USEFULNESS"
    FIELD_PURPOSE = "FIELD_PURPOSE"
    WORKFLOW_EXCEPTION = "WORKFLOW_EXCEPTION"
    CROSS_PAGE_COHERENCE = "CROSS_PAGE_COHERENCE"
    PRODUCT_GOAL = "PRODUCT_GOAL"
    PRODUCT_SIMPLICITY = "PRODUCT_SIMPLICITY"


class FindingSeverity(str, Enum):
    CRITICAL = "CRITICAL"
    MAJOR = "MAJOR"
    MODERATE = "MODERATE"
    MINOR = "MINOR"


class FindingConfidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class FindingStatus(str, Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


REVIEW_DIMENSIONS = tuple(item.value for item in FindingCategory)


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CriticContractError(message)


def _strings(value: Any, name: str, *, nonempty: bool = True) -> list[str]:
    _require(isinstance(value, Sequence) and not isinstance(value, (str, bytes)), f"{name} must be a list")
    result = list(value)
    _require(all(isinstance(item, str) and item for item in result), f"{name} contains invalid ref")
    if nonempty:
        _require(bool(result), f"{name} must not be empty")
    _require(len(result) == len(set(result)), f"{name} contains duplicates")
    return result


def create_finding(
    value: Mapping[str, Any],
    *,
    critic_run_id: str,
    candidate: Mapping[str, Any],
    evidence_catalog: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Normalize a Host proposal into non-authoritative review evidence."""
    validated_candidate = validate_candidate_artifact(candidate)
    finding = copy.deepcopy(dict(value))
    allowed_fields = {
        "schema_version", "authority_class", "status", "finding_id", "critic_run_id",
        "candidate_ref", "category", "severity", "scope_refs", "problem_statement",
        "evidence_refs", "goal_impact", "user_impact", "reasoning_summary",
        "recommendation", "confidence", "finding_hash",
    }
    unknown_fields = sorted(set(finding) - allowed_fields)
    _require(not unknown_fields, f"Finding contains forbidden field: {unknown_fields[0] if unknown_fields else ''}")
    finding.pop("finding_hash", None)
    finding.setdefault("schema_version", "AIPE_M2_PRODUCT_CRITIC_FINDING_V1")
    finding.setdefault("authority_class", "REVIEW_FINDING_NON_AUTHORITATIVE")
    finding.setdefault("status", FindingStatus.OPEN.value)
    finding["critic_run_id"] = critic_run_id
    finding["candidate_ref"] = {
        "candidate_id": validated_candidate["candidate_id"],
        "candidate_version": validated_candidate["candidate_version"],
        "candidate_hash": validated_candidate["candidate_hash"],
    }
    _require(finding["schema_version"] == "AIPE_M2_PRODUCT_CRITIC_FINDING_V1", "Finding schema mismatch")
    _require(finding["authority_class"] == "REVIEW_FINDING_NON_AUTHORITATIVE", "Finding cannot become Product Authority")
    _require(finding["status"] == FindingStatus.OPEN.value, "Critic may only create OPEN Findings")
    _require(finding.get("category") in REVIEW_DIMENSIONS, "Finding category invalid")
    _require(finding.get("severity") in {item.value for item in FindingSeverity}, "Finding severity invalid")
    _require(finding.get("confidence") in {item.value for item in FindingConfidence}, "Finding confidence invalid")
    for name in ("finding_id", "problem_statement", "goal_impact", "user_impact", "reasoning_summary", "recommendation"):
        _require(isinstance(finding.get(name), str) and finding[name].strip(), f"Finding {name} missing")
    scope_refs = _strings(finding.get("scope_refs"), "scope_refs")
    evidence_refs = _strings(finding.get("evidence_refs"), "evidence_refs")
    unknown = sorted(set((*scope_refs, *evidence_refs)) - set(evidence_catalog))
    _require(not unknown, f"Unknown Finding evidence ref: {unknown[0] if unknown else ''}")
    _require(any(evidence_catalog[ref]["ref_type"] in {"GOAL", "PRODUCT_INTENT"} for ref in evidence_refs), "Finding must trace to Goal/Intent")
    _require(any(evidence_catalog[ref]["ref_type"].startswith("CANDIDATE_") for ref in evidence_refs), "Finding must trace to Candidate")
    finding["scope_refs"] = scope_refs
    finding["evidence_refs"] = [copy.deepcopy(dict(evidence_catalog[ref])) for ref in evidence_refs]
    finding["finding_hash"] = canonical_hash(finding)
    return finding


def validate_finding(
    value: Mapping[str, Any],
    *,
    critic_run_id: str,
    candidate: Mapping[str, Any],
    evidence_catalog: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    expected = value.get("finding_hash")
    raw = copy.deepcopy(dict(value))
    validated_candidate = validate_candidate_artifact(candidate)
    expected_candidate_ref = {
        "candidate_id": validated_candidate["candidate_id"],
        "candidate_version": validated_candidate["candidate_version"],
        "candidate_hash": validated_candidate["candidate_hash"],
    }
    _require(raw.get("critic_run_id") == critic_run_id, "Finding Critic Run mismatch")
    _require(raw.get("candidate_ref") == expected_candidate_ref, "Finding Candidate mismatch")
    raw_refs = raw.get("evidence_refs", [])
    raw["evidence_refs"] = [item.get("ref_id") if isinstance(item, Mapping) else item for item in raw_refs]
    result = create_finding(raw, critic_run_id=critic_run_id, candidate=validated_candidate, evidence_catalog=evidence_catalog)
    _require(result["finding_hash"] == expected, "Finding hash mismatch")
    return result


def create_finding_set(
    *,
    critic_run_id: str,
    candidate: Mapping[str, Any],
    goal_refs: Sequence[str],
    decision_set_hash: str,
    authority_snapshot_ref: Mapping[str, Any],
    findings: Sequence[Mapping[str, Any]],
    overall_review_summary: str,
) -> dict[str, Any]:
    validated_candidate = validate_candidate_artifact(candidate)
    _require(isinstance(overall_review_summary, str) and overall_review_summary.strip(), "Review summary missing")
    ids = [str(item["finding_id"]) for item in findings]
    hashes = [str(item["finding_hash"]) for item in findings]
    _require(len(ids) == len(set(ids)), "Duplicate Finding id")
    result = {
        "schema_version": "AIPE_M2_PRODUCT_CRITIC_FINDING_SET_V1",
        "authority_class": "REVIEW_FINDING_SET_NON_AUTHORITATIVE",
        "critic_run_id": critic_run_id,
        "candidate_id": validated_candidate["candidate_id"],
        "candidate_version": validated_candidate["candidate_version"],
        "candidate_hash": validated_candidate["candidate_hash"],
        "goal_refs": _strings(goal_refs, "goal_refs"),
        "decision_set_hash": decision_set_hash,
        "authority_snapshot_ref": copy.deepcopy(dict(authority_snapshot_ref)),
        "finding_count": len(findings),
        "finding_refs": [{"finding_id": i, "finding_hash": h} for i, h in zip(ids, hashes)],
        "findings": copy.deepcopy(list(findings)),
        "overall_review_summary": overall_review_summary,
    }
    result["finding_set_hash"] = canonical_hash(result)
    return result


def validate_finding_set(
    value: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    evidence_catalog: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate outer identity and every embedded Finding as one closed artifact."""
    result = copy.deepcopy(dict(value))
    expected = result.pop("finding_set_hash", None)
    validated_candidate = validate_candidate_artifact(candidate)
    _require(result.get("schema_version") == "AIPE_M2_PRODUCT_CRITIC_FINDING_SET_V1", "Finding Set schema mismatch")
    _require(result.get("authority_class") == "REVIEW_FINDING_SET_NON_AUTHORITATIVE", "Finding Set cannot become Product Authority")
    _require((result.get("candidate_id"), result.get("candidate_version"), result.get("candidate_hash")) == (validated_candidate["candidate_id"], validated_candidate["candidate_version"], validated_candidate["candidate_hash"]), "Finding Set Candidate mismatch")
    _require(result.get("finding_count") == len(result.get("findings", [])) == len(result.get("finding_refs", [])), "Finding Set count mismatch")
    expected_refs = [
        {"finding_id": item.get("finding_id"), "finding_hash": item.get("finding_hash")}
        for item in result.get("findings", [])
    ]
    _require(result.get("finding_refs") == expected_refs, "Finding Set refs mismatch")
    ids = [item["finding_id"] for item in expected_refs]
    _require(len(ids) == len(set(ids)), "Duplicate Finding id")
    validated_findings = [
        validate_finding(
            item,
            critic_run_id=str(result.get("critic_run_id", "")),
            candidate=validated_candidate,
            evidence_catalog=evidence_catalog,
        )
        for item in result.get("findings", [])
    ]
    _require(validated_findings == result.get("findings", []), "Finding Set embedded Finding mismatch")
    _require(canonical_hash(result) == expected, "Finding Set hash mismatch")
    result["finding_set_hash"] = expected
    return result


def create_critic_run(value: Mapping[str, Any], finding_set: Mapping[str, Any]) -> dict[str, Any]:
    run = copy.deepcopy(dict(value))
    run.setdefault("schema_version", "AIPE_M2_PRODUCT_CRITIC_RUN_V1")
    run.setdefault("authority_class", "NON_AUTHORITATIVE_REVIEW_EXECUTION")
    run.setdefault("activation_state", "NOT_ACTIVE")
    run["finding_set_hash"] = finding_set["finding_set_hash"]
    _require(run["authority_class"] == "NON_AUTHORITATIVE_REVIEW_EXECUTION", "Critic Run cannot become Authority")
    _require(run["activation_state"] == "NOT_ACTIVE", "Critic Run cannot activate Product")
    _require(run.get("status") == "PASS", "Only successful Critic Runs may be published")
    run["critic_run_hash"] = canonical_hash(run)
    return run
