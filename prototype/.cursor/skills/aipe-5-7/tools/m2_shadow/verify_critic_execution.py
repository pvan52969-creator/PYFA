#!/usr/bin/env python3
"""Independent verifier for persisted R4 Critic Host and Finding closure."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.critic import validate_finding, validate_finding_set, verify_host_receipt  # noqa: E402
from aipe_vnext_m2.product.contracts import validate_candidate_artifact  # noqa: E402


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_run(run_root: Path, candidate_path: Path) -> dict:
    request = read(run_root / "host/request.json")
    response = read(run_root / "host/raw-response.json")
    receipt = read(run_root / "host/receipt.json")
    candidate = validate_candidate_artifact(read(candidate_path))
    finding_set = validate_finding_set(
        read(run_root / "findings/finding-set.json"),
        candidate,
        evidence_catalog=request["context"]["evidence_catalog"],
    )
    evidence_catalog = request["context"]["evidence_catalog"]
    for finding in finding_set["findings"]:
        validate_finding(
            finding,
            critic_run_id=request["critic_run_id"],
            candidate=candidate,
            evidence_catalog=evidence_catalog,
        )
    verified_receipt = verify_host_receipt(receipt, request, response, require_real=True)
    if finding_set["critic_run_id"] != request["critic_run_id"]:
        raise ValueError("Critic Run id mismatch")
    if finding_set["candidate_hash"] != candidate["candidate_hash"]:
        raise ValueError("Finding Set Candidate mismatch")
    return {
        "schema_version": "AIPE_M2_PRODUCT_CRITIC_EXECUTION_VERIFICATION_V1",
        "status": "PASS",
        "critic_run_id": finding_set["critic_run_id"],
        "candidate_identity": f"{candidate['candidate_id']}@{candidate['candidate_version']}",
        "candidate_hash": candidate["candidate_hash"],
        "finding_count": finding_set["finding_count"],
        "finding_set_hash": finding_set["finding_set_hash"],
        "request_content_hash": verified_receipt["request_content_hash"],
        "response_content_hash": verified_receipt["response_content_hash"],
        "receipt_hash": verified_receipt["receipt_hash"],
        "external_run_id": verified_receipt.get("external_provider_receipt", {}).get("run_id"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_root", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify_run(args.run_root.resolve(), args.candidate.resolve()), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
