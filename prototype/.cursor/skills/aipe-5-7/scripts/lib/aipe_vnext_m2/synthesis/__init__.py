"""R3 QUICK shadow synthesis public seam."""

from .context import ContextAssembler
from .contracts import (
    CapabilityAuthorityEnvelope,
    CapabilitySourceClass,
    ContextItem,
    ContextPackage,
    ProposedCapabilityNeed,
    RunAuthorityFreeze,
    SynthesisContractError,
    SynthesisFailure,
    SynthesisTask,
    StructuredSynthesisResult,
    WholeProductSkeleton,
)
from .host import (
    ExecutingStructuredHost,
    RecordedStructuredHost,
    SynthesisHostError,
    SynthesisHostPort,
    verify_host_execution_receipt,
)
from .runner import QuickShadowSynthesisRunner, ShadowRunResult

__all__ = [
    "CapabilityAuthorityEnvelope", "CapabilitySourceClass", "ContextAssembler", "ContextItem",
    "ContextPackage", "ExecutingStructuredHost", "ProposedCapabilityNeed", "QuickShadowSynthesisRunner",
    "RecordedStructuredHost", "RunAuthorityFreeze", "ShadowRunResult", "StructuredSynthesisResult",
    "SynthesisContractError", "SynthesisFailure", "SynthesisHostError",
    "SynthesisHostPort", "SynthesisTask", "WholeProductSkeleton", "verify_host_execution_receipt",
]
