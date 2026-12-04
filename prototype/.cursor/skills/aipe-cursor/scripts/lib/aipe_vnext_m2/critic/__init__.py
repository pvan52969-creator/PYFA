"""R4 holistic Product Critic public API."""

from .context import build_critic_context
from .contracts import (
    REVIEW_DIMENSIONS,
    CriticContractError,
    FindingCategory,
    FindingConfidence,
    FindingSeverity,
    FindingStatus,
    canonical_hash,
    create_critic_run,
    create_finding,
    create_finding_set,
    validate_finding,
    validate_finding_set,
)
from .host import (
    CriticHostError,
    CriticHostPort,
    ExecutingCriticHost,
    RecordedCriticHost,
    verify_host_receipt,
)
from .runner import HolisticProductCriticRunner
from .semantic_evaluation import evaluate_fixture_findings
from .store import FindingStore

__all__ = [
    "REVIEW_DIMENSIONS", "CriticContractError", "FindingCategory", "FindingConfidence",
    "FindingSeverity", "FindingStatus", "canonical_hash", "create_critic_run",
    "create_finding", "create_finding_set", "validate_finding", "validate_finding_set",
    "build_critic_context", "CriticHostError", "CriticHostPort", "ExecutingCriticHost",
    "RecordedCriticHost", "verify_host_receipt", "HolisticProductCriticRunner",
    "evaluate_fixture_findings", "FindingStore",
]
