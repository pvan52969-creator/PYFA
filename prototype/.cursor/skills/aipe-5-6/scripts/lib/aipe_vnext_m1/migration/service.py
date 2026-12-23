from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Tuple

import yaml

from aipe_vnext_m1.compatibility import CompatibilityPolicy
from aipe_vnext_m1.persistence.atomic import atomic_write


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _encode(value: Mapping[str, Any]) -> bytes:
    return yaml.safe_dump(dict(value), allow_unicode=True, sort_keys=True).encode("utf-8")


@dataclass(frozen=True)
class MigrationResult:
    status: str
    migration_id: str
    target_root: str
    findings: Tuple[str, ...] = ()
    replayed: bool = False


@dataclass(frozen=True)
class FallbackResult:
    status: str
    receipt: str
    findings: Tuple[str, ...] = ()


class LegacyQuickMigrationService:
    """Project Legacy Quick into a separate vNext store without source mutation."""

    def __init__(self, policy: CompatibilityPolicy) -> None:
        self.policy = policy

    def migrate(self, runtime_path: Path, registry_path: Path, target_root: Path, *,
                migration_id: str, explicit_opt_in: bool,
                open_human_gates: int = 0, pending_external_requests: int = 0,
                uncommitted_results: int = 0) -> MigrationResult:
        runtime = yaml.safe_load(runtime_path.read_text(encoding="utf-8"))
        if not isinstance(runtime, dict):
            return MigrationResult("BLOCKED", migration_id, str(target_root), ("MALFORMED_RUNTIME",))
        registry = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
        if not isinstance(registry, dict):
            return MigrationResult("BLOCKED", migration_id, str(target_root), ("MALFORMED_REGISTRY",))
        assessment = self.policy.assess(
            runtime, source_profile="LEGACY_QUICK", explicit_opt_in=explicit_opt_in,
            open_human_gates=open_human_gates,
            pending_external_requests=pending_external_requests,
            uncommitted_results=uncommitted_results,
        )
        if not assessment.safe:
            return MigrationResult("BLOCKED", migration_id, str(target_root), assessment.findings)
        source_hashes = {"runtime": _sha256(runtime_path), "registry": _sha256(registry_path)}
        manifest_path = target_root / "migration-manifest.yaml"
        if manifest_path.exists():
            current = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
            if current.get("migration_id") == migration_id and current.get("source_hashes") == source_hashes:
                return MigrationResult("PASS", migration_id, str(target_root), replayed=True)
            return MigrationResult("REASSESSMENT_REQUIRED", migration_id, str(target_root),
                                   ("SOURCE_OR_MIGRATION_ID_CHANGED",))
        if target_root.exists() and any(target_root.iterdir()):
            return MigrationResult("BLOCKED", migration_id, str(target_root), ("TARGET_NOT_EMPTY",))

        target_root.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=f".{target_root.name}.", dir=target_root.parent))
        try:
            snapshot = {
                "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1", "execution_id": migration_id,
                "graph_id": "AIPE_QUICK_CONVERGENCE_GRAPH_V1", "current_node": assessment.canonical_node,
                "graph_version": "v1", "profile": "VNEXT_QUICK",
                "status": "READY", "repair_round": 0, "updated_at": _now(),
                "node_visits": {}, "edge_traversals": {},
            }
            manifest = {
                "schema_version": "AIPE_VNEXT_M1_MIGRATION_MANIFEST_V1", "migration_id": migration_id,
                "source_profile": "LEGACY_QUICK", "target_profile": "VNEXT_QUICK",
                "source_paths": {"runtime": str(runtime_path), "registry": str(registry_path)},
                "source_hashes": source_hashes, "canonical_node": assessment.canonical_node,
                "pinned_graph": {"graph_id": "AIPE_QUICK_CONVERGENCE_GRAPH_V1", "graph_version": "v1"},
                "created_at": _now(), "history_preserved": True, "source_mutation_forbidden": True,
            }
            event = {
                "schema_version": "AIPE_RUNTIME_EVENT_V1", "event_id": f"{migration_id}-migration",
                "event_type": "MIGRATION_COMPLETED", "occurred_at": _now(),
                "project_id": runtime.get("project_id", "legacy-quick-project"), "profile": "VNEXT_QUICK",
                "execution_id": migration_id, "correlation_id": migration_id, "causation_id": "",
                "graph_id": "AIPE_QUICK_CONVERGENCE_GRAPH_V1", "graph_version": "v1",
                "node_id": assessment.canonical_node, "payload": {"source_hashes": source_hashes},
                "evidence_refs": ["migration-manifest.yaml"],
            }
            atomic_write(staging / "runtime-snapshot.yaml", _encode(snapshot))
            atomic_write(staging / "migration-manifest.yaml", _encode(manifest))
            atomic_write(staging / "events" / f"{event['event_id']}.yaml", _encode(event))
            if target_root.exists():
                target_root.rmdir()
            os.replace(staging, target_root)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        if source_hashes != {"runtime": _sha256(runtime_path), "registry": _sha256(registry_path)}:
            raise RuntimeError("SOURCE_ASSET_MUTATION_DETECTED")
        return MigrationResult("PASS", migration_id, str(target_root))

    def fallback(self, vnext_root: Path, legacy_runtime_path: Path, *, safe_boundary: bool,
                 open_human_gates: int = 0, pending_external_requests: int = 0) -> FallbackResult:
        findings = []
        if not safe_boundary:
            findings.append("UNSAFE_EXECUTION_BOUNDARY")
        if open_human_gates:
            findings.append("OPEN_HUMAN_GATE")
        if pending_external_requests:
            findings.append("PENDING_EXTERNAL_REQUEST")
        if not (vnext_root / "migration-manifest.yaml").exists():
            findings.append("MIGRATION_MANIFEST_MISSING")
        if findings:
            return FallbackResult("BLOCKED", "", tuple(findings))
        receipt_path = vnext_root / "fallback" / "fallback-receipt.yaml"
        receipt = {
            "schema_version": "AIPE_VNEXT_M1_FALLBACK_RECEIPT_V1",
            "status": "FALLBACK_TO_LEGACY_MANUAL", "created_at": _now(),
            "legacy_runtime_path": str(legacy_runtime_path),
            "vnext_evidence_preserved": True, "vnext_events_preserved": True,
        }
        atomic_write(receipt_path, _encode(receipt))
        return FallbackResult("PASS", str(receipt_path))
