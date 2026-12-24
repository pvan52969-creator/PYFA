from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional, Tuple


GAP_PRECEDENCE: Tuple[str, ...] = (
    "SECURITY_COMPLIANCE_BLOCKER",
    "PRODUCT_CHANGE_REQUIRED",
    "HUMAN_INFORMATION_REQUIRED",
    "HUMAN_DECISION_GAP",
    "ENGINEERING_IMPLEMENTATION_DELTA",
    "AUTO_FIXABLE_GAP",
    "NON_BLOCKING_EXTERNAL_GAP",
)


@dataclass(frozen=True)
class GapClassification:
    gaps: Tuple[Dict[str, Any], ...]
    dominant_class: Optional[str]
    fail_closed: bool
    findings: Tuple[str, ...]


class GapClassifier:
    """Classifies gaps using the frozen precedence and fails closed on ambiguity."""

    def __init__(self, precedence: Iterable[str] = GAP_PRECEDENCE) -> None:
        self.precedence = tuple(precedence)
        self._rank = {name: index for index, name in enumerate(self.precedence)}

    def classify(self, gaps: Iterable[Dict[str, Any]]) -> GapClassification:
        normalized = tuple(gaps or ())
        findings = []
        classes = []
        for index, gap in enumerate(normalized):
            if not isinstance(gap, dict):
                findings.append(f"MALFORMED_GAP:{index}")
                continue
            value = gap.get("gap_type")
            if not value:
                findings.append(f"MISSING_GAP_CLASSIFICATION:{index}")
            elif value not in self._rank:
                findings.append(f"UNSUPPORTED_GAP_CLASSIFICATION:{value}")
            else:
                classes.append(value)
        dominant = min(classes, key=self._rank.__getitem__) if classes else None
        return GapClassification(normalized, dominant, bool(findings), tuple(findings))
