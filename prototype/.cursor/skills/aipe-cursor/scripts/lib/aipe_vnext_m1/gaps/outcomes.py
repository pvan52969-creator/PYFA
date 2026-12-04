from __future__ import annotations

from typing import Optional

from .classifier import GapClassification


class ControlOutcomeResolver:
    VALID_BUSINESS_RESULTS = {"PASS", "PASS_WITH_GAPS", "FAIL"}

    def resolve(self, business_result: str, classified: GapClassification, *, terminal: bool = False,
                external_wait: bool = False, human_requested: bool = False,
                authorized_engineering_delta: bool = False) -> str:
        if business_result not in self.VALID_BUSINESS_RESULTS or classified.fail_closed:
            return "BLOCKED"
        if terminal and business_result != "FAIL" and not classified.dominant_class:
            return "TERMINAL"
        dominant = classified.dominant_class
        if dominant == "SECURITY_COMPLIANCE_BLOCKER":
            return "BLOCKED"
        if dominant in {"PRODUCT_CHANGE_REQUIRED", "HUMAN_INFORMATION_REQUIRED", "HUMAN_DECISION_GAP"}:
            return "HUMAN_REQUIRED"
        if dominant == "ENGINEERING_IMPLEMENTATION_DELTA":
            return "REPAIR" if authorized_engineering_delta else "HUMAN_REQUIRED"
        if dominant == "AUTO_FIXABLE_GAP":
            return "REPAIR"
        if dominant == "NON_BLOCKING_EXTERNAL_GAP":
            return "EXTERNAL_WAIT" if external_wait else "CONTINUE"
        if human_requested:
            return "HUMAN_REQUIRED"
        if external_wait:
            return "EXTERNAL_WAIT"
        if business_result == "FAIL":
            return "BLOCKED"
        return "TERMINAL" if terminal else "CONTINUE"
