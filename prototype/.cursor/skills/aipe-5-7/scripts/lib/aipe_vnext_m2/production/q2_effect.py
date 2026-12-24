"""Local Q2 invocation owner. No authority issuance, retry or result interpretation.

The store is enrolled only by new Product Session creation. SQLite serializes
append transactions; a committed STARTED permanently consumes the automatic
invocation right, even after a crash. Readers never create/recover the store.
"""
from contextlib import closing
from copy import deepcopy
from enum import Enum
import hashlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.governance.repository_bootstrap import repository_identity


SCHEMA = "AIPE_Q2_PIPELINE_EFFECT_V2"


class Q2Operation(str, Enum):
    SYNTHESIS = "Q2_SYNTHESIS"
    SUPPORT = "Q2_SUPPORT_ASSESSMENT"
    READINESS = "Q2_STAGE_READINESS"


OPERATION = Q2Operation.SYNTHESIS.value
_REQUEST_FIELDS = {"request_ref", "compatibility", "dependency", "stage"}


def compatibility(operation):
    # Conservative implementation identity: any local semantic code change
    # requires explicit requalification, even if the wire version is unchanged.
    root = Path(__file__).resolve().parents[1]
    implementation = canonical_hash({str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                                     for p in sorted(root.rglob("*.py"))})
    wire = {Q2Operation.SYNTHESIS: "AIPE_M2_HOST_PRODUCT_DELTA_V1",
            Q2Operation.SUPPORT: "AIPE_M2_SUPPORT_ASSESSMENT_REQUEST_V1",
            Q2Operation.READINESS: "AIPE_M2_STAGE_COMPLETENESS_LOCAL_V1"}[Q2Operation(operation)]
    return {"wire_contract": wire, "input_owner": "Q2_PIPELINE_V2",
            "parser_implementation": implementation}


def bind_request(base, request, *, operation=Q2Operation.SYNTHESIS, dependency=None,
                 candidate_ref=None, stage="PRODUCT_COMPLETION"):
    operation = Q2Operation(operation)
    value = {k: deepcopy(v) for k, v in base.items() if k not in _REQUEST_FIELDS}
    value.update(operation_type=operation.value, request_ref=canonical_hash(request),
                 compatibility=compatibility(operation), dependency=deepcopy(dependency), stage=stage)
    if candidate_ref is not None:
        value["candidate_ref"] = deepcopy(candidate_ref)
    return value


def _slot(identity):
    return identity["accepted_decision_id"], identity["operation_type"]

STORE = "q2-product-effects"


class Q2EffectRejected(ValueError):
    pass


def _require(condition, code):
    if not condition:
        raise Q2EffectRejected(code)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def session_scope(workspace, repository, binding, session):
    workspace = Path(workspace).resolve()
    _require(session["workspace"] == str(workspace)
             and session["production_binding_hash"] == binding.binding_hash,
             "Q2_EFFECT_SESSION_MISMATCH")
    return {"schema_version": SCHEMA, "workspace_identity": canonical_hash(str(workspace)),
            "repository_identity": repository_identity(repository)[2],
            "candidate_id": session["candidate_id"],
            "product_session_id": session["product_session_id"],
            "production_binding_id": binding.binding_id,
            "production_binding_hash": binding.binding_hash}


