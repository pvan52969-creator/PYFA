"""Batch 3 owner integration. All Human input is SYNTHETIC, never real validation."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from aipe_vnext_m2.production import human_risk as risk
from aipe_vnext_m2.production.validation import ValidatorProvider
from aipe_vnext_m2.production.validation_semantics import derived
from aipe_vnext_m2.production.validation_evidence import pin, read_record, subject
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.revalidation_scope import scope_for_role
from aipe_vnext_m2.production.validation_recovery import recovery_disposition, RECOVERY_BY_OUTCOME
from aipe_vnext_m2.inspection.current_issues import record_corrective, judge_closure, current_issue_view
from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
from aipe_vnext_m2.gates.durable_decision import GOVERNANCE_MARKER, MARKER, parse_request, DecisionContractRejected
from tests.m2.test_validation_semantics import ValidationIntegrationTests as Base, observation
from tests.m2.test_role_question import local_need


def expiry():return (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()


class RecoveryRiskTests(unittest.TestCase):
    for name in ('setUp','tearDown','request','provider','audit_role','switch_context'):
        locals()[name]=getattr(Base,name)

    def configured(self, *, role=None, edit=None, **kwargs):
        request=self.request(role,**kwargs).to_dict()
        path=Path(request['contract_ref']['ref']);value=json.loads(path.read_text())
        if edit:edit(value)
        path.write_text(json.dumps(value));request['contract_ref']=pin(path)
        return derived(request)

    def env(self,generation,effect='NONE'):
        (self.root/'environment.json').write_text(json.dumps({'external_effect':effect,
            'capabilities':['structured_observation'],'generation':generation}))

    def corrective(self, *, edit=None):
        failed=self.v.validate(self.configured(edit=edit),self.provider(observation(2,1))).to_dict()
        ref=failed['evidence_ref'];record=read_record(ref)
        corrective=self.v.handoff('CORRECTIVE',evidence_refs=[ref],findings=[record['evidence_id']],envelope=self.fx.envelope(self.v))
        corrective.write_text('production','app.txt','corrected',decision_need=local_need())
        linked=record_corrective(corrective,ref)
        validator=corrective.handoff('VALIDATION',evidence_refs=[linked])
        return ref,linked,validator

    def revalidation(self,v,f):
        request=self.request(v).to_dict();path=Path(request['contract_ref']['ref'])
        original=json.loads(Path(read_record(f)['payload']['request']['contract_ref']['ref']).read_text())
        original['subject']=subject(v);path.write_text(json.dumps(original));request['contract_ref']=pin(path)
        return derived(request)

    def accepted(self, *, severity='P2', edit=None, action='ACCEPT_RISK_AND_PROCEED'):
        failed=self.v.validate(self.configured(severity=severity,edit=edit),self.provider(observation(2,1))).to_dict()
        finding=failed['evidence_ref'];audit=self.audit_role(finding)
        proposal=risk.propose(audit,finding_ref=finding,boundary='CONTINUE_DESIGN',expires_at=expiry()).to_dict()
        payload=risk.risk_request(self.runtime,proposal['proposal_ref'],action)
        result=self.human(payload)
        return audit,finding,proposal,result['durable_decision']['decision_id']

    def human(self,payload):
        return self.fx.fx.decide(self.fx.s,self.fx.a,GOVERNANCE_MARKER+json.dumps(payload))

    def view(self,a,f,ident,boundary='CONTINUE_DESIGN'):
        return risk.acceptance_view(a,ident,boundary=boundary,finding_ref=f).to_dict()

    def test_A_local_delta_targeted_independent_closure(self):
        f,c,v=self.corrective();scope=scope_for_role(v)
        self.assertEqual('TARGETED',scope['selected_scope']);self.assertTrue(scope['definition_complete'])
        self.switch_context();passed=v.validate(self.revalidation(v,f),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        a=self.audit_role(passed['evidence_ref'],v)
        closure=judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=passed['evidence_ref'])
        view=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual([],view['current_open']);self.assertTrue(view['current_closed']);self.assertTrue(closure)

    def test_B_shared_owner_requires_dependency_coverage(self):
        def edit(c):
            p=c['governance'];p['path_contracts']['app.txt'].update(shared=True,authority=True,dependencies=['WorkingContext'])
            p['dependency_validation_sets']={'WorkingContext':['working-context-consistency']}
        f,c,v=self.corrective(edit=edit);scope=scope_for_role(v)
        self.assertEqual('AFFECTED_SCOPE',scope['selected_scope'])
        self.assertIn('working-context-consistency',scope['required_validation_sets'])
        self.switch_context()
        p=ValidatorProvider('missing-regression','SAME_MODEL_VALIDATION',lambda _:observation())
        bad=v.validate(self.revalidation(v,f),p).to_dict()
        self.assertEqual('INVALID_EVIDENCE',bad['unified_outcome']['outcome_code'])
        a=self.audit_role(bad['evidence_ref'],v)
        with self.assertRaises(AuthorityRejected):judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=bad['evidence_ref'])

    def test_C_material_boundary_requires_full(self):
        def edit(c):
            c['governance']['path_contracts']['app.txt'].update(schema=True,material=True)
            c['governance']['full_validation_sets']=['result-equals-one','full-contract-regression']
        f,c,v=self.corrective(edit=edit)
        self.assertEqual('FULL',scope_for_role(v)['selected_scope'])
        self.switch_context();passed=v.validate(self.revalidation(v,f),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertEqual('SUCCESS',passed['unified_outcome']['outcome_code'])
        a=self.audit_role(passed['evidence_ref'],v)
        self.assertTrue(judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=passed['evidence_ref']))

    def test_D_interruption_changed_environment_safe_new_attempt(self):
        first=self.v.validate(self.request(),self.provider({'runner_status':'INTERRUPTED'})).to_dict()
        self.env(2);second=self.v.validate(self.request(),self.provider()).to_dict()
        self.assertTrue(second['validation_started']);self.assertEqual('SUCCESS',second['unified_outcome']['outcome_code'])
        attempt=second['attempt'];self.assertEqual('HOST_RETRY_PERMITTED',attempt['recovery_disposition']['disposition'])
        self.assertNotEqual(first['attempt']['generation_id'],attempt['generation_id'])
        self.assertIn(first['evidence_ref'],attempt['prior_attempt_refs'])

    def test_E_uncertain_external_effect_blocks(self):
        self.v.validate(self.request(),self.provider({'runner_status':'INTERRUPTED'}))
        self.env(2,'UNKNOWN');second=self.v.validate(self.request(),self.provider()).to_dict()
        self.assertFalse(second['validation_started']);self.assertEqual(1,len(self.calls))
        self.assertFalse(second['attempt']['recovery_disposition']['runtime_resume'])

    def test_F_human_risk_keeps_open_outcome_and_gate_then_candidate_stales(self):
        before=deepcopy(self.fx.s.candidate);gate=deepcopy(self.fx.s.open_gate)
        a,f,p,ident=self.accepted();view=self.view(a,f,ident)
        self.assertEqual('RISK_ACCEPTED_FOR_PROGRESSION',view['status'],view)
        self.assertEqual('NEEDS_CORRECTIVE',view['validation_outcome']['outcome_code'])
        self.assertEqual(before,self.fx.s.candidate);self.assertEqual(gate,self.fx.s.open_gate)
        self.assertFalse(view['gate_accept']);self.assertFalse(view['execution_authorization'])
        both=risk.issue_risk_view(a,[(ident,'CONTINUE_DESIGN',f)]).to_dict()
        self.assertEqual(1,len(both['issues']['current_open']));self.assertFalse(both['issues']['current_closed'])
        self.assertFalse(self.view(a,f,ident,'RELEASE')['risk_accepted'])
        self.assertFalse(self.view(a,{'ref':f['ref'],'sha256':'0'*64},ident)['risk_accepted'])
        self.fx.fx.decide(self.fx.s,self.fx.a,'ACCEPT')
        self.assertNotEqual(before,self.fx.s.candidate);self.assertFalse(self.view(a,f,ident)['risk_accepted'])

    def test_G_P1_and_nonwaivable_constraints_cannot_be_accepted(self):
        a,f,p,ident=self.accepted(severity='P1')
        self.assertEqual('NOT_ELIGIBLE_NON_WAIVABLE',p['eligibility']['status'])
        self.assertFalse(self.view(a,f,ident)['risk_accepted'])

    def test_H_invalid_evidence_cannot_be_waived(self):
        a,f,p,ident=self.accepted()
        path=Path(f['ref']);path.write_bytes(path.read_bytes()+b' ')
        self.assertFalse(self.view(a,f,ident)['risk_accepted'])
        with self.assertRaises(AuthorityRejected):risk.propose(a,finding_ref=f,boundary='CONTINUE_DESIGN',expires_at=expiry())

    def test_I_unchanged_failure_stops_and_product_never_retries(self):
        self.v.validate(self.request(),self.provider({'runner_status':'INTERRUPTED'}))
        second=self.v.validate(self.request(),self.provider()).to_dict()
        self.assertFalse(second['validation_started']);self.assertEqual(1,len(self.calls))
        self.v.validate(self.request(finding='product'),self.provider(observation(2,1)))
        self.env(2);again=self.v.validate(self.request(finding='product'),self.provider()).to_dict()
        self.assertFalse(again['validation_started'])
        self.assertEqual('CORRECTIVE_REQUIRED',again['attempt']['recovery_disposition']['disposition'])

    def test_J_meta_depth_and_ordinary_review_are_distinct(self):
        root=self.v.validate(self.request(),self.provider()).to_dict()
        def meta(parent,finding):
            r=self.configured(finding=finding,edit=lambda c:c.update(meta_validation_parent=parent)).to_dict()
            r.update(validation_kind='META_VALIDATION',parent_validation_ref=parent)
            return self.v.validate(derived(r),self.provider()).to_dict()
        one=meta(root['evidence_ref'],'meta-1');self.assertTrue(one['validation_started'])
        two=meta(one['evidence_ref'],'meta-2');self.assertFalse(two['validation_started'])
        self.assertEqual('META_VALIDATION_DEPTH_EXCEEDED',two['attempt']['recovery_disposition']['reason'])
        self.switch_context();r=self.request(finding='normal-review').to_dict()
        r.update(validation_kind='INDEPENDENT_REVIEW',parent_validation_ref=one['evidence_ref'])
        ordinary=self.v.validate(derived(r),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertTrue(ordinary['validation_started']);self.assertEqual(1,ordinary['attempt']['validation_depth'])

    def test_fixture_corrective_new_definition_preserves_failure_lineage(self):
        old=self.v.validate(self.request(),self.provider(observation(1,2))).to_dict()
        self.assertEqual('VALIDATION_OWNED_CORRECTIVE',old['next_required_role'])
        revised=self.configured(edit=lambda c:c.update(validation_definition_revision=2)).to_dict()
        revised.update(validation_kind='CORRECTIVE_VALIDATION',parent_validation_ref=old['evidence_ref'])
        result=self.v.validate(derived(revised),self.provider()).to_dict()
        self.assertTrue(result['validation_started'],result)
        self.assertEqual('REVALIDATION_REQUIRED',result['attempt']['recovery_disposition']['disposition'])
        self.assertNotEqual(old['attempt']['generation_id'],result['attempt']['generation_id'])
        self.assertEqual(old['evidence_ref'],result['attempt']['parent_validation_ref'])
        self.assertEqual('VALIDATION_EXPECTATION_DEFECT',read_record(old['evidence_ref'])['payload']['failure_classification'])

    def test_capability_change_revalidates_without_product_corrective(self):
        first=self.v.validate(self.request(capabilities=('browser',)),self.provider()).to_dict()
        self.assertFalse(first['validation_started'])
        provider=ValidatorProvider('browser-ready','DETERMINISTIC_TESTS',lambda _:observation(),('structured_observation','browser'))
        result=self.v.validate(self.request(capabilities=('browser',)),provider).to_dict()
        self.assertTrue(result['validation_started'],result)
        self.assertEqual('REVALIDATION_REQUIRED',result['attempt']['recovery_disposition']['disposition'])

    def test_budget_human_one_more_exact_attempt_not_unlimited(self):
        for n in range(1,4):
            self.env(n);r=self.v.validate(self.request(),self.provider({'runner_status':'INTERRUPTED'})).to_dict()
            self.assertTrue(r['validation_started'],r)
        self.env(4);blocked=self.v.validate(self.request(),self.provider()).to_dict()
        self.assertFalse(blocked['validation_started'])
        request=self.request();provider=self.provider();payload=risk.retry_request(self.v,request,provider,expires_at=expiry())
        human=self.human(payload);ident=human['durable_decision']['decision_id']
        r=request.to_dict();r['retry_authorization_id']=ident
        extra=self.v.validate(derived(r),provider).to_dict();self.assertTrue(extra['validation_started'],extra)
        with self.assertRaisesRegex(AuthorityRejected,'RETRY_HUMAN_AUTHORIZATION_INVALID'):
            self.v.validate(derived(r),provider)

    def test_risk_supersession_projection_and_missing_receipt(self):
        a,f,p,ident=self.accepted()
        payload=risk.risk_request(self.runtime,p['proposal_ref'],'DO_NOT_ACCEPT',relation={'operation':'SUPERSEDE','supersedes_decision_id':ident,'predecessor_hash':next(r['decision_hash'] for r in risk.governance_decisions(self.runtime) if r['decision_id']==ident)})
        result=self.human(payload);new=result['durable_decision']['decision_id']
        self.assertFalse(self.view(a,f,ident)['risk_accepted']);self.assertEqual('DO_NOT_ACCEPT',self.view(a,f,new)['status'])
        active=read_active_decisions(workspace_root=self.runtime.workspace,candidate_id=self.runtime.candidate_id,
            production_binding=self.runtime.production_binding,runtime=self.runtime,
            review_context_id=self.fx.a.port.active_context()['context_id']).to_dict()
        self.assertEqual('COMPLETE',active['status'],active)
        self.assertFalse(active['active_decisions']);self.assertTrue(active['historical_governance_decisions'])
        Path(result['human_decision_receipt']).unlink()
        self.assertFalse(self.view(a,f,new)['risk_accepted'])

    def test_expiry_forgery_ordinary_payload_and_product_projection(self):
        a,f,p,ident=self.accepted()
        with patch.object(risk,'unexpired',return_value=False):self.assertFalse(self.view(a,f,ident)['risk_accepted'])
        self.assertFalse(self.view(a,f,'fabricated')['risk_accepted'])
        payload=risk.risk_request(self.runtime,p['proposal_ref'],'ACCEPT_RISK_AND_PROCEED')
        with self.assertRaises(DecisionContractRejected):parse_request(MARKER+json.dumps(payload))
        payload['decision_payload']['governance']['expires_at']='not-a-date'
        with self.assertRaises(DecisionContractRejected):parse_request(GOVERNANCE_MARKER+json.dumps(payload))
        with self.assertRaises(Exception):self.fx.a.port.submit({'risk_accepted':True})
        current=a._fresh()['decision_context']
        self.assertNotIn('RISK_ACCEPTANCE',json.dumps(current.get('active_decisions',[])))

    def test_mandatory_gate_and_current_scope_changes_invalidate_risk(self):
        def edit(c):c['governance']['risk']['mandatory_gates']=['HG-Q1']
        a,f,p,ident=self.accepted(edit=edit)
        self.assertIn('MANDATORY_HUMAN_GATE',p['eligibility']['violations'])
        self.assertFalse(self.view(a,f,ident)['risk_accepted'])

    def test_concurrent_validation_escalation_stales_risk(self):
        a,f,p,ident=self.accepted();self.assertTrue(self.view(a,f,ident)['risk_accepted'])
        self.switch_context()
        self.v.validate(self.request(severity='P1'),self.provider(observation(2,1),'SAME_MODEL_VALIDATION'))
        view=self.view(a,f,ident);self.assertFalse(view['risk_accepted'],view)

    def test_concurrent_subject_change_stales_risk(self):
        a,f,p,ident=self.accepted();self.assertTrue(self.view(a,f,ident)['risk_accepted'])
        (self.root/'code/app.txt').write_text('external concurrent subject drift')
        self.assertFalse(self.view(a,f,ident)['risk_accepted'])

    def test_corrective_and_convention_cannot_sign_risk(self):
        from tests.m2.test_role_question import need
        failed=self.v.validate(self.request(),self.provider(observation(2,1))).to_dict();f=failed['evidence_ref']
        record=read_record(f);c=self.v.handoff('CORRECTIVE',evidence_refs=[f],findings=[record['evidence_id']],envelope=self.fx.envelope(self.v))
        with c.activate():
            with self.assertRaisesRegex(AuthorityRejected,'HUMAN_AUTHORITY'):self.fx.a.port.submit(None)
        with self.assertRaisesRegex(AuthorityRejected,'AUDIT_RISK_PROPOSAL_REQUIRED'):
            risk.propose(c,finding_ref=f,boundary='CONTINUE_DESIGN',expires_at=expiry())
        self.fx.fx.knowledge(self.fx.s,'CONVENTION',claim={'key':'risk:/accept-local','value':'proceed'})
        question=c.classify(need(convention_key='risk:/accept-local',risk_acceptance=True))
        self.assertEqual('NEEDS_HUMAN_RISK_DECISION',question['action'])
        self.assertFalse(self.view(c,f,'convention-risk')['risk_accepted'])

    def test_changed_corrective_delta_cannot_reuse_revalidation_scope(self):
        f,c,v=self.corrective();request=self.revalidation(v,f);before=len(self.calls)
        (self.root/'code/app.txt').write_text('later corrective expansion')
        with self.assertRaises(AuthorityRejected):v.validate(request,self.provider())
        self.assertEqual(before,len(self.calls))

    def test_issue_closure_and_risk_view_are_separate_axes(self):
        a,f,p,ident=self.accepted();self.assertTrue(self.view(a,f,ident)['risk_accepted'])
        record=read_record(f)
        c=self.v.handoff('CORRECTIVE',evidence_refs=[f],findings=[record['evidence_id']],envelope=self.fx.envelope(self.v))
        c.write_text('production','app.txt','closed corrective',decision_need=local_need())
        linked=record_corrective(c,f);v=c.handoff('VALIDATION',evidence_refs=[linked])
        self.switch_context();passed=v.validate(self.revalidation(v,f),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        audit=self.audit_role(passed['evidence_ref'],v)
        judge_closure(audit,finding_ref=f,corrective_ref=linked,validation_ref=passed['evidence_ref'])
        view=risk.issue_risk_view(audit,[(ident,'CONTINUE_DESIGN',f)]).to_dict()
        self.assertFalse(view['issues']['current_open']);self.assertTrue(view['issues']['current_closed'])
        self.assertFalse(view['risk_dispositions'][0]['risk_accepted'])
        self.assertTrue(view['closure_axis_unchanged'])

    def test_two_pass_risk_view_rejects_change_during_consumption(self):
        a,f,p,ident=self.accepted();real=risk.snapshot;calls=[]
        def changing(*args,**kwargs):
            value=real(*args,**kwargs);calls.append(True)
            if len(calls)==1:(self.root/'code/app.txt').write_text('concurrent expansion during risk read')
            return value
        with patch.object(risk,'snapshot',side_effect=changing):
            self.assertFalse(self.view(a,f,ident)['risk_accepted'])

    def test_invalid_history_reconstruction_retains_bytes_new_generation(self):
        old=self.v.validate(self.request(),self.provider()).to_dict();ref=old['evidence_ref']
        path=Path(ref['ref']);raw=json.loads(path.read_text());body=json.loads(raw['claim'])
        body['payload']['claim_id']='tampered-with-original-identity';raw['claim']=json.dumps(body)
        bad=json.dumps(raw).encode();path.write_bytes(bad)
        r=self.request().to_dict();r['replaces_invalid_refs']=[ref]
        new=self.v.validate(derived(r),self.provider()).to_dict()
        self.assertTrue(new['validation_started'],new);self.assertEqual(bad,path.read_bytes())
        self.assertNotEqual(ref,new['evidence_ref']);self.assertNotEqual(old['attempt']['generation_id'],new['attempt']['generation_id'])
        self.assertTrue(new['attempt']['invalid_source_replacements'])
        self.assertNotEqual('COMPLETE',current_issue_view(self.root/'evidence',current_subject=subject(self.v)).to_dict()['status'])


class RecoveryPolicyTests(unittest.TestCase):
    def test_expiry_is_temporal_not_presence(self):
        self.assertTrue(risk.unexpired(expiry()))
        self.assertFalse(risk.unexpired((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()))
        self.assertFalse(risk.unexpired('2099-01-01T00:00:00'))

    def test_central_outcome_map_and_nonwaivable_dimensions(self):
        for out,expected in RECOVERY_BY_OUTCOME.items():
            result=recovery_disposition({'payload':{'unified_outcome':{'outcome_code':out},'failure_classification':None}},
                unchanged_subject=True,unchanged_contract=True,preconditions_ready=True,material_changed=False,
                environment_changed=False,effect_clear=True,attempts=0)
            self.assertEqual(expected,result['disposition'])
        base={'profile':{'constraints':[],'reversibility':'REVERSIBLE','blast_radius':'LOCAL','evidence_confidence':'VERIFIED'},
            'severity':'P2','failure_classification':'PRODUCT_BEHAVIOR_FAILURE','decision_conflict':False,'mandatory_gates':[]}
        self.assertEqual('ELIGIBLE',risk.eligibility(base)['status'])
        for constraint in risk.NON_WAIVABLE:
            v=deepcopy(base);v['profile']['constraints']=[constraint]
            self.assertEqual('NOT_ELIGIBLE_NON_WAIVABLE',risk.eligibility(v)['status'])
        for failure in ('AUTHORITY_PRECONDITION_FAILURE','EVIDENCE_INTEGRITY_FAILURE'):
            self.assertEqual('NOT_ELIGIBLE_NON_WAIVABLE',risk.eligibility({**base,'failure_classification':failure})['status'])
        v=deepcopy(base);v['profile']['blast_radius']='SHARED'
        self.assertEqual('REQUIRES_HIGHER_VALIDATION_SCOPE',risk.eligibility(v)['status'])

if __name__=='__main__':unittest.main()
