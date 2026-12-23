"""R6 goal-directed, non-authoritative prototype runtime."""

from .binding import create_shadow_binding, validate_shadow_binding
from .artifact import (
    MINIMAL_SIDECAR_CONTRACT_HASH,
    ROUTE_CANONICALIZATION_PROFILE_HASH,
    SIDECAR_NAME,
    canonicalize_route_syntax,
    discover_artifact_interactions,
    discover_artifact_route_graph,
    discover_artifact_routes,
    complete_artifact_inspection,
    inspect_artifact_bundle,
    inspect_artifact_claims,
    inspect_artifact_structure,
    normalize_surface_locator,
)
from .browser import BrowserScenarioState, BrowserValidationError, BrowserValidator
from .context import build_prototype_context
from .contracts import (
    PrototypeContractError,
    ReconciliationCategory,
    canonical_hash,
    create_manifest,
    create_reconciliation,
    create_semantic_trace,
    derive_route_id,
)
from .host import (
    ExecutingGoalDirectedPrototypeHost,
    GoalDirectedPrototypeHostPort,
    PrototypeHostError,
    RecordedGoalDirectedPrototypeHost,
    verify_host_receipt,
)
from .runner import GoalDirectedPrototypeRunner

__all__ = [
    "BrowserValidationError",
    "BrowserScenarioState",
    "BrowserValidator",
    "ExecutingGoalDirectedPrototypeHost",
    "GoalDirectedPrototypeHostPort",
    "GoalDirectedPrototypeRunner",
    "PrototypeContractError",
    "PrototypeHostError",
    "ReconciliationCategory",
    "RecordedGoalDirectedPrototypeHost",
    "SIDECAR_NAME",
    "MINIMAL_SIDECAR_CONTRACT_HASH",
    "ROUTE_CANONICALIZATION_PROFILE_HASH",
    "build_prototype_context",
    "canonical_hash",
    "create_manifest",
    "create_reconciliation",
    "create_semantic_trace",
    "derive_route_id",
    "canonicalize_route_syntax",
    "discover_artifact_interactions",
    "discover_artifact_route_graph",
    "discover_artifact_routes",
    "complete_artifact_inspection",
    "inspect_artifact_bundle",
    "inspect_artifact_claims",
    "inspect_artifact_structure",
    "normalize_surface_locator",
    "create_shadow_binding",
    "validate_shadow_binding",
    "verify_host_receipt",
]
