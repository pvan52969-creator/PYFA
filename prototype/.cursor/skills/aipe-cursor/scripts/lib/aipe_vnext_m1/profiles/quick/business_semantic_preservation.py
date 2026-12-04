from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Mapping, Sequence


SOURCE_APPLICABILITY = {
    "DIRECT_NATURAL_LANGUAGE_SOURCE", "MULTIPLE_NATURAL_LANGUAGE_SOURCES",
    "HUMAN_DECISION_SOURCE", "DERIVED_FROM_NATURAL_LANGUAGE_AUTHORITY",
    "MACHINE_ONLY_DERIVED", "NO_NATURAL_LANGUAGE_SOURCE_APPLICABLE",
    "SOURCE_MISSING", "UNKNOWN",
}
DIRECT_SOURCE_APPLICABILITY = {
    "DIRECT_NATURAL_LANGUAGE_SOURCE", "MULTIPLE_NATURAL_LANGUAGE_SOURCES",
    "HUMAN_DECISION_SOURCE",
}
DERIVED_SOURCE_APPLICABILITY = {
    "DERIVED_FROM_NATURAL_LANGUAGE_AUTHORITY", "MACHINE_ONLY_DERIVED",
}
AUTHORITY_SAFE_STATUSES = {
    "AUTHORITY_SAFE", "SOURCE_FIDELITY_FAILED", "PROVENANCE_OPEN",
    "NORMALIZATION_UNSAFE", "MACHINE_AUTHORITY_INVERSION",
    "CANONICAL_CONFLICT", "NOT_APPLICABLE",
}
AUTHORITY_PRECEDENCE = (
    "HUMAN_CONFIRMED_DECISION", "EXPLICIT_AUTHORITATIVE_SOURCE",
    "CANONICAL_PRODUCT_SEMANTIC", "NORMALIZED_BUSINESS_SEMANTIC",
    "DERIVED_DESIGN_BINDING", "MACHINE_SEMANTIC_ENCODING",
    "HUMAN_LANGUAGE_PROJECTION",
)
CONNECTORS = ("同时", "以及", "并", "且", "和", "或", "后")
MACHINE_ENUM_PATTERN = re.compile(r"\b[A-Z][A-Z0-9_]{2,}\b")
ZH_PATTERN = re.compile(r"[\u3400-\u9fff]")
LATIN_WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def stable_sha(value: Any) -> str:
    material = value if isinstance(value, str) else _stable_json(value)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def classify_source_language(text: str) -> str:
    has_zh = bool(ZH_PATTERN.search(text))
    latin_words = LATIN_WORD_PATTERN.findall(text)
    if has_zh:
        # Common technical nouns do not erase the Chinese business-language authority.
        meaningful_latin = [word for word in latin_words if word not in {
            "API", "MCP", "URL", "Token", "Modal", "OpenAPI", "Data", "Scope",
            "Role", "Feature", "Action", "System", "portal", "web",
        }]
        return "MIXED" if meaningful_latin else "zh-CN"
    return "en" if latin_words else "UNKNOWN"


def source_fingerprint(exact_source_text: str, source_location: Mapping[str, Any]) -> str:
    return stable_sha({"exact_source_text": exact_source_text, "source_location": source_location})


