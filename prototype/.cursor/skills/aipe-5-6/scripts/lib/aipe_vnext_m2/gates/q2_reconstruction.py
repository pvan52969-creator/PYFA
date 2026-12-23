"""Q2-only capability recovery. No Human authority or effect-store writes."""
import json

from aipe_vnext_m2.completion import contracts
from aipe_vnext_m2.gates.transaction_completeness import validated_formal_boundaries
from aipe_vnext_m2.inspection import inspect_runtime_authority
from aipe_vnext_m2.production.q2_effect import owner_for_runtime, operation_identity
from aipe_vnext_m2.production.progression import WorkingContext


def _require(condition, code):
    if not condition:
        raise ValueError(code)


def _inputs(runtime):
    inspection = inspect_runtime_authority(workspace_root=runtime.workspace,
        candidate_id=runtime.candidate_id, production_binding=runtime.production_binding,
        runtime=runtime).to_dict()
    _require(inspection["authority_data_integrity"] == "COMPLETE"
             and inspection["transaction_completeness"] == "COMPLETE",
             "Q2_AUTHORITY_INCOMPLETE")
    runtime.human_decision_port.require_no_pending_submission()
    owner = owner_for_runtime(runtime)
    matches = []
    for path, boundary in validated_formal_boundaries(runtime):
        if boundary["context"]["gate_id"] == "HG-Q2" and boundary["outcome"] == "ACCEPT":
            receipt = json.loads(path.read_text())
            identity = operation_identity(owner.scope, receipt, boundary)
            if all(inspection["q2_recovery_boundary"].get("identity", {}).get(k) == v for k, v in identity.items()):
                matches.append((receipt, identity))
    _require(len(matches) == 1, "Q2_AUTHORITY_MISSING_OR_AMBIGUOUS")
    receipt, identity = matches[0]
    candidate = runtime.repository.read(runtime.candidate_id)
    _require(contracts.candidate_ref(candidate) == identity["candidate_ref"], "Q2_CANDIDATE_CHANGED")
    context = WorkingContext(runtime).decision_context().to_dict()
    _require(context["status"] == "COMPLETE" and not context["unresolved_decisions"],
             "Q2_DECISION_CONTEXT_UNRESOLVED")
    observation = owner.observe(identity)
    inspected = dict(inspection["q2_recovery_boundary"])
    inspected.pop("authority_validation", None)
    _require(observation == inspected, "Q2_EFFECT_OBSERVATION_CHANGED")
    return inspection, receipt, candidate, context, observation


def _terminal(observation):
    state = observation["effect_state"]
    if state not in {"COMPLETED_SUCCESS", "COMPLETED_FAILURE"}:
        return
    from aipe_vnext_m2.production.host_contract import (
        dispatch_host_response, HOST_CONTRACT_VERSION, HostOutputContractError)
    _require(observation.get("compatibility_status") == "COMPATIBLE", "Q2_TERMINAL_PARSER_INCOMPATIBLE")
    result = observation["outcome"]["result"]
    digest = result["request_hash"]
    _require(isinstance(digest, str) and len(digest) == 64 and set(digest) <= set("0123456789abcdef"),
             "Q2_TERMINAL_REQUEST_HASH_INVALID")
    success = state == "COMPLETED_SUCCESS"
    _require(result["classification"] == ("RETURNED_RESPONSE_CONTRACT_ACCEPTED" if success else
             "RETURNED_RESPONSE_CONTRACT_REJECTED"), "Q2_TERMINAL_CLASSIFICATION_INVALID")
    try:
        parsed = dispatch_host_response(result["response"], expected_contract_version=HOST_CONTRACT_VERSION,
                                        stage="PRODUCT_COMPLETION")
    except HostOutputContractError:
        _require(not success and bool(result.get("diagnostic")), "Q2_TERMINAL_RESULT_INVALID")
    else:
        from aipe_vnext_m2.gates.contracts import canonical_hash
        _require(success and canonical_hash(parsed) == result["normalized_hash"], "Q2_TERMINAL_RESULT_INVALID")


def reconstruct(runtime):
    """No caller-supplied safety flags, observations, contexts or issuer handles.

    Reads are optimistic snapshots, not reservations. The existing atomic effect
    claim remains mandatory at invocation, including when another process wins
    the race after this method's last read.
    """
    fact = None
    try:
        first = _inputs(runtime)
        inspection, receipt, candidate, context, observation = first
        state = observation["effect_state"]
        _require(observation["integrity"] == "VERIFIED_LOCAL_OWNER_STORE", "Q2_EFFECT_UNVERIFIED:" + state)
        _terminal(observation)
        _require(_inputs(runtime) == first, "Q2_RECOVERY_INPUT_CHANGED")
        result = {"effect_state": state, "operation_id": observation["operation_id"],
                  "decision_context_identity": context["source_view_identity"],
                  "host_invoked": False, "human_authority_issued": False}
        if state == "COMPLETED_SUCCESS":
            return dict(result, status="HOST_EFFECT_ALREADY_COMPLETED", next_action="RESULT_CONSUMPTION_REQUIRED")
        if state == "COMPLETED_FAILURE":
            return dict(result, status="HOST_EFFECT_COMPLETED_FAILURE", next_action="BLOCKED")
        _require(state == "NOT_STARTED", "Q2_EFFECT_BLOCKED:" + state)
        if runtime._completion_authorization is not None:
            runtime.require_completion_authorization()
            return dict(result, status="CONTINUABLE", next_action="USE_EXISTING_CAPABILITY")
        fact = contracts._issue_completion_authorization_fact(candidate,
            human_evidence=receipt["canonical_human_evidence"],
            accepted_decision=receipt["result"]["accepted_decision"],
            production_binding_hash=runtime.production_binding.binding_hash, runtime=runtime)
        contracts.validate_completion_authorization_fact(fact, candidate,
            production_binding_hash=runtime.production_binding.binding_hash)
        _require(_inputs(runtime) == first, "Q2_RECOVERY_INPUT_CHANGED")
        runtime._completion_authorization = fact
        runtime._q2_reconstruction_manifest = inspection["input_manifest_hash"]
        return dict(result, status="CONTINUABLE", next_action="Q2_COMPLETION_THROUGH_EFFECT_OWNER")
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        if fact is not None:
            contracts._ISSUED_COMPLETION_AUTHORIZATIONS.pop(id(fact), None)
            contracts._COMPLETION_RUNTIME_READERS.pop(id(fact), None)
        return {"status": "BLOCKED", "next_action": "BLOCKED", "diagnostic": str(exc),
                "host_invoked": False, "human_authority_issued": False}
