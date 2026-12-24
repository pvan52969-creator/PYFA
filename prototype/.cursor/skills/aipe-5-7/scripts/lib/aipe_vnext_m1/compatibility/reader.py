from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from aipe_vnext_m1.models import Finding
from aipe_vnext_m1.yaml_io import YamlReadError, load_yaml


@dataclass(frozen=True)
class CompatibilityReport:
    result: str
    runtime: Dict[str, Any]
    registry: Dict[str, Any]
    findings: List[Finding]


class CurrentQuickCompatibilityReader:
    """Fail-closed, deterministic and strictly read-only Current Quick reader."""

    def __init__(self, known_states: Optional[Iterable[str]] = None) -> None:
        self.known_states: Set[str] = set(known_states or [])

    def read(self, runtime_path: Path, registry_path: Path) -> CompatibilityReport:
        findings: List[Finding] = []
        runtime = self._read_mapping(runtime_path, "runtime", findings)
        registry = self._read_mapping(registry_path, "registry", findings)
        self._validate_runtime(runtime_path, runtime, findings)
        self._validate_registry(registry_path, registry, findings)
        result = "FAIL" if any(item.blocking for item in findings) else "PASS_WITH_FINDINGS" if findings else "PASS"
        return CompatibilityReport(result, runtime, registry, findings)

    @staticmethod
    def _read_mapping(path: Path, label: str, findings: List[Finding]) -> Dict[str, Any]:
        try:
            value = load_yaml(path)
        except YamlReadError as exc:
            findings.append(Finding("MALFORMED_YAML", "ERROR", str(path), label, None,
                                    str(exc), True, "Repair the source YAML before migration."))
            return {}
        if not isinstance(value, dict):
            findings.append(Finding("INVALID_ROOT_TYPE", "ERROR", str(path), label, value,
                                    "Root must be a mapping.", True, "Provide a mapping root."))
            return {}
        return value

    def _validate_runtime(self, path: Path, runtime: Dict[str, Any], findings: List[Finding]) -> None:
        state = runtime.get("current_state")
        if not isinstance(state, str) or not state.strip():
            findings.append(Finding("CURRENT_STATE_MISSING", "ERROR", str(path), "current_state", state,
                                    "No executable Current state can be resolved.", True,
                                    "Persist an explicit Current state."))
        elif self.known_states and state not in self.known_states:
            findings.append(Finding("UNKNOWN_CURRENT_STATE", "ERROR", str(path), "current_state", state,
                                    "State is not present in the compatibility alias registry.", True,
                                    "Add an explicit alias disposition; do not guess a successor."))

    def _validate_registry(self, path: Path, registry: Dict[str, Any], findings: List[Finding]) -> None:
        current = registry.get("current_assets")
        if not isinstance(current, dict):
            findings.append(Finding("CURRENT_ASSETS_MISSING", "ERROR", str(path), "current_assets", current,
                                    "Current asset registry is absent or malformed.", True,
                                    "Repair the registry before execution."))
            return
        baselines = current.get("accepted_reference_baselines", {})
        if baselines is None:
            findings.append(self._path_finding(path, "current_assets.accepted_reference_baselines", None, True))
            return
        if not isinstance(baselines, dict):
            findings.append(Finding("MALFORMED_REGISTRY_ITEM", "ERROR", str(path),
                                    "current_assets.accepted_reference_baselines", baselines,
                                    "Accepted reference baselines must be a mapping.", True,
                                    "Correct the record shape; no migration is attempted."))
            return
        seen_paths: Dict[str, str] = {}
        for page_id in sorted(baselines):
            record = baselines[page_id]
            field = f"current_assets.accepted_reference_baselines.{page_id}.path"
            if not isinstance(record, dict):
                findings.append(Finding("MALFORMED_REGISTRY_ITEM", "ERROR", str(path), field, record,
                                        "Baseline record is not a mapping.", True,
                                        "Correct the record shape; no path is inferred."))
                continue
            raw_path = record.get("path")
            if raw_path is None or (isinstance(raw_path, str) and not raw_path.strip()):
                findings.append(self._path_finding(path, field, raw_path, False))
                continue
            if not isinstance(raw_path, str):
                findings.append(Finding("INVALID_LEGACY_PATH_TYPE", "ERROR", str(path), field, raw_path,
                                        "Path is not a string and cannot be resolved safely.", True,
                                        "Provide an explicit string path."))
                continue
            normalized = raw_path.split("#", 1)[0]
            if normalized in seen_paths and seen_paths[normalized] != page_id:
                findings.append(Finding("AMBIGUOUS_CURRENT_REFERENCE", "ERROR", str(path), field, raw_path,
                                        f"Same Current path is registered for {seen_paths[normalized]} and {page_id}.", True,
                                        "Resolve Current ownership explicitly."))
            seen_paths[normalized] = page_id
            status = record.get("status")
            asset_status = record.get("asset_status")
            if status == "CURRENT" and isinstance(asset_status, str) and asset_status.startswith("SUPERSEDED"):
                findings.append(Finding("HISTORICAL_CURRENT_MIX", "ERROR", str(path), field, raw_path,
                                        "Record mixes Current and superseded semantics.", True,
                                        "Choose one explicit lifecycle classification."))

    @staticmethod
    def _path_finding(path: Path, field: str, value: Any, blocking: bool) -> Finding:
        return Finding("LEGACY_PATH_UNRESOLVED", "ERROR" if blocking else "WARNING", str(path), field, value,
                       "Legacy reference has a null, empty, or missing path; it remains unresolved.", blocking,
                       "Supply a canonical path in a reviewed migration. The reader will not guess or write it.")
