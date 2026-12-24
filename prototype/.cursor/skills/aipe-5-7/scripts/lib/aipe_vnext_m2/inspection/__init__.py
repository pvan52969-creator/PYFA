"""Read-only runtime diagnostics; no execution or recovery authority."""
from .runtime import RuntimeAuthorityInspection, inspect_runtime_authority

__all__ = ["RuntimeAuthorityInspection", "inspect_runtime_authority"]
