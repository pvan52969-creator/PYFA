from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .atomic import atomic_write


class StoreConflict(RuntimeError):
    pass


class InvalidRecord(RuntimeError):
    pass


def _encode(value: Dict[str, Any]) -> bytes:
    return yaml.safe_dump(value, allow_unicode=True, sort_keys=True).encode("utf-8")


def _load(path: Path) -> Dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise InvalidRecord(f"MALFORMED_RECORD:{path}")
    return value


def _validate_version(value: Dict[str, Any], expected: str) -> None:
    if value.get("schema_version") != expected:
        raise InvalidRecord(f"SCHEMA_VERSION_MISMATCH:{value.get('schema_version')}:{expected}")


class SnapshotStore:
    def __init__(self, root: Path) -> None:
        self.path = root / "runtime-snapshot.yaml"

    def load(self) -> Optional[Dict[str, Any]]:
        if not self.path.exists():
            return None
        value = _load(self.path)
        _validate_version(value, "AIPE_RUNTIME_SNAPSHOT_V1")
        return value

    def save(self, value: Dict[str, Any]) -> None:
        _validate_version(value, "AIPE_RUNTIME_SNAPSHOT_V1")
        atomic_write(self.path, _encode(value))


class ContextStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "contexts"

    def commit(self, value: Dict[str, Any]) -> Path:
        _validate_version(value, "AIPE_RUNTIME_EXECUTION_CONTEXT_RECORD_V1")
        path = self.root / f"{value['execution_id']}.yaml"
        encoded = _encode(value)
        if path.exists() and path.read_bytes() != encoded:
            raise StoreConflict("EXECUTION_CONTEXT_CONFLICT")
        if not path.exists():
            atomic_write(path, encoded)
        return path


class ImmutableResultStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "results"

    def path_for(self, execution_id: str, attempt: int) -> Path:
        return self.root / execution_id / f"attempt-{attempt}.yaml"

    def load(self, execution_id: str, attempt: int) -> Optional[Dict[str, Any]]:
        path = self.path_for(execution_id, attempt)
        if not path.exists():
            return None
        value = _load(path)
        _validate_version(value, "AIPE_NODE_RESULT_V1")
        return value

    def commit(self, value: Dict[str, Any], attempt: int) -> Path:
        _validate_version(value, "AIPE_NODE_RESULT_V1")
        path = self.path_for(value["execution_id"], attempt)
        encoded = _encode(value)
        if path.exists():
            if path.read_bytes() != encoded:
                raise StoreConflict("IMMUTABLE_RESULT_CONFLICT")
            return path
        atomic_write(path, encoded)
        return path


class EventStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "events"

    def append(self, event: Dict[str, Any]) -> Path:
        _validate_version(event, "AIPE_RUNTIME_EVENT_V1")
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f"{event['event_id']}.yaml"
        encoded = _encode(event)
        if path.exists():
            if path.read_bytes() != encoded:
                raise StoreConflict("EVENT_ID_CONFLICT")
            return path
        atomic_write(path, encoded)
        return path

    def list(self) -> List[Dict[str, Any]]:
        return [_load(path) for path in sorted(self.root.glob("*.yaml"))] if self.root.exists() else []

    def has_type(self, execution_id: str, event_type: str) -> bool:
        return any(item.get("execution_id") == execution_id and item.get("event_type") == event_type for item in self.list())


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "evidence"
        self.records = self.root / "records"
        self.index = self.root / "index.yaml"

    def register(self, record: Dict[str, Any]) -> Path:
        evidence_id = record["evidence_id"]
        path = self.records / f"{evidence_id}.yaml"
        encoded = _encode(record)
        if path.exists() and path.read_bytes() != encoded:
            raise StoreConflict("EVIDENCE_ID_CONFLICT")
        if not path.exists():
            atomic_write(path, encoded)
        index = self.load_index()
        entry = {"evidence_id": evidence_id, "record_ref": path.relative_to(self.root).as_posix(), "sha256": hashlib.sha256(encoded).hexdigest()}
        existing = next((item for item in index["entries"] if item["evidence_id"] == evidence_id), None)
        if existing and existing != entry:
            raise StoreConflict("EVIDENCE_INDEX_CONFLICT")
        if not existing:
            index["entries"].append(entry)
            index["entries"].sort(key=lambda item: item["evidence_id"])
            atomic_write(self.index, _encode(index))
        return path

    def load_index(self) -> Dict[str, Any]:
        if not self.index.exists():
            return {"schema_version": "AIPE_MACHINE_EVIDENCE_INDEX_V1", "entries": []}
        value = _load(self.index)
        _validate_version(value, "AIPE_MACHINE_EVIDENCE_INDEX_V1")
        return value


