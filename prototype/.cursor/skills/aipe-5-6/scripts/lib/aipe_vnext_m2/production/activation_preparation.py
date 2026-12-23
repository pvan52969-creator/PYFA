"""Adapter/Port-owned durable input window and bounded exact publication."""
from copy import deepcopy
import json
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected, _save
from .q3_presentation import Q3PresentationOwner, runtime_identity

SCHEMA = "AIPE_Q3_ACTIVATION_PREPARATION_V1"


def _read(path):
    return json.loads(path.read_text()) if path.exists() else None


def _validate(prepared, binding):
    context = prepared["context"]
    boundary = context["platform_boundary"]
    if (prepared["schema_version"] != SCHEMA
            or prepared["prepared_hash"] != canonical_hash({k:v for k,v in prepared.items() if k != "prepared_hash"})
            or prepared["context_hash"] != canonical_hash(context)
            or context["context_id"] != canonical_hash({k:v for k,v in context.items() if k != "context_id"})
            or boundary["q3_presentation"] != binding
            or context["packet_hash"] != binding["packet_hash"]
            or context["candidate_ref"] != binding["candidate_ref"]
            or context["source_gate_revision"] != binding["gate_revision"]
            or context["gate_id"] != "HG-Q3"
            or context["suspended_execution_id"] != binding["execution_id"]
            or context["production_binding_hash"] != binding["production_binding_hash"]
            or context["product_session_id"] != binding["product_session_id"]
            or boundary["thread_id"] != binding["task_id"]
            or boundary["platform_origin"] != "CODEX"
            or any(type(boundary[k]) is not int or boundary[k] < 0 for k in ("prefix_bytes", "last_ordinal", "record_count"))
            or len(boundary["prefix_sha256"]) != 64):
        raise HumanDecisionRejected("PREPARED_CONTEXT_BINDING_OR_HASH_MISMATCH")
    return context


def _targets(workspace, prepared):
    c = prepared["context"]
    return [(Path(workspace) / "human-decisions/active.json", c, prepared["previous_active"]),
            (Path(workspace) / "human-decisions/contexts" / (c["context_id"] + ".json"), c, None),
            (Path(prepared["correlation_ref"]), prepared["correlation"], prepared["previous_correlation"])]


def _check_competing(owner, binding):
    for path in owner.root.glob("*.json"):
        record = _read(path)
        other = record.get("identity", {})
        if (path != owner._path(binding) and record.get("activation", {}).get("state") == "PREPARED"
                and all(other.get(k) == binding[k] for k in ("task_id", "product_session_id", "gate_revision"))):
            raise HumanDecisionRejected("COMPETING_PREPARED_CONTEXTS")


def activate_prepared(adapter, *, continuation_only=False):
    try:
        return _activate_prepared(adapter, continuation_only=continuation_only)
    except (KeyError, TypeError) as exc:
        raise HumanDecisionRejected("ACTIVATION_PREPARATION_MALFORMED") from exc


