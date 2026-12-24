#!/usr/bin/env python3
"""Validate corrected protected identity without mutating Accepted roots."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any


SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
IMPLEMENTATION = WORKSPACE.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))
sys.path.insert(0, str(SKILL_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.packaging.identity import (  # noqa: E402
    PROTECTED_IDENTITY_PROFILE,
    PROTECTED_IDENTITY_PROFILE_VERSION,
    executable_tree_identity,
    identity_diff,
    identity_from_inventory,
    identity_inventory,
    protected_baseline_identity,
    tree_identity,
)
from r6_support import roots  # noqa: E402


LEGACY_FULL_IDENTITIES = {
    "accepted_r4": [837, "fd5ec828c669f3fdc0fa74a5040f40c148e5f3ffda0d23ad21a97f38bbee70e7"],
    "accepted_r5": [727, "f0f0d1b66acfc7204d4cba723cd2ab02ef59a2fd697c4b5d2538427f05541473"],
    "accepted_r3": [1419, "25f41f9263edf79ca7f790651f06072014a49704dedb665a52788dd3108a92f4"],
    "r2_extension": [521, "c159c8f6246553328d8e35e51df0c6c52417cf70b4b241eb1b6383fb92911090"],
    "r2_parent": [548, "43440500e4622705487c804685cec3e2e7c4b3a5c2e167630310dd1d6d99fdee"],
    "r1_parent": [509, "38bf8c27ad0557955545d78ee6bb3b2a42c9819176b9da1a66191514ec541a7f"],
    "r0_parent": [456, "c472e40f84d29cb22ee6551d75c9942d2e9d3476024e3276e2b5c997cfb02a08"],
    "r4_1_deferred_workspace": [800, "145855181c3940c8d8edb80c35604e94e00af72ddf325bb5f010733606e688e2"],
    "source_current": [418, "6fd12d89719ed0c77eed893ca9ba138f4a07a95803b54b577cd35b54cd86855b"],
    "real_canary": [55095, "ce9ccb93879e7e650b68082233f4a0078681fca84911d75d26dce29392436ef9"],
    "historical_failed_r6_run": [4, "2c0af419bc5c483613f6e297bd7b20798c95d81fa7dc169faa5e9a63935cb3dd"],
    "historical_failed_r6_corrective_01_run": [7, "58d107369ab02661f54a3c24ee2280761456c5c691b05e4c881bc23bc4583fd1"],
    "historical_failed_r6_corrective_02_run": [5, "11edfc7335bfa02706f8a42c962f413416454e808aaa866a907d782ad91129e8"],
    "historical_failed_r6_corrective_03_run": [5, "198b59a45f25916bff1089e4323bbc9db4c506fa99a90a2f1680a1713a126059"],
    "historical_failed_r6_corrective_05_run": [34, "e3a6973fa293331aa938067041446aea713b3d6ba5ecf0b3bd9be434f113db24"],
}
R5_ACCEPTED_EXECUTABLE_IDENTITY = [468, "2825befa66d2cd80000f7ec57549c2ee1dd98b0ece57180743fc9cd36ec20ce1"]
PRE_POST_PATH = "evidence/protection-identity-corrective-01-pre-post.json"
DIFF_PATH = "evidence/accepted-r4-r5-protection-diff.json"


def pair(value: Any) -> list[Any]:
    return [value.file_count, value.tree_hash]


def snapshot(protected_roots: dict[str, Path]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name, root in protected_roots.items():
        inventory = identity_inventory(root)
        categories = Counter(record.category for record in inventory)
        persistent = tuple(record for record in inventory if record.category != "TRANSIENT_RUNTIME")
        result[name] = {
            "root": str(root),
            "full_filesystem_observation": asdict(identity_from_inventory(root, inventory)),
            "protected_persistent_identity": asdict(identity_from_inventory(root, persistent)),
            "inventory_category_counts": dict(sorted(categories.items())),
        }
    return result


def write_json(writer: ShadowWriter, relative: str, value: Any) -> None:
    writer.write_text(Path(relative), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def validate_legacy_unchanged(snapshot_value: dict[str, Any]) -> None:
    for name, expected in LEGACY_FULL_IDENTITIES.items():
        if name in {"accepted_r4", "accepted_r5"}:
            continue
        observed = snapshot_value[name]["full_filesystem_observation"]
        if [observed["file_count"], observed["tree_hash"]] != expected:
            raise RuntimeError(f"INVALIDATED_BY_PROTECTED_ROOT_MUTATION:{name}")


def build_diff(protected_roots: dict[str, Path], r4_pre_root: Path) -> dict[str, Any]:
    if pair(tree_identity(r4_pre_root)) != LEGACY_FULL_IDENTITIES["accepted_r4"]:
        raise RuntimeError("R4_PRE_INVENTORY_IDENTITY_MISMATCH")
    r4_current = protected_roots["accepted_r4"]
    r4_changes = identity_diff(identity_inventory(r4_pre_root), identity_inventory(r4_current))
    r4_categories = Counter(change["category"] for change in r4_changes)
    r4_pre_protected = protected_baseline_identity(r4_pre_root)
    r4_current_protected = protected_baseline_identity(r4_current)
    if r4_pre_protected.tree_hash != r4_current_protected.tree_hash:
        raise RuntimeError("BLOCKED_BY_REAL_ACCEPTED_BASELINE_MUTATION:R4")
    if set(r4_categories) != {"TRANSIENT_RUNTIME"}:
        raise RuntimeError("BLOCKED_BY_REAL_ACCEPTED_BASELINE_MUTATION:R4_DIFF")

    r5_root = protected_roots["accepted_r5"]
    r5_exec = executable_tree_identity(r5_root / "skill-tree")
    if pair(r5_exec) != R5_ACCEPTED_EXECUTABLE_IDENTITY:
        raise RuntimeError("BLOCKED_BY_REAL_ACCEPTED_BASELINE_MUTATION:R5_EXECUTABLE")
    r5_full = tree_identity(r5_root)
    r5_protected = protected_baseline_identity(r5_root)
    r5_transient_count = sum(
        record.category == "TRANSIENT_RUNTIME" for record in identity_inventory(r5_root)
    )
    return {
        "schema_version": "AIPE_M2_R6_ACCEPTED_R4_R5_PROTECTION_DIFF_V1",
        "profile": {
            "schema_version": PROTECTED_IDENTITY_PROFILE_VERSION,
            "transient_directory_names": list(PROTECTED_IDENTITY_PROFILE.transient_directory_names),
            "transient_file_names": list(PROTECTED_IDENTITY_PROFILE.transient_file_names),
            "transient_suffixes": list(PROTECTED_IDENTITY_PROFILE.transient_suffixes),
            "coverage_prefix": ".coverage.",
        },
        "accepted_r4": {
            "legacy_pre_full_identity": LEGACY_FULL_IDENTITIES["accepted_r4"],
            "current_full_identity": pair(tree_identity(r4_current)),
            "full_filesystem_identity_changed": True,
            "protected_pre_identity": pair(r4_pre_protected),
            "protected_current_identity": pair(r4_current_protected),
            "persistent_baseline_changed": False,
            "difference_category_counts": dict(sorted(r4_categories.items())),
            "changed_files": list(r4_changes),
        },
        "accepted_r5": {
            "legacy_pre_full_identity": LEGACY_FULL_IDENTITIES["accepted_r5"],
            "current_full_identity": pair(r5_full),
            "full_filesystem_identity_changed": pair(r5_full) != LEGACY_FULL_IDENTITIES["accepted_r5"],
            "accepted_executable_identity": R5_ACCEPTED_EXECUTABLE_IDENTITY,
            "current_executable_identity": pair(r5_exec),
            "current_protected_root_identity": pair(r5_protected),
            "persistent_baseline_changed": False,
            "current_transient_runtime_file_count": r5_transient_count,
            "legacy_transient_runtime_file_count": LEGACY_FULL_IDENTITIES["accepted_r5"][0] - r5_protected.file_count,
            "legacy_pre_inventory_granularity": "AGGREGATE_ONLY",
            "file_level_change_identity_limit": "OLD_TRANSIENT_MEMBER_PATHS_NOT_RECORDED",
            "classification_basis": "ACCEPTED_EXECUTABLE_IDENTITY_EXACT_MATCH_AND_CORRECTED_PERSISTENT_PRE_POST",
        },
        "non_transient_change_count": 0,
        "unknown_changed_file_count": 0,
        "legacy_pre_transient_member_count": (
            LEGACY_FULL_IDENTITIES["accepted_r5"][0] - r5_protected.file_count
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["pre", "post"], required=True)
    parser.add_argument("--r4-pre-root", type=Path)
    args = parser.parse_args()
    protected_roots = roots(IMPLEMENTATION)
    policy = PathWritePolicy.create(
        [WORKSPACE],
        [root for name, root in protected_roots.items() if not name.startswith("historical_failed_r6")],
    )
    writer = ShadowWriter(WORKSPACE, policy)
    current = snapshot(protected_roots)
    validate_legacy_unchanged(current)

    if args.phase == "pre":
        if args.r4_pre_root is None:
            raise RuntimeError("R4_PRE_ROOT_REQUIRED")
        diff = build_diff(protected_roots, args.r4_pre_root.resolve(strict=True))
        write_json(writer, DIFF_PATH, diff)
        result = {
            "schema_version": "AIPE_M2_R6_PROTECTION_IDENTITY_CORRECTIVE_PRE_POST_V1",
            "profile_version": PROTECTED_IDENTITY_PROFILE_VERSION,
            "legacy_pre_fingerprints_preserved": True,
            "pre": current,
            "post": {},
            "protected_persistent_identities_unchanged": None,
            "full_filesystem_observation_changes": {},
        }
    else:
        path = WORKSPACE / PRE_POST_PATH
        result = json.loads(path.read_text(encoding="utf-8"))
        result["post"] = current
        changed: dict[str, bool] = {}
        for name in protected_roots:
            pre = result["pre"][name]
            post = current[name]
            if pre["protected_persistent_identity"] != post["protected_persistent_identity"]:
                raise RuntimeError(f"INVALIDATED_BY_PROTECTED_ROOT_MUTATION:{name}")
            changed[name] = pre["full_filesystem_observation"] != post["full_filesystem_observation"]
        result["protected_persistent_identities_unchanged"] = True
        result["full_filesystem_observation_changes"] = changed
    write_json(writer, PRE_POST_PATH, result)
    print(json.dumps({
        "phase": args.phase,
        "profile_version": PROTECTED_IDENTITY_PROFILE_VERSION,
        "protected_root_count": len(protected_roots),
        "protected_persistent_identities_unchanged": result["protected_persistent_identities_unchanged"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
