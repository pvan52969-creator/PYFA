#!/usr/bin/env python3
"""Capture protected state before and after Retry 04 without mutating it."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
AIPE = Path("/Users/zhangfan/Documents/AIPE")
CURRENT = Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")
ACTIVE = Path("/Users/zhangfan/.codex/runtime/aipe-vnext-m2/r7-runtime-evidence")
PRODUCT_ROOT = Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试")
RETRY03 = AIPE / "vnext-m2/implementation/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-remediation-retry-03"
REAUDIT03 = AIPE / "vnext-m2/audit/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-INDEPENDENT-EXIT-REAUDIT-RETRY-03"
RETRY02 = AIPE / "vnext-m2/implementation/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-remediation-retry-02"
REAUDIT02 = AIPE / "vnext-m2/audit/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-INDEPENDENT-EXIT-REAUDIT-RETRY-02"
ACTIVATION01 = AIPE / "vnext-m2/activation/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-ACTIVATION-01"
SMOKE = AIPE / "vnext-m2/smoke/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-REAL-HOST-GATE-SMOKE-01"


PROTECTED_ROOTS = {
    "installed_current": CURRENT,
    "live_shadow_binding": ACTIVE,
    "retry_03_candidate": RETRY03,
    "retry_03_independent_reaudit": REAUDIT03,
    "retry_02_candidate": RETRY02,
    "activation_01_stage_a_and_history": ACTIVATION01,
    "activation_01_failed_stage_b": ACTIVATION01 / "fresh-host-stage-b",
    "activation_01_rollback_evidence": ACTIVATION01 / "fresh-host-stage-b/17-rollback-package-verification.json",
    "retry_02_independent_reaudit": REAUDIT02,
    "pre_activation_real_host_smoke_01": SMOKE,
    "source_canary": PRODUCT_ROOT,
    "product_state": PRODUCT_ROOT / "aipe-quick",
    "accepted_decisions": PRODUCT_ROOT / "aipe-quick/product/human-decision-items.yaml",
    "canonical_baseline": PRODUCT_ROOT / "aipe-quick/design/canonical-design-baseline.yaml",
    "governance_closure": AIPE / "M2-GOVERNANCE-CLOSURE-UPDATE-01",
    "r9_recovery": AIPE / "vnext-m2/install-rollbacks",
}


def excluded(relative: Path) -> bool:
    return (
        any(part in {"__pycache__", ".pytest_cache"} for part in relative.parts)
        or relative.name in {".DS_Store", ".coverage"}
        or relative.name.startswith(".coverage.")
        or relative.suffix in {".pyc", ".pyo"}
    )


def identity(root: Path, *, core: bool = False) -> dict[str, Any]:
    if not root.exists() and not root.is_symlink():
        return {"root": str(root), "exists": False, "file_count": 0, "tree_sha256": None}
    base = root.resolve(strict=True)
    paths = [base] if base.is_file() or base.is_symlink() else sorted(
        base.rglob("*"), key=lambda item: item.relative_to(base).as_posix()
    )
    records = []
    for path in paths:
        relative = Path(path.name) if path == base else path.relative_to(base)
        if excluded(relative) or (core and relative.parts and relative.parts[0] == "evidence"):
            continue
        if path.is_symlink():
            kind, raw = "L", os.readlink(path).encode("utf-8")
        elif path.is_file():
            kind, raw = "F", path.read_bytes()
        else:
            continue
        records.append((relative.as_posix(), kind, hashlib.sha256(raw).digest()))
    digest = hashlib.sha256()
    for relative, kind, raw_digest in records:
        digest.update(kind.encode() + b"\0" + relative.encode() + b"\0" + raw_digest)
    return {
        "root": str(root), "exists": True, "file_count": len(records),
        "tree_sha256": digest.hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pre", "post"))
    args = parser.parse_args()
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    payload = {
        "schema_version": "AIPE_M2_REMEDIATION_RETRY_04_PROTECTION_V1",
        "phase": args.phase.upper(),
        "algorithm": "sha256(kind+NUL+relative_path+NUL+raw_file_digest), sorted; transients excluded",
        "roots": {name: identity(path) for name, path in PROTECTED_ROOTS.items()},
        "core_identities": {
            "installed_current": identity(CURRENT, core=True),
            "retry_03_candidate": identity(RETRY03, core=True),
        },
    }
    name = "01-protection-pre.json" if args.phase == "pre" else "38-protection-post.json"
    (evidence / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"phase": payload["phase"], "roots": len(payload["roots"])}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
