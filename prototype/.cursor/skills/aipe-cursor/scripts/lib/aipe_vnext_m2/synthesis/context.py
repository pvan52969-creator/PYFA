"""Purpose-bound GLOBAL/JIT context assembly for R3."""

from __future__ import annotations

import copy
import json
from typing import Any, Mapping, Sequence

from .contracts import ContextItem, ContextPackage, SynthesisContractError, WholeProductSkeleton


DEFAULT_EXCLUSIONS = (
    "candidate maintenance history", "historical candidate correctives", "validator internals",
    "C21 Page Task text", "C22 placement", "C30 expected set", "C31 fixed Human wording",
    "legacy expected Page Action sets", "legacy Page placement truth", "fixture noise",
    "Canary-specific workaround", "M1 Human View", "M1 Prototype",
)
_FORBIDDEN_MARKERS = (
    "candidate.31", "Corrective.6", "legacy_expected", "expected_action_set",
    "placement_expected", "validator_internal", "human_view", "prototype",
)


class ContextAssembler:
    def __init__(self, global_items: Sequence[ContextItem]) -> None:
        self._global = tuple(global_items)
        required = {"GOAL", "ACCEPTED_INTENT", "CANDIDATE_SUMMARY", "PRODUCT_CAPABILITY_ENVELOPE",
                    "HARD_CONSTRAINT_SUMMARY", "APPLICATION_ROLE_SUMMARY", "DESIGN_SYSTEM_REF"}
        present = {item.source_type for item in self._global}
        missing = sorted(required - present)
        if missing:
            raise SynthesisContractError(f"global context incomplete: {','.join(missing)}")
        self._reject_legacy(self._global)

    @staticmethod
    def _reject_legacy(items: Sequence[ContextItem]) -> None:
        material = json.dumps([item.to_dict() for item in items], ensure_ascii=False).casefold()
        found = [marker for marker in _FORBIDDEN_MARKERS if marker.casefold() in material]
        if found:
            raise SynthesisContractError(f"legacy composition context excluded: {','.join(found)}")

    def assemble(
        self,
        *,
        purpose: str,
        scope: str,
        jit_items: Sequence[ContextItem],
        skeleton: WholeProductSkeleton | None = None,
        comparison_only: bool = False,
    ) -> ContextPackage:
        items = list(copy.deepcopy(jit_items))
        if purpose != "WHOLE_PRODUCT_SKELETON":
            if skeleton is None:
                raise SynthesisContractError("Missing Skeleton: isolated page generation is forbidden")
            items.append(ContextItem(
                "SKELETON_CURRENT", "WHOLE_PRODUCT_SKELETON", "SKELETON::CURRENT",
                "PRODUCT_CONTEXT", "keep slice elaboration whole-product coherent", skeleton.to_dict(),
            ))
        if not comparison_only:
            self._reject_legacy(items)
        return ContextPackage(purpose, scope, self._global, tuple(items), DEFAULT_EXCLUSIONS)
