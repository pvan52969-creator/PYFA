"""R8 agent-led Product completion and HG-Q3 shadow canonicalization."""

from .canonicalization import (
    CanonicalBaselineRepository,
    CanonicalizationRejected,
    make_q3_shadow_decision,
)
from .contracts import (
    CompletionAuthorizationFact,
    CompletionRejected,
    decision_bindings,
    execution_binding,
    validate_completion_authorization_fact,
)
from .runner import ProductCompletionRunner
from .q3 import Q3ReviewPacketBuilder

__all__ = [
    "CanonicalBaselineRepository",
    "CanonicalizationRejected",
    "CompletionRejected",
    "CompletionAuthorizationFact",
    "ProductCompletionRunner",
    "Q3ReviewPacketBuilder",
    "decision_bindings",
    "execution_binding",
    "validate_completion_authorization_fact",
    "make_q3_shadow_decision",
]
