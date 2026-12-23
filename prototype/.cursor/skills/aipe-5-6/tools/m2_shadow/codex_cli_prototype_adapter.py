"""One-call Codex workspace-generation adapter for the provider-neutral R6 Host."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Mapping


def _prompt(request: Mapping[str, Any], output_root: Path) -> str:
    return (
        "你是 AIPE R6 QUICK Goal-directed Prototype Agent，也是本次运行唯一的产品设计者。先理解整个 Product 的 Goal、Scope、Actors、结构、Journey、Workflow 与 Accepted Decisions，"
        "在内部形成 Whole-product Skeleton，再一次性完成页面细化、交互连接、跨页复核和 375/1440 响应式复核。不要按 Candidate Page/Action/Field 机械生成 UI。"
        "只可写当前工作目录。实际原型必须写入 prototype/，入口为 prototype/index.html，可使用原生 HTML/CSS/JS 和合成 fixture，中文优先，可在本地静态服务器运行。"
        "不得更改 Product Scope、Permission、Lifecycle、Actor Authority 或 Accepted Decisions；不得把 R4 Finding/R5 Attention 当成已接受真值；不得消费 R4.1。"
        "机器 ID/hash/trace 不得出现在产品 UI。原型必须包含主导航、核心旅程、主要动作、状态与返回路径，并在 375/1440 可用。"
        "原型是主要输出。另在根目录写唯一的薄语义侧车 prototype-semantic-map.yaml，顶层只含 surfaces。每个 material surface 必须只写 locator、label、semantic_refs，"
        "仅在确有必要时可加 interactions 或 review_refs；interactions 是可选的非权威自然语言设计备注，不需要 canonical ref。"
        "使用你在 Prototype 中实际实现的 URL/hash routes，并在 semantic map 中列出相同的实际 locator。semantic_refs 必须逐字使用请求 source_catalog 中的 canonical Product/Decision refs，禁止按中文标签猜测。"
        "review_refs 只能逐字使用 source_catalog 中明确标为 NON_AUTHORITATIVE_REVIEW_CONTEXT 的 refs，不能代替 Product semantics。"
        "不要写 schema_version、route_id、primary_journey_ref、journey coverage、fixtures、design_context_refs、reconciliation、artifact hash，"
        "也不要写 Manifest/Trace/Binding identity 或 Authority/Candidate lineage hash；这些均由 Runtime 检查实际 artifacts 后派生。"
        "不要写 AIPE Manifest、Trace、Binding 或 Host result；这些由 Runtime 生成。"
        "不要宣告 Product 已接受，不要修改 Candidate。不要输出 chain-of-thought。\n\n"
        f"OUTPUT_ROOT:{output_root}\nGOVERNED_R6_REQUEST:\n" + json.dumps(request, ensure_ascii=False, sort_keys=True)
    )


def execute(request: Mapping[str, Any], output_root: Path) -> Mapping[str, Any]:
    root = Path(output_root).resolve()
    timeout = int(os.environ.get("AIPE_CODEX_R6_PROTOTYPE_TIMEOUT_SECONDS", "900"))
    command = ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "workspace-write", "--json", "-"]
    model = os.environ.get("AIPE_CODEX_R6_PROTOTYPE_MODEL")
    if model:
        command[2:2] = ["--model", model]
    completed = subprocess.run(command, input=_prompt(request, root), text=True, capture_output=True, timeout=timeout, check=False, cwd=root)
    events = []
    for line in completed.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, Mapping):
            events.append(event)
    prototype_root = root / "prototype"
    sidecar_path = root / "prototype-semantic-map.yaml"
    if completed.returncode != 0 or not (prototype_root / "index.html").is_file() or not sidecar_path.is_file():
        diagnostic = next((event.get("message") for event in reversed(events) if event.get("message")), None)
        raise RuntimeError(f"CODEX_R6_PROTOTYPE_HOST_FAILED:{completed.returncode}:{diagnostic or 'ARTIFACT_OR_SIDECAR_MISSING'}")
    thread_id = next((event.get("thread_id") for event in events if event.get("type") == "thread.started"), None)
    completed_event = next((event for event in reversed(events) if event.get("type") == "turn.completed"), {})
    metadata: dict[str, Any] = {"cli_exit_code": completed.returncode}
    if thread_id:
        metadata["run_id"] = thread_id
    if isinstance(completed_event.get("usage"), Mapping):
        metadata["usage"] = dict(completed_event["usage"])
    required_files = sorted(path.relative_to(root).as_posix() for path in prototype_root.rglob("*") if path.is_file())
    return {
        "execution_succeeded": True,
        "artifact_root": "prototype",
        "required_artifact_files": required_files,
        "semantic_sidecar": "prototype-semantic-map.yaml",
        "__host_execution_metadata__": metadata,
    }
