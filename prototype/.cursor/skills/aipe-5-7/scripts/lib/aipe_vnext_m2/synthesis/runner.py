"""R3 QUICK whole-product shadow harness.

The only Candidate write path is R1 CandidateCommitter after R2 PASS.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from aipe_vnext_m2.governance import (
    GuardrailEvaluator,
    create_authority_evaluation_binding,
    create_authority_view,
    validate_trusted_repository_binding,
)
from aipe_vnext_m2.product.committer import CandidateCommitter
from aipe_vnext_m2.product.contracts import create_delta

from .context import ContextAssembler
from .contracts import (
    CapabilityAuthorityEnvelope,
    ContextItem,
    RunAuthorityFreeze,
    SynthesisContractError,
    SynthesisTask,
    classify_capability_proposals,
    skeleton_from_result,
)
from .host import SynthesisHostError, SynthesisHostPort


@dataclass(frozen=True)
class ShadowRunResult:
    status: str
    shadow_execution_id: str
    candidate_identity: str | None
    tasks: tuple[Mapping[str, Any], ...]
    contexts: tuple[Mapping[str, Any], ...]
    skeleton: Mapping[str, Any] | None
    deltas: tuple[Mapping[str, Any], ...]
    verdicts: tuple[Mapping[str, Any], ...]
    receipts: tuple[Mapping[str, Any], ...]
    attention_candidates: tuple[Mapping[str, Any], ...]
    repair_rounds: int
    host_calls: tuple[Mapping[str, Any], ...]
    authority_freezes: tuple[Mapping[str, Any], ...]
    proposed_capability_needs: tuple[Mapping[str, Any], ...]
    host_execution_evidence: tuple[Mapping[str, Any], ...]
    authority_views: tuple[Mapping[str, Any], ...]
    evaluation_bindings: tuple[Mapping[str, Any], ...]
    repository_binding: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {key: (copy.deepcopy(list(value)) if isinstance(value, tuple) else copy.deepcopy(value))
                for key, value in self.__dict__.items()}


class QuickShadowSynthesisRunner:
    def __init__(
        self,
        *,
        repository_binding,
        context_assembler: ContextAssembler,
        host: SynthesisHostPort,
        snapshot_factory: Callable[[Mapping[str, Any], Mapping[str, Any]], Mapping[str, Any]],
        max_guardrail_repair_rounds: int = 2,
    ) -> None:
        if max_guardrail_repair_rounds not in (2, 3):
            raise ValueError("MAX_GUARDRAIL_REPAIR_ROUNDS must be 2 or 3")
        trusted_binding = validate_trusted_repository_binding(repository_binding)
        self.repository_binding = trusted_binding
        self.repository = trusted_binding.repository
        self.context_assembler = context_assembler
        self.host = host
        self.snapshot_factory = snapshot_factory
        allow_test_binding = trusted_binding.trust_domain == "TEST_RUNTIME"
        self.guardrail = GuardrailEvaluator(
            repository_binding=trusted_binding,
            allow_test_repository_binding=allow_test_binding,
        )
        self.committer = CandidateCommitter(
            self.repository,
            trusted_binding,
            allow_test_repository_binding=allow_test_binding,
        )
        self.max_repairs = max_guardrail_repair_rounds

    @staticmethod
    def _delta(result, candidate, *, transition=None, run_freeze: RunAuthorityFreeze | None = None):
        authority_refs = copy.deepcopy(candidate.get("traceability_refs", []))
        if run_freeze is not None:
            authority_refs.extend((
                {"ref_id": run_freeze.shadow_execution_id, "ref_type": "SHADOW_EXECUTION"},
                {"ref_id": run_freeze.run_authority_freeze_id, "ref_type": "RUN_AUTHORITY_FREEZE"},
                {"ref_id": run_freeze.authority_snapshot_id, "ref_type": "AUTHORITY_SNAPSHOT"},
                {"ref_id": run_freeze.guardrail_policy_id, "ref_type": "GUARDRAIL_POLICY"},
            ))
        value = {
            "delta_id": f"R3::{result.task_id}", "base_candidate_id": candidate["candidate_id"],
            "base_candidate_version": candidate["candidate_version"], "producer_identity": "R3_QUICK_SYNTHESIS_PRODUCER",
            "scope": {"task_type": result.task_type, "whole_product_first": True},
            "additions": list(result.additions), "modifications": list(result.modifications),
            "removals": list(result.removals),
            "decision_dependencies": copy.deepcopy(candidate.get("decisions", [])),
            "assumption_dependencies": [
                {"ref_id": ref, "ref_type": "WORKING_ASSUMPTION"} for ref in result.working_assumption_refs
            ],
            "capability_dependencies": copy.deepcopy(candidate.get("product_capability_refs", [])),
            "authority_refs": authority_refs,
            "affected_entities": [
                str(change.get("entity", {}).get({
                    "applications": "application_id", "roles": "role_id", "business_objects": "business_object_id",
                    "capabilities": "capability_id", "journeys": "journey_id", "workflows": "workflow_id",
                    "pages": "page_id", "page_responsibilities": "page_responsibility_id", "navigation": "navigation_id",
                    "actions": "action_id", "fields": "field_id", "exceptions": "exception_id",
                    "solution_choices": "solution_choice_id",
                }.get(str(change.get("collection")), ""), change.get("entity_id", "UNKNOWN")))
                for change in (*result.additions, *result.modifications, *result.removals)
            ] or [result.task_id],
            "expected_downstream_impact": ["SHADOW_CANDIDATE_ONLY", "NO_FORMAL_GATE_EFFECT"],
            "trace_refs": [{"ref_id": f"SYNTHESIS::{result.task_id}", "ref_type": "SYNTHESIS_EVIDENCE"}],
            "rationale_summary": result.rationale_summary,
        }
        if transition:
            value["maturity_transition"] = transition
        return create_delta(value)

    def run(
        self,
        *,
        shadow_execution_id: str,
        candidate_id: str,
        metadata: Mapping[str, Any],
        accepted_input_content: Mapping[str, Any],
        jit_by_task: Mapping[str, Sequence[ContextItem]],
        input_manifest_hash: str | None = None,
    ) -> ShadowRunResult:
        tasks, contexts, deltas, verdicts, receipts, attention = [], [], [], [], [], []
        authority_freezes, proposed_capability_needs = [], []
        authority_views, evaluation_bindings = [], []
        repairs = 0
        base = self.repository.create(candidate_id, metadata, accepted_input_content)
        source_intent_refs = tuple(
            ["GOAL::REAL_CANARY_HG_Q1", "INTENT::REAL_CANARY_ACCEPTED"]
            + [str(item["ref_id"]) for item in base.get("traceability_refs", [])]
        )
        design_system_refs = ("DESIGN::CANARY_SYSTEM",)
        phases = (("WHOLE_PRODUCT_SKELETON", None), ("DIRECTION_SLICE_ELABORATION", {
            "from": "INTENT_ACCEPTED", "to": "DIRECTION_ACCEPTED", "authorization": "SHADOW_TEST_ONLY",
        }))
        run_snapshot = self.snapshot_factory(base, {
            "task_type": "RUN_AUTHORITY_FREEZE",
            "shadow_execution_id": shadow_execution_id,
            "delta_ids": tuple(
                ["R3::ACCEPTED_INPUT_BINDING"]
                + [
                    f"R3::TASK_{index}_{task_type}"
                    for index, (task_type, _) in enumerate(phases, 1)
                ]
            ),
        })
        run_freeze = RunAuthorityFreeze.create(
            shadow_execution_id=shadow_execution_id, snapshot=run_snapshot, candidate=base,
            source_intent_refs=source_intent_refs, design_system_refs=design_system_refs,
        )
        authority_freezes.append(run_freeze.to_dict())
        capability_envelope = CapabilityAuthorityEnvelope.from_snapshot(run_snapshot)
        base = self._bind_accepted_intent(
            base,
            shadow_execution_id,
            run_snapshot,
            run_freeze,
            deltas,
            verdicts,
            receipts,
            authority_views,
            evaluation_bindings,
        )
        skeleton = None
        for phase_index, (task_type, transition) in enumerate(phases, 1):
            task_id = f"TASK_{phase_index}_{task_type}"
            task = SynthesisTask(
                task_id=task_id, task_type=task_type, scope="WHOLE_PRODUCT",
                candidate_id=base["candidate_id"], candidate_version=base["candidate_version"],
                goal_ref="GOAL::REAL_CANARY_HG_Q1", accepted_intent_ref="INTENT::REAL_CANARY_ACCEPTED",
                decision_refs=tuple(item["ref_id"] for item in base.get("decisions", [])),
                context_refs=(("SKELETON::CURRENT",) if skeleton else ()),
                capability_refs=tuple(item["ref_id"] for item in base.get("product_capability_refs", [])),
                design_refs=("DESIGN::CANARY_SYSTEM",), authority_snapshot_ref=run_snapshot["snapshot_id"],
            )
            package = self.context_assembler.assemble(
                purpose=task_type, scope="WHOLE_PRODUCT", jit_items=jit_by_task.get(task_type, ()), skeleton=skeleton,
            )
            tasks.append(task.to_dict()); contexts.append(package.to_dict())
            repair_directive = None
            while True:
                run_freeze.validate_exact_authority(
                    snapshot=run_snapshot, candidate=base, source_intent_refs=source_intent_refs,
                    design_system_refs=design_system_refs,
                )
                from aipe_vnext_m2.production.execution_admission import repository_effect
                repository_effect(self.repository,'SYNTHESIS_HOST_EFFECT')
                try:
                    result = self.host.synthesize(
                        task, package, base, repair_directive=repair_directive,
                        execution_context={
                            "shadow_execution_id": shadow_execution_id,
                            "input_manifest_hash": input_manifest_hash,
                            "run_authority_freeze_id": run_freeze.run_authority_freeze_id,
                            "run_authority_freeze_hash": run_freeze.freeze_hash,
                            "authority_freeze_hash": run_freeze.freeze_hash,
                        },
                    )
                except SynthesisHostError:
                    return self._result("HOST_EXECUTION_FAILED", shadow_execution_id, None, tasks, contexts,
                                        skeleton, deltas, verdicts, receipts, attention, repairs,
                                        authority_freezes, proposed_capability_needs,
                                        authority_views, evaluation_bindings)
                repository_effect(self.repository,'SYNTHESIS_HOST_RESULT')
                needs = classify_capability_proposals(result, capability_envelope)
                proposed_capability_needs.extend(item.to_dict() for item in needs)
                if result.requires_decision:
                    attention.extend(result.requires_decision)
                    return self._result("SHADOW_SYNTHESIS_REQUIRES_DECISION", shadow_execution_id, None, tasks, contexts,
                                        skeleton, deltas, verdicts, receipts, attention, repairs,
                                        authority_freezes, proposed_capability_needs,
                                        authority_views, evaluation_bindings)
                try:
                    proposed_skeleton = skeleton_from_result(result) if task_type == "WHOLE_PRODUCT_SKELETON" else None
                except SynthesisContractError:
                    return self._result("SHADOW_SYNTHESIS_BLOCKED", shadow_execution_id, None, tasks, contexts,
                                        skeleton, deltas, verdicts, receipts, attention, repairs,
                                        authority_freezes, proposed_capability_needs,
                                        authority_views, evaluation_bindings)
                delta = self._delta(result, base, transition=transition, run_freeze=run_freeze)
                evaluation_view = self._authority_view(
                    run_snapshot,
                    base,
                    shadow_execution_id,
                    task_type if repair_directive is None else f"{task_type}::REPAIR::{repairs}",
                )
                evaluation_binding = self._evaluation_binding(
                    run_snapshot, base, delta, shadow_execution_id
                )
                verdict = self.guardrail.evaluate(
                    base,
                    delta,
                    run_snapshot,
                    evaluation_view,
                    shadow_execution_id=shadow_execution_id,
                    authority_evaluation_binding_value=evaluation_binding,
                )
                verdict_dict = verdict.to_dict()
                deltas.append(delta)
                verdicts.append(verdict_dict)
                authority_views.append(evaluation_view)
                evaluation_bindings.append(evaluation_binding)
                if verdict.decision.value == "PASS" and verdict.coverage_status == "COMPLETE":
                    receipt = self.committer.commit(
                        delta, verdict_dict, run_snapshot, evaluation_binding
                    )
                    receipts.append(receipt); base = self.repository.read(candidate_id)
                    if proposed_skeleton is not None:
                        skeleton = proposed_skeleton
                    break
                if verdict.decision.value in {"CONFLICT", "REQUIRES_DECISION"}:
                    attention.append({"scope": task.scope, "decision": verdict.decision.value,
                                      "verdict_ref": verdict.verdict_ref, "formal_gate_created": False})
                    return self._result(f"SHADOW_SYNTHESIS_{verdict.decision.value}", shadow_execution_id, None,
                                        tasks, contexts, skeleton, deltas, verdicts, receipts, attention, repairs,
                                        authority_freezes, proposed_capability_needs,
                                        authority_views, evaluation_bindings)
                if not result.repairable or repairs >= self.max_repairs:
                    return self._result("SHADOW_SYNTHESIS_BLOCKED", shadow_execution_id, None, tasks, contexts,
                                        skeleton, deltas, verdicts, receipts, attention, repairs,
                                        authority_freezes, proposed_capability_needs,
                                        authority_views, evaluation_bindings)
                repairs += 1
                repair_directive = {"kind": "GUARDRAIL_DRIVEN_LOCAL_REPAIR", "verdict_ref": verdict.verdict_ref,
                                    "findings": [item.to_dict() for item in verdict.responsibility_results]}
        identity = f"{base['candidate_id']}@{base['candidate_version']}"
        return self._result("PASS", shadow_execution_id, identity, tasks, contexts, skeleton,
                            deltas, verdicts, receipts, attention, repairs,
                            authority_freezes, proposed_capability_needs,
                            authority_views, evaluation_bindings)

    @staticmethod
    def _authority_view(
        run_snapshot: Mapping[str, Any],
        candidate: Mapping[str, Any],
        execution_id: str,
        purpose: str,
    ) -> dict[str, Any]:
        """Create a relevance projection; all evaluation facts remain Snapshot-owned."""
        selected_refs = []
        for fact in run_snapshot.get("facts", []):
            responsibility = fact.get("responsibility")
            if responsibility in {"SOURCE", "DECISION"}:
                selected_refs.append(str(fact["fact_id"]))
            elif responsibility == "CAPABILITY" and purpose != "ACCEPTED_INPUT_BINDING":
                selected_refs.append(str(fact["fact_id"]))
            elif responsibility == "CANDIDATE_STATE" and fact.get("subject_ref") in {
                "R3::ACCEPTED_INPUT_BINDING",
                f"R3::{purpose.split('::', 1)[0]}",
            }:
                selected_refs.append(str(fact["fact_id"]))
        return create_authority_view(
            {
                "view_id": (
                    f"AUTHORITY_VIEW::{execution_id}::{purpose}::"
                    f"V{candidate['candidate_version']}"
                ),
                "evaluation_scope": "WHOLE_PRODUCT",
                "projection_purpose": purpose,
                "selected_authority_refs": selected_refs,
            },
            run_snapshot,
        )

    def _evaluation_binding(
        self,
        run_snapshot: Mapping[str, Any],
        candidate: Mapping[str, Any],
        delta: Mapping[str, Any],
        execution_id: str,
    ) -> dict[str, Any]:
        closure = self.repository.resolve_evaluation_binding_closure(
            candidate["candidate_id"],
            run_snapshot["candidate_version"],
            candidate["candidate_version"],
            execution_id,
        )
        return create_authority_evaluation_binding(
            {
                "binding_id": (
                    f"EVALUATION_BINDING::{execution_id}::{delta['delta_id']}::"
                    f"V{candidate['candidate_version']}"
                ),
                "shadow_execution_id": execution_id,
                "lineage_steps": closure["lineage_steps"],
            },
            run_snapshot,
            candidate,
            delta,
            repository_binding=self.repository_binding,
        )

    def _bind_accepted_intent(
        self,
        base,
        execution_id,
        run_snapshot,
        run_freeze,
        deltas,
        verdicts,
        receipts,
        authority_views,
        evaluation_bindings,
    ):
        from types import SimpleNamespace
        result = SimpleNamespace(
            task_id="ACCEPTED_INPUT_BINDING", task_type="ACCEPTED_INPUT_BINDING",
            additions=(), modifications=(), removals=(), working_assumption_refs=(),
            rationale_summary="Bind already accepted Q1 intent without creating a formal Gate effect.",
        )
        delta = self._delta(result, base, transition={
            "from": "FORMING", "to": "INTENT_ACCEPTED", "authorization": "SHADOW_TEST_ONLY",
        }, run_freeze=run_freeze)
        view = self._authority_view(
            run_snapshot, base, execution_id, "ACCEPTED_INPUT_BINDING"
        )
        evaluation_binding = self._evaluation_binding(
            run_snapshot, base, delta, execution_id
        )
        verdict = self.guardrail.evaluate(
            base,
            delta,
            run_snapshot,
            view,
            shadow_execution_id=execution_id,
            authority_evaluation_binding_value=evaluation_binding,
        )
        verdict_dict = verdict.to_dict()
        deltas.append(delta)
        verdicts.append(verdict_dict)
        authority_views.append(view)
        evaluation_bindings.append(evaluation_binding)
        if verdict.decision.value != "PASS" or verdict.coverage_status != "COMPLETE":
            raise RuntimeError("accepted input cannot be bound through R2 Guardrail")
        receipts.append(
            self.committer.commit(
                delta, verdict_dict, run_snapshot, evaluation_binding
            )
        )
        return self.repository.read(base["candidate_id"])

    def _result(self, status, execution_id, identity, tasks, contexts, skeleton, deltas, verdicts, receipts, attention,
                repairs, authority_freezes, proposed_capability_needs,
                authority_views, evaluation_bindings):
        calls = tuple(copy.deepcopy(getattr(self.host, "calls", ())))
        executions = tuple(copy.deepcopy(getattr(self.host, "executions", ())))
        return ShadowRunResult(status, execution_id, identity, tuple(tasks), tuple(contexts),
                               skeleton.to_dict() if skeleton else None, tuple(deltas), tuple(verdicts),
                               tuple(receipts), tuple(attention), repairs, calls, tuple(authority_freezes),
                               tuple(proposed_capability_needs), executions,
                               tuple(copy.deepcopy(authority_views)),
                               tuple(copy.deepcopy(evaluation_bindings)),
                               self.repository_binding.provenance())
