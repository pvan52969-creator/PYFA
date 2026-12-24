"""Provider-neutral structured synthesis host port."""

from __future__ import annotations

import copy
import secrets
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from .contracts import ContextPackage, StructuredSynthesisResult, SynthesisTask, canonical_hash


class SynthesisHostError(RuntimeError):
    pass


class SynthesisHostPort(ABC):
    @property
    @abstractmethod
    def model_identity(self) -> str: ...

    @property
    @abstractmethod
    def tool_context(self) -> Mapping[str, Any]: ...

    @abstractmethod
    def synthesize(
        self,
        task: SynthesisTask,
        context: ContextPackage,
        candidate: Mapping[str, Any],
        *,
        repair_directive: Mapping[str, Any] | None = None,
        execution_context: Mapping[str, Any] | None = None,
    ) -> StructuredSynthesisResult: ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _request_payload(task, context, candidate, repair_directive, execution_context):
    return {
        "task": task.to_dict(),
        "context": context.to_dict(),
        "candidate_identity": f"{candidate['candidate_id']}@{candidate['candidate_version']}",
        "candidate_hash": candidate.get("candidate_hash"),
        "repair_directive": copy.deepcopy(repair_directive),
        "execution_context": copy.deepcopy(dict(execution_context or {})),
        "synthesis_instruction": {
            "architecture": "WHOLE_PRODUCT_FIRST_THEN_SLICE_ELABORATION",
            "output_authority": "NON_AUTHORITATIVE_PRODUCT_PROPOSAL",
            "producer_boundary": "DELTA_ONLY_NO_CANDIDATE_WRITE",
            "capability_rule": "UNESTABLISHED_CAPABILITY_IS_PROPOSED_CAPABILITY_NEED",
        },
        "structured_output_contract": {
            "schema_version": "AIPE_M2_R3_STRUCTURED_SYNTHESIS_RESULT_V1",
            "required_fields": [
                "task_id", "task_type", "additions", "modifications", "removals",
                "rationale_summary", "synthesis_summary",
            ],
        },
    }


def verify_host_execution_receipt(
    receipt: Mapping[str, Any], request: Mapping[str, Any], response: Mapping[str, Any], *, require_real: bool
) -> None:
    if receipt.get("schema_version") != "AIPE_M2_R3_HOST_EXECUTION_RECEIPT_V1":
        raise SynthesisHostError("HOST_EXECUTION_RECEIPT_INVALID")
    required = (
        "execution_id", "task_id", "shadow_execution_id", "call_sequence", "model_identity",
        "started_at", "completed_at", "request_started_at", "response_completed_at",
        "host_adapter_identity", "host_adapter_version", "status", "invocation_proof_hash",
        "run_authority_freeze_id", "run_authority_freeze_hash",
    )
    if any(receipt.get(field) in (None, "") for field in required):
        raise SynthesisHostError("HOST_EXECUTION_RECEIPT_INCOMPLETE")
    if require_real and receipt.get("execution_mode") != "REAL_HOST":
        raise SynthesisHostError("REAL_HOST_EXECUTION_EVIDENCE_REQUIRED")
    if require_real and receipt.get("status") != "SUCCEEDED":
        raise SynthesisHostError("REAL_HOST_EXECUTION_NOT_SUCCESSFUL")
    if receipt.get("request_content_hash") != canonical_hash(request):
        raise SynthesisHostError("HOST_REQUEST_HASH_MISMATCH")
    if receipt.get("response_content_hash") != canonical_hash(response):
        raise SynthesisHostError("HOST_RESPONSE_HASH_MISMATCH")
    request_task = request.get("task", {})
    request_context = request.get("execution_context", {})
    if receipt.get("task_id") != request_task.get("task_id"):
        raise SynthesisHostError("HOST_TASK_ID_MISMATCH")
    if receipt.get("shadow_execution_id") != request_context.get("shadow_execution_id"):
        raise SynthesisHostError("HOST_RUN_ID_MISMATCH")
    if receipt.get("run_authority_freeze_id") != request_context.get("run_authority_freeze_id"):
        raise SynthesisHostError("HOST_RUN_AUTHORITY_FREEZE_ID_MISMATCH")
    if receipt.get("run_authority_freeze_hash") != request_context.get("run_authority_freeze_hash"):
        raise SynthesisHostError("HOST_RUN_AUTHORITY_FREEZE_HASH_MISMATCH")
    if receipt.get("authority_freeze_hash") != receipt.get("run_authority_freeze_hash"):
        raise SynthesisHostError("HOST_RUN_AUTHORITY_FREEZE_ALIAS_MISMATCH")
    if receipt.get("started_at") != receipt.get("request_started_at") or receipt.get("completed_at") != receipt.get("response_completed_at"):
        raise SynthesisHostError("HOST_EXECUTION_TIMESTAMP_ALIAS_MISMATCH")
    if str(receipt.get("started_at", "")) > str(receipt.get("completed_at", "")):
        raise SynthesisHostError("HOST_EXECUTION_TIMESTAMPS_INVALID")
    proof = {
        "execution_id": receipt.get("execution_id"),
        "invocation_nonce": receipt.get("invocation_nonce"),
        "request_content_hash": receipt.get("request_content_hash"),
        "response_content_hash": receipt.get("response_content_hash"),
        "started_at": receipt.get("started_at"),
        "completed_at": receipt.get("completed_at"),
    }
    if receipt.get("invocation_proof_hash") != canonical_hash(proof):
        raise SynthesisHostError("HOST_INVOCATION_PROOF_MISMATCH")
    unhashed = {key: copy.deepcopy(value) for key, value in receipt.items() if key != "receipt_hash"}
    if receipt.get("receipt_hash") != canonical_hash(unhashed):
        raise SynthesisHostError("HOST_EXECUTION_RECEIPT_HASH_MISMATCH")


