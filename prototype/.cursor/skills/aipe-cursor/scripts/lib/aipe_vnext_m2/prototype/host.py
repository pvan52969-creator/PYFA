"""Provider-neutral R6 Prototype Host with content-addressed attempt evidence."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from aipe_vnext_m2.packaging.identity import file_sha256, tree_identity

from .contracts import PrototypeContractError, canonical_hash


class GoalDirectedPrototypeHostPort(Protocol):
    provider_identity: str
    model_identity: str
    adapter_identity: str
    adapter_version: str

    def generate(self, request: Mapping[str, Any], output_root: Path) -> Mapping[str, Any]: ...


class PrototypeHostError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _inside(root: Path, child: Path) -> bool:
    try:
        child.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _normalize_result(value: Mapping[str, Any], root: Path) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise PrototypeHostError("PROTOTYPE_HOST_RESULT_NOT_MAPPING")
    result = copy.deepcopy(dict(value)); result.pop("__host_execution_metadata__", None)
    if result.get("execution_succeeded") is not True:
        raise PrototypeHostError("PROTOTYPE_HOST_DID_NOT_SUCCEED")
    if result.get("artifact_root") != "prototype":
        raise PrototypeHostError("PROTOTYPE_HOST_ARTIFACT_ROOT_INVALID")
    required = result.get("required_artifact_files")
    if not isinstance(required, list) or not required:
        raise PrototypeHostError("PROTOTYPE_HOST_REQUIRED_ARTIFACTS_INVALID")
    for relative in required:
        if not isinstance(relative, str) or not (root / relative).is_file():
            raise PrototypeHostError(f"PROTOTYPE_HOST_REQUIRED_ARTIFACT_MISSING:{relative}")
    sidecar = result.get("semantic_sidecar")
    if sidecar != "prototype-semantic-map.yaml" or not (root / sidecar).is_file():
        raise PrototypeHostError("PROTOTYPE_HOST_SEMANTIC_SIDECAR_MISSING")
    forbidden = {"routes", "route_id", "manifest_identity", "binding_identity", "artifact_hashes"}
    if forbidden.intersection(result):
        raise PrototypeHostError("PROTOTYPE_HOST_GOVERNANCE_METADATA_FORBIDDEN")
    return {
        "execution_succeeded": True,
        "artifact_root": "prototype",
        "required_artifact_files": sorted(set(required)),
        "semantic_sidecar": sidecar,
    }


def _write_attempt(root: Path, value: Mapping[str, Any]) -> None:
    path = root / "evidence" / "host-attempt.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _artifact_identity(root: Path, result: Mapping[str, Any]) -> tuple[int, str]:
    files = [root / item for item in result["required_artifact_files"]] + [root / result["semantic_sidecar"]]
    records = [{"path": path.relative_to(root).as_posix(), "sha256": file_sha256(path)} for path in sorted(set(files))]
    return len(records), canonical_hash(records)


class ExecutingGoalDirectedPrototypeHost:
    def __init__(self, executor: Callable[[Mapping[str, Any], Path], Mapping[str, Any]], *, provider_identity: str, model_identity: str, adapter_identity: str, adapter_version: str) -> None:
        self.executor = executor; self.provider_identity = provider_identity; self.model_identity = model_identity
        self.adapter_identity = adapter_identity; self.adapter_version = adapter_version; self.last_evidence = None

    def generate(self, request: Mapping[str, Any], output_root: Path) -> Mapping[str, Any]:
        root = Path(output_root).resolve(); root.mkdir(parents=True, exist_ok=False)
        started = _now()
        request_hash = canonical_hash(request)
        base_attempt = {
            "schema_version": "AIPE_M2_PROTOTYPE_HOST_ATTEMPT_V1",
            "prototype_run_id": request["prototype_run_id"],
            "host_invoked": True,
            "r6_tree_hash": request.get("r6_tree_hash"),
            "request_hash": request_hash,
            "artifact_root": str(root),
            "started_at": started,
            "post_processing_terminal_stage": "HOST_INVOKED",
        }
        _write_attempt(root, base_attempt)
        try:
            raw = self.executor(copy.deepcopy(dict(request)), root)
            metadata = raw.get("__host_execution_metadata__", {}) if isinstance(raw, Mapping) else {}
            result = _normalize_result(raw, root)
        except Exception as error:
            failed = {
                **base_attempt,
                "external_run_id": (metadata.get("run_id") if "metadata" in locals() and isinstance(metadata, Mapping) else None),
                "terminal_host_result": f"FAILED:{type(error).__name__}",
                "post_processing_terminal_stage": "HOST_RESULT_NORMALIZATION_FAILED",
                "completed_at": _now(),
            }
            failed["attempt_hash"] = canonical_hash(failed)
            _write_attempt(root, failed)
            self.last_evidence = failed
            raise PrototypeHostError(f"PROTOTYPE_HOST_EXECUTION_FAILED:{type(error).__name__}") from error
        for path in root.rglob("*"):
            if path.is_symlink() or not _inside(root, path):
                raise PrototypeHostError("PROTOTYPE_HOST_OUTPUT_BOUNDARY_VIOLATION")
        file_count, artifact_tree_hash = _artifact_identity(root, result)
        receipt = {
            "schema_version": "AIPE_M2_PROTOTYPE_HOST_RECEIPT_V1", "prototype_run_id": request["prototype_run_id"],
            "execution_mode": "REAL_HOST", "provider_identity": self.provider_identity, "model_identity": self.model_identity,
            "host_adapter_identity": self.adapter_identity, "host_adapter_version": self.adapter_version,
            "request_hash": request_hash, "host_result_hash": canonical_hash(result),
            "artifact_root": str(root), "artifact_tree_hash": artifact_tree_hash, "artifact_file_count": file_count,
            "started_at": started, "completed_at": _now(), "terminal_status": "SUCCEEDED",
            "external_provider_receipt": copy.deepcopy(dict(metadata)),
        }
        receipt["receipt_hash"] = canonical_hash(receipt)
        attempt = {
            **base_attempt,
            "external_run_id": metadata.get("run_id") if isinstance(metadata, Mapping) else None,
            "terminal_host_result": "SUCCEEDED",
            "post_processing_terminal_stage": "HOST_SUCCEEDED_PENDING_RUNTIME_INSPECTION",
            "completed_at": receipt["completed_at"],
            "receipt": receipt,
        }
        attempt["attempt_hash"] = canonical_hash(attempt)
        self.last_evidence = attempt
        _write_attempt(root, attempt)
        return result

    def record_post_processing_stage(self, stage: str, *, error: str | None = None) -> None:
        if not isinstance(self.last_evidence, Mapping):
            return
        value = copy.deepcopy(dict(self.last_evidence))
        value.pop("attempt_hash", None)
        value["post_processing_terminal_stage"] = stage
        if error:
            value["post_processing_error"] = error
        value["attempt_hash"] = canonical_hash(value)
        self.last_evidence = value
        _write_attempt(Path(value["artifact_root"]), value)


class RecordedGoalDirectedPrototypeHost:
    provider_identity = "RECORDED_SYNTHETIC"; model_identity = "RECORDED_SYNTHETIC"
    adapter_identity = "RECORDED_SYNTHETIC"; adapter_version = "1"

    def __init__(self, builder: Callable[[Path], Mapping[str, Any]]) -> None:
        self.builder = builder; self.last_evidence = None

    def generate(self, request: Mapping[str, Any], output_root: Path) -> Mapping[str, Any]:
        root = Path(output_root); root.mkdir(parents=True, exist_ok=False)
        return _normalize_result(self.builder(root), root)


def verify_host_receipt(receipt: Mapping[str, Any], request: Mapping[str, Any], host_result: Mapping[str, Any], *, require_real: bool = True) -> dict[str, Any]:
    value = copy.deepcopy(dict(receipt)); expected = value.pop("receipt_hash", None)
    if canonical_hash(value) != expected:
        raise PrototypeContractError("PROTOTYPE_HOST_RECEIPT_HASH_MISMATCH")
    if value.get("request_hash") != canonical_hash(request) or value.get("host_result_hash") != canonical_hash(host_result):
        raise PrototypeContractError("PROTOTYPE_HOST_RECEIPT_BINDING_MISMATCH")
    if require_real and (value.get("execution_mode") != "REAL_HOST" or value.get("terminal_status") != "SUCCEEDED"):
        raise PrototypeContractError("REAL_PROTOTYPE_HOST_EVIDENCE_REQUIRED")
    value["receipt_hash"] = expected
    return value
