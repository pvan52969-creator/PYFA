"""Local reference consistency regression; no live semantic model."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.production.meaning_delta import assess, assessment_request, pending, validate_persisted_assessment
from tests.m2 import test_product_meaning_delta as meaning
from tests.m2 import test_lifecycle_driving_control as lifecycle

class AssessmentReferenceTests(unittest.TestCase):
    def setUp(self):
        definition={'candidate_id':'A','rule':{'days':90}}
        ref={'candidate_id':'A','candidate_version':1,'candidate_hash':canonical_hash(definition)}
        self.r=SimpleNamespace(candidate_id='A',_lifecycle={'q3_acceptance':{'accepted_definition':definition,'decision':{'decision_hash':'definition-A','accepted_definition_hash':canonical_hash(definition),'candidate_ref':ref}},'prototype_revisions':[],'meaning_assessments':[]})
        self.old=self.record('资料最多保存90日。','receipt-R1')
        self.new=self.record('资料保存180天。','receipt-R2')
        self.entry=self.entry_for(self.old,90)
        self.r._lifecycle['meaning_assessments']=[self.entry]
    def record(self,raw,source):
        fact=self.r._lifecycle['q3_acceptance']['decision']
        record={'raw':raw,'source':source,'q3_decision_hash':fact['decision_hash'],'candidate_ref':deepcopy(fact['candidate_ref']),'semantic_assessment':pending(raw,fact['decision_hash'])}
        record['revision_hash']=canonical_hash(record)
        self.r._lifecycle['prototype_revisions'].append(record)
        return record
    def entry_for(self,record,days):
        result=assess(self.r,record,meaning.RecordedExtraction('DATA_RETENTION',{'days':90},{'days':days},{'/rule':{'days':90}}))
        entry={'revision_hash':record['revision_hash'],'assessment':result,'order':0}
        self.rehash(entry);return entry
    @staticmethod
    def rehash(entry):entry['assessment_hash']=canonical_hash({k:v for k,v in entry.items() if k!='assessment_hash'})
    def reject(self,entry,record=None,rehash=True):
        if rehash:self.rehash(entry)
        with self.assertRaises(ValueError):validate_persisted_assessment(self.r,record or self.old,entry,0)
    def test_01_outer_only(self):
        self.entry['revision_hash']=self.new['revision_hash'];self.reject(self.entry,self.new,False)
    def test_02_outer_rehashed(self):
        self.entry['revision_hash']=self.new['revision_hash'];self.reject(self.entry,self.new)
    def test_03_inner_revision(self):
        self.entry['assessment']['request']['revision_hash']=self.new['revision_hash'];self.reject(self.entry)
    def test_04_raw_mismatch(self):
        self.entry['assessment']['raw_revision_input']=self.new['raw'];self.reject(self.entry)
    def test_05_request_hash(self):
        self.entry['assessment']['request']['request_hash']='wrong';self.reject(self.entry)
    def test_06_new_request_old_result(self):
        self.entry['revision_hash']=self.new['revision_hash'];self.entry['assessment']['request']=assessment_request(self.r,self.new);self.reject(self.entry,self.new)
    def test_07_old_normalized_effects(self):
        entry=self.entry_for(self.new,180);entry['assessment']['normalized_semantic_effect']=self.entry['assessment']['normalized_semantic_effect'];self.reject(entry,self.new)
    def test_08_new_baseline(self):
        self.r._lifecycle['q3_acceptance']['decision']['decision_hash']='definition-B'
        with self.assertRaisesRegex(ValueError,'STALE_BASELINE'):validate_persisted_assessment(self.r,self.old,self.entry,0)
    def test_09_order_only(self):
        self.entry['order']=10000;self.reject(self.entry,self.new);self.reject(self.entry)
    def test_10_json_reload(self):
        entry=json.loads(json.dumps(self.entry));self.assertEqual(entry['assessment'],validate_persisted_assessment(self.r,self.old,entry,0))
    def test_11_same_revision_reuse(self):
        for _ in range(3):self.assertIsNone(validate_persisted_assessment(self.r,self.old,self.entry,0)['required_gate'])
    def test_12_current_material(self):
        value=validate_persisted_assessment(self.r,self.new,self.entry_for(self.new,180),0)
        self.assertEqual('MATERIAL_PRODUCT_CHANGE',value['derived_materiality']);self.assertEqual('HG-Q3',value['required_gate'])
        self.assertEqual({'DATA_RETENTION','DATA_LIFECYCLE','BUSINESS_RULE'},set(value['affected_product_dimensions']))
    def test_baseline_refs(self):
        self.entry['assessment']['result']['effects'][0]['baseline_refs']={'/rule':{'days':180}}
        self.entry['assessment']['normalized_semantic_effect']=deepcopy(self.entry['assessment']['result']['effects']);self.reject(self.entry)
    def test_summary(self):
        entry=self.entry_for(self.new,180);entry['assessment'].update(derived_materiality='SEMANTIC_RESTATEMENT',required_gate=None);self.reject(entry,self.new)
    def test_incomplete(self):
        del self.entry['assessment']['request'];self.reject(self.entry)
    def test_cross_candidate(self):
        self.r.candidate_id='B';self.reject(self.entry)
    def test_cross_receipt_same_raw(self):
        other=self.record(self.old['raw'],'other-session-receipt');self.entry['revision_hash']=other['revision_hash'];self.reject(self.entry,other)
    def test_order_boolean(self):
        self.entry['order']=False;self.reject(self.entry)
    def test_result_raw(self):
        entry=self.entry_for(self.new,180);entry['assessment']['result']['raw_revision_input']=self.old['raw'];self.reject(entry,self.new)
    def test_invalid_beside_valid(self):
        entry=deepcopy(self.entry);entry['assessment']['request']['request_hash']='wrong';entry['order']=1;self.rehash(entry)
        self.r._lifecycle['meaning_assessments'].append(entry);self.assertTrue(FormalProductGateRuntime._revision_requires_q3(self.r,self.old))
    def test_monotonic_material(self):
        entry=self.entry_for(self.new,180);benign=self.entry_for(self.new,90);benign['order']=1;self.rehash(benign)
        self.r._lifecycle['meaning_assessments']=[entry,benign];self.assertTrue(FormalProductGateRuntime._revision_requires_q3(self.r,self.new))
    def test_unknown_and_p2(self):
        for raw in ('未知产品约束','详情页改成左右分栏'):self.assertEqual('HG-Q3',pending(raw,'A')['required_gate'])

    def test_object_integration_default_dimensions(self):
        for dimension in ('OBJECT_ENTITY', 'OBJECT_ATTRIBUTE', 'INTEGRATION', 'DEFAULT_BEHAVIOR'):
            result = assess(self.r, self.new, meaning.RecordedExtraction(dimension, None, {'enabled': True}))
            entry = {'revision_hash': self.new['revision_hash'], 'assessment': result, 'order': 0}
            self.rehash(entry)
            self.assertEqual('HG-Q3', validate_persisted_assessment(self.r, self.new, entry, 0)['required_gate'])

    def test_request_canonical_numeric_identity(self):
        self.entry['assessment']['request']['accepted_definition']['rule']['days'] = 90.0
        request = self.entry['assessment']['request']
        self.assertNotEqual(request['request_hash'], canonical_hash({k: v for k, v in request.items() if k != 'request_hash'}))
        self.reject(self.entry)

    def test_normalized_effect_canonical_numeric_identity(self):
        self.entry['assessment']['normalized_semantic_effect'][0]['after']['days'] = 90.0
        self.reject(self.entry)

    def test_baseline_reference_canonical_numeric_identity(self):
        effect = self.entry['assessment']['result']['effects'][0]
        effect['baseline_refs']['/rule']['days'] = 90.0
        self.entry['assessment']['normalized_semantic_effect'] = deepcopy(self.entry['assessment']['result']['effects'])
        self.reject(self.entry)

class AssessmentRuntimeTests(unittest.TestCase):
    setUp=lifecycle.LifecycleDrivingControlTests.setUp
    tearDown=lifecycle.LifecycleDrivingControlTests.tearDown
    start=lifecycle.LifecycleDrivingControlTests.start
    at_gate=lifecycle.LifecycleDrivingControlTests.at_gate
    request=lifecycle.LifecycleDrivingControlTests.request
    decide=lifecycle.LifecycleDrivingControlTests.decide
    prototype=lifecycle.LifecycleDrivingControlTests.prototype
    def test_replay_reload_and_reaccept(self):
        text='资料保留90天，到期自动删除。'
        class Extraction:
            def assess_support(inner,request):
                refs={}
                def walk(value,path=''):
                    if value==text:refs[path]=value
                    elif isinstance(value,dict):
                        for k,v in value.items():walk(v,path+'/'+k.replace('~','~0').replace('/','~1'))
                    elif isinstance(value,list):
                        for i,v in enumerate(value):walk(v,path+'/'+str(i))
                walk(request['accepted_definition'])
                return meaning.RecordedExtraction('DATA_RETENTION',{'days':90},{'days':90},refs).assess_support(request)
        s,a=self.at_gate('HG-Q2');self.decide(s,a)
        self.request(s,a,host=meaning.StageSupportHost(self.fx.host(text,'WORKING_ASSUMPTION',()),Extraction()));self.decide(s,a);r=a.runtime
        self.prototype(s);self.request(s,a,'进入原型审核');self.decide(s,a,'把说明改成：资料最多保存90日，期满系统自动删除。')
        old=deepcopy(r._lifecycle['meaning_assessments'][-1])
        s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason='same revision restatement');r._persist_formal_state()
        restored=FormalProductGateRuntime(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
        self.assertEqual(r.require_q3_acceptance(),restored.require_q3_acceptance())
        validate_persisted_assessment(restored,restored._lifecycle['prototype_revisions'][-1],old,0)
        self.prototype(s);self.request(s,a,'进入原型审核');packet=deepcopy(s.review_packet)
        r._prototype_meaning_host=SimpleNamespace(assess_support=lambda request:deepcopy(old['assessment']['result']))
        self.decide(s,a,'把资料保留时间改成180天，到期仍自动删除。')
        self.assertEqual(1,len(r._lifecycle['meaning_assessments']))
        replay=deepcopy(old);replay.update(revision_hash=r._lifecycle['prototype_revisions'][-1]['revision_hash'],order=1);AssessmentReferenceTests.rehash(replay)
        r._lifecycle['meaning_assessments'].append(replay);r._persist_formal_state()
        restored=FormalProductGateRuntime(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
        with self.assertRaises(ValueError):restored.require_q3_acceptance()
        with self.assertRaises(ValueError):s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason='replay')
        self.assertEqual('HG-Q3',r._lifecycle['required_gate']);r._lifecycle['required_gate']=None
        for call in (r.require_q3_acceptance,lambda:r.open(packet),lambda:self.prototype(s),lambda:s.engineering_handoff(consumer_policy='Q4_ENABLED')):
            with self.assertRaises(ValueError):call()
        self.assertEqual(0,s.canonical_baseline_count);r._lifecycle['required_gate']='HG-Q3'
        host = self.fx.host('资料保留180天，到期自动删除。', 'WORKING_ASSUMPTION', ())
        host.rows[0]['record_id'] = 'ASSUMPTION::RETENTION_180'
        self.request(s, a, host=host)
        self.assertEqual('HG-Q3',s.open_gate['gate_id']);self.decide(s,a);fact=r.require_q3_acceptance()
        self.assertIn('资料保留180天', json.dumps(fact['accepted_definition'], ensure_ascii=False))
        with self.assertRaisesRegex(ValueError,'STALE_BASELINE'):validate_persisted_assessment(r,r._lifecycle['prototype_revisions'][0],old,0)
        self.prototype(s);self.request(s,a,'进入原型审核');result=self.decide(s,a)
        self.assertEqual('CANONICALIZED',result['status']);self.assertFalse(result['hg_d1_executed'])
        self.assertEqual(result['baseline'],s.engineering_handoff(consumer_policy='Q4_ENABLED'))
