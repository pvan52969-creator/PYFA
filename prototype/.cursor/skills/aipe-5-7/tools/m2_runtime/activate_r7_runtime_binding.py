#!/usr/bin/env python3
"""Trusted R7 install/runtime activation entry point.

This tool is for a future R7-B installer or isolated qualification. It is not a
Gate, Product, or normal SHADOW caller API.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys


SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))


def _configure_private_test_state(path: Path | None) -> None:
    if path is None:
        return
    os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE"] = "1"
    os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT"] = str(path.resolve())


def _spec(path: Path):
    from aipe_vnext_m2.governance.runtime_evidence import _RuntimeEvidenceSourceSpec

    value = json.loads(path.read_text(encoding="utf-8"))
    return _RuntimeEvidenceSourceSpec(
        execution_id=str(value["execution_id"]),
        lifecycle=str(value.get("lifecycle", "ACTIVE")),
        candidate_repository_root=Path(value["candidate_repository_root"]),
        sources={name: Path(source) for name, source in value["sources"].items()},
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "operation", choices=("prepare", "activate", "prepare-activate", "rollback", "status")
    )
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--binding-id")
    parser.add_argument("--private-test-state-root", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    _configure_private_test_state(args.private_test_state_root)

    from aipe_vnext_m2.governance.runtime_activation import (
        _activate_prepared_runtime_evidence_binding,
        _activate_runtime_evidence_binding,
        _prepare_runtime_evidence_binding,
        _rollback_active_runtime_evidence_binding,
        _runtime_activation_descriptor,
    )

    binding = None
    if args.operation == "prepare":
        if args.spec is None:
            parser.error("prepare requires --spec")
        binding = _prepare_runtime_evidence_binding(_spec(args.spec))
    elif args.operation == "activate":
        if not args.binding_id:
            parser.error("activate requires --binding-id")
        binding = _activate_prepared_runtime_evidence_binding(args.binding_id)
    elif args.operation == "prepare-activate":
        if args.spec is None:
            parser.error("prepare-activate requires --spec")
        binding = _activate_runtime_evidence_binding(_spec(args.spec))
    elif args.operation == "rollback":
        binding = _rollback_active_runtime_evidence_binding()

    payload = {
        "operation": args.operation.upper(),
        "binding": binding.descriptor() if binding is not None else None,
        "activation": _runtime_activation_descriptor() if args.operation != "prepare" else None,
        "effects": {
            "candidate_mutated": False,
            "decision_created": False,
            "gate_activated": False,
            "product_canonicalized": False,
        },
    }
    print("R7_RUNTIME_ACTIVATION_RESULT=" + json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
