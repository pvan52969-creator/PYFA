from __future__ import annotations

from typing import Tuple


DEPENDENCY_POLICIES = {
    "PyYAML": ((6, 0, 2), (7, 0, 0), ">=6.0.2,<7"),
    "jsonschema": ((4, 23, 0), (5, 0, 0), ">=4.23.0,<5"),
}


def normalized_version(value: str) -> Tuple[int, int, int]:
    parts = tuple(int(item) for item in value.split(".")[:3])
    return parts + (0,) * (3 - len(parts))


def dependency_compatible(name: str, actual: str) -> bool:
    minimum, maximum_exclusive, _ = DEPENDENCY_POLICIES[name]
    parsed = normalized_version(actual)
    return minimum <= parsed < maximum_exclusive
