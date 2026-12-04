"""Allowlist-first filesystem policy for M2 shadow writes."""

from __future__ import annotations

import os
import tempfile
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Tuple

_PREPARED_TEMPORARY=ContextVar('original_shadow_writer_prepared_temporary',default=None)


def prepared_temporary_write():
    """Exact uncommitted owner temporary file during its guarded commit only."""
    return _PREPARED_TEMPORARY.get()


class WriteBoundaryError(PermissionError):
    """Raised before a write target can escape the R0 allowlist."""


def _resolved(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def _is_within(path: Path, root: Path) -> bool:
    try:
        return os.path.commonpath((str(path), str(root))) == str(root)
    except ValueError:
        return False


@dataclass(frozen=True)
class PathWritePolicy:
    """Resolve every target and fail closed unless it is explicitly allowed."""

    allowed_roots: Tuple[Path, ...]
    protected_roots: Tuple[Path, ...]

    @classmethod
    def create(
        cls,
        allowed_roots: Iterable[Path],
        protected_roots: Iterable[Path],
    ) -> "PathWritePolicy":
        allowed = tuple(_resolved(Path(path)) for path in allowed_roots)
        protected = tuple(_resolved(Path(path)) for path in protected_roots)
        if not allowed:
            raise ValueError("At least one write allowlist root is required")
        for allowed_root in allowed:
            if any(_is_within(allowed_root, root) or _is_within(root, allowed_root) for root in protected):
                raise ValueError("Allowed and protected roots must not overlap")
        return cls(allowed_roots=allowed, protected_roots=protected)

    def validate_write_target(
        self,
        target: Path,
        *,
        relative_to: Optional[Path] = None,
    ) -> Path:
        candidate = Path(target).expanduser()
        if not candidate.is_absolute():
            if relative_to is None:
                raise WriteBoundaryError("Relative targets require an explicit base")
            candidate = Path(relative_to).expanduser() / candidate
        resolved_target = _resolved(candidate)
        from aipe_vnext_m2.kernel.authority_scope import check_path_write
        check_path_write(resolved_target)

        if any(_is_within(resolved_target, root) for root in self.protected_roots):
            raise WriteBoundaryError("Write target resolves inside a protected root")
        if not any(_is_within(resolved_target, root) for root in self.allowed_roots):
            raise WriteBoundaryError("Write target is outside the R0 allowlist")
        return resolved_target


@dataclass(frozen=True)
class ShadowWriter:
    """Atomic writer restricted to one validated shadow root."""

    shadow_root: Path
    policy: PathWritePolicy

    def __post_init__(self) -> None:
        resolved_root = self.policy.validate_write_target(self.shadow_root)
        object.__setattr__(self, "shadow_root", resolved_root)

    def write_text(self, relative_path: Path, content: str, *, before_commit=None, no_replace=False) -> Path:
        from .commit_fence import mutation
        with mutation():
            return self._write_text(relative_path, content, before_commit=before_commit, no_replace=no_replace)

    def _write_text(self, relative_path: Path, content: str, *, before_commit=None, no_replace=False) -> Path:
        relative = Path(relative_path)
        if relative.is_absolute():
            raise WriteBoundaryError("Shadow writer accepts relative targets only")
        target = self.policy.validate_write_target(relative, relative_to=self.shadow_root)
        created_dirs = []
        parent = target.parent
        while not parent.exists() and _is_within(parent, self.shadow_root):
            created_dirs.append(parent)
            parent = parent.parent
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(prefix=".m2-r0-", dir=str(target.parent))
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            # Authorization may expire while the temporary content is prepared.
            self.policy.validate_write_target(target)
            if before_commit is None:
                if no_replace:
                    os.link(temporary_name, target)
                    os.unlink(temporary_name)
                    directory_fd = os.open(target.parent, os.O_RDONLY)
                    try: os.fsync(directory_fd)
                    finally: os.close(directory_fd)
                else:
                    os.replace(temporary_name, target)
            else:
                from .commit_fence import checked_commit
                prepared=_PREPARED_TEMPORARY.set(Path(temporary_name).resolve())
                try:
                    with checked_commit(before_commit):
                        if no_replace:
                            os.link(temporary_name, target)
                            os.unlink(temporary_name)
                            directory_fd = os.open(target.parent, os.O_RDONLY)
                            try: os.fsync(directory_fd)
                            finally: os.close(directory_fd)
                        else:
                            os.replace(temporary_name, target)
                finally:
                    _PREPARED_TEMPORARY.reset(prepared)
        except BaseException:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            # A rejected fenced write leaves neither a record nor newly created
            # empty evidence directories. Never remove pre-existing directories.
            for directory in created_dirs:
                try:
                    directory.rmdir()
                except OSError:
                    pass
            raise
        return target
