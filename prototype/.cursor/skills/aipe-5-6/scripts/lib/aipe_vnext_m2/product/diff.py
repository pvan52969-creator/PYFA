"""Structured, entity-identity-preserving Candidate diff."""

from __future__ import annotations

from typing import Any, Dict, Mapping

from .contracts import ENTITY_COLLECTIONS


def structured_diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> Dict[str, Any]:
    collections: Dict[str, Any] = {}
    for collection in ENTITY_COLLECTIONS:
        left = before.get(collection, {})
        right = after.get(collection, {})
        added = [right[key] for key in sorted(set(right) - set(left))]
        removed = [left[key] for key in sorted(set(left) - set(right))]
        modified = [
            {"entity_id": key, "before": left[key], "after": right[key]}
            for key in sorted(set(left) & set(right))
            if left[key] != right[key]
        ]
        if added or removed or modified:
            collections[collection] = {"added": added, "removed": removed, "modified": modified}
    scalar_changes = {}
    for field in ("maturity", "intent", "scope"):
        if before.get(field) != after.get(field):
            scalar_changes[field] = {"before": before.get(field), "after": after.get(field)}
    return {
        "schema_version": "AIPE_M2_CANDIDATE_DIFF_V1",
        "candidate_id": before["candidate_id"],
        "from_version": before["candidate_version"],
        "to_version": after["candidate_version"],
        "collections": collections,
        "scalar_changes": scalar_changes,
    }

