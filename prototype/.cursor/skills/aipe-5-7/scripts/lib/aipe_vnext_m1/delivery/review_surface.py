from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from aipe_vnext_m1.contracts import ContractValidator
from aipe_vnext_m1.runtime import ExecutionContext


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


SURFACE_BLOCKERS = frozenset({
    "HUMAN_REVIEW_SURFACE_UNAVAILABLE", "FRONTEND_START_FAILED", "BACKEND_START_FAILED",
    "FRONTEND_HEALTH_FAILED", "BACKEND_HEALTH_FAILED", "TEST_IDENTITY_UNAVAILABLE",
    "FIXTURE_DATA_NOT_READY", "REVIEW_SURFACE_PORT_CONFLICT", "REVIEW_SURFACE_STALE",
})


def build_review_surface_preparation_request(
        context: ExecutionContext, *, engineering_baseline_ref: str,
        construction_result_ref: str, baseline_validation_ref: str,
        surface_requirement: Mapping[str, Any], expected_roles: Tuple[str, ...],
        required_scenarios: Tuple[str, ...], fixture_hash: str,
        authorized_execution_envelope_ref: str, construction_hash: str) -> Dict[str, Any]:
    """Builds structured Host input without embedding shell commands."""
    if not context.authorization_ref or context.authorization_ref != authorized_execution_envelope_ref:
        raise PermissionError("REVIEW_SURFACE_REQUIRES_ACTIVE_AUTHORIZED_ENVELOPE")
    return {
        "schema_version": "AIPE_HUMAN_REVIEW_SURFACE_PREPARATION_REQUEST_V1",
        "execution_id": context.execution_id, "project_root": context.project_root,
        "engineering_baseline_ref": engineering_baseline_ref,
        "construction_result_ref": construction_result_ref,
        "baseline_validation_ref": baseline_validation_ref,
        "surface_requirement": dict(surface_requirement),
        "expected_roles": list(expected_roles),
        "fixture_requirement": {"required_scenarios": list(required_scenarios),
                                "expected_fixture_hash": fixture_hash},
        "authorized_execution_envelope_ref": authorized_execution_envelope_ref,
        "construction_hash": construction_hash,
    }


