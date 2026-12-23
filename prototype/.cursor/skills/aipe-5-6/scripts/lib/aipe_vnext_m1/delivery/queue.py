from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Tuple


@dataclass(frozen=True)
class ConstructionWorkItem:
    work_id: str
    slice_id: str
    status: str = "READY"


class ConstructionQueue:
    """Single scheduling authority for construction slices."""

    def __init__(self) -> None:
        self._items: Dict[str, ConstructionWorkItem] = {}

    def add(self, item: ConstructionWorkItem) -> None:
        if item.work_id in self._items:
            raise ValueError(f"DUPLICATE_CONSTRUCTION_WORK:{item.work_id}")
        if any(existing.slice_id == item.slice_id for existing in self._items.values()):
            raise ValueError(f"DUPLICATE_SLICE_SCHEDULING:{item.slice_id}")
        self._items[item.work_id] = item

    def items(self) -> Iterable[ConstructionWorkItem]:
        return tuple(self._items.values())
