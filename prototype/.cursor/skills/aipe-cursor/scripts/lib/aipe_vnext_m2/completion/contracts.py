"""Small governance-state contracts for R8; none is Product authority."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence
import weakref

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.product.contracts import validate_candidate_artifact, validate_delta


class CompletionRejected(ValueError):
    pass


_COMPLETION_AUTHORIZATION_SEAL = object()
_ISSUED_COMPLETION_AUTHORIZATIONS: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}
_COMPLETION_RUNTIME_READERS: dict[int, weakref.ReferenceType[Any]] = {}


@dataclass(frozen=True)
class CompletionAuthorizationFact:
    """Canonical governance fact issued only by accepted Formal HG-Q2."""

    schema_version: str
    fact_id: str
    issuer: str
    gate_id: str
    outcome: str
    authorized_candidate_ref: Mapping[str, Any]
    q2_human_evidence_hash: str
    accepted_decision_id: str
    accepted_decision_hash: str
    production_binding_hash: str
    fact_hash: str
    _seal: object = field(repr=False, compare=False)

    def descriptor(self) -> dict[str, Any]:
        return {
            name: deepcopy(getattr(self, name))
            for name in (
                "schema_version", "fact_id", "issuer", "gate_id", "outcome",
                "authorized_candidate_ref", "q2_human_evidence_hash",
                "accepted_decision_id", "accepted_decision_hash",
                "production_binding_hash", "fact_hash",
            )
        }


def _issue_completion_authorization_fact(
    candidate: Mapping[str, Any], *, human_evidence: Mapping[str, Any],
    accepted_decision: Mapping[str, Any], production_binding_hash: str, runtime: Any,
) -> CompletionAuthorizationFact:
    """Internal issuer used by the canonical Formal Gate runtime after Q2 commit."""
    from aipe_vnext_m2.gates.recovery_guard import require_no_unresolved_formal_recovery
    require_no_unresolved_formal_recovery(
        runtime, applying_evidence=getattr(runtime.human_decision_port, "_applying_evidence", None))
    validated = validate_candidate_artifact(candidate)
    if validated["maturity"] != "DIRECTION_ACCEPTED" and not (validated["maturity"] == "FULL_PRODUCT_CANDIDATE" and accepted_decision.get("reconfirmation") is True):
        raise CompletionRejected("COMPLETION_AUTHORIZATION_REQUIRES_DIRECTION_ACCEPTED")
    if human_evidence.get("gate_id") != "HG-Q2" or human_evidence.get("outcome") != "ACCEPT":
        raise CompletionRejected("COMPLETION_AUTHORIZATION_REQUIRES_FORMAL_HG_Q2_ACCEPT")
    if (
        accepted_decision.get("gate_id") != "HG-Q2"
        or accepted_decision.get("formal_human_evidence_hash") != human_evidence.get("evidence_hash")
        or accepted_decision.get("authority_class") != "FORMAL_HUMAN_GATE_AUTHORITY"
    ):
        raise CompletionRejected("COMPLETION_AUTHORIZATION_DECISION_BINDING_INVALID")
    decision_id = str(accepted_decision.get("decision_id", ""))
    decision_hash = str(accepted_decision.get("decision_hash", ""))
    if not any(
        item.get("ref_id") == decision_id and item.get("sha256") == decision_hash
        for item in validated.get("decisions", ())
    ):
        raise CompletionRejected("COMPLETION_AUTHORIZATION_DECISION_NOT_COMMITTED")
    payload = {
        "schema_version": "AIPE_M2_COMPLETION_AUTHORIZATION_FACT_V1",
        "fact_id": f"COMPLETION_AUTHORIZED::{human_evidence['evidence_id']}",
        "issuer": "CANONICAL_FORMAL_HG_Q2_RUNTIME",
        "gate_id": "HG-Q2",
        "outcome": "COMPLETION_AUTHORIZED",
        "authorized_candidate_ref": candidate_ref(validated),
        "q2_human_evidence_hash": str(human_evidence["evidence_hash"]),
        "accepted_decision_id": decision_id,
        "accepted_decision_hash": decision_hash,
        "production_binding_hash": production_binding_hash,
    }
    fact_hash = canonical_hash(payload)
    fact = CompletionAuthorizationFact(
        **payload, fact_hash=fact_hash, _seal=_COMPLETION_AUTHORIZATION_SEAL
    )
    _ISSUED_COMPLETION_AUTHORIZATIONS[id(fact)] = (weakref.ref(fact), fact_hash)
    _COMPLETION_RUNTIME_READERS[id(fact)] = weakref.ref(runtime)
    return fact


def validate_completion_authorization_fact(
    value: Any, candidate: Mapping[str, Any], *, production_binding_hash: str,
) -> CompletionAuthorizationFact:
    if type(value) is not CompletionAuthorizationFact or value._seal is not _COMPLETION_AUTHORIZATION_SEAL:
        raise CompletionRejected("UNTRUSTED_COMPLETION_AUTHORIZATION")
    issued = _ISSUED_COMPLETION_AUTHORIZATIONS.get(id(value))
    if issued is None or issued[0]() is not value or issued[1] != value.fact_hash:
        raise CompletionRejected("UNISSUED_COMPLETION_AUTHORIZATION")
    reader = _COMPLETION_RUNTIME_READERS.get(id(value))
    runtime = reader() if reader is not None else None
    if runtime is None:
        raise CompletionRejected("COMPLETION_AUTHORIZATION_RUNTIME_UNAVAILABLE")
    from aipe_vnext_m2.gates.recovery_guard import require_no_unresolved_formal_recovery
    require_no_unresolved_formal_recovery(runtime)
    descriptor = value.descriptor()
    supplied_hash = descriptor.pop("fact_hash")
    if supplied_hash != canonical_hash(descriptor):
        raise CompletionRejected("COMPLETION_AUTHORIZATION_TAMPERED")
    validated = validate_candidate_artifact(candidate)
    if (
        value.schema_version != "AIPE_M2_COMPLETION_AUTHORIZATION_FACT_V1"
        or value.issuer != "CANONICAL_FORMAL_HG_Q2_RUNTIME"
        or value.gate_id != "HG-Q2"
        or value.outcome != "COMPLETION_AUTHORIZED"
        or dict(value.authorized_candidate_ref) != candidate_ref(validated)
        or value.production_binding_hash != production_binding_hash
        or not any(
            item.get("ref_id") == value.accepted_decision_id
            and item.get("sha256") == value.accepted_decision_hash
            for item in validated.get("decisions", ())
        )
    ):
        raise CompletionRejected("COMPLETION_AUTHORIZATION_BINDING_STALE")
    return value


FORBIDDEN_GENERATOR_TOKENS = {
    "expected_page_set",
    "expected_action_set",
    "placement_generator",
    "available_field_renderer",
    "m1_prototype",
}


def candidate_ref(candidate: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": candidate["candidate_id"],
        "candidate_version": candidate["candidate_version"],
        "candidate_hash": candidate["candidate_hash"],
    }


def decision_bindings(values: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    result = sorted(
        (
            {
                "decision_item_id": str(item["decision_item_id"]),
                "decision_semantic_hash": str(item["decision_semantic_hash"]),
            }
            for item in values
        ),
        key=lambda item: item["decision_item_id"],
    )
    if len({item["decision_item_id"] for item in result}) != len(result):
        raise CompletionRejected("DUPLICATE_ACCEPTED_DECISION_ID")
    if any(
        len(item["decision_semantic_hash"]) != 64
        or any(char not in "0123456789abcdef" for char in item["decision_semantic_hash"])
        for item in result
    ):
        raise CompletionRejected("ACCEPTED_DECISION_SEMANTIC_HASH_INVALID")
    return result


def execution_binding(
    *, binding_id: str, candidate: Mapping[str, Any], decisions: Sequence[Mapping[str, Any]],
    repository_identity: str, lineage_identity: str, lifecycle: str = "ACTIVE",
) -> dict[str, Any]:
    bindings = decision_bindings(decisions)
    value = {
        "binding_id": binding_id,
        "lifecycle": lifecycle,
        "candidate_ref": candidate_ref(candidate),
        "accepted_decision_semantic_set_hash": canonical_hash(bindings),
        "repository_identity": repository_identity,
        "lineage_identity": lineage_identity,
    }
    value["binding_hash"] = canonical_hash(value)
    return value


def validate_execution_binding(
    value: Mapping[str, Any], candidate: Mapping[str, Any], decisions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    binding = deepcopy(dict(value))
    supplied_hash = binding.pop("binding_hash", None)
    if supplied_hash != canonical_hash(binding):
        raise CompletionRejected("ACTIVE_EXECUTION_BINDING_INTEGRITY_INVALID")
    binding["binding_hash"] = supplied_hash
    if binding.get("lifecycle") != "ACTIVE":
        raise CompletionRejected("ACTIVE_EXECUTION_BINDING_NOT_ACTIVE")
    if binding.get("candidate_ref") != candidate_ref(candidate):
        raise CompletionRejected("ACTIVE_EXECUTION_CANDIDATE_STALE")
    if binding.get("accepted_decision_semantic_set_hash") != canonical_hash(decision_bindings(decisions)):
        raise CompletionRejected("ACTIVE_EXECUTION_DECISION_SET_STALE")
    if not binding.get("repository_identity") or not binding.get("lineage_identity"):
        raise CompletionRejected("ACTIVE_EXECUTION_LINEAGE_BINDING_MISSING")
    return binding


def _contains_forbidden_generator(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(
            str(key).casefold() in FORBIDDEN_GENERATOR_TOKENS or _contains_forbidden_generator(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_forbidden_generator(item) for item in value)
    return False


def validate_completion_entry(
    candidate_value: Mapping[str, Any], delta_value: Mapping[str, Any], *,
    completion_authorized: Optional[bool] = None,
    completion_authorization: Optional[CompletionAuthorizationFact] = None,
    accepted_decisions: Sequence[Mapping[str, Any]],
    active_execution_binding: Mapping[str, Any],
    production_binding_hash: Optional[str] = None,
    require_canonical_authorization: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    candidate = validate_candidate_artifact(candidate_value)
    delta = validate_delta(delta_value)
    if candidate["maturity"] != "DIRECTION_ACCEPTED":
        raise CompletionRejected("COMPLETION_REQUIRES_DIRECTION_ACCEPTED")
    canonical_authorization = None
    if completion_authorization is not None:
        if not production_binding_hash:
            raise CompletionRejected("PRODUCTION_BINDING_REQUIRED_FOR_COMPLETION_AUTHORIZATION")
        canonical_authorization = validate_completion_authorization_fact(
            completion_authorization, candidate,
            production_binding_hash=production_binding_hash,
        )
    elif require_canonical_authorization:
        raise CompletionRejected("CANONICAL_Q2_COMPLETION_AUTHORIZATION_REQUIRED")
    elif completion_authorized is not True:
        raise CompletionRejected("COMPLETION_NOT_AUTHORIZED")
    binding = validate_execution_binding(active_execution_binding, candidate, accepted_decisions)
    if delta["base_candidate_id"] != candidate["candidate_id"] or delta["base_candidate_version"] != candidate["candidate_version"]:
        raise CompletionRejected("COMPLETION_DELTA_BASE_STALE")
    transition = delta.get("maturity_transition")
    expected_authorization = (
        "FORMAL_COMPLETION_RECEIPT" if canonical_authorization is not None else "SHADOW_TEST_ONLY"
    )
    if transition != {
        "from": "DIRECTION_ACCEPTED",
        "to": "FULL_PRODUCT_CANDIDATE",
        "authorization": expected_authorization,
    }:
        raise CompletionRejected("COMPLETION_MATURITY_TRANSITION_INVALID")
    accepted_refs = sorted(item["decision_item_id"] for item in decision_bindings(accepted_decisions))
    dependency_refs = sorted(item["ref_id"] for item in delta.get("decision_dependencies", ()))
    if dependency_refs != accepted_refs:
        raise CompletionRejected("ACCEPTED_DECISION_DEPENDENCIES_NOT_EXACT")
    if _contains_forbidden_generator(delta):
        raise CompletionRejected("M1_DETERMINISTIC_PRODUCT_COMPOSITION_FORBIDDEN")
    all_refs = [*delta.get("authority_refs", ()), *delta.get("trace_refs", ())]
    if any("R4.1" in str(item.get("ref_id", "")).upper() for item in all_refs):
        raise CompletionRejected("R4_1_EXPERIMENTAL_INPUT_FORBIDDEN")
    return candidate, delta, binding
