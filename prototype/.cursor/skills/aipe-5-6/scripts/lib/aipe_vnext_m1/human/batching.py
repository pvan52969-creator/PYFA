from dataclasses import dataclass
from typing import Dict, Iterable, List, Tuple


STAGES = ("CONTEXT_BASELINE", "DESIGN_CALIBRATION", "PROTOTYPE_BASELINE", "ENGINEERING_BASELINE",
          "BUILD_SLICE", "RELEASE")
IMMEDIATE_CLASSES = {"SECURITY_COMPLIANCE_BLOCKER", "PRODUCT_CHANGE_REQUIRED"}


@dataclass(frozen=True)
class DecisionRequest:
    request_id: str
    stage: str
    gap_class: str
    payload: Dict[str, object]
    candidate_hashes: Dict[str, str] = None
    dependencies: Tuple[str, ...] = ()


class DecisionBatcher:
    def __init__(self) -> None:
        self._pending: Dict[str, List[DecisionRequest]] = {stage: [] for stage in STAGES}

    def add(self, request: DecisionRequest) -> Tuple[DecisionRequest, ...]:
        if request.stage not in self._pending:
            raise ValueError("UNKNOWN_DECISION_BATCH_STAGE")
        if request.gap_class in IMMEDIATE_CLASSES:
            return (request,)
        if any(item.request_id == request.request_id for item in self._pending[request.stage]):
            return ()
        self._pending[request.stage].append(request)
        return ()

    def release(self, stage: str) -> Tuple[DecisionRequest, ...]:
        if stage not in self._pending:
            raise ValueError("UNKNOWN_DECISION_BATCH_STAGE")
        pending = list(self._pending[stage])
        by_id = {item.request_id: item for item in pending}
        ordered: List[DecisionRequest] = []
        remaining = set(by_id)
        while remaining:
            ready = [item for item in pending if item.request_id in remaining and
                     not (set(item.dependencies) & remaining)]
            if not ready:
                raise ValueError("DECISION_BATCH_DEPENDENCY_CYCLE")
            for item in ready:
                ordered.append(item)
                remaining.remove(item.request_id)
        values = tuple(ordered)
        self._pending[stage].clear()
        return values

    def invalidate(self, changed_dependency: str) -> Tuple[DecisionRequest, ...]:
        invalidated: List[DecisionRequest] = []
        for stage in STAGES:
            kept = []
            for request in self._pending[stage]:
                if changed_dependency in request.dependencies:
                    invalidated.append(request)
                else:
                    kept.append(request)
            self._pending[stage] = kept
        return tuple(invalidated)

    def invalidate_candidate(self, candidate_id: str, current_hash: str) -> Tuple[DecisionRequest, ...]:
        invalidated: List[DecisionRequest] = []
        for stage in STAGES:
            kept = []
            for request in self._pending[stage]:
                hashes = request.candidate_hashes or {}
                if candidate_id in hashes and hashes[candidate_id] != current_hash:
                    invalidated.append(request)
                else:
                    kept.append(request)
            self._pending[stage] = kept
        return tuple(invalidated)
