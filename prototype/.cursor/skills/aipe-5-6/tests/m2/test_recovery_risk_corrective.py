"""Corrective policy negatives plus production-entry cross-finding tests. Synthetic only."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production import human_risk as risk
from aipe_vnext_m2.production import revalidation_scope as scope
from aipe_vnext_m2.production import validation_evidence as ev
from aipe_vnext_m2.production.validation_recovery import operation_identity
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.validation_semantics import derived
from aipe_vnext_m2.production.validation import ValidatorProvider
from tests.m2.test_recovery_risk import RecoveryRiskTests as Fixture,expiry
from tests.m2.test_validation_semantics import observation

SUBJECT={'project_ref':{'id':'project'},'candidate_ref':{'id':'candidate'},'artifact_identity':'bytes'}

def finding(ident,severity='P1',boundary='CONTINUE_DESIGN',sub=None):
    ref={'ref':ident,'sha256':ident}
    return {'kind':'VALIDATION_RESULT','subject':deepcopy(sub or SUBJECT),'source_ref':ref,
        'payload':{'finding_id':ident,'severity':severity,'failure_classification':'PRODUCT_BEHAVIOR_FAILURE',
            'attempt':{},'profile':{'allowed_boundaries':[boundary],'constraints':[]}}}


class BlockingSetTests(unittest.TestCase):
    def evaluate(self,records,closed=(),boundary='CONTINUE_DESIGN'):
        rows=[{'finding_id':r['payload']['finding_id'],'severity':r['payload']['severity'],
            'source_subject':r['subject'],'source_refs':[r['source_ref']]} for r in records if r['source_ref']['ref'] not in closed]
        byref={r['source_ref']['ref']:r for r in records}
        with patch.object(risk,'read_record',side_effect=lambda r:byref[r['ref']]),patch.object(risk,'contract',side_effect=lambda r:{'governance':{'risk':r['payload']['profile']}}):
            return risk.progression_blocking_set({'current_open':rows},records,SUBJECT,boundary,{'ref':'p2','sha256':'p2'})
    def test_01_same_subject_open_p1(self):
        self.assertTrue(self.evaluate([finding('p1'),finding('p2','P2')])['blocking'])
    def test_02_closed_p1_not_blocking(self):
        self.assertFalse(self.evaluate([finding('p1'),finding('p2','P2')],closed=['p1'])['blocking'])
    def test_03_unrelated_subject(self):
        other={**SUBJECT,'artifact_identity':'unrelated'}
        self.assertFalse(self.evaluate([finding('p1',sub=other),finding('p2','P2')])['blocking'])
    def test_04_unrelated_boundary(self):
        self.assertFalse(self.evaluate([finding('p1',boundary='OTHER'),finding('p2','P2')])['blocking'])
    def test_05_new_p1_after_acceptance(self):
        records=[finding('p2','P2')];self.assertFalse(self.evaluate(records)['blocking'])
        records.append(finding('new-p1'));self.assertTrue(self.evaluate(records)['blocking'])
    def test_06_old_projection_never_authorizes_fresh_view(self):
        records=[finding('p2','P2')];old=self.evaluate(records)
        records.append(finding('late-p1'))
        self.assertFalse(old['blocking']);self.assertTrue(self.evaluate(records)['blocking'])
    def test_07_nonwaivable_integrity(self):
        r=finding('p2','P2');r['payload']['failure_classification']='EVIDENCE_INTEGRITY_FAILURE'
        self.assertTrue(self.evaluate([r])['blocking'])


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.before={'app.txt':'old'};self.after={'app.txt':'new'}
        self.f={'subject':{**SUBJECT,'artifact_identity':canonical_hash(self.before)},'subject_manifest':self.before,
            'source_ref':{'ref':'finding','sha256':'1'},'payload':{'claim_id':'A','request':{'contract_ref':{'ref':'contract','sha256':'1'}}}}
        self.c={'subject':{**SUBJECT,'artifact_identity':canonical_hash(self.after)},'subject_manifest':self.after,
            'ordering_id':'corrective','source_ref':{'ref':'corrective','sha256':'2'},'payload':{'finding_ref':self.f['source_ref']}}
        row={'owners':['local'],'validation_sets':['A'],'dependencies':[],'shared':False,'authority':False,
            'schema':False,'evidence':False,'cross_cutting':False,'material':False}
        self.policy={'path_contracts':{'app.txt':row},'dependency_validation_sets':{},'full_validation_sets':['A'],
            'risk':{'blast_radius':'LOCAL','reversibility':'REVERSIBLE'}}
        self.owner={'schema_version':'AIPE_VALIDATION_OWNERSHIP_V1','project_ref':SUBJECT['project_ref'],
            'candidate_ref':SUBJECT['candidate_ref'],'complete':True,**deepcopy(self.policy)}
        self.formal={'governance':self.policy,'source_refs':[]}
    def tearDown(self):self.tmp.cleanup()
    def prepare(self,proof=True):
        p=self.root/'protected-owner.json';p.write_text(json.dumps(self.owner));refs=[ev.pin(p)] if proof else []
        self.f['ownership_contract_refs']=refs;self.c['ownership_contract_refs']=refs
        self.c['payload']['impact']=scope.impact(self.f,self.c['subject'],self.after)
    def decide(self,proof=True):
        self.prepare(proof)
        with patch.object(scope,'contract',return_value=self.formal):return scope.scope_decision(self.f,self.c).to_dict()
    def test_01_lowreported_A_plus_B(self):
        self.owner['path_contracts']['app.txt'].update(shared=True,owners=['authority'],validation_sets=['A','B'])
        r=self.decide();self.assertEqual('AFFECTED_SCOPE',r['selected_scope']);self.assertIn('B',r['required_validation_sets'])
        self.assertIn('authority',r['shared_owners'])
    def test_02_shared_owner_empty_declared_dependencies(self):
        self.before.clear();self.before['scripts/lib/aipe_vnext_m2/production/validation.py']='old'
        self.after.clear();self.after['scripts/lib/aipe_vnext_m2/production/validation.py']='new'
        self.f['subject']['artifact_identity']=canonical_hash(self.before);self.c['subject']['artifact_identity']=canonical_hash(self.after)
        r=self.decide(False);self.assertNotEqual('TARGETED',r['selected_scope']);self.assertFalse(r['definition_complete'])
    def test_03_unknown_completeness(self):
        r=self.decide(False);self.assertEqual('FULL',r['selected_scope']);self.assertFalse(r['definition_complete'])
    def test_04_trusted_complete_isolated_local(self):
        self.before['isolated-B.txt']='unchanged';self.after['isolated-B.txt']='unchanged'
        self.f['subject']['artifact_identity']=canonical_hash(self.before)
        self.c['subject']['artifact_identity']=canonical_hash(self.after)
        self.owner['path_contracts']['isolated-B.txt']={**deepcopy(self.owner['path_contracts']['app.txt']),'validation_sets':['B']}
        self.owner['full_validation_sets']=['A','B']
        r=self.decide();self.assertEqual('TARGETED',r['selected_scope']);self.assertTrue(r['definition_complete'])
        self.assertEqual(['A'],r['required_validation_sets'])
        self.policy['minimum_scope']='FULL';r=self.decide()
        self.assertEqual(['A','B'],r['required_validation_sets'])
    def test_05_closure_recomputes_not_old_lowball_scope(self):
        old=self.decide();self.owner['path_contracts']['app.txt'].update(shared=True,validation_sets=['A','B']);self.prepare()
        v={'subject':self.c['subject'],'payload':{'revalidation_scope':old,'observation':{'validation_sets':{'A':'PASS'}}}}
        with patch.object(scope,'contract',return_value=self.formal),self.assertRaises(AuthorityRejected):scope.verify_coverage(self.f,self.c,v)
    def test_06_A_pass_B_fail_not_covered(self):
        self.owner['path_contracts']['app.txt'].update(shared=True,validation_sets=['A','B']);r=self.decide()
        v={'subject':self.c['subject'],'payload':{'revalidation_scope':r,'observation':{'validation_sets':{'A':'PASS','B':'FAIL'}}}}
        with patch.object(scope,'contract',return_value=self.formal),self.assertRaises(AuthorityRejected):scope.verify_coverage(self.f,self.c,v)
    def test_07_forged_sufficiency_is_not_authority(self):
        r=self.decide(False);r['definition_complete']=True;r['revalidation_scope_sufficient']=True
        v={'subject':self.c['subject'],'payload':{'revalidation_scope':r,'observation':{'validation_sets':{'A':'PASS'}}}}
        with patch.object(scope,'contract',return_value=self.formal),self.assertRaises(AuthorityRejected):scope.verify_coverage(self.f,self.c,v)
    def test_08_declared_delta_mismatch(self):
        self.policy['changed_paths']=[]
        with self.assertRaisesRegex(AuthorityRejected,'DECLARED_DELTA'):self.decide()


class OperationIdentityTests(unittest.TestCase):
    def setUp(self):self.r={'subject':SUBJECT,'claim_id':'A','domain':'VALIDATION'};self.c={'expected':1,'authority_kind':'VERSIONED_CONTRACT'}
    def equivalent(self,r=None,c=None):self.assertEqual(operation_identity(self.r,self.c),operation_identity(r or self.r,c or self.c))
    def test_01_irrelevant_field(self):self.equivalent(c={**self.c,'unknown':'new'})
    def test_02_nested_wrapper(self):self.equivalent(c={**self.c,'wrapper':{'nested':deepcopy(self.c)}})
    def test_03_attempt_id(self):self.equivalent(r={**self.r,'attempt_id':'next'})
    def test_04_provider_label(self):self.equivalent(r={**self.r,'provider_id':'new-display'})
    def test_05_description_and_order(self):self.equivalent(c={'description':'new',**dict(reversed(list(self.c.items())))})
    def test_06_context_display(self):self.equivalent(r={**self.r,'producer_context':'different-display'})
    def test_07_actual_candidate_bytes_change(self):
        self.assertNotEqual(operation_identity(self.r,self.c),operation_identity({**self.r,'subject':{**SUBJECT,'artifact_identity':'material-change'}},self.c))
    def test_08_human_new_operation_boolean_not_supported(self):self.equivalent(c={**self.c,'human_approved_new_operation':True,'new_operation':True})


class AncestryTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.rows={}
    def tearDown(self):self.tmp.cleanup()
    def pin(self,name,data):
        p=self.root/name;p.write_text(json.dumps(data));return ev.pin(p)
    def validation(self,name,parent=None):
        formal=self.pin(name+'-contract',{'source_refs':[parent] if parent else []})
        ref=self.pin(name,{'claim':ev.SCHEMA})
        self.rows[ref['ref']]={'kind':'VALIDATION_RESULT','subject':SUBJECT,'provenance':{'producer':name},
            'payload':{'request':{'subject':SUBJECT,'contract_ref':formal,'validation_kind':'ORIGINAL'},
                'attempt':{'validation_depth':1 if parent else 0}}}
        return ref
    def resolve(self,refs,**request):
        with patch.object(ev,'read_record',side_effect=lambda ref:self.rows[ref['ref']]):
            return ev.resolve_validation_ancestry({'source_refs':refs},{'subject':SUBJECT,'validation_kind':'ORIGINAL',**request})
    def parents(self):
        a=self.validation('A');return a,self.validation('B',a)
    def test_01_direct_second_meta_depth(self):
        a,b=self.parents();self.assertEqual(2,self.resolve([],validation_kind='META_VALIDATION',parent_validation_ref=b)['depth'])
    def test_02_source_ref_wrapper(self):
        a,b=self.parents();w=self.pin('wrapper',{'source_refs':[b]});self.assertEqual(2,self.resolve([w])['depth'])
    def test_03_bundle(self):
        a,b=self.parents();w=self.pin('bundle',{'schema_version':'AIPE_EVIDENCE_BUNDLE_V1','source_refs':[b]});self.assertEqual(2,self.resolve([w])['depth'])
    def test_04_multi_alias_original_producer_preserved(self):
        a,b=self.parents();w=self.pin('alias1',{'alias':b});w=self.pin('alias2',{'wrapper':w})
        r=self.resolve([w]);self.assertEqual(2,r['depth']);self.assertEqual({'producer':'B'},r['parents'][0]['producer'])
    def test_05_missing_parent(self):
        with self.assertRaisesRegex(AuthorityRejected,'ANCESTRY_SOURCE_UNAVAILABLE'):self.resolve([{'ref':str(self.root/'missing'),'sha256':'0'*64}])
    def test_06_cycle_fail_closed(self):
        # A pinned cycle is impossible without a malformed or concurrent source. Simulate its reader.
        a={'ref':'A','sha256':'a'};b={'ref':'B','sha256':'b'}
        with patch.object(ev,'read_ref',side_effect=lambda ref:json.dumps({'alias':b if ref==a else a}).encode()):
            with self.assertRaisesRegex(AuthorityRejected,'ANCESTRY_CYCLE'):self.resolve([a])
    def test_07_ordinary_review_does_not_add_meta_depth(self):
        a=self.validation('producer');self.assertEqual(0,self.resolve([],validation_kind='INDEPENDENT_REVIEW',parent_validation_ref=a)['depth'])
        self.assertEqual(0,self.resolve([],validation_kind='FOCUSED_REVIEW',parent_validation_ref=a)['depth'])
    def test_08_ambiguous_parent(self):
        a=self.validation('A');b=self.validation('B')
        with self.assertRaisesRegex(AuthorityRejected,'ANCESTRY_AMBIGUOUS'):self.resolve([a,b])


class CrossFindingTests(unittest.TestCase):
    def setUp(self):self.t=Fixture();self.t.setUp()
    def tearDown(self):self.t.tearDown()
    def test_X1_open_p1_risk_p2_wrapper_cannot_progress_or_retry(self):
        t=self.t;t.v.validate(t.request(finding='P1',severity='P1'),t.provider(observation(2,1)))
        a,f,p,ident=t.accepted();self.assertFalse(t.view(a,f,ident)['progression_permitted'])
        before=len(t.calls);r=t.v.validate(t.configured(edit=lambda c:c.update(wrapper={'attempt':'new'})),t.provider()).to_dict()
        self.assertFalse(r['validation_started']);self.assertEqual(before,len(t.calls))
    def test_X2_scope_lowball_plus_risk_cannot_authorize_closure(self):
        t=self.t;a,f,p,ident=t.accepted();self.assertTrue(t.view(a,f,ident)['risk_accepted'])
        # Protected metadata is absent for this fresh requirement lineage, so declarations cannot prove completeness.
        from aipe_vnext_m2.inspection.current_issues import record_corrective,judge_closure
        from tests.m2.test_role_question import local_need
        row=ev.read_record(f);c=t.v.handoff('CORRECTIVE',evidence_refs=[f],findings=[row['evidence_id']],envelope=t.fx.envelope(t.v))
        c.write_text('production','shared_owner.py','changed shared owner',decision_need=local_need())
        cr=record_corrective(c,f);v=c.handoff('VALIDATION',evidence_refs=[cr]);t.switch_context()
        r=v.validate(t.revalidation(v,f),t.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertEqual('INVALID_EVIDENCE',r['unified_outcome']['outcome_code'])
        with self.assertRaises(AuthorityRejected):judge_closure(t.audit_role(r['evidence_ref'],v),finding_ref=f,corrective_ref=cr,validation_ref=r['evidence_ref'])
    def test_X3_unknown_effect_and_accepted_p2_never_retries(self):
        t=self.t;a,f,p,ident=t.accepted()
        t.v.validate(t.request(finding='interrupted'),t.provider({'runner_status':'INTERRUPTED'}));t.env(2,'UNKNOWN')
        r=t.v.validate(t.configured(finding='interrupted',edit=lambda c:c.update(metadata='reset')),t.provider()).to_dict()
        self.assertFalse(r['validation_started']);self.assertFalse(t.view(a,f,ident)['progression_permitted'])
        t.env(3,'NONE');r=t.v.validate(t.request(finding='interrupted'),t.provider()).to_dict();self.assertFalse(r['validation_started'])
    def test_X4_ambiguous_ancestry_extra_human_flag_cannot_authorize(self):
        t=self.t;a=t.v.validate(t.request(finding='A'),t.provider()).to_dict();b=t.v.validate(t.request(finding='B'),t.provider()).to_dict()
        request=t.request(finding='C');provider=t.provider()
        payload=risk.retry_request(t.v,request,provider,expires_at=expiry())
        ident=t.human(payload)['durable_decision']['decision_id']
        r=request.to_dict();path=Path(r['contract_ref']['ref']);formal=json.loads(path.read_text())
        formal['source_refs']=[a['evidence_ref'],b['evidence_ref']];path.write_text(json.dumps(formal));r['contract_ref']=ev.pin(path)
        r['retry_authorization_id']=ident;before=len(t.calls)
        with self.assertRaises(AuthorityRejected):t.v.validate(derived(r),t.provider())
        self.assertEqual(before,len(t.calls))


class RecoveryLineageIntegrationTests(unittest.TestCase):
    def test_stale_fixture_parent_cannot_bypass_later_product_failure(self):
        t=Fixture();t.setUp()
        try:
            first=t.v.validate(t.request(),t.provider(observation(1,2))).to_dict()
            def request(revision):
                r=t.configured(edit=lambda c:c.update(validation_definition_revision=revision)).to_dict()
                r.update(validation_kind='CORRECTIVE_VALIDATION',parent_validation_ref=first['evidence_ref'])
                return derived(r)
            failed=t.v.validate(request(2),t.provider(observation(2,1))).to_dict()
            self.assertEqual('PRODUCT_BEHAVIOR_FAILURE',failed['failure_classification'])
            before=len(t.calls)
            with self.assertRaisesRegex(AuthorityRejected,'FIXTURE_PARENT_NOT_LATEST_OPERATION_FAILURE'):
                t.v.validate(request(3),t.provider())
            self.assertEqual(before,len(t.calls))
            self.assertEqual('PRODUCT_BEHAVIOR_FAILURE',ev.read_record(failed['evidence_ref'])['payload']['failure_classification'])
        finally:t.tearDown()
