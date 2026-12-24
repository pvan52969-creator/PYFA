"""M2 adapter over the canonical durable Human Gate runtime."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Mapping, Optional
import weakref
from datetime import datetime, timezone

from aipe_vnext_m1.adapters import NodeAdapterRegistry
from aipe_vnext_m1.contracts import ContractValidator
from aipe_vnext_m1.human import (
    HumanGateManager,
    HumanResponseProcessor,
    bind_human_response_literal,
)
from aipe_vnext_m1.runtime import AutomationRunResult, ExecutionContext
from aipe_vnext_m1.runtime.dispatcher import RuntimeDispatcher
from aipe_vnext_m2.compatibility.m1_atomic import atomic_write_bytes
from aipe_vnext_m2.completion.contracts import (
    CompletionAuthorizationFact,
    _issue_completion_authorization_fact,
    validate_completion_authorization_fact,
)
from aipe_vnext_m2.completion.canonicalization import CanonicalBaselineRepository

from aipe_vnext_m2.gates.contracts import canonical_hash, validate_packet_integrity
from aipe_vnext_m2.governance import GuardrailEvaluator, create_authority_snapshot
from aipe_vnext_m2.product.committer import CandidateCommitter
from aipe_vnext_m2.product.contracts import create_delta


class FormalGateRejected(ValueError):
    pass


_EVIDENCE_SEAL = object()
_ISSUED: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}
_CONSUMED: set[str] = set()


class _CommitBoundaryController:
    def run_until_stop(self, context: ExecutionContext, *_: Any, **__: Any) -> AutomationRunResult:
        return AutomationRunResult(
            "HUMAN_REQUIRED", context.current_node, 0, "FORMAL_GATE_COMMIT_BOUNDARY", None
        )


@dataclass(frozen=True)
class FormalHumanDecisionEvidence:
    evidence_id: str
    gate_id: str
    outcome: str
    candidate_ref: Mapping[str, Any]
    packet_hash: str
    response_id: str
    response_hash: str
    commit_id: str
    decision_fingerprint: str
    production_binding_hash: str
    trust_class: str
    evidence_class: str
    evidence_hash: str
    human_decision: Mapping[str, Any]
    _runtime: Any = field(repr=False, compare=False)
    _seal: object = field(repr=False, compare=False)

    def descriptor(self) -> dict[str, Any]:
        return {
            name: deepcopy(getattr(self, name))
            for name in (
                "evidence_id", "gate_id", "outcome", "candidate_ref", "packet_hash",
                "response_id", "response_hash", "commit_id", "decision_fingerprint",
                "production_binding_hash", "trust_class", "evidence_hash",
                "evidence_class", "human_decision",
            )
        }


class FormalProductGateRuntime:
    @staticmethod
    def assess_formal_binding_consumption(proposal):
        """Assess persisted fields at a quiescent boundary without constructor reentry."""
        from aipe_vnext_m2.production.binding_continuity import paths, read, preserved
        from aipe_vnext_m2.production.role_authority import require
        workspace, _ = paths(proposal)
        preserved(proposal)
        state=read(proposal['formal_ref'])
        require(state['candidate_id'] == proposal['candidate_id'] and
                state['binding_hash'] == proposal['old_binding']['binding_hash'],
                'CONTINUITY_FORMAL_BINDING_MISMATCH')
        require(state['q3_context'] is None and state['lifecycle']['required_gate'] is None,
                'UNSAFE_PERSISTED_BOUNDARY')
        from aipe_vnext_m1.persistence import HumanGateStore
        from aipe_vnext_m2.production.binding_continuity import historical_owner_audit
        history=historical_owner_audit(proposal)
        gates=HumanGateStore(workspace/'formal-gate-runtime')
        for path in gates.root.glob('*/current.yaml'):
            value=gates.load(path.parent.name)
            require(value['status'] == 'CLOSED', 'UNSAFE_PERSISTED_BOUNDARY')
        require(not list((workspace/'human-decisions').glob('*.pending')),
                'UNSAFE_PERSISTED_BOUNDARY')
        return {'owner':'gates.FormalProductGateRuntime','formal_ref':proposal['formal_ref'],
                'stable_history':['candidate_id','packets'],
                'fresh_assessed':['binding_hash','q3_context','lifecycle','journal_receipt_completeness'],
                'invalidated':['Gate_authority','completion_capability','lifecycle_authority'],
                'persisted_state_inherited':False,'history':history,'safe_boundary':'QUIESCENT_ONLY'}

    """Open canonical Gates and consume only committed Human response evidence."""

    GRAPH_ID = "AIPE_M2_PRODUCT_FORMAL_GATE_RUNTIME_V1"
    GRAPH_VERSION = "1"

    def __init__(self, workspace: Path, repository: Any, repository_binding: Any,
                 production_binding: Any, candidate_id: str, *, binding_continuity_ref=None) -> None:
        self.workspace = Path(workspace).resolve()
        self.binding_continuity_ref = binding_continuity_ref
        continuity = None
        if binding_continuity_ref is not None:
            from aipe_vnext_m2.production.context_qualification import verify_binding_continuity
            continuity = verify_binding_continuity(self.workspace,binding_continuity_ref,'facts')
            if continuity['proposal']['new_binding'] != production_binding.descriptor():
                raise FormalGateRejected('CONTINUITY_CURRENT_BINDING_MISMATCH')
        self.repository = repository
        self.repository_binding = repository_binding
        self.production_binding = production_binding
        self.candidate_id = candidate_id
        self.dispatcher = RuntimeDispatcher(self.workspace / "formal-gate-runtime", NodeAdapterRegistry())
        validator = ContractValidator(
            Path(__file__).resolve().parents[4] / "contracts/schemas"
        )
        self.manager = HumanGateManager(self.dispatcher, validator)
        self.processor = HumanResponseProcessor(
            self.manager, _CommitBoundaryController(), validator
        )
        self._packets: dict[str, dict[str, Any]] = {}
        self._completion_authorization: Optional[CompletionAuthorizationFact] = None
        self._canonical_repository = CanonicalBaselineRepository(self.workspace / "canonical-product")
        self._q3_context: Optional[dict[str, Any]] = None
        self._lifecycle = {"policy": "Q4_ENABLED", "q3_acceptance": None, "prototype": None, "required_gate": None}
        from aipe_vnext_m2.gates.human_decision import HumanDecisionPort
        self.human_decision_port = HumanDecisionPort(self)
        self._codex_decision_adapter: Any = None
        state_path = self.workspace / "human-decisions" / "formal-state.json"
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if (state.get("candidate_id") != candidate_id
                    or (state.get("binding_hash") != production_binding.binding_hash and
                        not (continuity and state.get('binding_hash') == continuity['proposal']['old_binding']['binding_hash']))):
                raise FormalGateRejected("RESTORED_FORMAL_SESSION_MISMATCH")
            self._packets = state["packets"]
            self._q3_context = state["q3_context"]
            if state.get("lifecycle", {}).get("policy") != "Q4_ENABLED":
                raise FormalGateRejected("LEGACY_SESSION_REQUIRES_EXPLICIT_UPGRADE")
            self._lifecycle = state["lifecycle"]
        # Existing repository locates its live Formal owner for every Committer caller.
        self.repository._formal_runtime = weakref.ref(self)

    def _persist_formal_state(self) -> None:
        if self.binding_continuity_ref is not None:
            raise FormalGateRejected('CONTINUITY_FORMAL_WRITE_DENIED')
        from aipe_vnext_m2.gates.human_decision import _save
        _save(self.workspace / "human-decisions" / "formal-state.json", {
            "candidate_id": self.candidate_id, "binding_hash": self.production_binding.binding_hash,
            "packets": self._packets, "q3_context": self._q3_context, "lifecycle": self._lifecycle,
        })

    @property
    def completion_authorization_descriptor(self) -> Optional[Mapping[str, Any]]:
        if self._completion_authorization is None:
            return None
        return self._completion_authorization.descriptor()

    def require_completion_authorization(self) -> CompletionAuthorizationFact:
        if self.binding_continuity_ref is not None:
            raise FormalGateRejected('CONTINUITY_FORMAL_EFFECT_DENIED')
        self.human_decision_port.require_no_pending_submission()
        candidate = self.repository.read(self.candidate_id)
        if self._completion_authorization is None:
            raise FormalGateRejected("CANONICAL_Q2_COMPLETION_AUTHORIZATION_REQUIRED")
        return validate_completion_authorization_fact(
            self._completion_authorization,
            candidate,
            production_binding_hash=self.production_binding.binding_hash,
        )

    def reconstruct_q2_runtime(self) -> dict[str, Any]:
        if self.binding_continuity_ref is not None:
            raise FormalGateRejected('CONTINUITY_FORMAL_EFFECT_DENIED')
        """Rebuild only Q2's local capability from fresh, owner-validated inputs."""
        from .q2_reconstruction import reconstruct
        return reconstruct(self)

    @property
    def canonical_baseline_count(self) -> int:
        candidate = self.repository.read(self.candidate_id)
        identity = f"CANONICAL::{candidate['candidate_id']}::{candidate['candidate_version']:08d}"
        path = self._canonical_repository.baselines / (identity + '.json')
        if not path.exists():
            return 0
        baseline = self._canonical_repository.read(identity)
        if baseline.get('lifecycle_policy') != 'Q4_ENABLED':
            return 0
        self._canonical_repository.require_engineering_baseline(identity, consumer_policy='Q4_ENABLED')
        return 1

    def open_q3(
        self, packet: Mapping[str, Any], *, accepted_decisions: Any,
        active_execution_binding: Mapping[str, Any], completion_receipt: Mapping[str, Any],
    ) -> dict[str, Any]:
        if packet.get("gate_id") != "HG-Q3":
            raise FormalGateRejected("FORMAL_HG_Q3_PACKET_REQUIRED")
        gate = self.open(packet)
        self._q3_context = {
            "accepted_decisions": deepcopy(list(accepted_decisions)),
            "active_execution_binding": deepcopy(dict(active_execution_binding)),
            "completion_receipt": deepcopy(dict(completion_receipt)),
        }
        self._persist_formal_state()
        return gate

    def _apply_q3_acceptance(
        self, evidence: FormalHumanDecisionEvidence, candidate: Mapping[str, Any]
    ) -> dict[str, Any]:
        packet = self._packets.get("HG-Q3")
        if packet is None or self._q3_context is None:
            raise FormalGateRejected("FORMAL_HG_Q3_CONTEXT_MISSING")
        if candidate.get("maturity") != "FULL_PRODUCT_CANDIDATE":
            raise FormalGateRejected("FORMAL_HG_Q3_REQUIRES_FULL_PRODUCT_CANDIDATE")
        decision = {
            "schema_version": "AIPE_M2_FORMAL_Q3_ACCEPTED_DECISION_V1",
            "decision_id": "HG_Q3::" + evidence.response_id.upper().replace("-", "_"),
            "gate_id": "HG-Q3",
            "candidate_ref": {
                key: candidate[key] for key in ("candidate_id", "candidate_version", "candidate_hash")
            },
            "packet_id": packet["packet_id"],
            "packet_hash": packet["packet_hash"],
            "decision_content_set_hash": packet["trace_anchors"]["decision_content_set_hash"],
            "completion_receipt_hash": packet["trace_anchors"]["completion_receipt_hash"],
            "active_execution_binding_hash": packet["trace_anchors"]["active_execution_binding_hash"],
            "outcome": "ACCEPT",
            "authority_class": "FORMAL_HUMAN_GATE_AUTHORITY",
            "decision_evidence_class": evidence.evidence_class,
            "formal_human_evidence_hash": evidence.evidence_hash,
            "production_binding_hash": evidence.production_binding_hash,
        }
        records = self._material_revision_records()
        if any(record["candidate_ref"] == decision["candidate_ref"] for record in records):
            raise FormalGateRejected("MATERIAL_REVISION_REQUIRES_REVISED_DEFINITION")
        # The new acceptance supersedes the full retained revision prefix. Benign
        # assessments against its predecessor become stale as well.
        decision["reviewed_material_revision_hashes"] = [
            record["revision_hash"] for record in self._lifecycle.get("prototype_revisions", [])]
        decision["accepted_definition_hash"] = canonical_hash(candidate)
        decision["decision_hash"] = canonical_hash(decision)
        from aipe_vnext_m2.production.execution_admission import admit
        admit(self,'Q3_FORMAL_STATE_COMMIT')
        self._lifecycle["q3_acceptance"] = {"decision": decision, "evidence": evidence.descriptor(),
                                               "accepted_definition": deepcopy(dict(candidate))}
        self._lifecycle["prototype"] = None
        self._lifecycle["required_gate"] = None
        self._persist_formal_state()
        return {"candidate": deepcopy(dict(candidate)), "accepted_decision": decision,
                "status": "PROTOTYPE_DESIGN_AUTHORIZED", "canonicalized": False, "hg_d1_executed": False}

    @staticmethod
    def _revision_impact(raw):
        # Compatibility hint only; eligibility always requires a bound assessment.
        from aipe_vnext_m2.production.meaning_delta import presentation_only
        return "PROTOTYPE_EXPRESSION" if presentation_only(raw) else "PRODUCT_MEANING"

    def _record_prototype_revision(self, raw, *, source, material=False):
        from aipe_vnext_m2.production.meaning_delta import pending
        fact = self._lifecycle.get("q3_acceptance") or {}
        record = {"raw": raw, "source": source,
                  "impact": "PRODUCT_MEANING" if material else self._revision_impact(raw),
                  "q3_decision_hash": fact.get("decision", {}).get("decision_hash"),
                  "candidate_ref": deepcopy(fact.get("decision", {}).get("candidate_ref"))}
        record["semantic_assessment"] = pending(raw, record["q3_decision_hash"])
        if material:
            record["semantic_assessment"].update(derived_materiality="MATERIAL_PRODUCT_CHANGE", required_gate="HG-Q3")
        record["revision_hash"] = canonical_hash(record)
        records = self._lifecycle.setdefault("prototype_revisions", [])
        if record not in records:
            records.append(record)
            host = getattr(self, "_prototype_meaning_host", None)
            self._persist_formal_state()
            if not material and host is not None:
                self._assess_prototype_meaning(record, host)
        return record

    def _revision_requires_q3(self, record):
        from aipe_vnext_m2.production.meaning_delta import pending, validate_persisted_assessment
        initial = record.get("semantic_assessment", pending(record.get("raw", ""), record.get("q3_decision_hash")))
        if initial["derived_materiality"] == "MATERIAL_PRODUCT_CHANGE":
            return True
        assessments = []
        entries = self._lifecycle.get("meaning_assessments", [])
        if not isinstance(entries, list):
            return True
        for position, entry in enumerate(entries):
            if not isinstance(entry, dict):
                return True
            if entry.get("revision_hash") != record["revision_hash"]:
                continue
            try:
                assessments.append(validate_persisted_assessment(self, record, entry, position))
            except ValueError:
                # Invalid/stale evidence cannot reduce an obligation, even beside a valid entry.
                return True
        if any(x["derived_materiality"] == "MATERIAL_PRODUCT_CHANGE" for x in assessments):
            return True
        return (assessments[-1] if assessments else pending(record["raw"], record["q3_decision_hash"]))["required_gate"] is not None

    def _assess_prototype_meaning(self, record, host):
        from aipe_vnext_m2.production.meaning_delta import assess
        from aipe_vnext_m2.production.execution_admission import check_effect
        from aipe_vnext_m2.production.role_authority import AuthorityRejected
        try:
            check_effect(self,'MEANING_ASSESSMENT_HOST_EFFECT')
            result = assess(self, record, host)
            check_effect(self,'MEANING_ASSESSMENT_HOST_RESULT')
        except (ValueError, TypeError, KeyError, AttributeError, AuthorityRejected):
            # A denied effect or older Host cannot establish non-materiality.
            # Keep the restrictive pending revision; do not lose Human revision truth.
            return
        finally:
            # Revalidate even when an older Host cannot produce an assessment.
            from .recovery_guard import require_no_unresolved_formal_recovery
            require_no_unresolved_formal_recovery(
                self, applying_evidence=getattr(self.human_decision_port, "_applying_evidence", None),
                issuing_envelope=getattr(self.human_decision_port, "_issuing", None))
        entries = self._lifecycle.setdefault("meaning_assessments", [])
        entry = {"revision_hash": record["revision_hash"], "assessment": result, "order": len(entries)}
        entry["assessment_hash"] = canonical_hash(entry)
        entries.append(entry)

    def _material_revision_records(self):
        from .transaction_completeness import validated_formal_boundaries
        boundaries = validated_formal_boundaries(self)
        if "prototype_revisions" not in self._lifecycle:
            # Controlled V1 sessions can predate the retained revision index.
            # Rebuild from existing facts, never from a caller's resolved flag.
            for path, boundary in boundaries:
                receipt = json.loads(path.read_text())
                evidence = receipt.get("canonical_human_evidence", {})
                raw = evidence.get("human_decision", {}).get("observed_user_turn", {}).get("raw_human_input", "")
                if (receipt.get("status") == "APPLIED" and evidence.get("gate_id") == "HG-Q4"
                        and evidence.get("outcome") in {"REVISE", "REJECT"}):
                    record = self._record_prototype_revision(raw, source=evidence["evidence_hash"])
                    record["candidate_ref"] = deepcopy(evidence["candidate_ref"])
                    record["q3_decision_hash"] = None  # Legacy receipt has no prototype definition identity.
                    record["revision_hash"] = canonical_hash({k:v for k,v in record.items() if k != "revision_hash"})
            legacy = self._lifecycle.get("revision_classification", {})
            if legacy.get("impact") == "PRODUCT_MEANING":
                self._record_prototype_revision(legacy.get("reason", ""), source="LEGACY_CLASSIFICATION", material=True)
            if "prototype_revisions" in self._lifecycle:
                self._persist_formal_state()
        records = self._lifecycle.get("prototype_revisions", [])
        if not isinstance(records, list):
            raise FormalGateRejected("MATERIAL_REVISION_RECORD_INVALID")
        material = []
        for record in records:
            if (not isinstance(record, dict) or record.get("revision_hash") !=
                    canonical_hash({k:v for k,v in record.items() if k != "revision_hash"})):
                raise FormalGateRejected("MATERIAL_REVISION_RECORD_INVALID")
            if self._revision_requires_q3(record):
                material.append(record)
        # Existing applied decision receipts also detect missing/replaced history.
        for path, boundary in boundaries:
            receipt = json.loads(path.read_text())
            evidence = receipt.get("canonical_human_evidence", {})
            if (receipt.get("status") != "APPLIED" or evidence.get("gate_id") != "HG-Q4"
                    or evidence.get("outcome") not in {"REVISE", "REJECT"}):
                continue
            raw = evidence.get("human_decision", {}).get("observed_user_turn", {}).get("raw_human_input", "")
            if not any(
                    record.get("source") == evidence.get("evidence_hash") and record.get("raw") == raw
                    and record.get("candidate_ref") == evidence.get("candidate_ref") for record in records):
                raise FormalGateRejected("MATERIAL_REVISION_HISTORY_MISSING_OR_REPLACED")
        return material

    def require_no_unresolved_material_revision(self):
        decision = (self._lifecycle.get("q3_acceptance") or {}).get("decision", {})
        reviewed = decision.get("reviewed_material_revision_hashes", [])
        for record in self._material_revision_records():
            if (record["revision_hash"] not in reviewed
                    or record["q3_decision_hash"] == decision.get("decision_hash")
                    or record["candidate_ref"] == decision.get("candidate_ref")):
                raise FormalGateRejected("VALID_Q3_ACCEPTED_DEFINITION_REQUIRED: UNRESOLVED_MATERIAL_REVISION")
        # Retained legacy classifications have no closure identity and fail closed.
        legacy = self._lifecycle.get("revision_classification", {})
        if legacy.get("impact") == "PRODUCT_MEANING" and not self._lifecycle.get("prototype_revisions"):
            raise FormalGateRejected("VALID_Q3_ACCEPTED_DEFINITION_REQUIRED: UNRESOLVED_MATERIAL_REVISION")

    def require_q3_acceptance(self, *, validate_projection=True):
        from .recovery_guard import require_no_unresolved_formal_recovery
        require_no_unresolved_formal_recovery(
            self, applying_evidence=getattr(self.human_decision_port, "_applying_evidence", None),
            issuing_envelope=getattr(self.human_decision_port, "_issuing", None))
        self.require_no_unresolved_material_revision()
        fact = self._lifecycle.get("q3_acceptance")
        candidate = self.repository.read(self.candidate_id)
        packet = self._packets.get("HG-Q3")
        if not fact or self._lifecycle.get("required_gate") or not packet:
            raise FormalGateRejected("VALID_Q3_ACCEPTED_DEFINITION_REQUIRED")
        decision, evidence = fact["decision"], fact["evidence"]
        expected = {k: candidate[k] for k in ("candidate_id", "candidate_version", "candidate_hash")}
        journal = self.dispatcher.human_gate_commits.load("HG-Q3", evidence.get("human_decision", {}).get("decision_context", {}).get("source_gate_revision"))
        response = self.dispatcher.human_responses.load(evidence["response_id"])
        if (decision["candidate_ref"] != expected or packet["candidate_ref"] != expected
                or decision["packet_hash"] != packet["packet_hash"]
                or decision["decision_hash"] != canonical_hash({k:v for k,v in decision.items() if k != "decision_hash"})
                or not journal or journal.get("status") != "COMMITTED" or journal.get("commit_id") != evidence["commit_id"]
                or not response or response.get("decision") != "ACCEPT" or canonical_hash(response) != evidence["response_hash"]
                or evidence['evidence_hash'] != canonical_hash({k:v for k,v in evidence.items() if k != 'evidence_hash'})
                or decision['formal_human_evidence_hash'] != evidence['evidence_hash']
                or decision['production_binding_hash'] != self.production_binding.binding_hash):
            raise FormalGateRejected("Q3_ACCEPTED_DEFINITION_STALE_OR_UNTRUSTED")
        if validate_projection:
            self._validate_product_projection(packet, candidate)
        return deepcopy(fact)

    def revise_product_definition(self, *, earliest_gate="HG-Q3"):
        if self.binding_continuity_ref is not None:
            raise FormalGateRejected('CONTINUITY_FORMAL_EFFECT_DENIED')
        self.human_decision_port.require_no_pending_submission()
        from aipe_vnext_m2.production.progression import active_gate
        if active_gate(self) or earliest_gate not in {"HG-Q1", "HG-Q2", "HG-Q3"}:
            raise FormalGateRejected("PRODUCT_REVISION_REQUIRES_WORKING_CONTEXT")
        self._record_prototype_revision("Explicit product definition revision", source="PRODUCT_DEFINITION_REVISION", material=True)
        self._lifecycle["required_gate"] = earliest_gate
        self._lifecycle["prototype"] = None
        self._persist_formal_state()

    def _apply_q4_acceptance(self, evidence, candidate):
        from aipe_vnext_m2.prototype.lifecycle import validate_prototype_review
        fact = self.require_q3_acceptance()
        packet = self._packets["HG-Q4"]
        prototype = validate_prototype_review(self)
        if packet["trace_anchors"].get("prototype_review") != prototype:
            raise FormalGateRejected("Q4_PROTOTYPE_BINDING_STALE")
        return self._canonical_repository._persist_formal_q4_acceptance(
            candidate, packet, evidence, runtime=self, q3_fact=fact, prototype=prototype)

    def _context(self, node: str, attempt: int = 0) -> ExecutionContext:
        candidate = self.repository.read(self.candidate_id)
        return ExecutionContext.create(
            project_id=self.candidate_id,
            profile="VNEXT_QUICK",
            graph_id=self.GRAPH_ID,
            graph_version=self.GRAPH_VERSION,
            node_id=node,
            attempt=attempt,
            project_root=str(self.workspace),
            input_refs=(f"CANDIDATE::{self.candidate_id}",),
            input_hashes={"candidate": candidate["candidate_hash"]},
            authorization_ref=self.production_binding.binding_hash,
        )

    @staticmethod
    def _graph(gate_id: str) -> dict[str, Any]:
        resume = f"{gate_id}_DECISION"
        return {
            "graph_id": FormalProductGateRuntime.GRAPH_ID,
            "graph_version": FormalProductGateRuntime.GRAPH_VERSION,
            "nodes": [],
            "edges": [
                {"from": resume, "on": "HUMAN_ACCEPTED", "to": f"{gate_id}_ACCEPTED"},
                {"from": resume, "on": "HUMAN_RETURNED", "to": f"{gate_id}_RETURNED"},
            ],
        }

    def _validate_product_projection(self, packet: Mapping[str, Any], candidate: Mapping[str, Any]) -> None:
        from aipe_vnext_m2.product.formal_projection import validate_formal_projection, verify_committed_projection_source
        from aipe_vnext_m2.product.errors import CandidateError
        try:
            validate_formal_projection(packet, candidate)
            verify_committed_projection_source(self.repository, candidate)
            anchors = packet["trace_anchors"]
            if packet["gate_id"] == "HG-Q4":
                from aipe_vnext_m2.prototype.lifecycle import validate_prototype_review
                if anchors.get("prototype_review") != validate_prototype_review(self):
                    raise ValueError("Q4_PROTOTYPE_BINDING_STALE")
            repository_id = anchors.get("candidate_repository_identity", anchors.get("source_repository_identity"))
            if repository_id != self.repository_binding.repository_identity:
                raise ValueError("FORMAL_PROJECTION_REPOSITORY_MISMATCH")
            if packet["gate_id"] not in {"HG-Q3", "HG-Q4"} and anchors.get("production_binding_hash") != self.production_binding.binding_hash:
                raise ValueError("FORMAL_PROJECTION_RUNTIME_BINDING_MISMATCH")
        except (ValueError, KeyError, TypeError, OSError, CandidateError) as exc:
            raise FormalGateRejected(str(exc)) from exc

    def open(self, packet: Mapping[str, Any]) -> dict[str, Any]:
        if self.binding_continuity_ref is not None:
            raise FormalGateRejected('CONTINUITY_FORMAL_EFFECT_DENIED')
        if packet.get("gate_id") == "HG-Q3":
            from .q3_intent import FormalQ3IntentOwner
            with FormalQ3IntentOwner(self.workspace).lock():
                return self._open_locked(packet)
        return self._open_locked(packet)

    def _open_locked(self, packet: Mapping[str, Any]) -> dict[str, Any]:
        self.human_decision_port.require_no_pending_submission()
        if packet.get('mode') == 'PRODUCTION' and packet.get('trace_anchors', {}).get('lifecycle_policy') != 'Q4_ENABLED':
            raise FormalGateRejected('LEGACY_LIFECYCLE_CONSUMER_UPGRADE_REQUIRED')
        purpose = {'HG-Q3':'PRODUCT_UI_DEFINITION_ACCEPTANCE', 'HG-Q4':'PROTOTYPE_INTERACTION_ACCEPTANCE'}
        if packet.get('gate_id') in purpose and packet.get('review_purpose') != purpose[packet['gate_id']]:
            raise FormalGateRejected('LIFECYCLE_REVIEW_PURPOSE_INCOMPATIBLE')
        if not validate_packet_integrity(packet) or packet.get("readiness") != "READY_FOR_REVIEW":
            raise FormalGateRejected("FORMAL_GATE_PACKET_NOT_READY")
        if packet.get("mode") != "PRODUCTION" or not packet.get("transition_allowed"):
            raise FormalGateRejected("FORMAL_GATE_PRODUCTION_PACKET_REQUIRED")
        candidate = self.repository.read(self.candidate_id)
        if packet.get("candidate_ref") != {
            key: candidate[key] for key in ("candidate_id", "candidate_version", "candidate_hash")
        }:
            raise FormalGateRejected("FORMAL_GATE_CANDIDATE_BINDING_STALE")
        self._validate_product_projection(packet, candidate)
        from aipe_vnext_m2.production.progression import WorkingContext, mode, stage
        gate_id = str(packet["gate_id"])
        from aipe_vnext_m2.production.progression import safe_open_boundary
        from aipe_vnext_m2.production.stage_readiness import require_stage
        require_stage(self, gate_id)
        if stage(self)["next_formal_review"] != gate_id:
            raise FormalGateRejected("INVALID_REVIEW_TARGET")
        safe_open_boundary(self, gate_id)
        if mode(self) == "NORMAL":
            if stage(self)["next_formal_review"] != gate_id:
                raise FormalGateRejected("INVALID_REVIEW_TARGET")
            WorkingContext(self).require_review_request(gate_id)
        previous_q3 = self.dispatcher.human_gates.load("HG-Q3") if gate_id == "HG-Q3" else None
        if (previous_q3 and previous_q3.get("status") == "OPEN"
                and self._packets.get("HG-Q3") not in (None, dict(packet))):
            raise FormalGateRejected("Q3_OPEN_PACKET_CHANGE_REQUIRES_NEW_GATE_REVISION")
        context = self._context(f"{gate_id}_OPEN")
        intent = None
        if gate_id == "HG-Q3":
            from .q3_intent import FormalQ3IntentOwner, PREFIX
            task_id = (self._codex_decision_adapter.thread_id if self._codex_decision_adapter is not None
                       else os.environ.get("CODEX_THREAD_ID", ""))
            intent_owner = FormalQ3IntentOwner(self.workspace)
            intent = intent_owner.prepare(self, packet, context, task_id)
        gate = self.manager.create(
            context,
            gate_id=gate_id,
            gate_type="ACCEPTANCE",
            reason="FORMAL_PRODUCT_GATE_REVIEW_REQUIRED",
            resume_node=f"{gate_id}_DECISION",
            card={
                "card_type": "ACCEPTANCE_CARD",
                "title": packet.get("human_review", {}).get("title", gate_id),
                "summary": packet.get("human_review", {}).get("decision_question", gate_id),
                "required_action": "ACCEPT / REJECT / RETURN_WITH_NOTES",
                "fields": [],
                "candidates": [],
                "evidence_refs": list(packet.get("review_artifact_refs", ())) + ([PREFIX + intent["intent_id"]] if intent else []),
            },
            allowed_decisions=("ACCEPT", "REJECT", "RETURN_WITH_NOTES"),
            candidate_hashes={"candidate": candidate["candidate_hash"]},
        )
        if mode(self) == "NORMAL":
            working = WorkingContext(self)
            state = working.load()
            state["review_request"]["consumed"] = True
            working.save(state)
        self._packets[gate_id] = deepcopy(dict(packet))
        self._persist_formal_state()
        if intent:
            intent_owner._enroll_locked(intent["intent_id"])
        elif self._codex_decision_adapter is not None:
            self._codex_decision_adapter.activate(gate_id)
        return deepcopy(gate)

    def issue_canonical_test_human_evidence(
        self, *, gate_id: str, response_id: str, responder: str,
        responded_at: str = "2026-09-04T00:00:00+00:00",
    ) -> FormalHumanDecisionEvidence:
        if os.environ.get("AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE") != "1":
            raise FormalGateRejected("TEST_HUMAN_EVIDENCE_NOT_AUTHORIZED")
        self.human_decision_port.require_no_pending_submission()
        gate = self.dispatcher.human_gates.load(gate_id)
        packet = self._packets.get(gate_id)
        if gate is None or packet is None:
            raise FormalGateRejected("FORMAL_GATE_NOT_OPEN")
        self._validate_product_projection(packet, self.repository.read(self.candidate_id))
        response = bind_human_response_literal(
            "ACCEPT", gate, responder=responder, responded_at=responded_at,
            response_id=response_id,
        )
        self.processor.process(response, self._graph(gate_id), self._context)
        journal = self.dispatcher.human_gate_commits.load(gate_id, gate["revision"])
        if journal is None or journal.get("status") != "COMMITTED":
            raise FormalGateRejected("HUMAN_RESPONSE_NOT_COMMITTED")
        candidate = self.repository.read(self.candidate_id)
        candidate_ref = {
            key: candidate[key] for key in ("candidate_id", "candidate_version", "candidate_hash")
        }
        payload = {
            "evidence_id": f"FORMAL_HUMAN::{journal['commit_id']}",
            "gate_id": gate_id,
            "outcome": "ACCEPT",
            "candidate_ref": candidate_ref,
            "packet_hash": packet["packet_hash"],
            "response_id": response_id,
            "response_hash": canonical_hash(response),
            "commit_id": journal["commit_id"],
            "decision_fingerprint": journal["decision_fingerprint"],
            "production_binding_hash": self.production_binding.binding_hash,
            "trust_class": "TEST_HUMAN_EVIDENCE",
            "evidence_class": "TEST_HUMAN_DECISION_EVIDENCE",
            "human_decision": {},
        }
        evidence_hash = canonical_hash(payload)
        evidence = FormalHumanDecisionEvidence(
            **payload, evidence_hash=evidence_hash, _runtime=self, _seal=_EVIDENCE_SEAL
        )
        _ISSUED[id(evidence)] = (weakref.ref(evidence), evidence_hash)
        return evidence

    def _issue_observed_human_evidence(self, envelope: Mapping[str, Any], *, _port: Any) -> FormalHumanDecisionEvidence:
        if _port is not self.human_decision_port or _port._issuing is not envelope:
            raise FormalGateRejected("HUMAN_DECISION_PORT_REQUIRED")
        context = envelope["decision_context"]
        if context != _port.active_context():
            raise FormalGateRejected("HUMAN_DECISION_CONTEXT_STALE")
        observed = envelope["observed_user_turn"]
        trace = envelope["normalization_trace"]
        outcome = trace["normalized_decision"]
        if outcome not in {"ACCEPT", "REVISE", "REJECT"}:
            raise FormalGateRejected("FORMAL_HUMAN_DECISION_INVALID")
        gate = self.dispatcher.human_gates.load(context["gate_id"])
        literal = "RETURN_WITH_NOTES" if outcome == "REVISE" else outcome
        response_id = "USER_TURN_" + canonical_hash({"thread": observed["thread_id"], "interaction": observed["interaction_id"]})
        response = bind_human_response_literal(literal, gate, responder="OBSERVED_PLATFORM_USER",
                                              responded_at=observed["created_at"], response_id=response_id)
        response["payload"].update({"human_decision": deepcopy(dict(envelope))})
        if outcome == "REVISE":
            response["payload"]["notes"] = observed["raw_human_input"]
        self.processor.process(response, self._graph(context["gate_id"]), self._context)
        journal = self.dispatcher.human_gate_commits.load(context["gate_id"], context["source_gate_revision"])
        if journal is None or journal.get("status") != "COMMITTED":
            raise FormalGateRejected("HUMAN_RESPONSE_NOT_COMMITTED")
        synthetic = observed["test_observation"]
        payload = {
            "evidence_id": f"FORMAL_HUMAN::{journal['commit_id']}", "gate_id": context["gate_id"],
            "outcome": outcome, "candidate_ref": context["candidate_ref"], "packet_hash": context["packet_hash"],
            "response_id": response_id, "response_hash": canonical_hash(response),
            "commit_id": journal["commit_id"], "decision_fingerprint": journal["decision_fingerprint"],
            "production_binding_hash": self.production_binding.binding_hash,
            "trust_class": "TEST_OBSERVED_USER_TURN" if synthetic else "AUDITABLE_PLATFORM_MEDIATED_HUMAN_ORIGIN",
            "evidence_class": "TEST_OBSERVED_USER_TURN_DECISION_EVIDENCE" if synthetic else "PLATFORM_MEDIATED_HUMAN_DECISION_EVIDENCE",
            "human_decision": deepcopy(dict(envelope)),
        }
        evidence_hash = canonical_hash(payload)
        evidence = FormalHumanDecisionEvidence(**payload, evidence_hash=evidence_hash, _runtime=self, _seal=_EVIDENCE_SEAL)
        _ISSUED[id(evidence)] = (weakref.ref(evidence), evidence_hash)
        return evidence

    def apply_human_decision(self, evidence: FormalHumanDecisionEvidence) -> dict[str, Any]:
        if self.binding_continuity_ref is not None:
            raise FormalGateRejected('CONTINUITY_FORMAL_EFFECT_DENIED')
        from aipe_vnext_m2.production.execution_admission import formal_transition
        with formal_transition(self,evidence):
            return self._apply_human_decision(evidence)

    def _apply_human_decision(self, evidence: FormalHumanDecisionEvidence) -> dict[str, Any]:
        issued = _ISSUED.get(id(evidence))
        if (
            type(evidence) is not FormalHumanDecisionEvidence
            or evidence._seal is not _EVIDENCE_SEAL
            or issued is None
            or issued[0]() is not evidence
            or issued[1] != evidence.evidence_hash
            or evidence._runtime is not self
        ):
            raise FormalGateRejected("UNTRUSTED_FORMAL_HUMAN_EVIDENCE")
        payload = evidence.descriptor()
        payload.pop("evidence_hash")
        if canonical_hash(payload) != evidence.evidence_hash:
            raise FormalGateRejected("FORMAL_HUMAN_EVIDENCE_TAMPERED")
        if evidence.evidence_id in _CONSUMED:
            raise FormalGateRejected("FORMAL_HUMAN_EVIDENCE_REPLAYED")
        from .recovery_guard import require_no_unresolved_formal_recovery
        applying = evidence if getattr(self.human_decision_port, "_applying_evidence", None) is evidence else None
        require_no_unresolved_formal_recovery(self, applying_evidence=applying)
        candidate = self.repository.read(self.candidate_id)
        current_ref = {
            key: candidate[key] for key in ("candidate_id", "candidate_version", "candidate_hash")
        }
        if current_ref != dict(evidence.candidate_ref):
            raise FormalGateRejected("FORMAL_HUMAN_EVIDENCE_CANDIDATE_STALE")
        source_revision = evidence.human_decision.get("decision_context", {}).get("source_gate_revision")
        journal = self.dispatcher.human_gate_commits.load(evidence.gate_id, source_revision)
        response = self.dispatcher.human_responses.load(evidence.response_id)
        if (
            journal is None or journal.get("status") != "COMMITTED"
            or journal.get("commit_id") != evidence.commit_id
            or journal.get("decision_fingerprint") != evidence.decision_fingerprint
            or response is None or canonical_hash(response) != evidence.response_hash
            or response.get("decision") != ("RETURN_WITH_NOTES" if evidence.outcome == "REVISE" else evidence.outcome)
        ):
            raise FormalGateRejected("FORMAL_HUMAN_COMMIT_EVIDENCE_INVALID")
        if evidence.human_decision:
            context = evidence.human_decision["decision_context"]
            closed_gate = self.dispatcher.human_gates.load(evidence.gate_id)
            if (not closed_gate or closed_gate.get("status") != "CLOSED"
                    or closed_gate.get("revision") != context["source_gate_revision"] + 1
                    or closed_gate.get("suspended_execution_id") != context["suspended_execution_id"]):
                raise FormalGateRejected("FORMAL_HUMAN_GATE_INSTANCE_STALE")
        packet = self._packets.get(evidence.gate_id)
        if packet is None or not validate_packet_integrity(packet) or packet.get("packet_hash") != evidence.packet_hash:
            raise FormalGateRejected("FORMAL_HUMAN_PROJECTION_BINDING_MISMATCH")
        self._validate_product_projection(packet, candidate)
        if evidence.outcome == "ACCEPT":
            from aipe_vnext_m2.production.execution_admission import admit
            admit(self,'FORMAL_ACCEPT')
        if evidence.gate_id == "HG-Q4":
            self._lifecycle["last_q4_outcome"] = evidence.outcome
            self._persist_formal_state()
        if evidence.outcome in {"REVISE", "REJECT"}:
            if evidence.gate_id == "HG-Q4":
                raw = evidence.human_decision["observed_user_turn"]["raw_human_input"]
                record = self._record_prototype_revision(raw, source=evidence.evidence_hash)
                self._lifecycle["prototype"] = None
                if self._revision_requires_q3(record):
                    self._lifecycle["required_gate"] = "HG-Q3"
                self._persist_formal_state()
            _CONSUMED.add(evidence.evidence_id)
            return {"candidate": deepcopy(candidate), "outcome": evidence.outcome,
                    "revision_instruction": evidence.human_decision["observed_user_turn"]["raw_human_input"] if evidence.outcome == "REVISE" else None,
                    "accepted_decision": None, "continuation_allowed": False}
        if evidence.outcome != "ACCEPT":
            raise FormalGateRejected("FORMAL_HUMAN_DECISION_INVALID")
        if evidence.gate_id == "HG-Q4":
            result = self._apply_q4_acceptance(evidence, candidate)
            _CONSUMED.add(evidence.evidence_id)
            return result
        if evidence.gate_id == "HG-Q3":
            result = self._apply_q3_acceptance(evidence, candidate)
            _CONSUMED.add(evidence.evidence_id)
            return result
        transitions = {
            "HG-Q1": ("FORMING", "INTENT_ACCEPTED"),
            "HG-Q2": ("INTENT_ACCEPTED", "DIRECTION_ACCEPTED"),
        }
        if evidence.gate_id not in transitions:
            raise FormalGateRejected("FORMAL_GATE_TRANSITION_NOT_OWNED_HERE")
        source, target = transitions[evidence.gate_id]
        reaccept = self._lifecycle.get("required_gate") == evidence.gate_id
        if candidate["maturity"] != source and not reaccept:
            raise FormalGateRejected("FORMAL_GATE_MATURITY_ORDER_INVALID")
        if reaccept:
            source = target = candidate["maturity"]
        decision = {
            "schema_version": "AIPE_M2_ACCEPTED_HUMAN_DECISION_V1",
            "decision_id": evidence.response_id,
            "gate_id": evidence.gate_id,
            "candidate_ref": current_ref,
            "packet_hash": evidence.packet_hash,
            "outcome": evidence.outcome,
            "formal_human_evidence_hash": evidence.evidence_hash,
            "authority_class": "FORMAL_HUMAN_GATE_AUTHORITY",
        }
        if reaccept:
            decision["reconfirmation"] = True
        decision["decision_hash"] = canonical_hash(decision)
        delta = create_delta({
            "delta_id": f"{evidence.gate_id.replace('-', '_')}::{evidence.response_id.upper().replace('-', '_')}",
            "base_candidate_id": candidate["candidate_id"],
            "base_candidate_version": candidate["candidate_version"],
            "producer_identity": "CANONICAL_FORMAL_GATE_RUNTIME",
            "scope": {"maturity": target},
            "additions": [], "modifications": [], "removals": [],
            "decision_additions": [{
                "ref_id": decision["decision_id"], "ref_type": "ACCEPTED_DECISION",
                "sha256": decision["decision_hash"],
            }],
            "decision_dependencies": [{
                "ref_id": decision["decision_id"], "ref_type": "ACCEPTED_DECISION"
            }],
            "assumption_dependencies": [], "capability_dependencies": [],
            "authority_refs": [], "affected_entities": [candidate["candidate_id"]],
            "expected_downstream_impact": [f"CANDIDATE_MATURITY::{target}"],
            "trace_refs": [{"ref_id": evidence.evidence_id, "ref_type": "GATE_EVIDENCE"}],
            "rationale_summary": "Canonical formal Human Gate acceptance authorizes maturity.",
            **({"maturity_transition": {
                "from": source, "to": target, "authorization": "FORMAL_HUMAN_GATE_RECEIPT"
            }} if not reaccept else {}),
        })
        if reaccept:
            delta.pop("delta_hash", None)
            delta.pop("maturity_transition", None)
            delta = create_delta(delta)
        facts = [
            {"fact_id": f"FACT::{evidence.response_id}", "responsibility": "DECISION",
             "subject_ref": decision["decision_id"], "authority_ref": evidence.evidence_hash,
             "status": "ACTIVE", "effect": "ALLOW", "decision_status": "ACCEPTED"},
            {"fact_id": f"FACT::{target}", "responsibility": "CANDIDATE_STATE",
             "subject_ref": delta["delta_id"], "authority_ref": evidence.evidence_hash,
             "status": "ACTIVE", "effect": "ALLOW", "allowed_maturities": [target]},
        ]
        snapshot = create_authority_snapshot({
            "snapshot_id": f"AUTHORITY::{evidence.commit_id}", "snapshot_version": "1",
            "candidate_id": candidate["candidate_id"],
            "candidate_version": candidate["candidate_version"], "facts": facts,
        })
        verdict = GuardrailEvaluator(repository_binding=self.repository_binding).evaluate(
            candidate, delta, snapshot, shadow_execution_id=self.production_binding.binding_id
        ).to_dict()
        if verdict["verdict"] != "PASS":
            raise FormalGateRejected(f"FORMAL_GATE_R2_{verdict['verdict']}")
        decision_path = self.workspace / "accepted-decisions" / f"{evidence.response_id}.json"
        decision_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(
            decision_path,
            (json.dumps(decision, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"),
        )
        try:
            CandidateCommitter(self.repository, self.repository_binding).commit(delta, verdict, snapshot)
        except Exception:
            decision_path.unlink(missing_ok=True)
            raise
        _CONSUMED.add(evidence.evidence_id)
        committed_candidate = self.repository.read(self.candidate_id)
        if reaccept:
            self._lifecycle["required_gate"] = "HG-Q2" if evidence.gate_id == "HG-Q1" else "HG-Q3"
            self._persist_formal_state()
        result = {"candidate": committed_candidate, "accepted_decision": decision}
        if evidence.gate_id == "HG-Q2":
            self._completion_authorization = _issue_completion_authorization_fact(
                committed_candidate,
                human_evidence=evidence.descriptor(),
                accepted_decision=decision,
                production_binding_hash=self.production_binding.binding_hash,
                runtime=self,
            )
            result["completion_authorization"] = self._completion_authorization.descriptor()
        return result
