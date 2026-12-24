"""Baseline-relative revision safety, using the existing non-authoritative support Host.

No business-language dictionary is a Product authority. Uninterpreted input is
pending and blocks progression; only complete normalized effects can prove no delta.
"""
from copy import deepcopy
import re
from aipe_vnext_m2.gates.contracts import canonical_hash

DIMENSIONS = (
    "FEATURE_CAPABILITY", "PRODUCT_SCOPE", "BUSINESS_RULE", "ROLE_PERMISSION",
    "OBJECT_ENTITY", "OBJECT_ATTRIBUTE", "STATE_LIFECYCLE", "USER_WORKFLOW",
    "VALIDATION_CONSTRAINT", "DATA_LIFECYCLE", "DATA_RETENTION", "DATA_DELETION_ARCHIVAL",
    "INTEGRATION", "AUTOMATION", "DEFAULT_BEHAVIOR", "PRODUCT_EXCEPTION_BOUNDARY",
)


def presentation_only(raw):
    # Whole-input grammar, never a substring allowlist. Mixed clauses cannot pass.
    text = raw.strip().rstrip("。.!！")
    position = r"(?:底部|顶部|右上角|左上角|右下角|左下角|页面右上方|页面左上方)"
    action = r"(?:提交按钮|按钮|操作入口)"
    patterns = (
        r"(?:调整|修改)?(?:布局|按钮位置|间距|颜色|字号|字体|视觉层级|排版|微交互|组件表达)",
        r"(?:layout|button placement|spacing|visual hierarchy|component representation)",
        r"把按钮间距改为(?:更宽|更窄)",
        r"(?:把)?" + action + r"(?:从" + position + r")?(?:移到|放到)" + position,
        r"列表改成(?:卡片|表格)展示",
        r"错误提示改成(?:顶部|底部)Toast",
        r"详情信息分成[一二三四五六七八九十0-9]+个Tab",
        r'按钮文案从[“"]([^“”"，。；]+)[”"]改为[“"]确认\1[”"]',
        r"REJECT",
    )
    return any(re.fullmatch(pattern, text, re.I) for pattern in patterns)


def baseline(runtime):
    fact = runtime._lifecycle.get("q3_acceptance") or {}
    decision = fact.get("decision", {})
    definition = fact.get("accepted_definition")
    if definition is None:
        definition = runtime.repository.read(runtime.candidate_id)
        if decision.get("candidate_ref") != {k: definition.get(k) for k in
                ("candidate_id", "candidate_version", "candidate_hash")}:
            raise ValueError("MEANING_BASELINE_UNAVAILABLE")
    elif canonical_hash(definition) != decision.get("accepted_definition_hash"):
        raise ValueError("MEANING_BASELINE_INVALID")
    return decision.get("decision_hash"), deepcopy(definition)


def pending(raw, definition_id):
    return {"baseline_definition_id": definition_id, "raw_revision_input": raw,
            "normalized_semantic_effect": [], "affected_product_dimensions": list(DIMENSIONS),
            "derived_materiality": "UNRESOLVED", "required_gate": "HG-Q3",
            "reason": "Product meaning not proven unchanged; semantic extraction required",
            "authority_class": "NON_AUTHORITATIVE_RUNTIME_ASSESSMENT"}


