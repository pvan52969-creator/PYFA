"""Live Codex CLI adapter for R3 provider-neutral structured synthesis."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping


_COLLECTION_IDS = {
    "applications": "application_id", "roles": "role_id", "business_objects": "business_object_id",
    "capabilities": "capability_id", "journeys": "journey_id", "workflows": "workflow_id",
    "pages": "page_id", "page_responsibilities": "page_responsibility_id", "navigation": "navigation_id",
    "actions": "action_id", "fields": "field_id", "solution_choices": "solution_choice_id",
}


def _addition_variant(collection: str) -> dict[str, Any]:
    id_field = _COLLECTION_IDS[collection]
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "collection": {"type": "string", "enum": [collection]},
            "entity": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    id_field: {"type": "string"},
                    "human_label": {"type": "string"},
                    "aliases": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
                    "source_refs": {"type": "array", "items": {"type": "string"}, "maxItems": 0},
                },
                "required": [id_field, "human_label", "aliases", "source_refs"],
            },
        },
        "required": ["collection", "entity"],
    }


def _result_schema(task_type: str) -> dict[str, Any]:
    collections = (
        ("applications", "roles", "business_objects", "capabilities", "journeys", "workflows", "pages",
         "page_responsibilities", "navigation")
        if task_type == "WHOLE_PRODUCT_SKELETON"
        else ("actions", "fields", "solution_choices")
    )
    empty_object = {"type": "object", "additionalProperties": False, "properties": {}, "required": []}
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "task_id": {"type": "string"},
            "task_type": {"type": "string"},
            "additions": {
                "type": "array", "minItems": len(collections), "maxItems": len(collections),
                "items": {"anyOf": [_addition_variant(value) for value in collections]},
            },
            "modifications": {"type": "array", "items": empty_object},
            "removals": {"type": "array", "items": empty_object},
            "rationale_summary": {"type": "string"},
            "synthesis_summary": {"type": "string"},
            "working_assumption_refs": {"type": "array", "items": {"type": "string"}},
            "requires_decision": {"type": "array", "items": empty_object},
            "repairable": {"type": "boolean"},
        },
        "required": [
            "task_id", "task_type", "additions", "modifications", "removals",
            "rationale_summary", "synthesis_summary", "working_assumption_refs",
            "requires_decision", "repairable",
        ],
    }


def _prompt(request: Mapping[str, Any]) -> str:
    task = request["task"]
    collections = (
        ("applications", "roles", "business_objects", "capabilities", "journeys", "workflows", "pages",
         "page_responsibilities", "navigation")
        if task["task_type"] == "WHOLE_PRODUCT_SKELETON"
        else ("actions", "fields", "solution_choices")
    )
    stage_contract = (
        "For WHOLE_PRODUCT_SKELETON, additions must include at least one entity in each of "
        "applications, roles, business_objects, capabilities, journeys, workflows, pages, "
        "page_responsibilities, and navigation. The only established capability identifier is "
        "CAP::CANARY_PRODUCT; do not claim any other capability is established."
        if task["task_type"] == "WHOLE_PRODUCT_SKELETON"
        else
        "For DIRECTION_SLICE_ELABORATION, elaborate the existing skeleton with at least one action, "
        "one field, and one solution_choice. Do not add capabilities."
    )
    return (
        "You are the live synthesis Host for a non-authoritative AIPE R3 shadow run. "
        "Return only the JSON object required by the output schema. Produce a fresh product proposal "
        "from the supplied governed request; do not write files, call tools, or commit a Candidate. "
        "Every addition must be {collection, entity}. Every entity must include its collection ID "
        "field, human_label, aliases as an array, and source_refs exactly as []. The harness binds "
        "governed source authority at Delta level; never invent entity source references. Use stable semantic IDs. "
        f"Return exactly one addition for each required collection and no duplicates: {', '.join(collections)}. "
        "Keep modifications and removals empty unless the supplied Candidate proves a target exists. "
        "Never expose chain-of-thought; rationale_summary must be a concise decision summary. "
        f"{stage_contract}\n\nGOVERNED_REQUEST:\n"
        + json.dumps(request, ensure_ascii=False, sort_keys=True)
    )


def _external_metadata(events: list[Mapping[str, Any]], returncode: int) -> dict[str, Any]:
    thread_id = next((event.get("thread_id") for event in events if event.get("type") == "thread.started"), None)
    completed = next((event for event in reversed(events) if event.get("type") == "turn.completed"), {})
    metadata: dict[str, Any] = {"cli_exit_code": returncode}
    if thread_id:
        metadata["run_id"] = thread_id
    if isinstance(completed.get("usage"), Mapping):
        metadata["usage"] = dict(completed["usage"])
    return metadata


def execute(request: Mapping[str, Any]) -> Mapping[str, Any]:
    """Execute one real Codex Host turn and return its unnormalized JSON response."""
    timeout = int(os.environ.get("AIPE_CODEX_HOST_TIMEOUT_SECONDS", "300"))
    with tempfile.TemporaryDirectory(prefix="aipe-r3-codex-host-") as directory:
        root = Path(directory)
        schema_path = root / "structured-result.schema.json"
        result_path = root / "raw-host-response.json"
        schema_path.write_text(json.dumps(_result_schema(str(request["task"]["task_type"])), ensure_ascii=False), encoding="utf-8")
        command = [
            "codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
            "--json", "--output-schema", str(schema_path), "--output-last-message", str(result_path), "-",
        ]
        model = os.environ.get("AIPE_CODEX_HOST_MODEL")
        if model:
            command[2:2] = ["--model", model]
        completed = subprocess.run(
            command, input=_prompt(request), text=True, capture_output=True, timeout=timeout, check=False,
            cwd=Path(__file__).resolve().parents[2],
        )
        events = []
        for line in completed.stdout.splitlines():
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, Mapping):
                events.append(value)
        if completed.returncode != 0 or not result_path.is_file():
            diagnostic = next((event.get("message") for event in reversed(events) if event.get("message")), None)
            stderr_tail = " ".join(completed.stderr.strip().splitlines()[-4:])[:1000]
            raise RuntimeError(
                f"CODEX_HOST_CALL_FAILED:{completed.returncode}:"
                f"{diagnostic or stderr_tail or 'NO_PROVIDER_DIAGNOSTIC'}"
            )
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(result, Mapping):
            raise RuntimeError("CODEX_HOST_RESPONSE_NOT_A_MAPPING")
        return {**dict(result), "__host_execution_metadata__": _external_metadata(events, completed.returncode)}
