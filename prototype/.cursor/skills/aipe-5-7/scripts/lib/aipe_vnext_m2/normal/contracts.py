"""One lightweight, non-authoritative Agent assistance proposal contract."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Sequence

import jsonschema
import yaml

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.product.contracts import validate_candidate_artifact


class NormalBoundaryRejected(ValueError):
    pass


SCHEMA = "AIPE_M2_AGENT_ASSISTANCE_PROPOSAL_V1"
_SCHEMA_PATH = Path(__file__).resolve().parents[4] / "contracts/schemas/AIPE_M2_AGENT_ASSISTANCE_PROPOSAL_V1.yaml"
_FORBIDDEN_TOKENS = {
    "accepted_decision", "gate_outcome", "canonical_baseline", "commit_receipt",
    "expected_page_set", "expected_action_set", "placement_generator", "m1_prototype",
}


@lru_cache(maxsize=1)
def _schema() -> Mapping[str, Any]:
    return yaml.safe_load(_SCHEMA_PATH.read_text(encoding="utf-8"))


def candidate_ref(candidate: Mapping[str, Any]) -> dict[str, Any]:
    value = validate_candidate_artifact(candidate)
    return {
        "candidate_id": value["candidate_id"],
        "candidate_version": value["candidate_version"],
        "candidate_hash": value["candidate_hash"],
    }


def _contains_forbidden(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(
            any(token in str(key).casefold() for token in _FORBIDDEN_TOKENS) or _contains_forbidden(item)
            for key, item in value.items()
        )
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return any(_contains_forbidden(item) for item in value)
    return False


def validate_agent_assistance_proposal(value: Mapping[str, Any]) -> dict[str, Any]:
    proposal = deepcopy(dict(value))
    supplied_hash = proposal.pop("proposal_hash", None)
    if supplied_hash != canonical_hash(proposal):
        raise NormalBoundaryRejected("AGENT_PROPOSAL_INTEGRITY_INVALID")
    proposal["proposal_hash"] = supplied_hash
    errors = sorted(
        jsonschema.Draft202012Validator(_schema()).iter_errors(proposal),
        key=lambda item: tuple(str(part) for part in item.absolute_path),
    )
    if errors:
        raise NormalBoundaryRejected(f"AGENT_PROPOSAL_SCHEMA_INVALID:{errors[0].json_path}")
    agent_controlled_content = {
        key: proposal[key]
        for key in ("suggested_changes", "questions", "alternatives", "omission_analysis", "rationale")
    }
    if _contains_forbidden(agent_controlled_content):
        raise NormalBoundaryRejected("AGENT_PROPOSAL_AUTHORITY_ESCALATION_FORBIDDEN")
    return proposal


def build_agent_assistance_proposal(
    candidate: Mapping[str, Any], *, proposal_id: str,
    suggested_changes: Sequence[Mapping[str, Any]], questions: Sequence[str] = (),
    alternatives: Sequence[str] = (), omission_analysis: Sequence[str] = (),
    rationale: str,
) -> dict[str, Any]:
    value = {
        "schema_version": SCHEMA,
        "proposal_id": proposal_id,
        "lifecycle": "DRAFT",
        "activation_state": "NOT_ACTIVE",
        "authority_class": "NON_AUTHORITATIVE_AGENT_ASSISTANCE",
        "base_candidate_ref": candidate_ref(candidate),
        "suggested_changes": deepcopy(list(suggested_changes)),
        "questions": list(questions),
        "alternatives": list(alternatives),
        "omission_analysis": list(omission_analysis),
        "rationale": rationale,
        "effects": {
            "candidate_mutated": False,
            "accepted_decision_created": False,
            "maturity_advanced": False,
            "canonicalized": False,
        },
    }
    value["proposal_hash"] = canonical_hash(value)
    return validate_agent_assistance_proposal(value)
