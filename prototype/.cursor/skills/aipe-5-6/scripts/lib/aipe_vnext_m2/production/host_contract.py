"""Versioned request/response boundary for production QUICK synthesis."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import inspect
import json
from typing import Any, Callable, Dict, Mapping, Optional


HOST_CONTRACT_VERSION = "AIPE_M2_HOST_PRODUCT_DELTA_V1"
# Compatibility name; the version string is owned only by HOST_CONTRACT_VERSION.
HOST_OUTPUT_CONTRACT = HOST_CONTRACT_VERSION
HOST_REQUEST_SCHEMA = "AIPE_M2_HOST_PRODUCT_DELTA_REQUEST_V1"
CANONICAL_DELTA_CONTRACT = "AIPE_PRODUCT_CANDIDATE_DELTA_V1"
_OPERATIONS = ("additions", "modifications", "removals")
_DEPENDENCIES = ("assumption_dependencies", "capability_dependencies")
_ALLOWED_PROPOSAL_FIELDS = {
    "rationale_summary", "trace_refs", "scope", *_OPERATIONS, *_DEPENDENCIES,
    "affected_entities", "reconciliation", "human_projection", "claim_provenance",
}
_ALLOWED_RESPONSE_FIELDS = {"contract_version", "proposal"}


class HostOutputContractError(ValueError):
    """A stable, diagnostic failure at the non-authoritative Host boundary."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}:{detail}")


def _hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def production_host_output_contract() -> Dict[str, Any]:
    """Return the exact response contract embedded in every production request."""
    return {
        "contract_version": HOST_CONTRACT_VERSION,
        "authority_class": "NON_AUTHORITATIVE_AGENT_OUTPUT",
        "response_envelope": {
            "required": ["contract_version", "proposal"],
            "contract_version": HOST_CONTRACT_VERSION,
            "additional_properties": False,
        },
        "instructions": [
            "Return one JSON object only; do not wrap it in prose or markdown.",
            f"Set contract_version exactly to {HOST_CONTRACT_VERSION}.",
            "Put the non-authoritative Product delta under proposal.",
            "Every Product change must use the canonical-compatible operation shapes below.",
            "Do not emit natural-language strings in additions, modifications, or removals.",
            "Do not invent collection names or entity identities.",
            "Prototype revision classification may reuse assess_support with review_kind=PRODUCT_MEANING_DELTA. Normalize the complete raw input relative to the request's canonical Q3 accepted_definition. Return exact request_hash/raw_revision_input, effects and unresolved. Effects carry dimension/target/baseline_refs/before/after/reason, never material or required_gate. Runtime derives materiality, protects confirmed deltas and blocks uncertain meaning. No Product authority is issued by this assessment.",
            "The existing assess_support Host also receives review_kind=STAGE_COMPLETENESS after commit for Q2/Q3. Return request_hash, material_conflicts, and dimensions keyed by every required_dimensions entry; each needs status PASS with exact JSON Pointer definition_refs resolving nonempty committed Candidate content and reason, or NOT_APPLICABLE with specific business_basis. Missing models and placeholders cannot pass.",
        ],
        "claim_provenance_extension": {
            "extension": "AIPE_M2_CLAIM_PROVENANCE_V1",
            "optional_wire_field": "claim_provenance",
            "material_changes_require_complete_basis": True,
            "basis_types": ["SOURCE_GROUNDED", "AGENT_INFERENCE", "WORKING_ASSUMPTION", "HUMAN_ACCEPTED_DECISION"],
            "required_claim_fields": ["claim_id", "operation_target", "claim_selector", "claim_hash", "operation_hash", "basis_type", "basis_refs", "rationale"],
            "selector": "['*'] for complete operation or disjoint exhaustive payload field names",
            "hash_binding": "SHA256 canonical JSON {operation,before}; selected claim also binds before; before=null for additions",
            "source_reference": "SOURCE_LOCATOR + ref_id + document_sha256 + unit_sha256 from product_context",
            "support_assessment_ref": "RUNTIME_ONLY; Producer must not supply",
            "support_stage": "Host adapter assess_support(request), separate non-authoritative pre-commit execution",
            "narrative_policy": "All rationale/scope/human_projection/reconciliation requires separate narrative materiality and claim trace assessment even with no entity delta. For factual novelty use operation_target=narrative_context and hash {operation:{collection:narrative,entity:metadata},before:null}; metadata includes those four fields when present. A faithful projection can reference existing assessed claims. Presentation-only prose needs no Authority Basis.",
            "consumer_policy": "Loaded tree, policy and runtime repository binding must match; no legacy reader fallback",
        },
        "proposal_required": ["rationale_summary", "trace_refs"],
        "operation_shapes": {
            "addition": {"required": ["collection", "entity"]},
            "modification": {"required": ["collection", "entity_id", "changes"]},
            "removal": {"required": ["collection", "entity_id"]},
        },
        "dependency_shape": {"required": ["ref_id", "ref_type"]},
        "proposal_allowed_fields": sorted(_ALLOWED_PROPOSAL_FIELDS),
        "canonical_target": CANONICAL_DELTA_CONTRACT,
        "ambiguity_policy": "FAIL_CLOSED",
        "unknown_material_field_policy": "REJECT",
    }