def operation_identity(scope, receipt, boundary):
    """Caller supplies an already validated Formal boundary, never a new fact."""
    evidence = receipt["canonical_human_evidence"]
    decision = receipt["result"]["accepted_decision"]
    candidate = receipt["result"]["candidate"]
    context = boundary["context"]
    ref = {k: candidate[k] for k in ("candidate_id", "candidate_version", "candidate_hash")}
    _require(boundary["outcome"] == evidence["outcome"] == "ACCEPT"
             and evidence["gate_id"] == decision["gate_id"] == context["gate_id"] == "HG-Q2"
             and context["product_session_id"] == scope["product_session_id"]
             and context["production_binding_hash"] == scope["production_binding_hash"]
             and ref["candidate_id"] == scope["candidate_id"]
             and decision["formal_human_evidence_hash"] == evidence["evidence_hash"]
             and any(r.get("ref_id") == decision["decision_id"] and r.get("sha256") == decision["decision_hash"]
                     for r in candidate["decisions"]), "Q2_EFFECT_AUTHORITY_MISMATCH")
    identity = {**scope, "operation_type": OPERATION, "candidate_ref": ref,
                "task_id": context["platform_boundary"]["thread_id"],
                "platform_origin": receipt["envelope"]["observed_user_turn"]["platform_origin"],
                "q2_context_id": context["context_id"], "q2_receipt_hash": canonical_hash(receipt),
                "q2_evidence_id": evidence["evidence_id"], "q2_evidence_hash": evidence["evidence_hash"],
                "accepted_decision_id": decision["decision_id"],
                "accepted_decision_hash": decision["decision_hash"]}
    _require(all(isinstance(identity[k], str) and identity[k] for k in identity if k != "candidate_ref"),
             "Q2_EFFECT_IDENTITY_INCOMPLETE")
    return identity


def operation_id(identity):
    return "Q2_PIPELINE::" + canonical_hash(identity)


def _validate_identity(identity, scope, *, bound=False):
    fields = {"operation_type", "candidate_ref", "task_id", "platform_origin", "q2_context_id",
              "q2_receipt_hash", "q2_evidence_id", "q2_evidence_hash", "accepted_decision_id", "accepted_decision_hash"}
    _require(set(identity) == set(scope) | fields | (_REQUEST_FIELDS if bound else set())
             and identity["operation_type"] in {o.value for o in Q2Operation}
             and all(identity.get(k) == v for k, v in scope.items())
             and all(isinstance(v, str) and bool(v) for k, v in identity.items() if k not in {"candidate_ref", "compatibility", "dependency"}),
             "Q2_EFFECT_IDENTITY_MISMATCH")
    ref = identity["candidate_ref"]
    _require(set(ref) == {"candidate_id", "candidate_version", "candidate_hash"}
             and ref["candidate_id"] == scope["candidate_id"]
             and type(ref["candidate_version"]) is int and ref["candidate_version"] > 0,
             "Q2_EFFECT_CANDIDATE_INVALID")
    for digest in [ref["candidate_hash"], identity["q2_receipt_hash"], identity["q2_evidence_hash"],
                   identity["accepted_decision_hash"]]:
        _require(isinstance(digest, str) and len(digest) == 64 and set(digest) <= set("0123456789abcdef"),
                 "Q2_EFFECT_IDENTITY_DIGEST_INVALID")

    if bound:
        _require(len(identity["request_ref"]) == 64 and set(identity["request_ref"]) <= set("0123456789abcdef"),
                 "Q2_EFFECT_REQUEST_REF_INVALID")
        _require(set(identity["compatibility"]) == {"wire_contract", "input_owner", "parser_implementation"},
                 "Q2_EFFECT_COMPATIBILITY_INVALID")
        dependency = identity["dependency"]
        if identity["operation_type"] == OPERATION:
            _require(dependency is None and identity["stage"] == "PRODUCT_COMPLETION", "Q2_EFFECT_DEPENDENCY_INVALID")
        else:
            _require(isinstance(dependency, dict) and set(dependency) == {"operation_id", "result_hash"},
                     "Q2_EFFECT_DEPENDENCY_REQUIRED")



