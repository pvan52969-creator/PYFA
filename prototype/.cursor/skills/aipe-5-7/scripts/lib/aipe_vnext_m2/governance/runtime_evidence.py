"""Runtime-owned, execution-bound Accepted source selection.

The trusted host bootstrap selects sources once. Normal Gate APIs only resolve the
sealed active binding and therefore cannot choose roots, resolvers, or records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping
import weakref


_BINDING_KIND = "AIPE_RUNTIME_EVIDENCE_SOURCE_BINDING"
_BINDING_VERSION = "1"
_BINDING_SEAL = object()
_ISSUED_BINDINGS: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}
_ACTIVE_BINDING: RuntimeEvidenceSourceBinding | None = None
_PERSISTED_BINDING_IDS: set[int] = set()
_REQUIRED_SOURCES = frozenset({"candidate", "decisions", "r5", "r6"})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _canonical_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Runtime evidence source must be a JSON object: {path}")
    return value


def _validate_self_hash(value: Mapping[str, Any], field_name: str) -> None:
    expected = value.get(field_name)
    payload = dict(value)
    payload.pop(field_name, None)
    if not isinstance(expected, str) or expected != _canonical_hash(payload):
        raise ValueError(f"Runtime evidence source {field_name} integrity mismatch")


@dataclass(frozen=True)
class _RuntimeEvidenceSourceSpec:
    execution_id: str
    candidate_repository_root: Path
    sources: Mapping[str, Path]
    lifecycle: str = "ACTIVE"


@dataclass(frozen=True)
class _BoundSource:
    source_ref: str
    content_sha256: str
    semantic_identity: str
    _path: Path = field(repr=False, compare=False)


@dataclass(frozen=True)
class RuntimeEvidenceSourceBinding:
    binding_id: str
    binding_kind: str
    binding_version: str
    execution_id: str
    trust_domain: str
    lifecycle: str
    candidate_repository_identity: str
    source_identities: Mapping[str, str]
    source_refs: Mapping[str, str]
    binding_hash: str
    _candidate_repository_root_value: Path = field(repr=False, compare=False)
    _sources: Mapping[str, _BoundSource] = field(repr=False, compare=False)
    _seal: object = field(repr=False, compare=False)

    def descriptor(self) -> dict[str, Any]:
        return {
            "binding_id": self.binding_id,
            "binding_kind": self.binding_kind,
            "binding_version": self.binding_version,
            "execution_id": self.execution_id,
            "trust_domain": self.trust_domain,
            "lifecycle": self.lifecycle,
            "candidate_repository_identity": self.candidate_repository_identity,
            "source_identities": dict(self.source_identities),
            "source_refs": dict(self.source_refs),
            "binding_hash": self.binding_hash,
        }

    def read_json(self, source_name: str) -> dict[str, Any]:
        validated = validate_runtime_evidence_source_binding(self)
        source = validated._sources.get(source_name)
        if source is None:
            raise ValueError(f"Runtime evidence source unavailable: {source_name}")
        return _load_json(source._path)

    def _source_path(self, source_name: str) -> Path:
        validated = validate_runtime_evidence_source_binding(self)
        source = validated._sources.get(source_name)
        if source is None:
            raise ValueError(f"Runtime evidence source unavailable: {source_name}")
        return source._path

    def _candidate_repository_root(self) -> Path:
        validate_runtime_evidence_source_binding(self)
        return self._candidate_repository_root_value


def _source_semantic_identity(name: str, value: Mapping[str, Any]) -> tuple[str, str]:
    if name == "candidate":
        candidate_hash = value.get("candidate_hash")
        if not isinstance(candidate_hash, str) or not _SHA256.fullmatch(candidate_hash):
            raise ValueError("Runtime Candidate identity invalid")
        ref = "CANDIDATE::{}@{}#{}".format(
            value.get("candidate_id"), value.get("candidate_version"), candidate_hash
        )
        return ref, candidate_hash
    if name == "decisions":
        decisions = value.get("accepted_decisions")
        if not isinstance(decisions, list) or not decisions:
            raise ValueError("Runtime Decision source invalid")
        normalized = sorted(
            [
                {
                "decision_item_id": str(item.get("decision_item_id", "")),
                "decision_semantic_hash": item.get("decision_semantic_hash", item.get("sha256")),
                }
                for item in decisions
            ],
            key=lambda item: item["decision_item_id"],
        )
        if any(
            not item["decision_item_id"]
            or not isinstance(item["decision_semantic_hash"], str)
            or not _SHA256.fullmatch(item["decision_semantic_hash"])
            for item in normalized
        ):
            raise ValueError("Runtime Decision semantic binding invalid")
        identity = _canonical_hash(normalized)
        return f"ACCEPTED_DECISIONS::{identity}", identity
    if name == "r5":
        _validate_self_hash(value, "binding_hash")
        identity = str(value["binding_hash"])
        return f"R5_BINDING::{value.get('binding_id')}#{identity}", identity
    if name == "r6":
        _validate_self_hash(value, "binding_hash")
        identity = str(value["binding_hash"])
        return f"R6_EVIDENCE::{value.get('schema_version')}#{identity}", identity
    identity = _canonical_hash(value)
    return f"SUPPORT::{name}#{identity}", identity


def _payload(
    *,
    execution_id: str,
    lifecycle: str,
    candidate_repository_identity: str,
    source_identities: Mapping[str, str],
    source_refs: Mapping[str, str],
) -> dict[str, Any]:
    return {
        "binding_kind": _BINDING_KIND,
        "binding_version": _BINDING_VERSION,
        "execution_id": execution_id,
        "trust_domain": "SHADOW_RUNTIME",
        "lifecycle": lifecycle,
        "candidate_repository_identity": candidate_repository_identity,
        "source_identities": dict(sorted(source_identities.items())),
        "source_refs": dict(sorted(source_refs.items())),
    }


def _validate_source_composition(values: Mapping[str, Mapping[str, Any]]) -> None:
    """Require Candidate, Decision, R5 and R6 to describe one execution subject."""
    candidate = values["candidate"]
    manifest = values["decisions"]
    r5 = values["r5"]
    r6 = values["r6"]
    candidate_id = candidate.get("candidate_id")
    candidate_version = candidate.get("candidate_version")
    candidate_hash = candidate.get("candidate_hash")
    candidate_identity = f"{candidate_id}@{candidate_version}"
    if (
        r5.get("candidate_hash") != candidate_hash
        or r5.get("candidate_identity") != candidate_identity
    ):
        raise ValueError("Runtime R5 Candidate binding mismatch")
    r6_candidate = r6.get("candidate_ref", {})
    if not isinstance(r6_candidate, Mapping) or any(
        r6_candidate.get(name) != expected
        for name, expected in {
            "candidate_id": candidate_id,
            "candidate_version": candidate_version,
            "candidate_hash": candidate_hash,
            "candidate_identity": candidate_identity,
        }.items()
    ):
        raise ValueError("Runtime R6 Candidate binding mismatch")
    candidate_decisions = sorted(str(item.get("ref_id", "")) for item in candidate.get("decisions", ()))
    accepted_decisions = sorted(
        str(item.get("decision_item_id", "")) for item in manifest.get("accepted_decisions", ())
    )
    if not candidate_decisions or candidate_decisions != accepted_decisions:
        raise ValueError("Runtime Candidate Decision binding mismatch")


def _issue_runtime_evidence_source_binding(
    spec: _RuntimeEvidenceSourceSpec,
) -> RuntimeEvidenceSourceBinding:
    """Validate and seal one binding without selecting it as active."""
    if type(spec) is not _RuntimeEvidenceSourceSpec:
        raise TypeError("Runtime evidence bootstrap requires trusted source specification")
    if not spec.execution_id.strip() or spec.lifecycle != "ACTIVE":
        raise ValueError("Runtime evidence binding requires an active execution identity")
    if set(spec.sources) < _REQUIRED_SOURCES:
        raise ValueError("Runtime evidence binding is incomplete")
    repository_root = Path(spec.candidate_repository_root).resolve(strict=True)
    if not repository_root.is_dir():
        raise ValueError("Runtime Candidate repository unavailable")
    candidate_repository_identity = hashlib.sha256(str(repository_root).encode("utf-8")).hexdigest()
    sources: dict[str, _BoundSource] = {}
    identities: dict[str, str] = {}
    refs: dict[str, str] = {}
    values: dict[str, Mapping[str, Any]] = {}
    for name, untrusted_path in sorted(spec.sources.items()):
        path = Path(untrusted_path).resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"Runtime evidence source is not a file: {name}")
        if name == "candidate":
            try:
                path.relative_to(repository_root)
            except ValueError as exc:
                raise ValueError("Runtime Candidate source is outside bound repository") from exc
        content_sha256 = _file_sha256(path)
        value = _load_json(path) if name in _REQUIRED_SOURCES else None
        if value is not None:
            values[name] = value
            source_ref, semantic_identity = _source_semantic_identity(name, value)
        else:
            source_ref, semantic_identity = f"SUPPORT::{name}#{content_sha256}", content_sha256
        source = _BoundSource(source_ref, content_sha256, semantic_identity, path)
        sources[name] = source
        identities[name] = _canonical_hash({
            "content_sha256": source.content_sha256,
            "semantic_identity": source.semantic_identity,
            "source_ref": source.source_ref,
        })
        refs[name] = source.source_ref
    _validate_source_composition(values)
    payload = _payload(
        execution_id=spec.execution_id,
        lifecycle=spec.lifecycle,
        candidate_repository_identity=candidate_repository_identity,
        source_identities=identities,
        source_refs=refs,
    )
    binding_hash = _canonical_hash(payload)
    binding = RuntimeEvidenceSourceBinding(
        binding_id=f"RUNTIME_EVIDENCE::{spec.execution_id}::{binding_hash[:16]}",
        **payload,
        binding_hash=binding_hash,
        _candidate_repository_root_value=repository_root,
        _sources=MappingProxyType(sources),
        _seal=_BINDING_SEAL,
    )
    _ISSUED_BINDINGS[id(binding)] = (weakref.ref(binding), binding.binding_hash)
    return binding


def _select_active_runtime_evidence_source_binding(
    binding: RuntimeEvidenceSourceBinding, *, persisted: bool
) -> RuntimeEvidenceSourceBinding:
    global _ACTIVE_BINDING
    issued = _ISSUED_BINDINGS.get(id(binding))
    if issued is None or issued[0]() is not binding or issued[1] != binding.binding_hash:
        raise ValueError("Unissued runtime evidence source binding")
    _ACTIVE_BINDING = binding
    if persisted:
        _PERSISTED_BINDING_IDS.add(id(binding))
    return binding


def _bootstrap_shadow_runtime_evidence_source_binding(
    spec: _RuntimeEvidenceSourceSpec,
) -> RuntimeEvidenceSourceBinding:
    """Trusted-host bootstrap hook; deliberately private and absent from supported APIs."""
    return _select_active_runtime_evidence_source_binding(
        _issue_runtime_evidence_source_binding(spec), persisted=False
    )


def validate_runtime_evidence_source_binding(value: Any) -> RuntimeEvidenceSourceBinding:
    if type(value) is not RuntimeEvidenceSourceBinding or value._seal is not _BINDING_SEAL:
        raise ValueError("Untrusted runtime evidence source binding")
    issued = _ISSUED_BINDINGS.get(id(value))
    if issued is None or issued[0]() is not value or issued[1] != value.binding_hash:
        raise ValueError("Unissued runtime evidence source binding")
    if _ACTIVE_BINDING is not value:
        raise ValueError("Runtime evidence source binding is inactive or replayed")
    if id(value) in _PERSISTED_BINDING_IDS:
        from .runtime_activation import _assert_persisted_binding_is_active

        _assert_persisted_binding_is_active(value)
    payload = _payload(
        execution_id=value.execution_id,
        lifecycle=value.lifecycle,
        candidate_repository_identity=value.candidate_repository_identity,
        source_identities=value.source_identities,
        source_refs=value.source_refs,
    )
    if (
        value.binding_kind != _BINDING_KIND
        or value.binding_version != _BINDING_VERSION
        or value.trust_domain != "SHADOW_RUNTIME"
        or value.lifecycle != "ACTIVE"
        or value.binding_hash != _canonical_hash(payload)
    ):
        raise ValueError("Runtime evidence source binding integrity mismatch")
    repository_root = value._candidate_repository_root_value.resolve(strict=True)
    if hashlib.sha256(str(repository_root).encode("utf-8")).hexdigest() != value.candidate_repository_identity:
        raise ValueError("Runtime Candidate repository binding stale")
    for name, source in value._sources.items():
        if _file_sha256(source._path) != source.content_sha256:
            raise ValueError(f"Runtime evidence source stale: {name}")
        if name in _REQUIRED_SOURCES:
            source_ref, semantic_identity = _source_semantic_identity(name, _load_json(source._path))
        else:
            source_ref = f"SUPPORT::{name}#{source.content_sha256}"
            semantic_identity = source.content_sha256
        if source_ref != source.source_ref or semantic_identity != source.semantic_identity:
            raise ValueError(f"Runtime evidence source identity mismatch: {name}")
        expected_identity = _canonical_hash({
            "content_sha256": source.content_sha256,
            "semantic_identity": source.semantic_identity,
            "source_ref": source.source_ref,
        })
        if value.source_identities.get(name) != expected_identity or value.source_refs.get(name) != source_ref:
            raise ValueError(f"Runtime evidence source binding mismatch: {name}")
    return value


def resolve_runtime_evidence_source_binding() -> RuntimeEvidenceSourceBinding:
    """Resolve the active runtime-owned binding without caller-selected source input."""
    global _ACTIVE_BINDING
    if _ACTIVE_BINDING is None:
        from .runtime_activation import _load_active_runtime_evidence_source_binding

        _ACTIVE_BINDING = _load_active_runtime_evidence_source_binding()
    elif id(_ACTIVE_BINDING) in _PERSISTED_BINDING_IDS:
        from .runtime_activation import _refresh_active_runtime_evidence_source_binding

        _ACTIVE_BINDING = _refresh_active_runtime_evidence_source_binding(_ACTIVE_BINDING)
    return validate_runtime_evidence_source_binding(_ACTIVE_BINDING)


def _reset_runtime_evidence_source_binding() -> None:
    """Test/qualification isolation hook; never a supported Product or Gate API."""
    global _ACTIVE_BINDING
    _ACTIVE_BINDING = None
