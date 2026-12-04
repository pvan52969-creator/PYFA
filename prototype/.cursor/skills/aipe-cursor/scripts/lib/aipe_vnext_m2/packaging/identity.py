"""Deterministic executable, protected-baseline, and filesystem identities."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


DEVELOPMENT_IDENTITY = "M2_R0_FOUNDATION_DEV"
PROTECTED_IDENTITY_PROFILE_VERSION = "AIPE_PROTECTED_IDENTITY_PROFILE_V1"


@dataclass(frozen=True)
class ProtectedIdentityProfile:
    schema_version: str = PROTECTED_IDENTITY_PROFILE_VERSION
    transient_directory_names: tuple[str, ...] = ("__pycache__", ".pytest_cache")
    transient_file_names: tuple[str, ...] = (".DS_Store", ".coverage")
    transient_suffixes: tuple[str, ...] = (".pyc", ".pyo")

    def excludes(self, relative_path: Path) -> bool:
        return (
            any(part in self.transient_directory_names for part in relative_path.parts)
            or relative_path.name in self.transient_file_names
            or relative_path.name.startswith(".coverage.")
            or relative_path.suffix in self.transient_suffixes
        )


PROTECTED_IDENTITY_PROFILE = ProtectedIdentityProfile()


@dataclass(frozen=True)
class TreeIdentity:
    root: str
    tree_hash: str
    file_count: int


@dataclass(frozen=True)
class IdentityRecord:
    path: str
    kind: str
    sha256: str
    category: str


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def classify_identity_path(
    relative_path: Path,
    profile: ProtectedIdentityProfile = PROTECTED_IDENTITY_PROFILE,
) -> str:
    """Classify a file without treating generated-looking assets as transient."""
    if profile.excludes(relative_path):
        return "TRANSIENT_RUNTIME"
    parts = relative_path.parts
    suffix = relative_path.suffix.lower()
    if "evidence" in parts:
        return "PERSISTENT_EVIDENCE"
    if "contracts" in parts or suffix in {".yaml", ".yml"}:
        return "PERSISTENT_CONTRACT"
    if suffix in {".py", ".pyi", ".sh", ".js", ".ts", ".tsx", ".jsx"}:
        return "PERSISTENT_EXECUTABLE"
    if suffix == ".json":
        return "PERSISTENT_CONTRACT"
    return "UNKNOWN"


def identity_inventory(root: Path) -> tuple[IdentityRecord, ...]:
    base = Path(root).expanduser().resolve(strict=True)
    records: list[IdentityRecord] = []
    for path in sorted(base.rglob("*"), key=lambda item: item.relative_to(base).as_posix()):
        relative_path = path.relative_to(base)
        if path.is_symlink():
            kind = "L"
            content_hash = hashlib.sha256(os.readlink(path).encode("utf-8")).hexdigest()
        elif path.is_file():
            kind = "F"
            content_hash = file_sha256(path)
        else:
            continue
        records.append(IdentityRecord(
            path=relative_path.as_posix(),
            kind=kind,
            sha256=content_hash,
            category=classify_identity_path(relative_path),
        ))
    return tuple(records)


def _identity_from_records(root: Path, records: Iterable[IdentityRecord]) -> TreeIdentity:
    base = Path(root).expanduser().resolve(strict=True)
    digest = hashlib.sha256()
    count = 0
    for record in records:
        digest.update(
            record.kind.encode("ascii")
            + b"\0"
            + record.path.encode("utf-8")
            + b"\0"
            + bytes.fromhex(record.sha256)
        )
        count += 1
    return TreeIdentity(root=str(base), tree_hash=digest.hexdigest(), file_count=count)


def identity_from_inventory(root: Path, records: Iterable[IdentityRecord]) -> TreeIdentity:
    """Calculate an identity from an already-read deterministic inventory."""
    return _identity_from_records(root, records)


def tree_identity(root: Path) -> TreeIdentity:
    """Full filesystem observation, including transient runtime artifacts."""
    return _identity_from_records(root, identity_inventory(root))


def protected_baseline_identity(
    root: Path,
    profile: ProtectedIdentityProfile = PROTECTED_IDENTITY_PROFILE,
) -> TreeIdentity:
    """Hash persistent baseline assets while narrowly excluding runtime transients."""
    records = (
        record for record in identity_inventory(root)
        if not profile.excludes(Path(record.path))
    )
    return _identity_from_records(root, records)


def identity_diff(
    baseline: Iterable[IdentityRecord],
    current: Iterable[IdentityRecord],
) -> tuple[dict[str, str | None], ...]:
    """Return a deterministic, category-preserving file-level identity diff."""
    before = {record.path: record for record in baseline}
    after = {record.path: record for record in current}
    changes: list[dict[str, str | None]] = []
    for path in sorted(before.keys() | after.keys()):
        old = before.get(path)
        new = after.get(path)
        if old == new:
            continue
        record = new or old
        changes.append({
            "path": path,
            "change": "ADDED" if old is None else "REMOVED" if new is None else "MODIFIED",
            "category": record.category if record is not None else "UNKNOWN",
            "before_sha256": old.sha256 if old is not None else None,
            "after_sha256": new.sha256 if new is not None else None,
        })
    return tuple(changes)


def executable_tree_identity(root: Path) -> TreeIdentity:
    """Frozen runnable Skill/code identity using the shared protected profile."""
    return protected_baseline_identity(root)