class HumanReviewSurfaceReadinessGuard:
    """Fail-closed validation for the current surface generation."""

    @staticmethod
    def validate(surface: Mapping[str, Any], *, construction_hash: str,
                 baseline_validation_ref: str, fixture_hash: str) -> Tuple[str, ...]:
        findings = []
        surface_type = surface.get("surface_type")
        frontend = surface.get("frontend") if isinstance(surface.get("frontend"), Mapping) else {}
        backend = surface.get("backend") if isinstance(surface.get("backend"), Mapping) else {}
        identity = surface.get("test_identity") if isinstance(surface.get("test_identity"), Mapping) else {}
        fixture = surface.get("fixture_data") if isinstance(surface.get("fixture_data"), Mapping) else {}
        instructions = surface.get("review_instructions") if isinstance(surface.get("review_instructions"), Mapping) else {}
        lifecycle = surface.get("lifecycle") if isinstance(surface.get("lifecycle"), Mapping) else {}
        provenance = surface.get("provenance") if isinstance(surface.get("provenance"), Mapping) else {}
        if surface_type in {"LOCAL_WEB_APP", "REMOTE_WEB_APP"}:
            if frontend.get("required") is not True or not frontend.get("url"):
                findings.append("VERIFIED_FRONTEND_URL_REQUIRED")
            if frontend.get("health_status") != "READY":
                findings.append("FRONTEND_HEALTH_NOT_READY")
        elif frontend.get("required") and frontend.get("health_status") != "READY":
            findings.append("FRONTEND_HEALTH_NOT_READY")
        if backend.get("required") and (not backend.get("url") or backend.get("health_status") != "READY"):
            findings.append("BACKEND_HEALTH_NOT_READY")
        if not identity.get("available") or not identity.get("identities"):
            findings.append("TEST_IDENTITY_UNAVAILABLE")
        if not fixture.get("ready") or not fixture.get("required_scenarios_covered"):
            findings.append("FIXTURE_DATA_NOT_READY")
        if not instructions.get("available") or not instructions.get("summary") or not instructions.get("steps"):
            findings.append("REVIEW_INSTRUCTIONS_UNAVAILABLE")
        if lifecycle.get("status") not in {"READY", "ACTIVE_FOR_REVIEW"}:
            findings.append("SURFACE_LIFECYCLE_NOT_ACTIVE")
        if lifecycle.get("lease_or_liveness_status") not in {"ACTIVE", "NOT_APPLICABLE"}:
            findings.append("SURFACE_LIVENESS_NOT_ACTIVE")
        if provenance.get("construction_hash") != construction_hash:
            findings.append("STALE_CONSTRUCTION_HASH")
        if provenance.get("baseline_validation_ref") != baseline_validation_ref:
            findings.append("STALE_BASELINE_VALIDATION_REF")
        if provenance.get("fixture_hash") != fixture_hash or fixture.get("fixture_hash") != fixture_hash:
            findings.append("STALE_FIXTURE_HASH")
        if not surface.get("evidence_refs"):
            findings.append("SURFACE_EVIDENCE_REQUIRED")
        return tuple(findings)

    @classmethod
    def require_ready(cls, surface: Mapping[str, Any], **bindings: str) -> None:
        findings = cls.validate(surface, **bindings)
        if findings:
            raise ValueError("HUMAN_REVIEW_SURFACE_NOT_READY:" + ";".join(findings))

    @classmethod
    def readiness(cls, surface: Mapping[str, Any], **bindings: str) -> Dict[str, Any]:
        findings = cls.validate(surface, **bindings)
        return {
            "schema_version": "AIPE_HUMAN_REVIEW_SURFACE_READINESS_V1",
            "surface_id": str(surface.get("surface_id", "UNKNOWN")),
            "status": "FAIL" if findings else "PASS", "checked_at": _now(),
            "construction_hash": bindings["construction_hash"],
            "baseline_validation_ref": bindings["baseline_validation_ref"],
            "fixture_hash": bindings["fixture_hash"], "findings": list(findings),
            "evidence_refs": list(surface.get("evidence_refs") or ["review-surface-readiness-failed"]),
        }


def human_review_entry_summary(surface: Mapping[str, Any]) -> Dict[str, Any]:
    frontend, backend = surface["frontend"], surface["backend"]
    entry = frontend.get("url") or backend.get("url")
    return {
        "surface_type": surface["surface_type"], "entry": entry,
        "frontend_status": frontend["health_status"], "backend_status": backend["health_status"],
        "fixture_status": "READY", "identities": list(surface["test_identity"]["identities"]),
        "instructions": list(surface["review_instructions"]["steps"]),
        "scope_notes": list(surface["review_instructions"].get("scope_notes", ())),
    }


