"""Trusted runtime binding for the authoritative Candidate repository."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any
import weakref

from .repository_bootstrap import (
    TrustedRepositoryBootstrapContext,
    create_trusted_test_bootstrap_context,
    repository_identity,
    validate_trusted_repository_bootstrap_context,
)


_BINDING_SEAL = object()
_BINDING_VERSION = "1"
_ISSUED_BINDINGS: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}


def _hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass(frozen=True)
class TrustedCandidateRepositoryBinding:
    binding_id: str
    binding_version: str
    repository_identity: str
    repository_root_identity: str
    store_implementation_identity: str
    runtime_context_id: str
    trust_domain: str
    trust_source: str
    bootstrap_context_id: str
    bootstrap_context_hash: str
    binding_hash: str
    _repository: Any = field(repr=False, compare=False)
    _bootstrap_context: TrustedRepositoryBootstrapContext = field(repr=False, compare=False)
    _seal: object = field(repr=False, compare=False)

    @property
    def repository(self) -> Any:
        return self._repository

    def provenance(self) -> dict[str, str]:
        return {
            "repository_binding_id": self.binding_id,
            "repository_binding_hash": self.binding_hash,
        }


TrustedRepositoryBinding = TrustedCandidateRepositoryBinding


def _payload(
    *,
    binding_id: str,
    repository_identity: str,
    repository_root_identity: str,
    store_implementation_identity: str,
    runtime_context_id: str,
    trust_domain: str,
    trust_source: str,
    bootstrap_context_id: str,
    bootstrap_context_hash: str,
) -> dict[str, str]:
    return {
        "binding_id": binding_id,
        "binding_version": _BINDING_VERSION,
        "repository_identity": repository_identity,
        "repository_root_identity": repository_root_identity,
        "store_implementation_identity": store_implementation_identity,
        "runtime_context_id": runtime_context_id,
        "trust_domain": trust_domain,
        "trust_source": trust_source,
        "bootstrap_context_id": bootstrap_context_id,
        "bootstrap_context_hash": bootstrap_context_hash,
    }


def _create_binding(
    repository: Any,
    bootstrap_context: TrustedRepositoryBootstrapContext,
    trust_source: str,
) -> TrustedCandidateRepositoryBinding:
    context = validate_trusted_repository_bootstrap_context(bootstrap_context)
    implementation, root_identity, actual_repository_identity = repository_identity(repository)
    if (
        actual_repository_identity != context.expected_repository_identity
        or root_identity != context.expected_repository_root_identity
        or implementation != context.expected_store_implementation_identity
    ):
        raise ValueError("Trusted runtime repository identity mismatch")
    binding_id = (
        f"REPOSITORY_BINDING::{context.runtime_context_id}::"
        f"{actual_repository_identity[:16]}"
    )
    value = _payload(
        binding_id=binding_id,
        repository_identity=actual_repository_identity,
        repository_root_identity=root_identity,
        store_implementation_identity=implementation,
        runtime_context_id=context.runtime_context_id,
        trust_domain=context.trust_domain,
        trust_source=trust_source,
        bootstrap_context_id=context.bootstrap_context_id,
        bootstrap_context_hash=context.context_hash,
    )
    binding = TrustedCandidateRepositoryBinding(
        **value,
        binding_hash=_hash(value),
        _repository=repository,
        _bootstrap_context=context,
        _seal=_BINDING_SEAL,
    )
    _ISSUED_BINDINGS[id(binding)] = (weakref.ref(binding), binding.binding_hash)
    return binding


def bind_shadow_runtime_repository(
    bootstrap_context: TrustedRepositoryBootstrapContext,
    repository: Any,
) -> TrustedCandidateRepositoryBinding:
    context = validate_trusted_repository_bootstrap_context(bootstrap_context)
    if context.trust_domain != "SHADOW_RUNTIME":
        raise ValueError("Shadow runtime binding requires SHADOW_RUNTIME bootstrap context")
    return _create_binding(repository, context, "RUNTIME_BOUND")


def bind_test_runtime_repository(
    bootstrap_context: TrustedRepositoryBootstrapContext,
    repository: Any,
) -> TrustedCandidateRepositoryBinding:
    context = validate_trusted_repository_bootstrap_context(bootstrap_context)
    if context.trust_domain != "TEST_RUNTIME":
        raise ValueError("Test runtime binding requires TEST_RUNTIME bootstrap context")
    return _create_binding(repository, context, "TEST_HARNESS_BOUND")


def bind_production_runtime_repository(
    bootstrap_context: TrustedRepositoryBootstrapContext,
    repository: Any,
) -> TrustedCandidateRepositoryBinding:
    context = validate_trusted_repository_bootstrap_context(bootstrap_context)
    if context.trust_domain != "PRODUCTION_RUNTIME":
        raise ValueError("Production binding requires PRODUCTION_RUNTIME bootstrap context")
    return _create_binding(repository, context, "PRODUCTION_REGISTRY_BOUND")


def create_trusted_test_repository_binding(
    repository: Any, *, test_runtime_id: str
) -> TrustedCandidateRepositoryBinding:
    context = create_trusted_test_bootstrap_context(
        repository, test_runtime_id=test_runtime_id
    )
    return bind_test_runtime_repository(context, repository)


def validate_trusted_repository_binding(
    value: Any,
) -> TrustedCandidateRepositoryBinding:
    if type(value) is not TrustedCandidateRepositoryBinding or value._seal is not _BINDING_SEAL:
        raise ValueError("Untrusted Candidate repository binding")
    issued = _ISSUED_BINDINGS.get(id(value))
    if issued is None or issued[0]() is not value or issued[1] != value.binding_hash:
        raise ValueError("Unissued Candidate repository binding")
    from aipe_vnext_m2.product.store import CandidateRepository

    if type(value.repository) is not CandidateRepository:
        raise ValueError("Trusted Candidate repository implementation mismatch")
    context = validate_trusted_repository_bootstrap_context(value._bootstrap_context)
    implementation, root_identity, actual_repository_identity = repository_identity(value.repository)
    expected = _payload(
        binding_id=value.binding_id,
        repository_identity=actual_repository_identity,
        repository_root_identity=root_identity,
        store_implementation_identity=implementation,
        runtime_context_id=value.runtime_context_id,
        trust_domain=value.trust_domain,
        trust_source=value.trust_source,
        bootstrap_context_id=value.bootstrap_context_id,
        bootstrap_context_hash=value.bootstrap_context_hash,
    )
    if (
        value.binding_version != _BINDING_VERSION
        or value.repository_identity != actual_repository_identity
        or value.repository_root_identity != root_identity
        or value.store_implementation_identity != implementation
        or value.runtime_context_id != context.runtime_context_id
        or value.trust_domain != context.trust_domain
        or value.bootstrap_context_id != context.bootstrap_context_id
        or value.bootstrap_context_hash != context.context_hash
        or value.repository_identity != context.expected_repository_identity
        or value.repository_root_identity != context.expected_repository_root_identity
        or value.store_implementation_identity != context.expected_store_implementation_identity
        or value.binding_hash != _hash(expected)
        or (value.trust_domain, value.trust_source) not in {
            ("SHADOW_RUNTIME", "RUNTIME_BOUND"),
            ("TEST_RUNTIME", "TEST_HARNESS_BOUND"),
            ("PRODUCTION_RUNTIME", "PRODUCTION_REGISTRY_BOUND"),
        }
    ):
        raise ValueError("Trusted Candidate repository binding integrity mismatch")
    return value