class Q2EffectOwner:
    def __init__(self, workspace, scope):
        self.root = Path(workspace) / STORE
        self.scope = dict(scope)
        self.path = self.root / "operations.sqlite3"

    def _initialize_new_session(self):
        # Only the fresh-session composition root calls this. Never upgrade a
        # missing legacy store, and never retry initialization of a partial store.
        self.root.mkdir(mode=0o700)
        _sync_directory(self.root.parent)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA fullfsync=ON")
            db.executescript("""
                CREATE TABLE enrollment (scope TEXT NOT NULL, digest TEXT NOT NULL);
                CREATE TABLE events (seq INTEGER PRIMARY KEY, operation_id TEXT NOT NULL,
                    kind TEXT NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
                    UNIQUE(operation_id, kind));
                CREATE TABLE head (count INTEGER NOT NULL, digest TEXT NOT NULL);
                CREATE TABLE requests (digest TEXT PRIMARY KEY, content TEXT NOT NULL);
                CREATE TRIGGER immutable_request_update BEFORE UPDATE ON requests
                    BEGIN SELECT RAISE(ABORT, 'immutable request'); END;
                CREATE TRIGGER immutable_request_delete BEFORE DELETE ON requests
                    BEGIN SELECT RAISE(ABORT, 'immutable request'); END;
                CREATE TRIGGER immutable_update BEFORE UPDATE ON events
                    BEGIN SELECT RAISE(ABORT, 'immutable event'); END;
                CREATE TRIGGER immutable_delete BEFORE DELETE ON events
                    BEGIN SELECT RAISE(ABORT, 'immutable event'); END;
            """)
            db.execute("INSERT INTO enrollment VALUES (?, ?)", (_json(self.scope), canonical_hash(self.scope)))
            db.execute("INSERT INTO head VALUES (0, ?)", (canonical_hash(self.scope),))
            db.commit()
        os.chmod(self.path, 0o600)
        _sync_directory(self.root)
        with (self.root / "enrolled.json").open("x") as f:
            f.write(_json({"scope": self.scope, "digest": canonical_hash(self.scope)}))
            f.flush()
            os.fsync(f.fileno())
        _sync_directory(self.root)

    def _connect(self, write=False):
        _require(self.root.exists(), "UNVERIFIED_LEGACY")
        _require(not self.root.is_symlink() and self.root.is_dir(), "Q2_EFFECT_STORE_INVALID")
        for p in (self.path, self.root / "enrolled.json"):
            mode = p.lstat()
            _require(stat.S_ISREG(mode.st_mode) and mode.st_nlink == 1, "Q2_EFFECT_STORE_INVALID")
        # A hot/torn journal is not repaired by inspection. Uncertain durability
        # is blocked instead of reading an older snapshot as NOT_STARTED.
        _require(not any(self.root.glob("operations.sqlite3-*")), "Q2_EFFECT_STORE_UNVERIFIED_JOURNAL")
        # Even mode=ro may create WAL shared-memory files. Reject unsupported
        # journal formats before SQLite is allowed to open an inspected store.
        with self.path.open("rb") as f:
            header = f.read(100)
        _require(header[:16] == b"SQLite format 3\x00" and header[18:20] == b"\x01\x01",
                 "Q2_EFFECT_STORE_MODE_INVALID")
        enrollment = json.loads((self.root / "enrolled.json").read_text())
        _require(enrollment.get("scope", {}).get("schema_version") == SCHEMA, "UNVERIFIED_LEGACY")
        _require(enrollment == {"scope": self.scope, "digest": canonical_hash(self.scope)},
                 "Q2_EFFECT_ENROLLMENT_MISMATCH")
        db = sqlite3.connect(self.path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                             uri=True, timeout=5, isolation_level=None)
        if write:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA fullfsync=ON")
        else:
            db.execute("PRAGMA query_only=ON")
        return db

    def _validated(self, db):
        _require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Q2_EFFECT_STORE_CORRUPT")
        _require(db.execute("PRAGMA journal_mode").fetchone() == ("delete",), "Q2_EFFECT_STORE_MODE_INVALID")
        _require(db.execute("SELECT * FROM enrollment").fetchall() == [(_json(self.scope), canonical_hash(self.scope))],
                 "Q2_EFFECT_SCOPE_MISMATCH")
        previous = canonical_hash(self.scope)
        operations = {}
        rows = db.execute("SELECT seq, operation_id, kind, payload, digest FROM events ORDER BY seq").fetchall()
        for expected_seq, (seq, oid, kind, raw, digest) in enumerate(rows, 1):
            event = json.loads(raw)
            identity = event["identity"]
            _validate_identity(identity, self.scope, bound=True)
            _require(seq == expected_seq and raw == _json(event) and digest == canonical_hash(event)
                     and event["previous"] == previous and event["seq"] == seq
                     and event["operation_id"] == oid == operation_id(identity)
                     and event["kind"] == kind
                     and all(identity.get(k) == v for k, v in self.scope.items())
                     and event["invocation_id"] == oid + "::STARTED"
                     and isinstance(event["recorded_at"], str) and bool(event["recorded_at"]),
                     "Q2_EFFECT_RECORD_INVALID")
            request_row = db.execute("SELECT content FROM requests WHERE digest=?", (identity["request_ref"],)).fetchone()
            _require(request_row is not None and canonical_hash(json.loads(request_row[0])) == identity["request_ref"]
                     and request_row[0] == _json(json.loads(request_row[0])), "Q2_EFFECT_REQUEST_SNAPSHOT_INVALID")
            history = operations.setdefault(oid, [])
            if kind == "STARTED":
                _require(not history and event["outcome"] is None and event["start_hash"] is None,
                         "Q2_EFFECT_TRANSITION_INVALID")
            else:
                _require(kind in {"COMPLETED_SUCCESS", "COMPLETED_FAILURE"} and len(history) == 1
                         and history[0]["kind"] == "STARTED" and identity == history[0]["identity"]
                         and event["start_hash"] == canonical_hash(history[0])
                         and event["outcome"]["result_hash"] == canonical_hash(event["outcome"]["result"]),
                         "Q2_EFFECT_CLOSURE_INVALID")
            if kind == "STARTED":
                self._dependency(operations, identity)
            else:
                result = event["outcome"]["result"]
                _require(result["request_ref"] == identity["request_ref"]
                         and result["compatibility"] == identity["compatibility"]
                         and "response" in result
                         and result["classification"] == ("RETURNED_RESPONSE_CONTRACT_ACCEPTED" if kind == "COMPLETED_SUCCESS"
                                                          else "RETURNED_RESPONSE_CONTRACT_REJECTED"),
                         "Q2_EFFECT_RESULT_BINDING_INVALID")
                if kind == "COMPLETED_SUCCESS":
                    _require(isinstance(result.get("normalized_hash"), str) and len(result["normalized_hash"]) == 64,
                             "Q2_EFFECT_NORMALIZATION_MISSING")
            history.append(event)
            previous = digest
        _require(db.execute("SELECT * FROM head").fetchall() == [(len(rows), previous)],
                 "Q2_EFFECT_HISTORY_INCOMPLETE")
        authorities = [_slot(h[0]["identity"]) for h in operations.values()]
        _require(len(authorities) == len(set(authorities)), "Q2_EFFECT_DUPLICATE_AUTHORITY")
        return operations, len(rows), previous

    def _resolve(self, operations, identity):
        if "request_ref" in identity:
            _validate_identity(identity, self.scope, bound=True)
            return identity
        _validate_identity(identity, self.scope)
        matches = [h[0]["identity"] for h in operations.values() if _slot(h[0]["identity"]) == _slot(identity)]
        _require(len(matches) <= 1, "Q2_EFFECT_OPERATION_AMBIGUOUS")
        if matches:
            resolved = matches[0]
            _require(all(resolved[k] == v for k, v in identity.items()), "Q2_EFFECT_OPERATION_IDENTITY_CONFLICT")
            return resolved
        return identity

    def observe(self, identity):
        value = {"operation_id": operation_id(identity), "identity": deepcopy(identity), "effect_state": "INVALID",
                 "integrity": "UNVERIFIED", "freshness": "UNVERIFIED", "result_ref": None,
                 "refs": [str(self.path), str(self.root / "enrolled.json")],
                 "diagnostics": [], "automatic_replay_allowed": False}
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN")
                operations, count, head = self._validated(db)
                resolved = self._resolve(operations, identity)
                oid = operation_id(resolved)
                history = operations.get(oid, [])
                _require(not any(key != oid and _slot(h[0]["identity"]) == _slot(resolved)
                                 for key, h in operations.items()), "Q2_EFFECT_OPERATION_IDENTITY_CONFLICT")
                outcome = history[-1]["outcome"] if len(history) == 2 else None
                value.update(operation_id=oid, identity=resolved,
                             effect_state=(history[-1]["kind"] if len(history) == 2 else
                                           "OUTCOME_UNKNOWN" if history else "NOT_STARTED"),
                             integrity="VERIFIED_LOCAL_OWNER_STORE", freshness="TRANSACTION_SNAPSHOT_ONLY",
                             store_revision=count, store_head=head,
                             invocation_id=history[0]["invocation_id"] if history else None,
                             outcome=outcome,
                             result_ref={"operation_id": oid, "result_hash": outcome["result_hash"]} if outcome else None)
                if "request_ref" in resolved:
                    value["compatibility_status"] = ("COMPATIBLE" if resolved["compatibility"] == compatibility(resolved["operation_type"])
                                                       else "PARSER_INCOMPATIBLE")
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
            value["effect_state"] = "UNVERIFIED_LEGACY" if str(exc) == "UNVERIFIED_LEGACY" else "INVALID"
            value["diagnostics"].append(str(exc))
        if value["effect_state"] == "OUTCOME_UNKNOWN":
            value["diagnostics"].append("HUMAN_OR_EXTERNAL_RECONCILIATION_REQUIRED")
        return value

    def observe_pipeline(self, base, current_candidate=None):
        result = {}
        try:
            with closing(self._connect()) as db:
                db.execute("BEGIN")
                operations, _, _ = self._validated(db)
                for operation in Q2Operation:
                    matches = [h[0]["identity"] for h in operations.values()
                               if _slot(h[0]["identity"]) == (base["accepted_decision_id"], operation.value)]
                    identity = matches[0] if matches else {**base, "operation_type": operation.value}
                    _require(all(identity[k] == v for k, v in base.items()
                                 if k not in _REQUEST_FIELDS | {"operation_type", "candidate_ref"}),
                             "Q2_EFFECT_OPERATION_IDENTITY_CONFLICT")
                    observation = self.observe(identity)
                    observation["input_identity"] = "BOUND" if matches else "AWAITING_EXACT_REQUEST"
                    if (matches and operation == Q2Operation.READINESS and current_candidate is not None
                            and identity["candidate_ref"] != current_candidate):
                        observation["freshness"] = "STALE_CANDIDATE"
                    result[operation.value] = observation
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
            for operation in Q2Operation:
                result[operation.value] = {"identity": {**base, "operation_type": operation.value},
                    "effect_state": "UNVERIFIED_LEGACY" if str(exc) == "UNVERIFIED_LEGACY" else "INVALID",
                    "integrity": "UNVERIFIED", "freshness": "UNVERIFIED", "result_ref": None, "diagnostics": [str(exc)]}
        return result

    def _dependency(self, operations, identity):
        operation = Q2Operation(identity["operation_type"])
        if operation == Q2Operation.SYNTHESIS:
            return
        reference = identity["dependency"]
        parent = operations.get(reference["operation_id"], [])
        expected = Q2Operation.SYNTHESIS if operation == Q2Operation.SUPPORT else Q2Operation.SUPPORT
        _require(len(parent) == 2 and parent[-1]["kind"] == "COMPLETED_SUCCESS"
                 and parent[-1]["outcome"]["result_hash"] == reference["result_hash"]
                 and _slot(parent[0]["identity"]) == (identity["accepted_decision_id"], expected.value),
                 "Q2_EFFECT_UPSTREAM_NOT_COMPLETED")
        for key in set(identity) - _REQUEST_FIELDS - {"operation_type", "candidate_ref"}:
            _require(identity[key] == parent[0]["identity"][key], "Q2_EFFECT_UPSTREAM_IDENTITY_MISMATCH")

    def downstream_identity(self, base, operation, request, *, candidate_ref=None, stage):
        operation = Q2Operation(operation)
        _require(operation != Q2Operation.SYNTHESIS, "Q2_EFFECT_DOWNSTREAM_TYPE_INVALID")
        expected = Q2Operation.SYNTHESIS if operation == Q2Operation.SUPPORT else Q2Operation.SUPPORT
        pipeline = self.observe_pipeline(base)
        upstream = pipeline[expected.value]
        _require(upstream["effect_state"] == "COMPLETED_SUCCESS"
                 and upstream.get("compatibility_status") == "COMPATIBLE", "Q2_EFFECT_UPSTREAM_NOT_COMPLETED")
        if operation == Q2Operation.SUPPORT:
            original = self.read_request(upstream["identity"])
            _require(request["proposal"] == upstream["outcome"]["result"]["response"]["proposal"]
                     and request["product_context"] == original["goal"]["product_context"]
                     and {k: request["product_context"]["candidate"][k] for k in base["candidate_ref"]} == base["candidate_ref"],
                     "Q2_EFFECT_SUPPORT_INPUT_MISMATCH")
        return bind_request(base, request, operation=operation, dependency=upstream["result_ref"],
                            candidate_ref=candidate_ref, stage=stage)

    def read_request(self, identity):
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            operations, _, _ = self._validated(db)
            identity = self._resolve(operations, identity)
            _require(operation_id(identity) in operations, "Q2_EFFECT_NOT_STARTED")
            row = db.execute("SELECT content FROM requests WHERE digest=?", (identity["request_ref"],)).fetchone()
            return json.loads(row[0])

    def _append(self, identity, kind, outcome=None, start_hash=None, request=None):
        oid = operation_id(identity)
        _validate_identity(identity, self.scope, bound=True)
        try:
            with closing(self._connect(write=True)) as db:
                db.execute("BEGIN IMMEDIATE")
                operations, count, previous = self._validated(db)
                history = operations.get(oid, [])
                if kind == "STARTED":
                    _require(not history, "Q2_EFFECT_ALREADY_CLAIMED_NO_REPLAY")
                    _require(not any(_slot(h[0]["identity"]) == _slot(identity) for h in operations.values()),
                             "Q2_EFFECT_PRIOR_OPERATION_BLOCKED")
                    self._dependency(operations, identity)
                    _require(canonical_hash(request) == identity["request_ref"], "Q2_EFFECT_REQUEST_MISMATCH")
                    _require(identity["compatibility"] == compatibility(identity["operation_type"]), "Q2_EFFECT_PARSER_INCOMPATIBLE")
                    db.execute("INSERT OR IGNORE INTO requests VALUES (?, ?)", (identity["request_ref"], _json(request)))
                    _require(db.execute("SELECT content FROM requests WHERE digest=?", (identity["request_ref"],)).fetchone() == (_json(request),),
                             "Q2_EFFECT_REQUEST_COLLISION")
                else:
                    _require(kind in {"COMPLETED_SUCCESS", "COMPLETED_FAILURE"} and len(history) == 1
                             and canonical_hash(history[0]) == start_hash, "Q2_EFFECT_CLOSURE_CONFLICT")
                event = {"seq": count + 1, "previous": previous, "operation_id": oid, "identity": identity,
                         "invocation_id": oid + "::STARTED", "kind": kind, "start_hash": start_hash,
                         "recorded_at": datetime.now(timezone.utc).isoformat(), "outcome": outcome}
                digest = canonical_hash(event)
                db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)", (count + 1, oid, kind, _json(event), digest))
                db.execute("UPDATE head SET count=?, digest=?", (count + 1, digest))
                db.commit()
            _sync_directory(self.root)
            return digest
        except (OSError, sqlite3.Error) as exc:
            raise Q2EffectRejected("Q2_EFFECT_DURABILITY_UNVERIFIED:" + str(exc)) from exc

    def _claim(self, identity, request):
        return self._append(identity, "STARTED", request=request)

    def _close(self, identity, start_hash, *, success, result):
        return self._append(identity, "COMPLETED_SUCCESS" if success else "COMPLETED_FAILURE",
                            {"result": result, "result_hash": canonical_hash(result)}, start_hash)

    def _execute(self, identity, host, request, dispatch):
        request = deepcopy(request)
        start_hash = self._claim(identity, request)
        response = host(deepcopy(request))
        # A raised Host exception has no trustworthy returned outcome.
        result = {"request_hash": request.get("request_hash", canonical_hash(request)),
                  "request_ref": identity["request_ref"], "response": deepcopy(response),
                  "compatibility": identity["compatibility"]}
        try:
            parsed = dispatch(deepcopy(response))
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            self._close(identity, start_hash, success=False,
                        result={**result, "classification": "RETURNED_RESPONSE_CONTRACT_REJECTED", "diagnostic": str(exc)})
            raise
        self._close(identity, start_hash, success=True,
                    result={**result, "classification": "RETURNED_RESPONSE_CONTRACT_ACCEPTED",
                            "normalized_hash": canonical_hash(parsed)})
        return parsed

    def invoke(self, identity, host, request, dispatch):
        """Synthesis cannot be invoked again, including after a successful result."""
        identity = bind_request(identity, request)
        return self._execute(identity, host, request, dispatch)

    def assess(self, identity, host, request, dispatch):
        """Exact assessment result reuse only; no Candidate/receipt/Q3 recovery."""
        observed = self.observe(identity)
        if observed["effect_state"] == "COMPLETED_SUCCESS":
            _require(observed.get("compatibility_status") == "COMPATIBLE", "Q2_EFFECT_PARSER_INCOMPATIBLE")
            _require(self.read_request(identity) == request, "Q2_EFFECT_REQUEST_MISMATCH")
            result = observed["outcome"]["result"]
            parsed = dispatch(deepcopy(result["response"]))
            _require(canonical_hash(parsed) == result["normalized_hash"], "Q2_EFFECT_NORMALIZATION_MISMATCH")
        else:
            _require(observed["effect_state"] == "NOT_STARTED", "Q2_EFFECT_ALREADY_CLAIMED_NO_REPLAY")
            parsed = self._execute(identity, host, request, dispatch)
            observed = self.observe(identity)
        return parsed, observed["result_ref"]


