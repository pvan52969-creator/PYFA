"""Runtime-issued convergence mode; deliberately separate from assurance."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, TypeVar

from aipe_vnext_m2.gates.contracts import canonical_hash


class ConvergenceMode(str, Enum):
    QUICK = "QUICK"
    NORMAL = "NORMAL"


class ConvergenceModeRejected(ValueError):
    pass


@dataclass(frozen=True)
class ConvergenceContext:
    context_id: str
    mode: ConvergenceMode
    assurance_profile: str
    active_execution_binding_hash: str
    context_hash: str


_ISSUED: dict[int, tuple[ConvergenceContext, str]] = {}


def issue_convergence_context(
    *, context_id: str, mode: str, assurance_profile: str,
    active_execution_binding_hash: str,
) -> ConvergenceContext:
    try:
        selected = ConvergenceMode(mode)
    except ValueError as exc:
        raise ConvergenceModeRejected("UNKNOWN_CONVERGENCE_MODE") from exc
    if not context_id or not assurance_profile:
        raise ConvergenceModeRejected("CONVERGENCE_CONTEXT_INCOMPLETE")
    if len(active_execution_binding_hash) != 64:
        raise ConvergenceModeRejected("ACTIVE_EXECUTION_BINDING_HASH_INVALID")
    value = {
        "context_id": context_id,
        "mode": selected.value,
        "assurance_profile": assurance_profile,
        "active_execution_binding_hash": active_execution_binding_hash,
    }
    context = ConvergenceContext(
        context_id=context_id,
        mode=selected,
        assurance_profile=assurance_profile,
        active_execution_binding_hash=active_execution_binding_hash,
        context_hash=canonical_hash(value),
    )
    _ISSUED[id(context)] = (context, context.context_hash)
    return context


def validate_convergence_context(context: ConvergenceContext) -> ConvergenceContext:
    issued = _ISSUED.get(id(context))
    if not isinstance(context, ConvergenceContext) or issued != (context, context.context_hash):
        raise ConvergenceModeRejected("CALLER_FORGED_CONVERGENCE_CONTEXT")
    expected = canonical_hash({
        "context_id": context.context_id,
        "mode": context.mode.value,
        "assurance_profile": context.assurance_profile,
        "active_execution_binding_hash": context.active_execution_binding_hash,
    })
    if expected != context.context_hash:
        raise ConvergenceModeRejected("CONVERGENCE_CONTEXT_INTEGRITY_INVALID")
    return context


T = TypeVar("T")


def dispatch_convergence(
    context: ConvergenceContext, *, quick: Callable[[], T], normal: Callable[[], T],
) -> T:
    selected = validate_convergence_context(context).mode
    return quick() if selected is ConvergenceMode.QUICK else normal()