class ReviewSurfaceStore:
    """Append-only review-surface generations with one current pointer."""

    def __init__(self, root: Path) -> None:
        self.root = root / "review-surfaces"

    def _directory(self, surface_id: str) -> Path:
        return self.root / surface_id

    def load(self, surface_id: str) -> Optional[Dict[str, Any]]:
        pointer = self._directory(surface_id) / "current.yaml"
        if not pointer.exists():
            return None
        reference = _load(pointer).get("record_ref")
        if not reference:
            raise InvalidRecord("REVIEW_SURFACE_POINTER_MISSING_RECORD_REF")
        value = _load(self._directory(surface_id) / reference)
        _validate_version(value, "AIPE_HUMAN_REVIEW_SURFACE_V1")
        return value

    def append(self, value: Dict[str, Any]) -> Path:
        _validate_version(value, "AIPE_HUMAN_REVIEW_SURFACE_V1")
        surface_id = value["surface_id"]
        directory = self._directory(surface_id)
        existing = sorted(directory.glob("generation-*.yaml"))
        generation = len(existing) + 1
        path = directory / f"generation-{generation}.yaml"
        atomic_write(path, _encode(value))
        atomic_write(directory / "current.yaml", _encode({"record_ref": path.name}))
        return path


class HumanGateStore:
    """Append-only gate revisions with one explicit current pointer per gate."""

    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "gates"

    def _directory(self, gate_id: str) -> Path:
        return self.root / gate_id

    def load(self, gate_id: str) -> Optional[Dict[str, Any]]:
        pointer = self._directory(gate_id) / "current.yaml"
        if not pointer.exists():
            return None
        reference = _load(pointer).get("record_ref")
        if not reference:
            raise InvalidRecord("HUMAN_GATE_POINTER_MISSING_RECORD_REF")
        value = _load(self._directory(gate_id) / reference)
        _validate_version(value, "AIPE_HUMAN_GATE_V1")
        return value

    def append(self, value: Dict[str, Any]) -> Path:
        _validate_version(value, "AIPE_HUMAN_GATE_V1")
        gate_id = value["gate_id"]
        current = self.load(gate_id)
        expected_revision = 1 if current is None else current.get("revision", 0) + 1
        if value.get("revision") != expected_revision:
            raise StoreConflict("HUMAN_GATE_REVISION_CONFLICT")
        directory = self._directory(gate_id)
        path = directory / f"revision-{expected_revision}.yaml"
        encoded = _encode(value)
        if path.exists() and path.read_bytes() != encoded:
            raise StoreConflict("HUMAN_GATE_RECORD_CONFLICT")
        if not path.exists():
            atomic_write(path, encoded)
        atomic_write(directory / "current.yaml", _encode({"record_ref": path.name}))
        return path


class HumanResponseStore:
    """Immutable human responses keyed by response_id."""

    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "responses"

    def path_for(self, response_id: str) -> Path:
        return self.root / f"{response_id}.yaml"

    def load(self, response_id: str) -> Optional[Dict[str, Any]]:
        path = self.path_for(response_id)
        if not path.exists():
            return None
        value = _load(path)
        _validate_version(value, "AIPE_HUMAN_RESPONSE_V1")
        return value

    def commit(self, value: Dict[str, Any]) -> Path:
        _validate_version(value, "AIPE_HUMAN_RESPONSE_V1")
        response_id = value.get("response_id")
        if not response_id:
            raise InvalidRecord("HUMAN_RESPONSE_ID_REQUIRED")
        path = self.path_for(response_id)
        encoded = _encode(value)
        if path.exists():
            if path.read_bytes() != encoded:
                raise StoreConflict("HUMAN_RESPONSE_ID_CONFLICT")
            return path
        atomic_write(path, encoded)
        return path


