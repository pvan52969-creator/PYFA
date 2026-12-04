"""Fail-closed boundary for every supported attempt to invoke M1 Product composition."""

from __future__ import annotations

from typing import Any, Dict


class LegacyProductCompositionRetired(RuntimeError):
    """Raised when a caller requests a retired Product-authority path."""


def request_legacy_product_composition(source: str, **_: Any) -> None:
    """Reject legacy Product synthesis without inspecting or mutating caller data."""
    raise LegacyProductCompositionRetired("M1_PRODUCT_COMPOSITION_RETIRED:%s" % source)


def retirement_status() -> Dict[str, Any]:
    """Return traceability metadata; this record is not Product Authority."""
    return {
        "schema_version": "AIPE_M1_RETIREMENT_STATUS_V1",
        "status": "SHADOW_RETIRED_IN_R10_TREE",
        "authority_level": "GOVERNANCE_EVIDENCE_ONLY",
        "supported_convergence_modes": ["QUICK", "NORMAL"],
        "default_convergence_mode": "QUICK",
        "active_product_candidate_model": "AIPE_PRODUCT_CANDIDATE_V1",
        "active_canonical_baseline": "AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1",
        "authority_as_guardrail_not_generator": True,
        "legacy_product_authority_reachable": False,
        "legacy_product_fallback_reachable": False,
    }
