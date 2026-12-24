#!/usr/bin/env python3
"""Capture immutable-root identities for remediation retry 02."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
TRANSIENT_DIRS = {"__pycache__", ".pytest_cache"}
TRANSIENT_FILES = {".DS_Store", ".coverage"}
PROTECTED_ROOTS = {
    "installed_current": Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
    "active_binding": Path("/Users/zhangfan/.codex/runtime/aipe-vnext-m2/r7-runtime-evidence"),
    "previous_remediation": Path(
        "/Users/zhangfan/Documents/AIPE/vnext-m2/implementation/"
        "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-remediation-retry-01"
    ),
    "latest_reaudit": Path(
        "/Users/zhangfan/Documents/AIPE/vnext-m2/audit/"
        "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-INDEPENDENT-EXIT-REAUDIT-RETRY-01"
    ),
    "operational_validation_01": Path(
        "/Users/zhangfan/Documents/AIPE/M2-REAL-WORLD-QUICK-OPERATIONAL-VALIDATION-01"
    ),
    "rejected_candidate": Path(
        "/Users/zhangfan/Documents/AIPE/vnext-m2/implementation/"
        "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01"
    ),
    "independent_audit": Path(
        "/Users/zhangfan/Documents/AIPE/vnext-m2/audit/"
        "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-INDEPENDENT-EXIT-AUDIT"
    ),
    "governance_closure": Path(
        "/Users/zhangfan/Documents/AIPE/M2-GOVERNANCE-CLOSURE-UPDATE-01"
    ),
    "historical_product_state": Path(
        "/Users/zhangfan/Documents/product/AIPE-QUICK效果测试/aipe-quick"
    ),
    "accepted_decisions": Path(
        "/Users/zhangfan/Documents/product/AIPE-QUICK效果测试/"
        "aipe-quick/product/human-decision-items.yaml"
    ),
    "canonical_baseline": Path(
        "/Users/zhangfan/Documents/product/AIPE-QUICK效果测试/"
        "aipe-quick/design/canonical-design-baseline.yaml"
    ),
    "source_canary": Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
    "r9_recovery": Path("/Users/zhangfan/Documents/AIPE/vnext-m2/install-rollbacks"),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _excluded(relative: Path) -> bool:
    return (
        any(part in TRANSIENT_DIRS for part in relative.parts)
        or relative.name in TRANSIENT_FILES
        or relative.name.startswith(".coverage.")
        or relative.suffix in {".pyc", ".pyo"}
    )


def identity(root: Path) -> dict[str, Any]:
    base = root.resolve(strict=True)
    records: list[tuple[str, str, bytes]] = []
    if base.is_file():
        records.append((base.name, "F", bytes.fromhex(_sha256(base))))
    else:
        for path in sorted(base.rglob("*"), key=lambda item: item.relative_to(base).as_posix()):
            relative = path.relative_to(base)
            if _excluded(relative):
                continue
            if path.is_symlink():
                kind = "L"
                raw_digest = hashlib.sha256(os.readlink(path).encode()).digest()
            elif path.is_file():
                kind = "F"
                raw_digest = bytes.fromhex(_sha256(path))
            else:
                continue
            records.append((relative.as_posix(), kind, raw_digest))
    digest = hashlib.sha256()
    for relative, kind, raw_digest in records:
        digest.update(kind.encode() + b"\0" + relative.encode() + b"\0" + raw_digest)
    return {
        "root": str(base),
        "file_count": len(records),
        "tree_sha256": digest.hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pre", "post"))
    args = parser.parse_args()
    payload = {
        "schema_version": "AIPE_M2_REMEDIATION_RETRY_02_PROTECTION_V1",
        "phase": args.phase.upper(),
        "algorithm": "sha256(kind+NUL+relative_path+NUL+raw_file_digest), sorted; transient excluded",
        "roots": {name: identity(path) for name, path in PROTECTED_ROOTS.items()},
    }
    EVIDENCE.mkdir(exist_ok=True)
    name = "01-protection-pre.json" if args.phase == "pre" else "32-protection-post.json"
    (EVIDENCE / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({name: payload["roots"]}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