def build_host_request(
    *, goal: Mapping[str, Any], candidate: Mapping[str, Any], stage: str
) -> Dict[str, Any]:
    """Build the first-class request passed to the actual synthesis Host adapter."""
    value = {
        "schema_version": HOST_REQUEST_SCHEMA,
        "stage": stage,
        "goal": deepcopy(dict(goal)),
        "candidate": deepcopy(dict(candidate)),
        "expected_response_contract_version": HOST_CONTRACT_VERSION,
        "response_contract": production_host_output_contract(),
    }
    from .support import freeze_product_context
    value["goal"]["product_context"] = freeze_product_context(goal, candidate)
    value["request_hash"] = _hash(value)
    return value


def _require_list(proposal: Mapping[str, Any], field: str) -> list[Any]:
    value = proposal.get(field, [])
    if not isinstance(value, list):
        raise HostOutputContractError("INVALID_HOST_DELTA", f"{field} must be a list")
    return value


def _validate_operations(proposal: Mapping[str, Any]) -> tuple[Dict[str, list], list[Dict[str, Any]]]:
    canonical: Dict[str, list] = {}
    traceability: list[Dict[str, Any]] = []
    required_by_operation = {
        "additions": ("collection", "entity"),
        "modifications": ("collection", "entity_id", "changes"),
        "removals": ("collection", "entity_id"),
    }
    for operation in _OPERATIONS:
        entries = _require_list(proposal, operation)
        normalized = []
        for index, entry in enumerate(entries):
            path = f"{operation}[{index}]"
            if isinstance(entry, str):
                missing = ",".join(required_by_operation[operation])
                raise HostOutputContractError(
                    "AMBIGUOUS_HOST_DELTA",
                    f"{path} is natural language and lacks canonical identity fields:{missing}",
                )
            if not isinstance(entry, Mapping):
                raise HostOutputContractError("INVALID_HOST_DELTA", f"{path} must be an object")
            missing = [name for name in required_by_operation[operation] if name not in entry]
            if missing:
                raise HostOutputContractError(
                    "INVALID_HOST_DELTA", f"{path} missing fields:{','.join(missing)}"
                )
            expected = set(required_by_operation[operation])
            unknown = sorted(set(entry) - expected)
            if unknown:
                raise HostOutputContractError(
                    "INVALID_HOST_DELTA",
                    f"{path} has unknown material fields:{','.join(unknown)}",
                )
            item = deepcopy(dict(entry))
            normalized.append(item)
            traceability.append({
                "raw_entry_path": path,
                "raw_entry_hash": _hash(entry),
                "normalized_entry_identity": (
                    item.get("entity_id") or next(iter(item.get("entity", {}).values()), None)
                ),
                "normalization_rule": "EXACT_CANONICAL_OPERATION_PASSTHROUGH",
                "disposition": "CANONICALLY_NORMALIZED",
            })
        canonical[operation] = normalized
    return canonical, traceability


