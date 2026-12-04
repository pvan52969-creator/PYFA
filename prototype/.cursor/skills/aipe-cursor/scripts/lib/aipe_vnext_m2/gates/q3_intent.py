"""Formal-owned pre-write provenance; never a Gate or Human authority."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import yaml

from .contracts import canonical_hash, validate_packet_integrity
from .human_decision import HumanDecisionRejected, _save
from aipe_vnext_m2.production.q3_presentation import identity, Q3PresentationOwner

SCHEMA = "AIPE_FORMAL_Q3_INTENT_V1"
PREFIX = "FORMAL_Q3_INTENT::"


class FormalQ3IntentOwner:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.root = self.workspace / "human-decisions/q3-formal-intents"
        self.gates = self.workspace / "formal-gate-runtime/human/gates/HG-Q3"

    @contextmanager
    def lock(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for directory in (self.workspace, self.root.parent, self.root):
            fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        with (self.root / ".lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield

    def load(self, intent_id):
        if not isinstance(intent_id, str) or len(intent_id) != 64 or any(c not in "0123456789abcdef" for c in intent_id):
            raise HumanDecisionRejected("FORMAL_INTENT_ID_INVALID")
        value = json.loads((self.root / (intent_id + ".json")).read_text())
        if value.get("intent_id") != canonical_hash({k:v for k,v in value.items() if k != "intent_id"}):
            raise HumanDecisionRejected("FORMAL_INTENT_HASH_MISMATCH")
        if value["intent_id"] != intent_id or value["schema_version"] != SCHEMA or value["workspace"] != str(self.workspace):
            raise HumanDecisionRejected("FORMAL_INTENT_BINDING_MISMATCH")
        if not validate_packet_integrity(value["packet"]) or value["packet"]["packet_hash"] != value["presentation"]["packet_hash"]:
            raise HumanDecisionRejected("FORMAL_INTENT_PACKET_MISMATCH")
        b = value["presentation"]
        session = json.loads((self.workspace / "human-decisions/session.json").read_text())
        gate = {"revision": b["gate_revision"], "suspended_execution_id": b["execution_id"],
                "candidate_hashes": {"candidate": value["packet"]["candidate_ref"]["candidate_hash"]}}
        if b != identity(self.workspace, session, value["packet"], gate, b["task_id"], b["production_binding_hash"]):
            raise HumanDecisionRejected("FORMAL_INTENT_DERIVATION_MISMATCH")
        for source in (value["parent_gate"], {"gate_id": "HG-Q2", **value["source_q2"]}):
            source_path = self.gates.parent / source["gate_id"] / ("revision-%s.yaml" % source["revision"])
            if canonical_hash(yaml.safe_load(source_path.read_text())) != source["record_hash"]:
                raise HumanDecisionRejected("FORMAL_INTENT_PARENT_MISMATCH")
        if (value["source_q2_decision_context"] != self._source_context(value["source_q2"]["revision"])
                or value["decision_context_source"] != value["packet"]["trace_anchors"]):
            raise HumanDecisionRejected("FORMAL_INTENT_SOURCE_MISMATCH")
        return value

    def _source_context(self, q2_revision):
        path = self.workspace / "formal-gate-runtime/human/commit-journals/HG-Q2" / ("source-revision-%s.yaml" % (q2_revision - 1))
        journal = yaml.safe_load(path.read_text())
        context = journal["response"]["payload"]["human_decision"]["decision_context"]
        if (journal["status"] != "COMMITTED" or context["gate_id"] != "HG-Q2"
                or context["source_gate_revision"] != q2_revision - 1
                or context["context_id"] != canonical_hash({k:v for k,v in context.items() if k != "context_id"})):
            raise HumanDecisionRejected("FORMAL_INTENT_SOURCE_CONTEXT_INVALID")
        return {"context_id": context["context_id"], "journal_hash": canonical_hash(journal)}

    def prepare(self, runtime, packet, context, task_id):
        """Caller holds this owner's lock across inspection, intent and revision."""
        current = runtime.dispatcher.human_gates.load("HG-Q3")
        if current and current["status"] == "OPEN":
            refs = [r for r in current["card"]["evidence_refs"] if r.startswith(PREFIX)]
            if len(refs) != 1:
                raise HumanDecisionRejected("CONTRACT_PROVENANCE_MISSING:UNVERIFIED_LEGACY")
            value = self.load(refs[0][len(PREFIX):])
            self.verify_revision(value, current)
            if (value["packet"] != packet or value["presentation"]["task_id"] != task_id
                    or value["presentation"]["production_binding_hash"] != runtime.production_binding.binding_hash):
                raise HumanDecisionRejected("FORMAL_INTENT_SOURCE_MISMATCH")
            return value
        if not task_id:
            raise HumanDecisionRejected("FORMAL_INTENT_TASK_REQUIRED")
        runtime.human_decision_port._session()
        session = json.loads(runtime.human_decision_port.session_path.read_text())
        revision = current["revision"] + 1 if current else 1
        q2 = runtime.dispatcher.human_gates.load("HG-Q2")
        gate = {"revision": revision, "suspended_execution_id": context.execution_id,
                "candidate_hashes": {"candidate": packet["candidate_ref"]["candidate_hash"]}}
        presentation = identity(self.workspace, session, packet, gate, task_id, runtime.production_binding.binding_hash)
        value = {"schema_version": SCHEMA, "workspace": str(self.workspace), "project_id": context.project_id,
                 "parent_gate": {"gate_id": "HG-Q3" if current else "HG-Q2",
                                  "revision": (current or q2)["revision"], "record_hash": canonical_hash(current or q2)},
                 "source_q2": {"revision": q2["revision"], "record_hash": canonical_hash(q2)},
                 "decision_context_source": packet["trace_anchors"],
                 "source_q2_decision_context": self._source_context(q2["revision"]),
                 "packet": packet, "presentation": presentation,
                 "enrollment_obligation": "EXACT_PRESENTATION_REQUIRED_BEFORE_CLAIM"}
        value["intent_id"] = canonical_hash(value)
        path = self.root / (value["intent_id"] + ".json")
        # One immutable intent per reserved Gate revision, regardless of Task/process.
        for existing in self.root.glob("*.json"):
            other = self.load(existing.stem)
            if other["presentation"]["gate_revision"] == revision and other != value:
                raise HumanDecisionRejected("COMPETING_FORMAL_INTENT")
        revision_path = self.gates / ("revision-%s.yaml" % revision)
        if revision_path.exists():
            self.verify_revision(value, yaml.safe_load(revision_path.read_text()))
            if not path.exists():
                raise HumanDecisionRejected("CONTRACT_PROVENANCE_MISSING:UNVERIFIED_LEGACY")
        if path.exists():
            if self.load(value["intent_id"]) != value:
                raise HumanDecisionRejected("FORMAL_INTENT_CONFLICT")
        else:
            _save(path, value)
        return value

    def verify_revision(self, value, gate):
        b = value["presentation"]
        if (gate["gate_id"] != "HG-Q3" or gate["revision"] != b["gate_revision"]
                or gate["status"] != "OPEN" or gate["suspended_execution_id"] != b["execution_id"]
                or gate["candidate_hashes"] != {"candidate": b["candidate_ref"]["candidate_hash"]}
                or gate["card"]["evidence_refs"] != list(value["packet"].get("review_artifact_refs", ())) + [PREFIX + value["intent_id"]]):
            raise HumanDecisionRejected("FORMAL_INTENT_REVISION_MISMATCH")

    def enroll(self, intent_id):
        """Bounded continuation: no current/snapshot/events/q3_context repair."""
        with self.lock():
            return self._enroll_locked(intent_id)

    def _enroll_locked(self, intent_id):
        value = self.load(intent_id)
        gate = yaml.safe_load((self.gates / ("revision-%s.yaml" % value["presentation"]["gate_revision"])).read_text())
        self.verify_revision(value, gate)
        pointer = yaml.safe_load((self.gates / "current.yaml").read_text())
        if pointer != {"record_ref": "revision-%s.yaml" % gate["revision"]}:
            raise HumanDecisionRejected("FORMAL_INTENT_CURRENT_MISMATCH")
        Q3PresentationOwner(self.workspace)._enroll_new_open(value["presentation"], value["packet"], formal_intent_id=intent_id)
        return value["presentation"]


