"""Mode-independent M2 foundation responsibilities."""

from .binding import ShadowExecutionBinding
from .protected_paths import PathWritePolicy, ShadowWriter, WriteBoundaryError

__all__ = [
    "PathWritePolicy",
    "ShadowExecutionBinding",
    "ShadowWriter",
    "WriteBoundaryError",
]

