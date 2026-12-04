from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional


@dataclass(frozen=True)
class EnvelopeDecision:
    allowed: bool
    reason: str = ""


class AuthorizedEnvelopeGuard:
    def validate(self, requirement: str, envelope: Optional[Dict[str, Any]], *, expected_baseline_hash: str = "",
                 requested_scope: Optional[Mapping[str, Iterable[str]]] = None,
                 requested_deltas: Iterable[str] = ()) -> EnvelopeDecision:
        if requirement == "NONE":
            return EnvelopeDecision(True)
        if requirement != "AUTHORIZED_EXECUTION_ENVELOPE":
            return EnvelopeDecision(False, "UNKNOWN_AUTHORIZATION_REQUIREMENT")
        if not envelope:
            return EnvelopeDecision(False, "MISSING_AUTHORIZED_EXECUTION_ENVELOPE")
        if envelope.get("schema_version") != "AIPE_AUTHORIZED_EXECUTION_ENVELOPE_V1":
            return EnvelopeDecision(False, "INVALID_AUTHORIZED_EXECUTION_ENVELOPE")
        authorization = envelope.get("authorization", {})
        status = authorization.get("status")
        if status != "AUTHORIZED":
            return EnvelopeDecision(False, f"ENVELOPE_{status or 'STATUS_MISSING'}")
        if expected_baseline_hash and envelope.get("engineering_baseline", {}).get("hash") != expected_baseline_hash:
            return EnvelopeDecision(False, "ENGINEERING_BASELINE_HASH_MISMATCH")
        expires_at = envelope.get("expires_at")
        if expires_at:
            try:
                expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            except ValueError:
                return EnvelopeDecision(False, "INVALID_ENVELOPE_EXPIRY")
            if expiry <= datetime.now(timezone.utc):
                return EnvelopeDecision(False, "ENVELOPE_EXPIRED")
        permitted_scope = envelope.get("execution_scope", {})
        for key, values in (requested_scope or {}).items():
            if not set(values).issubset(set(permitted_scope.get(key, []))):
                return EnvelopeDecision(False, f"ENVELOPE_SCOPE_VIOLATION:{key}")
        allowed = set(envelope.get("allowed_deltas", {}).get("implementation", []))
        allowed.update(envelope.get("allowed_deltas", {}).get("engineering_projection", []))
        if not set(requested_deltas).issubset(allowed):
            return EnvelopeDecision(False, "ENVELOPE_DELTA_VIOLATION")
        return EnvelopeDecision(True)


class ProtectedBoundaryViolation(RuntimeError):
    pass


class ProtectedBoundaryGuard:
    @staticmethod
    def capture(paths: Mapping[str, Path]) -> Dict[str, str]:
        hashes: Dict[str, str] = {}
        for boundary, path in paths.items():
            if not path.exists() or not path.is_file():
                raise ProtectedBoundaryViolation(f"PROTECTED_BOUNDARY_MISSING:{boundary}")
            hashes[boundary] = hashlib.sha256(path.read_bytes()).hexdigest()
        return hashes

    @staticmethod
    def verify(before: Mapping[str, str], after: Mapping[str, str]) -> None:
        changed = sorted(key for key, value in before.items() if after.get(key) != value)
        if changed:
            raise ProtectedBoundaryViolation("UNAUTHORIZED_PROTECTED_BOUNDARY_DRIFT:" + ",".join(changed))
