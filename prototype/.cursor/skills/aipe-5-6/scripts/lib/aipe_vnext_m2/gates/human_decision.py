"""Platform-neutral, auditable Human Decision Port on the existing V1 Gate kernel.

Seals prevent accidental proposal promotion, not malicious runtime modification.
Raw observed turns are authority provenance; normalization is only interpretation.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import re
from typing import Any, Mapping, Optional
import uuid
import weakref

from aipe_vnext_m2.compatibility.m1_atomic import atomic_write_bytes
from aipe_vnext_m2.gates.contracts import canonical_hash

TRUST_MODEL = "AUDITABLE_PLATFORM_MEDIATED_USER_TURN"
_ENVELOPE_SEAL = object()
_ENVELOPES: dict[int, tuple[Any, str]] = {}


class HumanDecisionRejected(ValueError):
    pass


def _save(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode())


def _candidate_change(clause: str) -> Optional[tuple[str, str]]:
    """Extract an imperative's target and requested meaning, not a keyword hit.

    The adapter has already bound this turn to the active Candidate. Deictic
    targets (here/this) therefore resolve within that presentation. Questions,
    proposals and negated imperatives are handled separately from this relation.
    """
    patterns = (
        r"(?:把\s*)?(?P<target>.*?)(?:改(?:成|为)|调整(?:成|为|到)|限制在)(?P<change>.+)",
        r"采用(?P<change>.+)替换(?P<target>.+)",
        r"把\s*(?P<target>.+?)(?:从.+)?删除(?P<change>)",
        r"(?:(?P<scope>.+?)(?:里|中)?)?删除(?P<target>.+)(?P<change>)",
        r"(?P<target>.+)暂时不覆盖(?P<change>.+)",
        r"(?P<target>(?:这个|该).+字段|这个字段)不要(?P<change>)",
    )
    for pattern in patterns:
        match = re.fullmatch(pattern, clause)
        if match:
            target = match['target'].strip() or 'CURRENT_CANDIDATE'
            if target:
                return target, match['change'].strip() or 'REMOVE_TARGET'
    return None


def _decision_action(raw: str) -> tuple[Optional[str], bool, str]:
    """Resolve scope + affirmative action + composition before mapping outcome.

    This is the existing local normalization boundary, not a second classifier
    service. The finite language front end extracts relations; the reduction is
    independent of domain nouns and does not require a return-for-review clause.
    """
    text = raw.strip().rstrip('。.!！')
    if text in {'ACCEPT', 'I accept', 'REJECT', 'I reject', 'REVISE'}:
        return {'I accept': 'ACCEPT', 'I reject': 'REJECT'}.get(text, text), False, 'Explicit V1 Gate action'
    if re.fullmatch(r'REVISE\s*[:：]\s*[^?？]+', text):
        return 'REVISE', False, 'Explicit V1 revision instruction'
    clauses = [c.strip() for c in re.split(r'[，,。；;！!\n]', text) if c.strip()]
    whole = r'(?:(?:当前|这个)\s*)?(?:(?:HG-)?Q[1234]\s*)?(?:整体)?(?:方案|方向|候选|结构|产品定位|产品方案|完整产品方案|Product Intent|Complete Product|原型|界面方案|业务需求|产品需求)'
    actions = []
    changes = []
    unresolved = False
    withheld = False
    # Explicit non-authorization qualifies the complete proposed action, including
    # postposed wording. It cannot be overridden by an earlier imperative.
    if re.search(r'(?:不代表|并非|不是|没有|未)(?:我)?(?:授权|同意)(?:执行|修改|调整)?|(?:只(?:是)?|仅)(?:待)?讨论|(?:我们)?先讨论(?:可行性)?', text):
        return None, False, 'Discussion explicitly withholds action authorization'
    conditional = bool(re.match(r'(?:如果|假如|若)', text))
    for original in clauses:
        clause = re.sub(r'^(?:但是|不过|但|请)\s*', '', original)
        if clause in {"ACCEPT", "REVISE", "REJECT"} and not conditional:
            actions.append(clause)
            continue
        change = _candidate_change(clause)
        # Modal scope qualifies a potential action, never arbitrary discussion.
        question = bool(re.search(r'[?？]|是不是|是否|能不能|可不可以|要不要|[吗呢]$', clause))
        tentative = bool(re.match(r'(?:我(?:觉得|认为|想|建议)|建议|或许|也许|可能(?=接受|拒绝|REVISE|ACCEPT|REJECT)|如果|假如|若)', clause))
        hold = bool(re.search(r'(?:先|暂时)?(?:不要|别)(?:执行|调整|删除|修改|推进)', clause))
        hold = hold or (change is not None and bool(re.search(r'(?:不要|别)(?:把|改|调|删|限|替)', clause)))
        # A local withheld suggestion is not a veto on another explicit edit.
        withheld = withheld or bool(re.fullmatch(r'(?:先|暂时)?(?:不要|别)(?:执行|调整|删除|修改|推进)', clause))
        if hold:
            continue
        # A matrix discussion verb takes the edit as its topic, not its command.
        if re.match(r'(?:(?:我|我们)(?:想|要)?)?(?:先|再|继续)?(?:讨论|分析|比较|考虑|看看).+', clause):
            continue
        if change:
            if question or tentative or conditional:
                unresolved = True
            else:
                changes.append(change)
            continue
        if re.fullmatch(r'先(?:别|不要)这么(?:定|做)', clause) or re.fullmatch(whole + r'(?:暂时|先)不要', clause):
            unresolved = True
            continue
        # Bare assessments in the explicit decision slot remain unresolved; local
        # assessments carrying their own object do not inherit whole-Gate scope.
        if re.fullmatch(r'(?:感觉差不多|看起来还行)', clause):
            unresolved = True
            continue
        if re.fullmatch(r'按(?:当前|现在)(?:调整后的)?(?:方案|方向|候选|结构)(?:接受|继续)|接受当前方向继续', clause):
            actions.append('ACCEPT')
            continue
        match = re.fullmatch(r'(?P<target>.*?)(?P<act>不接受|接受|拒绝|否决|没问题)', clause)
        if not match:
            match = re.fullmatch(r'(?P<act>不接受|接受|拒绝|否决)(?P<target>.+)', clause)
        if match:
            target, act = match['target'].strip(), match['act']
            # Partial acceptance is supporting feedback, not acceptance as-is.
            if target.startswith(('其他', '其余')):
                continue
            scoped = not target or bool(re.fullmatch(whole, target))
            if scoped and not (question or tentative or conditional):
                actions.append('REJECT' if act in {'不接受', '拒绝', '否决'} else 'ACCEPT')
            elif scoped:
                unresolved = True
            continue
        if re.fullmatch(r'(?:停止|不)按这个(?:方案|方向)推进|不按这个方向继续', clause):
            withheld = True
        elif re.search(r'(?:ACCEPT|REVISE|REJECT|接受|拒绝)', clause) and (question or tentative):
            unresolved = True
    # A change means the Candidate cannot be accepted as-is. Local feedback,
    # partial acceptance and a request to reconsider cannot erase that directive.
    if changes and not withheld and not conditional:
        if 'REJECT' in actions:
            return None, True, 'Conflicting whole-Gate rejection and modification'
        return 'REVISE', False, 'Authorized Candidate change: ' + repr(changes)
    if changes and withheld and not actions:
        return None, False, 'Candidate change explicitly withheld'
    if changes or (actions and (unresolved or ('ACCEPT' in actions and withheld))):
        return None, True, 'Formal action has an unresolved condition or withholding'
    if len(set(actions)) > 1:
        return None, True, 'Conflicting whole-Gate actions'
    if actions:
        return actions[0], False, 'Explicit whole-Gate Candidate action'
    return None, unresolved, 'Unresolved decision act' if unresolved else 'No authorized Candidate action'


def normalize_decision(raw: str, *, interpretation: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """Interpret observed Human actions; Agent labels cannot create authority.

    Active Formal context is enforced by the unchanged Adapter/Port. The existing
    interpretation contract can explain/extract the result but cannot override
    raw action, target scope, negation, or revision meaning.
    """
    from .durable_decision import parse_request, DecisionContractRejected
    try:
        durable = parse_request(raw)
    except DecisionContractRejected as exc:
        return {'status': 'INVALID_DURABLE_DECISION', 'normalized_decision': None,
                'raw_human_input': raw, 'contract_error': str(exc),
                'action': 'CORRECT_DURABLE_DECISION_CONTRACT',
                'product_claim_authority_granted': False}
    decision, ambiguous, reason = _decision_action('ACCEPT' if durable is not None else raw)
    if durable is not None and durable['decision_type'] in {'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'}:
        decision, reason = 'GOVERNANCE', 'EXPLICIT_TYPED_HUMAN_GOVERNANCE_NOT_GATE_ACCEPT'
    if decision is None:
        status = 'REQUIRES_DECISION_CLARIFICATION' if ambiguous else 'NO_FORMAL_DECISION'
        return {'status': status,
                'action': 'REQUEST_HUMAN_DECISION_CLARIFICATION' if ambiguous else 'CONTINUE_PRODUCT_DISCUSSION',
                'classification': 'LEGITIMATE_HUMAN_DECISION_CLARIFICATION' if ambiguous else 'PRODUCT_FEEDBACK',
                'raw_human_input': raw, 'normalized_decision': None,
                'agent_interpretation': deepcopy(interpretation)}
    supplied = deepcopy(dict(interpretation or {}))
    if set(supplied) - {'normalized_decision', 'revision_payload', 'reason'}:
        raise HumanDecisionRejected('DECISION_INTERPRETATION_FIELDS_INVALID')
    if supplied.get('normalized_decision', decision) != decision:
        raise HumanDecisionRejected('NORMALIZATION_DISAGREES_WITH_HUMAN_INPUT')
    revision = supplied.get('revision_payload', raw if decision == 'REVISE' else None)
    if decision != 'REVISE' and revision is not None:
        raise HumanDecisionRejected('REVISION_NOT_ALLOWED_FOR_DECISION')
    # Extraction is allowed; an expanded paraphrase never becomes Human authority.
    if decision == 'REVISE' and (not isinstance(revision, str) or not revision.strip() or revision not in raw):
        raise HumanDecisionRejected('AGENT_REVISION_AUTHORITY_EXPANSION_REJECTED')
    supplied.setdefault('reason', reason)
    return {**({'durable_decision_request': durable} if durable is not None else {}),
            'status': 'NORMALIZED', 'raw_human_input': raw, 'normalized_decision': decision,
            'revision_payload': revision, 'agent_interpretation': supplied,
            'normalizer': 'CANDIDATE_ACTION_SEMANTICS_V1',
            'interpretation_authority_basis': 'AGENT_INFERENCE',
            'human_authority_source': 'OBSERVED_RAW_USER_TURN',
            'product_claim_authority_granted': False}

@dataclass(frozen=True)
class HumanDecisionEnvelope:
    payload_json: str
    envelope_hash: str
    _port: Any
    _seal: object

    def descriptor(self) -> dict[str, Any]:
        return json.loads(self.payload_json)


class HumanDecisionPort:
    @staticmethod
    def assess_session_binding_consumption(proposal, candidate):
        """Fresh applicability read; no observation, window, receipt or submission."""
        from aipe_vnext_m2.production.binding_continuity import paths, read, preserved
        from aipe_vnext_m2.production.role_authority import require
        workspace, _ = paths(proposal)
        preserved(proposal)
        session=read(proposal['session_ref'])
        require(session['workspace'] == str(workspace) and
                session['candidate_id'] == candidate['candidate_id'] and
                session['product_session_id'] == proposal['product_session_id'] and
                session['production_binding_hash'] == proposal['old_binding']['binding_hash'],
                'HUMAN_SUBJECT_DRIFT')
        # Full Candidate bytes, accepted Decision/support and receipt provenance
        # are re-read by their original owners. Tool-only changes cannot alter them.
        from aipe_vnext_m2.gates.contracts import canonical_hash
        require(canonical_hash(candidate['decisions']) == proposal['decision_hash'], 'HUMAN_SUBJECT_DRIFT')
        from aipe_vnext_m2.production.binding_continuity import historical_owner_audit
        history=historical_owner_audit(proposal)
        return {'owner':'gates.HumanDecisionPort','session_ref':proposal['session_ref'],
                'decision_hash':proposal['decision_hash'],'history':history,'current_window_inherited':False,
                'new_Human_observation':False,'applicability':'UNCHANGED_TOOL_ONLY_SOURCE'}

    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime
        self.root = runtime.workspace / "human-decisions"
        self.session_path = self.root / "session.json"
        self._adapter: Any = None
        self._issuing: Any = None

    def _session(self) -> str:
        expected = {"candidate_id": self.runtime.candidate_id,
                    "workspace": str(self.runtime.workspace),
                    "production_binding_hash": self.runtime.production_binding.binding_hash}
        if self.session_path.exists():
            value = json.loads(self.session_path.read_text())
            ref=getattr(self.runtime,'binding_continuity_ref',None)
            if ref is not None:
                from aipe_vnext_m2.production.context_qualification import verify_binding_continuity
                relation=verify_binding_continuity(self.runtime.workspace,ref,'facts')
                expected['production_binding_hash']=relation['proposal']['old_binding']['binding_hash']
            if any(value.get(k) != v for k, v in expected.items()):
                raise HumanDecisionRejected("PRODUCT_SESSION_BINDING_MISMATCH")
        else:
            value = {**expected, "product_session_id": "PRODUCT_SESSION::" + uuid.uuid4().hex}
            _save(self.session_path, value)
        return value["product_session_id"]

    def require_no_pending_submission(self) -> None:
        from .recovery_guard import require_no_unresolved_formal_recovery
        require_no_unresolved_formal_recovery(self.runtime)

    def _binding(self, gate_id: str) -> dict[str, Any]:
        r = self.runtime
        gate = r.dispatcher.human_gates.load(gate_id)
        packet = r._packets.get(gate_id)
        snapshot = r.dispatcher.snapshots.load() or {}
        if (not gate or gate.get("status") != "OPEN" or not packet
                or snapshot.get("status") != "SUSPENDED" or snapshot.get("suspended_gate_ref") != gate_id):
            raise HumanDecisionRejected("NO_ACTIVE_FORMAL_DECISION_CONTEXT")
        if gate_id not in {"HG-Q1", "HG-Q2", "HG-Q3", "HG-Q4"}:
            raise HumanDecisionRejected("PRODUCT_GATE_NOT_OWNED_HERE")
        candidate = r.repository.read(r.candidate_id)
        ref = {k: candidate[k] for k in ("candidate_id", "candidate_version", "candidate_hash")}
        if packet.get("candidate_ref") != ref or gate.get("candidate_hashes") != {"candidate": candidate["candidate_hash"]}:
            raise HumanDecisionRejected("DECISION_CONTEXT_CANDIDATE_STALE")
        r._validate_product_projection(packet, candidate)
        return {"product_session_id": self._session(), "candidate_ref": ref,
                "gate_id": gate_id, "source_gate_revision": gate["revision"],
                "suspended_execution_id": gate["suspended_execution_id"],
                "packet_hash": packet["packet_hash"],
                "projection_id": packet["product_projection"]["projection_id"],
                "production_binding_hash": r.production_binding.binding_hash}

    def _prepare_context(self, gate_id: str, boundary: Mapping[str, Any]) -> dict[str, Any]:
        if getattr(self.runtime,'binding_continuity_ref',None) is not None:
            raise HumanDecisionRejected('CONTINUITY_HUMAN_WINDOW_DENIED')
        self.require_no_pending_submission()
        binding = self._binding(gate_id)
        if gate_id == "HG-Q3":
            from aipe_vnext_m2.production.q3_presentation import Q3PresentationOwner, runtime_identity
            presentation = boundary.get("q3_presentation")
            if presentation != runtime_identity(self.runtime, boundary.get("thread_id", "")):
                raise HumanDecisionRejected("Q3_PRESENTATION_BOUNDARY_REQUIRED")
            view = Q3PresentationOwner(self.runtime.workspace).observe(presentation)
            if view["state"] != "COMPLETED" or view.get("activation_state") != "NOT_STARTED":
                raise HumanDecisionRejected("Q3_PRESENTATION_ACK_REQUIRED")
        context = {**binding, "platform_boundary": deepcopy(dict(boundary)),
                   "opened_at": datetime.now(timezone.utc).isoformat(), "nonce": uuid.uuid4().hex}
        context["context_id"] = canonical_hash(context)
        return deepcopy(context)

    def _activate(self, gate_id: str, boundary: Mapping[str, Any], adapter: Any) -> dict[str, Any]:
        if gate_id == "HG-Q3":
            raise HumanDecisionRejected("Q3_PREPARED_PUBLICATION_REQUIRED")
        context = self._prepare_context(gate_id, boundary)
        self._adapter = adapter
        _save(self.root / "active.json", context)
        _save(self.root / "contexts" / (context["context_id"] + ".json"), context)
        return deepcopy(context)

    def active_context(self) -> dict[str, Any]:
        path = self.root / "active.json"
        if not path.exists():
            raise HumanDecisionRejected("NO_ACTIVE_FORMAL_DECISION_CONTEXT")
        value = json.loads(path.read_text())
        if canonical_hash({k: v for k, v in value.items() if k != "context_id"}) != value["context_id"]:
            raise HumanDecisionRejected("DECISION_CONTEXT_TAMPERED")
        binding = self._binding(value["gate_id"])
        if any(value.get(k) != v for k, v in binding.items()):
            raise HumanDecisionRejected("DECISION_CONTEXT_STALE")
        return value

    def _envelope(self, context: Mapping[str, Any], observed: Mapping[str, Any], trace: Mapping[str, Any], adapter: Any) -> HumanDecisionEnvelope:
        if self._adapter is not adapter or dict(context) != self.active_context():
            raise HumanDecisionRejected("DECISION_ADAPTER_CONTEXT_MISMATCH")
        value = {"schema_version": "AIPE_M2_HUMAN_DECISION_ENVELOPE_V1", "trust_model": TRUST_MODEL,
                 "decision_context": deepcopy(dict(context)), "observed_user_turn": deepcopy(dict(observed)),
                 "normalization_trace": deepcopy(dict(trace))}
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
        envelope = HumanDecisionEnvelope(raw, canonical_hash(value), self, _ENVELOPE_SEAL)
        _ENVELOPES[id(envelope)] = (weakref.ref(envelope), envelope.envelope_hash)
        return envelope

    def submit(self, envelope: HumanDecisionEnvelope) -> dict[str, Any]:
        if getattr(self.runtime,'binding_continuity_ref',None) is not None:
            raise HumanDecisionRejected('CONTINUITY_HUMAN_SUBMISSION_DENIED')
        from aipe_vnext_m2.kernel.authority_scope import deny_agent_human_submission
        deny_agent_human_submission()
        issued = _ENVELOPES.get(id(envelope))
        if (type(envelope) is not HumanDecisionEnvelope or envelope._seal is not _ENVELOPE_SEAL
                or envelope._port is not self or not issued or issued[0]() is not envelope
                or issued[1] != envelope.envelope_hash):
            raise HumanDecisionRejected("ELIGIBLE_OBSERVED_USER_TURN_REQUIRED")
        value = envelope.descriptor()
        if canonical_hash(value) != envelope.envelope_hash:
            raise HumanDecisionRejected("HUMAN_ENVELOPE_TAMPERED")
        self.root.mkdir(parents=True, exist_ok=True)
        # Serialize validation, durable reservation and transition across processes.
        with self._adapter._interaction_lock(), (self.root / ".submit.lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            return self._submit_locked(value, envelope.envelope_hash)

    def _check_consumed_order(self, context: Mapping[str, Any], observed: Mapping[str, Any]) -> None:
        path = self.root / "context-receipts" / (context["context_id"] + ".json")
        if not path.exists():
            return
        cursor = json.loads(path.read_text())
        # Legacy V1 receipts already point to the complete observed envelope.
        receipt = json.loads((self.root / "receipts" / (cursor["interaction_key"] + ".json")).read_text())
        newer = receipt["envelope"]["observed_user_turn"]
        if observed["ordering_identity"] < newer["ordering_identity"]:
            self._superseded(context, observed, newer, "CONSUMED_DECISION")

    def _superseded(self, context: Mapping[str, Any], older: Mapping[str, Any],
                    newer: Mapping[str, Any], source: str) -> None:
        value = {"status": "TEMPORALLY_SUPERSEDED", "decision_context": dict(context),
                 "older": dict(older), "newer": dict(newer), "source": source,
                 "older_normalization": normalize_decision(older["raw_human_input"]),
                 "newer_normalization": normalize_decision(newer["raw_human_input"])}
        path = self.root / "interaction-traces" / (canonical_hash(value) + ".json")
        if not path.exists():
            _save(path, value)
        raise HumanDecisionRejected("HUMAN_DECISION_TEMPORALLY_SUPERSEDED")

    def _submit_locked(self, value: dict[str, Any], envelope_hash: str) -> dict[str, Any]:
        context = value["decision_context"]
        observed = value["observed_user_turn"]
        key = canonical_hash({k: observed[k] for k in ("platform_origin", "thread_id", "interaction_id")})
        receipt_path = self.root / "receipts" / (key + ".json")
        context_receipt = self.root / "context-receipts" / (context["context_id"] + ".json")
        # Exact replay keeps its existing diagnostic without any trace or mutation.
        if receipt_path.exists() and json.loads(receipt_path.read_text()).get("envelope_hash") == envelope_hash:
            raise HumanDecisionRejected("HUMAN_DECISION_REPLAYED_OR_RECOVERY_REQUIRED")
        self.require_no_pending_submission()
        self._check_consumed_order(context, observed)
        if receipt_path.exists() or context_receipt.exists():
            raise HumanDecisionRejected("HUMAN_DECISION_REPLAYED_OR_RECOVERY_REQUIRED")
        if context != self.active_context() or self._adapter is None:
            raise HumanDecisionRejected("HUMAN_DECISION_CONTEXT_STALE")
        self._adapter._verify_observed(context, observed)
        trace = value["normalization_trace"]
        expected = normalize_decision(observed["raw_human_input"], interpretation=trace.get("agent_interpretation"))
        if trace != expected or trace["status"] != "NORMALIZED":
            raise HumanDecisionRejected("VALID_DECISION_SEMANTICS_REQUIRED")
        from .durable_decision import preflight_request, materialize
        durable = trace.get('durable_decision_request')
        project = preflight_request(self.runtime, durable, value) if durable is not None else None
        if durable is not None and durable['decision_type'] in {'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'}:
            from .governance_decision import commit
            self._issuing=value
            try:return commit(self,value,durable,project,receipt_path,key)
            finally:self._issuing=None
        if trace['normalized_decision']=='ACCEPT':
            from aipe_vnext_m2.production.execution_admission import admit,FinalAdmissionRejected
            try:admit(self.runtime,'HUMAN_ACCEPT_INPUT',envelope=value)
            except FinalAdmissionRejected as exc:
                _save(self.root/'interaction-traces'/('admission-'+envelope_hash+'.json'),{
                    'human_input':value,'formal_acceptance_committed':False,'progression_committed':False,
                    'admission':exc.result})
                raise
        receipt = {"status": "PROCESSING", "envelope_hash": envelope_hash, "envelope": value,
                   "recovery_policy": "FAIL_CLOSED_NO_AUTOMATIC_REISSUE"}
        _save(receipt_path, receipt)
        _save(context_receipt, {"interaction_key": key, "envelope_hash": envelope_hash,
                                "latest_consumed_human_interaction_order": observed["ordering_identity"]})
        self._issuing = value
        try:
            evidence = self.runtime._issue_observed_human_evidence(value, _port=self)
        finally:
            self._issuing = None
        receipt.update(status="EVIDENCE_ISSUED", canonical_human_evidence=evidence.descriptor())
        _save(receipt_path, receipt)
        self._applying_evidence = evidence
        try:
            result = self.runtime.apply_human_decision(evidence)
        except Exception as exc:
            from aipe_vnext_m2.production.execution_admission import FinalAdmissionRejected
            if isinstance(exc,FinalAdmissionRejected):
                receipt['progression']={'status':'BLOCKED','committed':False,'admission':exc.result}
                _save(receipt_path,receipt)
            raise
        finally:
            self._applying_evidence = None
        if durable is not None:
            result['durable_decision'] = materialize(durable, value, evidence.descriptor(),
                str(receipt_path.relative_to(self.runtime.workspace)), project)
        receipt.update(status="APPLIED", result=result)
        _save(receipt_path, receipt)
        return {**result, "human_decision_evidence": evidence.descriptor(),
                "human_decision_receipt": str(receipt_path)}
