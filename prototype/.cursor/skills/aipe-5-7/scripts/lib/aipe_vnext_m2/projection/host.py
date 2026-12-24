"""Provider-neutral R5 Projection Host and known-good schema preflight."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Protocol

from .contracts import AttentionCategory, ProjectionContractError, canonical_hash


class HumanReviewProjectionHostPort(Protocol):
    provider_identity: str
    model_identity: str
    adapter_identity: str
    adapter_version: str

    def project(self, request: Mapping[str, Any]) -> Mapping[str, Any]: ...


class HumanReviewProjectionHostError(RuntimeError):
    pass


def build_host_result_schema(source_refs: list[str], support_atom_refs: list[str]) -> dict[str, Any]:
    statement = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "text": {"type": "string"},
            "statement_type": {"type": "string", "enum": ["SUPPORTED_FACT", "INFERRED_FOR_REVIEW", "AGENT_RECOMMENDATION"]},
            "statement_kind": {"type": "string", "enum": ["PRODUCT_CLAIM", "ACCEPTED_DECISION", "WORKING_ASSUMPTION", "FINDING_SUMMARY", "AGENT_INTERPRETATION", "AGENT_RECOMMENDATION"]},
            "support_status": {"type": "string", "enum": ["SUPPORTED", "INFERRED_FOR_REVIEW"]},
            "source_refs": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": source_refs}},
            "support_atom_refs": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": support_atom_refs}},
            "human_relevance": {"type": "string"},
            "attention_level": {"type": "string", "enum": ["PRIMARY", "SECONDARY", "DETAIL"]},
        },
        "required": ["text", "statement_type", "statement_kind", "support_status", "source_refs", "support_atom_refs", "human_relevance", "attention_level"],
    }
    section = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "section_id": {"type": "string"}, "title": {"type": "string"},
            "statements": {"type": "array", "minItems": 1, "items": statement},
        },
        "required": ["section_id", "title", "statements"],
    }
    attention = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "category": {"type": "string", "enum": [item.value for item in AttentionCategory]},
            "topic": {"type": "string"}, "why_human_should_care": {"type": "string"},
            "current_agent_recommendation": {"type": "string"}, "decision_needed": {"type": "string"},
            "source_refs": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": source_refs}},
            "premise_atom_refs": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": support_atom_refs}},
            "confidence": {"type": "string", "enum": ["HIGH", "MEDIUM", "LOW"]},
            "options": {"type": "array", "maxItems": 4, "items": {"type": "object", "additionalProperties": False, "properties": {"label": {"type": "string"}, "impact": {"type": "string"}, "tradeoff": {"type": "string"}}, "required": ["label", "impact", "tradeoff"]}},
        },
        "required": ["category", "topic", "why_human_should_care", "current_agent_recommendation", "decision_needed", "source_refs", "premise_atom_refs", "confidence", "options"],
    }
    return {
        "type": "object", "additionalProperties": False,
        "properties": {
            "executive_summary": {"type": "string"},
            "sections": {"type": "array", "minItems": 1, "items": section},
            "attention_items": {"type": "array", "items": attention},
        },
        "required": ["executive_summary", "sections", "attention_items"],
    }


_FORBIDDEN_SCHEMA_KEYS = {"oneOf", "anyOf", "allOf", "$ref", "uniqueItems", "patternProperties", "dependentSchemas"}


def preflight_host_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    def visit(value: Any, path: str) -> None:
        if isinstance(value, Mapping):
            forbidden = sorted(_FORBIDDEN_SCHEMA_KEYS & set(value))
            if forbidden:
                raise ProjectionContractError(f"HOST_SCHEMA_UNSUPPORTED:{path}:{forbidden[0]}")
            if value.get("type") == "object" and value.get("additionalProperties") is not False:
                raise ProjectionContractError(f"HOST_SCHEMA_OBJECT_NOT_CLOSED:{path}")
            for key, child in value.items():
                visit(child, f"{path}/{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}/{index}")
    visit(schema, "$")
    return {"status": "PASS", "schema_hash": canonical_hash(schema), "compatibility_profile": "AIPE_PROVIDER_KNOWN_GOOD_SUBSET_V1"}


def _normalize(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise HumanReviewProjectionHostError("PROJECTION_HOST_RESPONSE_NOT_MAPPING")
    result = copy.deepcopy(dict(value))
    result.pop("__host_execution_metadata__", None)
    if not isinstance(result.get("executive_summary"), str) or not result["executive_summary"].strip():
        raise HumanReviewProjectionHostError("PROJECTION_HOST_SUMMARY_MISSING")
    if not isinstance(result.get("sections"), list) or not result["sections"]:
        raise HumanReviewProjectionHostError("PROJECTION_HOST_SECTIONS_INVALID")
    if not isinstance(result.get("attention_items"), list):
        raise HumanReviewProjectionHostError("PROJECTION_HOST_ATTENTION_INVALID")
    return result


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _receipt(*, request: Mapping[str, Any], response: Mapping[str, Any], projection_run_id: str, host: Any, started_at: str, completed_at: str, metadata: Mapping[str, Any]) -> dict[str, Any]:
    value = {
        "schema_version": "AIPE_M2_HUMAN_REVIEW_PROJECTION_HOST_RECEIPT_V1",
        "projection_run_id": projection_run_id, "execution_mode": "REAL_HOST",
        "provider_identity": host.provider_identity, "model_identity": host.model_identity,
        "host_adapter_identity": host.adapter_identity, "host_adapter_version": host.adapter_version,
        "request_content_hash": canonical_hash(request), "response_content_hash": canonical_hash(response),
        "started_at": started_at, "completed_at": completed_at, "status": "SUCCEEDED",
        "external_provider_receipt": copy.deepcopy(dict(metadata)),
    }
    value["receipt_hash"] = canonical_hash(value)
    return value


def verify_host_receipt(receipt: Mapping[str, Any], request: Mapping[str, Any], response: Mapping[str, Any], *, require_real: bool = True) -> dict[str, Any]:
    value = copy.deepcopy(dict(receipt)); expected = value.pop("receipt_hash", None)
    if canonical_hash(value) != expected:
        raise ProjectionContractError("Projection Host receipt hash mismatch")
    if value.get("request_content_hash") != canonical_hash(request) or value.get("response_content_hash") != canonical_hash(response):
        raise ProjectionContractError("Projection Host content binding mismatch")
    if require_real and (value.get("execution_mode") != "REAL_HOST" or value.get("status") != "SUCCEEDED"):
        raise ProjectionContractError("Real Projection Host evidence required")
    value["receipt_hash"] = expected
    return value


class ExecutingHumanReviewProjectionHost:
    def __init__(self, executor: Callable[[Mapping[str, Any]], Mapping[str, Any]], *, provider_identity: str, model_identity: str, adapter_identity: str, adapter_version: str) -> None:
        self.executor = executor; self.provider_identity = provider_identity; self.model_identity = model_identity
        self.adapter_identity = adapter_identity; self.adapter_version = adapter_version
        self.last_evidence: dict[str, Any] | None = None

    def project(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        started = _now()
        try:
            raw = self.executor(copy.deepcopy(dict(request)))
            metadata = raw.get("__host_execution_metadata__", {}) if isinstance(raw, Mapping) else {}
            response = _normalize(raw)
        except Exception as error:
            raise HumanReviewProjectionHostError(f"PROJECTION_HOST_EXECUTION_FAILED:{type(error).__name__}") from error
        completed = _now()
        receipt = _receipt(request=request, response=response, projection_run_id=str(request["projection_run_id"]), host=self, started_at=started, completed_at=completed, metadata=metadata)
        self.last_evidence = {"request": copy.deepcopy(dict(request)), "response": response, "receipt": receipt}
        return response


class RecordedHumanReviewProjectionHost:
    provider_identity = "RECORDED_TEST"; model_identity = "RECORDED_TEST"
    adapter_identity = "RECORDED_TEST"; adapter_version = "1"

    def __init__(self, response: Mapping[str, Any]) -> None:
        self.response = copy.deepcopy(dict(response)); self.last_evidence = None

    def project(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        return _normalize(copy.deepcopy(self.response))
