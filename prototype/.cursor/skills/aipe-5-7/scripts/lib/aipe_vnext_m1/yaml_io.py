from pathlib import Path
from typing import Any

import yaml


class YamlReadError(ValueError):
    pass


def load_yaml(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return yaml.safe_load(handle)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise YamlReadError(f"Unable to read YAML {path}: {exc}") from exc


def normalize_graph_yaml(value: Any) -> Any:
    """Normalize YAML 1.1 coercions only where the execution-graph schema proves intent."""
    if not isinstance(value, dict) or value.get("schema_version") != "AIPE_EXECUTION_GRAPH_V1":
        return value
    for edge in value.get("edges", []):
        if isinstance(edge, dict) and "on" not in edge and True in edge:
            edge["on"] = edge.pop(True)
    return value


def load_graph_yaml(path: Path) -> Any:
    return normalize_graph_yaml(load_yaml(path))
