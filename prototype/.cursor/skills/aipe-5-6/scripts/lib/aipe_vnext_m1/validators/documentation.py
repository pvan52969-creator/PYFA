from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List

from ..models import Finding


class DocumentationConsistencyValidator:
    """Read-only token evidence check against accepted and Current documentation."""

    def validate(self, requirements: Dict[Path, Iterable[str]]) -> List[Finding]:
        findings: List[Finding] = []
        for path in sorted(requirements, key=lambda item: str(item)):
            if not path.is_file():
                findings.append(Finding.error("DOCUMENT_MISSING", str(path), "path", None, True, "required evidence document missing"))
                continue
            text = path.read_text(encoding="utf-8")
            for token in requirements[path]:
                if token not in text:
                    findings.append(Finding.error("DOCUMENT_TOKEN_MISSING", str(path), "content", token, True, "semantic evidence token not found"))
        return findings
