"""Runtime-owned bootstrap capability for the authoritative Candidate repository."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any
import weakref


_BOOTSTRAP_SEAL = object()
_BOOTSTRAP_VERSION = "1"
_ISSUED_BOOTSTRAP_CONTEXTS: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}
def _hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def repository_identity(repository: Any) -> tuple[str, str, str]:
    """Return nominal implementation, resolved-root, and combined repository identities."""
    from aipe_vnext_m2.product.store import CandidateRepository

    if type(repository) is not CandidateRepository:
        raise TypeError("Trusted repository bootstrap requires CandidateRepository")
    root = Path(repository.root).resolve(strict=True)
    root_identity = hashlib.sha256(str(root).encode()).hexdigest()
    implementation = f"{type(repository).__module__}.{type(repository).__qualname__}"
    identity = _hash({
        "root_identity": root_identity,
        "store_implementation_identity": implementation,
    })
    return implementation, root_identity, identity


def _context_payload(
    *,
    bootstrap_context_id: str,
    runtime_context_id: str,
    trust_domain: str,
    expected_repository_identity: str,
    expected_repository_root_identity: str,
    expected_store_implementation_identity: str,
    workspace_binding_ref: str,
) -> dict[str, str]:
    return {
        "bootstrap_context_id": bootstrap_context_id,
        "bootstrap_context_version": _BOOTSTRAP_VERSION,
        "runtime_context_id": runtime_context_id,
        "trust_domain": trust_domain,
        "expected_repository_identity": expected_repository_identity,
        "expected_repository_root_identity": expected_repository_root_identity,
        "expected_store_implementation_identity": expected_store_implementation_identity,
        "workspace_binding_ref": workspace_binding_ref,
    }


@dataclass(frozen=True)
class TrustedRepositoryBootstrapContext:
    bootstrap_context_id: str
    bootstrap_context_version: str
    runtime_context_id: str
    trust_domain: str
    expected_repository_identity: str
    expected_repository_root_identity: str
    expected_store_implementation_identity: str
    workspace_binding_ref: str
    context_hash: str
    _seal: object = field(repr=False, compare=False)

    def descriptor(self) -> dict[str, str]:
        """Return non-authoritative provenance; deserializing it never restores trust."""
        return {
            **_context_payload(
                bootstrap_context_id=self.bootstrap_context_id,
                runtime_context_id=self.runtime_context_id,
                trust_domain=self.trust_domain,
                expected_repository_identity=self.expected_repository_identity,
                expected_repository_root_identity=self.expected_repository_root_identity,
                expected_store_implementation_identity=self.expected_store_implementation_identity,
                workspace_binding_ref=self.workspace_binding_ref,
            ),
            "context_hash": self.context_hash,
        }


def initialize_shadow_runtime_repository_bootstrap() -> TrustedRepositoryBootstrapContext:
    """Issue a runtime-bound repository capability without executable-derived state roots."""
    from aipe_vnext_m2.product.store import CandidateRepository
    from .runtime_evidence import resolve_runtime_evidence_source_binding

    source_binding = resolve_runtime_evidence_source_binding()
    root = source_binding._candidate_repository_root()
    root_identity = hashlib.sha256(str(root).encode()).hexdigest()
    implementation = f"{CandidateRepository.__module__}.{CandidateRepository.__qualname__}"
    identity = _hash({
        "root_identity": root_identity,
        "store_implementation_identity": implementation,
    })
    runtime_context_id = source_binding.execution_id
    context_id = f"REPOSITORY_BOOTSTRAP::{runtime_context_id}::{identity[:16]}"
    payload = _context_payload(
        bootstrap_context_id=context_id,
        runtime_context_id=runtime_context_id,
        trust_domain="SHADOW_RUNTIME",
        expected_repository_identity=identity,
        expected_repository_root_identity=root_identity,
        expected_store_implementation_identity=implementation,
        workspace_binding_ref=source_binding.source_refs["candidate"],
    )
    context = TrustedRepositoryBootstrapContext(
        **payload,
        context_hash=_hash(payload),
        _seal=_BOOTSTRAP_SEAL,
    )
    _ISSUED_BOOTSTRAP_CONTEXTS[id(context)] = (weakref.ref(context), context.context_hash)
    return context


def create_trusted_test_bootstrap_context(
    repository: Any, *, test_runtime_id: str
) -> TrustedRepositoryBootstrapContext:
    """Issue a distinct test-only capability for an explicitly selected test repository."""
    if not isinstance(test_runtime_id, str) or not test_runtime_id.strip():
        raise ValueError("Trusted test bootstrap requires test runtime identity")
    implementation, root_identity, identity = repository_identity(repository)
    context_id = f"TEST_REPOSITORY_BOOTSTRAP::{test_runtime_id}::{identity[:16]}"
    payload = _context_payload(
        bootstrap_context_id=context_id,
        runtime_context_id=test_runtime_id,
        trust_domain="TEST_RUNTIME",
        expected_repository_identity=identity,
        expected_repository_root_identity=root_identity,
        expected_store_implementation_identity=implementation,
        workspace_binding_ref="TEST_HARNESS::EPHEMERAL_REPOSITORY",
    )
    context = TrustedRepositoryBootstrapContext(
        **payload,
        context_hash=_hash(payload),
        _seal=_BOOTSTRAP_SEAL,
    )
    _ISSUED_BOOTSTRAP_CONTEXTS[id(context)] = (weakref.ref(context), context.context_hash)
    return context


def initialize_production_runtime_repository_bootstrap(
    repository: Any, production_binding: Any
) -> TrustedRepositoryBootstrapContext:
    """Bind a Candidate repository to the active registry-issued production runtime."""
    from .runtime_activation import (
        resolve_active_production_quick_binding,
        validate_production_quick_binding,
    )

    binding = validate_production_quick_binding(production_binding)
    active = resolve_active_production_quick_binding()
    if active.binding_id != binding.binding_id or active.binding_hash != binding.binding_hash:
        raise ValueError("PRODUCTION_QUICK_BINDING_NOT_ACTIVE")
    implementation, root_identity, identity = repository_identity(repository)
    context_id = f"PRODUCTION_REPOSITORY_BOOTSTRAP::{binding.binding_id}::{identity[:16]}"
    payload = _context_payload(
        bootstrap_context_id=context_id,
        runtime_context_id=binding.binding_id,
        trust_domain="PRODUCTION_RUNTIME",
        expected_repository_identity=identity,
        expected_repository_root_identity=root_identity,
        expected_store_implementation_identity=implementation,
        workspace_binding_ref=binding.binding_hash,
    )
    context = TrustedRepositoryBootstrapContext(
        **payload, context_hash=_hash(payload), _seal=_BOOTSTRAP_SEAL
    )
    _ISSUED_BOOTSTRAP_CONTEXTS[id(context)] = (weakref.ref(context), context.context_hash)
    return context


def validate_trusted_repository_bootstrap_context(
    value: Any,
) -> TrustedRepositoryBootstrapContext:
    if type(value) is not TrustedRepositoryBootstrapContext or value._seal is not _BOOTSTRAP_SEAL:
        raise ValueError("Untrusted repository bootstrap context")
    issued = _ISSUED_BOOTSTRAP_CONTEXTS.get(id(value))
    if issued is None or issued[0]() is not value or issued[1] != value.context_hash:
        raise ValueError("Unissued repository bootstrap context")
    payload = _context_payload(
        bootstrap_context_id=value.bootstrap_context_id,
        runtime_context_id=value.runtime_context_id,
        trust_domain=value.trust_domain,
        expected_repository_identity=value.expected_repository_identity,
        expected_repository_root_identity=value.expected_repository_root_identity,
        expected_store_implementation_identity=value.expected_store_implementation_identity,
        workspace_binding_ref=value.workspace_binding_ref,
    )
    if (
        value.bootstrap_context_version != _BOOTSTRAP_VERSION
        or value.context_hash != _hash(payload)
        or value.trust_domain not in {"SHADOW_RUNTIME", "TEST_RUNTIME", "PRODUCTION_RUNTIME"}
    ):
        raise ValueError("Trusted repository bootstrap context integrity mismatch")
    return value
