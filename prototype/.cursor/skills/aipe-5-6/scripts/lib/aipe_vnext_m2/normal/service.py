"""Human adoption and commit path over the existing R1/R2 kernel."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping, Sequence

from aipe_vnext_m2.completion import ProductCompletionRunner
from aipe_vnext_m2.completion.contracts import candidate_ref, validate_execution_binding
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository
from aipe_vnext_m2.product.contracts import create_delta, validate_candidate_artifact, validate_delta

from .contracts import NormalBoundaryRejected, validate_agent_assistance_proposal


class NormalProductAuthoringService:
    """The Agent proposes; only a Human-owned batch can reach CandidateCommitter."""

    def __init__(self, repository: CandidateRepository, *, repository_binding: Any = None) -> None:
        self.repository = repository
        self.repository_binding = repository_binding
        self.committer = CandidateCommitter(repository, repository_binding,
                                            allow_test_repository_binding=repository_binding is not None)
        self._adoptions: dict[str, str] = {}
        self._proposal_ids: dict[str, str] = {}

    @staticmethod
    def human_delta(
        candidate: Mapping[str, Any], *, delta_id: str,
        changes: Mapping[str, Sequence[Mapping[str, Any]]],
        decision_dependencies: Sequence[Mapping[str, Any]],
        assumption_dependencies: Sequence[Mapping[str, Any]],
        capability_dependencies: Sequence[Mapping[str, Any]],
        authority_refs: Sequence[Mapping[str, Any]],
        affected_entities: Sequence[str], rationale: str,
        trace_refs: Sequence[Mapping[str, Any]] = (),
        maturity_transition: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = validate_candidate_artifact(candidate)
        value: dict[str, Any] = {
            "delta_id": delta_id,
            "base_candidate_id": current["candidate_id"],
            "base_candidate_version": current["candidate_version"],
            "producer_identity": "NORMAL_HUMAN_PRODUCT_AUTHOR",
            "scope": {
                "convergence_mode": "NORMAL",
                "authorship": "HUMAN_AUTHORED_PRODUCT_DELTA",
                "whole_product_completion": maturity_transition is not None
                and maturity_transition.get("to") == "FULL_PRODUCT_CANDIDATE",
            },
            "additions": deepcopy(list(changes.get("additions", ()))),
            "modifications": deepcopy(list(changes.get("modifications", ()))),
            "removals": deepcopy(list(changes.get("removals", ()))),
            "decision_dependencies": deepcopy(list(decision_dependencies)),
            "assumption_dependencies": deepcopy(list(assumption_dependencies)),
            "capability_dependencies": deepcopy(list(capability_dependencies)),
            "authority_refs": deepcopy(list(authority_refs)),
            "affected_entities": list(affected_entities),
            "expected_downstream_impact": ["HUMAN_REVIEW_EVIDENCE_STALE"],
            "trace_refs": deepcopy(list(trace_refs)),
            "rationale_summary": rationale,
        }
        if maturity_transition is not None:
            value["maturity_transition"] = deepcopy(dict(maturity_transition))
        return create_delta(value)

    def adopt(
        self, proposal_value: Mapping[str, Any], *, adoption_id: str,
        selected_change_indexes: Sequence[int],
        human_changes: Sequence[Mapping[str, Any]] = (),
        delta_kwargs: Mapping[str, Any],
    ) -> dict[str, Any]:
        proposal = validate_agent_assistance_proposal(proposal_value)
        previous_proposal = self._proposal_ids.get(proposal["proposal_id"])
        if previous_proposal is not None and previous_proposal != proposal["proposal_hash"]:
            raise NormalBoundaryRejected("AGENT_PROPOSAL_ID_TAMPERED_REPLAY")
        self._proposal_ids[proposal["proposal_id"]] = proposal["proposal_hash"]
        current = self.repository.read(proposal["base_candidate_ref"]["candidate_id"])
        if candidate_ref(current) != proposal["base_candidate_ref"]:
            raise NormalBoundaryRejected("STALE_AGENT_PROPOSAL_REQUIRES_REBASE")
        indexes = list(selected_change_indexes)
        if len(set(indexes)) != len(indexes) or any(index < 0 or index >= len(proposal["suggested_changes"]) for index in indexes):
            raise NormalBoundaryRejected("AGENT_PROPOSAL_SELECTION_INVALID")
        adopted = [deepcopy(proposal["suggested_changes"][index]) for index in indexes]
        adopted.extend(deepcopy(list(human_changes)))
        grouped = {name: [] for name in ("additions", "modifications", "removals")}
        for item in adopted:
            operation = item.pop("operation", None)
            if operation not in grouped:
                raise NormalBoundaryRejected("AGENT_PROPOSAL_OPERATION_INVALID")
            grouped[operation].append(item)
        adoption_identity = canonical_hash({
            "proposal_hash": proposal["proposal_hash"],
            "selected_change_indexes": indexes,
            "human_changes": list(human_changes),
            "delta_kwargs": dict(delta_kwargs),
        })
        previous = self._adoptions.get(adoption_id)
        if previous is not None and previous != adoption_identity:
            raise NormalBoundaryRejected("TAMPERED_PROPOSAL_ADOPTION_REPLAY")
        self._adoptions[adoption_id] = adoption_identity
        kwargs = dict(delta_kwargs)
        delta = self.human_delta(current, changes=grouped, **kwargs)
        return {
            "schema_version": "AIPE_M2_HUMAN_PROPOSAL_ADOPTION_V1",
            "adoption_id": adoption_id,
            "proposal_id": proposal["proposal_id"],
            "proposal_hash": proposal["proposal_hash"],
            "base_candidate_ref": proposal["base_candidate_ref"],
            "selected_change_indexes": indexes,
            "unadopted_change_indexes": [
                index for index in range(len(proposal["suggested_changes"])) if index not in indexes
            ],
            "human_owned_delta": delta,
            "authority_class": "HUMAN_PRODUCT_AUTHORING_ACTIVITY",
            "agent_assistance_provenance_retained": True,
            "adoption_hash": adoption_identity,
        }

    def commit(
        self, delta_value: Mapping[str, Any], guardrail_verdict: Mapping[str, Any],
        authority_snapshot: Mapping[str, Any], *,
        accepted_decisions: Sequence[Mapping[str, Any]],
        active_execution_binding: Mapping[str, Any],
        completion_authorized: bool = False,
    ) -> dict[str, Any]:
        delta = validate_delta(delta_value)
        if delta.get("producer_identity") != "NORMAL_HUMAN_PRODUCT_AUTHOR":
            raise NormalBoundaryRejected("NORMAL_COMMIT_REQUIRES_HUMAN_OWNED_DELTA")
        existing = self.repository.find_receipt(delta["base_candidate_id"], delta["delta_id"])
        if existing is not None and delta.get("maturity_transition") is None:
            base = self.repository.read(delta["base_candidate_id"], delta["base_candidate_version"])
            validate_execution_binding(active_execution_binding, base, accepted_decisions)
            return self.committer.commit(delta, guardrail_verdict, authority_snapshot)
        current = self.repository.read(delta["base_candidate_id"])
        validate_execution_binding(active_execution_binding, current, accepted_decisions)
        if delta["base_candidate_version"] != current["candidate_version"]:
            raise NormalBoundaryRejected("STALE_HUMAN_DELTA_REQUIRES_REBASE")
        transition = delta.get("maturity_transition")
        if transition is not None and transition.get("to") == "FULL_PRODUCT_CANDIDATE":
            if completion_authorized is not True:
                raise NormalBoundaryRejected("NORMAL_COMPLETION_NOT_AUTHORIZED")
            return ProductCompletionRunner(self.repository, repository_binding=self.repository_binding).complete(
                delta, guardrail_verdict, authority_snapshot,
                completion_authorized=True,
                accepted_decisions=accepted_decisions,
                active_execution_binding=active_execution_binding,
            )
        if transition is not None:
            raise NormalBoundaryRejected("FORMAL_GATE_OWNS_Q1_Q2_MATURITY")
        return self.committer.commit(delta, guardrail_verdict, authority_snapshot)
