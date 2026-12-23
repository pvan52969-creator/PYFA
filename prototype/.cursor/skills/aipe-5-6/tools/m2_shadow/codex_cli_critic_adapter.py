"""Live Codex CLI adapter for provider-neutral R4 holistic product critique."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping


_CATEGORIES = [
    "ROLE_TASK", "PAGE_PURPOSE", "ACTION_ACTOR_USEFULNESS", "FIELD_PURPOSE",
    "WORKFLOW_EXCEPTION", "CROSS_PAGE_COHERENCE", "PRODUCT_GOAL", "PRODUCT_SIMPLICITY",
]


def _result_schema(request: Mapping[str, Any]) -> dict[str, Any]:
    catalog = request["context"]["evidence_catalog"]
    all_refs = sorted(catalog)
    scope_refs = sorted(ref for ref, item in catalog.items() if str(item.get("ref_type", "")).startswith("CANDIDATE_"))
    finding = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "finding_id": {"type": "string"},
            "category": {"type": "string", "enum": _CATEGORIES},
            "severity": {"type": "string", "enum": ["CRITICAL", "MAJOR", "MODERATE", "MINOR"]},
            "scope_refs": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": scope_refs}},
            "problem_statement": {"type": "string"},
            "evidence_refs": {"type": "array", "minItems": 2, "items": {"type": "string", "enum": all_refs}},
            "goal_impact": {"type": "string"},
            "user_impact": {"type": "string"},
            "reasoning_summary": {"type": "string"},
            "recommendation": {"type": "string"},
            "confidence": {"type": "string", "enum": ["HIGH", "MEDIUM", "LOW"]},
        },
        "required": ["finding_id", "category", "severity", "scope_refs", "problem_statement", "evidence_refs", "goal_impact", "user_impact", "reasoning_summary", "recommendation", "confidence"],
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "overall_review_summary": {"type": "string"},
            "findings": {"type": "array", "maxItems": 8, "items": finding},
        },
        "required": ["overall_review_summary", "findings"],
    }


def _prompt(request: Mapping[str, Any]) -> str:
    return (
        "你是 AIPE R4 的整体产品 Critic。请先理解完整 Product Goal、actors、product structure、journeys、pages/responsibilities、workflows，"
        "再从 ROLE×TASK、PAGE×PURPOSE、ACTION×ACTOR USEFULNESS、FIELD×PURPOSE、WORKFLOW×EXCEPTION、CROSS-PAGE、PRODUCT×GOAL、PRODUCT×SIMPLICITY 八个维度审视。"
        "只输出对产品组合质量有意义、已聚合且可行动的 OPEN review findings，不要逐字段机械挑错，不要评论颜色/代码，不要创造业务规则。"
        "Finding 不是 Product Authority、Accepted Decision、Guardrail Verdict 或 Commit authorization；recommendation 只是方向。"
        "不要使用 Expected Page/Action Set、placement expectation、available-field union、Applicable-as-Must-Display 或固定页面模板作为质量真相。"
        "Severity 是产品影响 CRITICAL/MAJOR/MODERATE/MINOR，confidence 是 HIGH/MEDIUM/LOW；不要输出数值评分。"
        "每条 Finding 的 evidence_refs 必须至少包含一个 GOAL/PRODUCT_INTENT ref 和一个 CANDIDATE_* ref，且只能使用 evidence_catalog 中的精确 ref。"
        "返回 output schema 要求的 JSON，不展示 chain-of-thought，reasoning_summary 只写简洁可审计摘要。\n\n"
        "GOVERNED_CRITIC_REQUEST:\n" + json.dumps(request, ensure_ascii=False, sort_keys=True)
    )


def _external_metadata(events: list[Mapping[str, Any]], returncode: int) -> dict[str, Any]:
    thread_id = next((event.get("thread_id") for event in events if event.get("type") == "thread.started"), None)
    completed = next((event for event in reversed(events) if event.get("type") == "turn.completed"), {})
    result: dict[str, Any] = {"cli_exit_code": returncode}
    if thread_id:
        result["run_id"] = thread_id
    if isinstance(completed.get("usage"), Mapping):
        result["usage"] = dict(completed["usage"])
    return result


def execute(request: Mapping[str, Any]) -> Mapping[str, Any]:
    timeout = int(os.environ.get("AIPE_CODEX_CRITIC_TIMEOUT_SECONDS", "300"))
    with tempfile.TemporaryDirectory(prefix="aipe-r4-codex-critic-") as directory:
        root = Path(directory)
        schema_path = root / "critic-result.schema.json"
        result_path = root / "critic-response.json"
        schema_path.write_text(json.dumps(_result_schema(request), ensure_ascii=False), encoding="utf-8")
        command = [
            "codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
            "--json", "--output-schema", str(schema_path), "--output-last-message", str(result_path), "-",
        ]
        model = os.environ.get("AIPE_CODEX_CRITIC_MODEL")
        if model:
            command[2:2] = ["--model", model]
        completed = subprocess.run(
            command, input=_prompt(request), text=True, capture_output=True,
            timeout=timeout, check=False, cwd=Path(__file__).resolve().parents[2],
        )
        events = []
        for line in completed.stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, Mapping):
                events.append(event)
        if completed.returncode != 0 or not result_path.is_file():
            diagnostic = next((event.get("message") for event in reversed(events) if event.get("message")), None)
            stderr_tail = " ".join(completed.stderr.strip().splitlines()[-4:])[:1000]
            raise RuntimeError(f"CODEX_CRITIC_HOST_FAILED:{completed.returncode}:{diagnostic or stderr_tail or 'NO_PROVIDER_DIAGNOSTIC'}")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(result, Mapping):
            raise RuntimeError("CODEX_CRITIC_RESPONSE_NOT_MAPPING")
        return {**dict(result), "__host_execution_metadata__": _external_metadata(events, completed.returncode)}
