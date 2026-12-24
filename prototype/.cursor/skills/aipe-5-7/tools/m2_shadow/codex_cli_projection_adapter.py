"""Live Codex CLI adapter for provider-neutral R5 projection."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping

from aipe_vnext_m2.projection import build_host_result_schema, preflight_host_schema


def _prompt(request: Mapping[str, Any]) -> str:
    return (
        "你是 AIPE R5 QUICK Human Review Projection Agent。基于唯一给定的 Accepted Goal、Accepted Decisions、Accepted R3 Candidate、"
        "Accepted R4 current Finding Set 与必要 Authority，生成中文优先、产品方向导向的审阅投影。Human 是决策者，不是 Finding 路由器。"
        "先综合产品目标、角色任务、整体结构、核心旅程、设计方向、已接受决策、重要假设和 R4 关键问题，再选出最少且有意义的 Human Attention Items。"
        "CRITICAL/MAJOR findings 必须全部在正文被表达，允许把同根问题分组，但 source_refs 必须保留所有原 Finding。"
        "不要逐字段/逐动作倾倒事实，不要把 schema/hash/ref/trace 修复发送给 Human。不要创造角色、规则、工作流、权限、范围、页面目的或 accepted decision。"
        "SUPPORTED_FACT 只选择 projection_support_index 中的 support_atom_refs，并保持 text 为空；Runtime 将从 canonical values 生成事实正文。"
        "source_refs 必须与 atoms 的 source_ref 精确闭合。解释使用 INFERRED_FOR_REVIEW，推荐使用 AGENT_RECOMMENDATION；两者必须明确非权威。"
        "Attention Item 的事实前提必须用 premise_atom_refs 闭合，why_human_should_care 与推荐仍是非权威 Agent 叙事。"
        "Attention Item 非权威、不得改变 Candidate/Authority、不得创建 Accepted Decision。返回 schema 要求的 JSON，不展示 chain-of-thought。\n\n"
        "GOVERNED_R5_REQUEST:\n" + json.dumps(request, ensure_ascii=False, sort_keys=True)
    )


def execute(request: Mapping[str, Any]) -> Mapping[str, Any]:
    refs = sorted(request["context"]["source_catalog"])
    atom_refs = sorted(request["context"]["projection_support_index"]["atoms"])
    schema = build_host_result_schema(refs, atom_refs)
    preflight = preflight_host_schema(schema)
    if preflight["schema_hash"] != request.get("host_schema_hash"):
        raise RuntimeError("R5_HOST_SCHEMA_HASH_MISMATCH")
    timeout = int(os.environ.get("AIPE_CODEX_R5_PROJECTION_TIMEOUT_SECONDS", "300"))
    with tempfile.TemporaryDirectory(prefix="aipe-r5-codex-projection-") as directory:
        root = Path(directory); schema_path = root / "projection-result.schema.json"; result_path = root / "projection-response.json"
        schema_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
        command = ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only", "--json", "--output-schema", str(schema_path), "--output-last-message", str(result_path), "-"]
        model = os.environ.get("AIPE_CODEX_R5_PROJECTION_MODEL")
        if model:
            command[2:2] = ["--model", model]
        completed = subprocess.run(command, input=_prompt(request), text=True, capture_output=True, timeout=timeout, check=False, cwd=Path(__file__).resolve().parents[2])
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
            raise RuntimeError(f"CODEX_R5_PROJECTION_HOST_FAILED:{completed.returncode}:{diagnostic or stderr_tail or 'NO_PROVIDER_DIAGNOSTIC'}")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(result, Mapping):
            raise RuntimeError("CODEX_R5_PROJECTION_RESPONSE_NOT_MAPPING")
        thread_id = next((event.get("thread_id") for event in events if event.get("type") == "thread.started"), None)
        completed_event = next((event for event in reversed(events) if event.get("type") == "turn.completed"), {})
        metadata: dict[str, Any] = {"cli_exit_code": completed.returncode}
        if thread_id:
            metadata["run_id"] = thread_id
        if isinstance(completed_event.get("usage"), Mapping):
            metadata["usage"] = dict(completed_event["usage"])
        return {**dict(result), "__host_execution_metadata__": metadata}
