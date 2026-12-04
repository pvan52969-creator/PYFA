"""Q2 owner corruption, transition and fail-closed tests; synthetic identities."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.host_contract import HostOutputContractError
from aipe_vnext_m2.production.q2_effect import Q2EffectOwner, Q2EffectRejected, SCHEMA, OPERATION, bind_request


class Q2ProductEffectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.scope = {"schema_version": SCHEMA, "workspace_identity": "a" * 64,
                      "repository_identity": "b" * 64, "candidate_id": "CANDIDATE_TEST",
                      "product_session_id": "PRODUCT_SESSION::TEST",
                      "production_binding_id": "BINDING_TEST", "production_binding_hash": "c" * 64}
        self.identity = {**self.scope, "operation_type": OPERATION, "task_id": "TASK_TEST",
                         "platform_origin": "SYNTHETIC", "candidate_ref": {
                             "candidate_id": "CANDIDATE_TEST", "candidate_version": 3, "candidate_hash": "d" * 64},
                         "q2_context_id": "CONTEXT_TEST", "q2_receipt_hash": "e" * 64,
                         "q2_evidence_id": "EVIDENCE_TEST", "q2_evidence_hash": "f" * 64,
                         "accepted_decision_id": "DECISION_TEST", "accepted_decision_hash": "1" * 64}
        self.request = {"request_hash": "a" * 64}
        self.identity = bind_request(self.identity, self.request)
        self.owner = Q2EffectOwner(Path(self.tmp.name), self.scope)
        self.owner._initialize_new_session()

    def close(self, identity, start, *, success, result):
        return self.owner._close(identity, start, success=success, result={**result,
            "request_ref": identity["request_ref"], "compatibility": identity["compatibility"],
            "classification": "RETURNED_RESPONSE_CONTRACT_ACCEPTED" if success else "RETURNED_RESPONSE_CONTRACT_REJECTED",
            "normalized_hash": canonical_hash(result)})

    def state(self, identity=None):
        return self.owner.observe(identity or self.identity)["effect_state"]

    def test_stable_identity_and_no_replay_terminal_or_unknown(self):
        from aipe_vnext_m2.production.q2_effect import operation_id
        self.assertEqual(operation_id(self.identity), operation_id(dict(reversed(list(self.identity.items())))))
        self.assertEqual("NOT_STARTED", self.state())
        start = self.owner._claim(self.identity, self.request)
        self.assertEqual("OUTCOME_UNKNOWN", self.state())
        with self.assertRaises(Q2EffectRejected): self.owner._claim(self.identity, self.request)
        self.close(self.identity, start, success=True, result={"response": "ok"})
        self.assertEqual("COMPLETED_SUCCESS", self.state())
        with self.assertRaises(Q2EffectRejected): self.owner._claim(self.identity, self.request)
        with self.assertRaises(Q2EffectRejected):
            self.close(self.identity, start, success=False, result={"response": "no"})

    def test_missing_and_legacy_store_are_never_not_started(self):
        legacy = Q2EffectOwner(Path(self.tmp.name) / "old", self.scope)
        self.assertEqual("UNVERIFIED_LEGACY", legacy.observe(self.identity)["effect_state"])
        self.owner.path.unlink()
        self.assertEqual("INVALID", self.state())
        with self.assertRaises((OSError, ValueError)): self.owner._claim(self.identity, self.request)

    def test_partial_enrollment_and_hot_journal(self):
        seal = self.owner.root / "enrolled.json"
        raw = seal.read_bytes(); seal.unlink()
        self.assertEqual("INVALID", self.state())
        seal.write_bytes(raw)
        (self.owner.root / "operations.sqlite3-journal").write_bytes(b"partial")
        self.assertEqual("INVALID", self.state())
        with self.assertRaises(Q2EffectRejected): self.owner._claim(self.identity, self.request)

    def test_symlink_and_cross_session_store(self):
        seal = self.owner.root / "enrolled.json"
        moved = Path(self.tmp.name) / "seal"; seal.rename(moved); seal.symlink_to(moved)
        self.assertEqual("INVALID", self.state())
        seal.unlink(); moved.rename(seal)
        other = Q2EffectOwner(Path(self.tmp.name), {**self.scope, "product_session_id": "OTHER"})
        self.assertEqual("INVALID", other.observe({**self.identity, "product_session_id": "OTHER"})["effect_state"])

    def test_wal_mode_rejected_before_sqlite_can_create_auxiliary_files(self):
        from contextlib import closing
        with closing(sqlite3.connect(self.owner.path)) as db:
            self.assertEqual(("wal",), db.execute("PRAGMA journal_mode=WAL").fetchone())
        self.assertFalse(list(self.owner.root.glob("operations.sqlite3-*")))
        before = {p.name:p.read_bytes() for p in self.owner.root.iterdir()}
        self.assertEqual("INVALID", self.state())
        self.assertEqual(before, {p.name:p.read_bytes() for p in self.owner.root.iterdir()})

    def test_cross_task_candidate_binding_and_operation_mismatch(self):
        self.owner._claim(self.identity, self.request)
        for field, value in [("task_id", "OTHER"), ("production_binding_hash", "9" * 64),
                             ("candidate_ref", {**self.identity["candidate_ref"], "candidate_hash": "9" * 64})]:
            with self.subTest(field=field):
                wrong = {**self.identity, field: value}
                self.assertEqual("INVALID", self.state(wrong))
                with self.assertRaises(Q2EffectRejected): self.owner._claim(wrong, self.request)

    def corrupt(self, action):
        with sqlite3.connect(self.owner.path) as db:
            db.execute("DROP TRIGGER immutable_update")
            db.execute("DROP TRIGGER immutable_delete")
            action(db)

    def test_modified_started_and_deleted_history(self):
        self.owner._claim(self.identity, self.request)
        original = self.owner.path.read_bytes()
        mutations = [lambda db: db.execute("UPDATE events SET payload='{}'"),
                     lambda db: db.execute("UPDATE events SET operation_id='OTHER'"),
                     lambda db: db.execute("DELETE FROM events")]
        for mutate in mutations:
            self.owner.path.write_bytes(original)
            self.corrupt(mutate)
            self.assertEqual("INVALID", self.state())
            with self.assertRaises((ValueError, KeyError)): self.owner._claim(self.identity, self.request)

    def test_modified_closure_and_rehashed_invalid_transition(self):
        start = self.owner._claim(self.identity, self.request)
        self.close(self.identity, start, success=True, result={"response": "ok"})
        original = self.owner.path.read_bytes()
        for kind in ("result", "start", "state", "duplicate"):
            self.owner.path.write_bytes(original)
            def mutate(db):
                event = json.loads(db.execute("SELECT payload FROM events WHERE seq=2").fetchone()[0])
                if kind == "result": event["outcome"]["result"]["response"] = "modified"
                if kind == "start": event["start_hash"] = "0" * 64
                if kind == "state": event["kind"] = "STARTED"
                if kind == "duplicate":
                    event.update(seq=3, previous=canonical_hash(event), kind="COMPLETED_FAILURE")
                    db.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                               (3,event["operation_id"],event["kind"],json.dumps(event,sort_keys=True,separators=(',',':')),canonical_hash(event)))
                    db.execute("UPDATE head SET count=3,digest=?",(canonical_hash(event),))
                else:
                    db.execute("UPDATE events SET payload=?,digest=? WHERE seq=2",
                               (json.dumps(event,sort_keys=True,separators=(',',':')),canonical_hash(event)))
                    db.execute("UPDATE head SET digest=?",(canonical_hash(event),))
            self.corrupt(mutate)
            self.assertEqual("INVALID", self.state(), kind)

    def test_durability_error_prevents_host(self):
        calls = []
        with patch("aipe_vnext_m2.production.q2_effect._sync_directory", side_effect=OSError("sync failed")):
            with self.assertRaises(Q2EffectRejected):
                self.owner.invoke(self.identity, lambda r: calls.append(r), self.request, lambda r:(r,{}))
        self.assertEqual([], calls)
        self.assertEqual("OUTCOME_UNKNOWN", self.state())

    def test_timeout_remains_unknown_and_failure_requires_return(self):
        def timeout(request): raise TimeoutError("ambiguous")
        with self.assertRaises(TimeoutError):
            self.owner.invoke(self.identity, timeout, self.request, lambda r:(r,{}))
        self.assertEqual("OUTCOME_UNKNOWN", self.state())

    def test_received_invalid_response_has_explicit_failure_closure(self):
        def reject(response): raise HostOutputContractError("INVALID", "bad response")
        with self.assertRaises(HostOutputContractError):
            self.owner.invoke(self.identity, lambda r: {"bad":True}, self.request, reject)
        self.assertEqual("COMPLETED_FAILURE", self.state())

    def test_unknown_is_scoped_to_its_operation_chain(self):
        self.owner._claim(self.identity, self.request)
        new = {**self.identity, "accepted_decision_id": "NEW", "q2_evidence_id": "NEW"}
        self.assertEqual("NOT_STARTED", self.state(new))
        self.owner._claim(new, self.request)
        self.assertEqual("OUTCOME_UNKNOWN", self.state(new))
        self.assertEqual("OUTCOME_UNKNOWN", self.state())

    def test_read_only_and_no_completion_to_started_transition(self):
        before = {p.name:p.read_bytes() for p in self.owner.root.iterdir()}
        self.owner.observe(self.identity)
        self.assertEqual(before, {p.name:p.read_bytes() for p in self.owner.root.iterdir()})
        start = self.owner._claim(self.identity, self.request)
        with sqlite3.connect(self.owner.path) as db:
            with self.assertRaises(sqlite3.IntegrityError): db.execute("DELETE FROM events")
        with self.assertRaises(Q2EffectRejected):
            self.close(self.identity, "bad-start", success=True, result={})
        self.assertEqual("OUTCOME_UNKNOWN", self.state())
