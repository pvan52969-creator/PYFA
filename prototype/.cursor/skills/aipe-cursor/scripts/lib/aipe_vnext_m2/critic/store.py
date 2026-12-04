"""Independent non-authoritative Finding persistence, outside Product history."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter

from .contracts import CriticContractError, canonical_hash, validate_finding_set


class FindingStore:
    def __init__(self, root: Path, policy: PathWritePolicy) -> None:
        self.root = policy.validate_write_target(root)
        self.writer = ShadowWriter(self.root, policy)

    def publish(self, critic_run_id: str, *, critic_run: Mapping[str, Any], finding_set: Mapping[str, Any]) -> dict[str, str]:
        safe_id = critic_run_id.replace("::", "-")
        if not safe_id or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for char in safe_id):
            raise ValueError("Unsafe Critic Run identity")
        run_path = self.writer.write_text(Path(safe_id) / "critic-run.json", json.dumps(critic_run, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        set_path = self.writer.write_text(Path(safe_id) / "finding-set.json", json.dumps(finding_set, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        return {"critic_run": str(run_path), "finding_set": str(set_path)}

    def read_verified(
        self,
        critic_run_id: str,
        *,
        candidate: Mapping[str, Any],
        evidence_catalog: Mapping[str, Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Read persisted bytes only after transitive Finding Set and run closure."""
        safe_id = critic_run_id.replace("::", "-")
        if not safe_id or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for char in safe_id):
            raise ValueError("Unsafe Critic Run identity")
        root = self.root / safe_id
        critic_run = json.loads((root / "critic-run.json").read_text(encoding="utf-8"))
        finding_set = validate_finding_set(
            json.loads((root / "finding-set.json").read_text(encoding="utf-8")),
            candidate,
            evidence_catalog=evidence_catalog,
        )
        raw_run = dict(critic_run)
        expected_run_hash = raw_run.pop("critic_run_hash", None)
        if canonical_hash(raw_run) != expected_run_hash:
            raise CriticContractError("Critic Run hash mismatch")
        if raw_run.get("critic_run_id") != critic_run_id:
            raise CriticContractError("Critic Run identity mismatch")
        if raw_run.get("finding_set_hash") != finding_set["finding_set_hash"]:
            raise CriticContractError("Critic Run Finding Set mismatch")
        critic_run["critic_run_hash"] = expected_run_hash
        return {"critic_run": critic_run, "finding_set": finding_set}
