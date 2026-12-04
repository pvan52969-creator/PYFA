from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Tuple

from aipe_vnext_m1.external import ExternalExecutionPort, ExternalRequest
import yaml

from aipe_vnext_m1.persistence.atomic import atomic_write
from aipe_vnext_m1.runtime import ExecutionContext, RuntimeAutomationController
from aipe_vnext_m1.yaml_io import load_yaml


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_yaml(path: Path, value: Mapping[str, Any]) -> None:
    atomic_write(path, yaml.safe_dump(dict(value), allow_unicode=True, sort_keys=True).encode("utf-8"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class OpenDesignManualBridge(ExternalExecutionPort):
    """Durable manual bridge; waiting for OpenDesign is an external wait, never a human decision."""

    provider_ref = "OPENDESIGN_MANUAL_BRIDGE"

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, execution_id: str) -> Path:
        return self.root / f"{execution_id}.yaml"

    def _package_path(self, execution_id: str) -> Path:
        return self.root / f"{execution_id}.package.yaml"

    def prepare(self, request: ExternalRequest) -> Dict[str, object]:
        path = self._path(request.execution_id)
        value: Dict[str, object] = {
            "schema_version": "AIPE_EXTERNAL_EXECUTION_V1", "execution_id": request.execution_id,
            "provider_ref": self.provider_ref, "request_artifact_ref": request.request_artifact_ref,
            "status": "WAITING", "result_artifact_refs": [], "result_artifact_hashes": {},
        }
        if path.exists():
            current = load_yaml(path)
            comparable = {key: current.get(key) for key in value}
            if comparable != value:
                raise ValueError("EXTERNAL_REQUEST_ID_CONFLICT")
            return current
        _write_yaml(path, value)
        return value

    def prepare_package(self, request: ExternalRequest, package: Mapping[str, Any]) -> Dict[str, object]:
        required = {"request_id", "source_execution_id", "prompt_ref", "input_hashes",
                    "expected_artifact_type", "page_ids", "bundle_ids", "provenance",
                    "return_contract", "resume_binding"}
        if required - set(package):
            raise ValueError("OPENDESIGN_REQUEST_PACKAGE_INCOMPLETE")
        if package["request_id"] != request.execution_id or package["source_execution_id"] != request.execution_id:
            raise ValueError("OPENDESIGN_REQUEST_PACKAGE_MISMATCH")
        path = self._package_path(request.execution_id)
        value = dict(package)
        if path.exists():
            current = load_yaml(path)
            if current != value:
                raise ValueError("OPENDESIGN_REQUEST_PACKAGE_CONFLICT")
        else:
            _write_yaml(path, value)
        return self.prepare(request)

    def intake(self, execution_id: str, artifact_refs: Tuple[str, ...]) -> Dict[str, object]:
        path = self._path(execution_id)
        if not path.exists():
            raise KeyError("UNKNOWN_EXTERNAL_EXECUTION")
        current = load_yaml(path)
        if not artifact_refs:
            raise ValueError("EMPTY_EXTERNAL_RESULT")
        artifacts = [Path(ref).resolve() for ref in artifact_refs]
        if any(not item.is_file() for item in artifacts):
            raise ValueError("EXTERNAL_RESULT_ARTIFACT_MISSING")
        hashes = {str(item): _hash_file(item) for item in artifacts}
        completed = dict(current, status="COMPLETED", result_artifact_refs=list(hashes), result_artifact_hashes=hashes)
        if current.get("status") == "COMPLETED":
            if current != completed:
                raise ValueError("EXTERNAL_RESULT_CONFLICT")
            return current
        _write_yaml(path, completed)
        return completed

    def validate_package(self, execution_id: str, manifest: Mapping[str, Any]) -> None:
        required = {"request_id", "artifact_type", "page_ids", "bundle_ids", "input_hashes", "provenance"}
        if required - set(manifest):
            raise ValueError("OPENDESIGN_ARTIFACT_MANIFEST_INCOMPLETE")
        if manifest["request_id"] != execution_id or not manifest["page_ids"] or not manifest["input_hashes"]:
            raise ValueError("OPENDESIGN_ARTIFACT_MANIFEST_MISMATCH")
        expected_path = self._package_path(execution_id)
        if expected_path.exists():
            expected = load_yaml(expected_path)
            comparisons = {
                "artifact_type": expected.get("expected_artifact_type"),
                "page_ids": expected.get("page_ids"),
                "bundle_ids": expected.get("bundle_ids"),
                "input_hashes": expected.get("input_hashes"),
                "provenance": expected.get("provenance"),
            }
            for key, value in comparisons.items():
                if manifest.get(key) != value:
                    raise ValueError("OPENDESIGN_ARTIFACT_MANIFEST_STALE_OR_MISMATCH")

    @staticmethod
    def resume_target(graph: Mapping[str, Any]) -> str:
        matches = [edge for edge in graph.get("edges", [])
                   if edge.get("from") == "EXTERNAL_EXECUTION_REQUEST" and edge.get("on") == "EXTERNAL_COMPLETED"]
        if len(matches) != 1:
            raise ValueError("EXTERNAL_RESUME_GRAPH_CARDINALITY")
        return matches[0]["to"]

    def intake_and_resume(self, execution_id: str, artifact_refs: Tuple[str, ...], manifest: Mapping[str, Any],
                          graph: Dict[str, Any], controller: RuntimeAutomationController,
                          context_factory: Callable[[str, int], ExecutionContext], **run_kwargs: Any):
        self.validate_package(execution_id, manifest)
        package_path = self._package_path(execution_id)
        if package_path.exists():
            binding = load_yaml(package_path).get("resume_binding", {})
            if (binding.get("graph_id") != graph.get("graph_id") or
                    binding.get("graph_version") != graph.get("graph_version") or
                    binding.get("source_node") != "EXTERNAL_EXECUTION_REQUEST"):
                raise ValueError("OPENDESIGN_RESUME_BINDING_MISMATCH")
        self.intake(execution_id, artifact_refs)
        target = self.resume_target(graph)
        snapshot = controller.dispatcher.snapshots.load() or {}
        controller.dispatcher.snapshots.save({
            "schema_version": "AIPE_RUNTIME_SNAPSHOT_V1", "execution_id": context_factory(target, 0).execution_id,
            "graph_id": graph["graph_id"], "current_node": target, "status": "READY", "repair_round": 0,
            "updated_at": _now(),
            "node_visits": snapshot.get("node_visits", {}), "edge_traversals": snapshot.get("edge_traversals", {}),
        })
        return controller.run_until_stop(context_factory(target, 0), graph, context_factory, **run_kwargs)
