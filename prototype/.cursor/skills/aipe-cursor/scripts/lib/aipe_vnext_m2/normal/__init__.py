"""NORMAL Human-led, Agent-assisted authoring boundary."""

from .contracts import (
    NormalBoundaryRejected,
    build_agent_assistance_proposal,
    validate_agent_assistance_proposal,
)
from .service import NormalProductAuthoringService

__all__ = [
    "NormalBoundaryRejected",
    "NormalProductAuthoringService",
    "build_agent_assistance_proposal",
    "validate_agent_assistance_proposal",
]
