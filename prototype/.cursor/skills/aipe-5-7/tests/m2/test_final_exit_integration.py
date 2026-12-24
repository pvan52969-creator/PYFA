"""Final Exit corrective integration; all Human/Host inputs are synthetic fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from tests.m2.test_recovery_risk import RecoveryRiskTests, expiry
from tests.m2.test_role_question import need,local_need
from tests.m2.test_validation_semantics import observation
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.validation_evidence import read_record,subject,pin
from aipe_vnext_m2.production.validation_semantics import derived
from aipe_vnext_m2.inspection.current_issues import record_corrective,judge_closure
from aipe_vnext_m2.production import human_risk as risk


class FinalExitTests(unittest.TestCase):
    for name in ('setUp','tearDown','request','provider','env','human','audit_role','switch_context','revalidation','configured'):
        locals()[name]=getattr(RecoveryRiskTests,name)

    def working_candidate(self):
        self.fx.fx.decide(self.fx.s,self.fx.a,'ACCEPT')
        (self.fx.protected/'validation-ownership.json').unlink()
        self.v=self.fx.validation()

    def advance(self, mutate=None):
        base=self.fx.fx.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']})
        calls=[]
        class Host:
            def __call__(self,request):
                calls.append('call')
                if mutate:mutate()
                return base(request)
            def __getattr__(self,name):
                value=getattr(base,name)
                if not callable(value):return value
                def invoke(*args,**kw):calls.append(name);return value(*args,**kw)
                return invoke
        before=deepcopy(self.fx.s.candidate);error=None;result=None
        try:result=self.fx.fx.request(self.fx.s,self.fx.a,host=Host())
        except Exception as exc:error=str(exc)
        return {'calls':calls,'before':before,'after':self.fx.s.candidate,'error':error,'result':result}

    def deny(self, value):
        self.assertTrue(value['error'],value);self.assertFalse(value['calls'],value)
        self.assertEqual(value['before'],value['after']);return value

    def test_01_unresolved_question_retry_and_unrelated_scope(self):
        q=self.v.classify(need(blocking=True))
        i=self.fx.implementation();i.write_text('production','app.txt','implementation',decision_need=local_need())
        e=i.emit('IMPLEMENTATION_EVIDENCE','Question remains unresolved')
        v=i.handoff('VALIDATION',evidence_refs=[e],open_questions=[q])
        for _ in range(2):
            r=v.validate(self.request(v),self.provider()).to_dict()
            self.assertFalse(r['validation_started']);self.assertNotEqual('SUCCESS',r['unified_outcome']['outcome_code'])
        self.assertFalse(self.calls)
        # A real different scoped Role question does not become a global obligation.
        other=self.fx.working.requirement_authority(production_root=self.root/'unrelated-code',
            draft_root=self.root/'unrelated-draft',evidence_root=self.root/'unrelated-evidence',protected_roots=[self.fx.protected])
        unrelated=other.classify(need(blocking=True))
        other_i=self.fx.implementation(other)
        other_i.write_text('production','app.txt','unrelated implementation',decision_need=local_need())
        own=other_i.emit('IMPLEMENTATION_EVIDENCE','Unrelated scope')
        unrelated_v=other_i.handoff('VALIDATION',evidence_refs=[own],open_questions=[q])
        r=unrelated_v.validate(self.request(unrelated_v,finding='other-claim'),self.provider()).to_dict()
        self.assertTrue(r['validation_started'],r)

    def test_02_human_resolution_independent_closure_final_session(self):
        statement='The approved product result must equal one.'
        requested=need(blocking=True,exact_statement=statement)
        question=self.v.classify(requested);self.assertEqual('MUST_ASK_HUMAN',question['action'])
        payload=self.fx.fx.payload(self.fx.s,self.fx.a);payload['decision_payload']['statement']=statement
        receipt=self.fx.fx.submit(self.fx.s,self.fx.a,payload)
        (self.fx.protected/'validation-ownership.json').unlink()
        i=self.fx.implementation();self.assertEqual('INHERIT_DURABLE_DECISION',i.classify(requested)['action'])
        i.write_text('production','app.txt','approved implementation',decision_need=requested)
        produced=i.emit('IMPLEMENTATION_EVIDENCE','Human-approved implementation')
        v=i.handoff('VALIDATION',evidence_refs=[produced],open_questions=[question]);self.v=v
        failed=v.validate(self.request(v,severity='P1'),self.provider(observation(2,1))).to_dict()
        f=failed['evidence_ref'];record=read_record(f)
        c=v.handoff('CORRECTIVE',evidence_refs=[f],findings=[record['evidence_id']],envelope=self.fx.envelope(v))
        c.write_text('production','app.txt','corrected implementation',decision_need=local_need())
        cr=record_corrective(c,f);v=c.handoff('VALIDATION',evidence_refs=[cr])
        self.switch_context();passed=v.validate(self.revalidation(v,f),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertEqual('SUCCESS',passed['unified_outcome']['outcome_code'],passed)
        self.assertEqual('INDEPENDENT_CONTEXT',passed['validator_provider']['independence_level'])
        a=self.audit_role(passed['evidence_ref'],v)
        closure=judge_closure(a,finding_ref=f,corrective_ref=cr,validation_ref=passed['evidence_ref'])
        self.runtime._codex_decision_adapter=self.fx.a
        progress=self.advance();self.assertIsNone(progress['error'],progress)
        self.assertTrue(progress['calls']);self.assertGreater(progress['after']['candidate_version'],progress['before']['candidate_version'])
        self.integration_evidence={'question':question,'human_decision':receipt,'finding':failed,'corrective':read_record(cr),
            'independent_validation':passed,'audit_closure':read_record(closure),'session':progress}

    def test_03_current_p1_blocks_actual_session(self):
        self.working_candidate();self.v.validate(self.request(severity='P1'),self.provider(observation(2,1)))
        result=self.deny(self.advance());self.assertIn('E2_NON_WAIVABLE',result['error'])

    def test_04_unrelated_subject_p1_does_not_block_session(self):
        self.working_candidate();self.v.validate(self.request(severity='P1'),self.provider(observation(2,1)))
        i=self.fx.implementation();i.write_text('production','app.txt','independent subject B',decision_need=local_need())
        ref=i.emit('IMPLEMENTATION_EVIDENCE','Actual subject B');self.v=i.handoff('VALIDATION',evidence_refs=[ref])
        passed=self.v.validate(self.request(),self.provider()).to_dict();self.assertEqual('SUCCESS',passed['unified_outcome']['outcome_code'])
        result=self.advance();self.assertIsNone(result['error'],result);self.assertTrue(result['calls'])

    def test_05_fixture_owner_and_product_risk_positive(self):
        bad=self.v.validate(self.request(),self.provider(observation(1,2))).to_dict()
        a=self.audit_role(bad['evidence_ref']);p=risk.propose(a,finding_ref=bad['evidence_ref'],boundary='CONTINUE_DESIGN',expires_at=expiry()).to_dict()
        ident=self.human(risk.risk_request(self.runtime,p['proposal_ref'],'ACCEPT_RISK_AND_PROCEED'))['durable_decision']['decision_id']
        view=risk.acceptance_view(a,ident,boundary='CONTINUE_DESIGN',finding_ref=bad['evidence_ref']).to_dict()
        self.assertFalse(view['progression_permitted']);self.assertIn('VALIDATION_OWNED_CORRECTIVE_REQUIRED',p['eligibility']['violations'])
        product=self.v.validate(self.request(finding='product-p2'),self.provider(observation(2,1))).to_dict()
        a=self.audit_role(product['evidence_ref']);p=risk.propose(a,finding_ref=product['evidence_ref'],boundary='CONTINUE_DESIGN',expires_at=expiry()).to_dict()
        self.assertEqual('ELIGIBLE',p['eligibility']['status'])
        # Fixture is still an independently non-waivable blocker for the whole scope.
        ident=self.human(risk.risk_request(self.runtime,p['proposal_ref'],'ACCEPT_RISK_AND_PROCEED'))['durable_decision']['decision_id']
        self.assertFalse(risk.acceptance_view(a,ident,boundary='CONTINUE_DESIGN',finding_ref=product['evidence_ref']).to_dict()['progression_permitted'])

    def test_06_scope_incomplete_prevents_session_after_corrective(self):
        self.working_candidate();failed=self.v.validate(self.request(severity='P1'),self.provider(observation(2,1))).to_dict()
        f=failed['evidence_ref'];r=read_record(f)
        c=self.v.handoff('CORRECTIVE',evidence_refs=[f],findings=[r['evidence_id']],envelope=self.fx.envelope(self.v))
        c.write_text('production','app.txt','unvalidated fix',decision_need=local_need());cr=record_corrective(c,f)
        c.handoff('VALIDATION',evidence_refs=[cr]);result=self.deny(self.advance())
        self.assertIn('E2_REQUIRED_REVALIDATION_CLOSURE_MISSING',result['error'])

    def test_07_unknown_blocks_session_and_retry(self):
        self.working_candidate();r=self.request()
        self.v.validate(r,self.provider({'runner_status':'INTERRUPTED'}));self.env(2,'UNKNOWN')
        self.assertFalse(self.v.validate(r,self.provider()).to_dict()['validation_started'])
        result=self.deny(self.advance());self.assertIn('UNKNOWN',result['error'])

    def test_08_invalid_evidence_blocks_actual_session(self):
        self.working_candidate();passed=self.v.validate(self.request(),self.provider()).to_dict()
        p=Path(passed['evidence_ref']['ref']);p.write_text('{}')
        result=self.deny(self.advance());self.assertIn('E2_INVALID',result['error'])

    def test_09_host_side_scope_drift_blocks_candidate_commit(self):
        self.working_candidate();self.v.validate(self.request(),self.provider())
        result=self.advance(lambda:(self.root/'code/app.txt').write_text('unsupported concurrent mutation'))
        self.assertTrue(result['error']);self.assertEqual(result['before'],result['after'])
        self.assertEqual(['call'],result['calls']);self.assertIn('E2_SUBJECT_SCOPE_DRIFT',result['error'])

    def test_10_historical_human_source_tamper_still_rejected(self):
        payload=self.fx.fx.payload(self.fx.s,self.fx.a);self.fx.fx.submit(self.fx.s,self.fx.a,payload)
        (self.fx.protected/'validation-ownership.json').unlink();self.v=self.fx.validation()
        original=self.fx.a;self.switch_context();self.v._fresh()
        raw=original.path.read_bytes();original.path.write_bytes(raw.replace(b'ACCEPT',b'REJECT'))
        if original.path.read_bytes()==raw:original.path.write_bytes(raw.replace(b'session_meta',b'session_bad',1))
        with self.assertRaises(Exception):self.v._fresh()

    def test_11_product_risk_acceptance_stales_before_session(self):
        bad=self.v.validate(self.request(),self.provider(observation(2,1))).to_dict()
        a=self.audit_role(bad['evidence_ref']);p=risk.propose(a,finding_ref=bad['evidence_ref'],boundary='CONTINUE_DESIGN',expires_at=expiry()).to_dict()
        ident=self.human(risk.risk_request(self.runtime,p['proposal_ref'],'ACCEPT_RISK_AND_PROCEED'))['durable_decision']['decision_id']
        self.assertTrue(risk.acceptance_view(a,ident,boundary='CONTINUE_DESIGN',finding_ref=bad['evidence_ref']).to_dict()['progression_permitted'])
        self.fx.fx.decide(self.fx.s,self.fx.a,'ACCEPT')
        result=self.deny(self.advance());self.assertIn('E2_ROLE_CANDIDATE_STALE',result['error'])

    def test_12_p1_blocks_human_gate_candidate_progression(self):
        self.v.validate(self.request(severity='P1'),self.provider(observation(2,1)))
        before=deepcopy(self.fx.s.candidate)
        with self.assertRaisesRegex(AuthorityRejected,'E2_NON_WAIVABLE'):
            self.fx.fx.decide(self.fx.s,self.fx.a,'ACCEPT')
        self.assertEqual(before,self.fx.s.candidate)

    def test_13_same_subject_cannot_discard_evidence_scope(self):
        self.working_candidate();self.v.validate(self.request(severity='P1'),self.provider(observation(2,1)))
        with self.assertRaisesRegex(AuthorityRejected,'E2_EXECUTION_SCOPE_REBIND_DENIED'):
            self.fx.working.requirement_authority(production_root=self.root/'code',draft_root=self.root/'draft',
                evidence_root=self.root/'empty-replacement',protected_roots=[self.fx.protected])
        self.deny(self.advance())

    def test_14_ordinary_decision_cannot_satisfy_fresh_gate_obligation(self):
        statement='Approved rule remains ordinary authority.'
        payload=self.fx.fx.payload(self.fx.s,self.fx.a);payload['decision_payload']['statement']=statement
        self.fx.fx.submit(self.fx.s,self.fx.a,payload)
        (self.fx.protected/'validation-ownership.json').unlink();self.v=self.fx.validation()
        q=self.v.classify(need(blocking=True,mandatory_gate=True,exact_statement=statement))
        self.assertEqual('MUST_ASK_HUMAN',q['action'])
        i=self.fx.implementation();ref=i.emit('IMPLEMENTATION_EVIDENCE','Known ordinary rule')
        v=i.handoff('VALIDATION',evidence_refs=[ref],open_questions=[q])
        result=v.validate(self.request(v),self.provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertFalse(self.calls)

    def test_15_working_save_cannot_erase_execution_binding(self):
        from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected
        working=self.fx.working;state=working.load();self.assertTrue(state['e2_role_bindings'])
        state['e2_role_bindings']={}
        with self.assertRaisesRegex(HumanDecisionRejected,'E2_EXECUTION_SCOPE_OWNER_REQUIRED'):working.save(state)
        self.assertTrue(working.load()['e2_role_bindings'])
        snapshot=working.execution_snapshot()
        self.assertEqual(working.load()['e2_role_bindings'],snapshot['execution_scope_bindings'])

    def tearDown(self):
        import os,shutil,hashlib
        destination=os.environ.get('E2_FINAL_EXIT_EVIDENCE_DIR')
        if destination and hasattr(self,'integration_evidence'):
            target=Path(destination)/'integrated-normal';target.mkdir(parents=True,exist_ok=True)
            self.integration_evidence['synthetic_human']=True
            self.integration_evidence['real_human_validation']=False
            (target/'result.json').write_text(json.dumps(self.integration_evidence,ensure_ascii=False,indent=2)+'\n')
            shutil.copytree(self.runtime.workspace,target/'workspace',dirs_exist_ok=True)
            originals={self.fx.a.path,Path(self.integration_evidence['independent_validation']['provenance']['path'])}
            source_map=[]
            for n,original in enumerate(sorted(originals)):
                retained=target/('transcript-'+str(n)+'.jsonl');shutil.copyfile(original,retained)
                source_map.append({'original':str(original),'retained':str(retained),'sha256':hashlib.sha256(retained.read_bytes()).hexdigest()})
            (target/'source-map.json').write_text(json.dumps(source_map,indent=2)+'\n')
        RecoveryRiskTests.tearDown(self)
