"""Resolved identity for the shipped R2 Guardrail policy set."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from aipe_vnext_m2.product.contracts import content_hash


class GuardrailPolicyError(ValueError):
    pass


@dataclass(frozen=True)
class GuardrailPolicyIdentity:
    policy_identity: str
    policy_version: str
    policy_hash: str
    source: str

    def to_dict(self) -> dict[str, str]:
        return {
            "policy_identity": self.policy_identity,
            "policy_version": self.policy_version,
            "policy_hash": self.policy_hash,
            "source": self.source,
        }


_DEFAULT_POLICY_PATH = (
    Path(__file__).resolve().parents[4] / "policies/m2/r2-guardrail-registry-v1.yaml"
)


def resolve_guardrail_policy(path: Path | None = None) -> GuardrailPolicyIdentity:
    source = Path(path or _DEFAULT_POLICY_PATH).expanduser().resolve(strict=True)
    value = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise GuardrailPolicyError("Guardrail policy must be a mapping")
    identity = value.get("policy_identity")
    version = value.get("policy_version")
    if not isinstance(identity, str) or not identity:
        raise GuardrailPolicyError("Guardrail policy identity is missing")
    if not isinstance(version, str) or not version:
        raise GuardrailPolicyError("Guardrail policy version is missing")
    material: dict[str, Any] = dict(value)
    return GuardrailPolicyIdentity(identity, version, content_hash(material), str(source))
