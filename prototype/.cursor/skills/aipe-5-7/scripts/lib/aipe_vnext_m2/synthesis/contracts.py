"""Typed, content-addressed contracts for R3 synthesis.

These contracts structure auditable product proposals. They do not prescribe a
unique page, action, field or placement result and never expose hidden reasoning.
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Sequence


class SynthesisContractError(ValueError):
    pass


class SynthesisFailure(str, Enum):
    CONTEXT_INCOMPLETE = "CONTEXT_INCOMPLETE"
    MATERIAL_DECISION_REQUIRED = "MATERIAL_DECISION_REQUIRED"
    AUTHORITY_CONFLICT = "AUTHORITY_CONFLICT"
    GUARDRAIL_BLOCK = "GUARDRAIL_BLOCK"
    GUARDRAIL_COVERAGE_INCOMPLETE = "GUARDRAIL_COVERAGE_INCOMPLETE"
    CAPABILITY_NOT_ESTABLISHED = "CAPABILITY_NOT_ESTABLISHED"
    SYNTHESIS_OUTPUT_INVALID = "SYNTHESIS_OUTPUT_INVALID"
    DELTA_SCHEMA_INVALID = "DELTA_SCHEMA_INVALID"
    BASE_VERSION_CONFLICT = "BASE_VERSION_CONFLICT"
    SYNTHESIS_REPAIR_EXHAUSTED = "SYNTHESIS_REPAIR_EXHAUSTED"
    HOST_EXECUTION_FAILED = "HOST_EXECUTION_FAILED"
    REPAIR_AUTHORITY_DRIFT = "REPAIR_AUTHORITY_DRIFT"


class CapabilitySourceClass(str, Enum):
    ESTABLISHED_PRODUCT_CAPABILITY = "ESTABLISHED_PRODUCT_CAPABILITY"
    PLANNED_PRODUCT_CAPABILITY = "PLANNED_PRODUCT_CAPABILITY"
    PROPOSED_CAPABILITY_NEED = "PROPOSED_CAPABILITY_NEED"
    IMPLEMENTATION_AVAILABLE_CAPABILITY = "IMPLEMENTATION_AVAILABLE_CAPABILITY"
    EXTERNAL_AUTHORIZED_CAPABILITY = "EXTERNAL_AUTHORIZED_CAPABILITY"
    PROTOTYPE_ONLY_CAPABILITY = "PROTOTYPE_ONLY_CAPABILITY"
    FIXTURE_ONLY_CAPABILITY = "FIXTURE_ONLY_CAPABILITY"


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class CapabilityAuthorityEnvelope:
    """Frozen pre-synthesis capability authority; proposals never populate it."""

    established_refs: tuple[str, ...]
    authority_facts: tuple[Mapping[str, Any], ...]
    authority_snapshot_identity: str
    authority_snapshot_hash: str
    envelope_hash: str

    @classmethod
    def from_snapshot(cls, snapshot: Mapping[str, Any]) -> "CapabilityAuthorityEnvelope":
        facts = tuple(sorted((
            copy.deepcopy(dict(fact))
            for fact in snapshot.get("facts", [])
            if fact.get("responsibility") == "CAPABILITY"
            and fact.get("effect", "ALLOW") == "ALLOW"
            and fact.get("status", "ACTIVE") == "ACTIVE"
            and fact.get("capability_status") in {"ESTABLISHED", "EXTERNAL_AUTHORIZED"}
        ), key=lambda item: (str(item.get("subject_ref")), str(item.get("fact_id")))))
        refs = tuple(sorted({str(fact["subject_ref"]) for fact in facts}))
        authority_payload = {
            "schema_version": "AIPE_M2_R3_CAPABILITY_AUTHORITY_FACT_SET_V1",
            "facts": list(facts),
        }
        payload = {
            "schema_version": "AIPE_M2_R3_CAPABILITY_AUTHORITY_ENVELOPE_V1",
            "established_refs": list(refs),
            "authority_snapshot_identity": str(snapshot.get("snapshot_id", "")),
            "authority_snapshot_hash": str(snapshot.get("authority_snapshot_hash", "")),
        }
        return cls(refs, facts, payload["authority_snapshot_identity"], payload["authority_snapshot_hash"],
                   canonical_hash(authority_payload))

    def contains(self, capability_ref: str) -> bool:
        return capability_ref in self.established_refs

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "AIPE_M2_R3_CAPABILITY_AUTHORITY_ENVELOPE_V1",
            "established_refs": list(self.established_refs),
            "authority_facts": copy.deepcopy(list(self.authority_facts)),
            "authority_snapshot_identity": self.authority_snapshot_identity,
            "authority_snapshot_hash": self.authority_snapshot_hash,
            "envelope_hash": self.envelope_hash,
        }


@dataclass(frozen=True)
class ProposedCapabilityNeed:
    capability_ref: str
    need_class: str
    authority_class: str = "PRODUCT_PROPOSAL"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "AIPE_M2_R3_PROPOSED_CAPABILITY_NEED_V1",
            "capability_ref": self.capability_ref,
            "need_class": self.need_class,
            "authority_class": self.authority_class,
            "established": False,
        }


@dataclass(frozen=True)
class RunAuthorityFreeze:
    """One immutable authority binding shared by an entire shadow execution."""

    shadow_execution_id: str
    run_authority_freeze_id: str
    authority_snapshot_id: str
    authority_snapshot_version: str
    authority_snapshot_hash: str
    guardrail_policy_id: str
    guardrail_policy_version: str
    guardrail_policy_hash: str
    accepted_decision_set_hash: str
    capability_authority_hash: str
    source_intent_hash: str
    design_system_hash: str
    freeze_hash: str

    @classmethod
    def create(
        cls,
        *,
        shadow_execution_id: str,
        snapshot: Mapping[str, Any],
        candidate: Mapping[str, Any],
        source_intent_refs: Sequence[str],
        design_system_refs: Sequence[str],
    ) -> "RunAuthorityFreeze":
        envelope = CapabilityAuthorityEnvelope.from_snapshot(snapshot)
        payload = {
            "schema_version": "AIPE_M2_R3_RUN_AUTHORITY_FREEZE_V1",
            "shadow_execution_id": shadow_execution_id,
            "run_authority_freeze_id": f"RUN_AUTHORITY_FREEZE::{shadow_execution_id}",
            "authority_snapshot_id": str(snapshot.get("snapshot_id", "")),
            "authority_snapshot_version": str(snapshot.get("snapshot_version", "")),
            "authority_snapshot_hash": str(snapshot.get("authority_snapshot_hash", "")),
            "guardrail_policy_id": str(snapshot.get("policy_identity", "")),
            "guardrail_policy_version": str(snapshot.get("policy_version", "")),
            "guardrail_policy_hash": str(snapshot.get("policy_hash", "")),
            "accepted_decision_set_hash": canonical_hash({
                "candidate_refs": candidate.get("decisions", []),
                "authority_facts": _responsibility_facts(snapshot, "DECISION"),
            }),
            "capability_authority_hash": envelope.envelope_hash,
            "source_intent_hash": canonical_hash(sorted(source_intent_refs)),
            "design_system_hash": canonical_hash(sorted(design_system_refs)),
        }
        return cls(**{key: value for key, value in payload.items() if key != "schema_version"}, freeze_hash=canonical_hash(payload))

    def validate_authority_core(
        self,
        *,
        snapshot: Mapping[str, Any],
        candidate: Mapping[str, Any],
        source_intent_refs: Sequence[str],
        design_system_refs: Sequence[str],
    ) -> None:
        actual = {
            "guardrail_policy_id": str(snapshot.get("policy_identity", "")),
            "guardrail_policy_version": str(snapshot.get("policy_version", "")),
            "guardrail_policy_hash": str(snapshot.get("policy_hash", "")),
            "accepted_decision_set_hash": canonical_hash({
                "candidate_refs": candidate.get("decisions", []),
                "authority_facts": _responsibility_facts(snapshot, "DECISION"),
            }),
            "capability_authority_hash": CapabilityAuthorityEnvelope.from_snapshot(snapshot).envelope_hash,
            "source_intent_hash": canonical_hash(sorted(source_intent_refs)),
            "design_system_hash": canonical_hash(sorted(design_system_refs)),
        }
        for field, value in actual.items():
            if value != getattr(self, field):
                raise SynthesisContractError(f"RUN_AUTHORITY_FREEZE_DRIFT:{field}")

    def validate_exact_snapshot(self, snapshot: Mapping[str, Any]) -> None:
        expected = (self.authority_snapshot_id, self.authority_snapshot_version, self.authority_snapshot_hash)
        actual = (str(snapshot.get("snapshot_id", "")), str(snapshot.get("snapshot_version", "")),
                  str(snapshot.get("authority_snapshot_hash", "")))
        if actual != expected:
            raise SynthesisContractError("RUN_AUTHORITY_FREEZE_DRIFT:authority_snapshot")

    def validate_exact_authority(
        self,
        *,
        snapshot: Mapping[str, Any],
        candidate: Mapping[str, Any],
        source_intent_refs: Sequence[str],
        design_system_refs: Sequence[str],
    ) -> None:
        """Fail before Host invocation if any frozen authority input drifts."""
        self.validate_exact_snapshot(snapshot)
        self.validate_authority_core(
            snapshot=snapshot,
            candidate=candidate,
            source_intent_refs=source_intent_refs,
            design_system_refs=design_system_refs,
        )

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": "AIPE_M2_R3_RUN_AUTHORITY_FREEZE_V1", **copy.deepcopy(self.__dict__)}


def classify_capability_proposals(
    result: "StructuredSynthesisResult", envelope: CapabilityAuthorityEnvelope
) -> tuple[ProposedCapabilityNeed, ...]:
    needs = []
    established_markers = {
        "ESTABLISHED", "ESTABLISHED_PRODUCT_CAPABILITY", "IMPLEMENTATION_AVAILABLE",
        "IMPLEMENTATION_AVAILABLE_CAPABILITY", "EXTERNAL_AUTHORIZED_CAPABILITY", "HARD_AUTHORITY",
    }
    for change in result.additions:
        if change.get("collection") != "capabilities" or not isinstance(change.get("entity"), Mapping):
            continue
        entity = change["entity"]
        capability_ref = str(entity.get("capability_id", ""))
        raw_claims = {str(entity.get(key, "")).upper() for key in (
            "capability_status", "authority_state", "authority_class", "source_class", "implementation_status",
        )}
        boolean_authority_claim = any(entity.get(key) is True for key in ("established", "implementation_available"))
        if not envelope.contains(capability_ref) and (raw_claims & established_markers or boolean_authority_claim):
            raise SynthesisContractError("PROPOSAL_CANNOT_CREATE_AUTHORITY")
        if not envelope.contains(capability_ref):
            need_class = str(entity.get("need_class", "MATERIAL_CURRENT_SOLUTION"))
            needs.append(ProposedCapabilityNeed(capability_ref, need_class))
    return tuple(needs)


def _responsibility_facts(snapshot: Mapping[str, Any], responsibility: str) -> list[Mapping[str, Any]]:
    return sorted(
        [copy.deepcopy(dict(fact)) for fact in snapshot.get("facts", [])
         if fact.get("responsibility") == responsibility and fact.get("status", "ACTIVE") == "ACTIVE"],
        key=lambda item: (str(item.get("subject_ref")), str(item.get("fact_id"))),
    )


@dataclass(frozen=True)
class ContextItem:
    item_id: str
    source_type: str
    source_ref: str
    authority_class: str
    why_included: str
    value: Any

    def __post_init__(self) -> None:
        if self.authority_class not in {
            "HARD_AUTHORITY", "ACCEPTED_DECISION", "PRODUCT_GOAL_INTENT",
            "PRODUCT_CONTEXT", "DESIGN_GUIDANCE", "CAPABILITY", "SOURCE",
            "SOLUTION_FREEDOM",
        }:
            raise SynthesisContractError(f"unsupported authority class: {self.authority_class}")
        if not all((self.item_id, self.source_type, self.source_ref, self.why_included)):
            raise SynthesisContractError("context provenance fields are required")

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id, "source_type": self.source_type,
            "source_ref": self.source_ref, "authority_class": self.authority_class,
            "why_included": self.why_included, "value": copy.deepcopy(self.value),
        }


@dataclass(frozen=True)
class ContextPackage:
    purpose: str
    scope: str
    global_items: tuple[ContextItem, ...]
    jit_items: tuple[ContextItem, ...]
    excluded_context: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema_version": "AIPE_M2_R3_SYNTHESIS_CONTEXT_V1",
            "purpose": self.purpose, "scope": self.scope,
            "global": [item.to_dict() for item in self.global_items],
            "jit": [item.to_dict() for item in self.jit_items],
            "excluded_context": list(self.excluded_context),
        }
        global_bytes = len(json.dumps(payload["global"], ensure_ascii=False).encode("utf-8"))
        jit_bytes = len(json.dumps(payload["jit"], ensure_ascii=False).encode("utf-8"))
        payload["size"] = {
            "global_item_count": len(self.global_items), "global_bytes": global_bytes,
            "jit_item_count": len(self.jit_items), "jit_bytes": jit_bytes,
        }
        payload["context_hash"] = canonical_hash(payload)
        return payload


@dataclass(frozen=True)
class WholeProductSkeleton:
    applications: tuple[Mapping[str, Any], ...]
    roles: tuple[Mapping[str, Any], ...]
    business_objects: tuple[Mapping[str, Any], ...]
    capabilities: tuple[Mapping[str, Any], ...]
    journeys: tuple[Mapping[str, Any], ...]
    workflows: tuple[Mapping[str, Any], ...]
    pages: tuple[Mapping[str, Any], ...]
    page_responsibilities: tuple[Mapping[str, Any], ...]
    navigation: tuple[Mapping[str, Any], ...]
    summary: str

    def __post_init__(self) -> None:
        required = (self.applications, self.roles, self.capabilities, self.journeys,
                    self.pages, self.page_responsibilities)
        if not all(required) or not self.summary.strip():
            raise SynthesisContractError("whole-product skeleton is incomplete")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "AIPE_M2_R3_WHOLE_PRODUCT_SKELETON_V1",
            "applications": copy.deepcopy(list(self.applications)),
            "roles": copy.deepcopy(list(self.roles)),
            "business_objects": copy.deepcopy(list(self.business_objects)),
            "capabilities": copy.deepcopy(list(self.capabilities)),
            "journeys": copy.deepcopy(list(self.journeys)),
            "workflows": copy.deepcopy(list(self.workflows)),
            "pages": copy.deepcopy(list(self.pages)),
            "page_responsibilities": copy.deepcopy(list(self.page_responsibilities)),
            "navigation": copy.deepcopy(list(self.navigation)), "summary": self.summary,
        }


@dataclass(frozen=True)
class SynthesisTask:
    task_id: str
    task_type: str
    scope: str
    candidate_id: str
    candidate_version: int
    goal_ref: str
    accepted_intent_ref: str
    decision_refs: tuple[str, ...]
    context_refs: tuple[str, ...]
    capability_refs: tuple[str, ...]
    design_refs: tuple[str, ...]
    authority_snapshot_ref: str
    expected_output: str = "PROPOSED_DELTA"

    def __post_init__(self) -> None:
        if self.expected_output != "PROPOSED_DELTA":
            raise SynthesisContractError("synthesis task output must be Proposed Delta")
        if self.task_type != "WHOLE_PRODUCT_SKELETON" and not any(
            ref.startswith("SKELETON::") for ref in self.context_refs
        ):
            raise SynthesisContractError("page/slice elaboration requires a whole-product skeleton")

    def to_dict(self) -> dict[str, Any]:
        return {key: (list(value) if isinstance(value, tuple) else value)
                for key, value in self.__dict__.items()}


@dataclass(frozen=True)
class StructuredSynthesisResult:
    task_id: str
    task_type: str
    additions: tuple[Mapping[str, Any], ...]
    modifications: tuple[Mapping[str, Any], ...]
    removals: tuple[Mapping[str, Any], ...]
    rationale_summary: str
    synthesis_summary: str
    working_assumption_refs: tuple[str, ...] = ()
    requires_decision: tuple[Mapping[str, Any], ...] = ()
    repairable: bool = False

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any], task: SynthesisTask) -> "StructuredSynthesisResult":
        if value.get("task_id") != task.task_id or value.get("task_type") != task.task_type:
            raise SynthesisContractError("host result task binding mismatch")
        for field in ("additions", "modifications", "removals"):
            items = value.get(field, [])
            if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
                raise SynthesisContractError(f"{field} must be a list")
        if not str(value.get("rationale_summary", "")).strip() or not str(value.get("synthesis_summary", "")).strip():
            raise SynthesisContractError("auditable rationale and synthesis summaries are required")
        return cls(
            task.task_id, task.task_type,
            tuple(copy.deepcopy(value.get("additions", []))),
            tuple(copy.deepcopy(value.get("modifications", []))),
            tuple(copy.deepcopy(value.get("removals", []))),
            str(value["rationale_summary"]), str(value["synthesis_summary"]),
            tuple(value.get("working_assumption_refs", [])),
            tuple(copy.deepcopy(value.get("requires_decision", []))),
            bool(value.get("repairable", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id, "task_type": self.task_type,
            "additions": copy.deepcopy(list(self.additions)),
            "modifications": copy.deepcopy(list(self.modifications)),
            "removals": copy.deepcopy(list(self.removals)),
            "rationale_summary": self.rationale_summary,
            "synthesis_summary": self.synthesis_summary,
            "working_assumption_refs": list(self.working_assumption_refs),
            "requires_decision": copy.deepcopy(list(self.requires_decision)),
            "repairable": self.repairable,
        }


def skeleton_from_result(result: StructuredSynthesisResult) -> WholeProductSkeleton:
    if result.task_type != "WHOLE_PRODUCT_SKELETON":
        raise SynthesisContractError("only Stage A can create a skeleton")
    collections: dict[str, list[Mapping[str, Any]]] = {}
    for change in result.additions:
        if isinstance(change, Mapping) and isinstance(change.get("entity"), Mapping):
            collections.setdefault(str(change.get("collection")), []).append(change["entity"])
    return WholeProductSkeleton(
        applications=tuple(collections.get("applications", [])), roles=tuple(collections.get("roles", [])),
        business_objects=tuple(collections.get("business_objects", [])), capabilities=tuple(collections.get("capabilities", [])),
        journeys=tuple(collections.get("journeys", [])), workflows=tuple(collections.get("workflows", [])),
        pages=tuple(collections.get("pages", [])), page_responsibilities=tuple(collections.get("page_responsibilities", [])),
        navigation=tuple(collections.get("navigation", [])), summary=result.synthesis_summary,
    )