class ExecutingStructuredHost(SynthesisHostPort):
    """Invokes a supplied live Host executor and receipts the call at execution time."""

    def __init__(
        self,
        executor: Callable[[Mapping[str, Any]], Mapping[str, Any]],
        *,
        provider_identity: str,
        model_identity: str,
        adapter_identity: str,
        adapter_version: str,
    ) -> None:
        if not all((provider_identity, model_identity, adapter_identity, adapter_version)):
            raise SynthesisHostError("observable Host execution identities are required")
        self._executor = executor
        self._provider_identity = provider_identity
        self._model_identity = model_identity
        self._adapter_identity = adapter_identity
        self._adapter_version = adapter_version
        self.calls: list[dict[str, Any]] = []
        self.executions: list[dict[str, Any]] = []

    @property
    def model_identity(self) -> str:
        return self._model_identity

    @property
    def tool_context(self) -> Mapping[str, Any]:
        return {"provider_identity": self._provider_identity, "host_adapter_identity": self._adapter_identity,
                "host_adapter_version": self._adapter_version, "execution_mode": "REAL_HOST"}

    def synthesize(self, task, context, candidate, *, repair_directive=None, execution_context=None):
        request = _request_payload(task, context, candidate, repair_directive, execution_context)
        started = _now(); sequence = len(self.executions) + 1; invocation_nonce = secrets.token_hex(16)
        external_metadata: Mapping[str, Any] = {}
        try:
            executor_output = self._executor(copy.deepcopy(request))
            if not isinstance(executor_output, Mapping):
                raise SynthesisHostError("HOST_EXECUTION_FAILED: response must be a mapping")
            external_metadata = copy.deepcopy(dict(executor_output.get("__host_execution_metadata__", {})))
            raw = {key: copy.deepcopy(value) for key, value in executor_output.items()
                   if key != "__host_execution_metadata__"}
            completed = _now()
        except Exception as error:
            completed = _now(); raw = {
                "error_class": type(error).__name__,
                "error_message": str(error)[:1000],
            }
            status, error_identity = "FAILED", type(error).__name__
            result = None
        else:
            try:
                result = StructuredSynthesisResult.from_mapping(raw, task)
                status, error_identity = "SUCCEEDED", None
            except Exception as error:
                status, error_identity = "FAILED", type(error).__name__
                result = None
        context_value = dict(execution_context or {})
        receipt = {
            "schema_version": "AIPE_M2_R3_HOST_EXECUTION_RECEIPT_V1",
            "execution_id": f"{context_value.get('shadow_execution_id', 'UNBOUND')}::HOST::{sequence}",
            "task_id": task.task_id, "shadow_execution_id": context_value.get("shadow_execution_id"),
            "call_sequence": sequence, "provider_identity": self._provider_identity,
            "model_identity": self._model_identity, "request_started_at": started,
            "response_completed_at": completed, "started_at": started, "completed_at": completed,
            "request_content_hash": canonical_hash(request),
            "response_content_hash": canonical_hash(raw),
            "structured_synthesis_result_hash": canonical_hash(result.to_dict()) if result else None,
            "host_adapter_identity": self._adapter_identity, "host_adapter_version": self._adapter_version,
            "execution_mode": "REAL_HOST", "status": status, "error_identity": error_identity,
            "external_receipt": external_metadata or "NOT_AVAILABLE",
            "external_provider_receipt": external_metadata or "NOT_AVAILABLE",
            "input_manifest_hash": context_value.get("input_manifest_hash"),
            "run_authority_freeze_id": context_value.get("run_authority_freeze_id"),
            "run_authority_freeze_hash": context_value.get("run_authority_freeze_hash"),
            "authority_freeze_hash": context_value.get("authority_freeze_hash"),
            "candidate_identity": request["candidate_identity"], "context_hash": request["context"]["context_hash"],
            "invocation_nonce": invocation_nonce,
        }
        proof = {key: receipt[key] for key in (
            "execution_id", "invocation_nonce", "request_content_hash", "response_content_hash",
            "started_at", "completed_at",
        )}
        receipt["invocation_proof_hash"] = canonical_hash(proof)
        receipt["receipt_hash"] = canonical_hash(receipt)
        self.executions.append({"request": request, "response": copy.deepcopy(raw), "receipt": receipt})
        self.calls.append(copy.deepcopy(receipt))
        if result is None:
            raise SynthesisHostError(f"HOST_EXECUTION_FAILED:{error_identity}")
        verify_host_execution_receipt(receipt, request, raw, require_real=True)
        return result


