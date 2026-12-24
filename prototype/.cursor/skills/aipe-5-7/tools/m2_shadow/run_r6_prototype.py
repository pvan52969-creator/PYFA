#!/usr/bin/env python3
"""Execute exactly one authorized real R6 Prototype Host call."""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
IMPLEMENTATION = WORKSPACE.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aipe_vnext_m2.packaging.identity import executable_tree_identity, file_sha256, tree_identity  # noqa: E402
from aipe_vnext_m2.prototype import BrowserValidator, ExecutingGoalDirectedPrototypeHost, GoalDirectedPrototypeRunner  # noqa: E402
from r6_support import accepted_inputs, roots  # noqa: E402


AUTHORIZATION_SCOPE = "AIPE_VNEXT_M2_R6_GOAL_DIRECTED_PROTOTYPE_FOCUSED_CORRECTIVE_01_ONLY"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-host-adapter", required=True)
    parser.add_argument("--provider-identity", required=True); parser.add_argument("--model-identity", required=True)
    parser.add_argument("--host-adapter-identity", required=True); parser.add_argument("--host-adapter-version", required=True)
    parser.add_argument("--prototype-run-id"); parser.add_argument("--frozen-executable-tree-hash", required=True)
    parser.add_argument("--authorization-scope", required=True); parser.add_argument("--authorized-call-count", type=int, required=True)
    parser.add_argument("--host-data-send-authorized", required=True)
    parser.add_argument("--codex-local-state-access-authorized", required=True)
    parser.add_argument("--codex-local-state-write-authorized", required=True)
    args = parser.parse_args()
    if args.authorization_scope != AUTHORIZATION_SCOPE:
        raise ValueError("R6_AUTHORIZATION_SCOPE_MISMATCH")
    if args.authorized_call_count != 1:
        raise ValueError("R6_AUTHORIZED_CALL_COUNT_MISMATCH")
    if args.host_data_send_authorized != "YES" or args.codex_local_state_access_authorized != "YES" or args.codex_local_state_write_authorized != "YES_FOR_CODEX_OWN_RUNTIME_STATE_ONLY":
        raise ValueError("R6_EXACT_AUTHORIZATION_FIELDS_MISSING")
    tree = executable_tree_identity(SKILL_ROOT)
    if args.frozen_executable_tree_hash != tree.tree_hash:
        raise ValueError("FROZEN_EXECUTABLE_TREE_HASH_MISMATCH")
    protected = roots(IMPLEMENTATION); pre = {name: tree_identity(path) for name, path in protected.items()}
    accepted, _ = accepted_inputs(IMPLEMENTATION)
    module_name, function_name = args.live_host_adapter.split(":", 1)
    host = ExecutingGoalDirectedPrototypeHost(
        getattr(importlib.import_module(module_name), function_name), provider_identity=args.provider_identity,
        model_identity=args.model_identity, adapter_identity=args.host_adapter_identity, adapter_version=args.host_adapter_version,
    )
    run_id = args.prototype_run_id or f"PROTOTYPE-R6-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    result = GoalDirectedPrototypeRunner(
        host, BrowserValidator(), r6_tree_hash=tree.tree_hash,
        prototype_contract_hash=file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_MANIFEST_V1.yaml"),
        reconciliation_contract_hash=file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_RECONCILIATION_V1.yaml"),
    ).run(workspace_root=WORKSPACE, prototype_run_id=run_id, require_real_host=True, **accepted)
    post = {name: tree_identity(path) for name, path in protected.items()}
    if pre != post:
        raise RuntimeError("INVALIDATED_BY_PROTECTED_ROOT_MUTATION")
    print(json.dumps({
        "status": result["status"], "prototype_run_id": run_id, "run_root": result["run_root"],
        "manifest_hash": result["manifest"]["manifest_hash"], "reconciliation_hash": result["reconciliation"]["reconciliation_hash"],
        "semantic_conflict_count": result["reconciliation"]["unresolved_material_semantic_conflict_count"],
        "responsive_375_valid": result["browser_validation"]["responsive_375_valid"],
        "responsive_1440_valid": result["browser_validation"]["responsive_1440_valid"],
        "r6_tree_hash": tree.tree_hash, "real_host_call_count": 1,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
