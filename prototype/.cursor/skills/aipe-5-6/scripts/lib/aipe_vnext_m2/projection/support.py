"""Bounded claim-support read model for R5 Human Review Projection."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Mapping, Sequence


class ProjectionSupportError(ValueError):
    pass


CLAIM_FAMILIES = {
    "GOAL",
    "ACTOR",
    "TASK_OR_RESPONSIBILITY",
    "PRODUCT_STRUCTURE",
    "JOURNEY",
    "WORKFLOW_RELATION",
    "ACCEPTED_DECISION",
    "R4_FINDING",
    "ASSUMPTION",
    "CAPABILITY_STATE",
    "AUTHORITY_BINDING",
}

_COLLECTION_FAMILIES = {
    "roles": "ACTOR",
    "actions": "TASK_OR_RESPONSIBILITY",
    "page_responsibilities": "TASK_OR_RESPONSIBILITY",
    "journeys": "JOURNEY",
    "workflows": "WORKFLOW_RELATION",
    "exceptions": "WORKFLOW_RELATION",
}

_STRUCTURE_LABELS = {
    "applications": "产品应用",
    "business_objects": "业务对象",
    "capabilities": "产品能力",
    "pages": "产品页面",
    "navigation": "产品导航",
    "fields": "业务字段",
    "solution_choices": "产品结构选择",
}


def _hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _nonempty(value: Any, fallback: str) -> str:
    return str(value).strip() if isinstance(value, str) and value.strip() else fallback


def _candidate_subject(source_ref: str) -> str:
    return source_ref.rsplit("::", 1)[-1]


def _atom_fields(source_ref: str, source: Mapping[str, Any]) -> dict[str, Any]:
    source_type = str(source.get("source_type", ""))
    content = copy.deepcopy(dict(source.get("content", {})))
    subject_ref = source_ref
    if source_type == "GOAL":
        family = "GOAL"
        text = _nonempty(content.get("statement"), "已接受产品目标。")
    elif source_type == "INTENT":
        family = "GOAL"
        scope = content.get("scope", [])
        text = "产品范围覆盖：" + "、".join(str(item) for item in scope) if scope else "已接受产品意图。"
    elif source_type == "DECISION":
        family = "ACCEPTED_DECISION"
        text = _nonempty(content.get("statement"), f"已接受决策 {source_ref}。")
    elif source_type == "FINDING":
        family = "R4_FINDING"
        text = _nonempty(content.get("problem_statement"), f"R4 发现 {source_ref}。")
    elif source_type == "ASSUMPTION":
        family = "ASSUMPTION"
        text = _nonempty(content.get("statement"), f"当前假设 {source_ref}。")
    elif source_type == "CAPABILITY":
        family = "CAPABILITY_STATE"
        state = _nonempty(content.get("status"), "UNKNOWN")
        text = f"产品能力上下文状态为 {state}。"
    elif source_type == "AUTHORITY":
        family = "AUTHORITY_BINDING"
        snapshot = _nonempty(content.get("snapshot_id"), source_ref)
        text = f"投影输入绑定权威快照 {snapshot}。"
    elif source_type == "CANDIDATE":
        collection = str(source.get("collection", ""))
        family = _COLLECTION_FAMILIES.get(collection, "PRODUCT_STRUCTURE")
        subject_ref = _candidate_subject(source_ref)
        label = _nonempty(content.get("human_label"), subject_ref)
        if family == "ACTOR":
            text = f"候选产品角色包括“{label}”。"
        elif family == "TASK_OR_RESPONSIBILITY":
            text = f"候选产品任务或责任包括“{label}”。"
        elif family == "JOURNEY":
            text = f"候选核心旅程包括“{label}”。"
        elif family == "WORKFLOW_RELATION":
            text = f"候选工作流关系包括“{label}”。"
        else:
            text = f"候选{_STRUCTURE_LABELS.get(collection, '产品结构')}包括“{label}”。"
    else:
        raise ProjectionSupportError(f"Unsupported projection source type: {source_type}")
    return {
        "source_type": source_type,
        "source_ref": source_ref,
        "subject_ref": subject_ref,
        "claim_family": family,
        "canonical_value": content,
        "canonical_text": text,
        "support_role": "ESTABLISHES_FACT",
    }


def build_projection_support_index(source_catalog: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    atoms: dict[str, dict[str, Any]] = {}
    source_to_atom: dict[str, str] = {}
    for source_ref in sorted(source_catalog):
        fields = _atom_fields(source_ref, source_catalog[source_ref])
        atom_id = f"SUPPORT::{_hash(fields)[:24]}"
        atom = {"atom_id": atom_id, **fields}
        atoms[atom_id] = atom
        source_to_atom[source_ref] = atom_id
    value = {
        "schema_version": "AIPE_M2_PROJECTION_SUPPORT_INDEX_V1",
        "authority_class": "DETERMINISTIC_READ_MODEL_NON_AUTHORITATIVE",
        "atoms": atoms,
        "source_to_atom": source_to_atom,
    }
    value["support_index_hash"] = _hash(value)
    return value


def validate_projection_support_index(
    value: Mapping[str, Any], source_catalog: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    expected = build_projection_support_index(source_catalog)
    if copy.deepcopy(dict(value)) != expected:
        raise ProjectionSupportError("Projection Support Index does not match Accepted inputs")
    return expected


def resolve_support_atoms(
    atom_refs: Sequence[str], support_index: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if not isinstance(atom_refs, Sequence) or isinstance(atom_refs, (str, bytes)) or not atom_refs:
        raise ProjectionSupportError("claim support atoms must not be empty")
    refs = list(atom_refs)
    if len(refs) != len(set(refs)):
        raise ProjectionSupportError("claim support atoms contain duplicates")
    atoms = support_index.get("atoms", {})
    try:
        return [copy.deepcopy(dict(atoms[ref])) for ref in refs]
    except KeyError as error:
        raise ProjectionSupportError(f"Unknown claim support atom: {error.args[0]}") from error


def render_supported_fact(atom_refs: Sequence[str], support_index: Mapping[str, Any]) -> str:
    texts = [str(atom["canonical_text"]).strip().rstrip("。；") for atom in resolve_support_atoms(atom_refs, support_index)]
    return "；".join(texts) + "。"
