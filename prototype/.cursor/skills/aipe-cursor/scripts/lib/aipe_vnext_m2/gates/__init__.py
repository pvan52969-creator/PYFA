"""M2 Q1/Q2 shadow consumer and transition boundary."""

from .consumer import GateReviewConsumer, GateReviewNotReady
from .comparison import compare_review_outputs
from .contracts import canonical_hash, gate_packet_hash
from .evidence import (
    GateEvidenceBindingVerifier,
    TrustedGateEvidenceContext,
    create_trusted_test_gate_evidence_context,
    initialize_shadow_runtime_gate_evidence_context,
    resolve_gate_runtime_trust,
)
from .transition import ShadowGateTransitionRepository, TransitionRejected

__all__ = [
    "GateReviewConsumer",
    "GateReviewNotReady",
    "GateEvidenceBindingVerifier",
    "ShadowGateTransitionRepository",
    "TrustedGateEvidenceContext",
    "TransitionRejected",
    "canonical_hash",
    "compare_review_outputs",
    "create_trusted_test_gate_evidence_context",
    "gate_packet_hash",
    "initialize_shadow_runtime_gate_evidence_context",
    "resolve_gate_runtime_trust",
]
