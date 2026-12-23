"""Bounded Q3 output contract. Completion attests caller action, never Human input."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import secrets
from typing import Any, Mapping

from aipe_vnext_m2.gates.contracts import canonical_hash, canonical_json, validate_packet_integrity
from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected, _save

SCHEMA = "AIPE_Q3_PRESENTATION_DELIVERY_V1"


def identity(workspace: Path, session: Mapping[str, Any], packet: Mapping[str, Any],
             gate: Mapping[str, Any], task_id: str, production_binding_hash: str) -> dict[str, Any]:
    if not task_id or not validate_packet_integrity(packet) or packet["gate_id"] != "HG-Q3":
        raise HumanDecisionRejected("Q3_PRESENTATION_IDENTITY_INVALID")
    anchors = packet["trace_anchors"]
    value = {"schema_version": SCHEMA, "workspace": str(workspace.resolve()),
             "task_id": task_id, "product_session_id": session["product_session_id"],
             "gate_id": "HG-Q3", "gate_revision": gate["revision"],
             "packet_id": packet["packet_id"], "packet_hash": packet["packet_hash"],
             "candidate_ref": packet["candidate_ref"],
             "execution_id": gate["suspended_execution_id"],
             "execution_binding_hash": anchors["active_execution_binding_hash"],
             "q2_completion_evidence_hash": anchors["completion_receipt_hash"],
             "repository_identity": anchors["source_repository_identity"],
             "production_binding_hash": production_binding_hash}
    if (type(value["gate_revision"]) is not int or value["gate_revision"] < 1
            or any(not v for v in value.values())
            or gate["candidate_hashes"] != {"candidate": packet["candidate_ref"]["candidate_hash"]}
            or session["candidate_id"] != packet["candidate_ref"]["candidate_id"]
            or session["production_binding_hash"] != production_binding_hash
            or session["workspace"] != str(workspace.resolve())):
        raise HumanDecisionRejected("Q3_PRESENTATION_SOURCE_MISMATCH")
    return {**value, "presentation_id": canonical_hash(value)}


@dataclass(frozen=True)
class PresentationAttempt:
    presentation_id: str
    attempt_ref: str
    delivery_token: str
    packet_json: str

    @property
    def packet(self) -> dict[str, Any]:
        return json.loads(self.packet_json)


@dataclass(frozen=True)
class PendingQ3Presentation:
    """Review material is not permission to display; claim through the adapter first."""
    presentation_id: str
    packet_hash: str
    state: str


class Q3PresentationOwner:
    def __init__(self, workspace: Path):
        self.workspace = Path(workspace).resolve()
        self.root = self.workspace / "human-decisions" / "q3-presentations"

    @contextmanager
    def _lock(self):
        self.root.mkdir(parents=True, exist_ok=True)
        # Persist each newly created directory entry before returning a claim.
        for directory in (self.workspace, self.root.parent, self.root):
            fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        with (self.root / ".lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield

    def _path(self, binding):
        pid = binding["presentation_id"]
        if (pid != canonical_hash({k: v for k, v in binding.items() if k != "presentation_id"})
                or binding.get("workspace") != str(self.workspace)):
            raise HumanDecisionRejected("Q3_PRESENTATION_BINDING_INVALID")
        return self.root / (pid + ".json")

    def _write(self, path, record):
        record = {k: v for k, v in record.items() if k != "record_hash"}
        _save(path, {**record, "record_hash": canonical_hash(record)})

    def observe(self, binding) -> dict[str, Any]:
        view = {"presentation_id": binding.get("presentation_id"),
                "gate_revision": binding.get("gate_revision"),
                "packet_identity": {"packet_id": binding.get("packet_id"), "packet_hash": binding.get("packet_hash")},
                "state": "INVALID", "attempt_ref": None, "activation_context_ref": None,
                "task_correlation_ref": None, "integrity": "INVALID", "freshness": "EXACT_BINDING",
                "diagnostics": []}
        try:
            path = self._path(binding)
            if not path.exists():
                from aipe_vnext_m2.gates.q3_intent import FormalQ3IntentOwner, inspect_formal_intent
                provenance = inspect_formal_intent(self.workspace)
                if provenance["validity"] == "VALID" and provenance["revision_binding"]:
                    intent = FormalQ3IntentOwner(self.workspace).load(provenance["intent_id"])
                    if intent["presentation"] == binding:
                        return {**view, "state": "ENROLLMENT_REQUIRED", "integrity": "VALID",
                                "intent_id": intent["intent_id"], "diagnostics": ["EXACT_INTENT_NO_ENROLLMENT"]}
                if provenance["validity"] == "INVALID":
                    return {**view, "diagnostics": provenance["diagnostics"]}
                return {**view, "state": "UNVERIFIED_LEGACY", "integrity": "UNVERIFIED",
                        "diagnostics": ["NO_NEW_OPEN_ENROLLMENT_NO_DELIVERY_INFERENCE"]}
            r = json.loads(path.read_text())
            if (r.get("record_hash") != canonical_hash({k: v for k, v in r.items() if k != "record_hash"})
                    or r["identity"] != binding or r["schema_version"] != SCHEMA
                    or not validate_packet_integrity(r["packet"])
                    or r["packet"]["packet_hash"] != binding["packet_hash"]
                    or r["state"] not in {"NOT_STARTED", "STARTED", "COMPLETED"}):
                raise ValueError("Q3_PRESENTATION_RECORD_INVALID")
            if r["state"] == "NOT_STARTED":
                if set(r) != {"schema_version", "identity", "packet", "state", "record_hash"}:
                    raise ValueError("Q3_PRESENTATION_UNEXPECTED_ATTEMPT")
            else:
                if (r["attempt_ref"] != canonical_hash({"presentation_id": binding["presentation_id"], "attempt": 1})
                        or not isinstance(r["token_hash"], str) or len(r["token_hash"]) != 64):
                    raise ValueError("Q3_PRESENTATION_ATTEMPT_INVALID")
                if r["state"] == "COMPLETED" and r.get("acknowledgment") != {
                        "attempt_ref": r["attempt_ref"], "packet_hash": binding["packet_hash"],
                        "meaning": "CALLER_PRESENTATION_ACTION_COMPLETED"}:
                    raise ValueError("Q3_PRESENTATION_ACK_INVALID")
            activation = r.get("activation")
            if activation is not None:
                if r["state"] != "COMPLETED" or activation.get("state") not in {"STARTED", "PREPARED", "COMPLETED"}:
                    raise ValueError("Q3_ACTIVATION_RECORD_INVALID")
                if activation["state"] == "COMPLETED" and (not activation.get("context_id") or not activation.get("correlation_ref")):
                    raise ValueError("Q3_ACTIVATION_REFS_MISSING")
            return {**view, "state": "OUTCOME_UNKNOWN" if r["state"] == "STARTED" else r["state"],
                    "durable_state": r["state"], "attempt_ref": r.get("attempt_ref"),
                    "integrity": "VALID", "record_ref": str(path),
                    "activation_context_ref": r.get("activation", {}).get("context_id"),
                    "task_correlation_ref": r.get("activation", {}).get("correlation_ref"),
                    "activation_state": r.get("activation", {}).get("state", "NOT_STARTED"),
                    "diagnostics": ["STARTED_WITHOUT_TERMINAL_ACK_NO_REPLAY"] if r["state"] == "STARTED" else []}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {**view, "diagnostics": [str(exc)]}

    def _enroll_new_open(self, binding, packet, *, formal_intent_id=None):
        """Enrollment consumes persisted Formal provenance, including after restart."""
        from aipe_vnext_m2.gates.q3_intent import FormalQ3IntentOwner
        import yaml
        formal_owner = FormalQ3IntentOwner(self.workspace)
        if formal_intent_id is None:
            raise HumanDecisionRejected("CONTRACT_PROVENANCE_MISSING")
        intent = formal_owner.load(formal_intent_id)
        if intent["presentation"] != binding or intent["packet"] != packet:
            raise HumanDecisionRejected("FORMAL_INTENT_ENROLLMENT_MISMATCH")
        gate = yaml.safe_load((formal_owner.gates / ("revision-%s.yaml" % binding["gate_revision"])).read_text())
        formal_owner.verify_revision(intent, gate)
        if not validate_packet_integrity(packet) or packet["packet_hash"] != binding["packet_hash"]:
            raise HumanDecisionRejected("Q3_PRESENTATION_PACKET_BINDING_INVALID")
        with self._lock():
            path = self._path(binding)
            if path.exists():
                if self.observe(binding)["integrity"] != "VALID":
                    raise HumanDecisionRejected("Q3_PRESENTATION_ENROLLMENT_INVALID")
                return
            self._write(path, {"schema_version": SCHEMA, "identity": binding,
                               "packet": packet, "state": "NOT_STARTED"})

    def claim(self, binding) -> PresentationAttempt:
        with self._lock():
            view = self.observe(binding)
            if view["state"] != "NOT_STARTED":
                raise HumanDecisionRejected("Q3_PRESENTATION_BLOCKED:" + view["state"])
            path = self._path(binding)
            r = json.loads(path.read_text())
            token = secrets.token_hex(32)
            ref = canonical_hash({"presentation_id": binding["presentation_id"], "attempt": 1})
            r.update(state="STARTED", attempt_ref=ref, token_hash=canonical_hash(token))
            self._write(path, r)  # Must return successfully before caller sees a display capability.
            return PresentationAttempt(binding["presentation_id"], ref, token, canonical_json(r["packet"]).decode())

    def complete(self, binding, attempt: PresentationAttempt) -> dict[str, Any]:
        with self._lock():
            view = self.observe(binding)
            if view["state"] not in {"OUTCOME_UNKNOWN", "COMPLETED"}:
                raise HumanDecisionRejected("Q3_PRESENTATION_ACK_STATE_INVALID")
            path = self._path(binding)
            r = json.loads(path.read_text())
            if (not isinstance(attempt, PresentationAttempt)
                    or attempt.presentation_id != binding["presentation_id"]
                    or attempt.attempt_ref != r["attempt_ref"]
                    or canonical_hash(attempt.delivery_token) != r["token_hash"]
                    or canonical_json(attempt.packet) != canonical_json(r["packet"])):
                raise HumanDecisionRejected("Q3_PRESENTATION_ACK_BINDING_INVALID")
            if r["state"] != "COMPLETED":
                r.update(state="COMPLETED", acknowledgment={"attempt_ref": attempt.attempt_ref,
                         "packet_hash": binding["packet_hash"], "meaning": "CALLER_PRESENTATION_ACTION_COMPLETED"})
                self._write(path, r)
            return self.observe(binding)

    def begin_activation(self, binding):
        with self._lock():
            view = self.observe(binding)
            if view["state"] != "COMPLETED" or view["activation_state"] != "NOT_STARTED":
                raise HumanDecisionRejected("Q3_ACTIVATION_LINEAGE_INCOMPLETE_NO_REACTIVATION")
            path = self._path(binding)
            r = json.loads(path.read_text())
            r["activation"] = {"state": "STARTED"}
            self._write(path, r)

    def finish_activation(self, binding, context_id, correlation_ref):
        """Completion cannot turn a legacy STARTED marker into a prepared window."""
        from .activation_preparation import inspect_activation_preparation
        with self._lock():
            view = self.observe(binding)
            if view.get("activation_state") == "STARTED":
                raise HumanDecisionRejected("LEGACY_STARTED_WITHOUT_PREPARED_CONTEXT_BLOCKED")
            closure = inspect_activation_preparation(self.workspace, binding)
            if (view["state"] != "COMPLETED" or closure["state"] not in {"PUBLISHED_PARTIAL", "COMPLETED"}
                    or not all(closure["closure"].values()) or closure["prepared_context_id"] != context_id):
                raise HumanDecisionRejected("Q3_ACTIVATION_LINEAGE_INVALID")
            path = self._path(binding)
            record = json.loads(path.read_text())
            prepared = record["activation"]["prepared"]
            if prepared["correlation_ref"] != str(correlation_ref):
                raise HumanDecisionRejected("Q3_ACTIVATION_CORRELATION_MISMATCH")
            if record["activation"]["state"] != "COMPLETED":
                record["activation"] = {"state": "COMPLETED", "prepared": prepared,
                                        "context_id": context_id, "correlation_ref": str(correlation_ref)}
                self._write(path, record)


def runtime_identity(runtime, task_id: str):
    if not runtime.human_decision_port.session_path.exists():
        raise HumanDecisionRejected("Q3_EXISTING_PRODUCT_SESSION_REQUIRED")
    runtime.human_decision_port._binding("HG-Q3")  # Original authority validation; no new issuer.
    return identity(runtime.workspace, json.loads(runtime.human_decision_port.session_path.read_text()),
                    runtime._packets["HG-Q3"], runtime.dispatcher.human_gates.load("HG-Q3"),
                    task_id, runtime.production_binding.binding_hash)


def pending(runtime, task_id: str) -> PendingQ3Presentation:
    binding = runtime_identity(runtime, task_id)
    view = Q3PresentationOwner(runtime.workspace).observe(binding)
    return PendingQ3Presentation(binding["presentation_id"], binding["packet_hash"], view["state"])


def inspect_q3_presentation(workspace: Path, production_binding_hash: str) -> dict[str, Any]:
    """Read only; never constructs a runtime, creates a session, or takes a writer lock."""
    root = Path(workspace).resolve()
    result = {"state": "NOT_APPLICABLE", "presentation_id": None, "gate_revision": None,
              "packet_identity": None, "attempt_ref": None, "activation_context_ref": None,
              "task_correlation_ref": None, "integrity": "UNVERIFIED", "freshness": "UNVERIFIED",
              "diagnostics": []}
    try:
        formal_path = root / "human-decisions/formal-state.json"
        if not formal_path.exists():
            if (root / "formal-gate-runtime/human/gates/HG-Q3/current.yaml").exists():
                return {**result, "state": "UNVERIFIED_LEGACY", "diagnostics": ["Q3_GATE_WITHOUT_PACKET_OR_OWNER_CLOSURE"]}
            active = root / "human-decisions/active.json"
            if active.exists() and json.loads(active.read_text()).get("gate_id") == "HG-Q3":
                return {**result, "state": "UNVERIFIED_LEGACY", "diagnostics": ["Q3_CONTEXT_WITHOUT_PACKET_OR_OWNER_CLOSURE"]}
            return result
        packet = json.loads(formal_path.read_text())["packets"].get("HG-Q3")
        if not packet:
            return result
        import yaml
        gate = yaml.safe_load((root / "formal-gate-runtime/human/gates/HG-Q3/current.yaml").read_text())
        # The store pointer refers to the actual immutable revision.
        if "record_ref" in gate:
            gate = yaml.safe_load((root / "formal-gate-runtime/human/gates/HG-Q3" / gate["record_ref"]).read_text())
        session = json.loads((root / "human-decisions/session.json").read_text())
        owner = Q3PresentationOwner(root)
        matches = []
        for path in sorted(owner.root.glob("*.json")):
            record = json.loads(path.read_text())
            binding = record["identity"]
            if (binding["packet_hash"] == packet["packet_hash"]
                    and binding["gate_revision"] == (gate["revision"] if gate["status"] == "OPEN" else gate["revision"] - 1)):
                source_gate = yaml.safe_load((root / "formal-gate-runtime/human/gates/HG-Q3" /
                    ("revision-" + str(binding["gate_revision"]) + ".yaml")).read_text())
                expected = identity(root, session, packet, source_gate, binding["task_id"], production_binding_hash)
                if expected != binding or path != owner._path(binding):
                    raise ValueError("Q3_PRESENTATION_SOURCE_IDENTITY_MISMATCH")
                matches.append(binding)
        if not matches:
            from aipe_vnext_m2.gates.q3_intent import FormalQ3IntentOwner, inspect_formal_intent
            provenance = inspect_formal_intent(root)
            if provenance["validity"] == "VALID" and provenance["revision_binding"]:
                intent = FormalQ3IntentOwner(root).load(provenance["intent_id"])
                if intent["packet"] == packet and intent["presentation"]["gate_revision"] == gate["revision"]:
                    return owner.observe(intent["presentation"])
            if provenance["validity"] == "INVALID":
                return {**result, "state": "INVALID", "diagnostics": provenance["diagnostics"]}
            return {**result, "state": "UNVERIFIED_LEGACY", "gate_revision": gate["revision"],
                    "packet_identity": {"packet_id": packet["packet_id"], "packet_hash": packet["packet_hash"]},
                    "diagnostics": ["NO_EXACT_PRESENTATION_OWNER_RECORD"]}
        if len(matches) != 1:
            raise ValueError("Q3_PRESENTATION_AMBIGUOUS_TASK_BINDING")
        result = owner.observe(matches[0])
        result["freshness"] = "CURRENT" if gate["status"] == "OPEN" else "HISTORICAL_GATE"
        if result.get("activation_state") == "COMPLETED":
            context_id = result["activation_context_ref"]
            context = json.loads((root / "human-decisions/contexts" / (context_id + ".json")).read_text())
            correlation = json.loads(Path(result["task_correlation_ref"]).read_text())
            if (context["context_id"] != canonical_hash({k:v for k,v in context.items() if k != "context_id"})
                    or context["context_id"] != context_id
                    or context["platform_boundary"].get("q3_presentation") != matches[0]
                    or correlation != {"context_id": context_id, "product_session_id": matches[0]["product_session_id"],
                                       "presentation_id": matches[0]["presentation_id"], "packet_hash": packet["packet_hash"]}):
                raise ValueError("Q3_PRESENTATION_ACTIVATION_LINEAGE_INVALID")
            if gate["status"] == "OPEN" and json.loads((root / "human-decisions/active.json").read_text()) != context:
                raise ValueError("Q3_PRESENTATION_ACTIVE_CONTEXT_MISMATCH")
        elif result["state"] == "COMPLETED":
            result["diagnostics"].append("PRESENTATION_COMPLETE_INPUT_LINEAGE_NOT_CLOSED")
        return result
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {**result, "state": "INVALID", "integrity": "INVALID", "diagnostics": [str(exc)]}
