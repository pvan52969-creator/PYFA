from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from ..contracts import ContractValidator
from ..models import Finding


class BoundaryValidator:
    """Contract-only validation of the Quick-to-Shared boundary; it executes no node."""

    def __init__(self, contract_validator: ContractValidator) -> None:
        self.contract_validator = contract_validator

    def validate(self, quick_graph: Dict[str, Any], shared_graph: Dict[str, Any], entry: Dict[str, Any], schema_path: Path) -> List[Finding]:
        result = self.contract_validator.validate(schema_path.stem, entry)
        findings: List[Finding] = [Finding.error("ENTRY_SCHEMA_INVALID", str(schema_path), "schema", message, True, message) for message in result.findings]
        if "PRODUCT_CONVERGENCE_ENTRY_ACCEPTED" not in quick_graph.get("terminal_nodes", []):
            findings.append(Finding.error("QUICK_TERMINAL_MISSING", "quick_graph", "terminal_nodes", quick_graph.get("terminal_nodes"), True, "required boundary terminal"))
        if "DELIVERY_PRODUCT_CONVERGENCE_INTAKE" not in shared_graph.get("start_nodes", []):
            findings.append(Finding.error("SHARED_ENTRY_MISSING", "shared_graph", "start_nodes", shared_graph.get("start_nodes"), True, "required shared intake"))
        if entry.get("entry_allowed") is not True or entry.get("blocking_reasons"):
            findings.append(Finding.error("ENTRY_NOT_ALLOWED", "entry", "entry_allowed", entry.get("entry_allowed"), True, "entry must be accepted without blockers"))
        return findings
