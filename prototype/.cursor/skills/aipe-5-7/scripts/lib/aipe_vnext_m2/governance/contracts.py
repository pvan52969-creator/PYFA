"""Immutable contracts for the R2 Machine Guardrail.

The contracts carry authority and evidence only.  They intentionally have no
Candidate write port, decision promotion operation, or Product solution fields.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence

import jsonschema
import yaml

from aipe_vnext_m2.product.contracts import (
    content_hash,
    validate_candidate_artifact,
    validate_commit_receipt,
    validate_delta,
    validate_lineage,
)

from .policy import resolve_guardrail_policy
from .repository_binding import (
    TrustedCandidateRepositoryBinding,
    validate_trusted_repository_binding,
)


class GuardrailContractError(ValueError):
    pass


class GuardrailDecision(str, Enum):
    PASS = "PASS"
    BLOCK = "BLOCK"
    CONFLICT = "CONFLICT"
    REQUIRES_DECISION = "REQUIRES_DECISION"


class GuardrailResponsibility(str, Enum):
    SOURCE = "SOURCE"
    REFERENCE = "REFERENCE"
    DECISION = "DECISION"
    PERMISSION = "PERMISSION"
    DATA_SCOPE = "DATA_SCOPE"
    LIFECYCLE = "LIFECYCLE"
    ACTION_EXECUTABILITY = "ACTION_EXECUTABILITY"
    CAPABILITY = "CAPABILITY"
    CROSS_APPLICATION = "CROSS_APPLICATION"
    VERSION = "VERSION"
    CANDIDATE_STATE = "CANDIDATE_STATE"


@dataclass(frozen=True)
class GuardrailFinding:
    guardrail_id: str
    responsibility: str
    decision: GuardrailDecision
    reason_code: str
    affected_delta_items: tuple[str, ...]
    authority_refs: tuple[str, ...]
    evidence_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "guardrail_id": self.guardrail_id,
            "responsibility": self.responsibility,
            "decision": self.decision.value,
            "reason_code": self.reason_code,
            "affected_delta_items": list(self.affected_delta_items),
            "authority_refs": list(self.authority_refs),
            "evidence_refs": list(self.evidence_refs),
        }


@dataclass(frozen=True)
class ResponsibilityEvaluation:
    guardrail_id: str
    responsibility: str
    decision: GuardrailDecision
    findings: tuple[GuardrailFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "guardrail_id": self.guardrail_id,
            "responsibility": self.responsibility,
            "decision": self.decision.value,
            "findings": [item.to_dict() for item in self.findings],
        }


@dataclass(frozen=True)
class GuardrailEvaluation:
    verdict_ref: str
    decision: GuardrailDecision
    candidate_id: str
    base_candidate_version: int
    delta_id: str
    delta_content_hash: str
    guardrail_policy_identity: str
    guardrail_policy_version: str
    guardrail_policy_hash: str
    authority_snapshot_identity: str
    authority_snapshot_version: str
    authority_snapshot_hash: str
    responsibility_results: tuple[ResponsibilityEvaluation, ...]
    derived_claims: tuple[Mapping[str, Any], ...]
    required_responsibilities: tuple[str, ...]
    evaluated_responsibilities: tuple[str, ...]
    coverage_status: str
    uncovered_claims: tuple[Mapping[str, Any], ...]
    coverage_evidence_hash: str
    shadow_execution_id: str = "M2_R2_SHADOW_EVALUATION"
    authority_view_id: str | None = None
    authority_view_hash: str | None = None
    authority_evaluation_binding_id: str | None = None
    authority_evaluation_binding_hash: str | None = None
    repository_binding_id: str | None = None
    repository_binding_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the full V1 evidence contract, including R1 Committer aliases."""
        result = {
            "schema_version": "AIPE_M2_GUARDRAIL_VERDICT_V1",
            "verdict_ref": self.verdict_ref,
            "verdict": self.decision.value,
            "candidate_id": self.candidate_id,
            "base_candidate_id": self.candidate_id,
            "base_candidate_version": self.base_candidate_version,
            "delta_id": self.delta_id,
            "delta_hash": self.delta_content_hash,
            "delta_content_hash": self.delta_content_hash,
            "guardrail_policy_identity": self.guardrail_policy_identity,
            "guardrail_policy_version": self.guardrail_policy_version,
            "guardrail_policy_hash": self.guardrail_policy_hash,
            "authority_snapshot_identity": self.authority_snapshot_identity,
            "authority_snapshot_version": self.authority_snapshot_version,
            "authority_snapshot_hash": self.authority_snapshot_hash,
            "responsibility_results": [item.to_dict() for item in self.responsibility_results],
            "derived_claims": copy.deepcopy(list(self.derived_claims)),
            "required_responsibilities": list(self.required_responsibilities),
            "evaluated_responsibilities": list(self.evaluated_responsibilities),
            "coverage_status": self.coverage_status,
            "uncovered_claims": copy.deepcopy(list(self.uncovered_claims)),
            "coverage_evidence_hash": self.coverage_evidence_hash,
            "shadow_execution_id": self.shadow_execution_id,
        }
        if self.authority_view_id is not None:
            result["authority_view_id"] = self.authority_view_id
            result["authority_view_hash"] = self.authority_view_hash
        if self.authority_evaluation_binding_id is not None:
            result["authority_evaluation_binding_id"] = self.authority_evaluation_binding_id
            result["authority_evaluation_binding_hash"] = self.authority_evaluation_binding_hash
            result["repository_binding_id"] = self.repository_binding_id
            result["repository_binding_hash"] = self.repository_binding_hash
        return result


