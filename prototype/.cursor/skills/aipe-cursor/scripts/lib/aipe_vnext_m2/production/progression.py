"""Session-scoped working information and entry policy; no Product authority."""
from __future__ import annotations

from pathlib import Path
from copy import deepcopy
from dataclasses import dataclass
import json
from datetime import datetime, timezone
from uuid import uuid4
import re
from typing import Any, Mapping

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected, _save
from aipe_vnext_m2.product.errors import CandidateError


_CONTROL_ISSUER = object()
_CONTROL_FIELDS = {"progression_control", "post_review_control", "control_events", "handoff_self_review_required", "handoff_self_review"}


def initial_mode(runtime: Any) -> str:
    value = runtime.repository.read(runtime.candidate_id)["metadata"].get("convergence_mode", "QUICK")
    if value not in {"QUICK", "NORMAL"}:
        raise HumanDecisionRejected("PROGRESSION_MODE_INVALID")
    return value


def mode(runtime: Any) -> str:
    state = WorkingContext(runtime).load()
    if getattr(runtime, "_takeover_pending", False):
        return "NORMAL"
    control = state["progression_control"] if "progression_control" in state else derive_control(runtime, state)[0]
    return "QUICK" if control == "AGENT" else "NORMAL"


@dataclass(frozen=True)
class _ControlClause:
    text: str
    role: str
    scope: str = "CURRENT_TURN"
    temporal: str = "NOW"
    speaker: str = "CURRENT_HUMAN"
    polarity: str = "AFFIRMATIVE"


# Scope introducers govern the following clauses too. Ambiguous boundaries are
# deliberately not reset by punctuation, a newline, or a later positive clause.
_CONTROL_CONTEXTS = (
    ("QUESTION", r"[?？]|能不能|是否|吗|会发生什么|怎么处理|什么影响"),
    ("QUOTE", r"[“”‘’\"'`]|引用|原话|摘录|转述"),
    ("EXAMPLE", r"例如|比如|示例|练习|用例"),
    ("POLICY", r"文档|规定|策略|规则|流程说明"),
    ("THIRD_PARTY", r"说(?!明)|留言|表示|声称|写道"),
    ("PAST", r"刚才|之前|昨天|上周|曾经|已经|授权过|操作记录"),
    ("CONDITIONAL", r"如果|假如|除非|如需|如进行|若|等.*(?:满足|确认|通过|通知)|待.*(?:确认|批准|通过)|条件满足"),
    ("FUTURE", r"以后|将来|明天|稍后|过会|可能|也许|等会|下一轮|之后.*(?:授权|执行|切|说)"),
    ("DISCUSSION", r"建议|讨论|解释|了解|含义|什么意思|分析.*(?:指令|授权)|只是说明"),
    ("OTHER_SCOPE", r"其他场景|另一个场景|其他会话"),
)
_CONTROL_WITHHOLD = re.compile(
    r"不是让|不授权|未授权|不是切换授权|暂缓|暂不|不生效|撤回|撤销|取消|禁止执行|"
    r"(?:不要|别|不想|不)(?:再|立即|现在|先)?(?:执行|使用|让|切|接管|启用|交给)|"
    r"(?:保持|维持)(?:原状|现状|HUMAN|NORMAL)|"
    r"\b(?:withhold|cancel|do\s+not|don't)\b", re.I,
)
_CONTROL_DECLARATION = re.compile(
    r"AUTHORIZATION\s*[:：]\s*ACCEPT_MODE_SWITCH\s+"
    r"FROM\s*[:：]\s*HUMAN\s+TO\s*[:：]\s*AGENT\s+MODE\s*[:：]\s*QUICK\b", re.I,
)


def _control_clauses(raw: str) -> list[_ControlClause]:
    normalized = raw.replace("\\_", "_")
    # Keep structured fields atomic without extracting their destination yet.
    normalized = re.sub(r"后续如进行\s*AGENT\s*→\s*HUMAN\s*takeover，\s*仍需独立\s*Human\s*turn", "SEPARATE_TURN_REQUIREMENT", normalized, flags=re.I)
    clauses = []
    inherited = None
    pieces = re.split("(" + _CONTROL_DECLARATION.pattern + ")", normalized, flags=re.I)
    parts = [part for i, piece in enumerate(pieces)
             for part in ([piece] if i % 2 else re.split(r"[，,。；;！!\n]", piece))]
    for part in parts:
        text = re.sub(r"\s+", "", part)
        if not text:
            continue
        text = re.sub(r"^\d+\.", "", text)
        # This is a requirement for a separate future Human turn, never a
        # current takeover. Full matching prevents a trailing veto being lost.
        if text == "SEPARATE_TURN_REQUIREMENT":
            clauses.append(_ControlClause(text, "SEPARATE_TURN_REQUIREMENT"))
            continue
        context = next((kind for kind, pattern in _CONTROL_CONTEXTS
                        if re.search(pattern, text, re.I)), None)
        if context:
            inherited = context
        if inherited:
            clauses.append(_ControlClause(text, "NON_EXECUTABLE", inherited,
                "PAST" if inherited == "PAST" else "CONDITIONAL_FUTURE" if inherited == "CONDITIONAL"
                else "FUTURE" if inherited == "FUTURE" else "UNRESOLVED",
                "OTHER" if inherited in {"THIRD_PARTY", "QUOTE"} else "UNRESOLVED"))
        elif _CONTROL_WITHHOLD.search(text):
            clauses.append(_ControlClause(text, "WITHHOLD", polarity="NEGATIVE"))
        else:
            boundary = bool(re.match(r"(?:(?:这轮|本轮|当前|这个)?(?:审核|评审)(?:结束)?后|下一阶段|下个阶段)", text))
            clauses.append(_ControlClause(text, "CURRENT_DECLARATION" if _CONTROL_DECLARATION.fullmatch(part) else "CURRENT_CONTENT",
                temporal="AUTHORIZED_POST_REVIEW_BOUNDARY" if boundary else "NOW"))
    return clauses


_CONTROL_SCOPE = r"(?:(?:本轮|这轮|当前场景|本场景|当前|现在|立即|正式|从现在开始|请|我|明确|确认|决定|授权|你|将|把|仅针对当前Scenario[A-Za-z0-9_-]*|Scenario[A-Za-z0-9_-]+))*"
_CONTROL_OBJECT = r"(?:progression_?control[:：]?|推进控制)?"
_AGENT_DIRECTIVE = re.compile(
    _CONTROL_SCOPE + r"(?:切换)?" + _CONTROL_OBJECT +
    r"(?:从HUMAN(?:切换|切|交)(?:为|到|给)?|HUMAN(?:→|->))?"
    r"(?:进入|使用|启用|交给|切换到|切到|切换为|切换|切)?(?:QUICK|AGENT)"
    r"(?:（QUICK）|\(QUICK\))?(?:从现在开始生效)?", re.I,
)
_AGENT_HANDOFF = re.compile(
    _CONTROL_SCOPE + r"(?:由你)?接手(?:本场景|本轮|当前场景)?Q1[-–]Q3(?:的)?(?:推进控制|推进)", re.I,
)


def _current_control_target(text: str) -> str | None:
    """Called only after the complete turn is executable; no scope decisions here."""
    text = re.sub(r"^(?:但是|不过|但|并且|并|然后|请)", "", text)
    text = re.sub(r"^仅针对当前Scenario[A-Za-z0-9_-]*", "", text, flags=re.I)
    text = re.sub(r"^(?:(?:这轮|本轮|当前|这个)?(?:审核|评审)(?:结束)?后|下一阶段|下个阶段)", "", text)
    if (_AGENT_DIRECTIVE.fullmatch(text) and re.search(r"授权|确认|决定|切|进入|使用|启用|交给", text)) or _AGENT_HANDOFF.fullmatch(text):
        return "AGENT"
    if re.fullmatch(r"(?:我(?:现在)?接管(?:后续)?(?:progression_?control|推进控制)?|从AGENT切回HUMAN|后续由我控制|切回HUMAN/NORMAL)", text, re.I):
        return "HUMAN"
    if re.fullmatch(r"接下来切换到?QUICK", text, re.I):
        return "AGENT"
    if re.fullmatch(r"(?:(?:后面|这里|当前|先|后续))*(?:切(?:换|回)?(?:到)?NORMAL|暂停自动推进|停(?:止)?自动推进|不要自动推进|我来(?:继续|主导)?|由我主导|这里我来继续)", text, re.I):
        return "HUMAN"
    if re.fullmatch(r"(?:(?:后面|剩下|后续)(?:的(?:业务需求|产品需求|界面需求)(?:梳理)?)?)?(?:切(?:换|回)?(?:到)?QUICK|你(?:自己)?(?:继续推进|继续|推进|完成)|你来完成|你接管后续梳理|你接着做|关键节点再找我)", text, re.I):
        return "AGENT"
    return None


