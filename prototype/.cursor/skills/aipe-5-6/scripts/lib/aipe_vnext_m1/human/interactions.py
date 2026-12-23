from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from aipe_vnext_m1.contracts import ContractValidator
from aipe_vnext_m1.persistence import StoreConflict
from aipe_vnext_m1.runtime import ExecutionContext
from aipe_vnext_m1.delivery.review_surface import (HumanReviewSurfaceReadinessGuard,
                                                    human_review_entry_summary)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


ROUTING_FIELDS = {"next_node", "resume_node", "target_node", "execute_node"}
INTERACTION_CONTRACTS = {
    "HUMAN_REVIEW_TASK": "AIPE_HUMAN_REVIEW_TASK_V1",
    "HUMAN_OPTION_DECISION": "AIPE_HUMAN_OPTION_DECISION_V1",
}


def parse_human_interaction_literal(value: str) -> Tuple[str, Dict[str, Any]]:
    normalized = value.strip()
    if normalized in {"FUNCTIONAL_REVIEW_PASS", "RUN_ENHANCED_SECURITY", "SKIP_ENHANCED_SECURITY"}:
        return normalized, {}
    if normalized == "RETURN_WITH_NOTES":
        return normalized, {"notes": ""}
    if normalized.startswith("RETURN_WITH_NOTES:"):
        return "RETURN_WITH_NOTES", {"notes": normalized.split(":", 1)[1].strip()}
    raise ValueError("UNSUPPORTED_HUMAN_INTERACTION_LITERAL")


def bind_human_interaction_literal(value: str, interaction: Mapping[str, Any], *, responder: str,
                                   responded_at: Optional[str] = None,
                                   response_id: Optional[str] = None) -> Dict[str, Any]:
    decision, payload = parse_human_interaction_literal(value)
    return {
        "schema_version": "AIPE_HUMAN_INTERACTION_RESPONSE_V1",
        "response_id": response_id or f"interaction-response-{uuid.uuid4().hex}",
        "interaction_id": interaction["interaction_id"],
        "suspended_execution_id": interaction["suspended_execution_id"],
        "decision": decision,
        "responder": responder,
        "responded_at": responded_at or _now(),
        "candidate_hashes": dict(interaction.get("candidate_hashes", {})),
        "payload": payload,
    }


