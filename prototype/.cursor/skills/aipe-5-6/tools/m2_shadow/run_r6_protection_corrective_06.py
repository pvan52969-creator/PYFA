#!/usr/bin/env python3
"""Capture C06 PRE/POST identities without writing any protected root."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
IMPLEMENTATION = WORKSPACE.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.packaging.identity import protected_baseline_identity, tree_identity  # noqa: E402
from r6_support import roots  # noqa: E402


EVIDENCE_PATH = Path("evidence/protection-identity-corrective-06-pre-post.json")


def snapshot() -> dict[str, object]:
    return {
        name: {
            "root": str(root),
            "full_filesystem_observation": asdict(tree_identity(root)),
            "protected_persistent_identity": asdict(protected_baseline_identity(root)),
        }
        for name, root in roots(IMPLEMENTATION).items()
    }


def main() -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--phase", choices=("pre", "post"), required=True)
    phase = parser.parse_args().phase; protected = roots(IMPLEMENTATION)
    writer = ShadowWriter(WORKSPACE, PathWritePolicy.create(
        [WORKSPACE], [root for name, root in protected.items() if not name.startswith("historical_failed_r6")],
    ))
    current = snapshot()
    if phase == "pre":
        result = {
            "schema_version": "AIPE_M2_R6_PROTECTION_CORRECTIVE_06_PRE_POST_V1",
            "pre": current, "post": {}, "protected_persistent_identities_unchanged": None,
            "historical_c05_immutable": None,
        }
    else:
        result = json.loads((WORKSPACE / EVIDENCE_PATH).read_text(encoding="utf-8")); result["post"] = current
        for name, observed in current.items():
            if result["pre"][name]["protected_persistent_identity"] != observed["protected_persistent_identity"]:
                raise RuntimeError(f"INVALIDATED_BY_PROTECTED_ROOT_MUTATION:{name}")
        result["protected_persistent_identities_unchanged"] = True
        result["historical_c05_immutable"] = (
            result["pre"]["historical_failed_r6_corrective_05_run"]["full_filesystem_observation"]
            == current["historical_failed_r6_corrective_05_run"]["full_filesystem_observation"]
        )
        if not result["historical_c05_immutable"]:
            raise RuntimeError("INVALIDATED_BY_HISTORICAL_C05_MUTATION")
    writer.write_text(EVIDENCE_PATH, json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"phase": phase, "protected_root_count": len(protected), "historical_c05": current["historical_failed_r6_corrective_05_run"]["full_filesystem_observation"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