class RecordedStructuredHost(SynthesisHostPort):
    """Consumes static results as regression fixtures; never proves a real Host call."""

    def __init__(
        self,
        responses: Mapping[str, Sequence[Mapping[str, Any]]],
        *,
        model_identity: str,
        evidence_ref: str,
        tool_context: Mapping[str, Any] | None = None,
    ) -> None:
        if not model_identity or not evidence_ref:
            raise SynthesisHostError("model identity and real host evidence are required")
        self._responses = {key: [copy.deepcopy(item) for item in values] for key, values in responses.items()}
        self._model_identity = model_identity
        self._evidence_ref = evidence_ref
        self._tool_context = copy.deepcopy(dict(tool_context or {}))
        self.calls: list[dict[str, Any]] = []
        self.executions: list[dict[str, Any]] = []

    @property
    def model_identity(self) -> str:
        return self._model_identity

    @property
    def tool_context(self) -> Mapping[str, Any]:
        return {**copy.deepcopy(self._tool_context), "host_evidence_ref": self._evidence_ref,
                "execution_mode": "SYNTHETIC_TEST"}

    def synthesize(self, task: SynthesisTask, context: ContextPackage, candidate: Mapping[str, Any], *, repair_directive=None, execution_context=None) -> StructuredSynthesisResult:
        queue = self._responses.get(task.task_type, [])
        if not queue:
            raise SynthesisHostError("HOST_EXECUTION_FAILED: no structured host result")
        raw = queue.pop(0)
        result = StructuredSynthesisResult.from_mapping(raw, task)
        request = _request_payload(task, context, candidate, repair_directive, execution_context)
        started = completed = _now(); sequence = len(self.executions) + 1; invocation_nonce = secrets.token_hex(16)
        receipt = {
            "schema_version": "AIPE_M2_R3_HOST_EXECUTION_RECEIPT_V1",
            "execution_id": f"{dict(execution_context or {}).get('shadow_execution_id', 'UNBOUND')}::RECORDED::{sequence}",
            "task_id": task.task_id, "shadow_execution_id": dict(execution_context or {}).get("shadow_execution_id"),
            "call_sequence": sequence, "provider_identity": "STATIC_RECORDING",
            "model_identity": self.model_identity, "request_started_at": started,
            "response_completed_at": completed, "started_at": started, "completed_at": completed,
            "request_content_hash": canonical_hash(request),
            "response_content_hash": canonical_hash(raw), "structured_synthesis_result_hash": canonical_hash(result.to_dict()),
            "host_adapter_identity": "RECORDED_STRUCTURED_HOST", "host_adapter_version": "2",
            "execution_mode": "SYNTHETIC_TEST", "status": "SUCCEEDED", "error_identity": None,
            "external_receipt": "NOT_AVAILABLE", "input_manifest_hash": dict(execution_context or {}).get("input_manifest_hash"),
            "external_provider_receipt": "NOT_AVAILABLE",
            "run_authority_freeze_id": dict(execution_context or {}).get(
                "run_authority_freeze_id", "RUN_AUTHORITY_FREEZE::UNBOUND"
            ),
            "run_authority_freeze_hash": dict(execution_context or {}).get(
                "run_authority_freeze_hash", dict(execution_context or {}).get("authority_freeze_hash", "0" * 64)
            ),
            "authority_freeze_hash": dict(execution_context or {}).get("authority_freeze_hash"),
            "candidate_identity": request["candidate_identity"], "context_hash": request["context"]["context_hash"],
            "invocation_nonce": invocation_nonce,
        }
        proof = {key: receipt[key] for key in (
            "execution_id", "invocation_nonce", "request_content_hash", "response_content_hash",
            "started_at", "completed_at",
        )}
        receipt["invocation_proof_hash"] = canonical_hash(proof)
        receipt["receipt_hash"] = canonical_hash(receipt)
        self.executions.append({"request": request, "response": copy.deepcopy(raw), "receipt": receipt})
        self.calls.append(copy.deepcopy(receipt))
        return result
