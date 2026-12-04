"""Inspect Q4_ENABLED persisted authority without constructing a live runtime.

All acceptance checks are diagnostic. Live platform provenance, Host binding and
execution authorization still belong to the existing execution entry points.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import stat
from types import SimpleNamespace
from typing import Any, Callable

import yaml

from aipe_vnext_m1.contracts.validator import ContractValidator
from aipe_vnext_m1.persistence import (
    HumanResponseStore, HumanGateCommitStore, HumanGateStore, SnapshotStore,
    ImmutableResultStore, EventStore, EvidenceStore,
)
from aipe_vnext_m2.completion.canonicalization import CanonicalBaselineRepository
from aipe_vnext_m2.gates.contracts import canonical_hash, validate_packet_integrity
from aipe_vnext_m2.gates.transaction_completeness import (
    discover_formal_transactions, inspect_persisted_formal_boundaries,
)
from aipe_vnext_m2.governance.runtime_activation import (
    validate_production_quick_binding, resolve_active_production_quick_binding,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.product.errors import CandidateError


@dataclass(frozen=True)
class RuntimeAuthorityInspection:
    """Immutable JSON value, not a runtime object or resumable capability.

    to_dict returns a detached value; callers may cache it only as diagnostics.
    """
    payload_json: str

    def to_dict(self) -> dict[str, Any]:
        return json.loads(self.payload_json)


class _Issue(ValueError):
    def __init__(self, code: str, status: str = "INCONSISTENT"):
        self.code, self.status = code, status
        super().__init__(code)


def _require(ok: bool, code: str, status: str = "INCONSISTENT") -> None:
    if not ok:
        raise _Issue(code, status)


def _tree(root: Path) -> dict[str, str]:
    """Include directories to detect even empty temporary-directory mutations."""
    result = {}
    _require(root.is_dir(), "WORKSPACE_MISSING", "INCOMPLETE")
    # Ignore only the original assessment writer's fixed in-flight image and
    # its previously absent control directory. Other files/directories remain inputs.
    import sys
    module=sys.modules.get('aipe_vnext_m2.production.context_qualification')
    marker=module._ASSESSMENT_EMISSION.get() if module is not None else None
    from aipe_vnext_m2.kernel.protected_paths import _PREPARED_TEMPORARY
    temporary=_PREPARED_TEMPORARY.get()
    ignored=set()
    if marker is not None and temporary is not None:
        target=Path(marker['path'])
        if temporary.parent==target.parent and temporary.is_file() and hashlib.sha256(temporary.read_bytes()).hexdigest()==marker['sha256']:
            ignored.add(temporary)
            ignored.update(Path(value) for value in marker['new_directories'] if Path(value)==target.parent)
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        _require(not stat.S_ISLNK(mode), "SYMLINK_AUTHORITY_UNSUPPORTED", "UNSUPPORTED")
        _require(stat.S_ISREG(mode) or stat.S_ISDIR(mode), "SPECIAL_FILE_UNSUPPORTED", "UNSUPPORTED")
        if path in ignored:continue
        result[path.relative_to(root).as_posix()] = (
            hashlib.sha256(path.read_bytes()).hexdigest() if stat.S_ISREG(mode) else "DIRECTORY")
    return result


def _owner(ref: str) -> str | None:
    for prefix, owner in (
        ("candidate-repository/", "CANDIDATE"), ("accepted-decisions/", "ACCEPTED_HUMAN_FACT"),
        ("human-decisions/formal-state.json", "FORMAL_LIFECYCLE"),
        ("human-decisions/working.json", "WORKING_CONTEXT"),
        ("human-decisions/", "HUMAN_DECISION"), ("canonical-product/", "CANONICAL_BASELINE"),
        ("formal-gate-runtime/runtime-snapshot.yaml", "RUNTIME_SNAPSHOT"),
        ("formal-gate-runtime/results/", "IMMUTABLE_RESULT"),
        ("formal-gate-runtime/evidence/", "EVIDENCE"),
        ("formal-gate-runtime/", "GATE_EXECUTION"),
    ):
        if ref.startswith(prefix):
            return owner
    return None


class _Inspection:
    def __init__(self, workspace: Path, candidate_id: str, binding: Any, continuity_ref=None):
        self.root = workspace
        self.candidate_id = candidate_id
        self.binding = binding
        self.continuity_ref = continuity_ref
        self.sources: list[dict] = []
        self.diagnostics: list[dict] = []
        self.checks: dict[str, str] = {}
        self.identity = {"workspace": str(workspace), "workspace_identity": canonical_hash(str(workspace)),
                         "requested_candidate_id": candidate_id}
        self.transactions: list[dict] = []
        self.decision_facts: list[dict] = []
        self.review_contexts: list[dict] = []
        self.q2_pipeline_effects = {}
        self.q2_candidate_commit_state = {'state': 'UNKNOWN', 'blockers': ['NOT_OBSERVED']}
        self.q2_completion_evidence_state = {'state': 'NOT_APPLICABLE', 'blockers': []}
        self.q3_presentation_state = {'state': 'UNVERIFIED', 'diagnostics': ['NOT_OBSERVED']}
        self.q2_effect = {"effect_state": "UNVERIFIED", "integrity": "UNVERIFIED",
                          "freshness": "UNVERIFIED", "operation_id": None, "refs": [],
                          "diagnostics": ["Q2_AUTHORITY_NOT_VALIDATED"], "automatic_replay_allowed": False}
        self.capabilities = {"completion_authorization": "NOT_OBSERVED", "host": "NOT_INSPECTED",
                             "live_platform_provenance": "NOT_REVALIDATED"}
        self.validator = ContractValidator(Path(__file__).resolve().parents[4] / "contracts/schemas")

    def check(self, name: str, fn: Callable[[], Any]) -> Any:
        try:
            value = fn()
            self.checks[name] = "COMPLETE"
            return value
        except (_Issue, OSError, ValueError, TypeError, KeyError, AttributeError,
                CandidateError, RuntimeError, IndexError, yaml.YAMLError) as exc:
            status = exc.status if isinstance(exc, _Issue) else (
                "INCOMPLETE" if isinstance(exc, FileNotFoundError) or
                "RECOVERY_REQUIRED:MISSING" in str(exc) else "INCONSISTENT")
            code = exc.code if isinstance(exc, _Issue) else (
                getattr(exc, "code", None) or type(exc).__name__)
            self.checks[name] = status
            self.diagnostics.append({"check": name, "status": status, "code": code,
                                     "detail": str(exc)})
            return None

    def path(self, value: str | Path) -> Path:
        p = Path(value)
        p = p if p.is_absolute() else self.root / p
        _require(p.resolve().is_relative_to(self.root), "CROSS_PROJECT_REF")
        for parent in (p, *p.parents):
            if parent == self.root.parent:
                break
            _require(not parent.is_symlink(), "SYMLINK_AUTHORITY_UNSUPPORTED", "UNSUPPORTED")
        return p

    def binding_consumption(self, historical_hash):
        if historical_hash == self.binding.binding_hash:
            return True
        if self.continuity_ref is None:
            return False
        from aipe_vnext_m2.production.context_qualification import verify_binding_continuity
        relation=verify_binding_continuity(self.root,self.continuity_ref,'facts')
        return relation['proposal']['new_binding'] == self.binding.descriptor() and \
            relation['proposal']['old_binding']['binding_hash'] == historical_hash

    def read(self, value: str | Path) -> dict:
        p = self.path(value)
        data = json.loads(p.read_text()) if p.suffix == ".json" else yaml.safe_load(p.read_text())
        _require(isinstance(data, dict), "MALFORMED_AUTHORITY_OBJECT")
        return data

    def schema(self, schema: str, value: dict) -> None:
        result = self.validator.validate(schema, value)
        _require(result.valid, schema + ":" + ";".join(result.findings))

    def preflight(self, manifest: dict) -> None:
        # Existing store readers accept machine IDs as path components. Constrain
        # those components before calling shared validators on untrusted records.
        def safe(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key in {"candidate_id", "response_id", "gate_id", "context_id", "execution_id"}:
                        _require(isinstance(item, str) and item and "/" not in item and "\\" not in item
                                 and item not in {".", ".."}, "UNSAFE_MACHINE_ID")
                    if key == "record_ref":
                        _require(isinstance(item, str) and not Path(item).is_absolute()
                                 and ".." not in Path(item).parts, "CROSS_PROJECT_REF")
                    safe(item)
            elif isinstance(value, list):
                for item in value:
                    safe(item)
        for ref, digest in manifest.items():
            if digest == "DIRECTORY" or _owner(ref) is None:
                continue
            self.sources.append({"source_type": _owner(ref), "ref": str(self.root / ref),
                                 "sha256": digest, "validation_status": "UNKNOWN",
                                 "role": "PERSISTED_INPUT", "applicability": "INVENTORY_ONLY",
                                 "issues": []})
            # Staging/orphan files must remain untouched; do not interpret them.
            if "/.staging/" not in ref and Path(ref).suffix in {".json", ".yaml"}:
                safe(self.read(ref))

    def binding_identity(self):
        b = validate_production_quick_binding(self.binding)
        active = resolve_active_production_quick_binding()
        _require(active.descriptor() == b.descriptor(), "PRODUCTION_BINDING_NOT_ACTIVE")
        self.identity["production_binding"] = b.descriptor()
        self.sources.append({"source_type": "PRODUCTION_BINDING", "ref": b.binding_id,
                             "sha256": b.binding_hash, "validation_status": "COMPLETE",
                             "role": "RUNTIME_IDENTITY", "applicability": "ACTIVE", "issues": []})

    def candidate(self, expected: dict | None):
        self.repo = CandidateRepository(self.root / "candidate-repository",
                                       PathWritePolicy.create((self.root,), ()), read_only=True)
        self.q2_candidate_commit_state = self.repo.observe_recovery(self.candidate_id)
        q2_observation = self.q2_candidate_commit_state
        q2_observation['scope'] = 'Q2_PRODUCT_COMPLETION'
        if not q2_observation['blockers']:
            q2_versions = []
            for row in q2_observation['versions']:
                delta = self.repo.load_delta(self.candidate_id, row['receipt']['delta_id'])
                if delta['producer_identity'] == 'AGENT_LED_PRODUCT_COMPLETION' and delta.get('maturity_transition') == {
                    'from': 'DIRECTION_ACCEPTED', 'to': 'FULL_PRODUCT_CANDIDATE', 'authorization': 'FORMAL_COMPLETION_RECEIPT'}:
                    q2_versions.append(row)
            q2_observation['versions'] = q2_versions
            if not q2_observation['pending']:
                q2_observation['state'] = q2_versions[-1]['state'] if q2_versions else 'NOT_COMMITTED'
            q2_observation['refs'] = [r['ref'] for r in q2_versions + q2_observation['pending']]
        c = self.repo.read(self.candidate_id)
        if c['maturity'] == 'FULL_PRODUCT_CANDIDATE':
            from aipe_vnext_m2.completion.runner import ProductCompletionRunner
            self.q2_completion_evidence_state = ProductCompletionRunner(self.repo).observe_q2_completion_evidence(self.candidate_id, self.binding)
            self.q2_completion_evidence_state.pop('expected', None)
        _require(self.binding_consumption(c["metadata"].get("runtime_binding_hash")),
                 "CANDIDATE_PRODUCTION_BINDING_MISMATCH")
        _require(c["metadata"].get("lifecycle_policy") == "Q4_ENABLED",
                 "UNSUPPORTED_LIFECYCLE", "UNSUPPORTED")
        ref = {k: c[k] for k in ("candidate_id", "candidate_version", "candidate_hash")}
        _require(expected is None or expected == ref, "EXPECTED_CURRENT_IDENTITY_MISMATCH")
        self.identity["candidate"] = ref
        self.identity["maturity"] = c["maturity"]
        self.current = c
        from aipe_vnext_m2.production.execution_admission import admission_pending_recovery
        admitted_pending = admission_pending_recovery(self.root, self.candidate_id, q2_observation)
        if admitted_pending is not None:
            q2_observation['admission_pending_transaction'] = 'VERIFIED_NOT_CURRENT_NO_PROGRESSION_AUTHORITY'
        # Recovery artifacts are diagnosed, never cleaned up.
        staging = self.repo.root / ".staging"
        if staging.exists() and any(p != admitted_pending for p in staging.iterdir()):
            raise _Issue("REPOSITORY_STAGING_REQUIRES_RECOVERY", "INCOMPLETE")
        versions = self.repo.root / self.candidate_id / "versions"
        if any(p != admitted_pending and p.is_dir() and p.name.isdigit() and int(p.name) > c["candidate_version"] for p in versions.iterdir()):
            raise _Issue("ORPHAN_VERSION_REQUIRES_RECOVERY", "INCOMPLETE")
        return c

    def support(self):
        from aipe_vnext_m2.production.support import validate_persisted_support_record, _unsealed
        from aipe_vnext_m2.governance.repository_bootstrap import repository_identity
        identity = repository_identity(self.repo)[2]
        for version in range(2, self.current["candidate_version"] + 1):
            c = self.repo.read(self.candidate_id, version)
            delta = self.repo.load_delta(self.candidate_id, c["committed_delta_id"])
            refs = [x["support_assessment_ref"] for x in delta.get("claim_provenance", [])]
            if "narrative_context" in delta:
                refs.append(delta["narrative_support_ref"])
            for ref in refs:
                digest = ref["sha256"]
                _require(isinstance(digest, str) and len(digest) == 64 and
                         all(ch in "0123456789abcdef" for ch in digest), "INVALID_SUPPORT_REF")
                record = self.read(self.repo.root / ".support" / (digest + ".json"))
                validate_persisted_support_record(record, digest)
                _require(record["repository_identity"] == identity and record["request"]["delta"] == _unsealed(delta)
                         and record["request"]["product_context"]["candidate"] == self.repo.read(self.candidate_id, version - 1),
                         "SUPPORT_PERSISTED_CONTEXT_MISMATCH")

    def session(self):
        value = self.read("human-decisions/session.json")
        _require(value.get("candidate_id") == self.candidate_id and value.get("workspace") == str(self.root)
                 and self.binding_consumption(value.get("production_binding_hash")),
                 "PRODUCT_SESSION_BINDING_MISMATCH")
        _require(isinstance(value.get("product_session_id"), str) and bool(value["product_session_id"]),
                 "PRODUCT_SESSION_ID_MISSING")
        self.identity["product_session_id"] = value["product_session_id"]
        root = self.root / "formal-gate-runtime"
        self.view = SimpleNamespace(
            repository=self.repo, candidate_id=self.candidate_id, production_binding=self.binding,
            workspace=self.root,binding_continuity_ref=self.continuity_ref,
            human_decision_port=SimpleNamespace(root=self.root / "human-decisions",
                                               _session=lambda: value["product_session_id"]),
            dispatcher=SimpleNamespace(human_responses=HumanResponseStore(root),
                                       human_gate_commits=HumanGateCommitStore(root)))
        return value

    def human_transactions(self):
        discovered = discover_formal_transactions(self.view)
        # Enumerating journals independently prevents deleting a context/response
        # pair from hiding a committed transaction.
        for p in sorted(self.view.dispatcher.human_gate_commits.root.glob("*/source-revision-*.yaml")):
            j = self.read(p)
            gate_path = HumanGateStore(self.root / "formal-gate-runtime").root / j["gate_id"] / ("revision-" + str(j["source_gate_revision"]) + ".yaml")
            _require(self.read(gate_path) == j["source_gate"], "GATE_JOURNAL_SOURCE_MISMATCH")
            _require((gate_path.parent / "current.yaml").is_file(), "GATE_POINTER_MISSING", "INCOMPLETE")
            _require(any(t["context"]["gate_id"] == j["gate_id"] and
                         t["context"]["source_gate_revision"] == j["source_gate_revision"] for t in discovered),
                     "UNDISCOVERED_HUMAN_JOURNAL")
        boundaries = inspect_persisted_formal_boundaries(self.view)
        self.boundaries = {p: b for p, b in boundaries}
        from aipe_vnext_m2.gates.governance_decision import validate_all
        governance = validate_all(self.view)
        for p in sorted((self.root / "human-decisions/receipts").glob("*.json")):
            r = self.read(p)
            status = r.get("status")
            _require(status in {"PROCESSING", "EVIDENCE_ISSUED", "APPLIED"}, "UNKNOWN_RECEIPT_STATUS")
            from aipe_vnext_m2.production.execution_admission import admission_pending_receipt
            if admission_pending_receipt(self.root,p,r):
                self.admission_pending_input={'ref':str(p),'status':'EVIDENCE_ISSUED_NOT_APPLIED'}
                continue
            self.transactions.append({"ref": str(p), "persisted_status": status,
                                      "status": "COMPLETE" if p in self.boundaries or p in governance else "INCOMPLETE"})
            _require(status == "APPLIED", "HUMAN_DECISION_RECOVERY_REQUIRED:" + status, "INCOMPLETE")
        # Reuse closed receipt validation above; expose values within the same
        # stable-read window so consumers never rediscover or reread authority.
        for p in list(self.boundaries)+list(governance):
            receipt = self.read(p)
            self.review_contexts.append({"receipt_ref": str(p),
                "context": receipt["envelope"]["decision_context"]})
            event = receipt["result"].get("durable_decision")
            if event is not None:
                self.decision_facts.append({"receipt_ref": str(p), "event": event})
        for t in discovered:
            if t["status"] == "PENDING":
                journal = self.view.dispatcher.human_gate_commits.load(
                    t["context"]["gate_id"], t["context"]["source_gate_revision"])
                _require(journal is None or journal.get("status") == "COMMITTED",
                         "PREPARED_HUMAN_TRANSACTION", "INCOMPLETE")
        return boundaries

    def accepted(self):
        receipts = [self.read(p) for p in self.boundaries]
        for ref in self.current["decisions"]:
            if ref["ref_type"] != "ACCEPTED_DECISION":
                continue
            d = self.read("accepted-decisions/" + ref["ref_id"] + ".json")
            _require(d["decision_hash"] == ref["sha256"] == canonical_hash(
                {k: v for k, v in d.items() if k != "decision_hash"}), "ACCEPTED_FACT_HASH_MISMATCH")
            matches = [r for r in receipts if r["canonical_human_evidence"]["response_id"] == d["decision_id"]]
            _require(len(matches) == 1, "ACCEPTED_FACT_RECEIPT_MISSING", "INCOMPLETE")
            r = matches[0]; e = r["canonical_human_evidence"]
            _require(e["outcome"] == "ACCEPT" and e["gate_id"] == d["gate_id"]
                     and e["candidate_ref"] == d["candidate_ref"]
                     and e["evidence_hash"] == d["formal_human_evidence_hash"]
                     and r["result"].get("accepted_decision") == d, "ACCEPTED_FACT_LINEAGE_MISMATCH")
            version = d["candidate_ref"]["candidate_version"] + 1
            committed = self.repo.read(self.candidate_id, version)
            delta = self.repo.load_delta(self.candidate_id, committed["committed_delta_id"])
            _require(ref in delta.get("decision_additions", []) and
                     delta["producer_identity"] == "CANONICAL_FORMAL_GATE_RUNTIME", "ACCEPTED_FACT_COMMIT_MISMATCH")
        # APPLIED is not proof that a claimed application actually exists.
        for r in receipts:
            e = r["canonical_human_evidence"]
            result = r["result"]
            if "candidate" in result:
                c = result["candidate"]
                _require(c == self.repo.read(self.candidate_id, c["candidate_version"]), "APPLIED_CANDIDATE_MISMATCH")
            if e["outcome"] == "ACCEPT" and e["gate_id"] in {"HG-Q1", "HG-Q2"}:
                d = result["accepted_decision"]
                _require(any(x.get("ref_id") == d["decision_id"] and x.get("sha256") == d["decision_hash"]
                             for x in self.current["decisions"]), "APPLIED_DECISION_NOT_COMMITTED")

    def q2_effect_boundary(self):
        from aipe_vnext_m2.production.q2_effect import Q2EffectOwner, session_scope, operation_identity
        applicable=[(path,boundary) for path,boundary in self.boundaries.items()
                    if boundary['context']['gate_id']=='HG-Q2' and boundary['outcome']=='ACCEPT']
        if not applicable:
            self.q2_effect={**self.q2_effect,'effect_state':'NOT_APPLICABLE',
                            'diagnostics':['NO_ACCEPTED_Q2_OPERATION']}
            return
        observed_binding=self.binding
        if self.continuity_ref is not None:
            from aipe_vnext_m2.production.context_qualification import verify_binding_continuity
            relation=verify_binding_continuity(self.root,self.continuity_ref,'facts')
            observed_binding=SimpleNamespace(**relation['proposal']['old_binding'])
            self.q2_effect['current_effect_authority']=False
        scope=session_scope(self.root,self.repo,observed_binding,self.read('human-decisions/session.json'))
        identities=[operation_identity(scope,self.read(path),boundary) for path,boundary in applicable]
        # Candidate version is formal lineage, not filesystem or transcript order.
        identity = max(identities, key=lambda i: i["candidate_ref"]["candidate_version"])
        owner = Q2EffectOwner(self.root, scope)
        self.q2_effect = owner.observe(identity)
        self.q2_pipeline_effects = owner.observe_pipeline(identity,
            {k: self.current[k] for k in ('candidate_id', 'candidate_version', 'candidate_hash')})
        self.q2_effect["authority_validation"] = "PERSISTED_FORMAL_CLOSURE_ONLY"

    def formal(self):
        if not (self.root / "human-decisions/formal-state.json").exists():
            _require(self.current["maturity"] == "FORMING" and not self.boundaries
                     and not list((self.root / "formal-gate-runtime/human/gates").glob("*/current.yaml")),
                     "FORMAL_STATE_MISSING", "INCOMPLETE")
            self.identity["lifecycle_identity"] = "NOT_YET_OPENED"
            return {}
        f = self.read("human-decisions/formal-state.json")
        _require(f["candidate_id"] == self.candidate_id and self.binding_consumption(f["binding_hash"]),
                 "FORMAL_SESSION_BINDING_MISMATCH")
        life = f["lifecycle"]
        _require(life.get("policy") == "Q4_ENABLED", "UNSUPPORTED_LIFECYCLE", "UNSUPPORTED")
        self.identity["lifecycle_identity"] = canonical_hash(life)
        self.formal_state = f
        for gate, packet in sorted(f["packets"].items()):
            _require(validate_packet_integrity(packet) and packet["gate_id"] == gate, "PACKET_INTEGRITY_INVALID")
            ref = packet["candidate_ref"]
            c = self.repo.read(self.candidate_id, ref["candidate_version"])
            _require(ref == {k: c[k] for k in ref}, "PACKET_CROSS_PROJECT_OR_VERSION")
        fact = life.get("q3_acceptance")
        q3_receipts = [self.read(p) for p in self.boundaries
                       if self.read(p)["canonical_human_evidence"]["gate_id"] == "HG-Q3"
                       and self.read(p)["canonical_human_evidence"]["outcome"] == "ACCEPT"]
        _require(not q3_receipts or fact is not None, "Q3_ACCEPTED_FACT_MISSING", "INCOMPLETE")
        if fact:
            d, e = fact["decision"], fact["evidence"]
            _require(d["decision_hash"] == canonical_hash({k:v for k,v in d.items() if k != "decision_hash"}),
                     "Q3_DECISION_HASH_INVALID")
            c = self.repo.read(self.candidate_id, d["candidate_ref"]["candidate_version"])
            _require(fact["accepted_definition"] == c and d["accepted_definition_hash"] == canonical_hash(c),
                     "Q3_DEFINITION_MISMATCH")
            matches = [self.read(p) for p in self.boundaries if self.read(p)["canonical_human_evidence"] == e]
            _require(len(matches) == 1 and matches[0]["result"].get("accepted_decision") == d
                     and e["outcome"] == "ACCEPT" and e["gate_id"] == "HG-Q3",
                     "Q3_ACCEPTANCE_RECEIPT_MISMATCH")
        return f

    def working(self):
        path = self.root / "human-decisions/working.json"
        if not path.exists():
            return
        w = self.read(path)
        _require(w["working_hash"] == canonical_hash({k:v for k,v in w.items() if k != "working_hash"})
                 and w["candidate_id"] == self.candidate_id
                 and w["product_session_id"] == self.identity["product_session_id"], "WORKING_CONTEXT_BINDING_INVALID")
        # Control provenance reconstruction requires the platform; do not claim it.
        if w.get("control_events"):
            raise _Issue("CONTROL_PLATFORM_REVALIDATION_UNSUPPORTED", "UNSUPPORTED")

    def canonical(self):
        identities = []
        root = self.root / "canonical-product"
        for path in sorted((root / "canonical-baselines").glob("*.json")):
            b = CanonicalBaselineRepository.validate_baseline(self.read(path))
            _require(b.get("lifecycle_policy") == "Q4_ENABLED", "UNSUPPORTED_CANONICAL_LIFECYCLE", "UNSUPPORTED")
            ref = b["source_candidate_ref"]
            c = self.repo.read(self.candidate_id, ref["candidate_version"])
            _require(ref == {k:c[k] for k in ref} and path.stem == b["canonical_baseline_id"], "CANONICAL_IDENTITY_MISMATCH")
            d = self.read(root / ("q4-" + canonical_hash(b["hg_q4_gate_decision_id"]) + ".json"))
            _require(d["decision_hash"] == b["hg_q4_gate_decision_hash"] == canonical_hash(
                {k:v for k,v in d.items() if k != "decision_hash"}), "Q4_DECISION_HASH_MISMATCH")
            matches = [self.read(p) for p in self.boundaries if self.read(p)["canonical_human_evidence"]["response_id"] == d["decision_id"]]
            _require(len(matches) == 1 and matches[0]["result"].get("baseline") == b
                     and matches[0]["result"].get("accepted_decision") == d,
                     "Q4_BASELINE_RECEIPT_MISMATCH")
            prototype = b["accepted_prototype"]
            self.path(prototype["artifact_root"])
            from aipe_vnext_m2.prototype.lifecycle import _files
            _require(_files(Path(prototype["artifact_root"])) == prototype["files"], "ACCEPTED_PROTOTYPE_STALE")
            identities.append({"ref": str(path), "id": b["canonical_baseline_id"], "hash": b["baseline_hash"]})
        self.identity["canonical_baselines"] = identities
        for p in self.boundaries:
            r = self.read(p)
            if r["canonical_human_evidence"]["gate_id"] == "HG-Q4" and r["canonical_human_evidence"]["outcome"] == "ACCEPT":
                _require(any(b["id"] == r["result"]["baseline"]["canonical_baseline_id"] for b in identities),
                         "Q4_CANONICAL_BASELINE_MISSING", "INCOMPLETE")

    def progress(self):
        root = self.root / "formal-gate-runtime"
        gates = HumanGateStore(root)
        self.identity["current_gates"] = []
        for directory in sorted(gates.root.iterdir()) if gates.root.exists() else ():
            _require(directory.is_dir(), "GATE_STORE_LAYOUT_INVALID")
            current = gates.load(directory.name)
            _require(current is not None, "GATE_POINTER_MISSING", "INCOMPLETE")
            revisions = {}
            for p in sorted(directory.glob("revision-*.yaml")):
                gate = self.read(p)
                self.schema("AIPE_HUMAN_GATE_V1", gate)
                _require(gate["gate_id"] == directory.name and p.name == "revision-" + str(gate["revision"]) + ".yaml",
                         "GATE_REVISION_IDENTITY_MISMATCH")
                revisions[gate["revision"]] = gate
            _require(revisions and current == revisions[max(revisions)] and
                     set(revisions) == set(range(1, max(revisions) + 1)), "GATE_CURRENT_REVISION_STALE")
            for journal_path in sorted((HumanGateCommitStore(root).root / directory.name).glob("source-revision-*.yaml")):
                journal = self.read(journal_path)
                _require(revisions.get(journal["source_gate_revision"]) == journal["source_gate"],
                         "GATE_JOURNAL_SOURCE_MISMATCH")
            self.identity["current_gates"].append({
                "gate_id": current["gate_id"], "revision": current["revision"],
                "status": current["status"], "sha256": canonical_hash(current),
                "ref": str(directory / "current.yaml")})
        contexts = {}
        for p in sorted((root / "contexts").glob("*.yaml")):
            c = self.read(p)
            _require(c["project_id"] == self.candidate_id and c["project_root"] == str(self.root)
                     and self.binding_consumption(c["authorization_ref"]), "EXECUTION_CONTEXT_CROSS_PROJECT")
            contexts[c["execution_id"]] = c
        results = ImmutableResultStore(root)
        for p in sorted(results.root.glob("*/attempt-*.yaml")):
            value = self.read(p)
            self.schema("AIPE_NODE_RESULT_V1", value)
            c = contexts[value["execution_id"]]
            attempt = int(p.stem.removeprefix("attempt-"))
            _require(p.parent.name == c["execution_id"] and attempt == c["attempt"]
                     and value["node_id"] == c["current_node"] and value["input_hashes"] == c["input_hashes"],
                     "IMMUTABLE_RESULT_CONTEXT_MISMATCH")
            _require(results.load(c["execution_id"], attempt) == value, "IMMUTABLE_RESULT_MISMATCH")
        snapshot = SnapshotStore(root).load()
        if snapshot:
            self.schema("AIPE_RUNTIME_SNAPSHOT_V1", snapshot)
            matching_events = [e for e in EventStore(root).list()
                               if e.get("execution_id") == snapshot["execution_id"]
                               and e.get("graph_id") == snapshot["graph_id"]
                               and e.get("node_id") == snapshot["current_node"]]
            _require(snapshot["execution_id"] in contexts or matching_events or snapshot.get("human_response_ref"),
                     "SNAPSHOT_EXECUTION_STALE")
            if snapshot["execution_id"] in contexts:
                c = contexts[snapshot["execution_id"]]
                _require(snapshot["graph_id"] == c["graph_id"] and snapshot["current_node"] == c["current_node"],
                         "SNAPSHOT_CONTEXT_STALE")
            if snapshot.get("human_response_ref"):
                matches = [self.read(p) for p in self.view.dispatcher.human_gate_commits.root.glob("*/source-revision-*.yaml")
                           if self.read(p)["response"]["response_id"] == snapshot["human_response_ref"]]
                _require(len(matches) == 1, "SNAPSHOT_RESPONSE_STALE")
                journal = matches[0]
                from aipe_vnext_m1.runtime.context import ExecutionContext
                frozen = journal["context"]
                expected = ExecutionContext.create(project_id=frozen["project_id"], profile=frozen["profile"],
                    graph_id=frozen["graph_id"], graph_version=frozen["graph_version"],
                    node_id=journal["target_node"], attempt=0, project_root=str(self.root),
                    input_refs=(), input_hashes=journal["source_gate"]["candidate_hashes"])
                _require(expected.execution_id == snapshot["execution_id"] and
                         journal["target_node"] == snapshot["current_node"], "SNAPSHOT_RESPONSE_STALE")
            # A suspended gate pins its reviewed version, which may be historical
            # after an ACCEPT; compare to its own context rather than current mtime.
            if snapshot.get("suspended_gate_ref"):
                gate = HumanGateStore(root).load(snapshot["suspended_gate_ref"])
                _require(gate and gate["suspended_execution_id"] == snapshot["execution_id"], "SNAPSHOT_GATE_STALE")
            self.identity["snapshot"] = {"ref": str(root / "runtime-snapshot.yaml"), "status": snapshot["status"]}
        else:
            self.diagnostics.append({"check": "progress", "status": "UNKNOWN", "code": "SNAPSHOT_ABSENT",
                                     "detail": "No cursor; persisted facts are evaluated independently."})
        events = EventStore(root).list()
        for e in events:
            self.schema("AIPE_RUNTIME_EVENT_V1", e)
            _require(e["project_id"] == self.candidate_id, "EVENT_CROSS_PROJECT")
        self.execution_events = sorted({e["event_type"] for e in events})
        if any(e.get("payload", {}).get("reason") == "AMBIGUOUS_NON_IDEMPOTENT_EXECUTION" for e in events):
            raise _Issue("AMBIGUOUS_NON_IDEMPOTENT_EXECUTION", "UNKNOWN")
        started = {e["execution_id"] for e in events if e["event_type"] == "NODE_STARTED"}
        complete = {e["execution_id"] for e in events if e["event_type"] in {"NODE_COMPLETED", "RESULT_COMMITTED"}}
        if started - complete:
            raise _Issue("UNFINISHED_EXECUTION_EFFECT_UNKNOWN", "UNKNOWN")

    def evidence(self):
        root = self.root / "formal-gate-runtime"
        store = EvidenceStore(root)
        index = store.load_index()
        self.schema("AIPE_MACHINE_EVIDENCE_INDEX_V1", index)
        seen = set()
        for row in index["entries"]:
            p = self.path(store.root / row["record_ref"])
            _require(p.is_relative_to(store.records) and p not in seen, "EVIDENCE_REFERENCE_INVALID")
            seen.add(p)
            v = self.read(p)
            _require(v.get("schema_version") == "AIPE_MACHINE_EVIDENCE_RECORD_V1",
                     "EVIDENCE_RECORD_VERSION_UNSUPPORTED", "UNSUPPORTED")
            context = self.read(root / "contexts" / (v["execution_id"] + ".yaml"))
            _require(context["project_id"] == self.candidate_id and context["input_hashes"] == v["input_hashes"]
                     and context["current_node"] == v["node_id"], "EVIDENCE_CONTEXT_MISMATCH")
            _require(hashlib.sha256(p.read_bytes()).hexdigest() == row["sha256"]
                     and v["evidence_id"] == row["evidence_id"], "EVIDENCE_HASH_MISMATCH")
        _require(seen == set(store.records.glob("*.yaml")), "EVIDENCE_INDEX_INCOMPLETE")


def inspect_runtime_authority(*, workspace_root: Path, candidate_id: str,
                              production_binding: Any, expected_candidate_ref: dict | None = None,
                              runtime: Any = None) -> RuntimeAuthorityInspection:
    """Inspect one explicitly selected project; never resume or repair it.

    runtime is optional observational input, never constructed by this API. A
    present capability is reported as unverified, not execution authorization.
    Production binding must be issued, current and active in the existing registry.
    """
    root = Path(workspace_root).expanduser().resolve()
    audit = _Inspection(root, candidate_id, production_binding,
                        getattr(runtime,'binding_continuity_ref',None) if runtime is not None else None)
    before = audit.check("workspace", lambda: _tree(root))
    if before is not None:
        audit.check("preflight", lambda: audit.preflight(before))
        audit.check("binding", audit.binding_identity)
        if audit.checks.get("preflight") == audit.checks.get("binding") == "COMPLETE":
            current = audit.check("candidate", lambda: audit.candidate(expected_candidate_ref))
            if current:
                audit.check("support", audit.support)
                if audit.check("session", audit.session):
                    boundaries = audit.check("transactions", audit.human_transactions)
                    if boundaries is not None:
                        audit.check("accepted_facts", audit.accepted)
                        if audit.checks.get("accepted_facts") == "COMPLETE":
                            audit.check("q2_effect", audit.q2_effect_boundary)
                        audit.check("formal", audit.formal)
                        audit.check("canonical", audit.canonical)
                    audit.check("working", audit.working)
                audit.check("progress", audit.progress)
                audit.check("evidence", audit.evidence)
                if current["maturity"] == "DIRECTION_ACCEPTED":
                    audit.capabilities["completion_authorization"] = "NOT_OBSERVED_RECONSTRUCTION_REQUIRED"
                if runtime is not None:
                    def observe_runtime():
                        from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
                        _require(type(runtime) is FormalProductGateRuntime and runtime.workspace == root
                                 and runtime.candidate_id == candidate_id
                                 and runtime.production_binding.descriptor() == production_binding.descriptor(),
                                 "RUNTIME_OBSERVATION_IDENTITY_MISMATCH")
                        audit.capabilities["completion_authorization"] = (
                            "ABSENT" if runtime._completion_authorization is None else "PRESENT_NOT_REVALIDATED")
                    audit.check("runtime_observation", observe_runtime)
        from aipe_vnext_m2.production.q3_presentation import inspect_q3_presentation
        audit.q3_presentation_state = inspect_q3_presentation(root, production_binding.binding_hash)
        from aipe_vnext_m2.gates.q3_intent import inspect_formal_intent
        audit.q3_presentation_state["formal_intent"] = inspect_formal_intent(root)
        from aipe_vnext_m2.production.activation_preparation import inspect_activation_preparation
        presentation_ref = audit.q3_presentation_state.get("record_ref")
        if presentation_ref:
            presentation_binding = json.loads(Path(presentation_ref).read_text())["identity"]
            audit.q3_presentation_state["activation_preparation"] = inspect_activation_preparation(root, presentation_binding)
        after = audit.check("stable_read", lambda: _tree(root))
        if after != before:
            audit.q3_presentation_state.update(state="INVALID", freshness="UNVERIFIED", integrity="UNVERIFIED")
            audit.check("stable_read", lambda: _require(False, "INPUT_CHANGED_DURING_INSPECTION"))
    statuses = set(audit.checks.values())
    integrity = next((s for s in ("INCONSISTENT", "INCOMPLETE", "UNSUPPORTED", "UNKNOWN") if s in statuses), "COMPLETE")
    transaction = audit.checks.get("transactions", "UNKNOWN")
    recovery = "REQUIRED" if integrity in {"INCONSISTENT", "INCOMPLETE", "UNKNOWN"} else (
        "UNKNOWN" if integrity == "UNSUPPORTED" else "NO_UNCLOSED_TRANSACTION_DETECTED")
    owner_checks = {
        "CANDIDATE": "candidate", "ACCEPTED_HUMAN_FACT": "accepted_facts",
        "FORMAL_LIFECYCLE": "formal", "WORKING_CONTEXT": "working",
        "CANONICAL_BASELINE": "canonical", "RUNTIME_SNAPSHOT": "progress",
        "IMMUTABLE_RESULT": "progress", "EVIDENCE": "evidence",
        "HUMAN_DECISION": "transactions", "GATE_EXECUTION": "progress",
    }
    for source in audit.sources:
        if source["source_type"] != "PRODUCTION_BINDING":
            name = owner_checks[source["source_type"]]
            source["validation_status"] = audit.checks.get(name, "UNKNOWN")
            source["validation_scope"] = name.upper() + "_CORRELATION_ONLY"
            source["applicability"] = "DIAGNOSTIC_ONLY_NOT_EXECUTION_AUTHORITY"
            source["issues"] = sorted({d["code"] for d in audit.diagnostics if d["check"] == name})
            if "/.support/" in source["ref"]:
                source["validation_status"] = audit.checks.get("support", "UNKNOWN")
                source["validation_scope"] = "REFERENCED_SUPPORT_PERSISTED_CLOSURE"
            if "/.staging/" in source["ref"] or "/interaction-traces/" in source["ref"]:
                source["validation_status"] = "UNKNOWN"
                source["validation_scope"] = "INVENTORY_HASH_ONLY"
    value = {"schema_version": "AIPE_RUNTIME_AUTHORITY_INSPECTION_V1",
             "authority_class": "DERIVED_DIAGNOSTIC_VIEW", "identity": audit.identity,
             "input_manifest_hash": canonical_hash(before) if before is not None else None,
             "sources": sorted(audit.sources, key=lambda x: (x["source_type"], x["ref"])),
             "checks": audit.checks, "transaction_completeness": transaction,
             "transactions": sorted(audit.transactions, key=lambda x: x["ref"]),
             "durable_decision_facts": sorted(audit.decision_facts, key=lambda x: x["receipt_ref"]),
             "retained_review_contexts": sorted(audit.review_contexts, key=lambda x: x["receipt_ref"]),
             "authority_data_integrity": integrity, "runtime_capabilities": audit.capabilities,
             "q2_recovery_boundary": audit.q2_effect,
             "q2_pipeline_effects": audit.q2_pipeline_effects,
             "q2_candidate_commit_state": audit.q2_candidate_commit_state,
             "q2_completion_evidence_state": audit.q2_completion_evidence_state,
             "q3_presentation_state": audit.q3_presentation_state,
             "runtime_rebindability": "NOT_ESTABLISHED" if integrity == "COMPLETE" else "BLOCKED",
             "execution_continuability": "LIVE_VALIDATION_REQUIRED" if integrity == "COMPLETE" else "BLOCKED",
             "recovery_required": recovery, "execution_events": getattr(audit, "execution_events", []),
             "diagnostics": sorted(audit.diagnostics, key=lambda x: (x["check"], x["code"], x["detail"])),
             "limitations": ["PERSISTED_PROVENANCE_ONLY_NO_LIVE_PLATFORM_REVALIDATION",
                             "NO_HOST_BINDING_OR_RECOVERY_CAPABILITY_ISSUANCE",
                             "Q4_ENABLED_PRODUCT_WORKSPACE_ONLY",
                             "NOT_A_RESUME_AUTHORIZATION"]}
    if hasattr(audit,'admission_pending_input'):
        value['admission_pending_input']=audit.admission_pending_input
    if audit.identity.get("maturity") == "DIRECTION_ACCEPTED" and audit.capabilities["completion_authorization"] in {
            "ABSENT", "NOT_OBSERVED_RECONSTRUCTION_REQUIRED"}:
        value["execution_continuability"] = "RUNTIME_RECONSTRUCTION_REQUIRED" if integrity == "COMPLETE" else "BLOCKED"
    if audit.checks.get("stable_read") != "COMPLETE" or integrity != "COMPLETE":
        audit.q2_effect.update(effect_state="UNVERIFIED", integrity="UNVERIFIED", freshness="UNVERIFIED")
        audit.q2_effect["diagnostics"].append("AUTHORITY_OR_STABLE_READ_UNVERIFIED")
        for effect in audit.q2_pipeline_effects.values():
            effect.update(integrity="UNVERIFIED", freshness="UNVERIFIED")
            effect["diagnostics"].append("AUTHORITY_OR_STABLE_READ_UNVERIFIED")
    if audit.q2_effect["effect_state"] in {"OUTCOME_UNKNOWN", "INVALID", "UNVERIFIED", "UNVERIFIED_LEGACY"}:
        value["execution_continuability"] = "BLOCKED"
    if integrity == "COMPLETE" and audit.q2_effect["effect_state"] in {"COMPLETED_SUCCESS", "COMPLETED_FAILURE"}:
        value["execution_continuability"] = ("RESULT_CONSUMPTION_REQUIRED" if
            audit.q2_effect["effect_state"] == "COMPLETED_SUCCESS" else "HOST_EFFECT_COMPLETED_FAILURE")
    if (integrity == "COMPLETE" and audit.q2_effect["effect_state"] == "NOT_STARTED"
            and runtime is not None and getattr(runtime, "_q2_reconstruction_manifest", None)
            == value["input_manifest_hash"]):
        try:
            runtime.require_completion_authorization()
        except (ValueError, OSError, KeyError, TypeError):
            value["execution_continuability"] = "BLOCKED"
        else:
            audit.capabilities["completion_authorization"] = "VALID"
            value["execution_continuability"] = "CONTINUABLE"
            value["limitations"].append("Q2_CAPABILITY_ONLY_EFFECT_CLAIM_REQUIRED_AT_INVOCATION")
    if audit.q3_presentation_state["state"] in {"OUTCOME_UNKNOWN", "INVALID", "UNVERIFIED", "UNVERIFIED_LEGACY"}:
        value["execution_continuability"] = "BLOCKED"
    if audit.checks.get("stable_read") != "COMPLETE" or integrity != "COMPLETE":
        audit.q3_presentation_state["freshness"] = "UNVERIFIED"
    return RuntimeAuthorityInspection(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