class HumanReviewSurfaceManager:
    """Persists Host-prepared surfaces, readiness evidence, and lifecycle events."""

    def __init__(self, dispatcher: Any, validator: ContractValidator) -> None:
        self.dispatcher = dispatcher
        self.validator = validator

    def _event(self, context: ExecutionContext, event_type: str, payload: Mapping[str, Any]) -> None:
        self.dispatcher._event(context, event_type, dict(payload))

    def prepare(self, context: ExecutionContext, *, request: Mapping[str, Any],
                provider: Callable[[Mapping[str, Any], int], Mapping[str, Any]],
                construction_hash: str, baseline_validation_ref: str,
                fixture_hash: str, max_attempts: int = 3) -> Dict[str, Any]:
        request_validation = self.validator.validate(
            "AIPE_HUMAN_REVIEW_SURFACE_PREPARATION_REQUEST_V1", request)
        if not request_validation.valid:
            raise ValueError("INVALID_REVIEW_SURFACE_PREPARATION_REQUEST:" +
                             ";".join(request_validation.findings))
        if max_attempts < 1 or max_attempts > 3:
            raise ValueError("REVIEW_SURFACE_PREPARATION_MAX_ATTEMPTS_INVALID")
        for attempt in range(1, max_attempts + 1):
            self._event(context, "REVIEW_SURFACE_PREPARATION_STARTED", {"attempt": attempt})
            result = dict(provider(request, attempt))
            if result.get("attempt") != attempt:
                raise ValueError("REVIEW_SURFACE_PREPARATION_ATTEMPT_MISMATCH")
            if result.get("status") == "READY":
                return self.commit_ready(
                    context, result, construction_hash=construction_hash,
                    baseline_validation_ref=baseline_validation_ref, fixture_hash=fixture_hash)
            validation = self.validator.validate(
                "AIPE_HUMAN_REVIEW_SURFACE_PREPARATION_RESULT_V1", result)
            if not validation.valid:
                raise ValueError("INVALID_REVIEW_SURFACE_PREPARATION_RESULT:" +
                                 ";".join(validation.findings))
            if result["status"] == "REPAIRABLE" and attempt < max_attempts:
                continue
            code = result.get("blocker", {}).get("code", "HUMAN_REVIEW_SURFACE_UNAVAILABLE")
            raise RuntimeError(code)
        raise RuntimeError("HUMAN_REVIEW_SURFACE_UNAVAILABLE")

    def commit_ready(self, context: ExecutionContext, result: Mapping[str, Any], *,
                     construction_hash: str, baseline_validation_ref: str,
                     fixture_hash: str) -> Dict[str, Any]:
        validation = self.validator.validate("AIPE_HUMAN_REVIEW_SURFACE_PREPARATION_RESULT_V1", result)
        if not validation.valid:
            raise ValueError("INVALID_REVIEW_SURFACE_PREPARATION_RESULT:" + ";".join(validation.findings))
        if result.get("status") != "READY" or not isinstance(result.get("surface"), Mapping):
            blocker = result.get("blocker", {})
            code = blocker.get("code", "HUMAN_REVIEW_SURFACE_UNAVAILABLE")
            if code not in SURFACE_BLOCKERS:
                code = "HUMAN_REVIEW_SURFACE_UNAVAILABLE"
            raise RuntimeError(code)
        surface = dict(result["surface"])
        surface_validation = self.validator.validate("AIPE_HUMAN_REVIEW_SURFACE_V1", surface)
        if not surface_validation.valid:
            raise ValueError("INVALID_HUMAN_REVIEW_SURFACE:" + ";".join(surface_validation.findings))
        HumanReviewSurfaceReadinessGuard.require_ready(
            surface, construction_hash=construction_hash,
            baseline_validation_ref=baseline_validation_ref, fixture_hash=fixture_hash)
        existing = self.dispatcher.review_surfaces.load(surface["surface_id"])
        if existing == surface:
            self._event(context, "REVIEW_SURFACE_REVALIDATED", {"surface_id": surface["surface_id"]})
            return surface
        artifact_path = self.dispatcher.review_surfaces.append(surface)
        for index, evidence_ref in enumerate(surface["evidence_refs"]):
            evidence_key = hashlib.sha256(
                f"{surface['surface_id']}:{surface['provenance']}:{evidence_ref}".encode()).hexdigest()[:16]
            self.dispatcher.evidence.register({
                "schema_version": "AIPE_MACHINE_EVIDENCE_RECORD_V1",
                "evidence_id": f"{surface['surface_id']}-surface-{evidence_key}-{index}",
                "execution_id": context.execution_id, "node_id": context.current_node,
                "check": "HUMAN_REVIEW_SURFACE_READY", "input_hashes": context.input_hashes,
                "result": "PASS", "repair_round": 0, "artifact_refs": [evidence_ref, str(artifact_path)],
            })
        current = self.dispatcher.snapshots.load() or {}
        self.dispatcher.snapshots.save({
            "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1", "execution_id": context.execution_id,
            "graph_id": context.graph_id, "current_node": "MG_HUMAN_REVIEW_SURFACE_READY",
            "status": "READY", "repair_round": current.get("repair_round", 0),
            "security_remediation_round": current.get("security_remediation_round", 0),
            "enhanced_security_decision": current.get("enhanced_security_decision", "NOT_YET_MADE"),
            "node_visits": current.get("node_visits", {}), "edge_traversals": current.get("edge_traversals", {}),
            "human_review_surface": {
                "surface_id": surface["surface_id"], "status": "READY", "artifact_ref": str(artifact_path),
                "construction_hash": construction_hash, "baseline_validation_ref": baseline_validation_ref,
                "fixture_hash": fixture_hash,
            }, "updated_at": _now(),
        })
        self._event(context, "REVIEW_SURFACE_READY", {"surface_id": surface["surface_id"],
                                                       "artifact_ref": str(artifact_path)})
        return surface

    def mark_stale(self, context: ExecutionContext, surface: Mapping[str, Any], reason: str) -> Dict[str, Any]:
        stale = dict(surface)
        stale["lifecycle"] = dict(surface["lifecycle"], status="STALE", lease_or_liveness_status="UNKNOWN")
        self.dispatcher.review_surfaces.append(stale)
        self._event(context, "REVIEW_SURFACE_STALE", {"surface_id": surface["surface_id"], "reason": reason})
        return stale

    def release(self, context: ExecutionContext, surface: Mapping[str, Any], *, owned_handle: str) -> Dict[str, Any]:
        if surface["lifecycle"]["ownership_handle"] != owned_handle:
            raise PermissionError("REVIEW_SURFACE_CLEANUP_OWNERSHIP_MISMATCH")
        status = "EXTERNAL_OWNERSHIP" if surface["lifecycle"]["cleanup_policy"] == "EXTERNAL_OWNERSHIP" else "STOPPED"
        released = dict(surface)
        released["lifecycle"] = dict(surface["lifecycle"], status=status, lease_or_liveness_status="NOT_APPLICABLE")
        self.dispatcher.review_surfaces.append(released)
        self._event(context, "REVIEW_SURFACE_RELEASED", {"surface_id": surface["surface_id"], "status": status})
        return released


