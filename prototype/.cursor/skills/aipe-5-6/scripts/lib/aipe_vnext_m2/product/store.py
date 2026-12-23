"""Shadow-only Candidate Repository with recoverable atomic version publish."""

from __future__ import annotations

import copy
import fcntl
import threading
import sqlite3
from functools import wraps
import hashlib
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

from aipe_vnext_m2.compatibility.m1_atomic import atomic_write_bytes
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, WriteBoundaryError

from .contracts import (
    canonical_bytes,
    create_candidate,
    create_delta,
    create_lineage,
    validate_candidate_artifact,
    validate_commit_receipt,
    validate_delta,
    validate_lineage,
)
from . import contracts as _contracts
from .errors import (
    ARTIFACT_INTEGRITY_VIOLATION,
    ATOMIC_COMMIT_FAILED,
    CANDIDATE_NOT_FOUND,
    DUPLICATE_DELTA_CONFLICT,
    TRANSACTION_CLOSURE_VIOLATION,
    WRITE_BOUNDARY_VIOLATION,
    CandidateError,
)


FaultInjector = Callable[[str], None]


def serialized_write(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self.exclusive():
            return method(self, *args, **kwargs)
    return call


class CandidateRepository:
    """One authoritative shadow store per logical Candidate lineage."""

    def assess_candidate_binding_consumption(self, proposal):
        """Read exact canonical bytes/head; never rewrite runtime_binding_hash."""
        from aipe_vnext_m2.production.binding_continuity import paths, inventory
        from aipe_vnext_m2.production.role_authority import require
        workspace, _ = paths(proposal)
        require(self.root.resolve() == Path(proposal['repository_root']).resolve(),
                'CONTINUITY_PROJECT_OR_FIXTURE_MISMATCH')
        current = self.read(proposal['candidate_id'])
        exact = {k:current[k] for k in ('candidate_id','candidate_version','candidate_hash')}
        require(exact == proposal['fixed_subject']['candidate_ref'] and
                inventory(self.root) == proposal['candidate_inventory'] and
                current['metadata']['runtime_binding_hash'] == proposal['old_binding']['binding_hash'],
                'CONTINUITY_CANDIDATE_MISMATCH')
        require(proposal['fixed_subject']['project_ref']['candidate_id'] == current['candidate_id'],
                'CONTINUITY_PROJECT_OR_FIXTURE_MISMATCH')
        return {'owner':'product.CandidateRepository','candidate_ref':exact,
                'canonical_inventory':inventory(self.root),'old_binding_preserved':True}

    def __init__(self, root: Path, policy: PathWritePolicy, fault_injector: Optional[FaultInjector] = None, *, read_only: bool = False) -> None:
        self._mutex = threading.RLock()
        self._lock_depth = 0
        self._read_only = read_only
        self.policy = policy
        try:
            self.root = policy.validate_write_target(Path(root))
        except WriteBoundaryError as error:
            raise CandidateError(WRITE_BOUNDARY_VIOLATION, str(error)) from error
        self.fault_injector = fault_injector
        self._validation_cache: Dict[tuple[str, str], Dict[str, Any]] = {}
        if read_only:
            if not self.root.is_dir():
                raise CandidateError(CANDIDATE_NOT_FOUND, "Read-only repository missing")
        else:
            self._mkdir(self.root, parents=True, exist_ok=True)
            # Bootstrap preserves interrupted writes for explicit classification.

    @contextmanager
    def exclusive(self):
        """POSIX local-filesystem lock; every cooperating owner writer shares it."""
        self._require_writable()
        with self._mutex:
            if self._lock_depth:
                self._lock_depth += 1
                try:
                    yield
                finally:
                    self._lock_depth -= 1
                return
            path = self._validate_path(self.root / '.writer.lock')
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                self._lock_depth = 1
                yield
            finally:
                self._lock_depth = 0
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    def _sync_directory(self, path):
        fd = os.open(self._validate_path(path), os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _require_writable(self) -> None:
        from aipe_vnext_m2.production.execution_admission import deny_scoped_candidate_effect,deny_consumed_candidate_write
        deny_scoped_candidate_effect()
        deny_consumed_candidate_write()
        from aipe_vnext_m2.kernel.authority_scope import require_candidate_write
        require_candidate_write()
        if self._read_only:
            raise CandidateError(WRITE_BOUNDARY_VIOLATION, "READ_ONLY_REPOSITORY")

    def _validate_path(self, path: Path) -> Path:
        lexical = Path(path).expanduser()
        try:
            resolved = self.policy.validate_write_target(lexical)
        except WriteBoundaryError as error:
            raise CandidateError(WRITE_BOUNDARY_VIOLATION, str(error)) from error
        if lexical.is_absolute():
            try:
                relative = lexical.relative_to(self.root)
            except ValueError:
                relative = None
            if relative is not None:
                current = self.root
                for part in relative.parts:
                    current = current / part
                    if current.is_symlink():
                        raise CandidateError(WRITE_BOUNDARY_VIOLATION, f"symlink write surface: {current}")
        return resolved

    def _mkdir(self, path: Path, *, parents: bool = False, exist_ok: bool = False) -> Path:
        self._require_writable()
        target = self._validate_path(path)
        target.mkdir(parents=parents, exist_ok=exist_ok)
        return target

    def _read_json(self, path: Path) -> Dict[str, Any]:
        target = self._validate_path(path)
        try:
            value = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise CandidateError(ARTIFACT_INTEGRITY_VIOLATION, f"Unreadable JSON artifact: {target}") from error
        if not isinstance(value, dict):
            raise CandidateError(TRANSACTION_CLOSURE_VIOLATION, f"Expected mapping: {target}")
        return value

    def _write_json(self, path: Path, value: Mapping[str, Any]) -> None:
        self._require_writable()
        target = self._validate_path(path)
        self._validate_path(target.parent)
        atomic_write_bytes(target, canonical_bytes(value) + b"\n")

    def _replace(self, source: Path, destination: Path) -> None:
        self._require_writable()
        source_target = self._validate_path(source)
        destination_target = self._validate_path(destination)
        self._validate_path(source_target.parent)
        self._validate_path(destination_target.parent)
        os.replace(source_target, destination_target)
        self._sync_directory(destination_target.parent)
        self._sync_directory(source_target.parent)

    def _remove(self, path: Path) -> None:
        self._require_writable()
        lexical = Path(path)
        self._validate_path(lexical)
        self._validate_path(lexical.parent)
        if lexical.is_symlink() or lexical.is_file():
            lexical.unlink()
        elif lexical.is_dir():
            shutil.rmtree(lexical)

    def _candidate_dir(self, candidate_id: str) -> Path:
        if not candidate_id or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_:" for char in candidate_id):
            raise CandidateError(WRITE_BOUNDARY_VIOLATION, "unsafe candidate identity")
        return self._validate_path(self.root / candidate_id)

    def _version_dir(self, candidate_id: str, version: int) -> Path:
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise CandidateError(TRANSACTION_CLOSURE_VIOLATION, "Candidate version must be positive")
        return self._validate_path(self._candidate_dir(candidate_id) / "versions" / f"{version:08d}")

    def _fault(self, point: str) -> None:
        if self.fault_injector is not None:
            self.fault_injector(point)

    @staticmethod
    def _require(condition: bool, detail: str) -> None:
        if not condition:
            raise CandidateError(TRANSACTION_CLOSURE_VIOLATION, detail)

    @serialized_write
    def create(self, candidate_id: str, metadata: Mapping[str, Any], content: Mapping[str, Any]) -> Dict[str, Any]:
        candidate = create_candidate(candidate_id, metadata, content)
        target = self._candidate_dir(candidate_id)
        if target.exists() or target.is_symlink():
            raise CandidateError(DUPLICATE_DELTA_CONFLICT, f"Candidate already exists: {candidate_id}")
        staging_root = self._mkdir(self.root / ".staging", parents=True, exist_ok=True)
        self._validate_path(staging_root)
        stage = self._validate_path(Path(tempfile.mkdtemp(prefix=f"create-{candidate_id}-", dir=str(staging_root))))
        promoted = False
        try:
            version_dir = self._mkdir(stage / "versions" / "00000001", parents=True)
            self._write_json(version_dir / "candidate.json", candidate)
            lineage = create_lineage({
                "candidate_id": candidate_id,
                "candidate_version": 1,
                "previous_version": None,
                "base_version": None,
                "delta_id": None,
                "delta_hash": None,
                "producer_identity": metadata.get("created_by", "SHADOW_FIXTURE"),
                "sequence": 1,
                "trace_refs": candidate["traceability_refs"],
            })
            self._write_json(version_dir / "lineage.json", lineage)
            self._write_json(stage / "current.json", {"candidate_id": candidate_id, "candidate_version": 1})
            self._mkdir(stage / "deltas")
            self._replace(stage, target)
            promoted = True
            self._validate_version_closure(candidate_id, 1)
            return copy.deepcopy(candidate)
        except Exception as error:
            if stage.exists() or stage.is_symlink():
                self._remove(stage)
            if promoted and (target.exists() or target.is_symlink()):
                self._remove(target)
            if isinstance(error, CandidateError):
                raise
            raise CandidateError(ATOMIC_COMMIT_FAILED, str(error)) from error

    def _load_candidate(self, candidate_id: str, version: int) -> Dict[str, Any]:
        path = self._version_dir(candidate_id, version) / "candidate.json"
        if not path.exists():
            raise CandidateError(CANDIDATE_NOT_FOUND, f"{candidate_id}@{version}")
        return self._validate_candidate_artifact(self._read_json(path))

    @contextmanager
    def _validation_scope(self):
        """Keep validation reuse inside this repository runtime instance."""
        yield

    def _validate_candidate_artifact(self, value: Mapping[str, Any]) -> Dict[str, Any]:
        # Bind reuse to content and schema identity; discard it at operation end.
        content_identity = hashlib.sha256(canonical_bytes(value)).hexdigest()
        schema_identity = hashlib.sha256(
            canonical_bytes(_contracts._schema_contract(_contracts._CANDIDATE_SCHEMA))
        ).hexdigest()
        key = (content_identity, schema_identity)
        if self._validation_cache is not None and key in self._validation_cache:
            return copy.deepcopy(self._validation_cache[key])
        validated = validate_candidate_artifact(value)
        if self._validation_cache is not None:
            self._validation_cache[key] = copy.deepcopy(validated)
        return validated

    def _read_current_pointer(self, candidate_id: str) -> int:
        candidate_dir = self._candidate_dir(candidate_id)
        if not candidate_dir.exists():
            raise CandidateError(CANDIDATE_NOT_FOUND, candidate_id)
        pointer = self._read_json(candidate_dir / "current.json")
        self._require(pointer.get("candidate_id") == candidate_id, "Current pointer candidate mismatch")
        version = pointer.get("candidate_version")
        self._require(isinstance(version, int) and not isinstance(version, bool) and version >= 1,
                      "Current pointer version invalid")
        return int(version)

    def _validate_version_closure(self, candidate_id: str, version: int, *, artifact_dir: Optional[Path] = None) -> Dict[str, Any]:
        version_dir = artifact_dir if artifact_dir is not None else self._version_dir(candidate_id, version)
        self._require(version_dir.exists() and version_dir.is_dir(), f"Candidate version missing: {candidate_id}@{version}")
        required = ["candidate.json", "lineage.json"]
        if version > 1:
            required.extend(["delta.json", "receipt.json", "diff.json", "trace.json", "journal.json"])
        for name in required:
            path = self._validate_path(version_dir / name)
            self._require(path.exists() and path.is_file(), f"Version artifact missing: {candidate_id}@{version}/{name}")

        candidate = self._validate_candidate_artifact(self._read_json(version_dir / "candidate.json"))
        lineage = validate_lineage(self._read_json(version_dir / "lineage.json"))
        self._require(candidate["candidate_id"] == candidate_id, "Candidate id mismatch")
        self._require(candidate["candidate_version"] == version, "Candidate version mismatch")
        self._require(lineage["candidate_id"] == candidate_id, "Lineage candidate id mismatch")
        self._require(lineage["candidate_version"] == version, "Lineage candidate version mismatch")
        self._require(lineage["sequence"] == version, "Lineage sequence mismatch")

        result: Dict[str, Any] = {"candidate": candidate, "lineage": lineage}
        if version == 1:
            self._require(candidate.get("parent_version") is None, "Root Candidate parent must be null")
            self._require(candidate.get("committed_delta_id") is None, "Root Candidate delta id must be null")
            self._require(candidate.get("committed_delta_hash") is None, "Root Candidate delta hash must be null")
            self._require(lineage["previous_version"] is None, "Root Lineage previous version must be null")
            self._require(lineage["base_version"] is None, "Root Lineage base version must be null")
            self._require(lineage["delta_id"] is None and lineage["delta_hash"] is None,
                          "Root Lineage delta binding must be null")
            return result

        delta = validate_delta(self._read_json(version_dir / "delta.json"))
        receipt = validate_commit_receipt(self._read_json(version_dir / "receipt.json"))
        diff = self._read_json(version_dir / "diff.json")
        trace = self._read_json(version_dir / "trace.json")
        journal = self._read_json(version_dir / "journal.json")
        parent_version = version - 1
        parent = self._load_candidate(candidate_id, parent_version)

        self._require(candidate["parent_version"] == parent_version, "Candidate parent version mismatch")
        self._require(candidate["committed_delta_id"] == delta["delta_id"], "Candidate delta id mismatch")
        self._require(candidate["committed_delta_hash"] == delta["delta_hash"], "Candidate delta hash mismatch")
        self._require(delta["base_candidate_id"] == candidate_id, "Delta candidate id mismatch")
        self._require(delta["base_candidate_version"] == parent_version, "Delta base version mismatch")
        self._require(receipt["candidate_id"] == candidate_id, "Receipt candidate id mismatch")
        self._require(receipt["idempotency_verdict"] == "COMMITTED", "Persisted Receipt must be COMMITTED")
        self._require(receipt["candidate_version"] == version, "Receipt candidate version mismatch")
        self._require(receipt["base_candidate_version"] == parent_version, "Receipt base version mismatch")
        self._require(receipt["delta_id"] == delta["delta_id"], "Receipt Delta id mismatch")
        self._require(receipt["delta_hash"] == delta["delta_hash"], "Receipt Delta hash mismatch")
        self._require(receipt["candidate_hash"] == candidate["candidate_hash"], "Receipt Candidate hash mismatch")
        self._require(receipt["commit_id"] == f"COMMIT::{candidate_id}::{version:08d}", "Receipt commit id mismatch")
        self._require(lineage["previous_version"] == parent_version, "Lineage previous version mismatch")
        self._require(lineage["base_version"] == parent_version, "Lineage base version mismatch")
        self._require(lineage["delta_id"] == delta["delta_id"], "Lineage Delta id mismatch")
        self._require(lineage["delta_hash"] == delta["delta_hash"], "Lineage Delta hash mismatch")
        self._require(parent["candidate_version"] == parent_version, "Lineage parent Candidate missing")
        self._require(diff.get("candidate_id") == candidate_id and diff.get("from_version") == parent_version
                      and diff.get("to_version") == version, "Diff binding mismatch")
        self._require(trace.get("candidate_id") == candidate_id and trace.get("candidate_version") == version
                      and trace.get("delta_id") == delta["delta_id"], "Trace binding mismatch")
        self._require(journal.get("status") == "COMMITTED" and journal.get("commit_id") == receipt["commit_id"]
                      and journal.get("candidate_id") == candidate_id and journal.get("candidate_version") == version
                      and journal.get("delta_id") == delta["delta_id"], "Journal binding mismatch")
        result.update({"delta": delta, "receipt": receipt, "diff": diff, "trace": trace, "journal": journal})
        return result

    def _validate_chain_through(self, candidate_id: str, version: int) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for current in range(1, version + 1):
            result = self._validate_version_closure(candidate_id, current)
        return result

    def _validate_current_chain(self, candidate_id: str) -> int:
        current = self._read_current_pointer(candidate_id)
        self._validate_chain_through(candidate_id, current)
        return current

    def read(self, candidate_id: str, version: Optional[int] = None) -> Dict[str, Any]:
        with self._validation_scope():
            if version is None:
                version = self._validate_current_chain(candidate_id)
            elif not self._version_dir(candidate_id, version).exists():
                raise CandidateError(CANDIDATE_NOT_FOUND, f"{candidate_id}@{version}")
            return copy.deepcopy(self._validate_chain_through(candidate_id, version)["candidate"])

    def current_version(self, candidate_id: str) -> int:
        return self._validate_current_chain(candidate_id)

    @serialized_write
    def submit_delta(self, value: Mapping[str, Any]) -> Dict[str, Any]:
        delta = create_delta(value)
        candidate_dir = self._candidate_dir(delta["base_candidate_id"])
        if not candidate_dir.exists():
            raise CandidateError(CANDIDATE_NOT_FOUND, delta["base_candidate_id"])
        self.read(delta["base_candidate_id"], int(delta["base_candidate_version"]))
        path = self._validate_path(candidate_dir / "deltas" / f"{delta['delta_id']}.json")
        if path.exists():
            current = validate_delta(self._read_json(path))
            if current["delta_hash"] != delta["delta_hash"]:
                raise CandidateError(DUPLICATE_DELTA_CONFLICT, delta["delta_id"])
            return current
        self._write_json(path, delta)
        return copy.deepcopy(delta)

    def load_delta(self, candidate_id: str, delta_id: str) -> Dict[str, Any]:
        path = self._validate_path(self._candidate_dir(candidate_id) / "deltas" / f"{delta_id}.json")
        if not path.exists():
            raise CandidateError(CANDIDATE_NOT_FOUND, f"delta:{delta_id}")
        return validate_delta(self._read_json(path))

    def find_receipt(self, candidate_id: str, delta_id: str) -> Optional[Dict[str, Any]]:
        current = self._validate_current_chain(candidate_id)
        for version in range(2, current + 1):
            receipt = self._validate_version_closure(candidate_id, version)["receipt"]
            if receipt["delta_id"] == delta_id:
                return copy.deepcopy(receipt)
        return None

    def resolve_evaluation_binding_closure(
        self,
        candidate_id: str,
        baseline_version: int,
        subject_version: int,
        shadow_execution_id: str,
    ) -> Dict[str, Any]:
        """Resolve canonical persisted history for an R2 Evaluation Binding."""
        current_version = self._validate_current_chain(candidate_id)
        self._require(
            current_version == subject_version,
            f"Evaluation Binding subject is not current: {candidate_id}@{subject_version}",
        )
        self._require(
            1 <= baseline_version <= subject_version,
            "Evaluation Binding baseline version invalid",
        )
        subject = self._validate_chain_through(candidate_id, subject_version)["candidate"]
        steps = []
        for version in range(baseline_version + 1, subject_version + 1):
            closure = self._validate_version_closure(candidate_id, version)
            persisted_delta = self.load_delta(candidate_id, closure["delta"]["delta_id"])
            self._require(
                persisted_delta == closure["delta"],
                f"Persisted Delta fork: {candidate_id}@{version}",
            )
            self._require(
                closure["receipt"].get("shadow_execution_id") == shadow_execution_id,
                f"Evaluation Binding execution mismatch: {candidate_id}@{version}",
            )
            steps.append({
                "candidate_version": version,
                "candidate_hash": closure["candidate"]["candidate_hash"],
                "lineage": closure["lineage"],
                "receipt": closure["receipt"],
            })
        return copy.deepcopy({"candidate": subject, "lineage_steps": steps})

    @serialized_write
    def publish_version(
        self,
        candidate: Mapping[str, Any],
        delta: Mapping[str, Any],
        receipt: Mapping[str, Any],
        lineage: Mapping[str, Any],
        diff: Mapping[str, Any],
        trace: Mapping[str, Any],
    ) -> None:
        candidate = validate_candidate_artifact(candidate)
        delta = validate_delta(delta)
        receipt = validate_commit_receipt(receipt)
        lineage = validate_lineage(lineage)
        candidate_id = str(candidate["candidate_id"])
        candidate_dir = self._candidate_dir(candidate_id)
        version = int(candidate["candidate_version"])
        version_dir = self._version_dir(candidate_id, version)
        self._require(self._validate_current_chain(candidate_id) == delta["base_candidate_version"], "BASE_VERSION_CONFLICT")
        pending = self.observe_recovery(candidate_id, validate_committed=False)
        self._require(not pending["pending"] and not pending["blockers"], "UNRESOLVED_RECOVERY_FACTS")
        if version_dir.exists() or version_dir.is_symlink():
            raise CandidateError(DUPLICATE_DELTA_CONFLICT, f"Candidate version exists: {candidate_id}@{version}")
        staging_root = self._mkdir(self.root / ".staging", parents=True, exist_ok=True)
        self._validate_path(staging_root)
        stage = self._validate_path(Path(tempfile.mkdtemp(
            prefix=f"commit-{candidate_id}-{delta['delta_id']}-", dir=str(staging_root)
        )))
        promoted = False
        expected = {'candidate.json': candidate, 'delta.json': delta, 'lineage.json': lineage,
                    'diff.json': diff, 'trace.json': trace, 'receipt.json': receipt,
                    'journal.json': {'schema_version': 'AIPE_M2_CANDIDATE_COMMIT_JOURNAL_V1',
                                    'commit_id': receipt['commit_id'], 'status': 'COMMITTED',
                                    'candidate_id': candidate_id, 'candidate_version': version, 'delta_id': delta['delta_id']}}
        try:
            self._write_json(stage / "candidate.json", candidate)
            self._fault("after_candidate_staged")
            self._write_json(stage / "delta.json", delta)
            self._write_json(stage / "lineage.json", lineage)
            self._write_json(stage / "diff.json", diff)
            self._write_json(stage / "trace.json", trace)
            self._write_json(stage / "receipt.json", receipt)
            self._write_json(stage / "journal.json", {
                "schema_version": "AIPE_M2_CANDIDATE_COMMIT_JOURNAL_V1",
                "commit_id": receipt["commit_id"],
                "status": "COMMITTED",
                "candidate_id": candidate_id,
                "candidate_version": version,
                "delta_id": delta["delta_id"],
            })
            self._sync_directory(stage)
            self._sync_directory(staging_root)
            self._fault("before_candidate_replace")
            self._replace(stage, version_dir)
            promoted = True
            self._fault("after_candidate_replace")
            self._validate_version_closure(candidate_id, version)
            self._write_json(candidate_dir / "current.json", {"candidate_id": candidate_id, "candidate_version": version})
            self._validate_current_chain(candidate_id)
        except Exception as error:
            if stage.exists() or stage.is_symlink():
                self._discard_aborted_artifacts(stage, expected)
            if promoted and (version_dir.exists() or version_dir.is_symlink()):
                try:
                    current_version = self._read_current_pointer(candidate_id)
                except CandidateError:
                    current_version = version
                if current_version < version:
                    self._discard_aborted_artifacts(version_dir, expected)
            if isinstance(error, CandidateError):
                raise
            raise CandidateError(ATOMIC_COMMIT_FAILED, str(error)) from error

    def list_versions(self, candidate_id: str) -> List[int]:
        current = self._validate_current_chain(candidate_id)
        return list(range(1, current + 1))

    def receipt(self, candidate_id: str, version: int) -> Optional[Dict[str, Any]]:
        version_dir = self._version_dir(candidate_id, version)
        if not version_dir.exists() or version == 1:
            return None
        return copy.deepcopy(self._validate_chain_through(candidate_id, version)["receipt"])

    def lineage(self, candidate_id: str, version: int) -> Dict[str, Any]:
        return copy.deepcopy(self._validate_chain_through(candidate_id, version)["lineage"])

    def diff(self, candidate_id: str, version: int) -> Dict[str, Any]:
        if version == 1:
            self._validate_chain_through(candidate_id, version)
            return {"schema_version": "AIPE_M2_CANDIDATE_DIFF_V1", "candidate_id": candidate_id,
                    "from_version": None, "to_version": version, "collections": {}, "scalar_changes": {}}
        return copy.deepcopy(self._validate_chain_through(candidate_id, version)["diff"])

    def _discard_aborted_artifacts(self, path, expected):
        """Classify exact artifacts from this failed writer before explicit rollback.

        Unknown bytes, temporary files, or another writer's content are retained.
        This policy never classifies an interrupted prior process as disposable.
        """
        if not path.exists():
            return
        try:
            present = list(path.iterdir())
            self._require(all(p.name in expected and p.is_file() and
                              self._read_json(p) == expected[p.name] for p in present),
                          'ABORTED_ARTIFACTS_NOT_PROVEN_DISPOSABLE')
        except (OSError, ValueError, CandidateError):
            return
        self._remove(path)
        self._sync_directory(path.parent)

    def _artifact_identity(self, path):
        rows = []
        for item in sorted(path.rglob('*')):
            self._validate_path(item)
            if item.is_file():
                rows.append((str(item.relative_to(path)), hashlib.sha256(item.read_bytes()).hexdigest()))
        return hashlib.sha256(canonical_bytes({'files': rows})).hexdigest()

    def _validate_recovery_closure(self, candidate_id, version, path):
        closure = self._validate_version_closure(candidate_id, version, artifact_dir=path)
        from .contracts import apply_delta
        from .diff import structured_diff
        base = self.read(candidate_id, version - 1)
        delta = closure['delta']
        self._require(self.load_delta(candidate_id, delta['delta_id']) == delta, 'PERSISTED_DELTA_CONFLICT')
        self._require(apply_delta(base, delta) == closure['candidate'], 'RECOVERY_CANDIDATE_DERIVATION_MISMATCH')
        self._require(structured_diff(base, closure['candidate']) == closure['diff'], 'RECOVERY_DIFF_MISMATCH')
        refs = sorted(base.get('traceability_refs', []) + delta.get('trace_refs', []) + delta.get('authority_refs', []),
                      key=lambda item: (item.get('ref_type', ''), item.get('ref_id', '')))
        self._require(closure['lineage'] == create_lineage({
            'candidate_id': candidate_id, 'candidate_version': version, 'previous_version': version - 1,
            'base_version': version - 1, 'delta_id': delta['delta_id'], 'delta_hash': delta['delta_hash'],
            'producer_identity': delta['producer_identity'], 'sequence': version, 'trace_refs': refs}),
            'RECOVERY_LINEAGE_MISMATCH')
        self._require(closure['journal'] == {
            'schema_version': 'AIPE_M2_CANDIDATE_COMMIT_JOURNAL_V1', 'commit_id': closure['receipt']['commit_id'],
            'status': 'COMMITTED', 'candidate_id': candidate_id, 'candidate_version': version,
            'delta_id': delta['delta_id']}, 'RECOVERY_JOURNAL_MISMATCH')
        trace = closure['trace']
        self._require(set(trace) == {'schema_version', 'candidate_id', 'candidate_version', 'delta_id',
                      'source_authority_refs', 'decision_refs', 'assumption_refs', 'capability_refs', 'trace_refs'} and
                      trace['schema_version'] == 'AIPE_M2_CANDIDATE_TRACE_V1', 'RECOVERY_TRACE_STRUCTURE_MISMATCH')
        for key, value in {'source_authority_refs': delta['authority_refs'], 'decision_refs': delta['decision_dependencies'],
                           'assumption_refs': delta['assumption_dependencies'], 'capability_refs': delta['capability_dependencies'],
                           'trace_refs': refs}.items():
            self._require(trace.get(key) == value, 'RECOVERY_TRACE_MISMATCH:' + key)
        if delta.get('producer_identity') == 'AGENT_LED_PRODUCT_COMPLETION':
            self._validate_q2_support(closure)
        return closure

    def _validate_q2_support(self, closure):
        from aipe_vnext_m2.production.support import validate_persisted_support_record, _unsealed, _validate_output
        from aipe_vnext_m2.production.q2_effect import Q2EffectOwner
        from .contracts import content_hash
        delta = closure['delta']
        ref = delta.get('narrative_support_ref', {})
        digest = ref.get('sha256', '')
        self._require(ref.get('ref_id') == 'SUPPORT::' + digest and len(digest) == 64, 'SUPPORT_REF_MISSING')
        record = self._read_json(self.root / '.support' / (digest + '.json'))
        validate_persisted_support_record(record, digest)
        self._require(record['request']['delta'] == _unsealed(delta), 'SUPPORT_DELTA_MISMATCH')
        base = self.read(delta['base_candidate_id'], delta['base_candidate_version'])
        self._require(record['request']['product_context']['candidate'] == base, 'SUPPORT_BASE_MISMATCH')
        for claim in delta.get('claim_provenance', []):
            self._require(claim.get('support_assessment_ref') == ref, 'SUPPORT_REF_CONFLICT')
        # Read the existing effect owner; never enroll or execute a Host.
        enrollment = self._read_json(self.root.parent / 'q2-product-effects' / 'enrolled.json')
        owner = Q2EffectOwner(self.root.parent, enrollment['scope'])
        with __import__('contextlib').closing(owner._connect()) as db:
            db.execute('BEGIN')
            operations, _, _ = owner._validated(db)
            matches = [h for key, h in operations.items() if key == record.get('q2_effect_ref', {}).get('operation_id')]
            self._require(len(matches) == 1 and len(matches[0]) == 2, 'SUPPORT_EFFECT_MISSING')
            history = matches[0]
            identity = history[0]['identity']
            terminal = history[-1]
            self._require(identity['operation_type'] == 'Q2_SUPPORT_ASSESSMENT' and terminal['kind'] == 'COMPLETED_SUCCESS', 'SUPPORT_EFFECT_NOT_COMPLETE')
            self._require(terminal['outcome']['result_hash'] == record['q2_effect_ref']['result_hash'], 'SUPPORT_EFFECT_REF_MISMATCH')
            self._require(owner.read_request(identity) == record['request'] and terminal['outcome']['result']['response'] == record['output'], 'SUPPORT_EFFECT_CONTENT_MISMATCH')
            owner._dependency(operations, identity)
            self._require(content_hash(_validate_output(delta, record['output'])) ==
                          terminal['outcome']['result']['normalized_hash'], 'SUPPORT_NORMALIZED_RESULT_MISMATCH')
        self._require(record['repository_identity'] == identity['repository_identity'], 'SUPPORT_REPOSITORY_MISMATCH')
        from types import SimpleNamespace
        from aipe_vnext_m1.persistence import HumanResponseStore, HumanGateCommitStore
        from aipe_vnext_m2.gates.transaction_completeness import inspect_persisted_formal_boundaries
        from aipe_vnext_m2.production.q2_effect import operation_identity, session_scope
        from aipe_vnext_m2.gates.contracts import canonical_hash
        workspace = self.root.parent
        session = self._read_json(workspace / 'human-decisions/session.json')
        historical_binding = SimpleNamespace(binding_id=identity['production_binding_id'], binding_hash=identity['production_binding_hash'])
        self._require(session['candidate_id'] == delta['base_candidate_id'] and
                      session_scope(workspace, self, historical_binding, session) == owner.scope, 'Q2_SESSION_SCOPE_MISMATCH')
        view = SimpleNamespace(repository=self, candidate_id=delta['base_candidate_id'], production_binding=historical_binding,
            human_decision_port=SimpleNamespace(root=workspace / 'human-decisions', _session=lambda: session['product_session_id']),
            dispatcher=SimpleNamespace(human_responses=HumanResponseStore(workspace / 'formal-gate-runtime'),
                                       human_gate_commits=HumanGateCommitStore(workspace / 'formal-gate-runtime')))
        matches = []
        for path, boundary in inspect_persisted_formal_boundaries(view):
            if boundary['context']['gate_id'] == 'HG-Q2' and boundary['outcome'] == 'ACCEPT':
                q2 = self._read_json(path)
                expected = operation_identity(owner.scope, q2, boundary)
                if all(identity.get(k) == v for k, v in expected.items() if k != 'operation_type'):
                    matches.append(q2)
        self._require(len(matches) == 1, 'Q2_FORMAL_SOURCE_MISSING_OR_AMBIGUOUS')
        q2 = matches[0]
        human, accepted = q2['canonical_human_evidence'], q2['result']['accepted_decision']
        self._require(q2['result']['candidate'] == base, 'Q2_BASE_CANDIDATE_MISMATCH')
        fact = {'schema_version': 'AIPE_M2_COMPLETION_AUTHORIZATION_FACT_V1',
                'fact_id': 'COMPLETION_AUTHORIZED::' + human['evidence_id'],
                'issuer': 'CANONICAL_FORMAL_HG_Q2_RUNTIME', 'gate_id': 'HG-Q2', 'outcome': 'COMPLETION_AUTHORIZED',
                'authorized_candidate_ref': {k: base[k] for k in ('candidate_id', 'candidate_version', 'candidate_hash')},
                'q2_human_evidence_hash': human['evidence_hash'], 'accepted_decision_id': accepted['decision_id'],
                'accepted_decision_hash': accepted['decision_hash'], 'production_binding_hash': identity['production_binding_hash']}
        self._require({'ref_id': fact['fact_id'], 'ref_type': 'GATE_EVIDENCE'} in delta['trace_refs'], 'Q2_AUTHORITY_REF_MISMATCH')
        self._require(any(f.get('fact_id') == fact['fact_id'] and f.get('authority_ref') == canonical_hash(fact) and
                          f.get('subject_ref') == delta['delta_id'] for f in record['request']['authority_snapshot']['facts']),
                      'Q2_AUTHORITY_FACT_MISMATCH')
        return record, owner, identity

    def observe_recovery(self, candidate_id, *, validate_committed=True):
        """Read-only observation. A snapshot is never a reservation."""
        result = {'state': 'NOT_COMMITTED', 'integrity': 'UNVERIFIED', 'freshness': 'OBSERVATION_ONLY',
                  'refs': [], 'diagnostics': [], 'blockers': [], 'pending': [], 'versions': []}
        try:
            current = self._validate_current_chain(candidate_id)
            result['current_version'] = current
            for version in range(2, current + 1):
                path = self._version_dir(candidate_id, version)
                closure = (self._validate_recovery_closure(candidate_id, version, path) if validate_committed
                           else self._validate_version_closure(candidate_id, version))
                result['versions'].append({'state': 'COMMITTED_CURRENT' if version == current else 'COMMITTED_HISTORICAL',
                    'version': version, 'receipt': closure['receipt'], 'ref': str(path), 'identity': self._artifact_identity(path)})
            for path in sorted((self.root / '.staging').glob('*')):
                self._validate_path(path)
                if not path.is_dir():
                    result['blockers'].append('UNKNOWN_STAGING_ENTRY:' + str(path)); continue
                row = {'ref': str(path), 'identity': self._artifact_identity(path), 'state': 'STAGED_PARTIAL'}
                candidate_path = path / 'candidate.json'
                if not candidate_path.exists():
                    row['state'] = 'UNKNOWN'; result['blockers'].append('STAGING_SOURCE_UNKNOWN:' + str(path))
                else:
                    candidate = self._validate_candidate_artifact(self._read_json(candidate_path))
                    if candidate['candidate_id'] != candidate_id:
                        continue
                    version = candidate['candidate_version']
                    row['version'] = version
                    base = self.read(candidate_id, version - 1)
                    submitted = self.load_delta(candidate_id, candidate['committed_delta_id'])
                    self._require(submitted['delta_hash'] == candidate['committed_delta_hash'] and
                                  _contracts.apply_delta(base, submitted) == candidate and version == current + 1,
                                  'PARTIAL_STAGING_SOURCE_UNPROVEN')
                    if submitted['producer_identity'] == 'AGENT_LED_PRODUCT_COMPLETION':
                        self._validate_q2_support({'delta': submitted})
                    required = {'candidate.json', 'delta.json', 'lineage.json', 'diff.json', 'trace.json', 'receipt.json', 'journal.json'}
                    present = {x.name for x in path.iterdir()}
                    self._require(present <= required, 'UNKNOWN_STAGING_ARTIFACT')
                    if required == present:
                        closure = self._validate_recovery_closure(candidate_id, version, path)
                        self._require(version == current + 1, 'STAGING_BASE_CONFLICT')
                        row.update(state='STAGED_COMPLETE', receipt=closure['receipt'])
                result['pending'].append(row)
            for path in sorted((self._candidate_dir(candidate_id) / 'versions').iterdir()):
                self._validate_path(path)
                self._require(path.name.isdigit(), 'UNKNOWN_VERSION_ENTRY')
                version = int(path.name)
                if version <= current:
                    continue
                closure = self._validate_recovery_closure(candidate_id, version, path)
                self._require(version == current + 1, 'PROMOTED_BASE_CONFLICT')
                result['pending'].append({'state': 'PROMOTED_NOT_CURRENT', 'version': version,
                    'ref': str(path), 'identity': self._artifact_identity(path), 'receipt': closure['receipt']})
            if len(result['pending']) > 1:
                result['blockers'].append('COMPETING_RECOVERY_FACTS')
            result['state'] = (result['pending'][0]['state'] if result['pending'] else
                               'COMMITTED_CURRENT' if current > 1 else 'NOT_COMMITTED')
            if result['blockers']:
                result['state'] = 'ORPHANED_OR_CONFLICTED'
            result['integrity'] = 'VERIFIED' if not result['blockers'] else 'UNVERIFIED'
            result['refs'] = [row['ref'] for row in result['versions'] + result['pending']]
        except (OSError, ValueError, TypeError, KeyError, CandidateError, sqlite3.Error) as exc:
            result['state'] = 'ORPHANED_OR_CONFLICTED'
            result['blockers'].append(str(exc))
        result['diagnostics'] = list(result['blockers'])
        return result

    @serialized_write
    def continue_q2_commit(self, candidate_id, *, artifact_identity, commit_id):
        """Public continuation is restricted to the existing Q2 completion commit."""
        observation = self.observe_recovery(candidate_id)
        self._require(not observation['blockers'], 'Q2_RECOVERY_BLOCKED')
        matches = [r for r in observation['pending'] + observation['versions']
                   if r.get('receipt', {}).get('commit_id') == commit_id and r['identity'] == artifact_identity]
        self._require(len(matches) == 1, 'Q2_RECOVERY_IDENTITY_MISMATCH')
        row = matches[0]
        closure = self._validate_recovery_closure(candidate_id, row['version'], Path(row['ref']))
        self._require(closure['delta']['producer_identity'] == 'AGENT_LED_PRODUCT_COMPLETION' and
                      closure['delta'].get('maturity_transition') == {
                          'from': 'DIRECTION_ACCEPTED', 'to': 'FULL_PRODUCT_CANDIDATE',
                          'authorization': 'FORMAL_COMPLETION_RECEIPT'}, 'NOT_Q2_COMPLETION_COMMIT')
        return self._continue_recovery(candidate_id, artifact_identity=artifact_identity, commit_id=commit_id)

    @serialized_write
    def _continue_recovery(self, candidate_id, *, artifact_identity, commit_id):
        observed = self.observe_recovery(candidate_id)
        self._require(not observed['blockers'], 'RECOVERY_BLOCKED:' + str(observed['blockers']))
        for row in observed['versions']:
            if row['receipt']['commit_id'] == commit_id:
                self._require(row['identity'] == artifact_identity, 'RECOVERY_IDENTITY_MISMATCH')
                return {'status': 'ALREADY_COMPLETE', 'receipt': row['receipt']}
        self._require(len(observed['pending']) == 1, 'RECOVERY_TARGET_MISSING_OR_AMBIGUOUS')
        row = observed['pending'][0]
        self._require(row['state'] in {'STAGED_COMPLETE', 'PROMOTED_NOT_CURRENT'} and
                      row['identity'] == artifact_identity and row['receipt']['commit_id'] == commit_id, 'RECOVERY_IDENTITY_MISMATCH')
        version = row['version']
        self._require(self._read_current_pointer(candidate_id) == version - 1, 'RECOVERY_BASE_CHANGED')
        target = self._version_dir(candidate_id, version)
        from aipe_vnext_m2.production.execution_admission import before_recovery_commit
        before_recovery_commit(self, candidate_id, artifact_identity=artifact_identity, commit_id=commit_id)
        if row['state'] == 'STAGED_COMPLETE':
            self._require(not target.exists(), 'RECOVERY_VERSION_RESERVED')
            self._sync_directory(Path(row['ref']))
            self._replace(Path(row['ref']), target)
            self._fault('after_recovery_promotion')
        try:
            self._validate_recovery_closure(candidate_id, version, target)
            before_recovery_commit(self, candidate_id, artifact_identity=artifact_identity, commit_id=commit_id)
        except Exception:
            # Undo only this call's directory promotion; retain all recovery bytes.
            # The current pointer has not been written. Prior promoted evidence
            # and interruptions keep their existing recovery semantics.
            if row['state'] == 'STAGED_COMPLETE':
                self._replace(target, Path(row['ref']))
            raise
        self._write_json(self._candidate_dir(candidate_id) / 'current.json', {'candidate_id': candidate_id, 'candidate_version': version})
        self._validate_current_chain(candidate_id)
        return {'status': 'RECOVERED', 'receipt': row['receipt']}

    @serialized_write
    def discard_partial_staging(self, candidate_id, *, artifact_identity):
        """Explicit owner abandonment of one classified, unpromoted partial write."""
        observation = self.observe_recovery(candidate_id)
        self._require(not observation['blockers'] and len(observation['pending']) == 1, 'DISCARD_AMBIGUOUS')
        row = observation['pending'][0]
        self._require(row['state'] == 'STAGED_PARTIAL' and row['identity'] == artifact_identity, 'DISCARD_REQUIRES_EXACT_PARTIAL')
        self._remove(Path(row['ref']))
        self._sync_directory(self.root / '.staging')
        return {'status': 'DISCARDED', 'identity': artifact_identity}

    def recover(self):
        """Legacy entry now observes; continuation/discard require exact identity."""
        self._require_writable()
        return {'removed_staging': 0, 'removed_orphans': 0,
                'candidates': {p.name: self.observe_recovery(p.name) for p in self.root.iterdir()
                               if p.is_dir() and not p.name.startswith('.')}}
