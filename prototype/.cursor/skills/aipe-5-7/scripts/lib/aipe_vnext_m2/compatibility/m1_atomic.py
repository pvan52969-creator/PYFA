"""Narrow M2 facade over the retained M1 atomic-file primitive."""

from __future__ import annotations

from pathlib import Path

from aipe_vnext_m1.persistence.atomic import atomic_write


def atomic_write_bytes(path: Path, content: bytes) -> None:
    from aipe_vnext_m2.kernel.commit_fence import mutation
    with mutation():
        atomic_write(path, content)