def owner_for_runtime(runtime):
    session = json.loads((runtime.workspace / "human-decisions/session.json").read_text())
    return Q2EffectOwner(runtime.workspace, session_scope(runtime.workspace, runtime.repository,
                                                         runtime.production_binding, session))


def completion_effect(runtime, authorization):
    from aipe_vnext_m2.gates.transaction_completeness import validated_formal_boundaries
    owner = owner_for_runtime(runtime)
    matches = []
    for path, boundary in validated_formal_boundaries(runtime):
        if boundary["context"]["gate_id"] == "HG-Q2" and boundary["outcome"] == "ACCEPT":
            receipt = json.loads(path.read_text())
            if receipt["canonical_human_evidence"]["evidence_hash"] == authorization.q2_human_evidence_hash:
                matches.append(operation_identity(owner.scope, receipt, boundary))
    _require(len(matches) == 1, "Q2_EFFECT_AUTHORITY_MISSING_OR_AMBIGUOUS")
    identity = matches[0]
    _require(identity["candidate_ref"] == dict(authorization.authorized_candidate_ref)
             and identity["accepted_decision_id"] == authorization.accepted_decision_id
             and identity["accepted_decision_hash"] == authorization.accepted_decision_hash,
             "Q2_EFFECT_AUTHORIZATION_MISMATCH")
    return owner, identity
