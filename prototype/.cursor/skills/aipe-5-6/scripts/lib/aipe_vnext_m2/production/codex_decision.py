"""Minimal Codex Desktop rollout adapter, with no caller-supplied Human payload.

Reads current task records under the approved auditable platform-mediated trust
model. Record hashes detect changes; they do not authenticate a Human identity.
"""
from __future__ import annotations

from datetime import datetime, timezone
from contextlib import contextmanager
from copy import deepcopy
from functools import lru_cache
import fcntl
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Mapping, Optional
import uuid

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected, normalize_decision, _save


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# Explicit platform-origin compatibility mapping. These are observed, trusted
# platform identifiers; unknown and look-alike values remain rejected.
TRUSTED_CODEX_DESKTOP_PROVENANCE_IDS = frozenset({"Codex Desktop", "codex_work_desktop"})
CODEX_DESKTOP_TRUSTED = "CODEX_DESKTOP_TRUSTED"

def normalize_platform_provenance(raw: Any) -> Optional[str]:
    if raw in TRUSTED_CODEX_DESKTOP_PROVENANCE_IDS:
        return CODEX_DESKTOP_TRUSTED
    return None


@lru_cache(maxsize=4)
def _parsed_records(pid: int, digest: str, complete_bytes: bytes) -> tuple[bytes, list[dict[str, Any]]]:
    # Pure parsing only: the key includes all freshly read bytes, never an
    # authority result, file metadata, or a previously accepted prefix.
    raw = complete_bytes
    # Ignore an unfinished append; it can only become eligible after completion.
    raw = raw[:raw.rfind(b"\n") + 1]
    try:
        records = [json.loads(line) for line in raw.splitlines()]
        ordinals = [r["ordinal"] for r in records]
        if any(type(n) is not int for n in ordinals) or any(a >= b for a, b in zip(ordinals, ordinals[1:])):
            raise ValueError("NON_MONOTONIC_ORDINAL")
    except (ValueError, KeyError, TypeError) as exc:
        raise HumanDecisionRejected("CODEX_INTERACTION_RECORDS_INVALID") from exc
    if not records or records[0].get("type") != "session_meta":
        raise HumanDecisionRejected("CODEX_SESSION_METADATA_REQUIRED")
    return raw, records


if hasattr(os, 'register_at_fork'):
    os.register_at_fork(after_in_child=_parsed_records.cache_clear)


def _records(path: Path) -> tuple[bytes, list[dict[str, Any]]]:
    complete_bytes = path.read_bytes()
    args = (os.getpid(), _sha(complete_bytes), complete_bytes)
    # Bound retained byte storage as well as the number of entries.
    parser = _parsed_records if len(complete_bytes) <= 16 * 1024 * 1024 else _parsed_records.__wrapped__
    raw, records = parser(*args)
    return raw, deepcopy(records)


