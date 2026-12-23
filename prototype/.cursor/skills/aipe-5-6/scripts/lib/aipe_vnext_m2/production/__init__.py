"""Supported production composition roots."""

from .quick import (
    ProductionQuickRejected,
    QuickProductSession,
    probe_host_contract_readiness,
    start_quick_product,
)
from .host_contract import (
    HOST_CONTRACT_VERSION,
    HOST_OUTPUT_CONTRACT,
    HOST_REQUEST_SCHEMA,
    PRODUCTION_HOST_EDGE,
    HostOutputContractError,
    ProductionHostEdge,
    build_host_request,
    dispatch_host_response,
    normalize_host_delta_v1,
    production_host_output_contract,
)

__all__ = [
    "HOST_CONTRACT_VERSION",
    "HOST_OUTPUT_CONTRACT",
    "HOST_REQUEST_SCHEMA",
    "PRODUCTION_HOST_EDGE",
    "HostOutputContractError",
    "ProductionHostEdge",
    "ProductionQuickRejected",
    "QuickProductSession",
    "build_host_request",
    "dispatch_host_response",
    "normalize_host_delta_v1",
    "probe_host_contract_readiness",
    "production_host_output_contract",
    "start_quick_product",
]
