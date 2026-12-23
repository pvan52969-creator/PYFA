"""Provider-neutral R4 Critic Host port with content-addressed receipts."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Protocol

from .contracts import CriticContractError, canonical_hash


class CriticHostPort(Protocol):
    provider_identity: str
    model_identity: str
    adapter_identity: str
    adapter_version: str

    def review(self, request: Mapping[str, Any]) -> Mapping[str, Any]: ...


class CriticHostError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_host_result(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CriticHostError("CRITIC_HOST_RESPONSE_NOT_MAPPING")
    result = copy.deepcopy(dict(value))
    metadata = result.pop("__host_execution_metadata__", {})
    if not isinstance(metadata, Mapping):
        raise CriticHostError("CRITIC_HOST_METADATA_INVALID")
    if not isinstance(result.get("overall_review_summary"), str) or not result["overall_review_summary"].strip():
        raise CriticHostError("CRITIC_HOST_SUMMARY_MISSING")
    findings = result.get("findings")
    if not isinstance(findings, list):
        raise CriticHostError("CRITIC_HOST_FINDINGS_INVALID")
    result["findings"] = findings
    return result


def create_host_receipt(
    *, request: Mapping[str, Any], response: Mapping[str, Any], critic_run_id: str,
    provider_identity: str, model_identity: str, adapter_identity: str,
    adapter_version: str, started_at: str, completed_at: str,
    external_metadata: Mapping[str, Any],
) -> dict[str, Any]:
    external = copy.deepcopy(dict(external_metadata))
    receipt = {
        "schema_version": "AIPE_M2_PRODUCT_CRITIC_HOST_RECEIPT_V1",
        "critic_run_id": critic_run_id,
        "execution_mode": "REAL_HOST",
        "provider_identity": provider_identity,
        "model_identity": model_identity,
        "host_adapter_identity": adapter_identity,
        "host_adapter_version": adapter_version,
        "request_content_hash": canonical_hash(request),
        "response_content_hash": canonical_hash(response),
        "started_at": started_at,
        "completed_at": completed_at,
        "status": "SUCCEEDED",
        "external_provider_receipt": external,
    }
    receipt["receipt_hash"] = canonical_hash(receipt)
    return receipt


def verify_host_receipt(receipt: Mapping[str, Any], request: Mapping[str, Any], response: Mapping[str, Any], *, require_real: bool = True) -> dict[str, Any]:
    value = copy.deepcopy(dict(receipt))
    expected = value.pop("receipt_hash", None)
    if canonical_hash(value) != expected:
        raise CriticContractError("Critic Host receipt hash mismatch")
    if value.get("request_content_hash") != canonical_hash(request) or value.get("response_content_hash") != canonical_hash(response):
        raise CriticContractError("Critic Host content binding mismatch")
    if require_real and (value.get("execution_mode") != "REAL_HOST" or value.get("status") != "SUCCEEDED"):
        raise CriticContractError("Real Critic Host evidence required")
    value["receipt_hash"] = expected
    return value


class ExecutingCriticHost:
    def __init__(self, executor: Callable[[Mapping[str, Any]], Mapping[str, Any]], *, provider_identity: str, model_identity: str, adapter_identity: str, adapter_version: str) -> None:
        self.executor = executor
        self.provider_identity = provider_identity
        self.model_identity = model_identity
        self.adapter_identity = adapter_identity
        self.adapter_version = adapter_version
        self.last_evidence: dict[str, Any] | None = None

    def review(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        started = _now()
        try:
            raw = self.executor(copy.deepcopy(dict(request)))
            metadata = raw.get("__host_execution_metadata__", {}) if isinstance(raw, Mapping) else {}
            response = normalize_host_result(raw)
        except Exception as error:
            raise CriticHostError(f"CRITIC_HOST_EXECUTION_FAILED:{type(error).__name__}") from error
        completed = _now()
        receipt = create_host_receipt(
            request=request, response=response, critic_run_id=str(request["critic_run_id"]),
            provider_identity=self.provider_identity, model_identity=self.model_identity,
            adapter_identity=self.adapter_identity, adapter_version=self.adapter_version,
            started_at=started, completed_at=completed, external_metadata=metadata,
        )
        self.last_evidence = {"request": copy.deepcopy(dict(request)), "response": response, "receipt": receipt}
        return response


class RecordedCriticHost:
    """Test-only deterministic Host; never valid Real Host evidence."""
    provider_identity = "RECORDED_TEST"
    model_identity = "RECORDED_TEST"
    adapter_identity = "RECORDED_TEST"
    adapter_version = "1"

    def __init__(self, response: Mapping[str, Any]) -> None:
        self.response = copy.deepcopy(dict(response))
        self.last_evidence = None

    def review(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        return normalize_host_result(copy.deepcopy(self.response))
