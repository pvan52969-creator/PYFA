"""R5 Human Review Projection public API."""

from .context import build_projection_context
from .contracts import (
    AttentionCategory,
    ProjectionContractError,
    canonical_hash,
    create_attention_item,
    create_projection,
    validate_attention_item,
    validate_projection,
)
from .host import (
    ExecutingHumanReviewProjectionHost,
    HumanReviewProjectionHostError,
    HumanReviewProjectionHostPort,
    RecordedHumanReviewProjectionHost,
    build_host_result_schema,
    preflight_host_schema,
    verify_host_receipt,
)
from .renderer import render_human_review
from .runner import HumanReviewProjectionRunner
from .support import (
    CLAIM_FAMILIES,
    ProjectionSupportError,
    build_projection_support_index,
    render_supported_fact,
    resolve_support_atoms,
    validate_projection_support_index,
)

__all__ = [
    "AttentionCategory", "ProjectionContractError", "canonical_hash",
    "create_attention_item", "create_projection", "validate_attention_item",
    "validate_projection", "build_projection_context",
    "HumanReviewProjectionHostPort", "HumanReviewProjectionHostError",
    "ExecutingHumanReviewProjectionHost", "RecordedHumanReviewProjectionHost",
    "build_host_result_schema", "preflight_host_schema", "verify_host_receipt",
    "render_human_review", "HumanReviewProjectionRunner",
    "CLAIM_FAMILIES", "ProjectionSupportError", "build_projection_support_index",
    "validate_projection_support_index", "resolve_support_atoms", "render_supported_fact",
]
