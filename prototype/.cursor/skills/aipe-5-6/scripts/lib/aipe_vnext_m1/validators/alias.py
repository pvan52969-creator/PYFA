from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from ..models import Finding
from ..yaml_io import load_yaml


class AliasRegistryValidator:
    """Validates total, deterministic coverage of the versioned alias registry."""

    def validate(
        self,
        alias_path: Path,
        canonical_nodes: Iterable[str],
        expected_states: Optional[Iterable[str]] = None,
    ) -> List[Finding]:
        data = load_yaml(alias_path)
        findings: List[Finding] = []
        aliases: List[Dict[str, Any]] = data.get("aliases", []) if isinstance(data, dict) else []
        expected_count = int(data.get("expected_state_count", 0)) if isinstance(data, dict) else 0
        legacy = [item.get("legacy_state") for item in aliases]
        canonical: Set[str] = set(canonical_nodes)
        if len(aliases) != expected_count:
            findings.append(Finding.error("ALIAS_COUNT_MISMATCH", str(alias_path), "aliases", len(aliases), True, f"expected {expected_count}"))
        if len(set(legacy)) != len(legacy):
            findings.append(Finding.error("AMBIGUOUS_ALIAS", str(alias_path), "aliases", legacy, True, "duplicate legacy state"))
        allowed = {"DIRECT_ALIAS", "COMPATIBILITY_ONLY", "LEGACY_ROUTING_ONLY", "UNMAPPED_ERROR"}
        for index, item in enumerate(aliases):
            if item.get("disposition") not in allowed:
                findings.append(Finding.error("INVALID_DISPOSITION", str(alias_path), f"aliases[{index}]", item, True, "unsupported disposition"))
            if item.get("canonical_node") not in canonical:
                findings.append(Finding.error("UNKNOWN_CANONICAL_NODE", str(alias_path), f"aliases[{index}].canonical_node", item.get("canonical_node"), True, "target must exist"))
            if item.get("disposition") == "UNMAPPED_ERROR":
                findings.append(Finding.error("UNMAPPED_STATE", str(alias_path), f"aliases[{index}]", item, True, "all current states require mapping"))
        if expected_states is not None:
            expected = set(expected_states)
            if set(legacy) != expected:
                findings.append(Finding.error("STATE_COVERAGE_MISMATCH", str(alias_path), "aliases", sorted(expected - set(legacy)), True, "frozen registry not covered exactly"))
        return findings