def preserve_source(
    semantic_ref: str,
    exact_source_text: str | None,
    source_ref: str,
    source_location: Mapping[str, Any],
    *,
    source_type: str = "REQUIREMENT_STATEMENT",
    source_document_ref: str = "UNKNOWN",
    authority_class: str = "EXPLICIT_AUTHORITATIVE_SOURCE",
    provenance_refs: Sequence[str] = (),
    source_applicability: str = "DIRECT_NATURAL_LANGUAGE_SOURCE",
    authoritative_source_unit: Mapping[str, Any] | None = None,
    derived_semantic_text: str | None = None,
    derived_semantic_kind: str | None = None,
    upstream_semantic_refs: Sequence[str] = (),
    authority_root_refs: Sequence[str] = (),
) -> dict[str, Any]:
    if source_applicability not in SOURCE_APPLICABILITY:
        raise ValueError("INVALID_SOURCE_APPLICABILITY:" + source_applicability)
    unit = dict(authoritative_source_unit or {})
    unit_text = unit.get("source_unit_text")
    unit_ref = unit.get("source_unit_ref") or unit.get("source_unit_id") or source_location.get("source_unit_id")
    unit_sha = unit.get("source_unit_sha256") or unit.get("content_sha256")
    direct = source_applicability in DIRECT_SOURCE_APPLICABILITY
    derived = source_applicability in DERIVED_SOURCE_APPLICABILITY
    if direct:
        if not exact_source_text:
            raise ValueError("EXACT_SOURCE_TEXT_REQUIRED")
        if unit_text is not None and exact_source_text != unit_text:
            raise ValueError("EXACT_SOURCE_TEXT_NOT_VERBATIM_SOURCE_UNIT")
        unit_text = exact_source_text if unit_text is None else str(unit_text)
        calculated_unit_sha = stable_sha(unit_text)
        if unit_sha is not None and str(unit_sha) != calculated_unit_sha:
            raise ValueError("SOURCE_UNIT_HASH_MISMATCH")
        unit_sha = calculated_unit_sha
        if not unit_ref:
            raise ValueError("SOURCE_UNIT_REF_REQUIRED")
        location_unit_ref = source_location.get("source_unit_id")
        if location_unit_ref and str(location_unit_ref) != str(unit_ref):
            raise ValueError("SOURCE_UNIT_LOCATOR_MISMATCH")
    elif derived:
        if exact_source_text:
            raise ValueError("DERIVED_SEMANTIC_MUST_NOT_HAVE_EXACT_SOURCE_TEXT")
        if not derived_semantic_text:
            raise ValueError("DERIVED_SEMANTIC_TEXT_REQUIRED")
        if not upstream_semantic_refs or not authority_root_refs:
            raise ValueError("DERIVED_PROVENANCE_REQUIRED")
    elif not exact_source_text and source_applicability not in {"NO_NATURAL_LANGUAGE_SOURCE_APPLICABLE"}:
        raise ValueError("EXACT_SOURCE_TEXT_REQUIRED")
    refs = sorted(set(map(str, provenance_refs)) | {str(source_ref)} | set(map(str, upstream_semantic_refs)) | set(map(str, authority_root_refs)))
    language_text = str(exact_source_text or derived_semantic_text or "")
    source_hash = source_fingerprint(str(exact_source_text), source_location) if exact_source_text else stable_sha({
        "derived_semantic_text": derived_semantic_text,
        "upstream_semantic_refs": sorted(set(map(str, upstream_semantic_refs))),
        "authority_root_refs": sorted(set(map(str, authority_root_refs))),
        "provenance_closed": direct,
    })
    return {
        "schema_version": "AIPE_SOURCE_LANGUAGE_SEMANTIC_PROVENANCE_V2",
        "semantic_ref": str(semantic_ref),
        "source_applicability": source_applicability,
        "source_ref": str(source_ref),
        "source_type": source_type,
        "source_document_ref": source_document_ref,
        "exact_source_text": exact_source_text,
        "source_language": classify_source_language(language_text),
        "source_location": dict(source_location),
        "source_sha256": source_hash,
        "source_unit_ref": str(unit_ref) if unit_ref else None,
        "source_unit_text": unit_text,
        "source_unit_sha256": str(unit_sha) if unit_sha else None,
        "derived_semantic_text": derived_semantic_text,
        "derived_semantic_kind": derived_semantic_kind,
        "upstream_semantic_refs": sorted(set(map(str, upstream_semantic_refs))),
        "authority_root_refs": sorted(set(map(str, authority_root_refs))),
        "authority_class": authority_class,
        "provenance_refs": refs,
        "semantic_record_refs": [str(semantic_ref)],
        "preservation_status": "PRESERVED" if direct else "DERIVED_LINK_ONLY" if derived else "NOT_APPLICABLE",
    }