@dataclass(frozen=True)
class Candidate9ResumePlan:
    target_node: str
    preserve_interaction_id: Optional[str]
    interaction_actionable: bool
    replay_product_or_construction: bool
    terminal: bool


class Candidate9ResumePlanner:
    @staticmethod
    def assess(snapshot: Mapping[str, Any], *, interaction: Optional[Mapping[str, Any]] = None) -> Candidate9ResumePlan:
        node, status = snapshot.get("current_node"), snapshot.get("status")
        if node == "DELIVERY_COMPLETE" and status in {"COMPLETE", "DELIVERY_COMPLETE"}:
            return Candidate9ResumePlan("DELIVERY_COMPLETE", None, False, False, True)
        if status == "BASELINE_VALIDATION_PASS" and node in {"DELIVERY_CONSTRUCTION", "DELIVERY_BASELINE_VALIDATION"}:
            return Candidate9ResumePlan("DELIVERY_PREPARE_HUMAN_REVIEW_SURFACE", None, False, False, False)
        if node == "DELIVERY_HUMAN_FUNCTIONAL_REVIEW" and interaction and interaction.get("status") == "OPEN":
            return Candidate9ResumePlan("DELIVERY_PREPARE_HUMAN_REVIEW_SURFACE",
                                        str(interaction["interaction_id"]), False, False, False)
        raise ValueError("CANDIDATE9_RESUME_SOURCE_NOT_SUPPORTED")