def _resolve_control_turn(raw: str) -> tuple[str, bool]:
    clauses = _control_clauses(raw)
    if any(c.role in {"NON_EXECUTABLE", "WITHHOLD"} for c in clauses):
        return "NO_CONTROL_ACTION", True
    targets, remainder = set(), False
    for clause in clauses:
        target = "AGENT" if clause.role == "CURRENT_DECLARATION" else _current_control_target(clause.text) if clause.role == "CURRENT_CONTENT" else None
        if target:
            targets.add(target)
        elif clause.text != "关键节点找我" or not targets:
            remainder = True
    if len(targets) != 1:
        return "NO_CONTROL_ACTION", remainder
    return "SWITCH_TO_" + targets.pop(), remainder



# Bounded normal-language slots. These classify intent, never authority.
_PROGRESSION_SCOPE = r"(?:后面|后续|接下来|下面)(?:的步骤|的需求流程|这些步骤)?"
_AGENT_CONTINUATION = r"(?:由)?你(?:直接|自己|来)?(?:(?:继续|接着)(?:推进|往下做|往下走)?|推进|往下做|往下走|负责)"
_TRANSFER_PROGRESSION_TO_AGENT = re.compile(
    r"(?:" + _PROGRESSION_SCOPE + r"(?:" + _AGENT_CONTINUATION + r"|交给你)|"
    r"切(?:成|到|换到)?(?:QUICK|AGENT)(?:吧)?(?:[，,]" + _PROGRESSION_SCOPE +
    r"(?:(?:的Q1-Q3)?你(?:来)?负责|交给你))?)", re.I,
)