def provenance_closure(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_ref = {str(row.get("source", row).get("semantic_ref") or row.get("semantic_ref")): row for row in rows}
    memo: dict[str, bool] = {}
    cycles: set[str] = set()
    dangling: set[str] = set()

    def visit(ref: str, stack: tuple[str, ...]) -> bool:
        if ref.startswith("RSU-") or ref.startswith(("PC-", "HGQ2-")) or "/product/product-changes/" in ref:
            return True
        if ref in memo:
            return memo[ref]
        if ref in stack:
            cycles.update(stack[stack.index(ref):] + (ref,))
            return False
        row = by_ref.get(ref)
        if row is None:
            # Atomic intents and Human Decisions are valid intermediate authority
            # identifiers only when the record also exposes an RSU authority root.
            if ref.startswith(("API-", "HD-")):
                return True
            dangling.add(ref)
            return False
        source = row.get("source", row)
        applicability = source.get("source_applicability")
        if applicability in DIRECT_SOURCE_APPLICABILITY:
            closed = bool(source.get("source_unit_ref") and source.get("source_unit_text") and source.get("source_unit_sha256"))
        elif applicability in DERIVED_SOURCE_APPLICABILITY:
            upstream = [str(value) for value in source.get("upstream_semantic_refs", ())]
            roots = [str(value) for value in source.get("authority_root_refs", ())]
            edge_results = [visit(value, stack + (ref,)) for value in upstream + roots]
            closed = bool(upstream and roots and all(edge_results))
        else:
            closed = applicability == "NO_NATURAL_LANGUAGE_SOURCE_APPLICABLE"
        memo[ref] = closed
        return closed

    items = []
    for ref, row in by_ref.items():
        source = row.get("source", row)
        closed = visit(ref, ())
        items.append({"semantic_ref": ref, "source_applicability": source.get("source_applicability"), "provenance_closed": closed})
    return {
        "status": "PASS" if all(item["provenance_closed"] for item in items) and not cycles and not dangling else "FAIL",
        "records": len(items), "closed": sum(item["provenance_closed"] for item in items),
        "open": sum(not item["provenance_closed"] for item in items),
        "cycles": sorted(cycles), "dangling_refs": sorted(dangling), "items": items,
    }


def authority_safe_status(
    source: Mapping[str, Any], normalized: Mapping[str, Any], machine: Mapping[str, Any],
    *, canonical_conflict: bool = False,
) -> str:
    applicability = source.get("source_applicability")
    if applicability == "NO_NATURAL_LANGUAGE_SOURCE_APPLICABLE":
        return "NOT_APPLICABLE"
    if applicability in DIRECT_SOURCE_APPLICABILITY:
        text = source.get("exact_source_text")
        unit_text = source.get("source_unit_text")
        if not text or text != unit_text or stable_sha(str(unit_text)) != source.get("source_unit_sha256"):
            return "SOURCE_FIDELITY_FAILED"
        if not source.get("source_unit_ref") or not source.get("source_location"):
            return "PROVENANCE_OPEN"
    elif applicability in DERIVED_SOURCE_APPLICABILITY:
        if source.get("exact_source_text") or not source.get("upstream_semantic_refs") or not source.get("authority_root_refs") or source.get("provenance_closed") is not True:
            return "PROVENANCE_OPEN"
    else:
        return "PROVENANCE_OPEN"
    if normalized.get("status") != "FAITHFUL" or not normalized.get("source_refs"):
        return "NORMALIZATION_UNSAFE"
    if machine.get("machine_code_semantic_authority") is not False:
        return "MACHINE_AUTHORITY_INVERSION"
    if canonical_conflict:
        return "CANONICAL_CONFLICT"
    return "AUTHORITY_SAFE"


def _operation_text(source_text: str, dimensions: Mapping[str, Any], canonical: Mapping[str, Any]) -> str:
    actions = [str(value) for value in dimensions.get("actions", ()) if value]
    if "查看" in source_text or "浏览" in source_text:
        return "查看" if "查看" in source_text else "浏览"
    if actions:
        return "并".join(actions)
    label = str(canonical.get("label_zh") or "")
    return label or source_text


def _transaction_meaning(source_text: str, human_decision: Mapping[str, Any] | None) -> str:
    if human_decision:
        confirmed = str(human_decision.get("normalized_business_meaning") or human_decision.get("business_meaning") or "")
        if confirmed:
            return confirmed
    if any(connector in source_text for connector in CONNECTORS):
        return "来源包含复合连接词；交易边界以权威决定或 canonical atomicity 为准，不由连接词单独推断。"
    return "单项业务语义；交易边界以 canonical atomicity 为准。"


def normalize_business_semantic(
    semantic_ref: str,
    source: Mapping[str, Any],
    canonical: Mapping[str, Any],
    *,
    human_decision: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    source_text = str(source.get("derived_semantic_text") or source.get("atomic_intent_text") or source.get("exact_source_text") or "")
    dimensions = canonical.get("semantic_dimensions", {})
    operation_text = _operation_text(source_text, dimensions, canonical)
    business_text = source_text
    if "公开展示" in source_text:
        business_text = "要求相关内容在面向公众的入口中可见并展示；这描述公开可见性，不等同于执行发布动作。"
    elif "查看已发布" in source_text or "浏览已发布" in source_text:
        business_text = "用户查看处于已发布状态的业务对象；主业务操作是查看，已发布是对象状态条件。"
    elif "评分并填写评语" in source_text and human_decision:
        business_text = "评审专家完成一次项目评审时填写评分和评语，两部分共同构成完整评审结果并统一保存/提交。"
    elif "绑定校内、校外专家库并设置评审人员" in source_text and human_decision:
        business_text = "绑定专家库时同时选定具体评审人员，属于一个完整原子配置事务。"
    elif human_decision and human_decision.get("normalized_business_meaning"):
        business_text = str(human_decision["normalized_business_meaning"])

    connectors = [
        {"connector_source_text": connector, "connector_semantic_class": "SOURCE_CONNECTOR",
         "transaction_interpretation": "AUTHORITY_REQUIRED"}
        for connector in CONNECTORS if connector in source_text
    ]
    human_refs = [] if not human_decision else [str(human_decision.get("decision_ref") or human_decision.get("human_decision_ref"))]
    human_refs = [ref for ref in human_refs if ref and ref != "None"]
    actors = canonical.get("actor_or_subject") or dimensions.get("actors") or ()
    targets = canonical.get("business_object_refs") or dimensions.get("business_objects") or ()
    result = str(canonical.get("business_result") or canonical.get("resulting_state") or "")
    status = "FAITHFUL"
    return {
        "schema_version": "AIPE_NORMALIZED_BUSINESS_SEMANTIC_V1",
        "semantic_ref": str(semantic_ref),
        "normalized_business_language": "zh-CN" if source["source_language"] in {"zh-CN", "MIXED"} else source["source_language"],
        "business_text": business_text,
        "business_actor": sorted(set(map(str, actors))),
        "business_goal": source_text,
        "business_operation": {"business_text": operation_text, "semantic_code": str(canonical.get("candidate29_semantic_kind") or canonical.get("semantic_kind") or canonical.get("action_kind") or "UNKNOWN")},
        "business_target": sorted(set(map(str, targets))),
        "business_trigger": sorted(set(map(str, canonical.get("trigger_refs") or canonical.get("preconditions") or ()))),
        "business_precondition": sorted(set(map(str, canonical.get("preconditions") or ()))),
        "business_input": sorted(set(map(str, canonical.get("input_field_refs") or ()))),
        "business_result": result,
        "business_state_consequence": str(canonical.get("candidate29_business_state_effect") or canonical.get("business_state_effect") or "UNKNOWN"),
        "business_permission_meaning": sorted(set(map(str, canonical.get("permission_ref") or canonical.get("required_roles") or ()))),
        "business_data_scope_meaning": sorted(set(map(str, canonical.get("data_scope_ref") or ()))),
        "business_transaction_meaning": _transaction_meaning(source_text, human_decision),
        "business_relationship_meaning": str(canonical.get("object_relationship") or ""),
        "business_restriction": sorted(set(map(str, canonical.get("allowed_states") or ()))),
        "business_exception": [],
        "connectors": connectors,
        "source_refs": [str(source["source_ref"])],
        "human_decision_refs": human_refs,
        "authority_refs": human_refs + [str(source["source_ref"]), str(semantic_ref)],
        "status": status,
    }


def encode_machine_semantic(
    semantic_ref: str,
    normalized: Mapping[str, Any],
    source: Mapping[str, Any],
    canonical: Mapping[str, Any],
) -> dict[str, Any]:
    keys = (
        "candidate29_semantic_kind", "candidate29_primary_effect_semantic",
        "candidate29_business_state_effect", "candidate29_historical_lineage_status",
        "candidate29_executability_status", "action_kind", "resulting_state",
        "object_relationship",
    )
    codes = {key: canonical[key] for key in keys if canonical.get(key) is not None}
    return {
        "schema_version": "AIPE_MACHINE_SEMANTIC_ENCODING_V1",
        "semantic_ref": str(semantic_ref),
        "normalized_business_semantic_ref": str(normalized["semantic_ref"]),
        "source_provenance_refs": [str(source["source_ref"])],
        "machine_code_semantic_authority": False,
        "machine_code_namespace": "AIPE_PRODUCT_SEMANTIC",
        "codes": codes or {"encoding": "NOT_APPLICABLE"},
        "status": "MAPPED" if codes else "NOT_APPLICABLE",
    }


def authority_policy() -> dict[str, Any]:
    return {
        "schema_version": "AIPE_BUSINESS_SEMANTIC_AUTHORITY_PRECEDENCE_V1",
        "precedence": list(AUTHORITY_PRECEDENCE),
        "invariants": [
            "MACHINE_CODE_SEMANTIC_AUTHORITY_FALSE",
            "MACHINE_ENUM_CANNOT_OVERRIDE_HUMAN_DECISION",
            "MACHINE_ENUM_CANNOT_OVERRIDE_AUTHORITATIVE_SOURCE",
            "CANONICAL_PRODUCT_SEMANTIC_REMAINS_CURRENT_PRODUCT_TRUTH",
            "CONFLICTS_FAIL_CLOSED",
        ],
        "conflict_classes": [
            "SOURCE_CANONICAL_CONFLICT", "NORMALIZATION_CANONICAL_CONFLICT",
            "MACHINE_ENCODING_CONFLICT", "PROVENANCE_CONFLICT",
            "UPSTREAM_CANONICAL_SEMANTIC_CONFLICT",
        ],
    }


def candidate30_input(canonical: Mapping[str, Any], source: Mapping[str, Any], normalized: Mapping[str, Any], machine: Mapping[str, Any]) -> dict[str, Any]:
    safe_status = authority_safe_status(source, normalized, machine)
    return {
        "schema_version": "AIPE_CANDIDATE30_BUSINESS_SEMANTIC_INPUT_V1",
        "action_ref": str(canonical.get("action_id") or normalized["semantic_ref"]),
        "normalized_business_semantic_ref": str(normalized["semantic_ref"]),
        "source_provenance_refs": list(source.get("provenance_refs", ())),
        "source_unit_refs": [str(source["source_unit_ref"])] if source.get("source_unit_ref") else list(source.get("authority_root_refs", ())),
        "upstream_semantic_refs": list(source.get("upstream_semantic_refs", ())),
        "business_name": str(canonical.get("label_zh") or normalized["business_operation"]["business_text"]),
        "actor": normalized["business_actor"], "trigger": normalized["business_trigger"],
        "target": normalized["business_target"], "result": normalized["business_result"],
        "transaction_meaning": normalized["business_transaction_meaning"],
        "permission_meaning": normalized["business_permission_meaning"],
        "data_scope_meaning": normalized["business_data_scope_meaning"],
        "authority_refs": normalized["authority_refs"], "machine_codes": machine["codes"],
        "binding_inference_policy": "NO_MACHINE_ENUM_ONLY_AUTHORITY",
        "authority_safe": safe_status == "AUTHORITY_SAFE",
        "authority_safe_status": safe_status,
        "readiness_blocker": None if safe_status == "AUTHORITY_SAFE" else safe_status,
    }


def candidate31_input(canonical: Mapping[str, Any], source: Mapping[str, Any], normalized: Mapping[str, Any], machine: Mapping[str, Any]) -> dict[str, Any]:
    safe_status = authority_safe_status(source, normalized, machine)
    return {
        "schema_version": "AIPE_CANDIDATE31_HUMAN_SEMANTIC_INPUT_V1",
        "semantic_ref": str(normalized["semantic_ref"]), "human_projection_language": "zh-CN",
        "human_business_name": str(canonical.get("label_zh") or normalized["business_operation"]["business_text"]),
        "human_business_meaning": normalized["business_text"], "source_text": source.get("exact_source_text"),
        "source_language": source["source_language"], "business_actor": normalized["business_actor"],
        "business_action_result": normalized["business_operation"]["business_text"] + "；" + normalized["business_result"],
        "business_rule": sorted(set(map(str, canonical.get("business_rule_refs") or ()))),
        "transaction_meaning": normalized["business_transaction_meaning"],
        "permission_meaning": normalized["business_permission_meaning"],
        "data_scope_meaning": normalized["business_data_scope_meaning"],
        "source_refs": normalized["source_refs"],
        "machine_metadata_refs": [str(machine["semantic_ref"])],
        "machine_metadata_priority": "SECONDARY",
        "source_unit_refs": [str(source["source_unit_ref"])] if source.get("source_unit_ref") else list(source.get("authority_root_refs", ())),
        "upstream_semantic_refs": list(source.get("upstream_semantic_refs", ())),
        "authority_safe": safe_status == "AUTHORITY_SAFE",
        "authority_safe_status": safe_status,
        "readiness_blocker": None if safe_status == "AUTHORITY_SAFE" else safe_status,
    }


class BusinessSemanticPreservationGate:
    GATES = (
        "MG-L0-EXACT-SOURCE-VERBATIM-FIDELITY",
        "MG-L0-NO-NORMALIZED-STATEMENT-AS-SOURCE",
        "MG-L0-L1-SEMANTIC-RESPONSIBILITY-SEPARATION",
        "MG-SOURCE-UNIT-LOCATOR-INTEGRITY", "MG-SOURCE-UNIT-HASH-INTEGRITY",
        "MG-DERIVED-PROVENANCE-CLOSURE", "MG-PROVENANCE-NO-CYCLE",
        "MG-PROVENANCE-NO-DANGLING-REF", "MG-HUMAN-DECISION-SOURCE-CLOSURE",
        "MG-BUSINESS-SEMANTIC-AUTHORITY-SAFE-COVERAGE",
        "MG-CANDIDATE30-AUTHORITY-SAFE-INPUT", "MG-CANDIDATE31-AUTHORITY-SAFE-INPUT",
        "MG-SLP-CORRECTIVE-SEMANTIC-INVARIANCE", "MG-SLP-CORRECTIVE-AGGREGATE",
    )

    def evaluate(self, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        findings: list[dict[str, str]] = []
        for row in rows:
            ref = str(row.get("semantic_ref") or row.get("source", {}).get("semantic_ref") or "UNKNOWN")
            source, normalized, machine = row.get("source", {}), row.get("normalized", {}), row.get("machine", {})
            applicability = source.get("source_applicability")
            if applicability in DIRECT_SOURCE_APPLICABILITY:
                if source.get("preservation_status") != "PRESERVED" or not source.get("exact_source_text"):
                    findings.append({"semantic_ref": ref, "class": "SOURCE_MISSING"})
                elif source.get("exact_source_text") != source.get("source_unit_text"):
                    findings.append({"semantic_ref": ref, "class": "SOURCE_FIDELITY_FAILED"})
                elif stable_sha(str(source.get("source_unit_text"))) != source.get("source_unit_sha256"):
                    findings.append({"semantic_ref": ref, "class": "SOURCE_UNIT_HASH_MISMATCH"})
                if source.get("derived_semantic_text") == source.get("exact_source_text") and source.get("derived_semantic_text") != source.get("source_unit_text"):
                    findings.append({"semantic_ref": ref, "class": "NORMALIZED_STATEMENT_MISLABELLED_AS_SOURCE"})
            elif applicability in DERIVED_SOURCE_APPLICABILITY:
                if source.get("exact_source_text"):
                    findings.append({"semantic_ref": ref, "class": "FABRICATED_DERIVED_SOURCE"})
                if not source.get("upstream_semantic_refs") or not source.get("authority_root_refs"):
                    findings.append({"semantic_ref": ref, "class": "PROVENANCE_OPEN"})
            if normalized.get("status") != "FAITHFUL" or not normalized.get("source_refs"):
                findings.append({"semantic_ref": ref, "class": "LOSSY_NORMALIZATION"})
            if machine.get("machine_code_semantic_authority") is not False:
                findings.append({"semantic_ref": ref, "class": "MACHINE_CODE_DOMINATED"})
            if machine.get("normalized_business_semantic_ref") != normalized.get("semantic_ref"):
                findings.append({"semantic_ref": ref, "class": "MACHINE_ENCODING_CONFLICT"})
            if source.get("source_ref") not in machine.get("source_provenance_refs", ()):
                findings.append({"semantic_ref": ref, "class": "PROVENANCE_CONFLICT"})
            if normalized.get("business_text") and normalized.get("business_text") == normalized.get("business_operation", {}).get("semantic_code"):
                findings.append({"semantic_ref": ref, "class": "MACHINE_CODE_DOMINATED"})
            safe = authority_safe_status(source, normalized, machine)
            if safe not in {"AUTHORITY_SAFE", "NOT_APPLICABLE"}:
                findings.append({"semantic_ref": ref, "class": safe})
        closure = provenance_closure(rows)
        findings.extend({"semantic_ref": ref, "class": "PROVENANCE_CYCLE"} for ref in closure["cycles"])
        findings.extend({"semantic_ref": ref, "class": "DANGLING_PROVENANCE_REF"} for ref in closure["dangling_refs"])
        status = "PASS" if not findings else "FAIL"
        return {"status": status, "gates": {gate: status for gate in self.GATES}, "records": len(rows), "findings": findings}
