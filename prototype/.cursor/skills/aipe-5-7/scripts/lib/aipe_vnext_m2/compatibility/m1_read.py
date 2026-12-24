"""Allowlisted M1 identity/governance observation without mutation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

import yaml

# R2 extends the existing allowlisted M1 read seam with narrowly selected hard
# governance helpers.  Solution generators and expected-set builders stay out.
from aipe_vnext_m1.profiles.quick.action_placement_semantics import (
    validate_target_scope as m1_validate_target_scope,
    validate_trigger_context as m1_validate_trigger_context,
)
from aipe_vnext_m1.profiles.quick.page_action_binding_integrity import (
    normalize_role_collection as m1_normalize_role_collection,
)
from aipe_vnext_m1.profiles.quick.page_task_executability import (
    validate_action_effect_authority as m1_validate_action_effect_authority,
    validate_action_execution_path as m1_validate_action_execution_path,
)
from aipe_vnext_m1.profiles.quick.record_action_visibility import (
    evaluate_record_action as m1_evaluate_record_action,
    validate_applicability as m1_validate_applicability,
)

from aipe_vnext_m1.delivery.prd_readiness import (
    PRDDevelopmentReadinessValidator, DevelopmentReadyPRDProjector,
)
from aipe_vnext_m1.authorization.guards import AuthorizedEnvelopeGuard

from aipe_vnext_m2.packaging.identity import TreeIdentity, file_sha256, tree_identity


class CurrentIdentityAmbiguity(RuntimeError):
    """Raised when the explicitly configured Current authority cannot be resolved."""


@dataclass(frozen=True)
class IdentityDrift:
    classification: str
    field: str
    declared_value: object
    observed_value: object
    declared_evidence_source: str
    observed_evidence_source: str
    decision_use: str
    repaired: bool = False


@dataclass(frozen=True)
class CurrentExecutionObservation:
    authority_source: str
    authority_level: str
    resolved_current_count: int
    installed_skill_identity: Mapping[str, object]
    tree_identity: TreeIdentity
    manifest_identity: Mapping[str, object]
    graph_identity: Mapping[str, object]
    policy_identity: Mapping[str, object]
    canary_runtime_registry_identity: Mapping[str, object]
    runtime_observation: Mapping[str, object]
    gate_observation: Mapping[str, object]
    known_drift: List[IdentityDrift]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def digest(self) -> str:
        payload = json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _read_yaml(path: Path) -> Mapping[str, object]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CurrentIdentityAmbiguity(f"Identity source is not a mapping: {path}")
    return data


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


class CurrentIdentityObserver:
    """Resolve one explicit Current root and treat all other declarations as mirrors."""

    def __init__(self, current_skill_root: Path, canary_root: Optional[Path] = None) -> None:
        self.current_skill_root = Path(current_skill_root).expanduser().resolve(strict=True)
        self.canary_root = Path(canary_root).expanduser().resolve(strict=True) if canary_root else None
        if not self.current_skill_root.is_dir():
            raise CurrentIdentityAmbiguity("Current Skill root is not a directory")

    def observe(self) -> CurrentExecutionObservation:
        manifest_path = self.current_skill_root / "manifests/AIPE-Quick-vNext-Skill-Candidate-Manifest-v1.yaml"
        graph_path = self.current_skill_root / "graphs/AIPE_QUICK_CONVERGENCE_GRAPH_V1.yaml"
        binding_path = self.current_skill_root / "policies/quick-node-bindings-v1.yaml"
        version_path = self.current_skill_root / "VERSION"
        for required in (manifest_path, graph_path, binding_path, version_path):
            if not required.is_file():
                raise CurrentIdentityAmbiguity(f"Required Current identity source missing: {required}")

        manifest = _read_yaml(manifest_path)
        graph = _read_yaml(graph_path)
        bindings = _read_yaml(binding_path)
        skill = _mapping(manifest.get("skill"))
        architecture = _mapping(manifest.get("architecture"))
        installed_version = version_path.read_text(encoding="utf-8").strip()
        observed_graph_nodes = len(graph.get("nodes", [])) if isinstance(graph.get("nodes"), list) else None
        observed_binding_count = len(bindings.get("bindings", [])) if isinstance(bindings.get("bindings"), list) else None
        declared_nodes = architecture.get("quick_convergence_nodes")

        canary_registry: Mapping[str, object] = {}
        runtime_snapshot: Mapping[str, object] = {}
        registry_path: Optional[Path] = None
        snapshot_path: Optional[Path] = None
        if self.canary_root is not None:
            registry_path = self.canary_root / "aipe-quick/runtime/registry.yaml"
            snapshot_path = self.canary_root / "aipe-quick/runtime/runtime-snapshot.yaml"
            if registry_path.is_file():
                canary_registry = _read_yaml(registry_path)
            if snapshot_path.is_file():
                runtime_snapshot = _read_yaml(snapshot_path)

        drifts: List[IdentityDrift] = []
        if declared_nodes != observed_graph_nodes or declared_nodes != observed_binding_count:
            drifts.append(
                IdentityDrift(
                    classification="METADATA_DRIFT",
                    field="quick_nodes_and_bindings",
                    declared_value=declared_nodes,
                    observed_value={"graph_nodes": observed_graph_nodes, "binding_count": observed_binding_count},
                    declared_evidence_source=str(manifest_path),
                    observed_evidence_source=f"{graph_path}; {binding_path}",
                    decision_use="Observed graph/binding counts describe implementation topology; declared value remains manifest metadata.",
                )
            )

        canary_skill = _mapping(canary_registry.get("skill_candidate"))
        canary_version = canary_skill.get("version")
        if canary_version is not None and canary_version != installed_version:
            drifts.append(
                IdentityDrift(
                    classification="CURRENT_IDENTITY_DRIFT",
                    field="installed_skill_vs_canary_registry_version",
                    declared_value=canary_version,
                    observed_value=installed_version,
                    declared_evidence_source=str(registry_path),
                    observed_evidence_source=str(version_path),
                    decision_use="The explicit installed Current root is authority; Canary registry is a derived project mirror and is not rewritten.",
                )
            )

        runtime_identity = {
            "execution_id": runtime_snapshot.get("execution_id"),
            "status": runtime_snapshot.get("status"),
            "graph_id": runtime_snapshot.get("graph_id"),
            "resume_node": runtime_snapshot.get("resume_node"),
        }
        gate_identity = {
            "suspended_gate_ref": runtime_snapshot.get("suspended_gate_ref"),
            "suspension_reason": runtime_snapshot.get("suspension_reason"),
        }
        canary_identity = {
            "project_id": canary_registry.get("project_id"),
            "profile": canary_registry.get("profile"),
            "graph": canary_registry.get("graph"),
            "skill_candidate_version": canary_version,
            "identity_role": "DERIVED_MIRROR",
            "evidence_source": str(registry_path) if registry_path else None,
        }
        return CurrentExecutionObservation(
            authority_source="CURRENT_SKILL_ROOT",
            authority_level="RESOLVED_CURRENT_OBSERVATION",
            resolved_current_count=1,
            installed_skill_identity={
                "id": skill.get("id"),
                "version": installed_version,
                "manifest_version": skill.get("version"),
                "root": str(self.current_skill_root),
            },
            tree_identity=tree_identity(self.current_skill_root),
            manifest_identity={
                "schema_version": manifest.get("schema_version"),
                "version": skill.get("version"),
                "declared_quick_nodes": declared_nodes,
                "sha256": file_sha256(manifest_path),
                "evidence_source": str(manifest_path),
            },
            graph_identity={
                "id": graph.get("graph_id"),
                "version": graph.get("graph_version"),
                "observed_node_count": observed_graph_nodes,
                "sha256": file_sha256(graph_path),
                "evidence_source": str(graph_path),
            },
            policy_identity={
                "schema_version": bindings.get("schema_version"),
                "graph_id": bindings.get("graph_id"),
                "expected_binding_count": bindings.get("expected_binding_count"),
                "observed_binding_count": observed_binding_count,
                "sha256": file_sha256(binding_path),
                "evidence_source": str(binding_path),
            },
            canary_runtime_registry_identity=canary_identity,
            runtime_observation=runtime_identity,
            gate_observation=gate_identity,
            known_drift=drifts,
        )


def _bounded_prd_copy(projection: Mapping[str, Any]) -> Dict[str, Any]:
    """Detached finite JSON data; no live owner objects or inferred fields."""
    if not isinstance(projection, Mapping):
        raise ValueError('M1_PRD_PROJECTION_MAPPING_REQUIRED')
    stack, count = [(dict(projection), 0)], 0
    while stack:
        value, depth = stack.pop()
        count += 1
        if count > 50000 or depth > 32:
            raise ValueError('M1_PRD_INPUT_BOUND_EXCEEDED')
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                raise ValueError('M1_PRD_JSON_STRING_KEYS_REQUIRED')
            stack.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, (list, tuple)):
            stack.extend((item, depth + 1) for item in value)
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            raise ValueError('M1_PRD_JSON_DATA_REQUIRED')
    try:
        text = json.dumps(dict(projection), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError('M1_PRD_JSON_DATA_REQUIRED') from exc
    if len(text.encode('utf-8')) > 2 * 1024 * 1024:
        raise ValueError('M1_PRD_INPUT_BOUND_EXCEEDED')
    return json.loads(text)


def read_prd_development_readiness(projection: Mapping[str, Any]) -> Dict[str, Any]:
    """Existing M1 assessment only; no guard, Gate or execution permission."""
    result = PRDDevelopmentReadinessValidator().validate(_bounded_prd_copy(projection))
    return {'authority_class': 'NON_AUTHORITATIVE_M1_PRD_DIAGNOSTIC',
            'execution_authorization': False, 'result': asdict(result)}


def render_prd_zh_cn(projection: Mapping[str, Any]) -> str:
    """Existing M1 rendering; missing shape propagates to the caller."""
    return DevelopmentReadyPRDProjector().render_zh_cn(_bounded_prd_copy(projection))