class CodexHumanDecisionAdapter:
    def __init__(self, runtime: Any) -> None:
        thread_id = os.environ.get("CODEX_THREAD_ID", "")
        try:
            uuid.UUID(thread_id)
        except ValueError as exc:
            raise HumanDecisionRejected("CODEX_CURRENT_THREAD_REQUIRED") from exc
        home = (Path.home() / ".codex").resolve()
        sessions = home / "sessions"
        matches = list(sessions.glob("*/*/*/rollout-*" + thread_id + ".jsonl"))
        if len(matches) != 1 or matches[0].is_symlink() or not matches[0].resolve().is_relative_to(sessions.resolve()):
            raise HumanDecisionRejected("CODEX_CURRENT_ROLLOUT_UNAVAILABLE")
        self._initialize(runtime, matches[0], thread_id, test=False)

    @classmethod
    def _for_test(cls, runtime: Any, transcript: Path, thread_id: str) -> CodexHumanDecisionAdapter:
        """Explicit synthetic seam confined to the existing private test registry."""
        registry = os.environ.get("AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT")
        if (os.environ.get("AIPE_R7_PRIVATE_TEST_RUNTIME_STATE") != "1" or not registry
                or not Path(transcript).resolve().is_relative_to(Path(registry).resolve().parent)
                or not runtime.workspace.is_relative_to(Path(registry).resolve().parent)):
            raise HumanDecisionRejected("TEST_CODEX_ADAPTER_NOT_AUTHORIZED")
        obj = object.__new__(cls)
        obj._initialize(runtime, Path(transcript), thread_id, test=True)
        return obj

    @classmethod
    def _for_retained_boundary(cls, runtime, boundary):
        """Read original provenance only; never bind/activate the current adapter."""
        path=Path(boundary['transcript_path']);thread=boundary['thread_id']
        uuid.UUID(thread)
        if path.is_symlink():raise HumanDecisionRejected('CODEX_RETAINED_SOURCE_INVALID')
        if boundary['test_observation']:
            reader=cls._for_test(runtime,path,thread)
        else:
            sessions=(Path.home()/'.codex/sessions').resolve()
            if not path.resolve(strict=True).is_relative_to(sessions) or not path.name.endswith(thread+'.jsonl'):
                raise HumanDecisionRejected('CODEX_RETAINED_SOURCE_INVALID')
            reader=object.__new__(cls);reader._retained_source=True
            reader._initialize(runtime,path,thread,test=False)
        class RetainedSource:
            def _extract_observations(self, context):
                return reader._extract_observations(context)
        return RetainedSource()

    def _initialize(self, runtime: Any, path: Path, thread_id: str, *, test: bool) -> None:
        self.runtime = runtime
        self.port = runtime.human_decision_port
        self.path = path.resolve(strict=True)
        self.thread_id = thread_id
        self.test = test
        _, records = self._read()
        cwd = Path(records[0]["payload"]["cwd"]).resolve(strict=True)
        if test and cwd != self.path.parent:
            raise HumanDecisionRejected("TEST_CODEX_WORKSPACE_MISMATCH")
        self.correlation_root = cwd / ".aipe-human-decision-context" / thread_id

    @contextmanager
    def _interaction_lock(self):
        self.correlation_root.mkdir(parents=True, exist_ok=True)
        with (self.correlation_root / ".lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield

    def _read(self) -> tuple[bytes, list[dict[str, Any]]]:
        if not self.test and not getattr(self,"_retained_source",False) and os.environ.get("CODEX_THREAD_ID") != self.thread_id:
            raise HumanDecisionRejected("CODEX_TASK_CHANGED")
        raw, records = _records(self.path)
        meta = records[0]["payload"]
        if (meta.get("id") != self.thread_id or meta.get("session_id") != self.thread_id
                or meta.get("thread_source") != "user" or normalize_platform_provenance(meta.get("originator")) is None):
            raise HumanDecisionRejected("CODEX_USER_TASK_PROVENANCE_REQUIRED")
        return raw, records

    def prepare_q3_presentation(self):
        from .q3_presentation import Q3PresentationOwner, runtime_identity
        self._read()
        binding = runtime_identity(self.runtime, self.thread_id)
        return Q3PresentationOwner(self.runtime.workspace).claim(binding)

    def complete_q3_presentation(self, attempt):
        from .q3_presentation import Q3PresentationOwner, runtime_identity
        self._read()
        binding = runtime_identity(self.runtime, self.thread_id)
        Q3PresentationOwner(self.runtime.workspace).complete(binding, attempt)
        return self.activate("HG-Q3")

    def deliver_q3_presentation(self, present):
        """Synchronous caller seam: normal callback return attests action completion.

        Exceptions (including known no-display failures) conservatively remain unknown.
        Async/background enqueue callbacks are not completion acknowledgments.
        """
        import inspect
        if not callable(present) or inspect.iscoroutinefunction(present):
            raise HumanDecisionRejected("Q3_SYNCHRONOUS_PRESENTATION_CALLBACK_REQUIRED")
        attempt = self.prepare_q3_presentation()
        result = present(attempt)
        if inspect.isawaitable(result):
            raise HumanDecisionRejected("Q3_PRESENTATION_ACTION_NOT_COMPLETED")
        return self.complete_q3_presentation(attempt)

    @staticmethod
    def _correlation(context):
        result = {"context_id": context["context_id"], "product_session_id": context["product_session_id"]}
        presentation = context["platform_boundary"].get("q3_presentation")
        if presentation:
            result["presentation_id"] = presentation["presentation_id"]
            result["packet_hash"] = presentation["packet_hash"]
        return result

    def activate(self, gate_id: str) -> dict[str, Any]:
        """Q3 input window is frozen only after the caller's bound completion ack."""
        with self._interaction_lock():
            if gate_id == "HG-Q3":
                from .activation_preparation import activate_prepared
                return activate_prepared(self)
            raw, records = self._read()
            boundary = {"platform_origin": "CODEX", "thread_id": self.thread_id,
                        "transcript_path": str(self.path), "prefix_bytes": len(raw),
                        "prefix_sha256": _sha(raw), "last_ordinal": records[-1]["ordinal"],
                        "record_count": len(records), "test_observation": self.test}
            context = self.port._activate(gate_id, boundary, self)
            correlation = self.correlation_root / "active.json"
            _save(correlation, self._correlation(context))
            self.runtime._codex_decision_adapter = self
            return context

    def continue_prepared_activation(self):
        """Continue only an existing durable window; never observe a new transcript."""
        from .activation_preparation import activate_prepared
        with self._interaction_lock():
            return activate_prepared(self, continuation_only=True)

    def _require_q3_lineage(self, context):
        if context.get("gate_id") != "HG-Q3":
            return
        from .q3_presentation import Q3PresentationOwner
        binding = context["platform_boundary"].get("q3_presentation")
        if not binding or binding["task_id"] != self.thread_id:
            raise HumanDecisionRejected("Q3_PRESENTATION_LINEAGE_REQUIRED")
        from .activation_preparation import inspect_activation_preparation
        preparation = inspect_activation_preparation(self.runtime.workspace, binding)
        if preparation["state"] != "COMPLETED" or preparation["prepared_context_id"] != context["context_id"]:
            raise HumanDecisionRejected("Q3_PRESENTATION_LINEAGE_INVALID")
        view = Q3PresentationOwner(self.runtime.workspace).observe(binding)
        archive = self.port.root / "contexts" / (context["context_id"] + ".json")
        correlation = self.correlation_root / "active.json"
        if (view["state"] != "COMPLETED" or view.get("activation_state") != "COMPLETED"
                or view["activation_context_ref"] != context["context_id"]
                or view["task_correlation_ref"] != str(correlation)
                or not archive.exists() or json.loads(archive.read_text()) != context
                or not correlation.exists() or json.loads(correlation.read_text()) != self._correlation(context)
                or binding["packet_hash"] != context["packet_hash"]
                or binding["gate_revision"] != context["source_gate_revision"]
                or binding["product_session_id"] != context["product_session_id"]):
            raise HumanDecisionRejected("Q3_PRESENTATION_LINEAGE_INVALID")

    def resume(self) -> dict[str, Any]:
        """Restore an OPEN presentation after restart without advancing its cursor."""
        context = self.port.active_context()
        self._observations(context)
        self.port._adapter = self
        self.runtime._codex_decision_adapter = self
        return context

    def _observations(self, context: Mapping[str, Any]) -> list[dict[str, Any]]:
        raw, records = self._read()
        correlation = self.correlation_root / "active.json"
        self._require_q3_lineage(context)
        if not correlation.exists() or json.loads(correlation.read_text()) != self._correlation(context):
            raise HumanDecisionRejected("CODEX_ACTIVE_DECISION_CONTEXT_MISMATCH")
        items = self._extract_observations(context)
        # Closed-window replay checks must not classify later working turns.
        receipt_path = self.port.root / "context-receipts" / (context["context_id"] + ".json")
        if receipt_path.exists():
            receipt = json.loads(receipt_path.read_text())
            completed = json.loads((self.port.root / "receipts" / (receipt["interaction_key"] + ".json")).read_text())
            last = completed["envelope"]["observed_user_turn"]["ordering_identity"]
            return [item for item in items if item["ordering_identity"] <= last]
        if context != self.port.active_context():
            raise HumanDecisionRejected("STALE_GATE_DECISION_CONTEXT")
        # Ordinary trace storage is separate from canonical Decision receipts.
        # Content-addressed entries preserve all observed turns and classifications.
        for item in items:
            trace = {"decision_context": dict(context), "observed_user_turn": item,
                     "normalization_trace": normalize_decision(item["raw_human_input"])}
            path = self.port.root / "interaction-traces" / (canonical_hash(trace) + ".json")
            if not path.exists():
                _save(path, trace)
        return items

    def _extract_observations(self, context: Mapping[str, Any]) -> list[dict[str, Any]]:
        raw, records = self._read()
        boundary = context["platform_boundary"]
        if (boundary["thread_id"] != self.thread_id or boundary["transcript_path"] != str(self.path)
                or boundary["test_observation"] != self.test or len(raw) < boundary["prefix_bytes"]
                or _sha(raw[:boundary["prefix_bytes"]]) != boundary["prefix_sha256"]):
            raise HumanDecisionRejected("CODEX_TRANSCRIPT_BOUNDARY_STALE")
        opened = datetime.fromisoformat(context["opened_at"]).timestamp()
        items = []
        events = [r for r in records[boundary["record_count"]:] if r.get("type") == "event_msg"
                  and r.get("payload", {}).get("type") == "item_completed"
                  and r["payload"].get("item", {}).get("type") == "UserMessage"]
        for record in records[boundary["record_count"]:]:
            payload = record.get("payload", {})
            metadata = payload.get("internal_chat_message_metadata_passthrough") or {}
            if (record.get("type") != "response_item" or payload.get("type") != "message"
                    or payload.get("role") != "user" or metadata.get("content_item_kinds") != ["user.text"]
                    or not payload.get("id") or not metadata.get("turn_id")):
                continue
            content = payload.get("content", [])
            if not content or any(p.get("type") != "input_text" or not isinstance(p.get("text"), str) for p in content):
                continue
            text = "\n".join(p["text"] for p in content)
            created = metadata.get("create_time")
            if type(created) not in (int, float) or created <= opened:
                continue
            matches = []
            for event in events:
                p = event["payload"]; c = p["item"].get("content", [])
                if (p.get("thread_id") == self.thread_id and p.get("turn_id") == metadata["turn_id"]
                        and event["ordinal"] > record["ordinal"] and c
                        and all(v.get("type") == "text" for v in c)
                        and "\n".join(v.get("text", "") for v in c) == text):
                    matches.append(event)
            if len(matches) != 1:
                continue
            event = matches[0]
            items.append({"platform_origin": "CODEX", "thread_id": self.thread_id,
                          "interaction_id": payload["id"], "turn_id": metadata["turn_id"],
                          "ordering_identity": record["ordinal"], "raw_human_input": text,
                          "created_at": datetime.fromtimestamp(created, timezone.utc).isoformat(),
                          "provenance_reference": {"path": str(self.path), "ordinal": record["ordinal"],
                                                   "event_ordinal": event["ordinal"],
                                                   "record_sha256": _sha(json.dumps(record, sort_keys=True).encode()),
                                                   "event_sha256": _sha(json.dumps(event, sort_keys=True).encode())},
                          "raw_user_record": record, "platform_user_event": event,
                          "test_observation": self.test})
        return items

    def activate_working(self) -> dict[str, Any]:
        self.port.require_no_pending_submission()
        from .progression import WorkingContext, active_gate
        if active_gate(self.runtime):
            raise HumanDecisionRejected("WORKING_CONTEXT_REQUIRES_NO_OPEN_GATE")
        state = WorkingContext(self.runtime).load()
        raw, records = self._read()
        state["boundary"] = {
            "platform_boundary": {"thread_id": self.thread_id, "transcript_path": str(self.path),
                "prefix_bytes": len(raw), "prefix_sha256": _sha(raw), "record_count": len(records),
                "last_ordinal": records[-1]["ordinal"], "test_observation": self.test},
            "opened_at": datetime.now(timezone.utc).isoformat()}
        WorkingContext(self.runtime).save(state)
        _save(self.correlation_root / "working.json", {"product_session_id": state["product_session_id"],
                                                      "boundary_hash": canonical_hash(state["boundary"])})
        self.runtime._codex_decision_adapter = self
        return state["boundary"]

    def working_observations(self) -> list[dict[str, Any]]:
        from .progression import WorkingContext
        state = WorkingContext(self.runtime).load()
        boundary = state["boundary"]
        if not boundary:
            raise HumanDecisionRejected("WORKING_PRESENTATION_BOUNDARY_REQUIRED")
        correlation = self.correlation_root / "working.json"
        if not correlation.exists() or json.loads(correlation.read_text()) != {
                "product_session_id": state["product_session_id"], "boundary_hash": canonical_hash(boundary)}:
            raise HumanDecisionRejected("CODEX_ACTIVE_WORKING_CONTEXT_MISMATCH")
        return self._extract_observations(boundary)

    def route_working(self, session: Any, synthesis_host: Any = None) -> dict[str, Any]:
        self.port.require_no_pending_submission()
        from .progression import WorkingContext, active_gate, stage, _resolve_review_intent
        if active_gate(self.runtime):
            raise HumanDecisionRejected("WORKING_CONTEXT_REQUIRES_NO_OPEN_GATE")
        working = WorkingContext(self.runtime)
        turns = self.working_observations()
        if not turns:
            return {"status": "WORKING_CONTEXT", **stage(self.runtime)}
        # Commit every Working input before processing progression. A mixed turn
        # remains input: relabeling the whole record as review_request would hide
        # its Product modifications from WorkingContext.snapshot().
        from .progression import ingest_working
        decompositions = {}
        turns = ingest_working(self.runtime, decompositions=decompositions)
        observed = turns[-1]
        parts = decompositions[observed["interaction_id"]]
        current = stage(self.runtime)["next_formal_review"]
        try:
            target, has_working_input = _resolve_review_intent(parts, current)
        except HumanDecisionRejected:
            if current != "HG-Q3" or not self.runtime._lifecycle.get("q3_acceptance"):
                raise
            # Retain only a deferred Q4 intent; every other wrong target still fails.
            target, has_working_input = _resolve_review_intent(parts, "HG-Q4")
        state = working.load()
        # Pure progression adds no Product meaning. Preserve its prior exclusion
        # so re-review does not change support identity for an unchanged product.
        if target and not has_working_input:
            record = next(r for r in state["records"] if r["id"] == observed["interaction_id"])
            if record["kind"] != "review_request":
                record["kind"] = "review_request"
                working.save(state)
                state = working.load()
        if target and not state["review_request"]:
            state["review_request"] = {"gate_id": target, "observed_user_turn": observed,
                "working_snapshot_hash": canonical_hash(working.snapshot()), "consumed": False}
            working.save(state)
        from .progression import control_interaction
        interaction = control_interaction(self.runtime)
        if interaction and observed["interaction_id"] in getattr(self.runtime, "_control_consumed_turns", set()):
            if interaction["status"] in {"PENDING_CONFIRMATION", "CLARIFICATION_REQUIRED", "CONTROL_CONFIRMED", "CONTROL_DECLINED", "NO_CONTROL_ACTION", "HUMAN_TAKEOVER"}:
                self.runtime._control_interaction = {}
                return {**stage(self.runtime), **interaction}
        state = working.load()
        if state["review_request"]:
            current = stage(self.runtime)["next_formal_review"]
            if state["review_request"]["gate_id"] == "HG-Q4" and current == "HG-Q3":
                return {"status": "Q4_REQUEST_BLOCKED", "reason": "HG-Q3_RECONFIRMATION_REQUIRED", **stage(self.runtime)}
            if not callable(synthesis_host):
                return {"status": "REVIEW_REQUEST", **stage(self.runtime)}
            return session._review_requested(synthesis_host)
        from .progression import mode
        if mode(self.runtime) == "QUICK" and callable(synthesis_host):
            return session.continue_product(synthesis_host)
        return {"status": "WORKING_CONTEXT_UPDATED", **stage(self.runtime),
                "working_information": working.snapshot()}

    def _verify_observed(self, context: Mapping[str, Any], observed: Mapping[str, Any]) -> None:
        observations = self._observations(context)
        matches = [r for r in observations if r["interaction_id"] == observed["interaction_id"]]
        if len(matches) != 1 or matches[0] != observed:
            raise HumanDecisionRejected("ELIGIBLE_OBSERVED_USER_TURN_REQUIRED")
        newer = [r for r in observations if r["ordering_identity"] > observed["ordering_identity"]
                 and normalize_decision(r["raw_human_input"])["status"] == "NORMALIZED"]
        if newer:
            self.port._superseded(context, observed, newer[-1], "OBSERVED_FORMAL_DECISION")

    def envelope(self, *, context_id: str, interaction_id: Optional[str] = None,
                 interpretation: Optional[Mapping[str, Any]] = None) -> Any:
        self.port.require_no_pending_submission()
        # A consumed context may already be CLOSED. Report older distinct turns
        # as superseded before asking for an active context; never re-open it.
        valid_id = isinstance(context_id, str) and len(context_id) == 64 and all(c in "0123456789abcdef" for c in context_id)
        saved = self.port.root / "contexts" / (context_id + ".json") if valid_id else None
        if saved is not None and saved.exists() and interaction_id is not None:
            previous = json.loads(saved.read_text())
            for item in self._observations(previous):
                if item["interaction_id"] == interaction_id:
                    self.port._check_consumed_order(previous, item)
        context = self.port.active_context()
        if context["context_id"] != context_id:
            raise HumanDecisionRejected("STALE_GATE_DECISION_CONTEXT")
        observations = self._observations(context)
        if interaction_id is not None:
            observations = [r for r in observations if r["interaction_id"] == interaction_id]
        if len(observations) != 1:
            raise HumanDecisionRejected("ONE_ELIGIBLE_USER_INTERACTION_REQUIRED")
        observed = observations[0]
        from .progression import apply_control
        for turn in self._observations(context):
            apply_control(self.runtime, turn, formal=True)
        from .progression import control_interaction, control_response
        interaction = control_interaction(self.runtime)
        if interaction and (observed["interaction_id"] in getattr(self.runtime, "_control_response_turns", set()) or control_response(observed["raw_human_input"]) is not None or interaction.get("status") == "PENDING_CONFIRMATION"):
            self.runtime._control_interaction = {}
            return interaction
        trace = normalize_decision(observed["raw_human_input"], interpretation=interpretation)
        if trace["status"] != "NORMALIZED":
            return {**trace, "decision_context": context, "observed_user_turn": observed}
        self._verify_observed(context, observed)
        return self.port._envelope(context, observed, trace, self)

    def submit(self, **values: Any) -> dict[str, Any]:
        envelope = self.envelope(**values)
        if isinstance(envelope, dict):
            return envelope
        return self.port.submit(envelope)
