"""R2 deterministic governance boundary."""

from .contracts import (
    GuardrailContractError,
    GuardrailDecision,
    GuardrailEvaluation,
    GuardrailResponsibility,
    create_authority_evaluation_binding,
    create_authority_snapshot,
    create_authority_view,
    validate_authority_evaluation_binding,
    validate_authority_snapshot,
    validate_authority_view,
)
from .evaluator import GuardrailEvaluator
from .coverage import coverage_evidence, derive_hard_claims
from .policy import GuardrailPolicyIdentity, resolve_guardrail_policy
from .registry import GuardrailDefinition, GuardrailRegistry, default_registry
from .repository_binding import (
    TrustedCandidateRepositoryBinding,
    bind_shadow_runtime_repository,
    bind_test_runtime_repository,
    bind_production_runtime_repository,
    create_trusted_test_repository_binding,
    validate_trusted_repository_binding,
)
from .repository_bootstrap import (
    TrustedRepositoryBootstrapContext,
    create_trusted_test_bootstrap_context,
    initialize_shadow_runtime_repository_bootstrap,
    initialize_production_runtime_repository_bootstrap,
    validate_trusted_repository_bootstrap_context,
)

__all__ = [
    "GuardrailDecision",
    "GuardrailContractError",
    "GuardrailDefinition",
    "GuardrailEvaluation",
    "GuardrailEvaluator",
    "GuardrailRegistry",
    "GuardrailResponsibility",
    "GuardrailPolicyIdentity",
    "TrustedCandidateRepositoryBinding",
    "TrustedRepositoryBootstrapContext",
    "bind_shadow_runtime_repository",
    "bind_test_runtime_repository",
    "bind_production_runtime_repository",
    "coverage_evidence",
    "create_authority_evaluation_binding",
    "create_authority_snapshot",
    "create_authority_view",
    "create_trusted_test_repository_binding",
    "create_trusted_test_bootstrap_context",
    "derive_hard_claims",
    "default_registry",
    "resolve_guardrail_policy",
    "initialize_shadow_runtime_repository_bootstrap",
    "initialize_production_runtime_repository_bootstrap",
    "validate_authority_snapshot",
    "validate_authority_evaluation_binding",
    "validate_authority_view",
    "validate_trusted_repository_binding",
    "validate_trusted_repository_bootstrap_context",
]
