#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from aipe_vnext_m2.packaging.identity import protected_baseline_identity


AIPE_ROOT = Path(__file__).resolve().parents[6]
R7_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = R7_ROOT / "evidence"
ROOTS = {
    "accepted_r6_workspace": AIPE_ROOT / "vnext-m2/implementation/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1",
    "accepted_r6_exit_audit": AIPE_ROOT / "vnext-m2/exit-audits/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1",
    "accepted_r5": AIPE_ROOT / "vnext-m2/implementation/M2-R5-HUMAN-REVIEW-PROJECTION-v0.1",
    "accepted_r4": AIPE_ROOT / "vnext-m2/implementation/M2-R4-HOLISTIC-PRODUCT-CRITIC-v0.1",
    "accepted_r3": AIPE_ROOT / "vnext-m2/implementation/M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1",
    "r2_extension": AIPE_ROOT / "vnext-m2/implementation/M2-R2-AUTHORITY-VIEW-EXT-v0.1",
    "r2_guardrail": AIPE_ROOT / "vnext-m2/implementation/M2-R2-GUARDRAIL-v0.1",
    "r1": AIPE_ROOT / "vnext-m2/implementation/M2-R1-CANDIDATE-v0.1",
    "r0": AIPE_ROOT / "vnext-m2/implementation/M2-R0-FOUNDATION-v0.1",
    "r4_1_deferred": AIPE_ROOT / "vnext-m2/implementation/M2-R4.1-CRITIC-GUIDED-REVISION-v0.1",
    "source_current": Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
    "real_canary": Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
    "previous_r7_audits": AIPE_ROOT / "vnext-m2/exit-audits/M2-R7-Q1-Q2-CONSUMER-CUTOVER-v0.1",
}


def observe() -> dict[str, dict[str, object]]:
    result = {}
    for name, root in ROOTS.items():
        identity = protected_baseline_identity(root)
        result[name] = {
            "path": str(root),
            "file_count": identity.file_count,
            "tree_hash": identity.tree_hash,
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pre", "post"))
    args = parser.parse_args()
    identities = observe()
    mismatches: list[str] = []
    if args.phase == "post":
        pre = json.loads(
            (EVIDENCE / "trust-domain-corrective-protection-pre.json").read_text(encoding="utf-8")
        )
        for name, current in identities.items():
            if current != pre["identities"][name]:
                mismatches.append(name)
    payload = {
        "schema_version": "AIPE_M2_R7_TRUST_DOMAIN_CORRECTIVE_PROTECTION_V1",
        "phase": args.phase.upper(),
        "profile": "AIPE_PROTECTED_IDENTITY_PROFILE_V1",
        "status": "PASS" if not mismatches else "INVALIDATED_BY_PROTECTED_ROOT_MUTATION",
        "mismatches": mismatches,
        "identities": identities,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / f"trust-domain-corrective-protection-{args.phase}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": payload["status"], "mismatches": mismatches}))
    return 0 if not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(main())
