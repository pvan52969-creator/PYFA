"""Static import and responsibility ownership enforcement."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Mapping, Sequence

import yaml


@dataclass(frozen=True)
class BoundaryViolation:
    rule: str
    path: str
    imported_module: str


def _imports(path: Path) -> Iterable[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            base = prefix + (node.module or "")
            yield base
            for alias in node.names:
                separator = "" if base.endswith(".") else "."
                yield base + separator + alias.name


def scan_import_boundaries(skill_root: Path) -> List[BoundaryViolation]:
    root = Path(skill_root)
    m1_root = root / "scripts/lib/aipe_vnext_m1"
    m2_root = root / "scripts/lib/aipe_vnext_m2"
    violations: List[BoundaryViolation] = []

    for path in sorted(m1_root.rglob("*.py")):
        for imported in _imports(path):
            if imported == "aipe_vnext_m2" or imported.startswith("aipe_vnext_m2."):
                violations.append(BoundaryViolation("M1_MUST_NOT_IMPORT_M2", str(path), imported))

    for path in sorted(m2_root.rglob("*.py")):
        relative = path.relative_to(m2_root).as_posix()
        for imported in _imports(path):
            if imported == "aipe_vnext_m1" or imported.startswith("aipe_vnext_m1."):
                if relative not in {"compatibility/m1_read.py", "compatibility/m1_atomic.py"}:
                    violations.append(BoundaryViolation("M2_READS_M1_ONLY_THROUGH_FACADE", str(path), imported))
            if relative.startswith("kernel/"):
                normalized = imported.lstrip(".")
                if normalized in {"synthesis", "review", "prototype"} or any(
                    marker in normalized
                    for marker in (
                        "aipe_vnext_m2.synthesis",
                        "aipe_vnext_m2.review",
                        "aipe_vnext_m2.prototype",
                    )
                ):
                    violations.append(BoundaryViolation("KERNEL_FORBIDDEN_LAYER_IMPORT", str(path), imported))
    return violations


REQUIRED_RESPONSIBILITIES: Sequence[str] = (
    "SHARED_KERNEL",
    "COMPATIBILITY_M1_READ",
    "ACTIVE_EXECUTION_BINDING",
    "PROTECTED_PATH",
    "GRAPH_OWNERSHIP",
    "PACKAGING_IDENTITY",
)


def validate_ownership_manifest(path: Path) -> Mapping[str, object]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Ownership manifest must be a mapping")
    responsibilities = data.get("responsibilities")
    if not isinstance(responsibilities, dict):
        raise ValueError("Ownership manifest requires responsibilities")
    missing = sorted(set(REQUIRED_RESPONSIBILITIES) - set(responsibilities))
    if missing:
        raise ValueError(f"Missing R0 responsibilities: {missing}")
    for responsibility, declaration in responsibilities.items():
        if not isinstance(declaration, dict) or not declaration.get("owner"):
            raise ValueError(f"Responsibility {responsibility} requires one owner")
    return data