class HumanInteractionManager:
    """Owns non-Gate review/option interactions and their suspended snapshots."""

    def __init__(self, dispatcher: Any, validator: ContractValidator) -> None:
        self.dispatcher = dispatcher
        self.validator = validator

    def _event(self, context: ExecutionContext, event_type: str, payload: Mapping[str, Any]) -> None:
        self.dispatcher._event(context, event_type, dict(payload))

    @staticmethod
    def _view(kind: str, baseline_summary: Mapping[str, Any],
              review_entry: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        if kind == "HUMAN_REVIEW_TASK":
            if not review_entry:
                raise ValueError("FUNCTIONAL_REVIEW_REQUIRES_READY_SURFACE")
            return {
                "language": "zh-CN",
                "question": "当前实现的功能、页面、流程和业务行为是否已经基本达到可封版状态，可以进入最终发布候选流程？",
                "choices": [
                    {"decision": "FUNCTIONAL_REVIEW_PASS", "label": "功能测试通过，可以进入封版流程"},
                    {"decision": "RETURN_WITH_NOTES", "label": "需要修改"},
                ],
                "baseline_summary": dict(baseline_summary),
                "review_entry": {"address": review_entry["entry"],
                                 "surface_type": review_entry["surface_type"]},
                "environment_status": {
                    "frontend": review_entry["frontend_status"],
                    "backend": review_entry["backend_status"],
                    "fixture": review_entry["fixture_status"],
                },
                "test_identities": list(review_entry["identities"]),
                "review_guide": list(review_entry["instructions"]),
                "scope_notes": list(review_entry.get("scope_notes", ())),
            }
        return {
            "language": "zh-CN",
            "question": "基础安全检查已通过。是否额外运行增强安全审查？",
            "choices": [
                {"decision": "RUN_ENHANCED_SECURITY", "label": "运行增强安全审查"},
                {"decision": "SKIP_ENHANCED_SECURITY", "label": "跳过增强安全审查"},
            ],
            "mandatory_baseline_security": "PASS",
            "recommendation": "RUN_ENHANCED_SECURITY",
            "cost_notice": "增强安全审查可能增加执行时间与计算成本；选择权由人类保留。",
        }

    def open(self, context: ExecutionContext, *, kind: str, interaction_id: str,
             baseline_summary: Mapping[str, Any], candidate_hashes: Mapping[str, str],
             review_surface: Optional[Mapping[str, Any]] = None,
             review_surface_ref: Optional[str] = None) -> Dict[str, Any]:
        if kind not in INTERACTION_CONTRACTS:
            raise ValueError("UNKNOWN_HUMAN_INTERACTION_KIND")
        if kind == "HUMAN_REVIEW_TASK" and baseline_summary.get("status") != "PASS":
            raise ValueError("FUNCTIONAL_REVIEW_REQUIRES_BASELINE_VALIDATION_PASS")
        review_entry = None
        if kind == "HUMAN_REVIEW_TASK":
            snapshot = self.dispatcher.snapshots.load() or {}
            current_surface = snapshot.get("human_review_surface", {})
            if not review_surface or current_surface.get("status") != "READY":
                raise ValueError("FUNCTIONAL_REVIEW_REQUIRES_READY_SURFACE")
            HumanReviewSurfaceReadinessGuard.require_ready(
                review_surface, construction_hash=str(current_surface.get("construction_hash", "")),
                baseline_validation_ref=str(current_surface.get("baseline_validation_ref", "")),
                fixture_hash=str(current_surface.get("fixture_hash", "")))
            review_entry = human_review_entry_summary(review_surface)
            review_surface_ref = review_surface_ref or str(current_surface.get("artifact_ref", ""))
            if not review_surface_ref:
                raise ValueError("FUNCTIONAL_REVIEW_SURFACE_REFERENCE_REQUIRED")
        if kind == "HUMAN_OPTION_DECISION" and baseline_summary.get("mandatory_baseline_security") != "PASS":
            raise ValueError("SECURITY_OPTION_REQUIRES_MANDATORY_BASELINE_SECURITY_PASS")
        existing = self.dispatcher.human_interactions.load(interaction_id)
        if existing and existing.get("status") == "OPEN":
            return existing
        revision = 1 if existing is None else int(existing["revision"]) + 1
        value: Dict[str, Any] = {
            "schema_version": INTERACTION_CONTRACTS[kind], "interaction_id": interaction_id,
            "interaction_kind": kind, "status": "OPEN", "resume_node": context.current_node,
            "suspended_execution_id": context.execution_id, "graph_id": context.graph_id,
            "graph_version": context.graph_version, "candidate_hashes": dict(candidate_hashes),
            "created_at": _now(), "revision": revision,
            "human_view": self._view(kind, baseline_summary, review_entry),
            "runtime_context": {
                "project_id": context.project_id, "profile": context.profile,
                "correlation_id": context.correlation_id, "causation_id": context.causation_id,
            },
        }
        if kind == "HUMAN_REVIEW_TASK":
            value.update(review_type="FUNCTIONAL_RELEASE_CANDIDATE_REVIEW",
                         allowed_decisions=["FUNCTIONAL_REVIEW_PASS", "RETURN_WITH_NOTES"],
                         review_surface_ref=review_surface_ref,
                         review_entry_summary=review_entry)
        else:
            value.update(option_type="ENHANCED_SECURITY_REVIEW",
                         allowed_decisions=["RUN_ENHANCED_SECURITY", "SKIP_ENHANCED_SECURITY"])
        validation = self.validator.validate(value["schema_version"], value)
        if not validation.valid:
            raise ValueError("INVALID_HUMAN_INTERACTION:" + ";".join(validation.findings))
        self.dispatcher.human_interactions.append(value)
        snapshot = self.dispatcher.snapshots.load() or {}
        suspended = {
            "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1", "execution_id": context.execution_id,
            "graph_id": context.graph_id, "current_node": context.current_node, "status": "SUSPENDED",
            "suspended_interaction_ref": interaction_id, "interaction_kind": kind,
            "suspension_reason": kind, "resume_node": context.current_node,
            "suspended_execution_id": context.execution_id,
            "repair_round": snapshot.get("repair_round", 0),
            "security_remediation_round": snapshot.get("security_remediation_round", 0),
            "enhanced_security_decision": snapshot.get("enhanced_security_decision", "NOT_YET_MADE"),
            "node_visits": snapshot.get("node_visits", {}),
            "edge_traversals": snapshot.get("edge_traversals", {}), "updated_at": _now(),
        }
        if kind == "HUMAN_REVIEW_TASK":
            suspended["human_review_surface"] = dict(snapshot["human_review_surface"],
                                                      status="ACTIVE_FOR_REVIEW")
        self.dispatcher.snapshots.save(suspended)
        self._event(context, "HUMAN_INTERACTION_REQUESTED", {"interaction_id": interaction_id, "kind": kind})
        return value

    def close(self, interaction: Mapping[str, Any], response_ref: str) -> Dict[str, Any]:
        current = self.dispatcher.human_interactions.load(str(interaction["interaction_id"]))
        if current and current.get("status") == "CLOSED" and current.get("response_ref") == response_ref:
            return current
        if not current or current.get("status") != "OPEN":
            raise ValueError("HUMAN_INTERACTION_NOT_ACTIVE")
        closed = dict(current, status="CLOSED", closed_at=_now(), response_ref=response_ref,
                      revision=int(current["revision"]) + 1)
        contract_id = str(closed["schema_version"])
        validation = self.validator.validate(contract_id, closed)
        if not validation.valid:
            raise ValueError("INVALID_CLOSED_HUMAN_INTERACTION:" + ";".join(validation.findings))
        self.dispatcher.human_interactions.append(closed)
        return closed


@dataclass(frozen=True)
class HumanInteractionResult:
    status: str
    interaction_id: str
    target_node: str
    resumed: bool
    resume_result: Any = None


class HumanInteractionProcessor:
    """Atomically records a non-Gate decision before invoking auto-resume."""

    def __init__(self, manager: HumanInteractionManager, graph: Mapping[str, Any], *,
                 commit_hook: Optional[Callable[[str], None]] = None) -> None:
        self.manager = manager
        self.dispatcher = manager.dispatcher
        self.validator = manager.validator
        self.graph = dict(graph)
        self.commit_hook = commit_hook

    def _hook(self, stage: str) -> None:
        if self.commit_hook:
            self.commit_hook(stage)

    def _event(self, journal: Mapping[str, Any], event_type: str, suffix: str,
               payload: Mapping[str, Any]) -> None:
        interaction = journal["source_interaction"]
        runtime_context = interaction.get("runtime_context", {})
        self.dispatcher.events.append({
            "schema_version": "AIPE_RUNTIME_EVENT_V1",
            "event_id": f"interaction-{journal['commit_id']}-{suffix}",
            "event_type": event_type, "occurred_at": journal["prepared_at"],
            "project_id": runtime_context.get("project_id", "UNKNOWN_PROJECT"),
            "profile": runtime_context.get("profile", "UNKNOWN_PROFILE"),
            "execution_id": interaction["suspended_execution_id"],
            "correlation_id": runtime_context.get("correlation_id", journal["commit_id"]),
            "causation_id": runtime_context.get("causation_id", "ROOT"),
            "graph_id": interaction["graph_id"], "graph_version": interaction["graph_version"],
            "node_id": interaction["resume_node"], "payload": dict(payload), "evidence_refs": [],
        })

    def _target(self, interaction: Mapping[str, Any], decision: str) -> str:
        trigger = "HUMAN_RETURNED" if decision == "RETURN_WITH_NOTES" else decision
        matches = [edge for edge in self.graph.get("edges", [])
                   if edge.get("from") == interaction["resume_node"] and edge.get("on") == trigger]
        if len(matches) != 1:
            raise RuntimeError("HUMAN_INTERACTION_RESUME_GRAPH_CARDINALITY")
        return str(matches[0]["to"])

    @staticmethod
    def _fingerprint(response: Mapping[str, Any], interaction: Mapping[str, Any]) -> str:
        material = {"response": response, "source_revision": interaction["revision"],
                    "graph_id": interaction["graph_id"], "graph_version": interaction["graph_version"]}
        return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def _validate(self, response: Dict[str, Any], interaction: Mapping[str, Any]) -> None:
        if ROUTING_FIELDS.intersection(response):
            raise ValueError("HUMAN_INTERACTION_ROUTING_FIELDS_FORBIDDEN")
        validation = self.validator.validate("AIPE_HUMAN_INTERACTION_RESPONSE_V1", response)
        if not validation.valid:
            raise ValueError("INVALID_HUMAN_INTERACTION_RESPONSE:" + ";".join(validation.findings))
        if interaction.get("status") != "OPEN" or response["interaction_id"] != interaction["interaction_id"]:
            raise ValueError("HUMAN_INTERACTION_NOT_ACTIVE")
        if response["suspended_execution_id"] != interaction["suspended_execution_id"]:
            raise ValueError("STALE_HUMAN_INTERACTION_EXECUTION")
        if response["decision"] not in interaction["allowed_decisions"]:
            raise ValueError("HUMAN_INTERACTION_DECISION_NOT_ALLOWED")
        if response.get("candidate_hashes") != interaction.get("candidate_hashes"):
            raise ValueError("STALE_HUMAN_INTERACTION_CANDIDATE_HASH")
        snapshot = self.dispatcher.snapshots.load() or {}
        if snapshot.get("status") != "SUSPENDED" or snapshot.get("suspended_interaction_ref") != interaction["interaction_id"]:
            raise ValueError("STALE_HUMAN_INTERACTION_SNAPSHOT")
        if interaction.get("interaction_kind") == "HUMAN_REVIEW_TASK":
            surface_state = snapshot.get("human_review_surface", {})
            surface = self.dispatcher.review_surfaces.load(str(surface_state.get("surface_id", "")))
            if not surface or surface_state.get("status") != "ACTIVE_FOR_REVIEW":
                raise ValueError("HUMAN_REVIEW_SURFACE_UNAVAILABLE")
            HumanReviewSurfaceReadinessGuard.require_ready(
                surface, construction_hash=str(surface_state.get("construction_hash", "")),
                baseline_validation_ref=str(surface_state.get("baseline_validation_ref", "")),
                fixture_hash=str(surface_state.get("fixture_hash", "")))

    def _prepare(self, response: Dict[str, Any], interaction: Dict[str, Any]) -> Dict[str, Any]:
        fingerprint = self._fingerprint(response, interaction)
        value = {
            "schema_version": "AIPE_HUMAN_INTERACTION_COMMIT_V1",
            "commit_id": fingerprint[:24], "interaction_id": interaction["interaction_id"],
            "source_revision": interaction["revision"], "decision_fingerprint": fingerprint,
            "status": "PREPARED", "prepared_at": _now(),
            "target_node": self._target(interaction, response["decision"]),
            "response": response, "source_interaction": interaction,
        }
        self.dispatcher.human_interaction_commits.prepare(value)
        self._event(value, "HUMAN_INTERACTION_RESPONSE_COMMIT_PREPARED", "prepared",
                    {"interaction_id": interaction["interaction_id"], "commit_id": value["commit_id"]})
        self._hook("PREPARED")
        return self.dispatcher.human_interaction_commits.load(interaction["interaction_id"], interaction["revision"])

    def _commit(self, journal: Dict[str, Any]) -> None:
        response, interaction = journal["response"], journal["source_interaction"]
        path = self.dispatcher.human_interaction_responses.commit(response)
        self._event(journal, "HUMAN_INTERACTION_RESPONSE_RECEIVED", "received",
                    {"interaction_id": interaction["interaction_id"], "response_id": response["response_id"]})
        self._hook("RESPONSE_COMMITTED")
        self.manager.close(interaction, str(path))
        self._event(journal, "HUMAN_INTERACTION_CLOSED", "closed",
                    {"interaction_id": interaction["interaction_id"], "response_ref": str(path)})
        self._hook("INTERACTION_CLOSED")
        snapshot = self.dispatcher.snapshots.load() or {}
        decision = response["decision"]
        enhanced = snapshot.get("enhanced_security_decision", "NOT_YET_MADE")
        if decision == "RUN_ENHANCED_SECURITY":
            enhanced = "REQUESTED_BY_HUMAN"
        elif decision == "SKIP_ENHANCED_SECURITY":
            enhanced = "SKIPPED_BY_HUMAN"
        ready = {
            "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1", "execution_id": interaction["suspended_execution_id"],
            "graph_id": interaction["graph_id"], "current_node": journal["target_node"], "status": "READY",
            "repair_round": snapshot.get("repair_round", 0),
            "security_remediation_round": snapshot.get("security_remediation_round", 0),
            "enhanced_security_decision": enhanced, "human_response_ref": response["response_id"],
            "node_visits": snapshot.get("node_visits", {}), "edge_traversals": snapshot.get("edge_traversals", {}),
            "updated_at": journal["prepared_at"],
        }
        surface_state = snapshot.get("human_review_surface")
        if surface_state:
            ready["human_review_surface"] = dict(surface_state)
            if decision == "RETURN_WITH_NOTES":
                ready["human_review_surface"]["status"] = "STALE"
                surface = self.dispatcher.review_surfaces.load(str(surface_state.get("surface_id", "")))
                if surface:
                    stale = dict(surface)
                    stale["lifecycle"] = dict(surface["lifecycle"], status="STALE",
                                              lease_or_liveness_status="UNKNOWN")
                    self.dispatcher.review_surfaces.append(stale)
                    self._event(journal, "REVIEW_SURFACE_STALE", "surface-stale",
                                {"surface_id": surface["surface_id"],
                                 "reason": "FUNCTIONAL_REVIEW_RETURN_WITH_NOTES"})
        self.dispatcher.snapshots.save(ready)
        self._hook("SNAPSHOT_READY")
        self._event(journal, "HUMAN_INTERACTION_RESPONSE_COMMITTED", "committed",
                    {"interaction_id": interaction["interaction_id"], "commit_id": journal["commit_id"],
                     "target_node": journal["target_node"]})
        self.dispatcher.human_interaction_commits.mark_committed(
            interaction["interaction_id"], interaction["revision"], journal["decision_fingerprint"], _now())
        self._hook("COMMIT_FINALIZED")

    def process(self, response: Dict[str, Any], *, resume_callback: Callable[[str], Any]) -> HumanInteractionResult:
        interaction_id = str(response.get("interaction_id", ""))
        journal = self.dispatcher.human_interaction_commits.load(interaction_id)
        interaction = self.dispatcher.human_interactions.load(interaction_id)
        if journal:
            if not interaction:
                interaction = journal["source_interaction"]
            if self._fingerprint(response, journal["source_interaction"]) != journal["decision_fingerprint"]:
                raise StoreConflict("HUMAN_INTERACTION_DECISION_CONFLICT")
            if journal.get("status") != "COMMITTED":
                self._commit(journal)
        else:
            if not interaction:
                raise ValueError("UNKNOWN_HUMAN_INTERACTION")
            self._validate(response, interaction)
            journal = self._prepare(response, interaction)
            self._commit(journal)
        receipt = self.dispatcher.human_interaction_resume_receipts.load(interaction_id)
        if receipt and receipt.get("status") == "COMPLETED":
            return HumanInteractionResult("IDEMPOTENT_REPLAY", interaction_id, journal["target_node"], False)
        self.dispatcher.human_interaction_resume_receipts.save({
            "interaction_id": interaction_id, "response_id": response["response_id"], "status": "STARTED",
            "target_node": journal["target_node"], "updated_at": _now(),
        })
        result = resume_callback(journal["target_node"])
        self.dispatcher.human_interaction_resume_receipts.save({
            "interaction_id": interaction_id, "response_id": response["response_id"], "status": "COMPLETED",
            "target_node": journal["target_node"], "result": str(result), "updated_at": _now(),
        })
        return HumanInteractionResult("AUTO_RESUMED", interaction_id, journal["target_node"], True, result)
