"""Canonical final effect admission over existing WorkingContext/Role/Evidence owners.

Bindings locate existing owners, not issue/risk truth. No replay or resume state.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import json
from pathlib import Path
from .role_authority import require, _subject_files, AuthorityRejected
from .validation_evidence import subject, stable_records, read_record, read_ref
from aipe_vnext_m2.gates.contracts import canonical_hash

_ACTIVE=ContextVar('e2_session_effect',default=None)
_FORMAL=ContextVar('e2_formal_transition',default=None)
_INSPECTING=ContextVar('e2_final_admission_read',default=None)
_RECOVERING=ContextVar('e2_final_recovery_read',default=None)
_SCOPED_SOURCE_EFFECT=ContextVar('e2_scoped_source_continuation',default=None)
_STAGE_OBSERVATION=ContextVar('e2_postcommit_stage_observation',default=None)


def before_recovery_commit(repository,candidate_id,*,artifact_identity,commit_id):
    """Revalidate the exact existing transaction and current policy, never resume it."""
    deny_scoped_candidate_effect()
    runtime=_runtime(repository)
    if runtime is None:return
    require(runtime.candidate_id==candidate_id,'E2_RECOVERY_CANDIDATE_MISMATCH')
    observed=repository.observe_recovery(candidate_id)
    require(not observed['blockers'] and len(observed['pending'])==1,'E2_RECOVERY_TRANSACTION_INVALID')
    row=observed['pending'][0]
    require(row['state'] in {'STAGED_COMPLETE','PROMOTED_NOT_CURRENT'} and
        row['identity']==artifact_identity and row['receipt']['commit_id']==commit_id,'E2_RECOVERY_TRANSACTION_MISMATCH')
    closure=repository._validate_recovery_closure(candidate_id,row['version'],Path(row['ref']))
    require(closure['delta']['producer_identity']=='AGENT_LED_PRODUCT_COMPLETION' and
        closure['delta'].get('maturity_transition')=={'from':'DIRECTION_ACCEPTED','to':'FULL_PRODUCT_CANDIDATE',
            'authorization':'FORMAL_COMPLETION_RECEIPT'},'E2_RECOVERY_NOT_Q2_COMPLETION')
    predecessor=repository.read(candidate_id,row['version']-1)
    expected={k:predecessor[k] for k in ('candidate_id','candidate_version','candidate_hash')}
    require(repository.read(candidate_id)==predecessor,'E2_RECOVERY_PREDECESSOR_CHANGED')
    token=_RECOVERING.set((runtime,expected,row))
    try:return admit(runtime,'Q2_RECOVERY_CURRENT_COMMIT',expected_candidate=expected)
    finally:_RECOVERING.reset(token)


def admission_pending_recovery(workspace,candidate_id,observed):
    """Recognize only this verified continuation's own pending transaction.

    Ordinary inspection still reports recovery required. This is not permission
    to progress: all remaining current-facts checks run against the predecessor.
    """
    context=_RECOVERING.get()
    if context is None:return None
    runtime,expected,row=context
    if runtime.workspace!=Path(workspace) or runtime.candidate_id!=candidate_id:return None
    require(observed['integrity']=='VERIFIED' and not observed['blockers'] and
        observed['pending']==[row] and observed['current_version']==expected['candidate_version'],
        'E2_RECOVERY_INSPECTION_CHANGED')
    require({k:runtime.repository.read(candidate_id)[k] for k in expected}==expected,
        'E2_RECOVERY_PREDECESSOR_CHANGED')
    return Path(row['ref'])


class FinalAdmissionRejected(AuthorityRejected):
    def __init__(self, result):
        self.result=result
        super().__init__('E2_FINAL_ADMISSION_DENIED:'+','.join(result['reason_codes']))


def _runtime(repository):
    owner=getattr(repository,'_formal_runtime',lambda:None)()
    if owner is not None:
        from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
        require(type(owner) is FormalProductGateRuntime and owner.repository is repository,
            'E2_FINAL_RUNTIME_BINDING_INVALID')
        return owner
    path=repository.root.parent/'human-decisions/working.json'
    require(not path.exists() or not json.loads(path.read_text()).get('e2_role_bindings'),
        'E2_FINAL_LIVE_RUNTIME_REQUIRED')
    return None


@contextmanager
def formal_transition(runtime,evidence):
    from aipe_vnext_m2.gates.formal import FormalHumanDecisionEvidence, FormalGateRejected, _ISSUED, _EVIDENCE_SEAL
    issued=_ISSUED.get(id(evidence))
    if not (type(evidence) is FormalHumanDecisionEvidence and evidence._runtime is runtime
        and evidence._seal is _EVIDENCE_SEAL and issued and issued[0]() is evidence
        and issued[1]==evidence.evidence_hash):
        raise FormalGateRejected('UNTRUSTED_FORMAL_HUMAN_EVIDENCE')
    token=_FORMAL.set((runtime,evidence))
    try:yield
    finally:_FORMAL.reset(token)


def admission_pending_receipt(workspace,path,receipt):
    """Only this live owner's exact in-flight input is excluded from prior authority.

    It remains EVIDENCE_ISSUED, not APPLIED, and contributes no Decision fact.
    Ordinary inspection, Validation and later sessions retain fail-closed semantics.
    """
    context=_INSPECTING.get()
    if context is None:return False
    runtime,evidence=context
    if runtime.workspace!=Path(workspace):return False
    envelope=evidence.human_decision;observed=envelope['observed_user_turn'];decision=envelope['decision_context']
    key=canonical_hash({k:observed[k] for k in ('platform_origin','thread_id','interaction_id')})
    if Path(path)!=runtime.human_decision_port.root/'receipts'/(key+'.json'):return False
    require(getattr(runtime.human_decision_port,'_applying_evidence',None) is evidence
        and receipt.get('status')=='EVIDENCE_ISSUED' and receipt.get('canonical_human_evidence')==evidence.descriptor()
        and receipt.get('envelope')==envelope and receipt.get('envelope_hash')==canonical_hash(envelope),
        'E2_INFLIGHT_HUMAN_TRANSACTION_INVALID')
    gate=runtime.dispatcher.human_gates.load(evidence.gate_id)
    journal=runtime.dispatcher.human_gate_commits.load(evidence.gate_id,decision['source_gate_revision'])
    require(gate and gate['status']=='CLOSED' and gate['revision']==decision['source_gate_revision']+1
        and gate['suspended_execution_id']==decision['suspended_execution_id']
        and journal and journal['status']=='COMMITTED' and journal['commit_id']==evidence.commit_id
        and canonical_hash(journal['response'])==evidence.response_hash
        and runtime.dispatcher.human_responses.load(evidence.response_id)==journal['response'],
        'E2_FORMAL_GATE_TRANSITION_STALE')
    from .codex_decision import CodexHumanDecisionAdapter
    reader=CodexHumanDecisionAdapter._for_retained_boundary(runtime,decision['platform_boundary'])
    require(sum(turn==observed for turn in reader._extract_observations(decision))==1,
        'E2_FORMAL_HUMAN_PROVENANCE_INVALID')
    return True


def admit(runtime,operation,*,expected_candidate=None,envelope=None):
    """Fresh derived policy; returned diagnostics are never a commit capability."""
    from datetime import datetime,timezone
    transition=_FORMAL.get()
    transition=transition if transition and transition[0] is runtime else None
    if transition and transition[1].outcome!='ACCEPT':transition=None
    if transition:envelope=transition[1].human_decision
    candidate=runtime.repository.read(runtime.candidate_id)
    ref={k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
    result={'permitted':False,'operation':operation,'boundary':'CONTINUE_DESIGN','current_candidate':ref,
        'transition':None,'reason_codes':[],'evaluated_at':datetime.now(timezone.utc).isoformat(),
        'execution_authorization':False,'facts':None}
    token=_INSPECTING.set(transition)
    try:
        from .progression import WorkingContext
        if not WorkingContext(runtime).load().get('e2_role_bindings'):
            result.update(permitted=True,facts=current_facts(runtime,'CONTINUE_DESIGN'),
                scope='NO_E2_SCOPE_EXISTING_OWNER_CONTRACTS')
            return result
        live=list(getattr(runtime,'_e2_live_roles',{}).values())
        opt_in=[role for role in live if role.descriptor().get('context_admission')]
        if opt_in and envelope is None:
            from .validation_evidence import platform_provenance
            for role in opt_in:role._fresh()
            result['execution_provenance']=[platform_provenance(role) for role in opt_in]
        else:
            adapter=runtime._codex_decision_adapter
            require(adapter is not None,'E2_CURRENT_EXECUTION_PROVENANCE_REQUIRED')
            _,source=adapter._read()
            result['execution_provenance']={k:source[0]['payload'].get(k) for k in
                ('id','session_id','thread_source','originator')}
        if envelope is not None:
            context=envelope['decision_context'];expected_candidate=context['candidate_ref']
            result['transition']={'gate_id':context['gate_id'],'source_revision':context['source_gate_revision'],
                'context_id':context['context_id'],'human_input_hash':canonical_hash(envelope),
                'provenance':context['platform_boundary'],'intent':'FORMAL_ACCEPT'}
            gate=runtime.dispatcher.human_gates.load(context['gate_id'])
            require(gate and gate['revision']==context['source_gate_revision']+(1 if transition else 0)
                and gate['status']==('CLOSED' if transition else 'OPEN')
                and gate['suspended_execution_id']==context['suspended_execution_id'], 'E2_FORMAL_GATE_TRANSITION_STALE')
        result['facts']=current_facts(runtime,'CONTINUE_DESIGN',expected_candidate=expected_candidate,
            human_resolution=envelope is not None)
        after=runtime.repository.read(runtime.candidate_id)
        require({k:after[k] for k in ref}==ref,'E2_EXECUTION_CANDIDATE_DRIFT')
        if envelope is not None:
            require(runtime.dispatcher.human_gates.load(context['gate_id'])==gate,
                'E2_FORMAL_GATE_CHANGED_DURING_ADMISSION')
        result.update(permitted=True,generation=canonical_hash(result['facts']))
        return result
    except (ValueError,KeyError,TypeError,OSError) as exc:
        result['reason_codes']=[str(exc)]
        raise FinalAdmissionRejected(result) from exc
    finally:_INSPECTING.reset(token)


def bind_workflow(working, roots, protected):
    """Trusted Requirement entry binds its owned artifact to this Session boundary."""
    from .progression import _CONTROL_ISSUER
    runtime=working.runtime;state=working.load();candidate=runtime.repository.read(runtime.candidate_id)
    ref={k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
    boundaries=['CONTINUE_DESIGN'];policy_refs=[]
    from .validation_evidence import pin
    for root in protected:
        path=Path(root)/'session-execution.json'
        if not path.exists():continue
        pinned=pin(path);policy=json.loads(read_ref(pinned))
        require(policy['candidate_ref']==ref and policy['production_root']==roots['production'], 'EXECUTION_SCOPE_POLICY_INVALID')
        require(set(policy['boundaries'])<={'CONTINUE_DESIGN'}, 'EXECUTION_BOUNDARY_UNSUPPORTED')
        boundaries=policy['boundaries'];policy_refs.append(pinned)
    binding={'roots':roots,'candidate_ref':ref,'boundaries':boundaries,'policy_refs':policy_refs}
    bindings=state.get('e2_role_bindings',{})
    require(roots['production'] not in bindings or roots['production'] in getattr(runtime,'_e2_live_roles',{}),
        'E2_RETAINED_SCOPE_REQUIRES_LIVE_ROLE_LINEAGE')
    previous=bindings.get(roots['production'])
    require(not previous or (previous['roots']==roots and
        (previous['candidate_ref']!=ref or (previous['boundaries']==boundaries and previous['policy_refs']==policy_refs))),
        'E2_EXECUTION_SCOPE_REBIND_DENIED')
    changed=bindings.get(roots['production'])!=binding
    if changed:
        state['e2_role_bindings']={**bindings,roots['production']:binding};working.save(state,_control_issuer=_CONTROL_ISSUER)
    return changed


def retain_role(role):
    runtime=role._working.runtime;d=role.descriptor()
    roles=getattr(runtime,'_e2_live_roles',{})
    runtime._e2_live_roles={**roles,d['domain_roots']['production']:role}


def current_facts(runtime,boundary,*,expected_candidate=None,after_commit=False,human_resolution=False,scope_role=None):
    from .progression import WorkingContext, active_gate
    from .decision_question import unresolved_obligations
    from .human_risk import governance_decisions, acceptance_view, progression_blocking_set
    from aipe_vnext_m2.inspection.current_issues import current_issue_view
    from aipe_vnext_m2.inspection.runtime import inspect_runtime_authority
    candidate=runtime.repository.read(runtime.candidate_id)
    ref={k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
    if expected_candidate is not None:require(ref==expected_candidate,'E2_EXECUTION_CANDIDATE_DRIFT')
    working=WorkingContext(runtime);bindings=working.load().get('e2_role_bindings',{})
    if not bindings:return {'candidate':ref,'bindings':{},'scopes':[]}
    snapshot=working.execution_snapshot(consumer='VALIDATION')
    decision=snapshot['decision_context']
    require(decision['status']=='COMPLETE' and not decision['unresolved_decisions'],'E2_DECISION_AUTHORITY_NOT_READY')
    inspection=inspect_runtime_authority(workspace_root=runtime.workspace,candidate_id=runtime.candidate_id,
        production_binding=runtime.production_binding,runtime=runtime).to_dict()
    require(inspection['authority_data_integrity']=='COMPLETE','E2_RUNTIME_AUTHORITY_NOT_READY')
    require(human_resolution or not active_gate(runtime),'E2_MANDATORY_GATE_OPEN')
    rows=governance_decisions(runtime);scopes=[]
    selected=_selected_scope_roots(scope_role,bindings,boundary,runtime) if scope_role is not None else set(bindings)
    for root,binding in sorted(bindings.items()):
        if root not in selected:continue
        for pinned in binding['policy_refs']:read_ref(pinned)
        if boundary not in binding['boundaries']:continue
        role=(scope_role if scope_role is not None and
            scope_role.descriptor()['domain_roots']['production']==root else
            getattr(runtime,'_e2_live_roles',{}).get(root))
        require(role is not None,'E2_ROLE_BINDING_REQUIRES_TRUSTED_REENTRY')
        d=role.descriptor()
        if d.get('context_admission'):
            from .context_qualification import effect_floor
            role._fresh();effect_floor(role)
        require(d['domain_roots']==binding['roots'] and d['candidate_ref']==binding['candidate_ref'], 'E2_ROLE_SCOPE_DRIFT')
        require(after_commit or d['candidate_ref']==ref,'E2_ROLE_CANDIDATE_STALE')
        require(d['subject_files']==_subject_files(root),'E2_SUBJECT_SCOPE_DRIFT')
        require(human_resolution or not unresolved_obligations(role,snapshot),'E2_UNRESOLVED_HUMAN_OBLIGATION')
        expected=subject(role);evidence=d['domain_roots']['evidence']
        records,invalid,generation=stable_records(evidence,context_owner=working if d.get('context_admission') else None)
        require(not invalid,'E2_INVALID_EVIDENCE')
        applicable=[v for v in records if v['kind']=='VALIDATION_RESULT' and v['subject']==expected]
        require(not any(v['payload'].get('attempt',{}).get('environment',{}).get('external_effect')=='UNKNOWN'
            for v in applicable),'E2_UNKNOWN_EXTERNAL_EFFECT')
        latest={}
        for v in sorted(applicable,key=lambda v:(v['created_at'],v['ordering_id'])):
            latest[v['payload']['claim_id']]=v
        require(not any(v['payload']['unified_outcome']['outcome_code'] not in {'SUCCESS','SUCCESS_WITH_CONCERNS','NEEDS_CORRECTIVE'}
            for v in latest.values()),'E2_VALIDATION_RECOVERY_OR_EVIDENCE_REQUIRED')
        issues=current_issue_view(evidence,current_subject=expected,context_owner=working if d.get('context_admission') else None).to_dict()
        require(issues['status']=='COMPLETE','E2_INVALID_CLOSURE_EVIDENCE')
        # A corrected artifact cannot shed its failed predecessor without scoped closure.
        for record in records:
            if record['kind']=='CORRECTIVE_LINK' and record['subject']==expected:
                require(any(record['source_ref'] in item['corrective_refs'] for item in issues['current_closed']),
                    'E2_REQUIRED_REVALIDATION_CLOSURE_MISSING')
        require(human_resolution or bool(applicable),'E2_CURRENT_VALIDATION_EVIDENCE_REQUIRED')
        blocked=progression_blocking_set(issues,records,expected,boundary,None)
        require(not any('UNKNOWN_EXTERNAL_EFFECT' in b['reasons'] for b in blocked['blockers']), 'E2_UNKNOWN_EXTERNAL_EFFECT')
        accepted=[];accepted_findings=[]
        for item in blocked['applicable_open']:
            finding=item['source_refs'][-1]
            reasons=next((b['reasons'] for b in blocked['blockers'] if b.get('source_ref')==finding),[])
            require(not set(reasons)-{'OTHER_OPEN_RISK_NOT_ACCEPTED'},'E2_NON_WAIVABLE_CURRENT_ISSUE')
            if not after_commit:
                matches=[row for row in rows if row['decision_type']=='RISK_ACCEPTANCE' and
                    acceptance_view(role,row['decision_id'],boundary=boundary,finding_ref=finding).to_dict().get('progression_permitted')]
                require(bool(matches),'E2_RISK_ACCEPTANCE_REQUIRED_OR_STALE')
                accepted.extend(row['event_hash'] for row in matches)
                accepted_findings.append(finding)
        require(not any('UNKNOWN_EXTERNAL_EFFECT' in b['reasons'] for b in blocked['blockers']), 'E2_UNKNOWN_EXTERNAL_EFFECT')
        protection=[]
        from .human_risk import local_protection
        policies=[json.loads(read_ref(pinned)) for pinned in binding['policy_refs']]
        if after_commit and any('governance_projection' in policy for policy in policies):
            effect=_ACTIVE.get()
            require(effect is not None and effect.runtime is runtime and effect.committed,
                'E2_CONSUMED_OWNER_EFFECT_REQUIRED')
            prior=effect.consumed_facts()
            previous=next((row for row in prior['scopes'] if row['scope']==root),None)
            require(previous is not None and previous['subject']==expected and
                previous['generation']==generation and previous['issues']==issues,
                'E2_CONSUMED_SCOPE_FACTS_CHANGED')
            # This is the original owner's fixed final precommit observation,
            # checked against fresh canonical readers for this consumed effect.
            # It is never a new Role admission or an action capability.
            protection=previous['local_protection']
            for local in protection:
                for pinned in local['source_refs']:read_ref(pinned)
        else:
            for policy in policies:
                if 'governance_projection' not in policy:continue
                local=local_protection(role,policy,boundary=boundary,records=records,issues=issues,
                    accepted_findings=accepted_findings)
                require(not local['missing_obligations'],'E2_LOCAL_PROTECTION_INCOMPLETE:'+','.join(local['missing_obligations']))
                protection.append(local)
        require(stable_records(evidence,context_owner=working if d.get('context_admission') else None)[2]==generation,
            'E2_EVIDENCE_CHANGED_DURING_ADMISSION')
        scopes.append({'scope':root,'subject':expected,'issues':issues,'generation':generation,
            'accepted':accepted,'local_protection':protection})
    # Dependencies are exact bound owner scopes. Unknown/unbound dependencies
    # cannot disappear when a cache or a projection is lost.
    observed={row['scope']:row for row in scopes}
    for row in scopes:
        for local in row['local_protection']:
            require(all(dep in observed for dep in local['shared_dependencies']),
                'E2_SHARED_DEPENDENCY_NOT_CURRENTLY_ADMITTED')
            local['shared_dependency_sources']=[{'scope':dep,'subject':observed[dep]['subject'],
                'generation':observed[dep]['generation']} for dep in local['shared_dependencies']]
            local['strict_exit_supported']=not local['missing_obligations']
    require(working.load().get('e2_role_bindings',{})==bindings,'E2_EXECUTION_BINDING_CHANGED_DURING_ADMISSION')
    return {'candidate':ref,'bindings':bindings,'scopes':scopes,
        'governance':[{'hash':row['event_hash'],'payload':row['decision_payload'],'status':row['status']} for row in rows]}


def _selected_scope_roots(role,bindings,boundary,runtime):
    from .role_authority import RoleExecution
    require(type(role) is RoleExecution and role._working.runtime is runtime,'ISSUED_CURRENT_SCOPE_ROLE_REQUIRED')
    role._fresh();d=role.descriptor();root=d['domain_roots']['production']
    require(root in bindings and bindings[root]['roots']==d['domain_roots'] and
        bindings[root]['candidate_ref']==d['candidate_ref'],'SCOPED_ROLE_BINDING_MISMATCH')
    selected=set();pending=[root]
    while pending:
        scope=pending.pop()
        if scope in selected:continue
        require(scope in bindings and boundary in bindings[scope]['boundaries'],'SCOPED_DEPENDENCY_NOT_BOUND')
        selected.add(scope)
        for ref in bindings[scope]['policy_refs']:
            policy=json.loads(read_ref(ref));spec=policy.get('governance_projection')
            if spec is not None:
                require(spec['scope']==scope and isinstance(spec['shared_dependencies'],list),
                    'SCOPED_DEPENDENCY_CONTRACT_INVALID')
                require(all(isinstance(x,str) and x for x in spec['shared_dependencies']),
                    'SCOPED_DEPENDENCY_CONTRACT_INVALID')
                pending.extend(spec['shared_dependencies'])
    return selected


def admit_scoped_continuation(role):
    """Original owner admission for an issued Role's exact source continuation.

    Whole-Candidate Session/Host/repository effects continue using admit().
    This diagnostic is not a capability and cannot select a caller-supplied root.
    """
    from .role_authority import RoleExecution
    require(type(role) is RoleExecution,'ISSUED_CURRENT_SCOPE_ROLE_REQUIRED')
    runtime=role._working.runtime
    role.require_operation('write_production_code')
    expected=role.descriptor()['candidate_ref']
    from .validation_evidence import context_consumption
    with context_consumption(role):
        facts=current_facts(runtime,'CONTINUE_DESIGN',expected_candidate=expected,scope_role=role)
        role._fresh()
    return {'permitted':True,'facts':facts,'execution_authorization':False,
        'scope':role.descriptor()['domain_roots']['production'],'boundary':'SCOPED_SOURCE_CONTINUATION'}


@contextmanager
def scoped_continuation(role):
    """One bounded original Role source write; never a Session/Host effect."""
    require(_ACTIVE.get() is None and _SCOPED_SOURCE_EFFECT.get() is None,'NESTED_SCOPED_CONTINUATION_DENIED')
    admission=admit_scoped_continuation(role)
    effect={'role':role,'used':False};token=_SCOPED_SOURCE_EFFECT.set(effect)
    try:yield admission
    finally:_SCOPED_SOURCE_EFFECT.reset(token)


def scoped_source_write_check(role):
    effect=_SCOPED_SOURCE_EFFECT.get()
    if effect is None:return
    require(effect['role'] is role and not effect['used'],'SCOPED_CONTINUATION_ACTOR_OR_REUSE_INVALID')
    admit_scoped_continuation(role)


def scoped_source_write_completed(role):
    effect=_SCOPED_SOURCE_EFFECT.get()
    if effect is not None:
        require(effect['role'] is role,'SCOPED_CONTINUATION_ACTOR_INVALID')
        effect['used']=True


class SessionEffect:
    def __setattr__(self,name,value):
        if name in {'_commit_facts_text','_commit_receipt_text','_completion_ack_text'}:
            require(getattr(self,name,None) is None,'E2_CONSUMED_OBSERVATION_IMMUTABLE')
        object.__setattr__(self,name,value)

    def __init__(self,runtime):
        self.runtime=runtime;self.committed=False;self.facts=current_facts(runtime,'CONTINUE_DESIGN')
        self.expected=self.facts['candidate']

    def consumed_facts(self):
        require(self.committed and bool(getattr(self,'_commit_facts_text',None)) and
            bool(getattr(self,'_commit_receipt_text',None)),'E2_CONSUMED_OWNER_EFFECT_REQUIRED')
        receipt=json.loads(self._commit_receipt_text);facts=json.loads(self._commit_facts_text)
        require(self.runtime.repository.receipt(receipt['candidate_id'],receipt['candidate_version'])==receipt and
            receipt['candidate_id']==facts['candidate']['candidate_id'] and
            receipt['base_candidate_version']==facts['candidate']['candidate_version'] and
            self.expected=={k:receipt[k] for k in ('candidate_id','candidate_version','candidate_hash')},
            'E2_CONSUMED_RECEIPT_NOT_CURRENT')
        return facts

    def check(self):
        fresh=current_facts(self.runtime,'CONTINUE_DESIGN',expected_candidate=self.expected,after_commit=self.committed)
        if self.committed:
            prior=self.consumed_facts()
            # The one authorized commit already consumed the boundary. Post-commit
            # assessments may observe it but may not transfer acceptance to another effect.
            def safety(value):
                return {**value,'candidate':None,'scopes':[{**s,'accepted':[]} for s in value['scopes']]}
            require(safety(fresh)==safety(prior),'E2_FACTS_CHANGED_AFTER_COMMIT')
            from .human_risk import unexpired
            for row in fresh.get('governance',[]):
                if row['hash'] in [a for s in prior['scopes'] for a in s['accepted']]:
                    require(unexpired(row['payload']['governance']['expires_at']),'E2_RISK_ACCEPTANCE_EXPIRED')
        else:self.facts=fresh
        return fresh

    def before_commit(self,repository):
        if repository is not self.runtime.repository:return
        require(not self.committed,'E2_SECOND_EFFECT_REQUIRES_NEW_ADMISSION')
        self._commit_facts_text=json.dumps(self.check(),sort_keys=True)

    def after_commit(self,repository,receipt):
        if repository is not self.runtime.repository:return
        require(bool(getattr(self,'_commit_facts_text',None)),'E2_FINAL_PRECOMMIT_OBSERVATION_REQUIRED')
        self._commit_receipt_text=json.dumps(receipt,sort_keys=True)
        self.expected={k:receipt[k] for k in ('candidate_id','candidate_version','candidate_hash')};self.committed=True

    def host(self,host):
        owner=self
        class GuardedHost:
            def __call__(self,request):
                require(not owner.committed,'E2_SECOND_EFFECT_REQUIRES_NEW_ADMISSION')
                owner.check();result=host(request);owner.check();return result
            def __getattr__(self,name):
                require(not owner.committed or name=='assess_support','E2_SECOND_EFFECT_REQUIRES_NEW_ADMISSION')
                value=getattr(host,name)
                if not callable(value):return value
                def invoke(*args,**kw):
                    if owner.committed:
                        window=_STAGE_OBSERVATION.get()
                        require(window is not None and window['effect'] is owner and not window['used'] and not getattr(owner,'_stage_observation_used',False)
                            and name=='assess_support' and not kw and len(args)==1
                            and args[0] is window['request']
                            and canonical_hash(args[0])==window['input_hash'],
                            'E2_SECOND_EFFECT_REQUIRES_NEW_ADMISSION')
                        window['used']=True;owner._stage_observation_used=True
                    owner.check();result=value(*args,**kw);owner.check();return result
                return invoke
        return GuardedHost()


@contextmanager
def _stage_observation(runtime,request):
    """Original stage owner may assess the one committed definition, never write."""
    effect=_ACTIVE.get()
    if effect is None or not effect.committed:
        yield
        return
    require(effect.runtime is runtime and _STAGE_OBSERVATION.get() is None,
        'E2_STAGE_OBSERVATION_OWNER_INVALID')
    effect.consumed_facts();effect.check()
    from .stage_readiness import Q2_DIMENSIONS,Q3_DIMENSIONS
    dimensions={'HG-Q2':Q2_DIMENSIONS,'HG-Q3':Q3_DIMENSIONS}
    gate=request.get('gate_id');body={k:v for k,v in request.items() if k!='request_hash'}
    require(set(request)=={'review_kind','gate_id','candidate','working_context',
        'required_dimensions','instruction','request_hash'} and
        request['review_kind']=='STAGE_COMPLETENESS' and gate in dimensions and
        request['required_dimensions']==list(dimensions[gate]) and
        request['candidate']==runtime.repository.read(runtime.candidate_id) and
        request['request_hash']==canonical_hash(body),'E2_STAGE_OBSERVATION_INPUT_INVALID')
    window={'effect':effect,'request':request,'input_hash':canonical_hash(request),'used':False}
    token=_STAGE_OBSERVATION.set(window)
    try:yield
    finally:_STAGE_OBSERVATION.reset(token)


@contextmanager
def session_effect(runtime):
    require(_ACTIVE.get() is None and _SCOPED_SOURCE_EFFECT.get() is None,'NESTED_SESSION_EFFECT_DENIED')
    effect=SessionEffect(runtime);token=_ACTIVE.set(effect)
    try:yield effect
    finally:_ACTIVE.reset(token)


def check_effect(runtime,operation):
    deny_scoped_candidate_effect()
    effect=_ACTIVE.get()
    if effect and effect.runtime is runtime:
        require(not effect.committed,'E2_SECOND_EFFECT_REQUIRES_NEW_ADMISSION')
        return effect.check()
    return admit(runtime,operation)


def repository_effect(repository,operation):
    runtime=_runtime(repository)
    if runtime is not None:return check_effect(runtime,operation)


def before_candidate_commit(repository,current=None,delta=None):
    deny_scoped_candidate_effect()
    runtime=_runtime(repository)
    if runtime is not None and delta is not None:
        from .progression import WorkingContext
        if WorkingContext(runtime).load().get('e2_role_bindings') and delta['producer_identity']=='CANONICAL_FORMAL_GATE_RUNTIME':
            transition=_FORMAL.get()
            require(transition and transition[0] is runtime and transition[1].outcome=='ACCEPT'
                and {'ref_type':'GATE_EVIDENCE','ref_id':transition[1].evidence_id} in delta['trace_refs']
                and any(ref['ref_id']==transition[1].response_id for ref in delta['decision_additions']),
                'E2_FORMAL_COMMIT_INTENT_REQUIRED')
    effect=_ACTIVE.get()
    if effect and effect.runtime.repository is repository:
        effect.before_commit(repository)
    elif runtime is not None:
        expected={k:current[k] for k in ('candidate_id','candidate_version','candidate_hash')} if current else None
        admit(runtime,'CANDIDATE_COMMIT',expected_candidate=expected)


def _publish_completion_observations(runtime, output, receipt):
    """Original completion acknowledgment; cannot authorize another Candidate effect."""
    from aipe_vnext_m2.kernel.authority_scope import ACTIVE
    from aipe_vnext_m2.kernel.protected_paths import ShadowWriter, PathWritePolicy
    require(ACTIVE.get() is None and _SCOPED_SOURCE_EFFECT.get() is None, 'COMPLETION_ACK_ROLE_OR_SCOPE_FORBIDDEN')
    effect = _ACTIVE.get()
    require(effect is not None and effect.runtime is runtime and effect.committed,
        'COMPLETION_ACK_REQUIRES_CONSUMED_EFFECT')
    require(getattr(effect, '_completion_ack_text', None) is None, 'COMPLETION_ACK_ALREADY_CONSUMED')
    root = runtime.workspace / 'agent-output'
    require(root.resolve() == root and not root.is_symlink(), 'COMPLETION_ACK_PATH_ALIAS_FORBIDDEN')
    values = [('product-completion.json', output), ('completion-receipt.json', receipt)]
    bundle = json.dumps(values, sort_keys=True)
    def fresh():
        require(root.resolve() == root and not root.is_symlink() and
            all(not (root/name).is_symlink() and (root/name).resolve() == root/name for name,_ in values),
            'COMPLETION_ACK_PATH_ALIAS_FORBIDDEN')
        require(ACTIVE.get() is None and _SCOPED_SOURCE_EFFECT.get() is None and _ACTIVE.get() is effect,
            'COMPLETION_ACK_ACTOR_CHANGED')
        effect.check(); facts = effect.consumed_facts()
        commit = json.loads(effect._commit_receipt_text)
        delta = runtime.repository.load_delta(commit['candidate_id'], commit['delta_id'])
        require(delta['producer_identity'] == 'AGENT_LED_PRODUCT_COMPLETION' and
            delta['delta_hash'] == commit['delta_hash'], 'COMPLETION_ACK_DELTA_MISMATCH')
        require(output['schema_version'] == 'AIPE_M2_AGENT_PRODUCT_COMPLETION_OUTPUT_V1' and
            output['candidate_ref'] == facts['candidate'] and
            output['output_hash'] == canonical_hash({k:v for k,v in output.items() if k != 'output_hash'}) and
            {'ref_id': 'AGENT_OUTPUT::'+output['output_hash'], 'ref_type': 'AGENT_OUTPUT'} in delta['trace_refs'],
            'COMPLETION_ACK_OUTPUT_MISMATCH')
        require(receipt['schema_version'] == 'AIPE_M2_COMPLETION_RUN_RECEIPT_V1' and
            receipt['base_candidate_ref'] == facts['candidate'] and
            receipt['completed_candidate_ref'] == effect.expected and receipt['completion_authorized'] is True and
            receipt['candidate_commit_receipt_hash'] == commit['receipt_hash'] and
            receipt['delta_id'] == commit['delta_id'] and receipt['delta_hash'] == commit['delta_hash'] and
            receipt['guardrail_verdict_ref'] == commit['guardrail_verdict_ref'] and
            receipt['completion_receipt_hash'] == canonical_hash({k:v for k,v in receipt.items() if k != 'completion_receipt_hash'}),
            'COMPLETION_ACK_RECEIPT_MISMATCH')
        require(json.dumps(values, sort_keys=True) == bundle, 'COMPLETION_ACK_PAYLOAD_CHANGED')
    fresh()
    effect._completion_ack_text = bundle
    writer = ShadowWriter(root, PathWritePolicy.create((root,), ()))
    for name, value in values:
        path = root / name
        if path.exists():
            fresh(); require(json.loads(path.read_bytes()) == value, 'EXISTING_COMPLETION_EVIDENCE_MISMATCH')
        else:
            payload = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n'
            writer.write_text(Path(name), payload, before_commit=fresh, no_replace=True)
    fresh()


def deny_scoped_candidate_effect():
    require(_SCOPED_SOURCE_EFFECT.get() is None,'SCOPED_SOURCE_CONTINUATION_CANNOT_RUN_CANDIDATE_EFFECT')


def deny_consumed_candidate_write():
    effect=_ACTIVE.get()
    require(effect is None or not effect.committed,'E2_SECOND_EFFECT_REQUIRES_NEW_ADMISSION')


def after_candidate_commit(repository,receipt):
    effect=_ACTIVE.get()
    if effect:effect.after_commit(repository,receipt)


def retire_unstarted_scopes(runtime):
    """A committed Human Gate may retire an unused old-candidate work binding."""
    from .progression import WorkingContext, _CONTROL_ISSUER
    working=WorkingContext(runtime);state=working.load();bindings=state.get('e2_role_bindings',{})
    kept={}
    current=runtime.repository.read(runtime.candidate_id)
    ref={k:current[k] for k in ('candidate_id','candidate_version','candidate_hash')}
    for root,binding in bindings.items():
        records,invalid,_=stable_records(binding['roots']['evidence'])
        role=getattr(runtime,'_e2_live_roles',{}).get(root)
        questions=([*role.descriptor().get('inherited_obligations',[]), *(role.descriptor().get('handoff') or {}).get('open_questions',[])] if role else [None])
        if binding['candidate_ref']==ref or records or invalid or questions:kept[root]=binding
    if kept!=bindings:state['e2_role_bindings']=kept;working.save(state,_control_issuer=_CONTROL_ISSUER)