def resolve(definition, pointer):
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError("MEANING_BASELINE_REFERENCE_INVALID")
    value = definition
    try:
        for token in pointer[1:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            value = value[int(token)] if isinstance(value, list) else value[token]
    except (KeyError, IndexError, TypeError, ValueError):
        raise ValueError("MEANING_BASELINE_REFERENCE_INVALID")
    return value


def assessment_request(runtime, record):
    definition_id, definition = baseline(runtime)
    if record["q3_decision_hash"] != definition_id:
        raise ValueError("MEANING_ASSESSMENT_STALE_BASELINE")
    request = {"review_kind": "PRODUCT_MEANING_DELTA", "baseline_definition_id": definition_id,
        "accepted_definition": definition, "raw_revision_input": record["raw"],
        "revision_hash": record["revision_hash"], "protected_dimensions": list(DIMENSIONS),
        "instruction": "Normalize every proposed effect relative to this accepted definition. Return request_hash, raw_revision_input, effects, unresolved. Each effect has dimension, target, baseline_refs, before, after, reason. Before/after are normalized JSON meanings, not prose or materiality flags. baseline_refs map exact JSON Pointers to original accepted values. Equal meanings use identical normalized values and nonempty baseline_refs. Absent facts use before=null. Cover the entire input, preserving conditions, exceptions, units, scope and actors. Uncertain equivalence goes in unresolved; never assume calendar units equivalent without product context. Presentation uses dimension=PRESENTATION. This assessment creates no Product authority."}
    request["request_hash"] = canonical_hash(request)
    return request


def assessment_result(request, result):
    """Validate and derive from the same canonical request on write and reload."""
    definition_id = request["baseline_definition_id"]
    definition = request["accepted_definition"]
    record = {"raw": request["raw_revision_input"]}
    if (not isinstance(result, dict) or set(result) != {"request_hash", "raw_revision_input", "effects", "unresolved"}
            or result["request_hash"] != request["request_hash"] or result["raw_revision_input"] != record["raw"]
            or not isinstance(result["effects"], list) or not isinstance(result["unresolved"], list)):
        raise ValueError("MEANING_ASSESSMENT_INVALID")
    dimensions = set()
    changed = False
    seen = set()
    for effect in result["effects"]:
        if (not isinstance(effect, dict) or set(effect) != {"dimension", "target", "baseline_refs", "before", "after", "reason"}
                or effect["dimension"] not in DIMENSIONS + ("PRESENTATION",)
                or not isinstance(effect["target"], str) or not effect["target"].strip()
                or not isinstance(effect["baseline_refs"], dict) or not effect["reason"]):
            raise ValueError("MEANING_EFFECT_INVALID")
        key = (effect["dimension"], effect["target"])
        if key in seen:
            raise ValueError("MEANING_EFFECT_DUPLICATE")
        seen.add(key)
        for pointer, value in effect["baseline_refs"].items():
            if canonical_hash(resolve(definition, pointer)) != canonical_hash(value):
                raise ValueError("MEANING_BASELINE_VALUE_MISMATCH")
        if effect["dimension"] == "PRESENTATION":
            # Aggregate every effect; presentation cannot override protected meaning.
            continue
        dimensions.add(effect["dimension"])
        if effect["dimension"] in {"DATA_RETENTION", "DATA_DELETION_ARCHIVAL"}:
            dimensions.update({"DATA_LIFECYCLE", "BUSINESS_RULE"})
        if effect["before"] is not None and not effect["baseline_refs"]:
            raise ValueError("MEANING_BASELINE_SUPPORT_REQUIRED")
        if effect["before"] is None and effect["after"] is None:
            raise ValueError("MEANING_EMPTY_EFFECT")
        changed |= canonical_hash(effect["before"]) != canonical_hash(effect["after"])
    if not result["effects"] and not result["unresolved"]:
        raise ValueError("MEANING_EMPTY_ASSESSMENT")
    materiality = "MATERIAL_PRODUCT_CHANGE" if changed else "UNRESOLVED" if result["unresolved"] else "SEMANTIC_RESTATEMENT" if dimensions else "EXPRESSION_ONLY"
    assessment = {"baseline_definition_id": definition_id, "raw_revision_input": record["raw"],
        "normalized_semantic_effect": deepcopy(result["effects"]),
        "affected_product_dimensions": sorted(dimensions) if not result["unresolved"] else sorted(dimensions) or list(DIMENSIONS),
        "derived_materiality": materiality, "required_gate": "HG-Q3" if changed or result["unresolved"] else None,
        "reason": "Runtime comparison of normalized before/after meanings; unresolved input fails closed",
        "authority_class": "NON_AUTHORITATIVE_RUNTIME_ASSESSMENT", "request": request, "result": deepcopy(result)}
    return assessment


def assess(runtime, record, host):
    request = assessment_request(runtime, record)
    reviewer = getattr(host, "assess_support", None)
    if not callable(reviewer):
        raise ValueError("MEANING_SUPPORT_REVIEWER_REQUIRED")
    assessment = assessment_result(request, reviewer(deepcopy(request)))
    # Host execution cannot race a new acceptance or revision append.
    if (canonical_hash(assessment_request(runtime, record)) != canonical_hash(request)
            or record not in runtime._lifecycle.get("prototype_revisions", [])):
        raise ValueError("MEANING_ASSESSMENT_STALE_BASELINE")
    return assessment


def validate_persisted_assessment(runtime, record, entry, position):
    """An outer digest cannot confer revision ownership on an inner assessment."""
    try:
        if (not isinstance(record, dict)
                or record.get("revision_hash") != canonical_hash({k: v for k, v in record.items() if k != "revision_hash"})
                or record not in runtime._lifecycle.get("prototype_revisions", [])
                or not isinstance(entry, dict)
                or set(entry) != {"revision_hash", "assessment", "order", "assessment_hash"}
                or entry["revision_hash"] != record["revision_hash"]
                or type(entry["order"]) is not int or entry["order"] != position
                or entry["assessment_hash"] != canonical_hash({k: v for k, v in entry.items() if k != "assessment_hash"})):
            raise ValueError("ASSESSMENT_REFERENCE_INCONSISTENT")
        request = assessment_request(runtime, record)
        fact = runtime._lifecycle["q3_acceptance"]
        if (canonical_hash(record["candidate_ref"]) != canonical_hash(fact["decision"]["candidate_ref"])
                or record["candidate_ref"]["candidate_id"] != runtime.candidate_id):
            raise ValueError("ASSESSMENT_REFERENCE_INCONSISTENT")
        saved = entry["assessment"]
        if canonical_hash(saved["request"]) != canonical_hash(request):
            raise ValueError("ASSESSMENT_REFERENCE_INCONSISTENT")
        expected = assessment_result(request, saved["result"])
        if canonical_hash(saved) != canonical_hash(expected):
            raise ValueError("ASSESSMENT_REFERENCE_INCONSISTENT")
        return expected
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("ASSESSMENT_REFERENCE_INCONSISTENT") from exc