class HumanGateCommitStore:
    """Recoverable logical commit records for one Human Gate revision."""

    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "commit-journals"

    def path_for(self, gate_id: str, source_revision: int) -> Path:
        return self.root / gate_id / f"source-revision-{source_revision}.yaml"

    def load(self, gate_id: str, source_revision: Optional[int] = None) -> Optional[Dict[str, Any]]:
        if source_revision is not None:
            path = self.path_for(gate_id, source_revision)
        else:
            candidates = list((self.root / gate_id).glob("source-revision-*.yaml"))
            path = max(
                candidates,
                key=lambda candidate: int(candidate.stem.rsplit("-", 1)[-1]),
            ) if candidates else None
        if path is None or not path.exists():
            return None
        value = _load(path)
        _validate_version(value, "AIPE_HUMAN_GATE_COMMIT_V1")
        return value

    def prepare(self, value: Dict[str, Any]) -> Path:
        _validate_version(value, "AIPE_HUMAN_GATE_COMMIT_V1")
        if value.get("status") != "PREPARED":
            raise InvalidRecord("HUMAN_GATE_COMMIT_MUST_START_PREPARED")
        path = self.path_for(value["gate_id"], int(value["source_gate_revision"]))
        encoded = _encode(value)
        if path.exists():
            current = _load(path)
            if current.get("decision_fingerprint") != value.get("decision_fingerprint"):
                raise StoreConflict("HUMAN_GATE_DECISION_CONFLICT")
            return path
        atomic_write(path, encoded)
        return path

    def mark_committed(self, gate_id: str, source_revision: int, fingerprint: str,
                       committed_at: str) -> Path:
        path = self.path_for(gate_id, source_revision)
        if not path.exists():
            raise InvalidRecord("HUMAN_GATE_COMMIT_NOT_PREPARED")
        value = _load(path)
        if value.get("decision_fingerprint") != fingerprint:
            raise StoreConflict("HUMAN_GATE_DECISION_CONFLICT")
        if value.get("status") == "COMMITTED":
            return path
        value["status"] = "COMMITTED"
        value["committed_at"] = committed_at
        atomic_write(path, _encode(value))
        return path


class ResumeReceiptStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "resume-receipts"

    def _response_path(self, gate_id: str, response_id: str) -> Path:
        return self.root / gate_id / (hashlib.sha256(response_id.encode()).hexdigest() + ".yaml")

    def load(self, gate_id: str, response_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if response_id is not None:
            path = self._response_path(gate_id, response_id)
            if path.exists():
                return _load(path)
        path = self.root / f"{gate_id}.yaml"
        value = _load(path) if path.exists() else None
        return value if response_id is None or value and value.get("response_id") == response_id else None

    def save(self, value: Dict[str, Any], *, response_id: Optional[str] = None) -> Path:
        latest = self.root / f"{value['gate_id']}.yaml"
        path = self._response_path(value["gate_id"], response_id) if response_id is not None else latest
        if response_id is not None and response_id != value.get("response_id"):
            raise StoreConflict("RESUME_RECEIPT_RESPONSE_MISMATCH")
        current = _load(path) if path.exists() else None
        if current and current.get("status") == "COMPLETED" and current != value:
            raise StoreConflict("COMPLETED_RESUME_RECEIPT_IMMUTABLE")
        # Keep every completed response; the legacy lookup remains a latest view.
        if response_id is not None and latest.exists():
            prior = _load(latest)
            archive = self._response_path(value["gate_id"], prior["response_id"])
            if not archive.exists():
                atomic_write(archive, _encode(prior))
        atomic_write(path, _encode(value))
        if response_id is not None:
            atomic_write(latest, _encode(value))
        return path


class HumanInteractionStore:
    """Append-only non-Gate Human interaction revisions."""

    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "interactions"

    def _directory(self, interaction_id: str) -> Path:
        return self.root / interaction_id

    def load(self, interaction_id: str) -> Optional[Dict[str, Any]]:
        pointer = self._directory(interaction_id) / "current.yaml"
        if not pointer.exists():
            return None
        reference = _load(pointer).get("record_ref")
        if not reference:
            raise InvalidRecord("HUMAN_INTERACTION_POINTER_MISSING_RECORD_REF")
        return _load(self._directory(interaction_id) / reference)

    def append(self, value: Dict[str, Any]) -> Path:
        interaction_id = value["interaction_id"]
        current = self.load(interaction_id)
        expected_revision = 1 if current is None else current.get("revision", 0) + 1
        if value.get("revision") != expected_revision:
            raise StoreConflict("HUMAN_INTERACTION_REVISION_CONFLICT")
        directory = self._directory(interaction_id)
        path = directory / f"revision-{expected_revision}.yaml"
        encoded = _encode(value)
        if path.exists() and path.read_bytes() != encoded:
            raise StoreConflict("HUMAN_INTERACTION_RECORD_CONFLICT")
        if not path.exists():
            atomic_write(path, encoded)
        atomic_write(directory / "current.yaml", _encode({"record_ref": path.name}))
        return path


class HumanInteractionResponseStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "interaction-responses"

    def load(self, response_id: str) -> Optional[Dict[str, Any]]:
        path = self.root / f"{response_id}.yaml"
        return _load(path) if path.exists() else None

    def commit(self, value: Dict[str, Any]) -> Path:
        _validate_version(value, "AIPE_HUMAN_INTERACTION_RESPONSE_V1")
        path = self.root / f"{value['response_id']}.yaml"
        encoded = _encode(value)
        if path.exists() and path.read_bytes() != encoded:
            raise StoreConflict("HUMAN_INTERACTION_RESPONSE_ID_CONFLICT")
        if not path.exists():
            atomic_write(path, encoded)
        return path


class HumanInteractionCommitStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "interaction-commit-journals"

    def path_for(self, interaction_id: str, source_revision: int) -> Path:
        return self.root / interaction_id / f"source-revision-{source_revision}.yaml"

    def load(self, interaction_id: str, source_revision: Optional[int] = None) -> Optional[Dict[str, Any]]:
        if source_revision is None:
            candidates = list((self.root / interaction_id).glob("source-revision-*.yaml"))
            path = max(candidates, key=lambda item: int(item.stem.rsplit("-", 1)[-1])) if candidates else None
        else:
            path = self.path_for(interaction_id, source_revision)
        return _load(path) if path and path.exists() else None

    def prepare(self, value: Dict[str, Any]) -> Path:
        _validate_version(value, "AIPE_HUMAN_INTERACTION_COMMIT_V1")
        if value.get("status") != "PREPARED":
            raise InvalidRecord("HUMAN_INTERACTION_COMMIT_MUST_START_PREPARED")
        path = self.path_for(value["interaction_id"], int(value["source_revision"]))
        encoded = _encode(value)
        if path.exists():
            current = _load(path)
            if current.get("decision_fingerprint") != value.get("decision_fingerprint"):
                raise StoreConflict("HUMAN_INTERACTION_DECISION_CONFLICT")
            return path
        atomic_write(path, encoded)
        return path

    def mark_committed(self, interaction_id: str, source_revision: int,
                       fingerprint: str, committed_at: str) -> Path:
        path = self.path_for(interaction_id, source_revision)
        if not path.exists():
            raise InvalidRecord("HUMAN_INTERACTION_COMMIT_NOT_PREPARED")
        value = _load(path)
        if value.get("decision_fingerprint") != fingerprint:
            raise StoreConflict("HUMAN_INTERACTION_DECISION_CONFLICT")
        if value.get("status") == "COMMITTED":
            return path
        value.update(status="COMMITTED", committed_at=committed_at)
        atomic_write(path, _encode(value))
        return path


class HumanInteractionResumeReceiptStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "human" / "interaction-resume-receipts"

    def load(self, interaction_id: str) -> Optional[Dict[str, Any]]:
        path = self.root / f"{interaction_id}.yaml"
        return _load(path) if path.exists() else None

    def save(self, value: Dict[str, Any]) -> Path:
        path = self.root / f"{value['interaction_id']}.yaml"
        current = _load(path) if path.exists() else None
        if current and current.get("status") == "COMPLETED" and current != value:
            raise StoreConflict("COMPLETED_INTERACTION_RESUME_RECEIPT_IMMUTABLE")
        atomic_write(path, _encode(value))
        return path
