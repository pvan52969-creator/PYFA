from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence, Tuple

from aipe_vnext_m1.delivery.models import ResponsiveAcceptancePolicy


@dataclass(frozen=True)
class ResponsiveAcceptanceDecision:
    status: str
    required_checks: int
    completed_required_checks: int
    blockers: Tuple[str, ...] = ()
    human_default_evidence: Tuple[Mapping[str, Any], ...] = ()
    exception_evidence: Tuple[Mapping[str, Any], ...] = ()


class ResponsiveAcceptanceValidator:
    """Profile-neutral responsive acceptance validator.

    The profile supplies required viewport widths. Additional widths are machine
    smoke evidence and never increase the formal per-page acceptance count.
    """

    REQUIRED_ASPECTS = (
        "main_layout",
        "visual_hierarchy",
        "information_architecture",
        "key_content_visibility",
        "key_actions",
        "interaction_state",
        "responsive_behavior",
        "horizontal_overflow",
        "browser_console_error",
        "prototype_production_semantic_alignment",
    )

    def required_check_count(self, current_page_count: int, policy: ResponsiveAcceptancePolicy) -> int:
        policy.validate()
        if current_page_count < 0:
            raise ValueError("CURRENT_PAGE_COUNT_INVALID")
        return current_page_count * len(policy.required_viewports)

    def validate(
        self,
        *,
        current_page_ids: Sequence[str],
        policy: ResponsiveAcceptancePolicy,
        evidence: Sequence[Mapping[str, Any]],
    ) -> ResponsiveAcceptanceDecision:
        policy.validate()
        if len(current_page_ids) != len(set(current_page_ids)):
            raise ValueError("CURRENT_PAGE_ID_DUPLICATED")

        required_widths = {viewport.width for viewport in policy.required_viewports}
        required_checks = self.required_check_count(len(current_page_ids), policy)
        blockers = []
        evidence_index = {}
        smoke_evidence = []

        for item in evidence:
            page_id = str(item.get("page_id", ""))
            width = item.get("width")
            key = (page_id, width)
            if key in evidence_index:
                blockers.append(f"RESPONSIVE_EVIDENCE_DUPLICATED:{page_id}:{width}")
                continue
            evidence_index[key] = item
            if width not in required_widths:
                if not policy.additional_machine_smoke.allowed:
                    blockers.append(f"RESPONSIVE_SMOKE_NOT_ALLOWED:{page_id}:{width}")
                else:
                    smoke_evidence.append(item)

        human_default_evidence = []
        completed_required_checks = 0
        for page_id in current_page_ids:
            for viewport in policy.required_viewports:
                item = evidence_index.get((page_id, viewport.width))
                if item is None:
                    blockers.append(f"RESPONSIVE_ACCEPTANCE_MISSING:{page_id}:{viewport.width}")
                    continue
                human_default_evidence.append(item)
                if item.get("status") != "PASS":
                    blockers.append(f"RESPONSIVE_ACCEPTANCE_FAILED:{page_id}:{viewport.width}")
                    continue
                checks = item.get("checks", {})
                missing_aspects = tuple(
                    aspect for aspect in self.REQUIRED_ASPECTS if checks.get(aspect) != "PASS"
                )
                if missing_aspects:
                    blockers.extend(
                        f"RESPONSIVE_ASPECT_FAILED:{page_id}:{viewport.width}:{aspect}"
                        for aspect in missing_aspects
                    )
                    continue
                completed_required_checks += 1

        exception_evidence = tuple(item for item in smoke_evidence if item.get("status") != "PASS")
        if blockers:
            status = "BLOCKED"
        elif exception_evidence:
            status = "EXCEPTION_REVIEW_REQUIRED"
        else:
            status = "PASS"
        return ResponsiveAcceptanceDecision(
            status=status,
            required_checks=required_checks,
            completed_required_checks=completed_required_checks,
            blockers=tuple(blockers),
            human_default_evidence=tuple(human_default_evidence),
            exception_evidence=exception_evidence,
        )