def normalize_host_delta_v1(value: Any, *, stage: str) -> Dict[str, Any]:
    """V1 parser/normalizer reached only after production version dispatch."""
    if not isinstance(value, Mapping):
        raise HostOutputContractError("INVALID_HOST_DELTA", "proposal must be an object")
    proposal = deepcopy(dict(value))
    rationale = proposal.get("rationale_summary")
    trace_refs = proposal.get("trace_refs")
    if not isinstance(rationale, str) or not rationale.strip():
        raise HostOutputContractError("INVALID_HOST_DELTA", "rationale_summary is required")
    if not isinstance(trace_refs, list) or not trace_refs or not all(
        isinstance(item, Mapping) for item in trace_refs
    ):
        raise HostOutputContractError(
            "INVALID_HOST_DELTA", "trace_refs must be a non-empty object list"
        )
    if proposal.get("authority_facts"):
        raise HostOutputContractError("INVALID_HOST_DELTA", "authority_facts are forbidden")
    scope = proposal.get("scope", {})
    if not isinstance(scope, Mapping):
        raise HostOutputContractError("INVALID_HOST_DELTA", "scope must be an object")
    canonical, traceability = _validate_operations(proposal)
    for field in _DEPENDENCIES:
        entries = _require_list(proposal, field)
        for index, entry in enumerate(entries):
            if not isinstance(entry, Mapping) or not isinstance(entry.get("ref_id"), str) \
                    or not isinstance(entry.get("ref_type"), str):
                raise HostOutputContractError(
                    "AMBIGUOUS_HOST_DELTA",
                    f"{field}[{index}] lacks canonical ref_id/ref_type identity",
                )
        canonical[field] = deepcopy(entries)
    unknown = sorted(set(proposal) - _ALLOWED_PROPOSAL_FIELDS)
    if unknown:
        raise HostOutputContractError(
            "INVALID_HOST_DELTA", f"unknown material fields:{','.join(unknown)}"
        )
    affected = _require_list(proposal, "affected_entities")
    if not all(isinstance(item, str) and item.strip() for item in affected):
        raise HostOutputContractError(
            "INVALID_HOST_DELTA", "affected_entities must contain strings"
        )
    canonical["affected_entities"] = deepcopy(affected)
    canonical["scope"] = deepcopy(dict(scope))
    if "claim_provenance" in proposal:
        from aipe_vnext_m2.product.provenance import validate_claim_provenance
        try:
            canonical["claim_provenance"] = validate_claim_provenance(proposal["claim_provenance"], producer=True)
        except ValueError as exc:
            raise HostOutputContractError("INVALID_HOST_DELTA", str(exc)) from exc
    result = {
        "contract_version": HOST_CONTRACT_VERSION,
        "canonical_target": CANONICAL_DELTA_CONTRACT,
        "stage": stage,
        "authority_class": "NON_AUTHORITATIVE_AGENT_OUTPUT",
        "canonical_delta_fields": canonical,
        "traceability": traceability,
        "normalization_policy": "DETERMINISTIC_EXACT_PASSTHROUGH_ONLY",
        "loss_assessment": "NO_MATERIAL_FIELD_DROPPED",
        "raw_proposal_hash": _hash(proposal),
    }
    result["normalization_hash"] = _hash(result)
    return result


