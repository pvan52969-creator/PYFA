from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from aipe_vnext_m1.yaml_io import load_yaml


class ExecutionProfile(str, Enum):
    LEGACY_NORMAL = "LEGACY_NORMAL"
    LEGACY_QUICK = "LEGACY_QUICK"
    VNEXT_QUICK = "VNEXT_QUICK"
    VNEXT_NORMAL_RESERVED = "VNEXT_NORMAL_RESERVED"


@dataclass(frozen=True)
class AliasResolution:
    state: str
    canonical_node: Optional[str]
    disposition: str


@dataclass(frozen=True)
class OptInAssessment:
    result: str
    profile: str
    current_state: Optional[str]
    canonical_node: Optional[str]
    findings: Tuple[str, ...]
    explicit_opt_in_required: bool = True

    @property
    def safe(self) -> bool:
        return self.result in {"SAFE_TO_OPT_IN", "ALREADY_VNEXT"}


class CompatibilityPolicy:
    """Fail-closed profile and node-boundary policy for M1 opt-in."""

    UNSAFE_RUNTIME_STATUSES = {"RUNNING", "REPAIRING", "MIGRATING", "WRITING"}

    def __init__(self, matrix_path: Path, alias_path: Path) -> None:
        self.matrix: Dict[str, Any] = load_yaml(matrix_path)
        aliases = load_yaml(alias_path)
        self.aliases = {
            item["legacy_state"]: AliasResolution(
                item["legacy_state"], item.get("canonical_node"), item.get("disposition", "UNKNOWN")
            )
            for item in aliases.get("aliases", [])
        }

    def profile(self, value: str) -> Mapping[str, Any]:
        record = self.matrix.get("profiles", {}).get(value)
        if not isinstance(record, dict):
            raise ValueError("UNKNOWN_EXECUTION_PROFILE")
        return record

    def assess(self, runtime: Mapping[str, Any], *, source_profile: str,
               explicit_opt_in: bool = False, open_human_gates: int = 0,
               pending_external_requests: int = 0,
               uncommitted_results: int = 0, registry_conflicts: int = 0,
               protected_hash_drift: bool = False,
               incomplete_baseline_transition: bool = False,
               non_idempotent_execution: bool = False) -> OptInAssessment:
        self.profile(source_profile)
        state = runtime.get("current_state")
        findings = []
        if source_profile == ExecutionProfile.VNEXT_QUICK.value:
            return OptInAssessment("ALREADY_VNEXT", source_profile, state if isinstance(state, str) else None,
                                   state if isinstance(state, str) else None, ())
        if source_profile != ExecutionProfile.LEGACY_QUICK.value:
            return OptInAssessment("NOT_SAFE_TO_OPT_IN", source_profile,
                                   state if isinstance(state, str) else None, None,
                                   ("PROFILE_NOT_MIGRATABLE_BY_M1",))
        if not explicit_opt_in:
            findings.append("EXPLICIT_OPT_IN_MISSING")
        alias = self.aliases.get(state) if isinstance(state, str) else None
        if alias is None:
            findings.append("UNKNOWN_LEGACY_STATE")
        elif alias.disposition in {"COMPATIBILITY_ONLY", "UNKNOWN"}:
            findings.append("STATE_NOT_EXECUTABLE_FOR_OPT_IN")
        status = str(runtime.get("execution_status", runtime.get("status", ""))).upper()
        if status in self.UNSAFE_RUNTIME_STATUSES:
            findings.append("ACTIVE_NODE_EXECUTION")
        repair_round = runtime.get("repair_round", 0)
        if isinstance(repair_round, int) and repair_round > 0:
            findings.append("REPAIR_ROUND_IN_PROGRESS")
        if open_human_gates:
            findings.append("OPEN_HUMAN_GATE")
        if pending_external_requests:
            findings.append("PENDING_EXTERNAL_REQUEST")
        if uncommitted_results:
            findings.append("UNCOMMITTED_NODE_RESULT")
        if registry_conflicts:
            findings.append("CURRENT_REGISTRY_CONFLICT")
        if protected_hash_drift:
            findings.append("PROTECTED_HASH_DRIFT")
        if incomplete_baseline_transition:
            findings.append("INCOMPLETE_BASELINE_TRANSITION")
        if non_idempotent_execution:
            findings.append("UNRESOLVED_NON_IDEMPOTENT_EXECUTION")
        result = "SAFE_TO_OPT_IN" if not findings else "NOT_SAFE_TO_OPT_IN"
        return OptInAssessment(result, source_profile, state if isinstance(state, str) else None,
                               alias.canonical_node if alias else None, tuple(findings))

    def resolve_alias(self, state: str) -> AliasResolution:
        if state not in self.aliases:
            raise ValueError("UNKNOWN_LEGACY_STATE")
        return self.aliases[state]
