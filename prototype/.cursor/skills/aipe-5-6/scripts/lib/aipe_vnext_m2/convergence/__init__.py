"""Thin convergence-mode dispatch over the shared M2 kernel."""

from .mode import (
    ConvergenceContext,
    ConvergenceMode,
    ConvergenceModeRejected,
    dispatch_convergence,
    issue_convergence_context,
    validate_convergence_context,
)

__all__ = [
    "ConvergenceContext",
    "ConvergenceMode",
    "ConvergenceModeRejected",
    "dispatch_convergence",
    "issue_convergence_context",
    "validate_convergence_context",
]