def control_intent(raw: str) -> tuple[str | None, bool]:
    """Resolve the full turn before returning a target. Bool is only remainder.

    Context/temporal scope and withhold veto the turn before target extraction.
    Opposing current directives fail closed, regardless of clause ordering.
    Typed events remain solely the responsibility of apply_control.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None, False
    # Normal-path detection proposes a request; it never grants Agent authority.
    compact = re.sub(r"\s+", "", raw).rstrip("。.!！吧")
    if not re.search(r"[?？]|是不是|可能|如果|不要|不确认|先不|暂时", compact):
        if re.fullmatch(r"(?:后面|后续|接下来)?(?:你自己推进|你来负责(?:后续)?Q1-Q3|Q1-Q3你来负责|我把后续推进交给你)", compact, re.I):
            return "AGENT", False
        if re.fullmatch(r"(?:后续推进交给你|后面你来推进|后续Q1-Q3由你推进|我把接下来的推进交给你|接下来请你负责推进Q1-Q3|切成QUICK吧[，,]后面的Q1-Q3你负责|接下来由你推进|后续请你推进)", compact, re.I):
            return "AGENT", False
        if _TRANSFER_PROGRESSION_TO_AGENT.fullmatch(compact):
            return "AGENT", False
        if re.fullmatch(r"(?:我来接管|后面(?:我自己|由我)(?:决定|来)|把(?:progressioncontrol|控制权)(?:交还给我|还给我))", compact, re.I):
            return "HUMAN", False
        if re.fullmatch(r"(?:我(?:现在)?正式批准切换到QUICK|(?:从这一刻起[，,])?我将当前推进控制委托给AGENT(?:[，,]立即生效)?)", compact, re.I):
            return "AGENT", False
    directive, remainder = _resolve_control_turn(raw)
    return {"SWITCH_TO_AGENT": "AGENT", "SWITCH_TO_HUMAN": "HUMAN"}.get(directive), remainder


def deferred_control(raw: str) -> bool:
    clauses = [clause for clause in re.split(r"[，,。；;！!\n]", raw) if control_intent(clause)[0]]
    return bool(clauses and re.search(r"(?:审核|评审)(?:结束)?后|下一阶段|下个阶段", clauses[-1]))


_CONFIRM = re.compile(
    r"(?:确认|确认切换|确认进入QUICK|是[，,]现在切|是的[，,]现在切到QUICK|"
    r"可以[，,]切换吧|可以[，,]现在切|是[，,]切到QUICK|确认[，,]由你继续|"
    r"可以切了|现在可以切换了|确认吧|确认[，,]你继续|"
    r"(?:(?:好|可以|没问题)[，,])?(?:确认|(?:就这么|就按(?:这个|这次))?切(?:换)?(?:吧|了)?|你继续)|好|可以|没问题)", re.I,
)
# Three terminal response families share the existing DECLINE lifecycle action.
_SWITCH_OBJECT = r"(?:这个|这次|当前(?:的)?)?切换"
_CANCEL_VERB = r"(?:取消|撤销)"
_CANCEL_SWITCH = (
    r"(?:" + _CANCEL_VERB + r"(?:" + _SWITCH_OBJECT + r")?|"
    r"(?:把)?" + _SWITCH_OBJECT + _CANCEL_VERB + r"(?:掉)?)(?:吧|了)?"
)
_KEEP_CURRENT_CONTROL = (
    r"(?:(?:先|暂时|还是)?(?:保持(?:NORMAL|现在这样)|(?:不|别|不要)切(?:换)?(?:了)?)|"
    r"先这样|还是我自己来)(?:吧)?"
)
_REJECT_SWITCH = r"(?:(?:不用|不需要)切(?:换)?(?:了)?|不用了|算了|不确认)(?:吧)?"
_DECLINE = re.compile(
    r"(?:" + _CANCEL_SWITCH + r"|" + _KEEP_CURRENT_CONTROL + r"|" + _REJECT_SWITCH +
    r"|等会再说(?:吧)?)", re.I,
)


def control_response(raw):
    text = re.sub(r"\s+", "", raw).rstrip("。.!！")
    if _CONFIRM.fullmatch(text):
        return "CONFIRM"
    if _DECLINE.fullmatch(text):
        return "DECLINE"
    if re.fullmatch(r"(?:我先考虑一下|稍后再处理|等会再决定|我再想想)", text):
        return "DEFER"
    if re.search(r"[?？]|是不是|可能|如果|什么意思|有什么区别|解释一下|为什么", text):
        return "QUESTION"
    return None


def control_interaction(runtime):
    result = deepcopy(getattr(runtime, "_control_interaction", {}))
    pending = getattr(runtime, "_pending_control_request", None)
    if not result and pending and pending["status"] == "AWAITING_CONFIRMATION":
        return {"status": "PENDING_CONFIRMATION", "pending_control_request": deepcopy(pending),
                "message": "是否确认切换到 QUICK，由 AGENT 推进 Q1-Q3？这不会接受 Gate 或改变产品决定、成熟度；Q4 仍由 Human 主导。"}
    return result


def _confirmation_target(runtime, observed, state, turns, formal):
    """Only a separate reply to the live presentation may authorize Agent control."""
    context = runtime._codex_decision_adapter.port.active_context() if formal else state["boundary"]
    binding = {"product_session_id": state["product_session_id"],
               "candidate_ref": _candidate_ref(runtime.repository.read(runtime.candidate_id)),
               "observation_context": deepcopy(context), "from_control": "HUMAN", "to_control": "AGENT"}
    pending = getattr(runtime, "_pending_control_request", None)
    if pending and (pending.get("status") != "AWAITING_CONFIRMATION" or any(pending[k] != v for k, v in binding.items())
                    or (state.get("post_review_control") or state.get("progression_control")) != pending["from_control"]):
        pending["status"] = "SUPERSEDED"
        runtime._pending_control_request = None
        pending = None
    response = control_response(observed["raw_human_input"])
    explicit_id = getattr(runtime, "_control_response_request_id", None)
    if explicit_id is not None and (not pending or pending["request_id"] != explicit_id):
        runtime._control_interaction = {"status": "NO_CONTROL_ACTION", "reason": "STALE_OR_WRONG_CONTROL_REQUEST"}
        return None, None
    if response == "CONFIRM":
        if (not pending or pending["status"] != "AWAITING_CONFIRMATION"
                or observed["ordering_identity"] <= pending["presentation_watermark"]
                or observed["created_at"] <= pending["created_at"]):
            runtime._control_interaction = {"status": "NO_CONTROL_ACTION"}
            return None, None
        pending["status"] = "CONFIRMED"
        runtime._pending_control_request = None
        runtime._control_interaction = {"status": "CONTROL_CONFIRMED", "request_id": pending["request_id"]}
        return "AGENT", deepcopy(pending)
    if response == "DECLINE":
        if pending:
            pending["status"] = "DECLINED"
        runtime._pending_control_request = None
        runtime._control_interaction = {"status": "CONTROL_DECLINED"}
        return None, None
    target = control_intent(observed["raw_human_input"])[0]
    if target == "HUMAN":
        if pending:
            pending["status"] = "CANCELLED"
        runtime._pending_control_request = None
        runtime._control_interaction = {"status": "HUMAN_TAKEOVER"}
        return target, None
    if response in {"QUESTION", "DEFER"} and (pending or re.search(r"QUICK|AGENT|切回|自己来|自己推进", observed["raw_human_input"], re.I)):
        runtime._control_interaction = {"status": "CLARIFICATION_REQUIRED", "message": "请明确说明希望由你接管，还是交给 AGENT 推进。交给 AGENT 需先提出切换请求，再确认；明确由你接管则不需二次确认。切换不接受 Gate，也不改变产品决定或成熟度。"}
        if pending:
            runtime._control_interaction["pending_control_request"] = deepcopy(pending)
            runtime._control_interaction["message"] = "QUICK 由 AGENT 推进 Q1-Q3，但 Gate 仍需 Human 决策，Q4 仍由 Human 主导。问题本身不会切换；你可以回复确认或取消。"
        return None, None
    if target == "AGENT" and (state.get("post_review_control") or state.get("progression_control")) == "HUMAN":
        if pending:
            pending["status"] = "SUPERSEDED"
        pending = {**binding, "request_id": uuid4().hex, "requested_mode": "QUICK",
                   "created_at": datetime.now(timezone.utc).isoformat(), "status": "AWAITING_CONFIRMATION",
                   "source_human_turn": deepcopy(observed), "confirmation_required": True,
                   "presentation_watermark": max(t["ordering_identity"] for t in turns),
                   "formal": formal, "deferred": formal or deferred_control(observed["raw_human_input"])}
        runtime._pending_control_request = pending
        runtime._control_interaction = {"status": "PENDING_CONFIRMATION", "pending_control_request": deepcopy(pending),
            "message": "检测到你希望切换到 QUICK。切换后 Q1-Q3 将由 AGENT 控制推进；不会 ACCEPT 当前 Gate、改变 Candidate maturity 或形成 Product Decision，Q4 仍由 Human 主导。是否确认切换？"}
    elif pending:
        runtime._control_interaction = {"status": "CLARIFICATION_REQUIRED",
            "pending_control_request": deepcopy(pending),
            "message": "请先确认或取消当前切换请求；当前回复不会修改产品。"}
    return None, None


def control_reply_consumed(runtime, observed):
    """Reserve live request replies before any Product interpretation."""
    identity = observed["interaction_id"]
    consumed = getattr(runtime, "_control_response_turns", None)
    if consumed is None:
        consumed = runtime._control_response_turns = set()
    if identity in consumed:
        return True
    if identity in getattr(runtime, "_control_consumed_turns", set()):
        return False
    pending = getattr(runtime, "_pending_control_request", None)
    raw = observed["raw_human_input"]
    target, mixed = control_intent(raw)
    response = control_response(raw)
    if ((pending and pending.get("status") == "AWAITING_CONFIRMATION")
            or response in {"CONFIRM", "DECLINE"} or (target and not mixed)
            or (response == "QUESTION" and re.search(r"QUICK|AGENT|切回|自己来|自己推进", raw, re.I))):
        consumed.add(identity)
        return True
    return False


def apply_control(runtime, observed, *, formal=False):
    """Consume only an observation revalidated by the existing platform adapter."""
    adapter = runtime._codex_decision_adapter
    if adapter is None:
        raise HumanDecisionRejected("HUMAN_CONTROL_PROVENANCE_REQUIRED")
    turns = adapter._observations(adapter.port.active_context()) if formal else adapter.working_observations()
    if observed not in turns:
        raise HumanDecisionRejected("HUMAN_CONTROL_PROVENANCE_REQUIRED")
    working = WorkingContext(runtime); state = working.load()
    events = state.setdefault("control_events", [])
    if any(e["human_interaction_reference"] == observed["interaction_id"] for e in events):
        return False
    seen = getattr(runtime, "_control_consumed_turns", None)
    if seen is None:
        seen = runtime._control_consumed_turns = set()
    if observed["interaction_id"] in seen:
        return False
    consumed = control_reply_consumed(runtime, observed)
    runtime._control_interaction = {}
    control, confirmation = _confirmation_target(runtime, observed, state, turns, formal)
    if consumed:
        runtime._control_interaction.setdefault("status", "NO_CONTROL_ACTION")
        runtime._control_interaction["routing"] = "CONTROL_RESPONSE_CONSUMED"
    seen.add(observed["interaction_id"])
    if control is None:
        return False
    current = stage(runtime)["next_formal_review"]
    if current not in {"HG-Q1", "HG-Q2", "HG-Q3"}:
        if control == "AGENT":
            events.append({"from_control":"HUMAN", "to_control":"AGENT", "current_stage":current,
                "human_interaction_reference":observed['interaction_id'], "event_order":observed['ordering_identity'],
                "observed_user_turn":deepcopy(observed), "status":"DENIED_Q4_DYNAMIC_CONTROL_DISABLED"})
            if confirmation:
                events[-1]["confirmation"] = confirmation
            events[-1]["lineage"] = _control_proof(runtime, state, observed, formal)
            events[-1]["event_hash"] = canonical_hash(events[-1])
            working.save(state, _control_issuer=_CONTROL_ISSUER)
            raise HumanDecisionRejected("Q4_DYNAMIC_CONTROL_DISABLED")
        return False
    if events and observed["ordering_identity"] <= events[-1]["event_order"]:
        raise HumanDecisionRejected("CONTROL_EVENT_STALE")
    if control == "AGENT" and not formal and not any(r["id"] == observed["interaction_id"] for r in state["records"]):
        raise HumanDecisionRejected("WORKING_COMMIT_REQUIRED_BEFORE_HANDOFF")
    deferred = confirmation["deferred"] if confirmation else formal or deferred_control(observed["raw_human_input"])
    old = state.get("post_review_control") or state.get("progression_control", "AGENT" if initial_mode(runtime) == "QUICK" else "HUMAN")
    events.append({"from_control": old, "to_control": control, "current_stage": current,
                   "human_interaction_reference": observed["interaction_id"], "event_order": observed["ordering_identity"],
                   "observed_user_turn": deepcopy(observed), "effective_boundary": "POST_REVIEW" if deferred else "NEXT_SAFE_ATOMIC_PROGRESSION_BOUNDARY"})
    if confirmation:
        events[-1]["confirmation"] = confirmation
    events[-1]["lineage"] = _control_proof(runtime, state, observed, formal)
    events[-1]["event_hash"] = canonical_hash(events[-1])
    state["post_review_control" if deferred else "progression_control"] = control
    if not deferred:
        state.pop("post_review_control", None)
    if control == "AGENT" and not deferred:
        state["handoff_self_review_required"] = True
    working.save(state, _control_issuer=_CONTROL_ISSUER)
    if control == "HUMAN" and not deferred:
        runtime._takeover_pending = False
    return True


def _candidate_ref(candidate):
    return {k: candidate[k] for k in ("candidate_id", "candidate_version", "candidate_hash")}


def _control_proof(runtime, state, observed, formal):
    adapter = runtime._codex_decision_adapter
    proof = {"product_session_id": state["product_session_id"],
            "candidate_ref": _candidate_ref(runtime.repository.read(runtime.candidate_id)),
            "observation_context": deepcopy(adapter.port.active_context() if formal else state["boundary"]),
            "formal": formal,
            "predecessor_hash": state.get("control_events", [])[-2]["event_hash"] if len(state.get("control_events", [])) > 1 else None}
    # Retain the issued observation context when the active Working cursor moves.
    # This is an auditable Human provenance trace, not a Product decision receipt.
    trace = {"control_event": deepcopy(state["control_events"][-1]), "lineage": deepcopy(proof)}
    identity = canonical_hash(trace)
    _save(runtime.human_decision_port.root / "interaction-traces" / ("control-" + identity + ".json"), trace)
    proof["issuance_trace_hash"] = identity
    return proof


def _validated_control_observation(runtime, state, event):
    from pathlib import Path
    from .codex_decision import CodexHumanDecisionAdapter
    proof = event["lineage"]
    identity = proof["issuance_trace_hash"]
    if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{64}", identity):
        raise ValueError("issuance trace reference")
    trace = {"control_event": {k:v for k,v in event.items() if k not in {"lineage", "event_hash"}},
             "lineage": {k:v for k,v in proof.items() if k != "issuance_trace_hash"}}
    path = runtime.human_decision_port.root / "interaction-traces" / ("control-" + identity + ".json")
    if canonical_hash(trace) != identity or not path.exists() or json.loads(path.read_text()) != trace:
        raise ValueError("issued Human context")
    if type(proof["formal"]) is not bool:
        raise ValueError("observation context kind")
    if proof["product_session_id"] != runtime.human_decision_port._session():
        raise ValueError("session")
    ref = proof["candidate_ref"]
    if ref["candidate_id"] != runtime.candidate_id:
        raise ValueError("candidate")
    candidate = runtime.repository.read(runtime.candidate_id, ref["candidate_version"])
    if _candidate_ref(candidate) != ref:
        raise ValueError("candidate version")
    context = proof["observation_context"]
    observed = event["observed_user_turn"]
    adapter = CodexHumanDecisionAdapter._for_retained_boundary(runtime,context['platform_boundary'])
    if observed not in adapter._extract_observations(context):
        raise ValueError("Human observation")
    if (event["human_interaction_reference"] != observed["interaction_id"]
            or type(event["event_order"]) is not int
            or event["event_order"] != observed["ordering_identity"]
            or (not event.get("confirmation") and control_intent(observed["raw_human_input"])[0] != event["to_control"])):
        raise ValueError("explicit Human control")
    confirmation = event.get("confirmation")
    if confirmation:
        source = confirmation["source_human_turn"]
        if (event["to_control"] != "AGENT" or confirmation["status"] != "CONFIRMED"
                or confirmation["product_session_id"] != proof["product_session_id"]
                or confirmation["candidate_ref"] != ref or confirmation["observation_context"] != context
                or confirmation["from_control"] != event["from_control"]
                or confirmation["to_control"] != event["to_control"]
                or control_response(observed["raw_human_input"]) != "CONFIRM"
                or source not in adapter._extract_observations(context)
                or source["ordering_identity"] > confirmation["presentation_watermark"]
                or observed["ordering_identity"] <= confirmation["presentation_watermark"]
                or observed["created_at"] <= confirmation["created_at"]):
            raise ValueError("bound Human confirmation")
        if not proof["formal"]:
            source_records = [r for r in state["records"] if r["id"] == source["interaction_id"]]
            from aipe_vnext_m2.kernel.graph import STAGE_AND_GATE_LABELS
            if len(source_records) != 1 or source_records[0]["observed_user_turn"] != source:
                raise ValueError("confirmation source record")
            if source_records[0]["stage"] != STAGE_AND_GATE_LABELS[event["current_stage"]][0]:
                if not (source_records[0]["stage"] == STAGE_AND_GATE_LABELS["HG-Q4"][0]
                        and event["current_stage"] == "HG-Q3"
                        and any(revision.get("source") == "WORKING::" + source["interaction_id"]
                            and revision.get("raw") == source["raw_human_input"]
                            and revision.get("candidate_ref") == ref
                            for revision in runtime._lifecycle.get("prototype_revisions", []))):
                    raise ValueError("working stage")
    expected = {"FORMING": "HG-Q1", "INTENT_ACCEPTED": "HG-Q2",
                "DIRECTION_ACCEPTED": "HG-Q3", "FULL_PRODUCT_CANDIDATE": "HG-Q3"}[candidate["maturity"]]
    if proof["formal"]:
        saved = runtime.human_decision_port.root / "contexts" / (context["context_id"] + ".json")
        if (not saved.exists() or json.loads(saved.read_text()) != context
                or context["product_session_id"] != proof["product_session_id"]
                or context["candidate_ref"] != ref
                or context["gate_id"] != event["current_stage"]):
            raise ValueError("formal context")
    else:
        records = [r for r in state["records"] if r["id"] == observed["interaction_id"]]
        if (len(records) != 1 or records[0].get("origin") != "HUMAN"
                or records[0].get("observed_user_turn") != observed):
            raise ValueError("committed working observation")
        from aipe_vnext_m2.kernel.graph import STAGE_AND_GATE_LABELS
        if records[0]["stage"] != STAGE_AND_GATE_LABELS[event["current_stage"]][0]:
            # Working is committed before the same turn can return Prototype to
            # Q3. Preserve that original stage and verify the existing revision.
            same_turn_return = (
                records[0]["stage"] == STAGE_AND_GATE_LABELS["HG-Q4"][0]
                and event["current_stage"] == "HG-Q3"
                and any(revision.get("source") == "WORKING::" + observed["interaction_id"]
                        and revision.get("raw") == observed["raw_human_input"]
                        and revision.get("candidate_ref") == ref
                        for revision in runtime._lifecycle.get("prototype_revisions", [])))
            if not same_turn_return:
                raise ValueError("working stage")
    allowed = {expected, "HG-Q4", "HG-D1"}
    if candidate["maturity"] == "FULL_PRODUCT_CANDIDATE" and runtime._lifecycle.get("q3_acceptance"):
        # Reconfirmation retains FULL maturity; the issued context binds its gate.
        allowed.update({"HG-Q1", "HG-Q2"})
    if event["current_stage"] not in allowed:
        raise ValueError("stage")
    if event["current_stage"] in {"HG-Q4", "HG-D1"} and expected != "HG-Q3":
        raise ValueError("prototype stage")
    return observed


def derive_control(runtime, state, *, validate_projection=True, validate_complete=True):
    """Rebuild control from platform-backed lineage; hashes are not authorization."""
    current = "AGENT" if initial_mode(runtime) == "QUICK" else "HUMAN"
    pending = None
    pending_event = None
    try:
        if validate_complete:
            issued = {p.stem[len("control-"):] for p in
                      (runtime.human_decision_port.root / "interaction-traces").glob("control-*.json")}
            retained = {e["lineage"]["issuance_trace_hash"] for e in state.get("control_events", [])}
            if issued != retained:
                raise ValueError("control event lineage incomplete")
        resolutions = []
        from aipe_vnext_m2.gates.transaction_completeness import validated_formal_boundaries
        for path, boundary in validated_formal_boundaries(runtime):
            if boundary["context"]["product_session_id"] != state["product_session_id"]:
                raise ValueError("resolution session")
            resolutions.append((boundary["order"], boundary["context"]["gate_id"], boundary))
        resolutions.sort()
        previous_order, predecessor, seen = -1, None, set()
        def resolve_before(order):
            nonlocal current, pending, pending_event
            while resolutions and resolutions[0][0] < order:
                _, gate, boundary = resolutions.pop(0)
                outcome = boundary["outcome"]
                from aipe_vnext_m2.gates.receipt_binding import matches_deferred_boundary
                if pending is not None and matches_deferred_boundary(pending_event, boundary):
                    current, pending, pending_event = pending, None, None
                if gate == "HG-Q3" and outcome == "ACCEPT":
                    current = "HUMAN"
        for event in state.get("control_events", []):
            observed = _validated_control_observation(runtime, state, event)
            order = event["event_order"]
            if (order <= previous_order or observed["interaction_id"] in seen
                    or event["lineage"]["predecessor_hash"] != predecessor
                    or event["event_hash"] != canonical_hash({k:v for k,v in event.items() if k != "event_hash"})):
                raise ValueError("event ordering/hash lineage")
            resolve_before(order)
            if event["from_control"] != (pending or current):
                raise ValueError("from control")
            if event["to_control"] not in {"HUMAN", "AGENT"}:
                raise ValueError("to control")
            if event.get("status") == "DENIED_Q4_DYNAMIC_CONTROL_DISABLED":
                if event["current_stage"] not in {"HG-Q4", "HG-D1"} or event["to_control"] != "AGENT":
                    raise ValueError("denied event")
            else:
                if event.get("status") is not None or event["current_stage"] not in {"HG-Q1", "HG-Q2", "HG-Q3"}:
                    raise ValueError("dynamic stage")
                source = event.get("confirmation", {}).get("source_human_turn", observed)
                deferred = event["lineage"]["formal"] or deferred_control(source["raw_human_input"])
                expected_boundary = "POST_REVIEW" if deferred else "NEXT_SAFE_ATOMIC_PROGRESSION_BOUNDARY"
                if event["effective_boundary"] != expected_boundary:
                    raise ValueError("effective boundary")
                if deferred:
                    pending = event["to_control"]
                    pending_event = event
                else:
                    current, pending, pending_event = event["to_control"], None, None
            previous_order, predecessor = order, event["event_hash"]
            seen.add(observed["interaction_id"])
        resolve_before(float("inf"))
        fact = runtime._lifecycle.get("q3_acceptance")
        if (fact and not runtime._lifecycle.get("required_gate")
                and fact["decision"]["candidate_ref"] == _candidate_ref(runtime.repository.read(runtime.candidate_id))):
            current, pending = "HUMAN", None
        if validate_projection and (state.get("progression_control", current) != current
                or state.get("post_review_control") != pending):
            raise ValueError("persisted projection")
        return current, pending
    except (KeyError, TypeError, AttributeError, OSError, ValueError, CandidateError) as exc:
        raise HumanDecisionRejected("CONTROL_STATE_INCONSISTENT:" + str(exc)) from exc


def refresh_control_after_decision(runtime):
    """Only the completed decision writer may refresh a prior valid projection."""
    working = WorkingContext(runtime)
    state = working._read(validate_projection=False)
    current, pending = derive_control(runtime, state, validate_projection=False)
    had_pending = bool(state.get("post_review_control"))
    state["progression_control"] = current
    if pending is None:
        state.pop("post_review_control", None)
    else:
        state["post_review_control"] = pending
    state["handoff_self_review_required"] = current == "AGENT" and bool(had_pending or state.get("handoff_self_review_required"))
    state.pop("working_hash", None)
    state["working_hash"] = canonical_hash(state)
    _save(working.path, state)


def ingest_working(runtime, *, decompositions=None):
    adapter = runtime._codex_decision_adapter
    if adapter is None:
        return []
    working = WorkingContext(runtime)
    turns = adapter.working_observations()
    if not hasattr(runtime, "_control_consumed_turns"):
        runtime._control_consumed_turns = {r["id"] for r in working.load()["records"]}
    for observed in turns:
        control, mixed = control_intent(observed["raw_human_input"])
        future = deferred_control(observed["raw_human_input"])
        if control == "HUMAN" and not future and not any(e["human_interaction_reference"] == observed["interaction_id"] for e in working.load().get("control_events", [])):
            runtime._takeover_pending = True
        working.record(observed)
        consumed = control_reply_consumed(runtime, observed)
        parts = ({"raw_text": observed["raw_human_input"], "review_request": False,
                  "review_targets": [], "review_spans": [], "working_text": "",
                  "has_working_content": False, "control_intent": control,
                  "routing": "CONTROL_RESPONSE_CONSUMED"}
                 if consumed else decompose_working_turn(observed["raw_human_input"]))
        if decompositions is not None:
            decompositions[observed["interaction_id"]] = parts
        if runtime._lifecycle.get("q3_acceptance") and not runtime.canonical_baseline_count:
            response = control_response(observed["raw_human_input"])
            control_only = response in {"CONFIRM", "DECLINE"} or (response == "QUESTION" and (
                getattr(runtime, "_pending_control_request", None) or
                re.search(r"QUICK|AGENT|切回|自己来|自己推进", observed["raw_human_input"], re.I)))
            has_revision = parts["has_working_content"] and not control_only
            source = "WORKING::" + observed["interaction_id"]
            if has_revision and not any(r.get("source") == source for r in runtime._lifecycle.get("prototype_revisions", [])):
                runtime._record_prototype_revision(observed["raw_human_input"], source=source)
                try:
                    runtime.require_no_unresolved_material_revision()
                except ValueError:
                    runtime._lifecycle["required_gate"] = "HG-Q3"
                runtime._persist_formal_state()
        if consumed:
            state = working.load()
            record = next(r for r in state["records"] if r["id"] == observed["interaction_id"])
            if record["kind"] != "control":
                record["kind"] = "control"; working.save(state)
        apply_control(runtime, observed)
    return turns


def safe_open_boundary(runtime, gate_id):
    """Refresh already arrived input immediately before the shared OPEN commit."""
    working = WorkingContext(runtime)
    adapter = runtime._codex_decision_adapter
    if adapter is not None and not active_gate(runtime):
        before = canonical_hash(working.snapshot())
        ingest_working(runtime)
        if canonical_hash(working.snapshot()) != before:
            raise HumanDecisionRejected("WORKING_INPUT_STALE_OR_WITHDRAWN_BEFORE_OPEN")
    if mode(runtime) == "NORMAL":
        working.require_review_request(gate_id)
    elif working.load().get("handoff_self_review_required"):
        raise HumanDecisionRejected("HANDOFF_SELF_REVIEW_REQUIRED")


def active_gate(runtime: Any) -> dict:
    for gate_id in ("HG-Q1", "HG-Q2", "HG-Q3", "HG-Q4"):
        gate = runtime.dispatcher.human_gates.load(gate_id)
        if gate and gate.get("status") == "OPEN":
            runtime.human_decision_port._binding(gate_id)
            return gate
    return {}


def stage(runtime: Any) -> dict:
    maturity = runtime.repository.read(runtime.candidate_id)["maturity"]
    name, gate = {"FORMING": ("业务需求梳理", "HG-Q1"),
                  "INTENT_ACCEPTED": ("产品需求梳理", "HG-Q2"),
                  "DIRECTION_ACCEPTED": ("界面需求梳理", "HG-Q3"),
                  "FULL_PRODUCT_CANDIDATE": ("界面需求梳理", "HG-Q3")}[maturity]
    required = runtime._lifecycle.get("required_gate")
    if required:
        gate = required
        name = {"HG-Q1": "业务需求梳理", "HG-Q2": "产品需求梳理", "HG-Q3": "界面需求梳理"}[gate]
    elif runtime._lifecycle.get("q3_acceptance"):
        try:
            runtime.require_q3_acceptance(validate_projection=False)
            name, gate = ("研发方案规划", "HG-D1") if runtime.canonical_baseline_count else ("原型交互设计", "HG-Q4")
        except ValueError:
            pass
    from aipe_vnext_m2.kernel.graph import STAGE_AND_GATE_LABELS
    effective_mode = mode(runtime)
    return {"current_stage": name, "next_formal_review": gate, "next_formal_review_name": STAGE_AND_GATE_LABELS[gate][1], "progression_control": "HUMAN" if effective_mode == "NORMAL" else "AGENT",
            "interaction_context": "FORMAL_REVIEW_CONTEXT" if active_gate(runtime) else "WORKING_CONTEXT",
            "mode": effective_mode}


def review_target(raw: str, current: str) -> str | None:
    return _review_intent(raw, current)[0]


_REVIEW_ALIASES = {
    "业务需求": "HG-Q1", "业务需求确认": "HG-Q1", "产品意图": "HG-Q1", "意图": "HG-Q1",
    "产品需求": "HG-Q2", "产品需求确认": "HG-Q2", "产品方向": "HG-Q2", "方向": "HG-Q2",
    "界面方案": "HG-Q3", "界面需求": "HG-Q3", "原型交互": "HG-Q4", "原型": "HG-Q4",
    "完整产品": "HG-Q3", "产品完成": "HG-Q3",
}
_REVIEW_TARGET = (r"(?:(?:当前|这个|本))?(?:" + "|".join(
    re.escape(key) for key in sorted(_REVIEW_ALIASES, key=len, reverse=True)
) + r"|(?:HG-)?[QD][1-4]|阶段|方案)")
_REVIEW_VERB = r"(?:审核|评审|审查|review)"
_REVIEW_COMMAND = re.compile(
    r"(?:(?:请|现在|可以|准备|我要|我希望|然后))*"
    r"(?:"
    r"(?:进入|开始)(?P<entry>" + _REVIEW_TARGET + r")?(?:正式)?" + _REVIEW_VERB + r"(?:一下)?"
    r"|正式(?:" + _REVIEW_VERB + r"|审)(?:一下)?(?P<formal>" + _REVIEW_TARGET + r")?"
    r"|(?:进入|开始)(?P<gate>(?:HG-)?[QD][1-4])(?![0-9])"
    r"|(?:" + _REVIEW_VERB + r"|确认)(?P<verb>" + _REVIEW_TARGET + r")"
    r"|(?P<ready>" + _REVIEW_TARGET + r")可以" + _REVIEW_VERB + r"了"
    r")", re.I,
)


def decompose_working_turn(raw: str) -> dict:
    """Detect bounded progression spans; retain all other text, including uncertainty.

    Offsets refer to the unchanged raw turn. The compact view is only for matching;
    neither the observation nor the revision/assessment input is rewritten.
    """
    positions = [i for i, char in enumerate(raw) if not char.isspace()]
    compact = "".join(raw[i] for i in positions)
    spans, targets = [], []
    # Keep the existing non-command boundary conservative. Such input is Working.
    if not re.search(r"[?？]|如果|假如|引用|比如|不要|不想|建议|他说|他刚才说|暂缓|是否|吗", compact):
        for match in _REVIEW_COMMAND.finditer(compact):
            target = next((value for value in match.groupdict().values() if value), "")
            targets.append(re.sub(r"^(?:当前|这个|本)", "", target))
            spans.append((positions[match.start()], positions[match.end()-1]+1))
        # Preserve strict rejection of an explicit but unknown stage. Never remove
        # an unknown target from Working content, since it may carry Product meaning.
        if not spans:
            for clause in re.split(r"[，,。；;！!\n]", compact):
                unknown = re.fullmatch(r"(?:请|现在)?(?:进入|开始)(.+?)(?:正式)?" + _REVIEW_VERB, clause, re.I)
                if unknown:
                    targets.append(unknown.group(1))
    fragments, cursor = [], 0
    for start, end in spans:
        fragments.append(raw[cursor:start]); cursor = end
    fragments.append(raw[cursor:])
    working_text = "".join(fragments)
    meaningful = False
    for clause in re.split(r"[，,。；;！!\n]", working_text):
        text = re.sub(r"\s+", "", clause)
        if not text or (spans and re.fullmatch(r"[吧呀啊啦了.!]*", text)):
            continue
        control, mixed = control_intent(clause)
        if not control or mixed or control_intent(raw)[0] is None:
            meaningful = True
    whole_control, whole_mixed = control_intent(raw)
    if whole_control and not whole_mixed and not targets:
        # A complete control request is interaction state, not a Product revision.
        meaningful = False
    return {"raw_text": raw, "review_request": bool(targets), "review_targets": targets,
            "review_spans": spans, "working_text": working_text,
            "has_working_content": meaningful, "control_intent": control_intent(raw)[0]}


def _resolve_review_intent(parts: Mapping, current: str, *, allow_other_stage=False) -> tuple[str | None, bool]:
    targets = []
    for target in parts["review_targets"]:
        if target in {"", "阶段", "方案"}:
            resolved = current
        elif re.fullmatch(r"(?:HG-)?[QD][1-4]", target):
            resolved = target if target.startswith("HG-") else "HG-" + target
        else:
            resolved = _REVIEW_ALIASES.get(target)
        if resolved != current and not allow_other_stage:
            raise HumanDecisionRejected("INVALID_REVIEW_TARGET:CURRENT_STAGE_REQUIRES_" + current)
        targets.append(resolved)
    return (targets[-1] if targets else None), parts["has_working_content"]


def _review_intent(raw: str, current: str, *, allow_other_stage=False) -> tuple[str | None, bool]:
    return _resolve_review_intent(decompose_working_turn(raw), current, allow_other_stage=allow_other_stage)


MAX_ASSEMBLY_RETRIES = 2


class WorkingContext:
    """Small companion to existing Human session persistence, not a ledger engine."""
    def __init__(self, runtime: Any):
        self.runtime = runtime
        self.path = runtime.human_decision_port.root / "working.json"

    def load(self) -> dict:
        return self._read(validate_projection=True)

    def _read(self, *, validate_projection: bool, validate_complete=True) -> dict:
        binding = {"product_session_id": self.runtime.human_decision_port._session(),
                   "candidate_id": self.runtime.candidate_id, "mode": initial_mode(self.runtime)}
        if not self.path.exists():
            value = {**binding, "records": [], "review_request": None, "boundary": None}
            value["progression_control"] = derive_control(self.runtime, value, validate_complete=validate_complete)[0]
            return value
        value = json.loads(self.path.read_text())
        if (any(value.get(k) != v for k, v in binding.items()) or
                canonical_hash({k: v for k, v in value.items() if k != "working_hash"}) != value.get("working_hash")):
            raise HumanDecisionRejected("WORKING_SESSION_BINDING_OR_HASH_INVALID")
        if value.get("progression_control", "HUMAN") not in {"HUMAN", "AGENT"} or value.get("post_review_control") not in {None, "HUMAN", "AGENT"}:
            raise HumanDecisionRejected("PROGRESSION_CONTROL_INVALID")
        derive_control(self.runtime, value, validate_projection=validate_projection, validate_complete=validate_complete)
        return value

    def save(self, value: Mapping, *, _control_issuer=None) -> None:
        from .binding_continuity import writer_lock
        with writer_lock(self.runtime):
            return self._save_locked(value,_control_issuer=_control_issuer)

    def _save_locked(self, value: Mapping, *, _control_issuer=None) -> None:
        from .context_qualification import _ENROLLMENT_COMMIT
        pending=_ENROLLMENT_COMMIT.get()
        if pending is not None:
            if pending['owner'] is not self or _control_issuer is not _CONTROL_ISSUER:
                raise HumanDecisionRejected('ORIGINAL_ENROLLMENT_OWNER_REQUIRED')
            return self._save_enrollment_locked(value)
        value=self._prepare_save(value,_control_issuer=_control_issuer)
        _save(self.path,value)

    def _prepare_save(self,value: Mapping, *, _control_issuer=None) -> dict:
        previous = self._read(validate_projection=True, validate_complete=_control_issuer is not _CONTROL_ISSUER)
        if any(value.get(key,{}) != previous.get(key,{}) for key in
               ('e2_binding_continuities','e2_publisher_reentries')) and _control_issuer is not _CONTROL_ISSUER:
            raise HumanDecisionRejected('E2_CONTINUITY_OWNER_REQUIRED')
        if value.get('e2_role_bindings',{}) != previous.get('e2_role_bindings',{}) and _control_issuer is not _CONTROL_ISSUER:
            raise HumanDecisionRejected('E2_EXECUTION_SCOPE_OWNER_REQUIRED')
        if value.get('e2_context_delegations',{}) != previous.get('e2_context_delegations',{}) and _control_issuer is not _CONTROL_ISSUER:
            raise HumanDecisionRejected('E2_CONTEXT_DELEGATION_OWNER_REQUIRED')
        if any(value.get(key) != previous.get(key) for key in _CONTROL_FIELDS) and _control_issuer is not _CONTROL_ISSUER:
            raise HumanDecisionRejected("HUMAN_CONTROL_EVENT_REQUIRED_NO_AGENT_SELF_TAKEOVER")
        derive_control(self.runtime, value)
        value = deepcopy(dict(value)); value.pop("working_hash", None)
        value["working_hash"] = canonical_hash(value)
        return value

    def _save_enrollment_locked(self,value: Mapping) -> None:
        from .context_qualification import _ENROLLMENT_COMMIT
        from .role_authority import _ACTIVE
        from .binding_continuity import _require_no_history_frame_effect
        from aipe_vnext_m2.kernel.protected_paths import ShadowWriter,PathWritePolicy
        _require_no_history_frame_effect()
        pending=_ENROLLMENT_COMMIT.get();role=pending['role']
        prepared=role._run_emission_read(role._prepare_enrollment_save,value)
        text=json.dumps(prepared,ensure_ascii=False,sort_keys=True)+'\n'
        pending['prepared_text']=text
        def final_check():
            role._run_emission_read(role._verify_enrollment_save_image,text)
        active=_ACTIVE.set(None)
        try:
            ShadowWriter(self.path.parent,PathWritePolicy.create((self.path.parent,),())).write_text(
                Path(self.path.name),text,before_commit=final_check)
        finally:_ACTIVE.reset(active)

    def snapshot(self) -> dict:
        state = self.load()
        return {"authority_class": "NON_CANONICAL_REVISABLE_WORKING_INFORMATION",
                "product_session_id": state["product_session_id"],
                "instructions": [
                    "Use all current Human directions in this work and Stage Synthesis; do not restore superseded directions from older Candidate content.",
                    "A turn may contain multiple Working mutations and a review request. Apply every valid mutation, resolve clear same-turn corrections to the final direction, and preserve the unchanged remainder.",
                    "Review-entry and pre-review acceptance wording are progression context, not Product requirements or Human Accepted Decisions.",
                    "Retain raw qualifications: suggestions, questions and withheld changes are not instructions to execute.",
                    "Consume revision inputs as constraints, expose material conflicts, and cover every new Product meaning through existing provisional/source support and R2.",
                    "Working inputs are revisable context, never canonical Human Accepted Decisions."
                ],
                "execution_scope_bindings": deepcopy(state.get("e2_role_bindings",{})),
                "current_stage": stage(self.runtime)["current_stage"],
                "records": [deepcopy(r) for r in state["records"] if not r.get("superseded_by") and r["kind"] not in {"review_request", "control"}],
                "prior_accepted_decisions": [deepcopy(r) for r in self.runtime.repository.read(self.runtime.candidate_id)["decisions"] if r["ref_type"] == "ACCEPTED_DECISION"]}

    def _assembly_source_manifest(self) -> dict:
        """Derived identities only; each owner retains its own read/authority rules."""
        from aipe_vnext_m2.knowledge.learnings import ProjectLearningStore
        candidate = self.runtime.repository.read(self.runtime.candidate_id)
        candidate_ref = {key: candidate[key] for key in
                         ('candidate_id', 'candidate_version', 'candidate_hash')}
        binding_hash = self.runtime.production_binding.binding_hash
        store = ProjectLearningStore(self.runtime.workspace, self.runtime.candidate_id)
        decision = self.decision_context().to_dict()
        learning = store.read_view(binding_hash=binding_hash, candidate_ref=candidate_ref).to_dict()
        gate_record = active_gate(self.runtime)
        gate = ({'gate_id': gate_record['gate_id'], 'revision': gate_record['revision']}
                if gate_record else None)
        result = {
            'project_ref': store.project, 'candidate_ref': candidate_ref,
            'binding_hash': binding_hash, 'gate': gate,
            'gate_record_hash': canonical_hash(gate_record),
            'decision_source_identity': decision['source_view_identity'],
            'decision_context_hash': canonical_hash(decision),
            'learning_view_hash': canonical_hash(learning),
            'working_snapshot_hash': canonical_hash(self.snapshot()),
            'runtime_lifecycle_hash': canonical_hash(self.runtime._lifecycle),
            'verifiable': (learning['status'] == 'COMPLETE' and
                bool(decision['source_view_identity']['input_manifest_hash']) and
                decision['source_view_identity']['identity'].get('candidate') == candidate_ref and
                decision['source_view_identity']['identity'].get('lifecycle_identity') in
                    {None, 'NOT_YET_OPENED', canonical_hash(self.runtime._lifecycle)} and
                'INPUT_CHANGED_DURING_INSPECTION' not in str(decision['inspection_diagnostics'])),
        }
        if getattr(self.runtime,'binding_continuity_ref',None) is not None:
            from .context_qualification import verify_binding_continuity
            relation=verify_binding_continuity(self.runtime.workspace,self.runtime.binding_continuity_ref,'facts')
            result['binding_continuity']={'ref':self.runtime.binding_continuity_ref,
                'generation':relation['generation'],'historical_binding':relation['proposal']['old_binding']}
        return result

    @staticmethod
    def _assembly_matches(value, manifest) -> bool:
        decision = value['decision_context']
        learning, convention = value['learning_context'], value['convention_context']
        base = {key: item for key, item in value.items() if key not in
                {'decision_context', 'learning_context', 'convention_context'}}
        source = {'project_ref': manifest['project_ref'], 'candidate_ref': manifest['candidate_ref'],
                  'binding_hash': manifest['binding_hash'], 'gate': manifest['gate'],
                  'decision_context_hash': manifest['decision_context_hash']}
        return (manifest['verifiable'] and
                canonical_hash(base) == manifest['working_snapshot_hash'] and
                decision['source_view_identity'] == manifest['decision_source_identity'] and
                canonical_hash(decision) == manifest['decision_context_hash'] and
                learning['source_view_hash'] == convention['source_view_hash'] == manifest['learning_view_hash'] and
                learning['assembly_inputs'] == convention['assembly_inputs'] == source)

    def execution_snapshot(self, *, consumer='REQUIREMENT', applicable_artifacts=(), minimum_confidence='MEDIUM') -> dict:
        """Validate the whole assembly, retry twice, then fail closed; never write."""
        from .convention_context import assemble_knowledge_context
        # Materialize a caller's iterator once so every retry has identical scope.
        applicable_artifacts = deepcopy(tuple(applicable_artifacts))
        last_error = None
        for _ in range(MAX_ASSEMBLY_RETRIES + 1):
            try:
                before = self._assembly_source_manifest()
                value = self.snapshot()
                value['decision_context'] = self.decision_context().to_dict()
                learning, convention = assemble_knowledge_context(self.runtime, value['decision_context'],
                    consumer=consumer, applicable_artifacts=applicable_artifacts, minimum_confidence=minimum_confidence)
                value['learning_context'] = learning.to_dict()
                value['convention_context'] = convention.to_dict()
                after = self._assembly_source_manifest()
                if before == after and self._assembly_matches(value, before):
                    value['convention_context']['assembly_source_manifest'] = before
                    value['convention_context']['assembly_generation_digest'] = canonical_hash(before)
                    return value
            except HumanDecisionRejected as exc:
                # An in-flight owner transition may temporarily invalidate its binding.
                last_error = exc
        raise HumanDecisionRejected('WORKING_CONTEXT_ASSEMBLY_UNSTABLE') from last_error

    def requirement_authority(self, *, production_root, draft_root, evidence_root, protected_roots, applicable_artifacts=()):
        """Fixed workflow entry; role strings are not execution credentials."""
        from .role_authority import requirement_entry
        return requirement_entry(self, production_root=production_root, draft_root=draft_root,
                                 evidence_root=evidence_root, protected_roots=protected_roots,
                                 applicable_artifacts=applicable_artifacts)

    def successor_context(self, requirement_role, origin_runtime, definition_ref):
        from .successor import consume
        if requirement_role._working is not self:
            raise HumanDecisionRejected('SUCCESSOR_CONSUMER_WORKING_OWNER_MISMATCH')
        return consume(requirement_role, origin_runtime, definition_ref)

    def assess_successor(self, role, definition, proposal, decision):
        return _assess_successor_requirement(self, role, definition, proposal, decision)

    def decision_context(self):
        """Rebuild only the derived section; does not restore Working control."""
        from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
        from .decision_context import project_decision_context
        view = read_active_decisions(workspace_root=self.runtime.workspace,
            candidate_id=self.runtime.candidate_id,
            production_binding=self.runtime.production_binding, runtime=self.runtime)
        return project_decision_context(view)

    def record(self, observed: Mapping, *, kind: str = "input", scope: str = "",
               supersedes: tuple[str, ...] = ()) -> dict:
        state = self.load()
        if kind not in {"input", "direction", "open_issue", "suggestion", "revision"}:
            raise HumanDecisionRejected("WORKING_INPUT_KIND_INVALID")
        identity = observed["interaction_id"]
        prior = next((r for r in state["records"] if r["id"] == identity), None)
        if prior:
            if prior["observed_user_turn"] != dict(observed):
                raise HumanDecisionRejected("WORKING_INTERACTION_ID_COLLISION")
            return prior
        record = {"id": identity, "kind": kind, "scope": scope,
                  "stage": stage(self.runtime)["current_stage"], "origin": "HUMAN",
                  "raw_human_input": observed["raw_human_input"], "observed_user_turn": deepcopy(dict(observed)),
                  "canonical": False, "superseded_by": None}
        for old_id in supersedes:
            old = next((r for r in state["records"] if r["id"] == old_id), None)
            if not old or not scope or old["scope"] != scope or old["kind"] != "direction" or kind != "direction":
                raise HumanDecisionRejected("WORKING_SUPERSESSION_SCOPE_INVALID")
            old["superseded_by"] = identity
        state["records"].append(record)
        state["review_request"] = None
        self.save(state)
        return deepcopy(record)

    def annotate(self, identity: str, *, kind: str, scope: str, supersedes: tuple[str, ...] = ()) -> None:
        """Agent interpretation of saved raw input; never a Formal Decision."""
        state = self.load()
        record = next((r for r in state["records"] if r["id"] == identity), None)
        if not record or kind not in {"direction", "open_issue", "suggestion"} or not scope:
            raise HumanDecisionRejected("WORKING_ANNOTATION_INVALID")
        for old_id in supersedes:
            old = next((r for r in state["records"] if r["id"] == old_id), None)
            if (not old or old["scope"] != scope or old["kind"] != "direction" or kind != "direction"
                    or old["observed_user_turn"]["ordering_identity"] >= record["observed_user_turn"]["ordering_identity"]):
                raise HumanDecisionRejected("WORKING_SUPERSESSION_SCOPE_INVALID")
            old["superseded_by"] = identity
        record.update(kind=kind, scope=scope, interpretation_origin="AGENT")
        state["review_request"] = None
        self.save(state)

    def note(self, kind: str, text: str) -> None:
        if kind not in {"agent_inference", "working_assumption", "open_issue", "recommendation"} or not text.strip():
            raise HumanDecisionRejected("WORKING_NOTE_INVALID")
        state = self.load()
        state["records"].append({"id": canonical_hash([kind, text, len(state["records"])]),
                                 "kind": kind, "text": text, "origin": "AGENT", "canonical": False,
                                 "stage": stage(self.runtime)["current_stage"], "superseded_by": None})
        self.save(state)

    def require_review_request(self, gate_id: str) -> dict:
        state = self.load(); request = state["review_request"]
        if (not request or request.get("gate_id") != gate_id or request.get("consumed")
                or request.get("working_snapshot_hash") != canonical_hash(self.snapshot())):
            raise HumanDecisionRejected("NORMAL_GATE_OPEN_REQUIRES_REVIEW_REQUEST")
        adapter = self.runtime._codex_decision_adapter
        if adapter is None:
            raise HumanDecisionRejected("REVIEW_REQUEST_PROVENANCE_REQUIRED")
        turns = adapter.working_observations()
        if not turns or turns[-1] != request["observed_user_turn"]:
            raise HumanDecisionRejected("REVIEW_REQUEST_STALE_OR_WITHDRAWN")
        if review_target(turns[-1]["raw_human_input"], gate_id) != gate_id:
            raise HumanDecisionRejected("REVIEW_REQUEST_PROVENANCE_REQUIRED")
        return request


def require_rejection_resumed(runtime):
    from aipe_vnext_m2.gates.transaction_completeness import validated_formal_boundaries
    latest = {}
    for path, boundary in validated_formal_boundaries(runtime):
        context = boundary['context']
        gate = context['gate_id']
        if gate not in latest or context['source_gate_revision'] > latest[gate]['context']['source_gate_revision']:
            latest[gate] = boundary
    for boundary in latest.values():
        if boundary['outcome'] != 'REJECT':
            continue
        order = boundary['order']
        records = WorkingContext(runtime).load()['records']
        resumed = any(r.get('origin') == 'HUMAN' and r.get('observed_user_turn', {}).get('ordering_identity', -1) > order
            and re.search(r'重新(?:探索|修订|设计|梳理)|恢复梳理', r.get('raw_human_input', ''))
            and not re.search(r'如果|假如|不要|是否|[?？]', r.get('raw_human_input', '')) for r in records)
        if not resumed:
            raise HumanDecisionRejected('HUMAN_REVISION_OR_REJECTION_REQUIRES_NEW_REVIEW')


def _assess_successor_requirement(working, role, definition, proposal, decision):
    """Original Requirement owner checks exact target and owned structured inputs."""
    from pathlib import Path
    from .role_authority import RoleExecution, require
    from .successor import read, exact_base, DELTAS
    require(type(role) is RoleExecution and role._working is working and
        role.descriptor()['role_id'] == 'REQUIREMENT', 'REQUIREMENT_OWNER_REQUIRED')
    role.require_operation('write_requirement'); fresh = role._fresh()
    manifest = fresh['convention_context']['assembly_source_manifest']
    native = {k:definition['target_project_ref'][k] for k in ('workspace_identity', 'candidate_id')}
    require(native == manifest['project_ref'] and manifest['candidate_ref'] ==
        definition['target_candidate_ref'], 'REQUIREMENT_TARGET_MISMATCH')
    base = definition['base_release']
    contracts = [read(ref) for ref in role.descriptor().get('successor_contract_refs', [])]
    matches = [contract for contract in contracts if contract.get('schema_version') ==
        'AIPE_SUCCESSOR_OWNERSHIP_V1' and contract.get('base_release_identity') == base['identity']]
    require(len(matches) == 1, 'ORIGINAL_SUCCESSOR_OWNER_CONTRACT_REQUIRED')
    contract = matches[0]
    require(contract['classification'] == definition['classification'] and
        contract['release_owner'] == base['owner'] and
        contract['record_schema_ref'] == base['record_schema_ref'] and
        contract['receipt_schema_ref'] == base['receipt_schema_ref'] and
        contract['origin_project_ref'] == definition['origin_project_ref'] and
        contract['base_candidate_ref'] == definition['base_candidate_ref'] and
        contract['target_project_ref'] == definition['target_project_ref'] and
        contract['target_candidate_ref'] == definition['target_candidate_ref'] and
        contract['target_scopes'] == definition['target_scopes'] and
        contract['iteration_id'] == definition['iteration_id'], 'ORIGINAL_OWNER_BINDING_MISMATCH')
    require(exact_base(base['identity'], base['receipt_ref'], base['record_schema_ref'],
        base['receipt_schema_ref']) == base, 'BASE_OWNER_PROOF_CHANGED')
    root = Path(role.descriptor()['domain_roots']['requirement_draft']).resolve()
    for ref in (proposal['delta_ref'], proposal['dependency_ref']):
        require(root in Path(ref['path']).resolve().parents, 'REQUIREMENT_OWNED_INPUT_REQUIRED')
    require(proposal['delta_ref'] == definition['delta_ref'], 'DELTA_REF_MISMATCH')
    delta, dependency = read(proposal['delta_ref']), read(proposal['dependency_ref'])
    require(delta['iteration_id'] == definition['iteration_id'] and delta['target_candidate_ref'] ==
        definition['target_candidate_ref'], 'DELTA_TARGET_MISMATCH')
    require(set(delta['changes']) and all(v in DELTAS for v in delta['changes'].values()) and
        set(delta['changes']) == set(delta['known_dependency_refs']), 'DELTA_COVERAGE_INVALID')
    require(dependency['decision_id'] == proposal['origin_decision_ref']['decision_id'] and
        dependency['origin_event_hash'] == decision['source_event_hash'], 'DEPENDENCY_ORIGIN_MISMATCH')
    node = dependency.get('nodes', {}).get(proposal['scope'])
    disposition = 'UNKNOWN'
    if decision['disposition'] != 'UNKNOWN' and node and node.get('coverage') == 'COMPLETE':
        require(node['semantic_node_hash'] == decision['semantic_node_hash'] and
            node['dependencies'] == decision['semantic_dependencies'], 'DEPENDENCY_SEMANTICS_MISMATCH')
        require(set(node['dependencies']) <= set(delta['known_dependency_refs']), 'DEPENDENCY_UNKNOWN')
        changed = {k for k,v in delta['changes'].items() if v != 'UNCHANGED'}
        disposition = 'REOPENED' if changed & set(node['dependencies']) else 'APPLICABLE'
        if decision['disposition'] == 'SUPERSEDED': disposition = 'SUPERSEDED'
    after = role._fresh()['convention_context']['assembly_source_manifest']
    require(manifest == after, 'REQUIREMENT_OWNER_CHANGED_DURING_READ')
    return {'owner': 'Requirement', 'native_project_ref': native,
        'target_candidate_ref': manifest['candidate_ref'], 'target_scope': proposal['scope'],
        'disposition': disposition, 'base_identity': base['identity'],
        'delta_ref': proposal['delta_ref'], 'dependency_ref': proposal['dependency_ref'],
        'proposal_hash': canonical_hash(proposal), 'decision_assessment_hash': canonical_hash(decision),
        'owner_inputs_digest': canonical_hash({'project': native, 'candidate': manifest['candidate_ref'],
            'binding_hash': manifest['binding_hash'], 'working_hash': manifest['working_snapshot_hash'],
            'delta': delta, 'dependency': dependency, 'Decision': decision}),
        'requires_new_human_choice': disposition == 'REOPENED', 'gate_authority': False}
