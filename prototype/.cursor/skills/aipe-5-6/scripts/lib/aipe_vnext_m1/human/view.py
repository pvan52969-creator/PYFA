from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

from .navigation import HumanGateNavigationRegistry, human_node_label, human_stage_for_node
from .language_policy import HumanFacingLanguagePolicy


@dataclass(frozen=True)
class HumanViewMetrics:
    node_started: int
    node_completed: int
    auto_transitions: int
    auto_resumes: int
    human_requests: int
    human_responses: int
    external_requests: int
    routing_prompts: int
    auto_repairs: int
    machine_gate_runs: int

    @classmethod
    def from_events(cls, events: Iterable[Mapping[str, Any]]) -> "HumanViewMetrics":
        counts: Dict[str, int] = {}
        routing = 0
        for event in events:
            event_type = str(event.get("event_type", ""))
            counts[event_type] = counts.get(event_type, 0) + 1
            payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
            if event_type == "NEXT_NODE_ROUTING_PROMPT" or payload.get("prompt_role") == "NEXT_NODE_ROUTING_PROMPT":
                routing += 1
        return cls(
            counts.get("NODE_STARTED", 0), counts.get("NODE_COMPLETED", 0),
            counts.get("AUTO_TRANSITION_COMPLETED", 0), counts.get("AUTO_RESUMED", 0),
            sum(counts.get(item, 0) for item in ("HUMAN_INFORMATION_REQUESTED", "HUMAN_DECISION_REQUESTED", "HUMAN_ACCEPTANCE_REQUESTED")),
            sum(counts.get(item, 0) for item in ("HUMAN_INFORMATION_RECEIVED", "HUMAN_DECISION_RECEIVED", "HUMAN_ACCEPTANCE_RECEIVED")),
            counts.get("EXTERNAL_ACTION_REQUESTED", 0), routing,
            counts.get("AUTO_REPAIR_STARTED", 0), counts.get("MACHINE_GATE_STARTED", 0),
        )


class HumanViewProjector:
    """Produces a stable human projection; machine detail remains evidence-only."""

    @staticmethod
    def next_human_gate(graph: Mapping[str, Any], current_node: str) -> Optional[str]:
        nodes = {item["node_id"]: item for item in graph.get("nodes", [])}
        adjacency: Dict[str, list[str]] = {}
        for edge in graph.get("edges", []):
            adjacency.setdefault(edge.get("from"), []).append(edge.get("to"))
        queue = deque([current_node])
        seen = set()
        while queue:
            node_id = queue.popleft()
            if node_id in seen:
                continue
            seen.add(node_id)
            node = nodes.get(node_id, {})
            gate = node.get("human_gate_policy_ref")
            if gate:
                return gate
            queue.extend(sorted(item for item in adjacency.get(node_id, []) if item))
        return None

    def project(self, *, project: str, profile: str, phase: str, snapshot: Mapping[str, Any],
                graph: Mapping[str, Any], events: Iterable[Mapping[str, Any]] = (),
                human_action: Optional[Mapping[str, Any]] = None,
                blocker: Optional[Mapping[str, Any]] = None, expanded: bool = False,
                completed_gate_ids: Iterable[str] = (),
                detail_refs: Iterable[str] = (),
                decision_summary: Optional[Mapping[str, Any]] = None,
                normal_gate_navigation: bool = False) -> Dict[str, Any]:
        current = str(snapshot.get("current_node", "UNKNOWN"))
        events = tuple(events)
        nodes = {item["node_id"]: item for item in graph.get("nodes", [])}
        completed = {event.get("node_id") for event in events if event.get("event_type") == "NODE_COMPLETED"}
        progress = {"completed": len(completed), "total": len(nodes)} if nodes and events else None
        node = nodes.get(current, {})
        current_task = human_node_label(
            current, node.get("node_name", node.get("name", current))
        )
        node_gate = node.get("human_gate_policy_ref")
        active_gate = node_gate or self.next_human_gate(graph, current)
        navigation = None
        if normal_gate_navigation and active_gate in HumanGateNavigationRegistry.gate_ids():
            navigation = HumanGateNavigationRegistry.metadata(
                str(active_gate), completed_gate_ids=completed_gate_ids
            )
            current_task = navigation["current"]["label"]
            phase = navigation["stage"]["zh-CN"] if node_gate else human_stage_for_node(current)
            progress = {"completed": len(navigation["completed"]), "total": navigation["progress"]["total"]}
        view: Dict[str, Any] = {
            "schema_version": "AIPE_HUMAN_VIEW_V1", "project": project, "profile": profile,
            "phase": phase, "progress": progress, "current_task": current_task,
            "status": snapshot.get("status", "UNKNOWN"), "human_action": dict(human_action or {}),
            "next_human_gate": self.next_human_gate(graph, current), "blocker": dict(blocker or {}),
        }
        if navigation is not None:
            view["gate_navigation"] = navigation
        if detail_refs:
            view["detail_refs"] = list(detail_refs)
        if decision_summary:
            view["decision_summary"] = dict(decision_summary)
        if expanded:
            view["machine_evidence"] = {"event_count": len(tuple(events)),
                                         "snapshot_ref": snapshot.get("snapshot_ref")}
        return view

    @staticmethod
    def hg_q2_design_baseline_summary(readiness: Mapping[str, bool], *, reopening: bool = False) -> Dict[str, Any]:
        applications = readiness.get("applications", ())
        if not isinstance(applications, (list, tuple)):
            applications = ()
        items = []
        for application in applications:
            if not isinstance(application, Mapping):
                continue
            name = str(application.get("human_name") or application.get("display_name") or application.get("name") or "未命名应用")
            checks = application.get("readiness", {}) if isinstance(application.get("readiness"), Mapping) else {}
            for key, label in (("representative_design", "视觉与交互模式"), ("navigation", "导航结构"), ("route", "页面与路由"), ("shell", "应用壳层")):
                items.append({"application_ref": application.get("application_ref"), "label": f"{name} · {label}", "status": "纳入本次设计基线" if checks.get(key) else "未纳入本次设计基线"})
        common = readiness.get("common", {}) if isinstance(readiness.get("common"), Mapping) else readiness
        for key, label in (("prototype_presentation_policy", "原型展示规则"), ("breadcrumb_policy", "面包屑规则"), ("annotation_boundary", "原型说明边界"), ("responsive_policy", "响应式策略")):
            items.append({"label": label, "status": "纳入本次设计基线" if common.get(key) else "未纳入本次设计基线"})
        result = {"title": "第 2/5 个关键确认 · 设计方向确认", "items": items,
                  "accept_allowed": bool(items) and all(item["status"] == "纳入本次设计基线" for item in items),
                  "machine_evidence_default": "COLLAPSED"}
        if reopening:
            result.update({"why_reopen": "此前设计基线未完整绑定适用应用的导航、路由或应用壳层。",
                           "product_change": "产品功能没有变化。"})
        return result

    @staticmethod
    def release_candidate_progress(current_activity: str) -> Dict[str, Any]:
        activities = ("开发与自动验证", "功能 Review", "可选增强安全检查", "最终回归")
        if current_activity not in activities:
            raise ValueError("UNKNOWN_RELEASE_CANDIDATE_ACTIVITY")
        return {
            "formal_progress": {"completed": 4, "total": 5,
                                "last_completed": "工程方案与构建授权",
                                "next": "最终构建与交付验收"},
            "intermediate_stage": {"current": current_activity, "activities": list(activities)},
            "is_formal_human_gate": False,
        }

    @staticmethod
    def hg_d2_disclosure(*, enhanced_security_decision: str,
                         provider: Optional[str] = None, finding_count: int = 0,
                         unresolved_blockers: Iterable[str] = (),
                         remediation_result: Optional[str] = None) -> Dict[str, Any]:
        if enhanced_security_decision not in {"EXECUTED", "SKIPPED_BY_HUMAN"}:
            raise ValueError("HG_D2_SECURITY_DECISION_UNRESOLVED")
        security: Dict[str, Any] = {"status": enhanced_security_decision}
        if enhanced_security_decision == "EXECUTED":
            security.update(provider=provider, finding_count=finding_count,
                            unresolved_blockers=list(unresolved_blockers),
                            remediation_result=remediation_result)
        return {"功能 Review": "PASS", "基础安全验证": "PASS", "增强安全检查": security}


