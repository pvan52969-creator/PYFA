"""Path-bound write helpers for corrective qualification tooling."""

from __future__ import annotations

from pathlib import Path


class CustodyPathRejected(ValueError):
    pass


def safe_destination(workspace: Path, candidate: Path) -> Path:
    """Return a resolved destination only when it is inside this workspace."""
    root = Path(workspace).resolve(strict=True)
    destination = Path(candidate).resolve(strict=False)
    try:
        destination.relative_to(root)
    except ValueError as exc:
        raise CustodyPathRejected("DESTINATION_OUTSIDE_CORRECTIVE_WORKSPACE") from exc
    return destination
