"""Inactive R6 Shadow Binding contract."""

from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

from .contracts import PrototypeContractError, canonical_hash


def create_shadow_binding(
    *, candidate_ref: Mapping[str, Any], decision_refs: Sequence[str], review_context_refs: Sequence[str],
    prototype_run_id: str, manifest_hash: str, reconciliation_hash: str, r6_tree_hash: str,
) -> dict[str, Any]:
    value = {
        "schema_version": "AIPE_M2_R6_SHADOW_BINDING_V1", "state": "SHADOW", "status": "DRAFT", "activation": "NOT_ACTIVE",
        "authority": "NON_AUTHORITATIVE_PROTOTYPE_BINDING", "candidate_ref": copy.deepcopy(dict(candidate_ref)),
        "accepted_decision_refs": sorted(set(decision_refs)), "review_context_refs": sorted(set(review_context_refs)),
        "prototype_run_id": prototype_run_id, "prototype_manifest_hash": manifest_hash,
        "prototype_reconciliation_hash": reconciliation_hash, "r6_tree_hash": r6_tree_hash,
        "effects": {"candidate_mutated": False, "accepted_decision_created": False, "gate_executed": False},
    }
    value["binding_hash"] = canonical_hash(value)
    return validate_shadow_binding(value, current_r6_tree_hash=r6_tree_hash)


def validate_shadow_binding(binding: Mapping[str, Any], *, current_r6_tree_hash: str) -> dict[str, Any]:
    value = copy.deepcopy(dict(binding)); expected = value.pop("binding_hash", None)
    if canonical_hash(value) != expected:
        raise PrototypeContractError("R6_SHADOW_BINDING_HASH_MISMATCH")
    if (value.get("state"), value.get("status"), value.get("activation")) != ("SHADOW", "DRAFT", "NOT_ACTIVE"):
        raise PrototypeContractError("R6_SHADOW_BINDING_CANNOT_ACTIVATE")
    if value.get("authority") != "NON_AUTHORITATIVE_PROTOTYPE_BINDING" or any(value.get("effects", {}).values()):
        raise PrototypeContractError("R6_SHADOW_BINDING_AUTHORITY_VIOLATION")
    if value.get("r6_tree_hash") != current_r6_tree_hash:
        raise PrototypeContractError("R6_SHADOW_BINDING_TREE_STALE")
    value["binding_hash"] = expected
    return value