def inspect_formal_intent(workspace):
    owner = FormalQ3IntentOwner(workspace)
    view = {"validity": "NOT_APPLICABLE", "intent_id": None, "diagnostics": []}
    try:
        pointer = owner.gates / "current.yaml"
        if pointer.exists():
            gate = yaml.safe_load((owner.gates / yaml.safe_load(pointer.read_text())["record_ref"]).read_text())
            refs = [r for r in gate["card"]["evidence_refs"] if r.startswith(PREFIX)]
            if len(refs) != 1:
                return {**view, "validity": "UNVERIFIED_LEGACY"}
            value = owner.load(refs[0][len(PREFIX):])
            source_gate = yaml.safe_load((owner.gates / ("revision-%s.yaml" % value["presentation"]["gate_revision"])).read_text())
            owner.verify_revision(value, source_gate)
            bound = True
        else:
            records = list(owner.root.glob("*.json"))
            if not records:
                return view
            if len(records) != 1:
                raise ValueError("COMPETING_FORMAL_INTENT")
            value = owner.load(records[0].stem)
            bound = False
        return {**view, "validity": "VALID", "intent_id": value["intent_id"],
                "revision_binding": bound, "packet_binding": value["packet"]["packet_hash"],
                "enrollment_obligation": value["enrollment_obligation"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {**view, "validity": "INVALID", "diagnostics": [str(exc)]}
