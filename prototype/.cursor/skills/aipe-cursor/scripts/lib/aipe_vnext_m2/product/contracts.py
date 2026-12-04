"""R1 Candidate, Delta and Guardrail-reference contracts.

This module validates structure and authority bindings.  It deliberately has no
Product generator, reviewer, critic or real Guardrail evaluator.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, MutableMapping, Sequence

import jsonschema
import yaml

from .errors import (
    ARTIFACT_INTEGRITY_VIOLATION,
    CandidateError,
    GUARDRAIL_NOT_PASS,
    INVALID_DELTA,
    INVALID_MATURITY_TRANSITION,
    TRACE_REFERENCE_INVALID,
)


class CandidateMaturity(str, Enum):
    FORMING = "FORMING"
    INTENT_ACCEPTED = "INTENT_ACCEPTED"
    DIRECTION_ACCEPTED = "DIRECTION_ACCEPTED"
    FULL_PRODUCT_CANDIDATE = "FULL_PRODUCT_CANDIDATE"


class GuardrailVerdict(str, Enum):
    PASS = "PASS"
    BLOCK = "BLOCK"
    CONFLICT = "CONFLICT"
    REQUIRES_DECISION = "REQUIRES_DECISION"


MATURITY_TRANSITIONS = {
    CandidateMaturity.FORMING.value: CandidateMaturity.INTENT_ACCEPTED.value,
    CandidateMaturity.INTENT_ACCEPTED.value: CandidateMaturity.DIRECTION_ACCEPTED.value,
    CandidateMaturity.DIRECTION_ACCEPTED.value: CandidateMaturity.FULL_PRODUCT_CANDIDATE.value,
}

ENTITY_COLLECTIONS = {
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

REFERENCE_COLLECTIONS = {
    "decisions": {"ACCEPTED_DECISION", "INFERRED_DECISION"},
    "assumptions": {"WORKING_ASSUMPTION"},
    "prototype_refs": None,
    "finding_refs": None,
    "traceability_refs": None,
    "product_capability_refs": {"PRODUCT_CAPABILITY_STATE"},
    "execution_capability_refs": {"EXECUTION_CAPABILITY_STATE"},
}

TOP_LEVEL_SECTIONS = (
    "intent",
    "scope",
    *ENTITY_COLLECTIONS.keys(),
    *REFERENCE_COLLECTIONS.keys(),
)

_ID_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*(?:::[A-Z0-9_]+)*$")
_SENSITIVE_KEY_TOKEN_SEQUENCES = {
    ("password",),
    ("passwd",),
    ("secret",),
    ("credential",),
    ("token",),
    ("apikey",),
    ("client", "secret"),
    ("access", "token"),
    ("refresh", "token"),
    ("api", "key"),
    ("private", "key"),
}
_HASH_PATTERN = re.compile(r"^[a-f0-9]{64}$")
_SCHEMA_ROOT = Path(__file__).resolve().parents[4] / "contracts/schemas"
_CANDIDATE_SCHEMA = "AIPE_M2_PRODUCT_CANDIDATE_V1.yaml"
_DELTA_SCHEMA = "AIPE_M2_PRODUCT_CANDIDATE_DELTA_V1.yaml"
_RECEIPT_SCHEMA = "AIPE_M2_CANDIDATE_COMMIT_RECEIPT_V1.yaml"
_LINEAGE_SCHEMA = "AIPE_M2_CANDIDATE_LINEAGE_V1.yaml"


def canonical_bytes(value: Mapping[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def content_hash(value: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


@lru_cache(maxsize=None)
def _schema_contract(name: str) -> Mapping[str, Any]:
    schema = yaml.safe_load((_SCHEMA_ROOT / name).read_text(encoding="utf-8"))
    if not isinstance(schema, Mapping):
        raise RuntimeError(f"Invalid shipped schema: {name}")
    return schema


def _validate_top_level_contract(
    value: Mapping[str, Any],
    schema_name: str,
    hash_field: str,
    error_code: str,
) -> None:
    schema = _schema_contract(schema_name)
    properties = set(schema.get("properties", {}))
    required = set(schema.get("required", ())) - {hash_field}
    unknown = sorted(set(value) - properties) if schema.get("additionalProperties") is False else []
    missing = sorted(required - set(value))
    if unknown:
        raise CandidateError(error_code, f"{schema_name} unknown fields: {','.join(unknown)}")
    if missing:
        raise CandidateError(error_code, f"{schema_name} missing fields: {','.join(missing)}")


def _validate_shipped_schema(
    value: Mapping[str, Any],
    schema_name: str,
    hash_field: str,
    error_code: str,
) -> None:
    artifact = copy.deepcopy(dict(value))
    artifact.setdefault(hash_field, "0" * 64)
    errors = sorted(
        jsonschema.Draft202012Validator(_schema_contract(schema_name)).iter_errors(artifact),
        key=lambda item: tuple(str(part) for part in item.absolute_path),
    )
    if errors:
        path = ".".join(str(part) for part in errors[0].absolute_path) or "$"
        raise CandidateError(error_code, f"{schema_name} schema validation failed at {path}")


def _without_hash(value: Mapping[str, Any], field: str) -> Dict[str, Any]:
    result = copy.deepcopy(dict(value))
    result.pop(field, None)
    return result


def _semantic_key_tokens(value: Any) -> tuple:
    text = str(value)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return tuple(re.findall(r"[a-z0-9]+", text.casefold()))


def _validate_no_sensitive_payload(value: Any, path: str = "$") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if _semantic_key_tokens(key) in _SENSITIVE_KEY_TOKEN_SEQUENCES:
                raise CandidateError(INVALID_DELTA, f"sensitive payload key at {path}.{key}")
            _validate_no_sensitive_payload(item, f"{path}.{key}")
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, item in enumerate(value):
            _validate_no_sensitive_payload(item, f"{path}[{index}]")


def _machine_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID_PATTERN.fullmatch(value):
        raise CandidateError(INVALID_DELTA, f"{field} must be a canonical machine id")
    return value


def _normalize_alias(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def normalize_entity(entity: Mapping[str, Any], id_field: str) -> Dict[str, Any]:
    result = copy.deepcopy(dict(entity))
    entity_id = _machine_id(result.get(id_field), id_field)
    human_label = result.get("human_label")
    if not isinstance(human_label, str) or not human_label.strip():
        raise CandidateError(INVALID_DELTA, f"{entity_id} requires human_label")
    aliases = result.get("aliases", [])
    source_refs = result.get("source_refs", [])
    if not isinstance(aliases, list) or not all(isinstance(item, str) and item.strip() for item in aliases):
        raise CandidateError(INVALID_DELTA, f"{entity_id} aliases must be strings")
    if not isinstance(source_refs, list):
        raise CandidateError(INVALID_DELTA, f"{entity_id} source_refs must be a list")
    result[id_field] = entity_id
    result["human_label"] = human_label.strip()
    result["aliases"] = sorted(set(item.strip() for item in aliases), key=lambda item: item.casefold())
    result["source_refs"] = copy.deepcopy(source_refs)
    return result


def normalize_collection(value: Any, id_field: str) -> Dict[str, Dict[str, Any]]:
    if value is None:
        value = {}
    if isinstance(value, list):
        items = value
    elif isinstance(value, Mapping):
        items = list(value.values())
    else:
        raise CandidateError(INVALID_DELTA, f"{id_field} collection must be a mapping or list")
    result: Dict[str, Dict[str, Any]] = {}
    aliases: Dict[str, str] = {}
    for raw in items:
        if not isinstance(raw, Mapping):
            raise CandidateError(INVALID_DELTA, f"{id_field} entity must be a mapping")
        entity = normalize_entity(raw, id_field)
        entity_id = entity[id_field]
        if entity_id in result:
            raise CandidateError(INVALID_DELTA, f"duplicate entity {entity_id}")
        identity_terms = [entity_id, entity["human_label"], *entity["aliases"]]
        for term in identity_terms:
            key = _normalize_alias(term)
            owner = aliases.get(key)
            if owner is not None and owner != entity_id:
                raise CandidateError(INVALID_DELTA, f"identity alias collision {term}: {owner}/{entity_id}")
            aliases[key] = entity_id
        result[entity_id] = entity
    return dict(sorted(result.items()))


def validate_references(values: Any, allowed_types: Any = None) -> list:
    if values is None:
        return []
    if not isinstance(values, list):
        raise CandidateError(TRACE_REFERENCE_INVALID, "reference collection must be a list")
    result = []
    seen = set()
    for value in values:
        if not isinstance(value, Mapping):
            raise CandidateError(TRACE_REFERENCE_INVALID, "reference must be a mapping")
        reference = copy.deepcopy(dict(value))
        ref_id = reference.get("ref_id")
        ref_type = reference.get("ref_type")
        if not isinstance(ref_id, str) or not ref_id.strip():
            raise CandidateError(TRACE_REFERENCE_INVALID, "ref_id is required")
        if not isinstance(ref_type, str) or not ref_type.strip():
            raise CandidateError(TRACE_REFERENCE_INVALID, f"ref_type is required for {ref_id}")
        if allowed_types is not None and ref_type not in allowed_types:
            raise CandidateError(TRACE_REFERENCE_INVALID, f"unsupported reference type {ref_type}")
        identity = (ref_type, ref_id)
        if identity in seen:
            continue
        seen.add(identity)
        result.append(reference)
    return sorted(result, key=lambda item: (item["ref_type"], item["ref_id"]))


def create_candidate(candidate_id: str, metadata: Mapping[str, Any], content: Mapping[str, Any]) -> Dict[str, Any]:
    _machine_id(candidate_id, "candidate_id")
    candidate: Dict[str, Any] = {
        "schema_version": "AIPE_PRODUCT_CANDIDATE_V1",
        "candidate_id": candidate_id,
        "candidate_version": 1,
        "maturity": CandidateMaturity.FORMING.value,
        "metadata": copy.deepcopy(dict(metadata)),
        "parent_version": None,
        "committed_delta_id": None,
        "committed_delta_hash": None,
    }
    for section in TOP_LEVEL_SECTIONS:
        candidate[section] = copy.deepcopy(content.get(section, {} if section in ENTITY_COLLECTIONS else []))
    candidate["intent"] = copy.deepcopy(content.get("intent", {}))
    candidate["scope"] = copy.deepcopy(content.get("scope", {}))
    normalized = validate_candidate(candidate)
    normalized["candidate_hash"] = content_hash(normalized)
    return normalized


def validate_candidate(value: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CandidateError(INVALID_DELTA, "Candidate must be a mapping")
    _validate_top_level_contract(value, _CANDIDATE_SCHEMA, "candidate_hash", INVALID_DELTA)
    candidate = _without_hash(value, "candidate_hash")
    if candidate.get("schema_version") != "AIPE_PRODUCT_CANDIDATE_V1":
        raise CandidateError(INVALID_DELTA, "candidate schema_version mismatch")
    _machine_id(candidate.get("candidate_id"), "candidate_id")
    if not isinstance(candidate.get("candidate_version"), int) or candidate["candidate_version"] < 1:
        raise CandidateError(INVALID_DELTA, "candidate_version must be a positive integer")
    if candidate.get("maturity") not in {item.value for item in CandidateMaturity}:
        raise CandidateError(INVALID_DELTA, "unsupported Candidate maturity")
    if not isinstance(candidate.get("metadata"), Mapping):
        raise CandidateError(INVALID_DELTA, "metadata must be a mapping")
    if not isinstance(candidate.get("intent", {}), Mapping) or not isinstance(candidate.get("scope", {}), Mapping):
        raise CandidateError(INVALID_DELTA, "intent and scope must be mappings")
    for collection, id_field in ENTITY_COLLECTIONS.items():
        candidate[collection] = normalize_collection(candidate.get(collection, {}), id_field)
    for collection, allowed_types in REFERENCE_COLLECTIONS.items():
        candidate[collection] = validate_references(candidate.get(collection, []), allowed_types)
    _validate_no_sensitive_payload(candidate)
    _validate_shipped_schema(candidate, _CANDIDATE_SCHEMA, "candidate_hash", INVALID_DELTA)
    return candidate


def validate_candidate_artifact(value: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Candidate artifact must be a mapping")
    expected_hash = value.get("candidate_hash")
    if not isinstance(expected_hash, str) or not _HASH_PATTERN.fullmatch(expected_hash):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Candidate hash is missing or invalid")
    normalized = validate_candidate(value)
    if content_hash(normalized) != expected_hash:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "immutable Candidate hash mismatch")
    normalized["candidate_hash"] = expected_hash
    return normalized


def _require_string_list(value: Any, field: str) -> list:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise CandidateError(INVALID_DELTA, f"{field} must be a list of non-empty strings")
    return copy.deepcopy(value)


def _normalize_delta_structure(value: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CandidateError(INVALID_DELTA, "Delta must be a mapping")
    _validate_top_level_contract(value, _DELTA_SCHEMA, "delta_hash", INVALID_DELTA)
    delta = _without_hash(value, "delta_hash")
    if delta.get("schema_version") != "AIPE_PRODUCT_CANDIDATE_DELTA_V1":
        raise CandidateError(INVALID_DELTA, "delta schema_version mismatch")
    required = (
        "delta_id", "base_candidate_id", "base_candidate_version", "producer_identity",
        "scope", "additions", "modifications", "removals", "decision_dependencies",
        "assumption_dependencies", "capability_dependencies", "authority_refs",
        "affected_entities", "expected_downstream_impact", "trace_refs", "rationale_summary",
    )
    missing = [field for field in required if field not in delta]
    if missing:
        raise CandidateError(INVALID_DELTA, f"missing fields: {','.join(missing)}")
    _machine_id(delta.get("delta_id"), "delta_id")
    _machine_id(delta.get("base_candidate_id"), "base_candidate_id")
    if not isinstance(delta.get("base_candidate_version"), int) or isinstance(delta["base_candidate_version"], bool) \
            or delta["base_candidate_version"] < 1:
        raise CandidateError(INVALID_DELTA, "base_candidate_version must be positive")
    if not isinstance(delta.get("producer_identity"), str) or not delta["producer_identity"].strip():
        raise CandidateError(INVALID_DELTA, "producer_identity is required")
    if not isinstance(delta.get("scope"), Mapping):
        raise CandidateError(INVALID_DELTA, "scope must be a mapping")
    if not isinstance(delta.get("rationale_summary"), str) or not delta["rationale_summary"].strip():
        raise CandidateError(INVALID_DELTA, "rationale_summary is required")
    for operation in ("additions", "modifications", "removals"):
        if not isinstance(delta[operation], list):
            raise CandidateError(INVALID_DELTA, f"{operation} must be a list")
        for change in delta[operation]:
            if not isinstance(change, Mapping) or change.get("collection") not in ENTITY_COLLECTIONS:
                raise CandidateError(INVALID_DELTA, f"invalid {operation} entry")
            if operation == "additions" and not isinstance(change.get("entity"), Mapping):
                raise CandidateError(INVALID_DELTA, "addition requires entity")
            if operation == "modifications" and (
                not isinstance(change.get("entity_id"), str) or not isinstance(change.get("changes"), Mapping)
            ):
                raise CandidateError(INVALID_DELTA, "modification requires entity_id and changes")
            if operation == "removals" and not isinstance(change.get("entity_id"), str):
                raise CandidateError(INVALID_DELTA, "removal requires entity_id")
    delta["decision_dependencies"] = validate_references(
        delta["decision_dependencies"], {"ACCEPTED_DECISION", "INFERRED_DECISION"}
    )
    delta["assumption_dependencies"] = validate_references(
        delta["assumption_dependencies"], {"WORKING_ASSUMPTION"}
    )
    delta["capability_dependencies"] = validate_references(
        delta["capability_dependencies"], {"PRODUCT_CAPABILITY_STATE", "EXECUTION_CAPABILITY_STATE"}
    )
    delta["authority_refs"] = validate_references(delta["authority_refs"])
    delta["trace_refs"] = validate_references(delta["trace_refs"])
    delta["decision_additions"] = validate_references(
        delta.get("decision_additions", []), {"ACCEPTED_DECISION"}
    )
    delta["affected_entities"] = _require_string_list(delta["affected_entities"], "affected_entities")
    delta["expected_downstream_impact"] = _require_string_list(
        delta["expected_downstream_impact"], "expected_downstream_impact"
    )
    transition = delta.get("maturity_transition")
    if transition is not None:
        if not isinstance(transition, Mapping) or transition.get("authorization") not in {
            "SHADOW_TEST_ONLY", "FORMAL_HUMAN_GATE_RECEIPT", "FORMAL_COMPLETION_RECEIPT"
        }:
            raise CandidateError(INVALID_MATURITY_TRANSITION, "maturity transition authorization is invalid")
        source = transition.get("from")
        target = transition.get("to")
        if MATURITY_TRANSITIONS.get(source) != target:
            raise CandidateError(INVALID_MATURITY_TRANSITION, f"{source}->{target}")
    if "claim_provenance" in delta:
        from .provenance import validate_claim_provenance, provisional_records
        try:
            delta["claim_provenance"] = validate_claim_provenance(delta["claim_provenance"])
            provisional_records(delta)
        except ValueError as exc:
            raise CandidateError(INVALID_DELTA, str(exc)) from exc
    _validate_no_sensitive_payload(delta)
    _validate_shipped_schema(delta, _DELTA_SCHEMA, "delta_hash", INVALID_DELTA)
    return delta


def create_delta(value: Mapping[str, Any]) -> Dict[str, Any]:
    if isinstance(value, Mapping) and "delta_hash" in value:
        return validate_delta(value)
    delta = copy.deepcopy(dict(value))
    delta["schema_version"] = "AIPE_PRODUCT_CANDIDATE_DELTA_V1"
    delta = _normalize_delta_structure(delta)
    delta["delta_hash"] = content_hash(_without_hash(delta, "delta_hash"))
    return delta


def validate_delta(value: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Delta artifact must be a mapping")
    expected_hash = value.get("delta_hash")
    if not isinstance(expected_hash, str) or not _HASH_PATTERN.fullmatch(expected_hash):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Delta hash is missing or invalid")
    normalized = _normalize_delta_structure(value)
    if content_hash(normalized) != expected_hash:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "immutable Delta hash mismatch")
    normalized["delta_hash"] = expected_hash
    return normalized


def _validate_hash_field(value: Mapping[str, Any], field: str, *, nullable: bool = False) -> None:
    item = value.get(field)
    if nullable and item is None:
        return
    if not isinstance(item, str) or not _HASH_PATTERN.fullmatch(item):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, f"{field} is missing or invalid")


def _normalize_receipt_structure(value: Mapping[str, Any]) -> Dict[str, Any]:
    _validate_top_level_contract(value, _RECEIPT_SCHEMA, "receipt_hash", ARTIFACT_INTEGRITY_VIOLATION)
    receipt = _without_hash(value, "receipt_hash")
    required = (
        "schema_version", "commit_id", "candidate_id", "candidate_version", "base_candidate_version",
        "delta_id", "delta_hash", "candidate_hash", "guardrail_verdict_ref", "guardrail_binding_hash",
        "idempotency_verdict", "shadow_execution_id",
    )
    if [field for field in required if field not in receipt]:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Receipt required field missing")
    if receipt.get("schema_version") != "AIPE_M2_CANDIDATE_COMMIT_RECEIPT_V1":
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Receipt schema_version mismatch")
    _machine_id(receipt.get("candidate_id"), "candidate_id")
    _machine_id(receipt.get("delta_id"), "delta_id")
    if not isinstance(receipt.get("candidate_version"), int) or isinstance(receipt["candidate_version"], bool) \
            or receipt["candidate_version"] < 2:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Receipt candidate_version invalid")
    if not isinstance(receipt.get("base_candidate_version"), int) or isinstance(receipt["base_candidate_version"], bool) \
            or receipt["base_candidate_version"] < 1:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Receipt base_candidate_version invalid")
    for field in ("commit_id", "guardrail_verdict_ref", "shadow_execution_id"):
        if not isinstance(receipt.get(field), str) or not receipt[field]:
            raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, f"Receipt {field} invalid")
    if receipt.get("idempotency_verdict") not in {"COMMITTED", "IDEMPOTENT_REPLAY"}:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Receipt idempotency verdict invalid")
    for field in ("delta_hash", "candidate_hash", "guardrail_binding_hash"):
        _validate_hash_field(receipt, field)
    _validate_shipped_schema(receipt, _RECEIPT_SCHEMA, "receipt_hash", ARTIFACT_INTEGRITY_VIOLATION)
    return receipt


def create_commit_receipt(value: Mapping[str, Any]) -> Dict[str, Any]:
    receipt = copy.deepcopy(dict(value))
    receipt["schema_version"] = "AIPE_M2_CANDIDATE_COMMIT_RECEIPT_V1"
    receipt = _normalize_receipt_structure(receipt)
    receipt["receipt_hash"] = content_hash(receipt)
    return receipt


def validate_commit_receipt(value: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Receipt artifact must be a mapping")
    expected_hash = value.get("receipt_hash")
    if not isinstance(expected_hash, str) or not _HASH_PATTERN.fullmatch(expected_hash):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Receipt hash is missing or invalid")
    normalized = _normalize_receipt_structure(value)
    if content_hash(normalized) != expected_hash:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "immutable Receipt hash mismatch")
    normalized["receipt_hash"] = expected_hash
    return normalized


def _normalize_lineage_structure(value: Mapping[str, Any]) -> Dict[str, Any]:
    _validate_top_level_contract(value, _LINEAGE_SCHEMA, "lineage_hash", ARTIFACT_INTEGRITY_VIOLATION)
    lineage = _without_hash(value, "lineage_hash")
    required = (
        "schema_version", "candidate_id", "candidate_version", "previous_version", "base_version",
        "delta_id", "delta_hash", "producer_identity", "sequence", "trace_refs",
    )
    if [field for field in required if field not in lineage]:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Lineage required field missing")
    if lineage.get("schema_version") != "AIPE_M2_CANDIDATE_LINEAGE_V1":
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Lineage schema_version mismatch")
    _machine_id(lineage.get("candidate_id"), "candidate_id")
    if not isinstance(lineage.get("candidate_version"), int) or isinstance(lineage["candidate_version"], bool) \
            or lineage["candidate_version"] < 1:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Lineage candidate_version invalid")
    for field in ("previous_version", "base_version"):
        if lineage.get(field) is not None and (
            not isinstance(lineage[field], int) or isinstance(lineage[field], bool) or lineage[field] < 1
        ):
            raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, f"Lineage {field} invalid")
    if lineage.get("delta_id") is not None:
        _machine_id(lineage["delta_id"], "delta_id")
    _validate_hash_field(lineage, "delta_hash", nullable=True)
    if not isinstance(lineage.get("producer_identity"), str) or not lineage["producer_identity"]:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Lineage producer_identity invalid")
    if not isinstance(lineage.get("sequence"), int) or isinstance(lineage["sequence"], bool) \
            or lineage["sequence"] < 1:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Lineage sequence invalid")
    lineage["trace_refs"] = validate_references(lineage["trace_refs"])
    _validate_shipped_schema(lineage, _LINEAGE_SCHEMA, "lineage_hash", ARTIFACT_INTEGRITY_VIOLATION)
    return lineage


def create_lineage(value: Mapping[str, Any]) -> Dict[str, Any]:
    lineage = copy.deepcopy(dict(value))
    lineage["schema_version"] = "AIPE_M2_CANDIDATE_LINEAGE_V1"
    lineage = _normalize_lineage_structure(lineage)
    lineage["lineage_hash"] = content_hash(lineage)
    return lineage


def validate_lineage(value: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Lineage artifact must be a mapping")
    expected_hash = value.get("lineage_hash")
    if not isinstance(expected_hash, str) or not _HASH_PATTERN.fullmatch(expected_hash):
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "Lineage hash is missing or invalid")
    normalized = _normalize_lineage_structure(value)
    if content_hash(normalized) != expected_hash:
        raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, "immutable Lineage hash mismatch")
    normalized["lineage_hash"] = expected_hash
    return normalized


def create_guardrail_verdict_ref(
    value: Mapping[str, Any],
    delta: Mapping[str, Any],
    candidate: Mapping[str, Any] | None = None,
    authority_snapshot: Mapping[str, Any] | None = None,
    authority_evaluation_binding: Mapping[str, Any] | None = None,
    repository_binding: Any | None = None,
) -> Dict[str, Any]:
    from aipe_vnext_m2.governance.contracts import (
        validate_authority_evaluation_binding,
        validate_authority_snapshot,
    )
    from aipe_vnext_m2.governance.coverage import coverage_evidence, derive_hard_claims
    from aipe_vnext_m2.governance.policy import resolve_guardrail_policy
    from aipe_vnext_m2.governance.registry import default_registry

    delta = validate_delta(delta)
    if candidate is None or authority_snapshot is None:
        raise CandidateError(GUARDRAIL_NOT_PASS, "R2 commit authorization context is required")
    base = validate_candidate_artifact(candidate)
    snapshot = validate_authority_snapshot(authority_snapshot)
    verdict = copy.deepcopy(dict(value))
    errors = sorted(
        jsonschema.Draft202012Validator(_schema_contract("AIPE_M2_GUARDRAIL_VERDICT_V1.yaml")).iter_errors(verdict),
        key=lambda item: tuple(str(part) for part in item.absolute_path),
    )
    if errors:
        path = ".".join(str(part) for part in errors[0].absolute_path) or "$"
        raise CandidateError(GUARDRAIL_NOT_PASS, f"Guardrail verdict schema invalid at {path}")
    if verdict.get("verdict") != GuardrailVerdict.PASS.value:
        raise CandidateError(GUARDRAIL_NOT_PASS, str(verdict.get("verdict")))
    policy = resolve_guardrail_policy()
    expected = {
        "candidate_id": base["candidate_id"],
        "base_candidate_id": base["candidate_id"],
        "delta_id": delta["delta_id"],
        "delta_hash": delta["delta_hash"],
        "delta_content_hash": delta["delta_hash"],
        "base_candidate_version": delta["base_candidate_version"],
        "guardrail_policy_identity": policy.policy_identity,
        "guardrail_policy_version": policy.policy_version,
        "guardrail_policy_hash": policy.policy_hash,
        "authority_snapshot_identity": snapshot["snapshot_id"],
        "authority_snapshot_version": snapshot["snapshot_version"],
        "authority_snapshot_hash": snapshot["authority_snapshot_hash"],
    }
    for field, required in expected.items():
        if verdict.get(field) != required:
            raise CandidateError(GUARDRAIL_NOT_PASS, f"verdict binding mismatch: {field}")
    if delta["base_candidate_id"] != base["candidate_id"] \
            or delta["base_candidate_version"] != base["candidate_version"]:
        raise CandidateError(GUARDRAIL_NOT_PASS, "Candidate/Delta authorization mismatch")
    if snapshot["candidate_id"] != base["candidate_id"]:
        raise CandidateError(GUARDRAIL_NOT_PASS, "Authority Snapshot Candidate mismatch")
    snapshot_execution = snapshot.get("shadow_execution_id")
    if snapshot_execution is not None and snapshot_execution != verdict["shadow_execution_id"]:
        raise CandidateError(GUARDRAIL_NOT_PASS, "Authority Snapshot execution mismatch")
    binding = None
    if authority_evaluation_binding is not None:
        try:
            binding = validate_authority_evaluation_binding(
                authority_evaluation_binding,
                snapshot,
                base,
                delta,
                verdict["shadow_execution_id"],
                repository_binding=repository_binding,
            )
        except ValueError as error:
            raise CandidateError(GUARDRAIL_NOT_PASS, str(error)) from error
    if snapshot["candidate_version"] != base["candidate_version"] and binding is None:
        raise CandidateError(GUARDRAIL_NOT_PASS, "Authority Snapshot is stale for Candidate")
    binding_fields = {
        "authority_evaluation_binding_id": binding["binding_id"] if binding else None,
        "authority_evaluation_binding_hash": binding["binding_hash"] if binding else None,
        "repository_binding_id": binding["repository_binding_id"] if binding else None,
        "repository_binding_hash": binding["repository_binding_hash"] if binding else None,
    }
    for field, required in binding_fields.items():
        if (field in verdict or required is not None) and verdict.get(field) != required:
            raise CandidateError(GUARDRAIL_NOT_PASS, f"verdict binding mismatch: {field}")

    from aipe_vnext_m2.production.support import validate_support_integrity
    try:
        validate_support_integrity(base, delta, snapshot, repository_binding)
    except (ValueError, OSError, KeyError) as exc:
        raise CandidateError(GUARDRAIL_NOT_PASS, str(exc)) from exc
    registry = default_registry()
    registered = tuple(item.responsibility.value for item in registry.ordered())
    results = verdict.get("responsibility_results", [])
    evaluated = [str(item.get("responsibility")) for item in results]
    if len(evaluated) != len(set(evaluated)):
        raise CandidateError(GUARDRAIL_NOT_PASS, "Duplicate responsibility evaluation")
    definitions = {item.responsibility.value: item.guardrail_id for item in registry.ordered()}
    if set(evaluated) != set(definitions):
        raise CandidateError(GUARDRAIL_NOT_PASS, "Responsibility evaluation set is incomplete")
    precedence = {"PASS": 0, "BLOCK": 1, "REQUIRES_DECISION": 2, "CONFLICT": 3}
    for result in results:
        if result.get("guardrail_id") != definitions[result["responsibility"]]:
            raise CandidateError(GUARDRAIL_NOT_PASS, "Responsibility/Guardrail identity mismatch")
        finding_decisions = [item.get("decision") for item in result.get("findings", [])]
        if any(item not in precedence for item in finding_decisions):
            raise CandidateError(GUARDRAIL_NOT_PASS, "Finding decision is invalid")
        expected_decision = max(finding_decisions, key=precedence.get, default="PASS")
        if result.get("decision") != expected_decision:
            raise CandidateError(GUARDRAIL_NOT_PASS, "Responsibility result aggregation mismatch")
    expected_verdict = max(
        (item["decision"] for item in results), key=precedence.get, default="PASS"
    )
    if verdict["verdict"] != expected_verdict:
        raise CandidateError(GUARDRAIL_NOT_PASS, "Guardrail verdict aggregation mismatch")
    derived = derive_hard_claims(base, delta)
    coverage = coverage_evidence(derived, registered, evaluated)
    for field in (
        "derived_claims", "required_responsibilities", "evaluated_responsibilities",
        "coverage_status", "uncovered_claims", "coverage_evidence_hash",
    ):
        if verdict.get(field) != coverage[field]:
            raise CandidateError(GUARDRAIL_NOT_PASS, f"coverage binding mismatch: {field}")
    if coverage["coverage_status"] != "COMPLETE" or coverage["uncovered_claims"]:
        raise CandidateError(GUARDRAIL_NOT_PASS, "GUARDRAIL_COVERAGE_INCOMPLETE")
    expected_ref = (
        f"M2-R2::{policy.policy_identity}@{policy.policy_version}::{policy.policy_hash}::"
        f"{snapshot['snapshot_id']}@{snapshot['snapshot_version']}::{snapshot['authority_snapshot_hash']}::"
        f"{delta['delta_id']}::{delta['delta_hash']}::{coverage['coverage_evidence_hash']}"
    )
    if verdict.get("verdict_ref") != expected_ref:
        raise CandidateError(GUARDRAIL_NOT_PASS, "verdict_ref exact binding mismatch")
    return verdict


def apply_delta(candidate: Mapping[str, Any], delta: Mapping[str, Any]) -> Dict[str, Any]:
    delta = validate_delta(delta)
    result = validate_candidate_artifact(candidate)
    result = copy.deepcopy(result)
    for change in delta["additions"]:
        collection = change["collection"]
        id_field = ENTITY_COLLECTIONS[collection]
        entity = normalize_entity(change.get("entity", {}), id_field)
        entity_id = entity[id_field]
        if entity_id in result[collection]:
            raise CandidateError(INVALID_DELTA, f"addition already exists: {collection}/{entity_id}")
        result[collection][entity_id] = entity
    for change in delta["modifications"]:
        collection = change["collection"]
        id_field = ENTITY_COLLECTIONS[collection]
        entity_id = change.get("entity_id")
        if entity_id not in result[collection]:
            raise CandidateError(INVALID_DELTA, f"modification missing: {collection}/{entity_id}")
        updated = copy.deepcopy(result[collection][entity_id])
        changes = change.get("changes")
        if not isinstance(changes, Mapping) or id_field in changes:
            raise CandidateError(INVALID_DELTA, f"invalid modification: {collection}/{entity_id}")
        updated.update(copy.deepcopy(dict(changes)))
        result[collection][entity_id] = normalize_entity(updated, id_field)
    for change in delta["removals"]:
        collection = change["collection"]
        entity_id = change.get("entity_id")
        if entity_id not in result[collection]:
            raise CandidateError(INVALID_DELTA, f"removal missing: {collection}/{entity_id}")
        del result[collection][entity_id]
    from .provenance import provisional_records
    records = provisional_records(delta)
    for record in records.values():
        collection = "decisions" if record["ref_type"] == "INFERRED_DECISION" else "assumptions"
        reference = {"ref_id": record["ref_id"], "ref_type": record["ref_type"], "sha256": content_hash(record), "record": record}
        existing = next((r for r in result[collection] if r["ref_id"] == record["ref_id"]), None)
        if existing is not None and existing != reference:
            raise CandidateError(INVALID_DELTA, "Provisional record identity/content conflict")
        if existing is None:
            result[collection].append(reference)
    if "narrative_context" in delta:
        # Persist the exact assessed content and claim identities in the existing
        # traceability container; the committer has already validated issuance.
        result["traceability_refs"].append({
            "ref_id": "NARRATIVE::" + delta["delta_id"], "ref_type": "MATERIAL_PRODUCT_PROJECTION",
            "delta_id": delta["delta_id"], "candidate_version": candidate["candidate_version"] + 1, "context": copy.deepcopy(delta["narrative_context"]),
            "support_assessment_ref": copy.deepcopy(delta.get("narrative_support_ref")),
            "claims": copy.deepcopy(delta.get("claim_provenance", [])),
        })
    for claim in delta.get("claim_provenance", []):
        if claim["operation_target"] == "narrative_context":
            continue
        kind, offset = claim["operation_target"].split("[")
        if kind == "removals":
            continue
        operation = delta[kind][int(offset[:-1])]
        collection = operation["collection"]
        identity = operation.get("entity_id") or operation["entity"][ENTITY_COLLECTIONS[collection]]
        result[collection][identity].setdefault("provenance_refs", []).append({"delta_id": delta["delta_id"], "claim_id": claim["claim_id"], "sha256": content_hash(claim), "basis_type": claim["basis_type"]})
    additions = delta.get("decision_additions", [])
    existing_decisions = {item["ref_id"] for item in result.get("decisions", [])}
    for decision in additions:
        if decision["ref_id"] in existing_decisions:
            raise CandidateError(INVALID_DELTA, "Accepted Decision reference already exists")
        result.setdefault("decisions", []).append(copy.deepcopy(decision))
        existing_decisions.add(decision["ref_id"])
    result["decisions"] = sorted(result.get("decisions", []), key=lambda item: item["ref_id"])
    transition = delta.get("maturity_transition")
    if transition is not None:
        if result["maturity"] != transition["from"]:
            raise CandidateError(INVALID_MATURITY_TRANSITION, "transition source does not match Candidate")
        result["maturity"] = transition["to"]
    result["candidate_version"] = int(candidate["candidate_version"]) + 1
    result["parent_version"] = int(candidate["candidate_version"])
    result["committed_delta_id"] = delta["delta_id"]
    result["committed_delta_hash"] = delta["delta_hash"]
    normalized = validate_candidate(result)
    normalized["candidate_hash"] = content_hash(normalized)
    return normalized
