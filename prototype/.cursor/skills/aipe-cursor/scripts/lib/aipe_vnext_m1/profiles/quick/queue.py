from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Iterable, Optional


class GoalQueue:
    """The only authority that selects the next Page Goal in Quick execution."""

    READY = "READY"
    ACTIVE = "ACTIVE"
    COMPLETE = "COMPLETE"

    def __init__(self, goals: Iterable[Dict[str, Any]]) -> None:
        self._goals = [deepcopy(goal) for goal in goals]
        ids = [goal["goal_id"] for goal in self._goals]
        if len(ids) != len(set(ids)):
            raise ValueError("DUPLICATE_PAGE_GOAL")
        if sum(goal.get("status") == self.ACTIVE for goal in self._goals) > 1:
            raise ValueError("MULTIPLE_ACTIVE_PAGE_GOALS")

    def active(self) -> Optional[Dict[str, Any]]:
        return next((deepcopy(goal) for goal in self._goals if goal.get("status") == self.ACTIVE), None)

    def acquire_next(self) -> Optional[Dict[str, Any]]:
        active = next((goal for goal in self._goals if goal.get("status") == self.ACTIVE), None)
        if active is None:
            active = next((goal for goal in self._goals if goal.get("status") == self.READY), None)
            if active:
                active["status"] = self.ACTIVE
                active["attempt"] = int(active.get("attempt", 0)) + 1
        return deepcopy(active) if active else None

    def complete(self, goal_id: str, evidence_refs: Iterable[str]) -> None:
        goal = next((item for item in self._goals if item["goal_id"] == goal_id), None)
        if not goal or goal.get("status") != self.ACTIVE:
            raise ValueError("GOAL_NOT_ACTIVE")
        goal["status"] = self.COMPLETE
        goal["evidence_refs"] = list(evidence_refs)

    def snapshot(self) -> Dict[str, Any]:
        return {"schema_version": "AIPE_QUICK_GOAL_QUEUE_V1", "goals": deepcopy(self._goals)}

