"""Runtime-owned exact bindings for Gate review evidence."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import json
import re
from typing import Any, Mapping, Optional, Sequence
import weakref

from aipe_vnext_m2.governance.runtime_evidence import (
    RuntimeEvidenceSourceBinding,
    resolve_runtime_evidence_source_binding,
    validate_runtime_evidence_source_binding,
)

from .contracts import canonical_hash


_CONTEXT_SEAL = object()
_CONTEXT_VERSION = "2"
_ISSUED_CONTEXTS: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MODE_TRUST_DOMAINS = {
    "SHADOW": "SHADOW_RUNTIME",
    "SHADOW_REPLAY": "SHADOW_RUNTIME",
    "SYNTHETIC_SHADOW": "TEST_RUNTIME",
    "PRODUCTION": "PRODUCTION_RUNTIME",
}
_PRODUCTION_CONTEXT_SEAL = object()
_ISSUED_PRODUCTION_CONTEXTS: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}


def _json_bytes(value: Mapping[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _validate_self_hash(value: Mapping[str, Any], field_name: str) -> None:
    expected = value.get(field_name)
    payload = dict(value)
    payload.pop(field_name, None)
    if not isinstance(expected, str) or expected != canonical_hash(payload):
        raise ValueError(f"Trusted Gate evidence {field_name} integrity mismatch")


def _project_like(value: Mapping[str, Any], template: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, expected in template.items():
        actual = value.get(key)
        if isinstance(expected, Mapping):
            if not isinstance(actual, Mapping):
                result[key] = actual
            else:
                result[key] = _project_like(actual, expected)
        else:
            result[key] = actual
    return result


@dataclass(frozen=True)
class TrustedGateEvidenceContext:
    context_id: str
    context_version: str
    runtime_context_id: str
    trust_domain: str
    r5_binding_json: bytes = field(repr=False)
    r6_composition_json: bytes = field(repr=False)
    accepted_decision_bindings_json: bytes = field(repr=False)
    runtime_source_binding_hash: str
    candidate_source_identity: str
    context_hash: str
    _runtime_source_binding: RuntimeEvidenceSourceBinding | None = field(
        repr=False, compare=False
    )
    _seal: object = field(repr=False, compare=False)

    @property
    def r5_binding(self) -> dict[str, Any]:
        if self.trust_domain == "SHADOW_RUNTIME":
            return self._validated_runtime_binding().read_json("r5")
        return json.loads(self.r5_binding_json)

    @property
    def r6_composition(self) -> dict[str, Any]:
        if self.trust_domain == "SHADOW_RUNTIME":
            return self._validated_runtime_binding().read_json("r6")
        return json.loads(self.r6_composition_json)

    @property
    def accepted_decision_bindings(self) -> list[dict[str, str]]:
        if self.trust_domain == "SHADOW_RUNTIME":
            manifest = self._validated_runtime_binding().read_json("decisions")
            return sorted(
                [
                    {
                        "decision_item_id": str(item["decision_item_id"]),
                        "decision_semantic_hash": item.get("decision_semantic_hash", item.get("sha256")),
                    }
                    for item in manifest["accepted_decisions"]
                ],
                key=lambda item: item["decision_item_id"],
            )
        return json.loads(self.accepted_decision_bindings_json)

    def _validated_runtime_binding(self) -> RuntimeEvidenceSourceBinding:
        if self._runtime_source_binding is None:
            raise ValueError("RUNTIME_EVIDENCE_SOURCE_BINDING_UNAVAILABLE")
        binding = validate_runtime_evidence_source_binding(self._runtime_source_binding)
        if binding.binding_hash != self.runtime_source_binding_hash:
            raise ValueError("Runtime evidence source binding changed")
        return binding

    def descriptor(self) -> dict[str, str]:
        candidate = self.trusted_candidate_ref()
        return {
            "trusted_evidence_context_id": self.context_id,
            "trusted_evidence_context_hash": self.context_hash,
            "runtime_evidence_source_binding_hash": self.runtime_source_binding_hash,
            "candidate_source_identity": self.candidate_source_identity,
            "candidate_repository_identity": self.trusted_candidate_repository_identity(),
            "trusted_candidate_ref": "CANDIDATE::{}@{}#{}".format(
                candidate["candidate_id"], candidate["candidate_version"], candidate["candidate_hash"]
            ),
            "r5_accepted_composition_hash": canonical_hash(self.r5_binding),
            "r6_accepted_composition_hash": canonical_hash(self.r6_composition),
            "accepted_decision_semantic_set_hash": canonical_hash(self.accepted_decision_bindings),
        }

    def trusted_candidate_ref(self) -> dict[str, Any]:
        if self.trust_domain == "SHADOW_RUNTIME":
            candidate = self._validated_runtime_binding().read_json("candidate")
            return {
                "candidate_id": candidate["candidate_id"],
                "candidate_version": candidate["candidate_version"],
                "candidate_hash": candidate["candidate_hash"],
            }
        binding = self.r5_binding
        identity = str(binding.get("candidate_identity", ""))
        candidate_id, separator, version = identity.rpartition("@")
        if not separator or not candidate_id or not version.isdigit():
            raise ValueError("TEST_RUNTIME_CANDIDATE_BINDING_INVALID")
        candidate_hash = binding.get("candidate_hash")
        if not isinstance(candidate_hash, str) or not _SHA256.fullmatch(candidate_hash):
            raise ValueError("TEST_RUNTIME_CANDIDATE_BINDING_INVALID")
        return {
            "candidate_id": candidate_id,
            "candidate_version": int(version),
            "candidate_hash": candidate_hash,
        }

    def trusted_candidate_repository_identity(self) -> str:
        if self.trust_domain == "SHADOW_RUNTIME":
            return self._validated_runtime_binding().candidate_repository_identity
        return f"TEST_RUNTIME::{self.runtime_context_id}"


@dataclass(frozen=True)
class ProductionGateEvidenceContext:
    context_id: str
    runtime_context_id: str
    trust_domain: str
    candidate_ref: Mapping[str, Any]
    candidate_repository_identity: str
    production_binding_hash: str
    r5_accepted_composition_hash: str
    r6_accepted_composition_hash: str
    accepted_decision_semantic_set_hash: str
    r5_binding_json: bytes = field(repr=False)
    r6_composition_json: bytes = field(repr=False)
    accepted_decision_bindings_json: bytes = field(repr=False)
    context_hash: str
    _repository_binding: Any = field(repr=False, compare=False)
    _production_binding: Any = field(repr=False, compare=False)
    _seal: object = field(repr=False, compare=False)

    def trusted_candidate_ref(self) -> dict[str, Any]:
        return dict(self.candidate_ref)

    def trusted_candidate_repository_identity(self) -> str:
        return self.candidate_repository_identity

    @property
    def r5_binding(self) -> dict[str, Any]:
        return json.loads(self.r5_binding_json)

    @property
    def r6_composition(self) -> dict[str, Any]:
        return json.loads(self.r6_composition_json)

    @property
    def accepted_decision_bindings(self) -> list[dict[str, str]]:
        return json.loads(self.accepted_decision_bindings_json)

    def descriptor(self) -> dict[str, str]:
        return {
            "trusted_evidence_context_id": self.context_id,
            "trusted_evidence_context_hash": self.context_hash,
            "production_binding_hash": self.production_binding_hash,
            "candidate_repository_identity": self.candidate_repository_identity,
            "r5_accepted_composition_hash": self.r5_accepted_composition_hash,
            "r6_accepted_composition_hash": self.r6_accepted_composition_hash,
            "accepted_decision_semantic_set_hash": self.accepted_decision_semantic_set_hash,
        }


def create_production_gate_evidence_context(
    candidate: Mapping[str, Any], repository_binding: Any, production_binding: Any, *,
    projection_binding: Optional[Mapping[str, Any]] = None,
    prototype_evidence: Optional[Mapping[str, Any]] = None,
    accepted_decision_bindings: Sequence[Mapping[str, Any]] = (),
) -> ProductionGateEvidenceContext:
    """Issue a sealed production Gate context from active runtime capabilities."""
    from aipe_vnext_m2.governance.repository_binding import validate_trusted_repository_binding
    from aipe_vnext_m2.governance.runtime_activation import (
        resolve_active_production_quick_binding,
        validate_production_quick_binding,
    )

    repository = validate_trusted_repository_binding(repository_binding)
    binding = validate_production_quick_binding(production_binding)
    active = resolve_active_production_quick_binding()
    if repository.trust_domain != "PRODUCTION_RUNTIME":
        raise ValueError("PRODUCTION_GATE_REPOSITORY_TRUST_INVALID")
    if active.binding_hash != binding.binding_hash:
        raise ValueError("PRODUCTION_GATE_BINDING_NOT_ACTIVE")
    candidate_ref = {
        "candidate_id": candidate["candidate_id"],
        "candidate_version": candidate["candidate_version"],
        "candidate_hash": candidate["candidate_hash"],
    }
    r5_binding = deepcopy(dict(projection_binding or {}))
    r6_composition = deepcopy(dict(prototype_evidence or {}))
    normalized_decisions = sorted(
        [
            {
                "decision_item_id": str(item["decision_item_id"]),
                "decision_semantic_hash": item.get("decision_semantic_hash", item.get("sha256")),
            }
            for item in accepted_decision_bindings
        ],
        key=lambda item: item["decision_item_id"],
    )
    if r5_binding:
        _validate_self_hash(r5_binding, "binding_hash")
    if r6_composition:
        _validate_self_hash(r6_composition, "binding_hash")
    if normalized_decisions and decision_binding_reasons(normalized_decisions):
        raise ValueError("PRODUCTION_GATE_ACCEPTED_DECISION_BINDING_INVALID")
    payload = {
        "runtime_context_id": binding.binding_id,
        "trust_domain": "PRODUCTION_RUNTIME",
        "candidate_ref": candidate_ref,
        "candidate_repository_identity": repository.repository_identity,
        "production_binding_hash": binding.binding_hash,
        "r5_accepted_composition_hash": canonical_hash(r5_binding),
        "r6_accepted_composition_hash": canonical_hash(r6_composition),
        "accepted_decision_semantic_set_hash": canonical_hash(normalized_decisions),
    }
    context_hash = canonical_hash(payload)
    context = ProductionGateEvidenceContext(
        context_id=f"GATE_EVIDENCE::{binding.binding_id}::{context_hash[:16]}",
        **payload,
        context_hash=context_hash,
        r5_binding_json=_json_bytes(r5_binding),
        r6_composition_json=_json_bytes(r6_composition),
        accepted_decision_bindings_json=json.dumps(
            normalized_decisions, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8"),
        _repository_binding=repository,
        _production_binding=binding,
        _seal=_PRODUCTION_CONTEXT_SEAL,
    )
    _ISSUED_PRODUCTION_CONTEXTS[id(context)] = (weakref.ref(context), context_hash)
    return context


def validate_production_gate_evidence_context(value: Any) -> ProductionGateEvidenceContext:
    from aipe_vnext_m2.governance.repository_binding import validate_trusted_repository_binding
    from aipe_vnext_m2.governance.runtime_activation import (
        resolve_active_production_quick_binding,
        validate_production_quick_binding,
    )

    if type(value) is not ProductionGateEvidenceContext or value._seal is not _PRODUCTION_CONTEXT_SEAL:
        raise ValueError("UNTRUSTED_PRODUCTION_GATE_EVIDENCE_CONTEXT")
    issued = _ISSUED_PRODUCTION_CONTEXTS.get(id(value))
    if issued is None or issued[0]() is not value or issued[1] != value.context_hash:
        raise ValueError("UNISSUED_PRODUCTION_GATE_EVIDENCE_CONTEXT")
    repository = validate_trusted_repository_binding(value._repository_binding)
    binding = validate_production_quick_binding(value._production_binding)
    active = resolve_active_production_quick_binding()
    expected = canonical_hash({
        "runtime_context_id": value.runtime_context_id,
        "trust_domain": value.trust_domain,
        "candidate_ref": dict(value.candidate_ref),
        "candidate_repository_identity": value.candidate_repository_identity,
        "production_binding_hash": value.production_binding_hash,
        "r5_accepted_composition_hash": canonical_hash(value.r5_binding),
        "r6_accepted_composition_hash": canonical_hash(value.r6_composition),
        "accepted_decision_semantic_set_hash": canonical_hash(value.accepted_decision_bindings),
    })
    if (
        value.trust_domain != "PRODUCTION_RUNTIME"
        or value.context_hash != expected
        or repository.repository_identity != value.candidate_repository_identity
        or binding.binding_hash != value.production_binding_hash
        or active.binding_hash != binding.binding_hash
        or value.r5_accepted_composition_hash != canonical_hash(value.r5_binding)
        or value.r6_accepted_composition_hash != canonical_hash(value.r6_composition)
        or value.accepted_decision_semantic_set_hash != canonical_hash(value.accepted_decision_bindings)
    ):
        raise ValueError("PRODUCTION_GATE_EVIDENCE_CONTEXT_STALE")
    return value


def _issue_context(
    r5_binding: Mapping[str, Any],
    r6_composition: Mapping[str, Any],
    accepted_decision_bindings: Sequence[Mapping[str, Any]],
    *,
    runtime_context_id: str,
    trust_domain: str,
    runtime_source_binding: RuntimeEvidenceSourceBinding | None = None,
) -> TrustedGateEvidenceContext:
    _validate_self_hash(r5_binding, "binding_hash")
    _validate_self_hash(r6_composition, "binding_hash")
    normalized_decisions = sorted(
        [
            {
                "decision_item_id": str(item["decision_item_id"]),
                "decision_semantic_hash": item.get("decision_semantic_hash", item.get("sha256")),
            }
            for item in accepted_decision_bindings
        ],
        key=lambda item: item["decision_item_id"],
    )
    if decision_binding_reasons(normalized_decisions):
        raise ValueError("Trusted Gate evidence Decision semantic binding invalid")
    r5_json = _json_bytes(r5_binding)
    r6_json = _json_bytes(r6_composition)
    source_binding_hash = "TEST_RUNTIME_INLINE"
    candidate_source_identity = "TEST_RUNTIME_INLINE"
    if trust_domain == "SHADOW_RUNTIME":
        if runtime_source_binding is None:
            raise ValueError("RUNTIME_EVIDENCE_SOURCE_BINDING_UNAVAILABLE")
        runtime_source_binding = validate_runtime_evidence_source_binding(runtime_source_binding)
        source_binding_hash = runtime_source_binding.binding_hash
        candidate_source_identity = runtime_source_binding.source_identities["candidate"]
    payload = {
        "context_version": _CONTEXT_VERSION,
        "runtime_context_id": runtime_context_id,
        "trust_domain": trust_domain,
        "runtime_evidence_source_binding_hash": source_binding_hash,
        "candidate_source_identity": candidate_source_identity,
        "r5_accepted_composition_hash": canonical_hash(r5_binding),
        "r6_accepted_composition_hash": canonical_hash(r6_composition),
        "accepted_decision_semantic_set_hash": canonical_hash(normalized_decisions),
    }
    context_hash = canonical_hash(payload)
    context = TrustedGateEvidenceContext(
        context_id=f"GATE_EVIDENCE::{runtime_context_id}::{context_hash[:16]}",
        context_version=_CONTEXT_VERSION,
        runtime_context_id=runtime_context_id,
        trust_domain=trust_domain,
        r5_binding_json=r5_json,
        r6_composition_json=r6_json,
        accepted_decision_bindings_json=json.dumps(
            normalized_decisions, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8"),
        runtime_source_binding_hash=source_binding_hash,
        candidate_source_identity=candidate_source_identity,
        context_hash=context_hash,
        _runtime_source_binding=runtime_source_binding,
        _seal=_CONTEXT_SEAL,
    )
    _ISSUED_CONTEXTS[id(context)] = (weakref.ref(context), context.context_hash)
    return context


def initialize_shadow_runtime_gate_evidence_context() -> TrustedGateEvidenceContext:
    """Resolve runtime-owned sources without executable or caller-selected roots."""
    source_binding = resolve_runtime_evidence_source_binding()
    manifest = source_binding.read_json("decisions")
    return _issue_context(
        source_binding.read_json("r5"),
        source_binding.read_json("r6"),
        manifest["accepted_decisions"],
        runtime_context_id=source_binding.execution_id,
        trust_domain="SHADOW_RUNTIME",
        runtime_source_binding=source_binding,
    )


def create_trusted_test_gate_evidence_context(
    r5_binding: Mapping[str, Any],
    r6_composition: Mapping[str, Any],
    accepted_decision_bindings: Sequence[Mapping[str, Any]],
    *,
    test_runtime_id: str,
) -> TrustedGateEvidenceContext:
    """Issue a sealed test-only context; serialized data never restores trust."""
    if not isinstance(test_runtime_id, str) or not test_runtime_id.strip():
        raise ValueError("Trusted Gate evidence test context requires runtime identity")
    return _issue_context(
        r5_binding,
        r6_composition,
        accepted_decision_bindings,
        runtime_context_id=test_runtime_id,
        trust_domain="TEST_RUNTIME",
    )


def validate_trusted_gate_evidence_context(value: Any) -> TrustedGateEvidenceContext:
    if type(value) is not TrustedGateEvidenceContext or value._seal is not _CONTEXT_SEAL:
        raise ValueError("Untrusted Gate evidence context")
    issued = _ISSUED_CONTEXTS.get(id(value))
    if issued is None or issued[0]() is not value or issued[1] != value.context_hash:
        raise ValueError("Unissued Gate evidence context")
    expected = canonical_hash({
        "context_version": value.context_version,
        "runtime_context_id": value.runtime_context_id,
        "trust_domain": value.trust_domain,
        "runtime_evidence_source_binding_hash": value.runtime_source_binding_hash,
        "candidate_source_identity": value.candidate_source_identity,
        "r5_accepted_composition_hash": canonical_hash(value.r5_binding),
        "r6_accepted_composition_hash": canonical_hash(value.r6_composition),
        "accepted_decision_semantic_set_hash": canonical_hash(value.accepted_decision_bindings),
    })
    if (
        value.context_version != _CONTEXT_VERSION
        or value.trust_domain not in {"SHADOW_RUNTIME", "TEST_RUNTIME"}
        or value.context_hash != expected
    ):
        raise ValueError("Trusted Gate evidence context integrity mismatch")
    if value.trust_domain == "SHADOW_RUNTIME":
        value._validated_runtime_binding()
    _validate_self_hash(value.r5_binding, "binding_hash")
    _validate_self_hash(value.r6_composition, "binding_hash")
    return value


def resolve_gate_runtime_trust(
    mode: str,
    context: TrustedGateEvidenceContext | ProductionGateEvidenceContext | None,
) -> TrustedGateEvidenceContext | ProductionGateEvidenceContext:
    """Resolve and enforce the one allowed execution-mode/trust-domain pairing."""
    expected_domain = _MODE_TRUST_DOMAINS.get(mode)
    if expected_domain is None:
        raise ValueError("GATE_EXECUTION_MODE_INVALID")
    if context is None:
        if expected_domain != "SHADOW_RUNTIME":
            raise ValueError("SYNTHETIC_GATE_EVIDENCE_CONTEXT_REQUIRED")
        context = initialize_shadow_runtime_gate_evidence_context()
    validated = (
        validate_production_gate_evidence_context(context)
        if expected_domain == "PRODUCTION_RUNTIME"
        else validate_trusted_gate_evidence_context(context)
    )
    if validated.trust_domain != expected_domain:
        raise ValueError("GATE_RUNTIME_TRUST_DOMAIN_MISMATCH")
    return validated


def decision_bindings(candidate: Mapping[str, Any]) -> list[dict[str, str | None]]:
    return sorted(
        [
            {
                "decision_item_id": str(item["ref_id"]),
                "decision_semantic_hash": item.get("sha256"),
            }
            for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION"
        ],
        key=lambda item: item["decision_item_id"],
    )


def decision_binding_reasons(bindings: Sequence[Mapping[str, Any]]) -> list[str]:
    reasons: list[str] = []
    ids = [str(item.get("decision_item_id", "")) for item in bindings]
    hashes = [item.get("decision_semantic_hash") for item in bindings]
    if not ids or any(not item for item in ids) or len(set(ids)) != len(ids):
        reasons.append("DECISION_BINDING_SET_INVALID")
    if any(not isinstance(item, str) or not _SHA256.fullmatch(item) for item in hashes):
        reasons.append("FAIL_CLOSED_STALE_OR_INCOMPLETE_DECISION_BINDING")
    return reasons


def candidate_artifact_refs(candidate: Mapping[str, Any]) -> list[str]:
    refs = [
        "CANDIDATE::{}@{}#{}".format(
            candidate["candidate_id"], candidate["candidate_version"], candidate["candidate_hash"]
        )
    ]
    refs.extend(
        f"DECISION::{item['decision_item_id']}#{item['decision_semantic_hash']}"
        for item in decision_bindings(candidate)
        if isinstance(item.get("decision_semantic_hash"), str)
        and _SHA256.fullmatch(item["decision_semantic_hash"])
    )
    return refs


class GateEvidenceBindingVerifier:
    """One verifier for packet, Decision, accepted-source and freshness closure."""

    def __init__(self, context: TrustedGateEvidenceContext | ProductionGateEvidenceContext | None = None):
        self.context = (
            validate_production_gate_evidence_context(context)
            if isinstance(context, ProductionGateEvidenceContext)
            else validate_trusted_gate_evidence_context(context) if context is not None else None
        )

    def candidate_binding_reasons(self, candidate: Mapping[str, Any]) -> list[str]:
        if self.context is None:
            return ["TRUSTED_RUNTIME_CANDIDATE_UNAVAILABLE"]
        trusted_ref = self.context.trusted_candidate_ref()
        supplied_ref = {
            "candidate_id": candidate.get("candidate_id"),
            "candidate_version": candidate.get("candidate_version"),
            "candidate_hash": candidate.get("candidate_hash"),
        }
        reasons: list[str] = []
        if supplied_ref != trusted_ref:
            reasons.append("RUNTIME_CANDIDATE_BINDING_MISMATCH")
        if self.context.trust_domain == "SHADOW_RUNTIME":
            trusted_candidate = self.context._validated_runtime_binding().read_json("candidate")
            if dict(candidate) != trusted_candidate:
                reasons.append("RUNTIME_CANDIDATE_CONTENT_MISMATCH")
        return reasons

    def q1_reasons(self, candidate: Mapping[str, Any]) -> list[str]:
        bindings = decision_bindings(candidate)
        return [
            *(decision_binding_reasons(bindings) if bindings else []),
            *self.candidate_binding_reasons(candidate),
        ]

    def q2_source_reasons(
        self,
        candidate: Mapping[str, Any],
        *,
        projection: Mapping[str, Any],
        projection_binding: Mapping[str, Any],
        prototype_evidence: Mapping[str, Any],
        accepted_decision_bindings: Sequence[Mapping[str, Any]],
        r5_decision_semantic_set_hash: str,
    ) -> list[str]:
        if self.context is None:
            return ["TRUSTED_ACCEPTED_SOURCE_UNAVAILABLE"]
        reasons: list[str] = self.candidate_binding_reasons(candidate)
        trusted_r5 = self.context.r5_binding
        trusted_r6 = self.context.r6_composition
        candidate_hash = candidate.get("candidate_hash")
        trusted_decisions = self.context.accepted_decision_bindings
        current_decisions = [item["decision_item_id"] for item in trusted_decisions]
        if list(accepted_decision_bindings) != trusted_decisions:
            reasons.append("ACCEPTED_DECISION_SEMANTIC_BINDING_MISMATCH")
        if current_decisions != sorted(str(item["ref_id"]) for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION"):
            reasons.append("ACCEPTED_DECISION_BINDING_MISMATCH")

        if projection_binding.get("candidate_hash") != candidate_hash:
            reasons.append("R5_PROJECTION_STALE")
        if projection_binding.get("decision_set_hash") != r5_decision_semantic_set_hash:
            reasons.append("R5_DECISION_SET_STALE")
        supplied_projection_hash = projection.get("projection_hash") or canonical_hash(
            projection.get("projection", projection)
        )
        if (
            projection_binding.get("projection_hash") != supplied_projection_hash
            or projection_binding.get("projection_hash") != trusted_r5.get("projection_hash")
            or projection_binding.get("projection_run_id") != trusted_r5.get("projection_run_id")
        ):
            reasons.append("R5_PROJECTION_IDENTITY_INVALID")
        for field_name, reason in (
            ("finding_set_hash", "R5_FINDING_SET_STALE"),
            ("support_index_hash", "R5_SUPPORT_INDEX_STALE"),
            ("r5_tree_hash", "R5_TREE_STALE"),
        ):
            if projection_binding.get(field_name) != trusted_r5.get(field_name):
                reasons.append(reason)
        if any(
            projection_binding.get(field_name) != trusted_r5.get(field_name)
            for field_name in ("lifecycle", "activation_state", "authority_level", "schema_version")
        ):
            reasons.append("R5_BINDING_AUTHORITY_INVALID")
        try:
            _validate_self_hash(projection_binding, "binding_hash")
        except ValueError:
            reasons.append("R5_BINDING_IDENTITY_INVALID")
        if dict(projection_binding) != trusted_r5:
            reasons.append("R5_ACCEPTED_COMPOSITION_MISMATCH")

        proto_candidate = prototype_evidence.get("candidate_ref", {})
        if proto_candidate.get("candidate_hash") != candidate_hash:
            reasons.append("R6_PROTOTYPE_STALE")
        if prototype_evidence.get("accepted_decision_refs") != [
            f"DECISION::{ref}" for ref in current_decisions
        ]:
            reasons.append("R6_DECISION_SET_STALE")
        if prototype_evidence.get("authority") != trusted_r6.get("authority"):
            reasons.append("R6_EVIDENCE_COMPOSITION_REQUIRED")
        if not prototype_evidence.get("current_runtime_tree"):
            reasons.append("R6_CURRENT_RUNTIME_TREE_MISSING")
        if prototype_evidence.get("current_runtime_tree") != trusted_r6.get("current_runtime_tree"):
            reasons.append("R6_CURRENT_RUNTIME_TREE_STALE")
        if not prototype_evidence.get("immutable_artifact", {}).get("tree_hash"):
            reasons.append("R6_IMMUTABLE_ARTIFACT_BINDING_MISSING")
        if prototype_evidence.get("immutable_artifact") != trusted_r6.get("immutable_artifact"):
            reasons.append("R6_IMMUTABLE_ARTIFACT_IDENTITY_STALE")
        supplied_runtime = prototype_evidence.get("runtime_validation", {})
        trusted_runtime = trusted_r6.get("runtime_validation", {})
        if supplied_runtime.get("reconciliation_hash") != trusted_runtime.get("reconciliation_hash"):
            reasons.append("R6_RECONCILIATION_STALE")
        if supplied_runtime.get("status") != "PASS":
            reasons.append("R6_PROTOTYPE_EVIDENCE_INVALID")
        projected_r6 = _project_like(prototype_evidence, trusted_r6)
        try:
            _validate_self_hash(projected_r6, "binding_hash")
        except ValueError:
            reasons.append("R6_EVIDENCE_BINDING_INVALID")
        if projected_r6 != trusted_r6:
            reasons.append("R6_ACCEPTED_COMPOSITION_MISMATCH")
        return list(dict.fromkeys(reasons))

    def trace_anchors(self) -> dict[str, str]:
        if self.context is None:
            return {}
        return self.context.descriptor()

    def q1_artifact_refs(self, candidate: Mapping[str, Any]) -> list[str]:
        return candidate_artifact_refs(candidate)

    def q2_artifact_refs(self, candidate: Mapping[str, Any]) -> tuple[list[str], list[str]]:
        if self.context is None:
            raise ValueError("Trusted accepted source unavailable")
        r5 = self.context.r5_binding
        r6 = self.context.r6_composition
        review_refs = [
            "CANDIDATE::{}@{}#{}".format(
                candidate["candidate_id"], candidate["candidate_version"], candidate["candidate_hash"]
            ),
            *[
                f"DECISION::{item['decision_item_id']}#{item['decision_semantic_hash']}"
                for item in self.context.accepted_decision_bindings
            ],
            f"R5_PROJECTION::{r5['projection_run_id']}#{r5['projection_hash']}",
            f"R5_BINDING::{r5['binding_id']}#{r5['binding_hash']}",
            f"R6_EVIDENCE::{r6['schema_version']}#{r6['binding_hash']}",
            f"R6_RUNTIME::{r6['current_runtime_tree']}",
            f"R6_RECONCILIATION::{r6['runtime_validation']['reconciliation_hash']}",
        ]
        prototype_refs = [f"R6_ARTIFACT::{r6['immutable_artifact']['tree_hash']}"]
        return review_refs, prototype_refs

    def validate_packet_freshness(
        self,
        candidate: Mapping[str, Any],
        packet: Mapping[str, Any],
    ) -> None:
        if self.context is not None:
            try:
                if isinstance(self.context, ProductionGateEvidenceContext):
                    validate_production_gate_evidence_context(self.context)
                else:
                    validate_trusted_gate_evidence_context(self.context)
            except ValueError as exc:
                raise ValueError("TRUSTED_ACCEPTED_SOURCE_STALE") from exc
        anchors = packet.get("trace_anchors", {})
        if packet.get("gate_id") == "HG-Q1":
            bindings = decision_bindings(candidate)
            reasons = self.q1_reasons(candidate)
            expected_review, expected_prototype = self.q1_artifact_refs(candidate), []
            if self.context is not None:
                for key, expected in self.context.descriptor().items():
                    if anchors.get(key) != expected:
                        reasons.append("ACCEPTED_EVIDENCE_COMPOSITION_STALE")
        elif packet.get("gate_id") == "HG-Q2":
            reasons = []
            if self.context is None:
                reasons.append("TRUSTED_ACCEPTED_SOURCE_UNAVAILABLE")
                bindings = []
                expected_review, expected_prototype = [], []
            else:
                bindings = self.context.accepted_decision_bindings
                if [item["decision_item_id"] for item in bindings] != sorted(
                    str(item["ref_id"]) for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION"
                ):
                    reasons.append("ACCEPTED_DECISION_BINDING_MISMATCH")
                expected_review, expected_prototype = self.q2_artifact_refs(candidate)
                for key, expected in self.context.descriptor().items():
                    if anchors.get(key) != expected:
                        reasons.append("ACCEPTED_EVIDENCE_COMPOSITION_STALE")
        else:
            bindings = []
            reasons = []
            reasons.append("GATE_BINDING_INVALID")
            expected_review, expected_prototype = [], []
        if anchors.get("decision_item_bindings") != bindings:
            reasons.append("DECISION_CONTENT_STALE")
        if anchors.get("decision_content_set_hash") != canonical_hash(bindings):
            reasons.append("DECISION_CONTENT_SET_STALE")
        if anchors.get("incomplete_decision_refs"):
            reasons.append("FAIL_CLOSED_STALE_OR_INCOMPLETE_DECISION_BINDING")
        if packet.get("review_artifact_refs") != expected_review or packet.get("prototype_refs") != expected_prototype:
            reasons.append("PACKET_REVIEWED_ARTIFACT_BINDING_STALE")
        if reasons:
            for priority in (
                "FAIL_CLOSED_STALE_OR_INCOMPLETE_DECISION_BINDING",
                "DECISION_CONTENT_STALE",
                "DECISION_CONTENT_SET_STALE",
            ):
                if priority in reasons:
                    raise ValueError(priority)
            raise ValueError(reasons[0])

    @staticmethod
    def validate_decision_reviewed_artifacts(
        packet: Mapping[str, Any], decision: Mapping[str, Any]
    ) -> None:
        expected = sorted(list(packet.get("review_artifact_refs", ())) + list(packet.get("prototype_refs", ())))
        actual = decision.get("reviewed_artifact_refs")
        if not isinstance(actual, list) or sorted(actual) != expected or len(actual) != len(set(actual)):
            raise ValueError("GATE_DECISION_REVIEWED_ARTIFACT_MISMATCH")
