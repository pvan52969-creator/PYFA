#!/usr/bin/env python3
"""Persist exact CPython 3.9.6 qualification evidence for remediation retry 04."""

from __future__ import annotations

import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts/lib"), str(ROOT)]

from aipe_vnext_m2.qualification.native import qualify_target_for_activation


def main() -> int:
    receipt = qualify_target_for_activation(ROOT)
    source = receipt.evidence()
    payload = {
        "schema_version": "AIPE_M2_REMEDIATION_RETRY_04_NATIVE_QUALIFICATION_V1",
        "status": source["native_status"],
        "runtime": source["runtime"],
        "target_tree": source["target_tree"],
        "relocated_tree": source["relocated_tree"],
        "module_provenance": source["module_provenance"],
        "native_compile": source["native_compile"],
        "native_suite": source["native_suite"],
        "qualification_target_identity": source["qualification_target_identity"],
        "receipt_id": source["receipt_id"],
        "receipt_hash": source["receipt_hash"],
        "trusted_lifecycle": source["trusted_lifecycle"],
        "persisted_receipt_is_trust_input": source["persisted_receipt_is_trust_input"],
        "decisive_boundaries": [
            "FORMAL_GATE_LIFECYCLE", "HUMAN_AUTHORITY_FORGERY", "FALSE_ACTIVE",
            "Q2_COMPLETION_AUTHORIZATION", "PRODUCTION_COMPLETION", "FORMAL_HG_Q3",
            "FORMAL_HG_Q4", "Q4_FINAL_CANONICALIZATION", "DYNAMIC_DRIVING_CONTROL", "ACTIVATION_ROLLBACK_REGISTRY",
            "HOST_OUTPUT_CONTRACT", "HOST_NORMALIZATION_BOUNDARY",
            "PRODUCTION_HOST_REQUEST_CONTRACT_TRANSMISSION",
            "MANDATORY_RESPONSE_VERSION", "EXPLICIT_VERSION_DISPATCH",
            "REGRESSION_TRUTH", "NO_FALLBACK",
        ],
        "external_host_calls": 0,
    }
    destination = ROOT / "evidence/35-native-runtime-qualification.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    suite = payload["native_suite"]
    print(json.dumps({
        "status": payload["status"], "total": suite["total"], "pass": suite["pass"],
        "failure": suite["failure"], "error": suite["error"],
        "runtime": payload["runtime"]["version_info"],
    }, ensure_ascii=False, sort_keys=True))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