class HumanViewRenderer:
    @staticmethod
    def structured(view: Mapping[str, Any]) -> Dict[str, Any]:
        return dict(view)

    @staticmethod
    def text(view: Mapping[str, Any]) -> str:
        progress = view.get("progress")
        progress_text = "未知" if progress is None else f"{progress['completed']}/{progress['total']}"
        blocker = view.get("blocker") or {}
        action = view.get("human_action") or {}
        navigation = view.get("gate_navigation") or {}
        if navigation:
            nav_progress = navigation["progress"]
            completed = " → ".join(item["label"] for item in navigation.get("completed", ())) or "无"
            remaining = " → ".join(item["label"] for item in navigation.get("remaining", ())) or "无"
            lines = [
                f"第 {nav_progress['step']}/{nav_progress['total']} 个关键确认 · {navigation['current']['label']}",
                f"当前阶段：{navigation['stage']['zh-CN']}",
                f"当前确认：{navigation['current']['label']}",
                f"内部节点：{navigation['gate_id']}",
                f"已完成：{completed}",
                f"后续：{remaining}",
                f"决定说明：{navigation['decision']['explanation']}",
            ]
        else:
            lines = [
                f"项目：{view.get('project')}", f"模式：{view.get('profile')}", f"阶段：{view.get('phase')}",
                f"进度：{progress_text}", f"当前任务：{view.get('current_task')}", f"状态：{view.get('status')}",
                f"下一人工 Gate：{view.get('next_human_gate') or '无'}",
            ]
        summary = view.get("decision_summary") or {}
        if summary:
            lines.append(f"决策摘要：{summary.get('summary', '详见人类可读投影')}")
            if summary.get("prd_development_readiness"):
                lines.append(f"产品需求准备度：{summary['prd_development_readiness']}")
        if action:
            lines.append(f"需要你决定：{action.get('required_action', action.get('card_type', '是'))}")
        else:
            lines.append("无需人工操作")
        if blocker:
            projected = HumanFacingLanguagePolicy().blocker(blocker)
            lines.append(f"阻塞：{projected['what_happened']}")
            lines.append(f"机器参考：{projected['machine_metadata']['code']}")
        return "\n".join(lines)