def dispatch_host_response(
    value: Any,
    *,
    expected_contract_version: str,
    stage: str,
    dispatcher: Optional[Mapping[str, Callable[..., Dict[str, Any]]]] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate the envelope and dispatch only a coherent, supported version."""
    if not isinstance(value, Mapping):
        raise HostOutputContractError("INVALID_HOST_CONTRACT_ENVELOPE", "response must be an object")
    response = deepcopy(dict(value))
    if "contract_version" not in response:
        raise HostOutputContractError(
            "MISSING_HOST_CONTRACT_VERSION", "contract_version is required"
        )
    actual = response.get("contract_version")
    if not isinstance(actual, str) or not actual.strip():
        raise HostOutputContractError(
            "INVALID_HOST_CONTRACT_ENVELOPE", "contract_version must be a non-empty string"
        )
    handlers = dict(dispatcher) if dispatcher is not None else {
        HOST_CONTRACT_VERSION: normalize_host_delta_v1,
    }
    if actual not in handlers:
        raise HostOutputContractError(
            "UNSUPPORTED_HOST_CONTRACT_VERSION",
            f"request/response mismatch expected={expected_contract_version},actual={actual}",
        )
    if actual != expected_contract_version:
        raise HostOutputContractError(
            "HOST_CONTRACT_VERSION_MISMATCH",
            f"expected={expected_contract_version},actual={actual}",
        )
    unknown = sorted(set(response) - _ALLOWED_RESPONSE_FIELDS)
    if unknown:
        raise HostOutputContractError(
            "INVALID_HOST_CONTRACT_ENVELOPE",
            f"unknown envelope fields:{','.join(unknown)}",
        )
    proposal = response.get("proposal")
    if not isinstance(proposal, Mapping):
        raise HostOutputContractError(
            "INVALID_HOST_CONTRACT_ENVELOPE", "proposal must be an object"
        )
    normalized = handlers[actual](proposal, stage=stage)
    return deepcopy(dict(proposal)), normalized


class ProductionHostEdge:
    """The sole production-reachable request/response Host interchange edge."""

    def __init__(
        self,
        *,
        request_builder: Callable[..., Dict[str, Any]] = build_host_request,
        response_dispatcher: Optional[Callable[..., tuple[dict[str, Any], dict[str, Any]]]] = dispatch_host_response,
        response_version_required: bool = True,
    ) -> None:
        self.request_builder = request_builder
        self.response_dispatcher = response_dispatcher
        self.response_version_required = response_version_required

    @staticmethod
    def _requires_one_request_argument(host: Any) -> bool:
        if not callable(host):
            return False
        try:
            signature = inspect.signature(host)
        except (TypeError, ValueError):
            return False
        positional = [
            parameter for parameter in signature.parameters.values()
            if parameter.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            ) and parameter.default is inspect.Parameter.empty
        ]
        return len(positional) == 1

    def invoke(
        self,
        host: Any,
        *,
        goal: Mapping[str, Any],
        candidate: Mapping[str, Any],
        stage: str,
        q2_effect=None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        if not self._requires_one_request_argument(host):
            raise HostOutputContractError(
                "LEGACY_UNVERSIONED_PRODUCTION_HOST_UNSUPPORTED",
                "production synthesis_host must accept one versioned request object",
            )
        if not self.response_version_required:
            raise HostOutputContractError(
                "HOST_CONTRACT_VERSION_ENFORCEMENT_UNAVAILABLE",
                "production response version requirement is disabled",
            )
        if self.response_dispatcher is None:
            raise HostOutputContractError(
                "HOST_CONTRACT_VERSION_DISPATCH_UNAVAILABLE", "dispatcher is not bound"
            )
        if q2_effect is not None and self.response_dispatcher is not dispatch_host_response:
            raise HostOutputContractError(
                "Q2_EFFECT_PARSER_UNBOUND", "Q2 effect compatibility requires the canonical dispatcher"
            )
        request = self.request_builder(goal=goal, candidate=candidate, stage=stage)
        if (
            request.get("expected_response_contract_version") != HOST_CONTRACT_VERSION
            or request.get("response_contract", {}).get("contract_version") != HOST_CONTRACT_VERSION
            or request.get("response_contract", {}).get("response_envelope", {}).get("required")
            != ["contract_version", "proposal"]
        ):
            raise HostOutputContractError(
                "HOST_REQUEST_CONTRACT_EDGE_MISSING", "versioned response contract was not transmitted"
            )
        def dispatch(response):
            return self.response_dispatcher(
                response, expected_contract_version=request["expected_response_contract_version"], stage=stage)
        if q2_effect is None:
            response = host(deepcopy(request))
            proposal, normalized = dispatch(response)
        else:
            if stage != "PRODUCT_COMPLETION":
                raise HostOutputContractError("Q2_EFFECT_STAGE_INVALID", "Q2 completion only")
            owner, identity = q2_effect
            proposal, normalized = owner.invoke(identity, host, deepcopy(request), dispatch)
        return proposal, normalized, request


PRODUCTION_HOST_EDGE = ProductionHostEdge()
