"""Typed Human ACCEPT payload; no store, active context or execution authority."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any

from .contracts import canonical_hash

MARKER = "ACCEPT\nAIPE_DURABLE_DECISION_V1\n"
GOVERNANCE_MARKER = "GOVERNANCE\nAIPE_DURABLE_DECISION_V1\n"
GOVERNANCE_TYPES = {"RISK_ACCEPTANCE", "VALIDATION_RETRY_AUTHORIZATION"}
VERSION = "AIPE_DURABLE_DECISION_V1"
EVENT_VERSION = "AIPE_DURABLE_DECISION_EVENT_V1"


class DecisionContractRejected(ValueError):
    pass


def require(condition: bool, code: str) -> None:
    if not condition:
        raise DecisionContractRejected(code)


def _object(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "DUPLICATE_JSON_KEY")
        value[key] = item
    return value


def parse_request(raw: str) -> dict | None:
    marker = GOVERNANCE_MARKER if raw.startswith(GOVERNANCE_MARKER) else MARKER
    if not raw.startswith(marker):
        require("AIPE_DURABLE_DECISION_V1" not in raw, "MALFORMED_DURABLE_DECISION_INPUT")
        return None
    try:
        value = json.loads(raw[len(marker):], object_pairs_hook=_object,
                           parse_constant=lambda _: require(False, "NON_FINITE_JSON"))
    except (ValueError, TypeError) as exc:
        raise DecisionContractRejected("MALFORMED_DURABLE_DECISION_INPUT") from exc
    validate_request(value)
    require((value["decision_type"] in GOVERNANCE_TYPES) == (marker == GOVERNANCE_MARKER), "GOVERNANCE_MARKER_REQUIRED")
    return value


def validate_request(value: dict) -> None:
    _validate_schema(VERSION, value)
    if value['decision_type'] in {'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'}:
        from datetime import datetime
        try:expiry=datetime.fromisoformat(value['decision_payload']['governance']['expires_at'])
        except ValueError as exc:raise DecisionContractRejected('GOVERNANCE_EXPIRY_INVALID') from exc
        require(expiry.tzinfo is not None, 'GOVERNANCE_EXPIRY_TIMEZONE_REQUIRED')


def _validate_schema(version: str, value: dict) -> None:
    from aipe_vnext_m1.contracts.validator import ContractValidator
    validator = ContractValidator(Path(__file__).resolve().parents[4] / "contracts/schemas")
    result = validator.validate(version, value)
    require(result.valid, "MALFORMED_DECISION_CONTRACT:" + ";".join(result.findings))


def project_ref(identity: dict) -> dict:
    return {"product_session_id": identity["product_session_id"],
            "workspace_identity": identity["workspace_identity"],
            "candidate_id": identity["candidate"]["candidate_id"]}


def validate_scope(request: dict, project: dict, context: dict) -> None:
    scope = request["scope"]
    require(scope["project_ref"] == project, "CROSS_PROJECT_SCOPE")
    if request["relation"]["operation"] != "NEW":
        # Exact predecessor scope is validated by the explicit graph; it may
        # target an earlier retained artifact or Gate revision.
        return
    if scope["scope_type"] in {"ARTIFACT", "GATE"}:
        require(scope["candidate_ref"] == context["candidate_ref"], "SCOPE_EXACT_TARGET_MISMATCH")
    if scope["scope_type"] == "GATE":
        require(scope["gate_id"] == context["gate_id"] and
                scope["source_gate_revision"] == context["source_gate_revision"], "SCOPE_GATE_MISMATCH")


def materialize(request: dict, envelope: dict, evidence: dict, receipt_ref: str, project: dict) -> dict:
    """Deterministic projection of exact observed input and existing transaction IDs."""
    validate_request(request)
    context = envelope["decision_context"]
    validate_scope(request, project, context)
    require(evidence["outcome"] == ("GOVERNANCE" if request["decision_type"] in GOVERNANCE_TYPES else "ACCEPT"), "DURABLE_DECISION_REQUIRES_HUMAN_AUTHORITY")
    source = {"project_ref": project, "candidate_ref": context["candidate_ref"],
              "gate_id": context["gate_id"], "source_gate_revision": context["source_gate_revision"],
              "context_id": context["context_id"], "packet_hash": context["packet_hash"],
              "production_binding_hash": context["production_binding_hash"],
              "response_id": evidence["response_id"], "commit_id": evidence["commit_id"],
              "response_hash": evidence["response_hash"], "evidence_hash": evidence["evidence_hash"],
              "receipt_ref": receipt_ref}
    relation = request["relation"]
    decision_id = (relation["reaffirms_decision_id"] if relation["operation"] == "REAFFIRM" else
                   "DURABLE::" + canonical_hash({"request": request, "source_human_authority": source}))
    body = {"decision_id": decision_id, "decision_type": request["decision_type"],
            "decision_payload": deepcopy(request["decision_payload"]), "scope": deepcopy(request["scope"])}
    event = {"schema_version": EVENT_VERSION, "authority_type": "DURABLE_PROJECT_DECISION",
             **body, "decision_hash": canonical_hash(body), "relation": deepcopy(relation),
             "source_human_authority": source}
    event["event_hash"] = canonical_hash(event)
    if receipt_ref != 'PENDING':
        _validate_schema(EVENT_VERSION, event)
    return event


def validate_receipt_payload(receipt: dict, path: Path) -> None:
    """Called by the existing receipt validator after response/journal closure."""
    envelope = receipt["envelope"]
    request = parse_request(envelope["observed_user_turn"]["raw_human_input"])
    result = receipt["result"]
    if request is None:
        require("durable_decision" not in result, "UNAUTHORIZED_DURABLE_PAYLOAD")
        return
    context = envelope["decision_context"]
    project = {"product_session_id": context["product_session_id"],
               "workspace_identity": canonical_hash(str(path.parents[2].resolve())),
               "candidate_id": context["candidate_ref"]["candidate_id"]}
    expected = materialize(request, envelope, receipt["canonical_human_evidence"],
                           "human-decisions/receipts/" + path.name, project)
    require(result.get("durable_decision") == expected, "DURABLE_PAYLOAD_SOURCE_MISMATCH")
    if request["decision_type"] in GOVERNANCE_TYPES:
        require(receipt.get("transaction_kind")=="GOVERNANCE_ONLY" and result.get("accepted_decision") is None, "GOVERNANCE_CANNOT_ACCEPT_GATE")
    else:
        require(isinstance(result.get("accepted_decision"), dict), "GATE_ACCEPTED_RESULT_REQUIRED")


def validate_relations(events: list[dict]) -> None:
    """Validate explicit graph only. Does not assemble an Active Decision Context."""
    nodes = {}
    for event in events:
        if event["relation"]["operation"] != "REAFFIRM":
            ident = event["decision_id"]
            require(ident not in nodes, "CONFLICTING_DECISION_IDENTITY")
            nodes[ident] = event
    edges = {}
    for event in nodes.values():
        if event["relation"]["operation"] == "SUPERSEDE":
            predecessor = event["relation"].get("supersedes_decision_id")
            require(bool(predecessor), "MISSING_PREDECESSOR")
            require(predecessor != event["decision_id"], "SELF_SUPERSEDE")
            edges[event["decision_id"]] = predecessor
    for start in edges:
        seen = set()
        node = start
        while node in edges:
            require(node not in seen, "SUPERSESSION_CYCLE")
            seen.add(node)
            node = edges[node]
    successors: dict[str, list[dict]] = {}
    for event in events:
        relation = event["relation"]
        operation = relation["operation"]
        require(operation in {"NEW", "REAFFIRM", "SUPERSEDE"}, "MALFORMED_RELATION")
        if operation == "NEW":
            require(set(relation) == {"operation"}, "MALFORMED_RELATION")
            continue
        key = "reaffirms_decision_id" if operation == "REAFFIRM" else "supersedes_decision_id"
        require(set(relation) == {"operation", key, "predecessor_hash"}, "MALFORMED_RELATION")
        predecessor = nodes.get(relation[key])
        require(predecessor is not None, "PREDECESSOR_NOT_FOUND_OR_UNCLOSED")
        require(predecessor["scope"]["project_ref"] == event["scope"]["project_ref"], "CROSS_PROJECT_PREDECESSOR")
        require(relation["predecessor_hash"] == predecessor["decision_hash"], "PREDECESSOR_HASH_MISMATCH")
        if event["scope"] != predecessor["scope"]:
            require(event["scope"]["scope_type"] == predecessor["scope"]["scope_type"],
                    "UNRESOLVED_SCOPE_OVERLAP")
            raise DecisionContractRejected("INCOMPATIBLE_SCOPE")
        if event['decision_type'] in {'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'} or predecessor['decision_type'] in {'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'}:
            require(event['decision_type']==predecessor['decision_type'], 'GOVERNANCE_PRODUCT_RELATION_FORBIDDEN')
        if operation == "REAFFIRM":
            require(all(event[k] == predecessor[k] for k in
                        ("decision_id", "decision_hash", "decision_type", "decision_payload")),
                    "REAFFIRM_CHANGES_BUSINESS_SEMANTICS")
        else:
            successors.setdefault(relation[key], []).append(event)
    # V1 supports whole exact-scope replacement only; partial splitting is unresolved,
    # never silently treated as globally exclusive or as full replacement.
    for values in successors.values():
        require(len(values) == 1, "CONFLICTING_SUCCESSOR")


def inspect_writer_history(runtime: Any) -> tuple[dict, list[dict]]:
    from aipe_vnext_m2.inspection import inspect_runtime_authority
    inspection = inspect_runtime_authority(workspace_root=runtime.workspace,
        candidate_id=runtime.candidate_id, production_binding=runtime.production_binding).to_dict()
    require(inspection["authority_data_integrity"] == "COMPLETE" and
            inspection["transaction_completeness"] == "COMPLETE",
            "AUTHORITY_INSPECTION_NOT_COMPLETE:" + json.dumps(inspection["diagnostics"], sort_keys=True))
    sources = {s["ref"]: s for s in inspection["sources"]}
    events = []
    for transaction in inspection["transactions"]:
        require(transaction["status"] == "COMPLETE", "PREDECESSOR_UNCLOSED")
        data = Path(transaction["ref"]).read_bytes()
        require(hashlib.sha256(data).hexdigest() == sources[transaction["ref"]]["sha256"],
                "INPUT_CHANGED_AFTER_INSPECTION")
        event = json.loads(data)["result"].get("durable_decision")
        if event is not None:
            events.append(event)
    validate_relations(events)
    return project_ref(inspection["identity"]), events


def preflight_request(runtime: Any, request: dict, envelope: dict) -> dict:
    project, history = inspect_writer_history(runtime)
    # A new transaction identity cannot collide with an existing observed turn.
    # Actual evidence IDs are added only by the existing Human transaction owner.
    evidence = {"outcome": "GOVERNANCE" if request["decision_type"] in GOVERNANCE_TYPES else "ACCEPT", "response_id": "PENDING::" + canonical_hash(envelope),
                "commit_id": "PENDING", "response_hash": "PENDING", "evidence_hash": "PENDING"}
    proposed = materialize(request, envelope, evidence, "PENDING", project)
    validate_relations(history + [proposed])
    if request["relation"]["operation"] == "REAFFIRM":
        ident = request["relation"]["reaffirms_decision_id"]
        require(not any(e["relation"].get("supersedes_decision_id") == ident for e in history),
                "REAFFIRM_SUPERSEDED_DECISION")
    return project


def assess_successor(origin_runtime, target_runtime, definition, proposal):
    """Explicit additive owner entry; original V1 graph and default reader unchanged."""
    from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
    from aipe_vnext_m2.production.successor import read, validate_definition
    validate_definition(definition)
    require(set(proposal) == {'origin_decision_ref', 'scope', 'delta_ref', 'dependency_ref',
        'superseded_by'}, 'RESOLVER_ACCEPTANCE_FORBIDDEN')
    origin, target = _successor_owner_view(origin_runtime), _successor_owner_view(target_runtime)
    require(project_ref(origin['identity']) == definition['origin_project_ref'] and
        project_ref(target['identity']) == definition['target_project_ref'], 'NATIVE_PROJECT_MISMATCH')
    require(origin['identity']['candidate'] == definition['base_candidate_ref'] and
        target['identity']['candidate'] == definition['target_candidate_ref'], 'NATIVE_CANDIDATE_DRIFT')
    old_rows = {r['decision_id']: r for r in origin['active_decisions'] if r['status'] == 'ACTIVE'}
    new_rows = {r['decision_id']: r for r in target['active_decisions'] if r['status'] == 'ACTIVE'}
    old = old_rows.get(proposal['origin_decision_ref']['decision_id'])
    require(old and old['decision_hash'] == proposal['origin_decision_ref']['decision_hash'] and
        old['event_hash'] == read(proposal['origin_decision_ref']['receipt_ref'])['result']['durable_decision']['event_hash'],
        'ORIGIN_DECISION_NOT_CURRENT_OR_RECEIPT_MISMATCH')
    require(old['decision_type'] not in GOVERNANCE_TYPES, 'GOVERNANCE_CANNOT_INHERIT')
    intent = new_rows.get(definition['intent_decision_id'])
    require(intent is not None, 'CURRENT_HUMAN_SUCCESSOR_INTENT_REQUIRED')
    expected = {'operation': 'SUCCESSOR_INTENT', 'base_release_ref': definition['base_release']['identity'],
        'origin_project_ref': definition['origin_project_ref'], 'target_project_ref': definition['target_project_ref'],
        'base_candidate_ref': definition['base_candidate_ref'], 'target_candidate_ref': definition['target_candidate_ref'],
        'iteration_id': definition['iteration_id'], 'target_scopes': definition['target_scopes']}
    lineage = []
    for row in new_rows.values():
        try: claim = json.loads(row['decision_payload']['statement'])
        except (TypeError, ValueError): continue
        if isinstance(claim, dict) and claim.get('operation') == 'SUCCESSOR_INTENT' and claim.get('iteration_id') == definition['iteration_id']:
            lineage.append((row['decision_id'], claim))
    require(len(lineage) == 1 and lineage[0][0] == definition['intent_decision_id'], 'AMBIGUOUS_SUCCESSOR_LINEAGE')
    require(lineage[0][1] == expected, 'KNOWN_LINEAGE_INTENT_MISMATCH')
    require(proposal['scope'] in definition['target_scopes'], 'TARGET_SCOPE_MISMATCH')
    try: meaning = json.loads(old['decision_payload']['statement'])
    except (TypeError, ValueError): meaning = {}
    nodes = meaning.get('nodes', {}) if isinstance(meaning, dict) else {}
    node = nodes.get(proposal['scope'])
    status = 'SOURCE_SCOPE_VALID' if isinstance(node, dict) and isinstance(node.get('dependencies'), list) and bool(node['dependencies']) else 'UNKNOWN'
    if len(nodes) > 1 and meaning.get('decomposition') != 'EXPLICIT_SEPARABLE_CLAUSES': status = 'UNKNOWN'
    result = {'owner': 'Decision', 'disposition': status, 'source_event_hash': old['event_hash'],
        'scope': proposal['scope'], 'semantic_node_hash': canonical_hash(node),
        'semantic_dependencies': node.get('dependencies') if isinstance(node, dict) else None,
        'intent_event_hash': intent['event_hash'], 'owner_source_identity': canonical_hash({
            'origin_project': project_ref(origin['identity']), 'target_project': project_ref(target['identity']),
            'origin_candidate': origin['identity']['candidate'], 'target_candidate': target['identity']['candidate'],
            'origin_events': {k:r['event_hash'] for k,r in old_rows.items()},
            'target_events': {k:r['event_hash'] for k,r in new_rows.items()}})}
    if proposal['superseded_by'] is not None:
        replacement = new_rows.get(proposal['superseded_by']['decision_id'])
        require(replacement and replacement['decision_hash'] == proposal['superseded_by']['decision_hash'] and
            replacement['decision_type'] not in GOVERNANCE_TYPES, 'TARGET_HUMAN_REPLACEMENT_REQUIRED')
        require(read(proposal['superseded_by']['receipt_ref'])['result']['durable_decision']['event_hash'] ==
            replacement['event_hash'], 'TARGET_REPLACEMENT_RECEIPT_MISMATCH')
        reversal = {'operation': 'TARGET_SUPERSEDE', 'origin_decision_ref': proposal['origin_decision_ref'],
            'iteration_id': definition['iteration_id'], 'target_scope': proposal['scope'],
            'target_candidate_ref': definition['target_candidate_ref']}
        require(json.loads(replacement['decision_payload']['statement']) == reversal, 'EXPLICIT_HUMAN_REVERSAL_REQUIRED')
        require(status != 'UNKNOWN', 'UNSAFE_PARTIAL_SUPERSESSION')
        result['disposition'] = 'SUPERSEDED'; result['superseded_by'] = proposal['superseded_by']
    require(_successor_owner_view(origin_runtime) == origin and _successor_owner_view(target_runtime) == target, 'DECISION_OWNER_CHANGED_DURING_READ')
    return result


def _successor_owner_view(runtime):
    from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
    value = read_active_decisions(workspace_root=runtime.workspace, candidate_id=runtime.candidate_id,
        production_binding=runtime.production_binding, runtime=runtime).to_dict()
    require(value['status'] == 'COMPLETE', 'SUCCESSOR_OWNER_VIEW_INCOMPLETE')
    return value
