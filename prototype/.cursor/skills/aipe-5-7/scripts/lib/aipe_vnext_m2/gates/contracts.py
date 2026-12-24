"""Shared, non-authoritative Gate Review Packet helpers."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any, Mapping


PACKET_SCHEMA = "AIPE_M2_GATE_REVIEW_PACKET_V1"
DECISION_SCHEMA = "AIPE_M2_SHADOW_GATE_DECISION_V1"


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def gate_packet_hash(packet: Mapping[str, Any]) -> str:
    payload = deepcopy(dict(packet))
    payload.pop("packet_hash", None)
    return canonical_hash(payload)


def bind_packet(packet: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(packet))
    if result.get("mode") == "PRODUCTION":
        result.setdefault("trace_anchors", {})["lifecycle_policy"] = "Q4_ENABLED"
    result["packet_hash"] = gate_packet_hash(result)
    return result


def validate_packet_integrity(packet: Mapping[str, Any]) -> bool:
    return (
        packet.get("gate_id") in {"HG-Q1", "HG-Q2", "HG-Q3", "HG-Q4"}
        and (packet.get("mode") != "PRODUCTION" or packet.get("trace_anchors", {}).get("lifecycle_policy") == "Q4_ENABLED")
        and packet.get("schema_version") == PACKET_SCHEMA
        and packet.get("authority_class") == "DERIVED_NON_AUTHORITATIVE_VIEW"
        and packet.get("activation_state") == "NOT_ACTIVE"
        and packet.get("packet_hash") == gate_packet_hash(packet)
    )