_AUTHORITY_SCHEMA_PATH = (
    Path(__file__).resolve().parents[4] / "contracts/schemas/AIPE_M2_AUTHORITY_SNAPSHOT_V1.yaml"
)
_AUTHORITY_VIEW_SCHEMA_PATH = (
    Path(__file__).resolve().parents[4] / "contracts/schemas/AIPE_M2_AUTHORITY_VIEW_V1.yaml"
)
_EVALUATION_BINDING_SCHEMA_PATH = (
    Path(__file__).resolve().parents[4]
    / "contracts/schemas/AIPE_M2_AUTHORITY_EVALUATION_BINDING_V1.yaml"
)


def _authority_schema() -> Mapping[str, Any]:
    value = yaml.safe_load(_AUTHORITY_SCHEMA_PATH.read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise GuardrailContractError("Authority Snapshot schema must be a mapping")
    return value


def _load_schema(path: Path, label: str) -> Mapping[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise GuardrailContractError(f"{label} schema must be a mapping")
    return value


def _validate_schema(
    value: Mapping[str, Any], path: Path, hash_field: str, label: str, *, creating: bool
) -> None:
    artifact = copy.deepcopy(dict(value))
    if creating:
        artifact[hash_field] = "0" * 64
    errors = sorted(
        jsonschema.Draft202012Validator(_load_schema(path, label)).iter_errors(artifact),
        key=lambda item: tuple(str(part) for part in item.absolute_path),
    )
    if errors:
        location = ".".join(str(part) for part in errors[0].absolute_path) or "$"
        raise GuardrailContractError(f"{label} schema invalid at {location}")


def _validate_authority_schema(value: Mapping[str, Any], *, creating: bool) -> None:
    artifact = copy.deepcopy(dict(value))
    if creating:
        artifact["authority_snapshot_hash"] = "0" * 64
    errors = sorted(
        jsonschema.Draft202012Validator(_authority_schema()).iter_errors(artifact),
        key=lambda item: tuple(str(part) for part in item.absolute_path),
    )
    if errors:
        path = ".".join(str(part) for part in errors[0].absolute_path) or "$"
        raise GuardrailContractError(f"Authority Snapshot schema invalid at {path}")


def create_authority_snapshot(value: Mapping[str, Any]) -> dict[str, Any]:
    snapshot = copy.deepcopy(dict(value))
    snapshot.setdefault("schema_version", "AIPE_M2_AUTHORITY_SNAPSHOT_V1")
    snapshot.pop("authority_snapshot_hash", None)
    policy = resolve_guardrail_policy()
    expected_policy = {
        "policy_identity": policy.policy_identity,
        "policy_version": policy.policy_version,
        "policy_hash": policy.policy_hash,
    }
    for field, expected in expected_policy.items():
        if field in snapshot and snapshot[field] != expected:
            raise GuardrailContractError(f"Authority Snapshot {field} is not the resolved policy")
        snapshot[field] = expected
    normalized = _normalize_authority_snapshot(snapshot, creating=True)
    normalized["authority_snapshot_hash"] = content_hash(normalized)
    return normalized


def validate_authority_snapshot(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise GuardrailContractError("Authority snapshot must be a mapping")
    _validate_authority_schema(value, creating=False)
    expected = value.get("authority_snapshot_hash")
    if not isinstance(expected, str) or len(expected) != 64:
        raise GuardrailContractError("Authority snapshot hash is missing")
    snapshot = copy.deepcopy(dict(value))
    snapshot.pop("authority_snapshot_hash", None)
    normalized = _normalize_authority_snapshot(snapshot, creating=False)
    if content_hash(normalized) != expected:
        raise GuardrailContractError("Authority snapshot hash mismatch")
    normalized["authority_snapshot_hash"] = expected
    return normalized


def _normalize_authority_snapshot(value: Mapping[str, Any], *, creating: bool) -> dict[str, Any]:
    required = (
        "schema_version", "snapshot_id", "snapshot_version", "candidate_id",
        "candidate_version", "policy_identity", "policy_version", "policy_hash", "facts",
    )
    missing = [field for field in required if field not in value]
    if missing:
        raise GuardrailContractError(f"Authority snapshot missing: {','.join(missing)}")
    policy = resolve_guardrail_policy()
    expected_policy = {
        "policy_identity": policy.policy_identity,
        "policy_version": policy.policy_version,
        "policy_hash": policy.policy_hash,
    }
    for field, expected in expected_policy.items():
        if value.get(field) != expected:
            raise GuardrailContractError(f"Authority Snapshot {field} mismatch")
    facts = value.get("facts")
    if not isinstance(facts, Sequence) or isinstance(facts, (str, bytes)):
        raise GuardrailContractError("Authority snapshot facts must be a list")
    normalized_facts = []
    seen = set()
    allowed = {item.value for item in GuardrailResponsibility}
    for raw in facts:
        if not isinstance(raw, Mapping):
            raise GuardrailContractError("Authority fact must be a mapping")
        fact = copy.deepcopy(dict(raw))
        for field in ("fact_id", "responsibility", "subject_ref", "authority_ref"):
            if not isinstance(fact.get(field), str) or not fact[field]:
                raise GuardrailContractError(f"Authority fact {field} is required")
        if fact["responsibility"] not in allowed:
            raise GuardrailContractError(f"Unknown authority responsibility: {fact['responsibility']}")
        if fact["fact_id"] in seen:
            raise GuardrailContractError(f"Duplicate authority fact: {fact['fact_id']}")
        seen.add(fact["fact_id"])
        fact.setdefault("status", "ACTIVE")
        fact.setdefault("effect", "ALLOW")
        responsibility = fact["responsibility"]
        if responsibility in {"PERMISSION", "DATA_SCOPE", "LIFECYCLE"} \
                and fact["effect"] == "ALLOW" and not fact.get("allowed_values"):
            raise GuardrailContractError(f"{responsibility} ALLOW fact requires allowed_values")
        if responsibility == "CAPABILITY" and fact["effect"] == "ALLOW" \
                and not fact.get("capability_status"):
            raise GuardrailContractError("CAPABILITY ALLOW fact requires capability_status")
        if responsibility == "CROSS_APPLICATION" and fact["effect"] == "ALLOW" \
                and not fact.get("allowed_pairs"):
            raise GuardrailContractError("CROSS_APPLICATION ALLOW fact requires allowed_pairs")
        normalized_facts.append(fact)
    result = copy.deepcopy(dict(value))
    result["facts"] = sorted(normalized_facts, key=lambda item: item["fact_id"])
    # Normalization always operates on the unhashed payload. Full validation of
    # a persisted snapshot (including its hash field) happens before this call.
    _validate_authority_schema(result, creating=True)
    return result


def create_authority_view(
    value: Mapping[str, Any], source_snapshot_value: Mapping[str, Any]
) -> dict[str, Any]:
    """Create a non-authoritative, exact-subset projection of one Snapshot."""
    source = validate_authority_snapshot(source_snapshot_value)
    view = copy.deepcopy(dict(value))
    view.setdefault("schema_version", "AIPE_M2_AUTHORITY_VIEW_V1")
    view.setdefault("authority_class", "NON_AUTHORITATIVE_PROJECTION")
    view.pop("view_hash", None)
    normalized = _normalize_authority_view(view, source, creating=True)
    normalized["view_hash"] = content_hash(normalized)
    return normalized


def validate_authority_view(
    value: Mapping[str, Any], source_snapshot_value: Mapping[str, Any]
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise GuardrailContractError("Authority View must be a mapping")
    source = validate_authority_snapshot(source_snapshot_value)
    _validate_schema(
        value, _AUTHORITY_VIEW_SCHEMA_PATH, "view_hash", "Authority View", creating=False
    )
    expected = value.get("view_hash")
    view = copy.deepcopy(dict(value))
    view.pop("view_hash", None)
    normalized = _normalize_authority_view(view, source, creating=False)
    if content_hash(normalized) != expected:
        raise GuardrailContractError("Authority View hash mismatch")
    normalized["view_hash"] = expected
    return normalized


def _normalize_authority_view(
    value: Mapping[str, Any], source: Mapping[str, Any], *, creating: bool
) -> dict[str, Any]:
    expected_source = {
        "source_snapshot_id": source["snapshot_id"],
        "source_snapshot_version": source["snapshot_version"],
        "source_snapshot_hash": source["authority_snapshot_hash"],
    }
    result = copy.deepcopy(dict(value))
    for field, expected in expected_source.items():
        if field in result and result[field] != expected:
            raise GuardrailContractError(f"Authority View {field} mismatch")
        result[field] = expected
    if result.get("authority_class") != "NON_AUTHORITATIVE_PROJECTION":
        raise GuardrailContractError("Authority View cannot become Authority")
    refs = result.get("selected_authority_refs")
    if not isinstance(refs, Sequence) or isinstance(refs, (str, bytes)):
        raise GuardrailContractError("Authority View selected_authority_refs must be a list")
    if any(not isinstance(item, str) or not item for item in refs) or len(refs) != len(set(refs)):
        raise GuardrailContractError("Authority View selected_authority_refs invalid")
    source_facts = {item["fact_id"]: copy.deepcopy(item) for item in source["facts"]}
    unknown = sorted(set(refs) - set(source_facts))
    if unknown:
        raise GuardrailContractError(f"Authority View contains unknown authority: {unknown[0]}")
    exact_projection = [source_facts[item] for item in sorted(refs)]
    supplied = result.get("projected_facts")
    if supplied is not None and supplied != exact_projection:
        raise GuardrailContractError("Authority View cannot add or mutate Authority")
    result["selected_authority_refs"] = sorted(refs)
    result["projected_facts"] = exact_projection
    _validate_schema(
        result, _AUTHORITY_VIEW_SCHEMA_PATH, "view_hash", "Authority View", creating=True
    )
    return result


def create_authority_evaluation_binding(
    value: Mapping[str, Any],
    source_snapshot_value: Mapping[str, Any],
    candidate_value: Mapping[str, Any],
    delta_value: Mapping[str, Any],
    *,
    repository_binding: TrustedCandidateRepositoryBinding,
) -> dict[str, Any]:
    binding = copy.deepcopy(dict(value))
    binding.setdefault("schema_version", "AIPE_M2_AUTHORITY_EVALUATION_BINDING_V1")
    binding.pop("binding_hash", None)
    trusted_repository_binding = _require_trusted_repository_binding(repository_binding)
    normalized = _normalize_evaluation_binding(
        binding,
        validate_authority_snapshot(source_snapshot_value),
        validate_candidate_artifact(candidate_value),
        validate_delta(delta_value),
        str(binding.get("shadow_execution_id", "")),
        trusted_repository_binding,
    )
    _verify_evaluation_binding_repository(normalized, trusted_repository_binding)
    normalized["binding_hash"] = content_hash(normalized)
    return normalized


def validate_authority_evaluation_binding(
    value: Mapping[str, Any],
    source_snapshot_value: Mapping[str, Any],
    candidate_value: Mapping[str, Any],
    delta_value: Mapping[str, Any],
    shadow_execution_id: str,
    *,
    repository_binding: TrustedCandidateRepositoryBinding,
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise GuardrailContractError("Authority Evaluation Binding must be a mapping")
    _validate_schema(
        value,
        _EVALUATION_BINDING_SCHEMA_PATH,
        "binding_hash",
        "Authority Evaluation Binding",
        creating=False,
    )
    expected = value.get("binding_hash")
    binding = copy.deepcopy(dict(value))
    binding.pop("binding_hash", None)
    trusted_repository_binding = _require_trusted_repository_binding(repository_binding)
    normalized = _normalize_evaluation_binding(
        binding,
        validate_authority_snapshot(source_snapshot_value),
        validate_candidate_artifact(candidate_value),
        validate_delta(delta_value),
        shadow_execution_id,
        trusted_repository_binding,
    )
    _verify_evaluation_binding_repository(normalized, trusted_repository_binding)
    if content_hash(normalized) != expected:
        raise GuardrailContractError("Authority Evaluation Binding hash mismatch")
    normalized["binding_hash"] = expected
    return normalized


def _require_trusted_repository_binding(
    value: Any,
) -> TrustedCandidateRepositoryBinding:
    try:
        return validate_trusted_repository_binding(value)
    except (TypeError, ValueError) as exc:
        raise GuardrailContractError(
            "Authority Evaluation Binding trusted repository resolver unavailable"
        ) from exc


def _verify_evaluation_binding_repository(
    binding: Mapping[str, Any], repository_binding: TrustedCandidateRepositoryBinding
) -> None:
    trusted = validate_trusted_repository_binding(repository_binding)
    if (
        binding.get("repository_binding_id") != trusted.binding_id
        or binding.get("repository_binding_hash") != trusted.binding_hash
    ):
        raise GuardrailContractError("EVALUATION_BINDING_REPOSITORY_MISMATCH: binding identity")
    resolver = getattr(trusted.repository, "resolve_evaluation_binding_closure", None)
    if not callable(resolver):
        raise GuardrailContractError("EVALUATION_BINDING_REPOSITORY_MISMATCH: resolver unavailable")
    try:
        canonical = resolver(
            str(binding["subject_candidate_id"]),
            int(binding["base_candidate_version"]),
            int(binding["subject_candidate_version"]),
            str(binding["shadow_execution_id"]),
        )
    except Exception as error:
        raise GuardrailContractError(
            f"EVALUATION_BINDING_REPOSITORY_MISMATCH: {error}"
        ) from error
    candidate = canonical.get("candidate") if isinstance(canonical, Mapping) else None
    steps = canonical.get("lineage_steps") if isinstance(canonical, Mapping) else None
    if not isinstance(candidate, Mapping) or not isinstance(steps, Sequence):
        raise GuardrailContractError("EVALUATION_BINDING_REPOSITORY_MISMATCH: invalid closure")
    expected_candidate = (
        binding["subject_candidate_id"],
        binding["subject_candidate_version"],
        binding["subject_candidate_hash"],
    )
    actual_candidate = (
        candidate.get("candidate_id"),
        candidate.get("candidate_version"),
        candidate.get("candidate_hash"),
    )
    if actual_candidate != expected_candidate or list(steps) != list(binding["lineage_steps"]):
        raise GuardrailContractError("EVALUATION_BINDING_REPOSITORY_MISMATCH: canonical artifacts differ")


def _normalize_evaluation_binding(
    value: Mapping[str, Any],
    source: Mapping[str, Any],
    candidate: Mapping[str, Any],
    delta: Mapping[str, Any],
    shadow_execution_id: str,
    repository_binding: TrustedCandidateRepositoryBinding,
) -> dict[str, Any]:
    source_execution = source.get("shadow_execution_id")
    if not source_execution or source_execution != shadow_execution_id:
        raise GuardrailContractError("Authority Snapshot execution binding mismatch")
    expected = {
        "source_snapshot_id": source["snapshot_id"],
        "source_snapshot_hash": source["authority_snapshot_hash"],
        "subject_candidate_id": candidate["candidate_id"],
        "subject_candidate_version": candidate["candidate_version"],
        "subject_candidate_hash": candidate["candidate_hash"],
        "base_candidate_version": source["candidate_version"],
        "delta_id": delta["delta_id"],
        "delta_hash": delta["delta_hash"],
        "shadow_execution_id": shadow_execution_id,
        "repository_binding_id": repository_binding.binding_id,
        "repository_binding_hash": repository_binding.binding_hash,
    }
    result = copy.deepcopy(dict(value))
    for field, required in expected.items():
        if field in result and result[field] != required:
            raise GuardrailContractError(f"Authority Evaluation Binding {field} mismatch")
        result[field] = required
    if source["candidate_id"] != candidate["candidate_id"]:
        raise GuardrailContractError("Authority Evaluation Binding cross-candidate reuse")
    if candidate["candidate_version"] < source["candidate_version"]:
        raise GuardrailContractError("Authority Evaluation Binding stale Candidate lineage")
    steps = result.get("lineage_steps")
    if not isinstance(steps, Sequence) or isinstance(steps, (str, bytes)):
        raise GuardrailContractError("Authority Evaluation Binding lineage_steps must be a list")
    normalized_steps = []
    expected_versions = list(range(source["candidate_version"] + 1, candidate["candidate_version"] + 1))
    if [item.get("candidate_version") for item in steps if isinstance(item, Mapping)] != expected_versions \
            or len(steps) != len(expected_versions):
        raise GuardrailContractError("Authority Evaluation Binding lineage is incomplete or stale")
    try:
        for version, raw in zip(expected_versions, steps):
            if not isinstance(raw, Mapping):
                raise GuardrailContractError("Authority Evaluation Binding lineage step invalid")
            lineage = validate_lineage(raw.get("lineage"))
            receipt = validate_commit_receipt(raw.get("receipt"))
            checks = (
                raw.get("candidate_version") == version,
                raw.get("candidate_hash") == receipt["candidate_hash"],
                lineage["candidate_id"] == candidate["candidate_id"],
                lineage["candidate_version"] == version,
                lineage["previous_version"] == version - 1,
                lineage["base_version"] == version - 1,
                lineage["sequence"] == version,
                receipt["candidate_id"] == candidate["candidate_id"],
                receipt["candidate_version"] == version,
                receipt["base_candidate_version"] == version - 1,
                receipt["delta_id"] == lineage["delta_id"],
                receipt["delta_hash"] == lineage["delta_hash"],
                receipt["shadow_execution_id"] == shadow_execution_id,
            )
            if not all(checks):
                raise GuardrailContractError("Authority Evaluation Binding lineage step mismatch")
            normalized_steps.append({
                "candidate_version": version,
                "candidate_hash": receipt["candidate_hash"],
                "lineage": lineage,
                "receipt": receipt,
            })
    except GuardrailContractError:
        raise
    except (TypeError, ValueError, RuntimeError) as error:
        raise GuardrailContractError("Authority Evaluation Binding lineage artifact invalid") from error
    if normalized_steps and normalized_steps[-1]["candidate_hash"] != candidate["candidate_hash"]:
        raise GuardrailContractError("Authority Evaluation Binding does not reach Candidate")
    result["lineage_steps"] = normalized_steps
    _validate_schema(
        result,
        _EVALUATION_BINDING_SCHEMA_PATH,
        "binding_hash",
        "Authority Evaluation Binding",
        creating=True,
    )
    return result
