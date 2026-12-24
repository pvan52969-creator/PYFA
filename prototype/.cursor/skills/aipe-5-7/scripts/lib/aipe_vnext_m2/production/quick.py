"""Thin production QUICK composition root ending at canonical HG-Q1 OPEN."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import os
import tempfile
from typing import Any, Callable, Mapping

from aipe_vnext_m2.completion import ProductCompletionRunner, Q3ReviewPacketBuilder, execution_binding
from aipe_vnext_m2.gates.consumer import GateReviewConsumer
from aipe_vnext_m2.gates.evidence import create_production_gate_evidence_context
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.governance import (
    GuardrailEvaluator,
    bind_production_runtime_repository,
    create_authority_snapshot,
    initialize_production_runtime_repository_bootstrap,
)
from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product.committer import CandidateCommitter
from aipe_vnext_m2.product.contracts import create_delta
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.host_contract import (
    PRODUCTION_HOST_EDGE,
    HOST_OUTPUT_CONTRACT,
    HostOutputContractError,
    ProductionHostEdge,
)


class ProductionQuickRejected(ValueError):
    pass


_MACHINE_ID = re.compile(r"^[A-Z][A-Z0-9_]*(?:::[A-Z0-9_]+)*$")


def _create_canonical_delta(value: Mapping[str, Any]) -> dict[str, Any]:
    try:
        return create_delta(value)
    except Exception as exc:
        raise ProductionQuickRejected(f"INVALID_CANONICAL_DELTA:{exc}") from exc


def _empty_content(goal: Mapping[str, Any], goal_hash: str) -> dict[str, Any]:
    collections = (
        "roles", "business_objects", "capabilities", "journeys", "workflows", "lifecycles",
        "permissions", "data_scopes", "applications", "navigation", "pages",
        "page_responsibilities", "actions", "fields", "exceptions", "solution_choices",
    )
    value: dict[str, Any] = {name: [] for name in collections}
    value.update({
        "intent": {"summary": str(goal["summary"])},
        "scope": deepcopy(dict(goal.get("scope", {}))),
        "decisions": [], "assumptions": [], "prototype_refs": [], "finding_refs": [],
        "traceability_refs": [{"ref_id": f"GOAL::{goal_hash}", "ref_type": "GOAL_SOURCE"}],
        "product_capability_refs": [], "execution_capability_refs": [],
    })
    return value



def _prepare_supported_delta(candidate, delta, snapshot, request, proposal, host, repository_binding, runtime=None, q2_effect=None):
    from .support import assess_and_attach, source_facts
    from aipe_vnext_m2.product.provenance import provisional_records
    context = request["goal"]["product_context"]
    value = deepcopy(dict(delta))
    value.pop("delta_hash", None)
    from aipe_vnext_m2.product.provenance import narrative_context
    value["narrative_context"] = narrative_context(proposal)
    if value.get("claim_provenance"):
        value["trace_refs"] = deepcopy(proposal["trace_refs"]) + value["trace_refs"]
        for record in provisional_records(value).values():
            if record["ref_type"] == "INFERRED_DECISION":
                value["decision_dependencies"].append({"ref_id": record["ref_id"], "ref_type": record["ref_type"]})
        value["decision_dependencies"] = list({(r["ref_type"], r["ref_id"]): r for r in value["decision_dependencies"]}.values())
    delta = create_delta(value)
    updated = deepcopy(dict(snapshot))
    updated.pop("authority_snapshot_hash", None)
    updated["facts"] += source_facts(context)
    snapshot = create_authority_snapshot(updated)
    reviewer = getattr(host, "assess_support", None)
    if runtime is not None and callable(reviewer):
        original_reviewer = reviewer
        def reviewer(value):
            result = original_reviewer(value)
            runtime.human_decision_port.require_no_pending_submission()
            return result
    try:
        delta = assess_and_attach(binding=repository_binding, candidate=candidate, delta=delta,
                                  context=context, proposal=proposal, reviewer=reviewer, snapshot=snapshot, q2_effect=q2_effect)
    except (ValueError, OSError, KeyError) as exc:
        raise ProductionQuickRejected("PRODUCT_SUPPORT_REJECTED:" + str(exc)) from exc
    return delta, snapshot

class QuickProductSession:
    __slots__ = ("_candidate_id", "_repository", "_formal_runtime", "_review_packet",
                 "_open_gate", "_runtime_binding", "_workspace", "_goal", "_run_id",
                 "_host_edge")

    def __init__(self, *, candidate_id: str, repository: CandidateRepository,
                 formal_runtime: FormalProductGateRuntime, review_packet: Mapping[str, Any],
                 open_gate: Mapping[str, Any], runtime_binding: Any, workspace: Path,
                 goal: Mapping[str, Any], run_id: str, host_edge: ProductionHostEdge) -> None:
        self._candidate_id = candidate_id
        self._repository = repository
        self._formal_runtime = formal_runtime
        self._review_packet = deepcopy(dict(review_packet))
        self._open_gate = deepcopy(dict(open_gate))
        self._runtime_binding = runtime_binding
        self._workspace = workspace
        self._goal = deepcopy(dict(goal))
        self._run_id = run_id
        self._host_edge = host_edge

    @property
    def candidate(self) -> dict[str, Any]:
        return self._repository.read(self._candidate_id)

    @property
    def open_gate(self) -> dict[str, Any]:
        from .progression import active_gate
        return deepcopy(active_gate(self._formal_runtime))

    @property
    def review_packet(self) -> dict[str, Any]:
        return deepcopy(self._review_packet)

    @property
    def runtime_binding(self) -> Mapping[str, Any]:
        return self._runtime_binding.descriptor()

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def progression(self) -> dict[str, Any]:
        from .progression import stage
        return stage(self._formal_runtime)

    @property
    def working_context(self):
        from .progression import WorkingContext
        return WorkingContext(self._formal_runtime)

    def bind_codex_interactions(self) -> Mapping[str, Any]:
        from .codex_decision import CodexHumanDecisionAdapter
        adapter = self._formal_runtime._codex_decision_adapter or CodexHumanDecisionAdapter(self._formal_runtime)
        if self.open_gate:
            return adapter.activate(self.open_gate["gate_id"])
        if self.working_context.load()["boundary"]:
            adapter.working_observations()
            self._formal_runtime._codex_decision_adapter = adapter
            return self.progression
        return adapter.activate_working()

    def interact(self, synthesis_host=None, *, control_request_id=None, **values: Any) -> dict[str, Any]:
        self._formal_runtime._control_response_request_id = control_request_id
        try:
            return self._interact(synthesis_host, **values)
        finally:
            self._formal_runtime._control_response_request_id = None

    def _interact(self, synthesis_host=None, **values: Any) -> dict[str, Any]:
        adapter = self._formal_runtime._codex_decision_adapter
        if adapter is None:
            raise ProductionQuickRejected("CODEX_INTERACTION_BINDING_REQUIRED")
        if self.open_gate:
            if not values:
                context = adapter.port.active_context()
                turns = adapter._observations(context)
                if not turns:
                    return {"status": "FORMAL_REVIEW_CONTEXT", **self.progression}
                values = {"context_id": context["context_id"], "interaction_id": turns[-1]["interaction_id"]}
            return self.submit_codex_decision(**values)
        return adapter.route_working(self, synthesis_host)

    def _after_decision(self, result: Mapping[str, Any]) -> None:
        if result.get("outcome") == "GOVERNANCE":
            return
        self._open_gate = {}
        adapter = self._formal_runtime._codex_decision_adapter
        from .progression import refresh_control_after_decision
        refresh_control_after_decision(self._formal_runtime)
        if result.get("outcome") == "REVISE" and result.get("human_decision_evidence"):
            observed = result["human_decision_evidence"]["human_decision"]["observed_user_turn"]
            self.working_context.record(observed, kind="revision")
        if adapter is not None:
            adapter.activate_working()
        from .execution_admission import retire_unstarted_scopes
        retire_unstarted_scopes(self._formal_runtime)

    def _review_requested(self, host) -> dict[str, Any]:
        gate_id = self.progression["next_formal_review"]
        self.working_context.require_review_request(gate_id)
        if gate_id == "HG-Q4":
            return self._present_q4()
        return self._synthesize_stage(host, open_review=True)

    def _synthesize_stage(self, host, *, open_review: bool) -> dict[str, Any]:
        from .execution_admission import session_effect
        with session_effect(self._formal_runtime) as effect:
            return self._synthesize_admitted_stage(effect.host(host),open_review=open_review)

    def _synthesize_admitted_stage(self, host, *, open_review: bool) -> dict[str, Any]:
        self._formal_runtime.human_decision_port.require_no_pending_submission()
        if self.canonical_baseline_count:
            raise ProductionQuickRejected("PRODUCT_ALREADY_CANONICALIZED")
        if self.open_gate:
            raise ProductionQuickRejected("PRODUCT_WORK_REQUIRES_WORKING_CONTEXT")
        from .progression import ingest_working, mode
        ingest_working(self._formal_runtime)
        from .progression import require_rejection_resumed
        require_rejection_resumed(self._formal_runtime)
        if self.progression["next_formal_review"] == "HG-Q4":
            return {"status": "RECOMMEND_PROTOTYPE_REVIEW", **self.progression}
        if mode(self._formal_runtime) == "NORMAL" and not self.working_context.load()["review_request"]:
            open_review = False
        before = self.working_context.snapshot()
        maturity = self.candidate["maturity"]
        required = self._formal_runtime._lifecycle.get("required_gate")
        if required in {"HG-Q1", "HG-Q2"}:
            candidate, output = self._commit_direction(host)
            result = (self._open_q1() if required == "HG-Q1" else self._open_q2(candidate, output)) if open_review else {"candidate": candidate, "open_gate": {}}
        elif maturity == "DIRECTION_ACCEPTED":
            result = self._complete_and_open_q3(host, open_review=open_review)
        elif maturity == "FULL_PRODUCT_CANDIDATE":
            result = self._revise_complete_product(host, open_review=open_review)
        else:
            candidate, output = self._commit_direction(host)
            if not open_review:
                result = {"candidate": candidate, "open_gate": {}, "status": "RECOMMEND_REVIEW", **self.progression}
            elif maturity == "FORMING":
                result = self._open_q1()
            else:
                result = self._open_q2(candidate, output)
        from aipe_vnext_m2.gates.human_decision import _save
        _save(self._workspace / "agent-output" / "stage-synthesis.json",
              {"input": before, "candidate_ref": {k: self.candidate[k] for k in
                  ("candidate_id", "candidate_version", "candidate_hash")},
               "formal_projection": self.review_packet if open_review else None,
               "authority_path": "EXISTING_SUPPORT_R2_COMMIT_PROJECTION"})
        return {**result, **self.progression}

    def _complete_handoff_review(self):
        from .progression import ingest_working
        from aipe_vnext_m2.product.formal_projection import verify_committed_projection_source
        before = self.working_context.snapshot()
        ingest_working(self._formal_runtime)
        if before != self.working_context.snapshot() or getattr(self._formal_runtime, "_synthesis_working_hash", canonical_hash(before)) != canonical_hash(before):
            raise ProductionQuickRejected("WORKING_INPUT_STALE_OR_WITHDRAWN_REQUIRES_SELF_REVIEW")
        verify_committed_projection_source(self._repository, self.candidate)
        state = self.working_context.load()
        if state.get("handoff_self_review_required"):
            state["handoff_self_review"] = {"working_snapshot_hash": canonical_hash(before),
                "candidate_hash": self.candidate["candidate_hash"], "checks": "LATEST_INPUT_SUPPORT_R2_COMMIT_PROJECTION", "status": "PASS"}
            state["handoff_self_review_required"] = False
            from .progression import _CONTROL_ISSUER
            self.working_context.save(state, _control_issuer=_CONTROL_ISSUER)

    def generate_prototype(self, runner, **values):
        from aipe_vnext_m2.prototype.lifecycle import generate_prototype
        from .execution_admission import session_effect
        with session_effect(self._formal_runtime) as effect:
            effect.check()
            return generate_prototype(self, runner, **values)

    def revise_product_definition(self, *, earliest_gate="HG-Q3"):
        from .execution_admission import current_facts
        current_facts(self._formal_runtime,'CONTINUE_DESIGN')
        self._formal_runtime.revise_product_definition(earliest_gate=earliest_gate)
        return self.progression

    def classify_prototype_revision(self, *, impact, reason):
        runtime = self._formal_runtime
        runtime.human_decision_port.require_no_pending_submission()
        gate = runtime.dispatcher.human_gates.load('HG-Q4')
        if self.open_gate or not gate or gate.get('status') != 'CLOSED' or runtime._lifecycle.get('last_q4_outcome') not in {'REVISE','REJECT'} or not reason.strip():
            raise ProductionQuickRejected('CLOSED_Q4_REVISION_REQUIRED')
        if impact not in {'PROTOTYPE_EXPRESSION','PRODUCT_MEANING'}:
            raise ProductionQuickRejected('PROTOTYPE_REVISION_IMPACT_INVALID')
        fact = runtime._lifecycle.get('q3_acceptance')
        if impact == 'PROTOTYPE_EXPRESSION' and (not fact or fact['decision']['candidate_ref'] != {k:self.candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}):
            raise ProductionQuickRejected('PRODUCT_MEANING_CHANGE_REQUIRES_Q3')
        if impact == 'PROTOTYPE_EXPRESSION':
            runtime.require_no_unresolved_material_revision()
        else:
            runtime._record_prototype_revision(reason, source='CALLER_STRICTER_ASSESSMENT', material=True)
        runtime._lifecycle.setdefault('revision_assessments', []).append(
            {'impact': impact, 'reason': reason, 'authority_class': 'NON_AUTHORITATIVE_AGENT_OUTPUT'})
        runtime._lifecycle['required_gate'] = (runtime._lifecycle.get('required_gate') or 'HG-Q3') if impact == 'PRODUCT_MEANING' else None
        runtime._lifecycle['revision_classification'] = {'impact':impact,'reason':reason,'authority_class':'NON_AUTHORITATIVE_AGENT_OUTPUT'}
        runtime._persist_formal_state()
        return self.progression

    def _present_q4(self):
        from .execution_admission import current_facts
        current_facts(self._formal_runtime,'CONTINUE_DESIGN')
        from aipe_vnext_m2.prototype.lifecycle import q4_packet
        packet = q4_packet(self._formal_runtime)
        self._open_gate = self._formal_runtime.open(packet)
        self._review_packet = packet
        return {"candidate": self.candidate, "review_packet": self.review_packet, "open_gate": self.open_gate}

    def engineering_handoff(self, *, consumer_policy):
        self._formal_runtime.human_decision_port.require_no_pending_submission()
        self._formal_runtime.require_q3_acceptance()
        candidate = self.candidate
        identity = f"CANONICAL::{candidate['candidate_id']}::{candidate['candidate_version']:08d}"
        return self._formal_runtime._canonical_repository.require_engineering_baseline(identity, consumer_policy=consumer_policy)

    def product_definition_review(self, *, artifacts=(), content_bindings=(),
                                  impact_notes=(), constraint_cases=(), clause_notes=()):
        """Read-only, non-authoritative product review; never opens a Gate."""
        from aipe_vnext_m2.product.review_views import compose_session_review
        from aipe_vnext_m2.prototype.lifecycle import validate_prototype_review
        def read_prototype():
            return (validate_prototype_review(self._formal_runtime)
                    if self._formal_runtime._lifecycle.get('prototype') else None)
        return compose_session_review(self, prototype_reader=read_prototype,
            artifacts=artifacts, content_bindings=content_bindings,
            impact_notes=impact_notes, constraint_cases=constraint_cases, clause_notes=clause_notes)

    def _open_q1(self) -> dict[str, Any]:
        from .progression import mode
        candidate = self.candidate
        context = create_production_gate_evidence_context(candidate, self._formal_runtime.repository_binding, self._runtime_binding)
        packet = GateReviewConsumer.q1(candidate, trusted_evidence_context=context,
                                      mode="PRODUCTION", convergence_mode=mode(self._formal_runtime))
        self._open_gate = self._formal_runtime.open(packet)
        self._review_packet = packet
        return {"candidate": candidate, "review_packet": self.review_packet, "open_gate": self.open_gate}

    def bind_codex_decisions(self) -> Mapping[str, Any]:
        """Bind input; Q3 requires its completed presentation contract first."""
        from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
        adapter = CodexHumanDecisionAdapter(self._formal_runtime)
        return adapter.activate(self._open_gate["gate_id"])

    def prepare_q3_presentation(self):
        from .codex_decision import CodexHumanDecisionAdapter
        adapter = self._formal_runtime._codex_decision_adapter or CodexHumanDecisionAdapter(self._formal_runtime)
        return adapter.prepare_q3_presentation()

    def complete_q3_presentation(self, attempt):
        from .codex_decision import CodexHumanDecisionAdapter
        adapter = self._formal_runtime._codex_decision_adapter or CodexHumanDecisionAdapter(self._formal_runtime)
        return adapter.complete_q3_presentation(attempt)

    def submit_codex_decision(self, **values: Any) -> dict[str, Any]:
        adapter = self._formal_runtime._codex_decision_adapter
        if adapter is None:
            raise ProductionQuickRejected("ACTIVE_CODEX_DECISION_CONTEXT_REQUIRED")
        self.working_context.load()  # Validate before the decision changes stage/control policy.
        envelope = adapter.envelope(**values)
        if isinstance(envelope,dict):
            return envelope
        result = adapter.port.submit(envelope)
        if "human_decision_evidence" in result:
            self._after_decision(result)
        return result

    def issue_canonical_test_human_evidence(self, **values: Any) -> Any:
        return self._formal_runtime.issue_canonical_test_human_evidence(**values)

    def apply_human_decision(self, evidence: Any) -> dict[str, Any]:
        self.working_context.load()
        result = self._formal_runtime.apply_human_decision(evidence)
        self._after_decision(result)
        return result

    @property
    def completion_authorization(self) -> Any:
        value = self._formal_runtime.completion_authorization_descriptor
        return deepcopy(dict(value)) if value is not None else None

    @property
    def canonical_baseline_count(self) -> int:
        return self._formal_runtime.canonical_baseline_count

    def _invoke_host(
        self, host: Callable[[Mapping[str, Any]], Mapping[str, Any]], *, stage: str,
        q2_completion: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        effect_args = {}
        if q2_completion or (stage == "PRODUCT_COMPLETION" and self.candidate["maturity"] == "DIRECTION_ACCEPTED"
                            and self._formal_runtime._lifecycle.get("required_gate") not in {"HG-Q1", "HG-Q2"}):
            from .q2_effect import completion_effect
            effect_args["q2_effect"] = completion_effect(
                self._formal_runtime, self._formal_runtime.require_completion_authorization())
        try:
            result = self._host_edge.invoke(
                host, goal={**self._goal, "working_context": self.working_context.execution_snapshot()},
                candidate=self.candidate, stage=stage, **effect_args
            )
            self._formal_runtime.human_decision_port.require_no_pending_submission()
            # Control hashes bind Working input, not the derived authority snapshot.
            self._formal_runtime._synthesis_working_hash = canonical_hash({
                k: v for k, v in result[2]['goal']['working_context'].items() if k not in {'decision_context', 'learning_context', 'convention_context'}})
            return result
        except HostOutputContractError as exc:
            raise ProductionQuickRejected(str(exc)) from exc

    def _commit_direction(self, host: Callable[..., Mapping[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
        if not callable(host):
            raise ProductionQuickRejected("DIRECTION_SYNTHESIS_HOST_INVALID")
        candidate = self.candidate
        stage_name = {"FORMING": "PRE_Q1", "INTENT_ACCEPTED": "POST_Q1_DIRECTION",
                      "DIRECTION_ACCEPTED": "PRODUCT_COMPLETION", "FULL_PRODUCT_CANDIDATE": "PRODUCT_COMPLETION"}.get(candidate["maturity"])
        if stage_name is None:
            raise ProductionQuickRejected("DIRECTION_SYNTHESIS_REQUIRES_INTENT_ACCEPTED")
        proposal, normalized, request = self._invoke_host(host, stage=stage_name)
        run_id = self._run_id
        output = {
            "schema_version": "AIPE_M2_AGENT_PRODUCT_DIRECTION_OUTPUT_V1",
            "run_id": run_id,
            "candidate_ref": {
                key: candidate[key] for key in ("candidate_id", "candidate_version", "candidate_hash")
            },
            "proposal": proposal,
            "host_output_contract": HOST_OUTPUT_CONTRACT,
            "host_request_hash": request["request_hash"],
            "normalization": normalized,
        }
        output["output_hash"] = canonical_hash(output)
        output_path = self._workspace / "agent-output" / "post-q1-direction.json"
        decision_dependencies = [
            {"ref_id": item["ref_id"], "ref_type": "ACCEPTED_DECISION"}
            for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION"
        ]
        canonical = normalized["canonical_delta_fields"]
        delta = _create_canonical_delta({
            "delta_id": f"POST_Q1_DIRECTION::{run_id}::V{candidate['candidate_version']}",
            "base_candidate_id": candidate["candidate_id"],
            "base_candidate_version": candidate["candidate_version"],
            "producer_identity": "AGENT_LED_PRODUCT_DIRECTION_SYNTHESIS",
            "scope": deepcopy(canonical["scope"]),
            "additions": deepcopy(canonical["additions"]),
            "modifications": deepcopy(canonical["modifications"]),
            "removals": deepcopy(canonical["removals"]),
            "decision_dependencies": decision_dependencies,
            "assumption_dependencies": deepcopy(canonical["assumption_dependencies"]),
            "capability_dependencies": deepcopy(canonical["capability_dependencies"]),
            "authority_refs": [],
            "affected_entities": deepcopy(canonical["affected_entities"]),
            "expected_downstream_impact": ["HG_Q2_REVIEW_PACKET_STALE"],
            "trace_refs": [{"ref_id": f"AGENT_OUTPUT::{output['output_hash']}", "ref_type": "AGENT_OUTPUT"}],
            "rationale_summary": str(proposal["rationale_summary"]),
            **({"claim_provenance": deepcopy(canonical["claim_provenance"])} if "claim_provenance" in canonical else {}),
        })
        snapshot = create_authority_snapshot({
            "snapshot_id": f"AUTHORITY::POST_Q1_DIRECTION::{run_id}",
            "snapshot_version": "1",
            "candidate_id": candidate["candidate_id"],
            "candidate_version": candidate["candidate_version"],
            "facts": [{
                "fact_id": f"FACT::DIRECTION_AGENT_OUTPUT::{run_id}",
                "responsibility": "SOURCE",
                "subject_ref": f"AGENT_OUTPUT::{output['output_hash']}",
                "authority_ref": self._runtime_binding.binding_hash,
                "status": "ACTIVE", "effect": "ALLOW", "entity_type": "AGENT_OUTPUT",
            }, *[
                {
                    "fact_id": f"FACT::ACCEPTED_DECISION::{item['ref_id']}",
                    "responsibility": "DECISION",
                    "subject_ref": item["ref_id"],
                    "authority_ref": item["sha256"],
                    "status": "ACTIVE", "effect": "ALLOW", "decision_status": "ACCEPTED",
                }
                for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION"
            ]],
        })
        delta, snapshot = _prepare_supported_delta(candidate, delta, snapshot, request, proposal, host, self._formal_runtime.repository_binding, self._formal_runtime)
        verdict = GuardrailEvaluator(repository_binding=self._formal_runtime.repository_binding).evaluate(
            candidate, delta, snapshot, shadow_execution_id=self._runtime_binding.binding_id
        ).to_dict()
        if verdict["verdict"] != "PASS":
            raise ProductionQuickRejected(f"R2_REJECTED_DELTA:{verdict['verdict']}")
        self._formal_runtime.human_decision_port.require_no_pending_submission()
        receipt = CandidateCommitter(self._repository, self._formal_runtime.repository_binding).commit(
            delta, verdict, snapshot
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(output, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        from .stage_readiness import assess_stage
        assess_stage(self._formal_runtime, host, self.progression['next_formal_review'])
        self._complete_handoff_review()
        from aipe_vnext_m2.gates.human_decision import _save
        _save(self._workspace / "agent-output" / "working-commit.json", receipt)
        return self.candidate, output

    def _open_q2(self, candidate: Mapping[str, Any], output: Mapping[str, Any]) -> dict[str, Any]:
        proposal = output["proposal"]
        decisions = [
            {"decision_item_id": item["ref_id"], "decision_semantic_hash": item["sha256"]}
            for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION"
        ]
        decision_ids = [item["decision_item_id"] for item in decisions]
        from aipe_vnext_m2.product.projection import q2_projection
        projection = q2_projection(candidate)
        run_id = self._run_id
        projection_binding = {
            "schema_version": "AIPE_M2_R5_HUMAN_REVIEW_PROJECTION_SHADOW_BINDING_V1",
            "binding_id": f"M2_R5_PRODUCTION_DIRECTION::{run_id}",
            "lifecycle": "DRAFT",
            "activation_state": "NOT_ACTIVE",
            "authority_level": "DERIVED_NON_AUTHORITATIVE_HUMAN_PROJECTION",
            "candidate_hash": candidate["candidate_hash"],
            "candidate_identity": f"{candidate['candidate_id']}@{candidate['candidate_version']}",
            "critic_run_id": f"PRODUCTION_DIRECTION::{run_id}",
            "decision_set_hash": canonical_hash(decision_ids),
            "finding_set_hash": canonical_hash({"findings": [], "run_id": run_id}),
            "projection_hash": projection["projection_hash"],
            "projection_run_id": f"PRODUCTION_DIRECTION_PROJECTION::{run_id}",
            "r5_tree_hash": self._runtime_binding.skill_tree_hash,
            "support_index_hash": canonical_hash({"output_hash": output["output_hash"]}),
        }
        projection_binding["binding_hash"] = canonical_hash(projection_binding)
        reconciliation = deepcopy(dict(proposal.get("reconciliation", {"entries": [], "category_counts": {}})))
        reconciliation_hash = canonical_hash(reconciliation)
        prototype = {
            "schema_version": "AIPE_M2_R6_EXIT_AUDIT_EVIDENCE_COMPOSITION_V1",
            "state": "PRODUCTION_DIRECTION_SYNTHESIS_EVIDENCE",
            "activation": "NOT_ACTIVE",
            "authority": "NON_AUTHORITATIVE_EVIDENCE_BINDING",
            "candidate_ref": {
                "candidate_id": candidate["candidate_id"],
                "candidate_version": candidate["candidate_version"],
                "candidate_hash": candidate["candidate_hash"],
                "candidate_identity": f"{candidate['candidate_id']}@{candidate['candidate_version']}",
            },
            "accepted_decision_refs": [f"DECISION::{item}" for item in decision_ids],
            "current_runtime_tree": self._runtime_binding.skill_tree_hash,
            "immutable_artifact": {"file_count": 1, "tree_hash": output["output_hash"]},
            "runtime_validation": {
                "status": "PASS", "surface_total": 1,
                "browser_validation_hash": canonical_hash({"controlled": True, "run_id": run_id}),
                "manifest_hash": output["output_hash"],
                "reconciliation_hash": reconciliation_hash,
                "trace_hash": canonical_hash(proposal.get("trace_refs", ())),
            },
            "effects": {"candidate_mutated": False, "decision_created": False, "gate_executed": False},
            "host_evidence": {"external_run_id": f"CONTROLLED::{run_id}"},
            "historical_run_classification": "NOT_HISTORICAL",
        }
        prototype["binding_hash"] = canonical_hash(prototype)
        context = create_production_gate_evidence_context(
            candidate, self._formal_runtime.repository_binding, self._runtime_binding,
            projection_binding=projection_binding,
            prototype_evidence=prototype,
            accepted_decision_bindings=decisions,
        )
        packet = GateReviewConsumer.q2(
            candidate, projection=projection, projection_binding=projection_binding,
            prototype_evidence=prototype, reconciliation=reconciliation,
            accepted_decisions=decisions, trusted_evidence_context=context,
            mode="PRODUCTION", convergence_mode=self.progression["mode"],
        )
        if packet["readiness"] != "READY_FOR_REVIEW":
            raise ProductionQuickRejected("FORMAL_HG_Q2_NOT_READY:" + ",".join(packet["blocking_reasons"]))
        self._review_packet = deepcopy(packet)
        self._open_gate = self._formal_runtime.open(packet)
        return {"candidate": self.candidate, "review_packet": self.review_packet, "open_gate": self.open_gate}

    def continue_product(self, synthesis_host: Callable[..., Mapping[str, Any]]) -> dict[str, Any]:
        # Host schedules Agent work; only QUICK readiness may open a review.
        return self._synthesize_stage(synthesis_host, open_review=self.progression["mode"] == "QUICK")

    def _accepted_decision_bindings(self, candidate: Mapping[str, Any]) -> list[dict[str, str]]:
        return [
            {"decision_item_id": item["ref_id"], "decision_semantic_hash": item["sha256"]}
            for item in candidate.get("decisions", ()) if item.get("ref_type") == "ACCEPTED_DECISION"
        ]

    def _execution_binding(
        self, candidate: Mapping[str, Any], decisions: list[dict[str, str]], stage: str
    ) -> dict[str, Any]:
        return execution_binding(
            binding_id=f"PRODUCTION_QUICK::{self._runtime_binding.binding_id}::{stage}",
            candidate=candidate,
            decisions=decisions,
            repository_identity=self._formal_runtime.repository_binding.repository_identity,
            lineage_identity=(
                f"{candidate['candidate_id']}@{candidate['candidate_version']}#"
                f"{candidate['candidate_hash']}"
            ),
        )

    def _complete_and_open_q3(
        self, host: Callable[..., Mapping[str, Any]], *, open_review: bool = True
    ) -> dict[str, Any]:
        if not callable(host):
            raise ProductionQuickRejected("PRODUCT_COMPLETION_HOST_INVALID")
        candidate = self.candidate
        authorization = self._formal_runtime.require_completion_authorization()
        from .q2_effect import completion_effect
        q2_effect = completion_effect(self._formal_runtime, authorization)
        proposal, normalized, request = self._invoke_host(host, stage="PRODUCT_COMPLETION", q2_completion=True)
        run_id = self._run_id
        output = {
            "schema_version": "AIPE_M2_AGENT_PRODUCT_COMPLETION_OUTPUT_V1",
            "run_id": run_id,
            "candidate_ref": {
                key: candidate[key] for key in ("candidate_id", "candidate_version", "candidate_hash")
            },
            "proposal": proposal,
            "host_output_contract": HOST_OUTPUT_CONTRACT,
            "host_request_hash": request["request_hash"],
            "normalization": normalized,
        }
        output["output_hash"] = canonical_hash(output)
        output_path = self._workspace / "agent-output" / "product-completion.json"
        decisions = self._accepted_decision_bindings(candidate)
        decision_dependencies = [
            {"ref_id": item["decision_item_id"], "ref_type": "ACCEPTED_DECISION"}
            for item in decisions
        ]
        canonical = normalized["canonical_delta_fields"]
        delta = _create_canonical_delta({
            "delta_id": f"PRODUCT_COMPLETION::{run_id}",
            "base_candidate_id": candidate["candidate_id"],
            "base_candidate_version": candidate["candidate_version"],
            "producer_identity": "AGENT_LED_PRODUCT_COMPLETION",
            "scope": {"whole_product_completion": True, **deepcopy(canonical["scope"])},
            "additions": deepcopy(canonical["additions"]),
            "modifications": deepcopy(canonical["modifications"]),
            "removals": deepcopy(canonical["removals"]),
            "decision_dependencies": decision_dependencies,
            "assumption_dependencies": deepcopy(canonical["assumption_dependencies"]),
            "capability_dependencies": deepcopy(canonical["capability_dependencies"]),
            "authority_refs": [],
            "affected_entities": deepcopy(canonical["affected_entities"]) or [candidate["candidate_id"]],
            "expected_downstream_impact": ["HG_Q3_REVIEW_EVIDENCE_STALE"],
            "trace_refs": [
                {"ref_id": f"AGENT_OUTPUT::{output['output_hash']}", "ref_type": "AGENT_OUTPUT"},
                {"ref_id": authorization.fact_id, "ref_type": "GATE_EVIDENCE"},
            ],
            "rationale_summary": str(proposal["rationale_summary"]),
            **({"claim_provenance": deepcopy(canonical["claim_provenance"])} if "claim_provenance" in canonical else {}),
            "maturity_transition": {
                "from": "DIRECTION_ACCEPTED",
                "to": "FULL_PRODUCT_CANDIDATE",
                "authorization": "FORMAL_COMPLETION_RECEIPT",
            },
        })
        facts = [{
            "fact_id": f"FACT::COMPLETION_AGENT_OUTPUT::{run_id}",
            "responsibility": "SOURCE",
            "subject_ref": f"AGENT_OUTPUT::{output['output_hash']}",
            "authority_ref": self._runtime_binding.binding_hash,
            "status": "ACTIVE", "effect": "ALLOW", "entity_type": "AGENT_OUTPUT",
        }, {
            "fact_id": authorization.fact_id,
            "responsibility": "CANDIDATE_STATE",
            "subject_ref": delta["delta_id"],
            "authority_ref": authorization.fact_hash,
            "status": "ACTIVE", "effect": "ALLOW",
            "allowed_maturities": ["FULL_PRODUCT_CANDIDATE"],
        }, *[
            {
                "fact_id": f"FACT::ACCEPTED_DECISION::{item['decision_item_id']}",
                "responsibility": "DECISION",
                "subject_ref": item["decision_item_id"],
                "authority_ref": item["decision_semantic_hash"],
                "status": "ACTIVE", "effect": "ALLOW", "decision_status": "ACCEPTED",
            }
            for item in decisions
        ]]
        snapshot = create_authority_snapshot({
            "snapshot_id": f"AUTHORITY::PRODUCT_COMPLETION::{run_id}",
            "snapshot_version": "1",
            "candidate_id": candidate["candidate_id"],
            "candidate_version": candidate["candidate_version"],
            "facts": facts,
        })
        delta, snapshot = _prepare_supported_delta(candidate, delta, snapshot, request, proposal, host, self._formal_runtime.repository_binding, self._formal_runtime, q2_effect=q2_effect)
        verdict = GuardrailEvaluator(repository_binding=self._formal_runtime.repository_binding).evaluate(
            candidate, delta, snapshot, shadow_execution_id=self._runtime_binding.binding_id
        ).to_dict()
        if verdict["verdict"] != "PASS":
            raise ProductionQuickRejected(f"R2_REJECTED_DELTA:{verdict['verdict']}")
        completion_binding = self._execution_binding(candidate, decisions, "COMPLETION")
        self._formal_runtime.human_decision_port.require_no_pending_submission()
        receipt = ProductCompletionRunner(
            self._repository,
            repository_binding=self._formal_runtime.repository_binding,
            production_binding_hash=self._runtime_binding.binding_hash,
        ).complete(
            delta, verdict, snapshot,
            completion_authorization=authorization,
            accepted_decisions=decisions,
            active_execution_binding=completion_binding,
        )
        from .execution_admission import _publish_completion_observations
        _publish_completion_observations(self._formal_runtime, output, receipt)
        from .stage_readiness import assess_stage
        assess_stage(self._formal_runtime, host, 'HG-Q3', q2_effect=q2_effect)
        return self._present_q3(receipt, open_review=open_review)

    def _revise_complete_product(self, host, *, open_review: bool) -> dict[str, Any]:
        # FULL remains FULL. Refresh review evidence from a governed revision
        # commit and retain the original Q2-authorized completion lineage.
        from aipe_vnext_m2.gates.human_decision import _save
        path = self._workspace / "agent-output" / "completion-receipt.json"
        original = json.loads(path.read_text())
        before = self.candidate
        if original["completed_candidate_ref"] != {k: before[k] for k in ("candidate_id", "candidate_version", "candidate_hash")}:
            if self._formal_runtime._lifecycle.get("required_gate") != "HG-Q3":
                raise ProductionQuickRejected("COMPLETION_EVIDENCE_STALE")
            authorization = self._formal_runtime.require_completion_authorization()
            original = {**original, "reconfirmed_q2_authorization": authorization.descriptor(),
                        "completion_authorization_fact_hash": authorization.fact_hash}
        self._commit_direction(host)
        commit = json.loads((self._workspace / "agent-output" / "working-commit.json").read_text())
        receipt = {**original, "candidate_commit_receipt_hash": commit["receipt_hash"],
                   "delta_id": commit["delta_id"], "delta_hash": commit["delta_hash"],
                   "guardrail_verdict_ref": commit["guardrail_verdict_ref"],
                   "completed_candidate_ref": {k: self.candidate[k] for k in
                   ("candidate_id", "candidate_version", "candidate_hash")},
                   "revision_delta_id": self.candidate["committed_delta_id"],
                   "prior_completion_receipt_hash": original["completion_receipt_hash"]}
        receipt.pop("completion_receipt_hash")
        receipt["completion_receipt_hash"] = canonical_hash(receipt)
        _save(path, receipt)
        return self._present_q3(receipt, open_review=open_review)

    def _present_q3(self, receipt, *, open_review: bool) -> dict[str, Any]:
        self._complete_handoff_review()
        completed = self.candidate
        decisions = self._accepted_decision_bindings(completed)
        run_id = self._run_id
        q3_binding = self._execution_binding(completed, decisions, "HG_Q3")
        from aipe_vnext_m2.product.projection import q3_projection, reconciliation as assessed_reconciliation
        human_projection = q3_projection(completed)
        reconciliation = assessed_reconciliation(completed)
        packet = Q3ReviewPacketBuilder.build(
            completed,
            accepted_decisions=decisions,
            completion_receipt=receipt,
            active_execution_binding=q3_binding,
            human_projection=human_projection,
            reconciliation=reconciliation,
            mode="PRODUCTION",
            packet_id=f"PRODUCTION_HG_Q3::{run_id}",
        )
        if packet["readiness"] != "READY_FOR_REVIEW":
            raise ProductionQuickRejected("FORMAL_HG_Q3_NOT_READY:" + ",".join(packet["blocking_reasons"]))
        self._review_packet = deepcopy(packet)
        self._open_gate = self._formal_runtime.open_q3(
            packet,
            accepted_decisions=decisions,
            active_execution_binding=q3_binding,
            completion_receipt=receipt,
        ) if open_review else {}
        from .q3_presentation import pending
        adapter = self._formal_runtime._codex_decision_adapter
        task_id = adapter.thread_id if adapter is not None else os.environ.get("CODEX_THREAD_ID", "")
        return {
            "candidate": completed,
            "completion_receipt": deepcopy(receipt),
            "presentation": pending(self._formal_runtime, task_id) if open_review and task_id else None,
            "presentation_required": open_review,
            "open_gate": self.open_gate,
        }


def _start_quick_product(*, goal: Mapping[str, Any], workspace_root: Path,
                         synthesis_host: Callable[[Mapping[str, Any]], Mapping[str, Any]],
                         run_id: str, host_edge: ProductionHostEdge, convergence_mode: str = "QUICK") -> QuickProductSession:
    if convergence_mode not in {"QUICK", "NORMAL"}:
        raise ProductionQuickRejected("PROGRESSION_MODE_INVALID")
    if not isinstance(goal, Mapping) or not str(goal.get("summary", "")).strip():
        raise ProductionQuickRejected("GOAL_SUMMARY_REQUIRED")
    if not goal.get("scope", {}).get("included"):
        raise ProductionQuickRejected("GOAL_SCOPE_REQUIRED")
    if not callable(synthesis_host) or not _MACHINE_ID.fullmatch(str(run_id)):
        raise ProductionQuickRejected("SYNTHESIS_HOST_OR_RUN_ID_INVALID")
    try:
        binding = resolve_active_production_quick_binding()
    except ValueError as exc:
        raise ProductionQuickRejected(f"PRODUCTION_BINDING_UNAVAILABLE:{exc}") from exc
    workspace = Path(workspace_root).expanduser().resolve()
    policy = PathWritePolicy.create(
        (workspace,), (Path(binding.skill_root), Path.home() / ".codex/skills", Path.home() / ".codex/runtime")
    )
    repository = CandidateRepository(workspace / "candidate-repository", policy)
    bootstrap = initialize_production_runtime_repository_bootstrap(repository, binding)
    repository_binding = bind_production_runtime_repository(bootstrap, repository)
    goal_hash = canonical_hash(goal)
    candidate_id = f"CANDIDATE_QUICK_{goal_hash[:16].upper()}"
    candidate = repository.create(
        candidate_id,
        {"created_by": "AIPE_M2_PRODUCTION_QUICK", "run_id": run_id,
         "goal_hash": goal_hash, "convergence_mode": convergence_mode, "lifecycle_policy": "Q4_ENABLED",
         "runtime_binding_hash": binding.binding_hash,
         "authority_class": "PRODUCT_CANDIDATE_NON_CANONICAL"},
        _empty_content(goal, goal_hash),
    )
    try:
        proposal, normalized, request = host_edge.invoke(
            synthesis_host, goal=goal, candidate=candidate, stage="PRE_Q1"
        )
    except HostOutputContractError as exc:
        raise ProductionQuickRejected(str(exc)) from exc
    agent_output = {
        "schema_version": "AIPE_M2_AGENT_PRE_Q1_OUTPUT_V1",
        "run_id": run_id, "candidate_ref": {
            key: candidate[key] for key in ("candidate_id", "candidate_version", "candidate_hash")
        },
        "proposal": proposal,
        "host_output_contract": HOST_OUTPUT_CONTRACT,
        "host_request_hash": request["request_hash"],
        "normalization": normalized,
    }
    agent_output["output_hash"] = canonical_hash(agent_output)
    output_path = workspace / "agent-output" / "pre-q1.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(agent_output, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    canonical = normalized["canonical_delta_fields"]
    delta = _create_canonical_delta({
        "delta_id": f"PRE_Q1::{run_id}", "base_candidate_id": candidate_id,
        "base_candidate_version": candidate["candidate_version"],
        "producer_identity": "AGENT_LED_PRE_Q1_SYNTHESIS",
        "scope": deepcopy(canonical["scope"]),
        "additions": deepcopy(canonical["additions"]),
        "modifications": deepcopy(canonical["modifications"]),
        "removals": deepcopy(canonical["removals"]),
        "decision_dependencies": [],
        "assumption_dependencies": deepcopy(canonical["assumption_dependencies"]),
        "capability_dependencies": deepcopy(canonical["capability_dependencies"]),
        "authority_refs": [], "affected_entities": deepcopy(canonical["affected_entities"]),
        "expected_downstream_impact": ["HG_Q1_REVIEW_PACKET_STALE"],
        "trace_refs": [{"ref_id": f"AGENT_OUTPUT::{agent_output['output_hash']}",
                        "ref_type": "AGENT_OUTPUT"}],
        "rationale_summary": str(proposal["rationale_summary"]),
        **({"claim_provenance": deepcopy(canonical["claim_provenance"])} if "claim_provenance" in canonical else {}),
    })
    snapshot = create_authority_snapshot({
        "snapshot_id": f"AUTHORITY::PRE_Q1::{run_id}", "snapshot_version": "1",
        "candidate_id": candidate_id, "candidate_version": candidate["candidate_version"],
        "facts": [{
            "fact_id": f"FACT::AGENT_OUTPUT::{run_id}", "responsibility": "SOURCE",
            "subject_ref": f"AGENT_OUTPUT::{agent_output['output_hash']}",
            "authority_ref": binding.binding_hash, "status": "ACTIVE", "effect": "ALLOW",
            "entity_type": "AGENT_OUTPUT",
        }],
    })
    delta, snapshot = _prepare_supported_delta(candidate, delta, snapshot, request, proposal, synthesis_host, repository_binding)
    verdict = GuardrailEvaluator(repository_binding=repository_binding).evaluate(
        candidate, delta, snapshot, shadow_execution_id=binding.binding_id
    ).to_dict()
    if verdict["verdict"] != "PASS":
        raise ProductionQuickRejected(f"R2_REJECTED_DELTA:{verdict['verdict']}")
    CandidateCommitter(repository, repository_binding).commit(delta, verdict, snapshot)
    candidate = repository.read(candidate_id)
    context = create_production_gate_evidence_context(candidate, repository_binding, binding)
    packet = GateReviewConsumer.q1(
        candidate, trusted_evidence_context=context, mode="PRODUCTION", convergence_mode=convergence_mode
    )
    if packet["readiness"] != "READY_FOR_REVIEW":
        raise ProductionQuickRejected("FORMAL_HG_Q1_NOT_READY:" + ",".join(packet["blocking_reasons"]))
    runtime = FormalProductGateRuntime(workspace, repository, repository_binding, binding, candidate_id)
    from .q2_effect import owner_for_runtime
    runtime.human_decision_port._session()
    owner_for_runtime(runtime)._initialize_new_session()
    gate = runtime.open(packet) if convergence_mode == "QUICK" else {}
    return QuickProductSession(
        candidate_id=candidate_id, repository=repository, formal_runtime=runtime,
        review_packet=packet, open_gate=gate, runtime_binding=binding, workspace=workspace,
        goal=goal, run_id=run_id, host_edge=host_edge,
    )


def start_quick_product(*, goal: Mapping[str, Any], workspace_root: Path,
                        synthesis_host: Callable[[Mapping[str, Any]], Mapping[str, Any]],
                        run_id: str) -> QuickProductSession:
    """Start production QUICK through the canonical versioned Host edge."""
    return _start_quick_product(
        goal=goal, workspace_root=workspace_root, synthesis_host=synthesis_host,
        run_id=run_id, host_edge=PRODUCTION_HOST_EDGE,
    )



def start_normal_product(*, goal: Mapping[str, Any], workspace_root: Path,
                         synthesis_host: Callable[[Mapping[str, Any]], Mapping[str, Any]],
                         run_id: str) -> QuickProductSession:
    """NORMAL uses the same kernel with Human-owned review entry."""
    return _start_quick_product(goal=goal, workspace_root=workspace_root,
        synthesis_host=synthesis_host, run_id=run_id, host_edge=PRODUCTION_HOST_EDGE,
        convergence_mode="NORMAL")


def _readiness_support(request):
    if request.get('review_kind') == 'STAGE_COMPLETENESS':
        return {'request_hash':request['request_hash'], 'material_conflicts':[],
                'dimensions':{key:{'status':'NOT_APPLICABLE','reason':'Controlled empty structural plumbing fixture only.',
                    'business_basis':'This local probe tests runtime wiring, not product effectiveness.'} for key in request['required_dimensions']}}
    context = request['delta']['narrative_context']
    valid = context.get('rationale_summary') in {
        'Production-edge readiness response.',
        'Controlled structural readiness Agent output.',
    } and not any(context.get(k) for k in ('scope', 'human_projection', 'reconciliation'))
    return {'assessments': [], 'context_consistent': valid,
            'context_reason': 'Fixed structural readiness presentation text only.',
            'narrative': {'materiality': 'PRESENTATION_ONLY', 'claim_ids': [],
                          'reason': 'No Product fact or authority assertion in this fixed readiness text.'}}


def probe_host_contract_readiness(
    *, host_edge: ProductionHostEdge = PRODUCTION_HOST_EDGE
) -> dict[str, Any]:
    """Execute the production callgraph with a local recording Host adapter."""
    from aipe_vnext_m2 import start_quick_product as public_entrypoint
    from aipe_vnext_m2.governance.runtime_activation import (
        _activate_prepared_production_quick_binding,
        _prepare_production_quick_binding,
    )

    names = (
        "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE",
        "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT",
    )
    previous = {name: os.environ.get(name) for name in names}
    requests: list[dict[str, Any]] = []

    class RecordingHost:
        assess_support = staticmethod(_readiness_support)
        def __call__(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
            requests.append(deepcopy(dict(request)))
            return {
                "contract_version": HOST_OUTPUT_CONTRACT,
                "proposal": {
                    "rationale_summary": "Production-edge readiness response.",
                    "trace_refs": [{"ref_id": "READINESS::HOST", "ref_type": "AGENT_OUTPUT"}],
                },
            }

    try:
        with tempfile.TemporaryDirectory(prefix="m2-host-contract-readiness-") as raw:
            root = Path(raw)
            os.environ[names[0]] = "1"
            os.environ[names[1]] = str(root / "registry")
            skill_root = Path(__file__).resolve().parents[4]
            binding = _prepare_production_quick_binding(
                skill_root=skill_root,
                qualification_hash=hashlib.sha256(b"M2_HOST_CONTRACT_READINESS").hexdigest(),
            )
            _activate_prepared_production_quick_binding(binding.binding_id)
            arguments = {
                "goal": {"summary": "Host edge readiness", "scope": {"included": ["contract"]}},
                "workspace_root": root / "workspace",
                "synthesis_host": RecordingHost(),
                "run_id": "HOST_CONTRACT_READINESS",
            }
            if host_edge is PRODUCTION_HOST_EDGE:
                if public_entrypoint is not start_quick_product:
                    return {"status": "FAIL", "reason": "PUBLIC_ENTRYPOINT_BINDING_MISMATCH"}
                session = public_entrypoint(**arguments)
            else:
                session = _start_quick_product(**arguments, host_edge=host_edge)
            request = requests[0] if requests else {}
            response_contract = request.get("response_contract", {})
            passed = (
                len(requests) == 1
                and request.get("expected_response_contract_version") == HOST_OUTPUT_CONTRACT
                and response_contract.get("contract_version") == HOST_OUTPUT_CONTRACT
                and response_contract.get("response_envelope", {}).get("required")
                == ["contract_version", "proposal"]
                and session.candidate.get("candidate_version") == 2
                and session.open_gate.get("gate_id") == "HG-Q1"
                and session.open_gate.get("status") == "OPEN"
            )
            return {
                "status": "PASS" if passed else "FAIL",
                "reason": "ACTUAL_PRODUCTION_HOST_EDGE_READY" if passed else "HOST_EDGE_PROOF_INCOMPLETE",
                "actual_production_request_carries_contract": passed,
                "actual_host_adapter_received_contract": len(requests) == 1 and bool(response_contract),
                "response_version_required": host_edge.response_version_required,
                "version_dispatch_reachable": host_edge.response_dispatcher is not None,
                "canonical_pipeline_reached": session.candidate.get("candidate_version") == 2,
                "compositionally_reachable": passed,
                "formal_hg_q1_status": session.open_gate.get("status"),
                "external_host_calls": 0,
                "recorded_request": request,
            }
    except Exception as exc:
        return {
            "status": "FAIL", "reason": f"{type(exc).__name__}:{exc}",
            "actual_production_request_carries_contract": bool(requests),
            "actual_host_adapter_received_contract": bool(requests),
            "response_version_required": host_edge.response_version_required,
            "version_dispatch_reachable": host_edge.response_dispatcher is not None,
            "canonical_pipeline_reached": False,
            "compositionally_reachable": False,
            "external_host_calls": 0,
        }
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def probe_production_readiness() -> dict[str, Any]:
    """Exercise the actual composition root with substitution only at Host boundary."""
    from aipe_vnext_m2 import start_quick_product as public_entrypoint
    from aipe_vnext_m2.governance.runtime_activation import (
        _activate_prepared_production_quick_binding,
        _prepare_production_quick_binding,
    )

    if public_entrypoint is not start_quick_product:
        return {"status": "FAIL", "reason": "PUBLIC_ENTRYPOINT_BINDING_MISMATCH"}
    names = (
        "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE",
        "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT",
        "AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE",
    )
    previous = {name: os.environ.get(name) for name in names}
    try:
        with tempfile.TemporaryDirectory(prefix="m2-quick-readiness-") as raw:
            root = Path(raw)
            os.environ[names[0]] = "1"
            os.environ[names[1]] = str(root / "registry")
            os.environ[names[2]] = "1"
            skill_root = Path(__file__).resolve().parents[4]
            binding = _prepare_production_quick_binding(
                skill_root=skill_root, qualification_hash=hashlib.sha256(
                    b"M2_REMEDIATION_STRUCTURAL_READINESS"
                ).hexdigest(),
            )
            _activate_prepared_production_quick_binding(binding.binding_id)

            def controlled_host(_request: Mapping[str, Any]) -> Mapping[str, Any]:
                return {
                    "contract_version": HOST_OUTPUT_CONTRACT,
                    "proposal": {
                        "rationale_summary": "Controlled structural readiness Agent output.",
                        "trace_refs": [{"ref_id": "READINESS::HOST", "ref_type": "AGENT_OUTPUT"}],
                    },
                }

            controlled_host.assess_support = _readiness_support
            session = public_entrypoint(
                goal={"summary": "Production readiness probe", "scope": {"included": ["FULL_PRODUCT_LIFECYCLE"]}},
                workspace_root=root / "workspace", synthesis_host=controlled_host,
                run_id="STRUCTURAL_READINESS",
            )
            q1 = session.issue_canonical_test_human_evidence(
                gate_id="HG-Q1", response_id="READINESS_Q1",
                responder="TEST_HUMAN_DECISION_EVIDENCE",
            )
            session.apply_human_decision(q1)
            q2_open = session.continue_product(controlled_host)
            q2 = session.issue_canonical_test_human_evidence(
                gate_id="HG-Q2", response_id="READINESS_Q2",
                responder="TEST_HUMAN_DECISION_EVIDENCE",
            )
            q2_result = session.apply_human_decision(q2)
            q3_open = session.continue_product(controlled_host)
            before_q3 = session.canonical_baseline_count
            q3 = session.issue_canonical_test_human_evidence(
                gate_id="HG-Q3", response_id="READINESS_Q3",
                responder="TEST_HUMAN_DECISION_EVIDENCE",
            )
            q3_result = session.apply_human_decision(q3)
            host_contract = probe_host_contract_readiness()
            passed = (
                q2_open["review_packet"].get("gate_id") == "HG-Q2"
                and q2_open["open_gate"].get("status") == "OPEN"
                and q2_result["candidate"].get("maturity") == "DIRECTION_ACCEPTED"
                and q2_result["completion_authorization"].get("outcome") == "COMPLETION_AUTHORIZED"
                and q3_open["candidate"].get("maturity") == "FULL_PRODUCT_CANDIDATE"
                and session.review_packet.get("gate_id") == "HG-Q3"
                and q3_open.get("presentation_required") is True
                and q3_open["open_gate"].get("status") == "OPEN"
                and before_q3 == 0
                and q3_result.get("status") == "PROTOTYPE_DESIGN_AUTHORIZED"
                and session.canonical_baseline_count == 0
                and host_contract["status"] == "PASS"
            )
            return {
                "status": "PASS" if passed else "FAIL",
                "reason": (
                    "PRE_PROTOTYPE_LIFECYCLE_READY" if passed
                    else "FULL_PRODUCT_LIFECYCLE_COMPOSITION_INCOMPLETE"
                ),
                "proof_level": "LEVEL_2_PRE_PROTOTYPE_LIFECYCLE" if passed else "NONE",
                "canonical_baseline_before_q3_accept": before_q3,
                "canonical_baseline_after_q3_accept": session.canonical_baseline_count,
                "external_host_calls": 0,
                "host_boundary": "CONTROLLED_TEST_SUBSTITUTION",
                "host_contract_readiness": host_contract,
            }
    except Exception as exc:
        return {"status": "FAIL", "reason": f"{type(exc).__name__}:{exc}"}
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
