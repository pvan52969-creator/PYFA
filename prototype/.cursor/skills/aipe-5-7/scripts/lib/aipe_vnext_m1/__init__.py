"""AIPE vNext-M1 P1 contract and graph foundation."""

from .host_execution import (
    HostAdapterCoverage,
    HostExecutorBinding,
    HostTaskNodeAdapter,
    build_execution_context_and_bind_host,
    materialize_host_task_adapters,
    validate_host_adapter_coverage,
)

__version__ = "0.1.0"

__all__ = [
    "HostAdapterCoverage",
    "HostExecutorBinding",
    "HostTaskNodeAdapter",
    "build_execution_context_and_bind_host",
    "materialize_host_task_adapters",
    "validate_host_adapter_coverage",
]