def _activate_prepared(adapter, *, continuation_only=False):
    # Called under the Task lock. The workspace owner lock prevents competing Tasks.
    owner = Q3PresentationOwner(adapter.runtime.workspace)
    with owner._lock():
        binding = runtime_identity(adapter.runtime, adapter.thread_id)
        _check_competing(owner, binding)
        view = owner.observe(binding)
        if view["state"] != "COMPLETED":
            raise HumanDecisionRejected("Q3_PRESENTATION_REQUIRED:" + view["state"])
        path = owner._path(binding)
        record = _read(path)
        activation = record.get("activation", {"state": "NOT_STARTED"})
        if activation["state"] == "STARTED":
            raise HumanDecisionRejected("LEGACY_STARTED_WITHOUT_PREPARED_CONTEXT_BLOCKED")
        if activation["state"] == "NOT_STARTED":
            if continuation_only:
                raise HumanDecisionRejected("PREPARED_ACTIVATION_REQUIRED")
            raw, records = adapter._read()
            from .codex_decision import _sha
            boundary = {"platform_origin": "CODEX", "thread_id": adapter.thread_id,
                        "transcript_path": str(adapter.path), "prefix_bytes": len(raw),
                        "prefix_sha256": _sha(raw), "last_ordinal": records[-1]["ordinal"],
                        "record_count": len(records), "test_observation": adapter.test,
                        "q3_presentation": binding}
            context = adapter.port._prepare_context("HG-Q3", boundary)
            correlation_ref = adapter.correlation_root / "active.json"
            previous = _read(adapter.port.root / "active.json")
            old_correlation = _read(correlation_ref)
            if previous is not None:
                if (previous.get("product_session_id") != context["product_session_id"]
                        or previous.get("context_id") != canonical_hash({k:v for k,v in previous.items() if k != "context_id"})
                        or (previous.get("gate_id") == "HG-Q3" and previous.get("source_gate_revision", 0) >= context["source_gate_revision"])):
                    raise HumanDecisionRejected("ACTIVE_CONTEXT_CONFLICT")
                if old_correlation != adapter._correlation(previous):
                    raise HumanDecisionRejected("CORRELATION_CONTEXT_CONFLICT")
            elif old_correlation is not None:
                raise HumanDecisionRejected("CORRELATION_WITHOUT_CONTEXT")
            prepared = {"schema_version": SCHEMA, "context": context, "context_hash": canonical_hash(context),
                        "correlation_ref": str(correlation_ref), "correlation": adapter._correlation(context),
                        "previous_active": previous, "previous_correlation": old_correlation}
            prepared["prepared_hash"] = canonical_hash(prepared)
            record["activation"] = {"state": "PREPARED", "prepared": prepared}
            owner._write(path, record)  # The only point that creates an input window.
            activation = record["activation"]
        prepared = activation.get("prepared")
        if prepared is None:
            raise HumanDecisionRejected("ACTIVATION_PREPARATION_MISSING")
        context = _validate(prepared, binding)
        if (prepared["correlation_ref"] != str(adapter.correlation_root / "active.json")
                or prepared["correlation"] != adapter._correlation(context)
                or context["platform_boundary"]["transcript_path"] != str(adapter.path)
                or context["platform_boundary"]["test_observation"] != adapter.test
                or any(context.get(k) != v for k,v in adapter.port._binding("HG-Q3").items())):
            raise HumanDecisionRejected("PREPARED_SOURCE_MISMATCH")
        targets = _targets(adapter.runtime.workspace, prepared)
        observed = [_read(target) for target, _, _ in targets]
        # Check every destination before performing any repair. Never choose latest.
        for existing, (_, expected, previous) in zip(observed, targets):
            if existing != expected and existing is not None and existing != previous:
                raise HumanDecisionRejected("ACTIVATION_PUBLICATION_CONFLICT")
        matches = [actual == item[1] for actual, item in zip(observed, targets)]
        if (matches[1] and not matches[0]) or (matches[2] and not all(matches[:2])):
            raise HumanDecisionRejected("ACTIVATION_PUBLICATION_ORDER_CONFLICT")
        if activation["state"] == "COMPLETED":
            adapter._require_q3_lineage(context)
            if observed != [x[1] for x in targets]:
                raise HumanDecisionRejected("Q3_PRESENTATION_LINEAGE_INVALID")
        else:
            for existing, (target, expected, _) in zip(observed, targets):
                if existing != expected:
                    _save(target, expected)
            record["activation"] = {"state": "COMPLETED", "prepared": prepared,
                                    "context_id": context["context_id"], "correlation_ref": prepared["correlation_ref"]}
            owner._write(path, record)
        adapter.port._adapter = adapter
        adapter.runtime._codex_decision_adapter = adapter
        return deepcopy(context)


def inspect_activation_preparation(workspace, binding):
    view = {"state": "UNKNOWN", "prepared_context_id": None, "diagnostics": []}
    try:
        owner = Q3PresentationOwner(workspace)
        _check_competing(owner, binding)
        observed = owner.observe(binding)
        if observed["state"] != "COMPLETED":
            return {**view, "diagnostics": ["PRESENTATION_NOT_COMPLETED"]}
        activation = _read(owner._path(binding)).get("activation", {"state": "NOT_STARTED"})
        if activation["state"] in {"NOT_STARTED", "STARTED"}:
            return {**view, "state": "NOT_STARTED" if activation["state"] == "NOT_STARTED" else "UNKNOWN",
                    "diagnostics": [] if activation["state"] == "NOT_STARTED" else ["LEGACY_STARTED_BLOCKED"]}
        prepared = activation["prepared"]
        context = _validate(prepared, binding)
        closed = []
        for path, expected, previous in _targets(workspace, prepared):
            actual = _read(path)
            if actual not in (None, previous, expected):
                raise ValueError("ACTIVATION_PUBLICATION_CONFLICT")
            closed.append(actual == expected)
        if activation["state"] == "COMPLETED" and not all(closed):
            raise ValueError("COMPLETED_ACTIVATION_CLOSURE_MISSING")
        return {**view, "state": "COMPLETED" if activation["state"] == "COMPLETED" else
                ("PUBLISHED_PARTIAL" if any(closed) else "PREPARED"),
                "prepared_context_id": context["context_id"], "transcript_boundary": context["platform_boundary"],
                "closure": dict(zip(("active", "archive", "correlation"), closed))}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {**view, "state": "CONFLICT", "diagnostics": [str(exc)]}
