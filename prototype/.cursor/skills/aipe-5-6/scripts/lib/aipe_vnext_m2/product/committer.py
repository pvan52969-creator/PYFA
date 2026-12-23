"""Mechanical Candidate Committer; intentionally contains zero Product judgment."""

from __future__ import annotations

import copy
from typing import Any, Dict, Mapping, NamedTuple

from .contracts import (
    apply_delta,
    content_hash,
    create_commit_receipt,
    create_delta,
    create_guardrail_verdict_ref,
    create_lineage,
)
from .diff import structured_diff
from .errors import BASE_VERSION_CONFLICT, DUPLICATE_DELTA_CONFLICT, GUARDRAIL_NOT_PASS, CandidateError
from .store import CandidateRepository


class _CommitterRuntimeContext(NamedTuple):
    repository: CandidateRepository
    repository_binding: Any | None


class CandidateCommitter:
    __slots__ = ("_runtime_context",)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_runtime_context" and hasattr(self, "_runtime_context"):
            raise AttributeError("Committer runtime context is immutable")
        object.__setattr__(self, name, value)

    def __init__(
        self,
        repository: CandidateRepository,
        repository_binding: Any | None = None,
        *,
        allow_test_repository_binding: bool = False,
    ) -> None:
        trusted_repository_binding = None
        if repository_binding is not None:
            from aipe_vnext_m2.governance.repository_binding import validate_trusted_repository_binding

            trusted = validate_trusted_repository_binding(repository_binding)
            if trusted.trust_domain == "TEST_RUNTIME" and not allow_test_repository_binding:
                raise CandidateError(
                    GUARDRAIL_NOT_PASS,
                    "Test repository binding is unavailable outside test runtime setup",
                )
            if trusted.repository is not repository:
                raise CandidateError(GUARDRAIL_NOT_PASS, "Committer repository binding mismatch")
            trusted_repository_binding = trusted
        self._runtime_context = _CommitterRuntimeContext(
            repository, trusted_repository_binding
        )

    @property
    def repository(self) -> CandidateRepository:
        return self._runtime_context.repository

    @property
    def repository_binding(self) -> Any | None:
        return self._runtime_context.repository_binding

    def commit(self, *args, **kwargs):
        with self.repository.exclusive():
            return self._commit(*args, **kwargs)

    def _commit(
        self,
        delta_value: Mapping[str, Any],
        verdict_value: Mapping[str, Any],
        authority_snapshot_value: Mapping[str, Any] | None = None,
        authority_evaluation_binding_value: Mapping[str, Any] | None = None,
    ) -> Dict[str, Any]:
        if (
            self.repository_binding is not None
            and self.repository_binding.repository is not self.repository
        ):
            raise CandidateError(GUARDRAIL_NOT_PASS, "Committer repository binding mismatch")
        delta = create_delta(delta_value)
        existing = self.repository.find_receipt(delta["base_candidate_id"], delta["delta_id"])
        base = self.repository.read(delta["base_candidate_id"], delta["base_candidate_version"])
        verdict = create_guardrail_verdict_ref(
            verdict_value,
            delta,
            candidate=base,
            authority_snapshot=authority_snapshot_value,
            authority_evaluation_binding=authority_evaluation_binding_value,
            repository_binding=self.repository_binding,
        )
        if existing is not None:
            stored_delta = self.repository.load_delta(delta["base_candidate_id"], delta["delta_id"])
            if existing.get("delta_hash") != delta["delta_hash"] or stored_delta["delta_hash"] != delta["delta_hash"]:
                raise CandidateError(DUPLICATE_DELTA_CONFLICT, delta["delta_id"])
            if content_hash(verdict) != existing.get("guardrail_binding_hash"):
                raise CandidateError(GUARDRAIL_NOT_PASS, "replay Guardrail binding differs")
            replay = copy.deepcopy(existing)
            replay["idempotency_verdict"] = "IDEMPOTENT_REPLAY"
            return create_commit_receipt(replay)
        submitted = self.repository.submit_delta(delta)
        if submitted["delta_hash"] != delta["delta_hash"]:
            raise CandidateError(DUPLICATE_DELTA_CONFLICT, delta["delta_id"])
        current = self.repository.read(delta["base_candidate_id"])
        if current["candidate_version"] != delta["base_candidate_version"]:
            raise CandidateError(
                BASE_VERSION_CONFLICT,
                f"expected {delta['base_candidate_version']}, current {current['candidate_version']}",
            )
        candidate = apply_delta(current, delta)
        diff = structured_diff(current, candidate)
        trace_refs = sorted(
            current.get("traceability_refs", []) + delta.get("trace_refs", []) + delta.get("authority_refs", []),
            key=lambda item: (item.get("ref_type", ""), item.get("ref_id", "")),
        )
        commit_id = f"COMMIT::{candidate['candidate_id']}::{candidate['candidate_version']:08d}"
        receipt = create_commit_receipt({
            "commit_id": commit_id,
            "candidate_id": candidate["candidate_id"],
            "candidate_version": candidate["candidate_version"],
            "base_candidate_version": delta["base_candidate_version"],
            "delta_id": delta["delta_id"],
            "delta_hash": delta["delta_hash"],
            "candidate_hash": candidate["candidate_hash"],
            "guardrail_verdict_ref": verdict["verdict_ref"],
            "guardrail_binding_hash": content_hash(verdict),
            "idempotency_verdict": "COMMITTED",
            "shadow_execution_id": verdict.get("shadow_execution_id", "SHADOW::R1::TEST"),
        })
        lineage = create_lineage({
            "candidate_id": candidate["candidate_id"],
            "candidate_version": candidate["candidate_version"],
            "previous_version": current["candidate_version"],
            "base_version": delta["base_candidate_version"],
            "delta_id": delta["delta_id"],
            "delta_hash": delta["delta_hash"],
            "producer_identity": delta["producer_identity"],
            "sequence": candidate["candidate_version"],
            "trace_refs": trace_refs,
        })
        trace = {
            "schema_version": "AIPE_M2_CANDIDATE_TRACE_V1",
            "candidate_id": candidate["candidate_id"],
            "candidate_version": candidate["candidate_version"],
            "delta_id": delta["delta_id"],
            "source_authority_refs": delta["authority_refs"],
            "decision_refs": delta["decision_dependencies"],
            "assumption_refs": delta["assumption_dependencies"],
            "capability_refs": delta["capability_dependencies"],
            "trace_refs": trace_refs,
        }
        from aipe_vnext_m2.production.execution_admission import before_candidate_commit, after_candidate_commit
        before_candidate_commit(self.repository,current,delta)
        self.repository.publish_version(candidate, delta, receipt, lineage, diff, trace)
        after_candidate_commit(self.repository,receipt)
        return copy.deepcopy(receipt)
