"""Runtime-independent product workflow helpers.

These helpers use project-owned decision files when one already exists. They
never create a state store, Formal receipt, Gate transaction, or qualification
record. Gate statuses are recomputed from the supplied snapshots on every call.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from .contracts import content_hash, validate_candidate_artifact
from .review_views import (
    AUTHORITY,
    assemble_definition_handoff,
    project_change_impact,
    project_current_context,
    verify_constraint_evidence,
)

LIGHTWEIGHT_DECISION_TYPE = "LIGHTWEIGHT_PRODUCT_DECISION"
FORMAL_RECEIPT_PATH_PARTS = ("human-decisions", "receipts")
GATES = ("HG-Q1", "HG-Q2", "HG-Q3", "HG-Q4", "HG-D1", "HG-D2")
GATE_STATES = (
    "NOT_STARTED", "READY_FOR_HUMAN_CONFIRMATION", "CONFIRMED_LIGHTWEIGHT",
    "REVISE_REQUIRED", "PAUSED", "BLOCKED_BY_MISSING_PRODUCT_INPUT", "HANDED_OFF",
)
DECISIONS = {"CONFIRM", "REVISE", "REJECT", "PAUSE"}
_DECISION_MARKER = "AIPE-LIGHTWEIGHT-DECISION"


class LightweightRecordError(ValueError):
    pass


def _as_record(value: Mapping[str, Any]) -> dict[str, Any]:
    record = deepcopy(dict(value))
    required = ("project_ref", "gate_id", "decision", "decision_scope", "source_refs", "next_action")
    if record.get("record_type") != LIGHTWEIGHT_DECISION_TYPE:
        raise LightweightRecordError("LIGHTWEIGHT_RECORD_TYPE_REQUIRED")
    if record.get("gate_id") not in GATES:
        raise LightweightRecordError("LIGHTWEIGHT_GATE_INVALID")
    if record.get("decision") not in DECISIONS:
        raise LightweightRecordError("LIGHTWEIGHT_DECISION_INVALID")
    if any(key not in record for key in required):
        raise LightweightRecordError("LIGHTWEIGHT_RECORD_FIELD_MISSING")
    if any(not isinstance(record[key], str) or not record[key].strip()
           for key in ("project_ref", "decision_scope", "next_action")):
        raise LightweightRecordError("LIGHTWEIGHT_RECORD_VALUE_MISSING")
    if record.get("formal_equivalent") not in (None, "NONE"):
        raise LightweightRecordError("LIGHTWEIGHT_FORMAL_EQUIVALENT_FORBIDDEN")
    record["formal_equivalent"] = "NONE"
    record["authority_class"] = LIGHTWEIGHT_DECISION_TYPE
    return record


def discover_decision_file(workspace: Path | str, *, candidates: Iterable[str] = ()) -> Path | None:
    """Find an existing project-owned decision file; never creates one."""
    root = Path(workspace).resolve(strict=True)
    names = tuple(candidates) or (
        "Decision Log.md", "decision-log.md", "DECISION_LOG.md", "Human Decision.md",
        "human-decision.md", "Product Decision.md", "Working Decision.md",
    )
    # A child project's or archived log must never be selected by lexical order.
    matches = [root / name for name in names if (root / name).is_file()]
    if len(matches) > 1:
        raise LightweightRecordError("AMBIGUOUS_PROJECT_DECISION_FILE")
    return matches[0] if matches else None


def _reject_formal_path(path: Path) -> None:
    if any(part in FORMAL_RECEIPT_PATH_PARTS for part in path.parts):
        raise LightweightRecordError("FORMAL_RECEIPT_PATH_FORBIDDEN")
    if path.suffix.lower() != ".md":
        raise LightweightRecordError("LIGHTWEIGHT_MARKDOWN_LOG_REQUIRED")


def _record_id(record):
    return content_hash({k: v for k, v in record.items() if k != "record_id"})


def _project_path(workspace, locator):
    if workspace is None or not isinstance(locator, str) or not locator:
        raise LightweightRecordError("PROJECT_SOURCE_ROOT_REQUIRED")
    root = Path(workspace).resolve(strict=True)
    path = (root / locator).resolve(strict=True)
    if root not in path.parents or not path.is_file():
        raise LightweightRecordError("PROJECT_SOURCE_OUTSIDE_WORKSPACE")
    if any(part in FORMAL_RECEIPT_PATH_PARTS for part in path.parts):
        raise LightweightRecordError("FORMAL_RECEIPT_PATH_FORBIDDEN")
    return path


def _source_binding(workspace, locator):
    path = _project_path(workspace, locator)
    return {"path": str(path.relative_to(Path(workspace).resolve())),
            "content_hash": content_hash({"text": path.read_text(encoding="utf-8")})}


def _check_record(record, candidate, project_ref, workspace):
    row = _as_record(record)
    if not project_ref or row["project_ref"] != project_ref:
        raise LightweightRecordError("DECISION_PROJECT_MISMATCH")
    if row.get("candidate_hash") != candidate["candidate_hash"]:
        raise LightweightRecordError("DECISION_CANDIDATE_STALE")
    if row.get("record_id") != _record_id(row):
        raise LightweightRecordError("DECISION_RECORD_CHANGED")
    if not row.get("recorded_at") or not row.get("decision_text"):
        raise LightweightRecordError("DECISION_SOURCE_MISSING")
    source = row.get("human_source")
    if not isinstance(source, Mapping):
        raise LightweightRecordError("HUMAN_SOURCE_REFERENCE_MISSING")
    path = _project_path(workspace, source.get("path"))
    # Exclude generated markers: an appended summary cannot serve as its source.
    text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                     if _DECISION_MARKER not in line)
    if not source.get("quote") or source["quote"] not in text:
        raise LightweightRecordError("HUMAN_SOURCE_QUOTE_MISSING")
    if row["decision_text"] != source["quote"] or not source.get("turn_ref"):
        raise LightweightRecordError("HUMAN_SOURCE_REFERENCE_MISSING")
    if not isinstance(row.get("source_bindings"), list) or not row["source_bindings"]:
        raise LightweightRecordError("DECISION_MATERIAL_BINDING_MISSING")
    if row.get("source_refs") != [item["path"] for item in row["source_bindings"]]:
        raise LightweightRecordError("DECISION_MATERIAL_REFERENCE_MISMATCH")
    for item in row["source_bindings"]:
        if item != _source_binding(workspace, item["path"]):
            raise LightweightRecordError("DECISION_MATERIAL_STALE")
    if not isinstance(row.get("supersedes"), list) or any(not isinstance(x, str) for x in row["supersedes"]):
        raise LightweightRecordError("DECISION_SUPERSESSION_INVALID")
    return row


def read_lightweight_decisions(path: Path | str | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    target = Path(path).resolve(strict=True)
    _reject_formal_path(target)
    text = target.read_text(encoding="utf-8")
    records = []
    for line in text.splitlines():
        if not line.startswith("<!-- " + _DECISION_MARKER + ":") or not line.endswith(" -->"):
            continue
        try:
            record = _as_record(json.loads(line[len("<!-- " + _DECISION_MARKER + ":"):-4]))
        except (TypeError, ValueError) as exc:
            raise LightweightRecordError("LIGHTWEIGHT_RECORD_INVALID") from exc
        records.append(record)
    return records


def append_lightweight_decision(path: Path | str | None, record: Mapping[str, Any], *,
                                candidate=None, project_ref=None, workspace=None) -> dict[str, Any]:
    """Append to an existing project file, without creating a new file."""
    if path is None:
        raise LightweightRecordError("EXISTING_PROJECT_DECISION_FILE_REQUIRED")
    target = Path(path).resolve()
    _reject_formal_path(target)
    if not target.is_file():
        raise LightweightRecordError("EXISTING_PROJECT_DECISION_FILE_REQUIRED")
    normalized = _check_record(record, validate_candidate_artifact(candidate), project_ref, workspace)
    existing = read_lightweight_decisions(target)
    if normalized in existing:
        return normalized
    if any(not any(old.get("record_id") == ref and old.get("project_ref") == project_ref
                   and old.get("gate_id") == normalized["gate_id"] for old in existing)
           for ref in normalized["supersedes"]):
        raise LightweightRecordError("DECISION_SUPERSESSION_TARGET_MISSING")
    marker = "<!-- " + _DECISION_MARKER + ":" + json.dumps(normalized, ensure_ascii=False, sort_keys=True) + " -->\n"
    with target.open("a", encoding="utf-8") as handle:
        handle.write("\n" + marker)
    return normalized


def _applicable_decision(records, gate, candidate, project_ref, workspace):
    rows, diagnostics = {}, []
    for record in records:
        if record.get("gate_id") != gate:
            continue
        try:
            row = _check_record(record, candidate, project_ref, workspace)
            rows[row["record_id"]] = row
        except (OSError, TypeError, KeyError, ValueError) as exc:
            diagnostics.append((record.get("record_id"), str(exc)))
    all_rows = {r.get("record_id"): r for r in records if r.get("gate_id") == gate
                and r.get("project_ref") == project_ref and r.get("record_id")}
    superseded = set()
    for row in rows.values():
        for ref in row["supersedes"]:
            old = all_rows.get(ref)
            if not old or old.get("record_id") != _record_id(old):
                diagnostics.append((row["record_id"], "DECISION_SUPERSESSION_TARGET_MISSING"))
            else:
                superseded.add(ref)
    active = [row for key, row in rows.items() if key not in superseded]
    diagnostics = [message for key, message in diagnostics if key not in superseded]
    if diagnostics or len(active) > 1 or (rows and not active):
        return None, diagnostics + ["DECISION_APPLICABILITY_UNRESOLVED"]
    return (active[0] if active else None), []


def _has_product_input(candidate: Mapping[str, Any], gate: str) -> bool:
    if gate == "HG-Q1":
        return bool(candidate.get("intent") and candidate.get("scope"))
    if gate == "HG-Q2":
        return bool(candidate.get("capabilities") and candidate.get("roles") and candidate.get("actions"))
    if gate == "HG-Q3":
        return bool(candidate.get("pages") and candidate.get("actions"))
    return True  # Q4/D1/D2 require explicit materials below, never generic refs.


def _gate_materials(gate, materials, workspace):
    required = {"HG-Q4": {"prototype", "interaction_evidence"},
                "HG-D1": {"engineering_plan"},
                "HG-D2": {"delivery", "validation"}}.get(gate, set())
    rows = materials.get(gate, [])
    try:
        bindings = [_source_binding(workspace, row["path"]) for row in rows]
        present = {row["kind"] for row in rows}
        return required <= present, bindings
    except (OSError, KeyError, TypeError, ValueError):
        return False, []


def derive_gate_views(candidate: Mapping[str, Any], *, decisions=(), impact=(), project_ref=None,
                      workspace=None, gate_materials=None) -> dict[str, Any]:
    """Derive six product checkpoints from current inputs; no persisted state."""
    candidate = validate_candidate_artifact(candidate)
    records = list(decisions)
    impacted = set()
    impact_unresolved = False
    for row in impact:
        if row.get("state") in {"REQUIRES_UPDATE", "REQUIRES_REVALIDATION", "UNRESOLVED"}:
            gate = row.get("earliest_gate", row.get("gate_id"))
            if gate not in GATES or row.get("structural_status") == "UNRESOLVED":
                impact_unresolved = True
            else:
                impacted.update(GATES[GATES.index(gate):])
    views = []
    for gate in GATES:
        latest, diagnostics = _applicable_decision(records, gate, candidate, project_ref, workspace)
        materials_ready, material_bindings = _gate_materials(gate, gate_materials or {}, workspace)
        if latest and any(item not in latest["source_bindings"] for item in material_bindings):
            latest = None
            diagnostics.append("GATE_MATERIAL_NOT_CONFIRMED")
        if latest and latest.get("decision") == "PAUSE":
            state = "PAUSED"
        elif latest and latest.get("decision") in {"REVISE", "REJECT"}:
            state = "REVISE_REQUIRED"
        elif gate in impacted:
            state = "REVISE_REQUIRED"
        elif diagnostics or impact_unresolved or not _has_product_input(candidate, gate) or not materials_ready:
            state = "BLOCKED_BY_MISSING_PRODUCT_INPUT"
        elif views and views[-1]["state"] != "CONFIRMED_LIGHTWEIGHT":
            state = "NOT_STARTED"
            diagnostics.append("UPSTREAM_PRODUCT_CONFIRMATION_REQUIRED")
        elif latest and latest.get("decision") == "CONFIRM":
            state = "CONFIRMED_LIGHTWEIGHT"
        else:
            state = "READY_FOR_HUMAN_CONFIRMATION"
        views.append({
            "gate_id": gate,
            "state": state,
            "derived": True,
            "authority_class": AUTHORITY,
            "decision_ref": deepcopy(latest),
            "diagnostics": diagnostics,
            "source_assurance": "PROJECT_RECORDED_HUMAN_SOURCE_NOT_PLATFORM_AUTHENTICATED",
            "impact_refs": [deepcopy(row) for row in impact if row.get("gate_id") == gate],
            "formal_equivalent": "NONE",
        })
    return {"authority_class": AUTHORITY, "derived": True, "formal_gate_state": "NOT_ISSUED", "gates": views}


def build_lightweight_review(candidate: Mapping[str, Any], *, working=None, decision_context=None,
                             decisions=(), impact_notes=(), artifacts=(), content_bindings=(),
                             constraint_cases=(), clause_notes=(), prototype=None,
                             project_ref=None, workspace=None, gate_materials=None):
    """Build a complete product review without a Formal Runtime instance."""
    candidate = validate_candidate_artifact(candidate)
    working = deepcopy(working or {"records": []})
    decision_context = deepcopy(decision_context or {})
    impact = project_change_impact(candidate, impact_notes, artifacts=artifacts)
    result = {
        "authority_class": AUTHORITY,
        "execution_mode": "LIGHTWEIGHT_PRODUCT",
        "formal_runtime_status": "NOT_REQUESTED",
        "current_context": project_current_context(candidate, working, decision_context, clause_notes=clause_notes),
        "change_impact": impact,
        "interaction_evidence": verify_constraint_evidence(candidate, constraint_cases, prototype=prototype),
        "handoff": assemble_definition_handoff(candidate, content_bindings, prototype=prototype),
    }
    result["gates"] = derive_gate_views(candidate, decisions=decisions, impact=impact["entries"],
        project_ref=project_ref, workspace=workspace, gate_materials=gate_materials)
    context = result["current_context"]
    context["lightweight_product_decisions"] = [deepcopy(row["decision_ref"])
        for row in result["gates"]["gates"] if row["state"] == "CONFIRMED_LIGHTWEIGHT"]
    context["lightweight_decision_diagnostics"] = [
        {"gate_id": row["gate_id"], "diagnostics": row["diagnostics"]}
        for row in result["gates"]["gates"] if row["diagnostics"]]
    semantic = "READY_FOR_HUMAN_REVIEW"
    if context["unresolved"] or context["lightweight_decision_diagnostics"] or impact.get("stale_artifacts"):
        semantic = "UNRESOLVED"
    if result["handoff"]["content_status"] == "MISSING_CONTENT":
        semantic = "SEMANTIC_GAP"
    observations = [row["executed_interaction_evidence"]["status"]
                    for row in result["interaction_evidence"]["cases"]]
    if "CONTRADICTION" in observations:
        semantic = "SEMANTIC_GAP"
    elif "STALE" in observations or impact.get("stale_artifacts"):
        semantic = "STALE"
    elif any(x not in {"VERIFIED_OBSERVATION"} for x in observations):
        semantic = "EVIDENCE_INSUFFICIENT"
    result["product_semantic_status"] = semantic
    result["execution_authorization"] = False
    result["formal_authority"] = "NOT_ISSUED_BY_LIGHTWEIGHT_REVIEW"
    result["handoff"]["PRODUCT_SEMANTIC_STATUS"] = semantic
    result["handoff"]["FORMAL_RUNTIME_STATUS"] = "NOT_REQUESTED"
    result["handoff"]["rendered_document"] += (
        "\nPRODUCT_SEMANTIC_STATUS: " + semantic + "\nFORMAL_RUNTIME_STATUS: NOT_REQUESTED\n")
    return result


class LightweightProductSession:
    """A stateless facade for Normal and Quick product work."""

    def __init__(self, candidate: Mapping[str, Any], *, project_ref: str,
                 workspace: Path | str | None = None, decision_file: Path | str | None = None):
        self.candidate = validate_candidate_artifact(candidate)
        self.project_ref = project_ref
        self.workspace = (Path(workspace).resolve() if workspace is not None else
                          Path(decision_file).resolve().parent if decision_file is not None else None)
        self.decision_file = (Path(decision_file).resolve() if decision_file is not None else
                              discover_decision_file(self.workspace) if self.workspace is not None else None)
        if self.decision_file is not None:
            _project_path(self.workspace, str(self.decision_file))
            _reject_formal_path(self.decision_file)

    def review(self, **kwargs):
        diagnostic = None
        try:
            decisions = read_lightweight_decisions(self.decision_file)
        except (OSError, ValueError, TypeError) as exc:
            decisions, diagnostic = [], str(exc)
        result = build_lightweight_review(self.candidate, decisions=decisions,
            project_ref=self.project_ref, workspace=self.workspace, **kwargs)
        result["decision_log_status"] = ("READ_ERROR" if diagnostic else
                                         "READ" if self.decision_file else "MISSING")
        result["decision_log_diagnostic"] = diagnostic
        if diagnostic:
            result["product_semantic_status"] = "UNRESOLVED"
            result["handoff"]["PRODUCT_SEMANTIC_STATUS"] = "UNRESOLVED"
            for row in result["gates"]["gates"]:
                row["state"] = "BLOCKED_BY_MISSING_PRODUCT_INPUT"
                row["diagnostics"].append("DECISION_LOG_UNREADABLE")
        return result

    def confirm(self, *, gate_id: str, decision: str, decision_scope: str,
                source_refs=(), next_action: str, decision_text: str = "",
                human_source=None, supersedes=()):
        record = {
            "record_type": LIGHTWEIGHT_DECISION_TYPE,
            "project_ref": self.project_ref,
            "gate_id": gate_id,
            "decision": decision,
            "decision_scope": decision_scope,
            "decision_text": decision_text,
            "source_refs": list(source_refs),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "next_action": next_action,
            "formal_equivalent": "NONE",
            "authority_class": LIGHTWEIGHT_DECISION_TYPE,
            "candidate_hash": self.candidate["candidate_hash"],
            "human_source": deepcopy(human_source),
            "source_bindings": [_source_binding(self.workspace, ref) for ref in source_refs],
            "supersedes": list(supersedes),
        }
        record["record_id"] = _record_id(record)
        return append_lightweight_decision(self.decision_file, record, candidate=self.candidate,
                                          project_ref=self.project_ref, workspace=self.workspace)


def start_lightweight_product(candidate: Mapping[str, Any], *, project_ref: str,
                              workspace: Path | str | None = None,
                              decision_file: Path | str | None = None) -> LightweightProductSession:
    return LightweightProductSession(candidate, project_ref=project_ref,
                                     workspace=workspace, decision_file=decision_file)
