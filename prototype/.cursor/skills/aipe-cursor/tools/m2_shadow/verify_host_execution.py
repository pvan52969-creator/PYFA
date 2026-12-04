#!/usr/bin/env python3
"""Independent verifier for persisted R3 Host request/response/receipt closure."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.synthesis import SynthesisHostError, verify_host_execution_receipt


def _read_mapping(path: Path) -> Mapping[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise SynthesisHostError(f"HOST_ARTIFACT_NOT_MAPPING:{path.name}")
    return value


def verify_run(run_root: Path, *, require_real: bool = True, require_success: bool = True) -> dict[str, Any]:
    call_root = run_root / "host" / "calls"
    call_dirs = sorted(path for path in call_root.iterdir() if path.is_dir()) if call_root.is_dir() else []
    if not call_dirs:
        raise SynthesisHostError("HOST_EXECUTION_ARTIFACTS_MISSING")
    verified = []
    execution_id = None
    run_authority_freeze_id = None
    run_authority_freeze_hash = None
    seen_tasks = set()
    for sequence, directory in enumerate(call_dirs, 1):
        request = _read_mapping(directory / "request.json")
        response = _read_mapping(directory / "raw-response.json")
        receipt = _read_mapping(directory / "receipt.json")
        verify_host_execution_receipt(receipt, request, response, require_real=require_real and require_success)
        if require_real and receipt.get("execution_mode") != "REAL_HOST":
            raise SynthesisHostError("REAL_HOST_EXECUTION_EVIDENCE_REQUIRED")
        if require_success and receipt.get("status") != "SUCCEEDED":
            raise SynthesisHostError("HOST_EXECUTION_NOT_SUCCESSFUL")
        if receipt.get("call_sequence") != sequence:
            raise SynthesisHostError("HOST_CALL_SEQUENCE_MISMATCH")
        execution_id = execution_id or receipt["shadow_execution_id"]
        if receipt["shadow_execution_id"] != execution_id:
            raise SynthesisHostError("HOST_RUN_ID_MISMATCH")
        run_authority_freeze_id = run_authority_freeze_id or receipt["run_authority_freeze_id"]
        run_authority_freeze_hash = run_authority_freeze_hash or receipt["run_authority_freeze_hash"]
        if receipt["run_authority_freeze_id"] != run_authority_freeze_id:
            raise SynthesisHostError("RUN_AUTHORITY_FREEZE_DRIFT:freeze_id")
        if receipt["run_authority_freeze_hash"] != run_authority_freeze_hash:
            raise SynthesisHostError("RUN_AUTHORITY_FREEZE_DRIFT:freeze_hash")
        seen_tasks.add(receipt["task_id"])
        verified.append({
            "call_sequence": sequence,
            "execution_id": receipt["execution_id"],
            "task_id": receipt["task_id"],
            "request_content_hash": receipt["request_content_hash"],
            "response_content_hash": receipt["response_content_hash"],
            "receipt_hash": receipt["receipt_hash"],
            "run_authority_freeze_id": receipt["run_authority_freeze_id"],
            "run_authority_freeze_hash": receipt["run_authority_freeze_hash"],
            "status": receipt["status"],
        })
    if require_success and require_real:
        required = {"TASK_1_WHOLE_PRODUCT_SKELETON", "TASK_2_DIRECTION_SLICE_ELABORATION"}
        if not required.issubset(seen_tasks):
            raise SynthesisHostError("HOST_TASK_RECEIPT_CLOSURE_INCOMPLETE")
    return {
        "schema_version": "AIPE_M2_R3_HOST_EXECUTION_VERIFICATION_V1",
        "status": "PASS",
        "shadow_execution_id": execution_id,
        "execution_mode": "REAL_HOST" if require_real else "ANY",
        "run_authority_freeze_id": run_authority_freeze_id,
        "run_authority_freeze_hash": run_authority_freeze_hash,
        "call_count": len(verified),
        "verified_calls": verified,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_root", type=Path)
    parser.add_argument("--allow-non-real", action="store_true")
    parser.add_argument("--allow-failed", action="store_true")
    args = parser.parse_args()
    result = verify_run(
        args.run_root.resolve(), require_real=not args.allow_non_real, require_success=not args.allow_failed,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
