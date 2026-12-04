"""Retry06 content lineage regressions; recorded fixtures, not live validation."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from tests.m2 import test_lifecycle_driving_control as fixture
from aipe_vnext_m2.prototype.lifecycle import _files, validate_prototype_review, q4_packet
from aipe_vnext_m2.gates.contracts import canonical_hash


class PrototypeReviewBindingTests(unittest.TestCase):
    setUp = fixture.LifecycleDrivingControlTests.setUp
    tearDown = fixture.LifecycleDrivingControlTests.tearDown
    start = fixture.LifecycleDrivingControlTests.start
    request = fixture.LifecycleDrivingControlTests.request
    at_gate = fixture.LifecycleDrivingControlTests.at_gate
    decide = fixture.LifecycleDrivingControlTests.decide
    prototype_stage = fixture.LifecycleDrivingControlTests.prototype_stage
    prototype = fixture.LifecycleDrivingControlTests.prototype

    def ready(self):
        s,a = self.prototype_stage(); self.prototype(s)
        return s,a.runtime,a

    def rehash(self, review):
        review['assessment_hash'] = canonical_hash({k:review[k] for k in ('manifest','trace','assessment','browser')})

    def rebind(self, review, text='<button>新增未经产品定义的审批步骤</button>'):
        Path(review['preview_ref']).write_text(text)
        review['files'] = _files(Path(review['artifact_root']))
        review['content_hash'] = canonical_hash(review['files'])

    def reload(self, r):
        r._persist_formal_state()
        return type(r)(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)

    def test_exact_outer_rebind_reload_and_human_q4_request(self):
        s,r,a = self.ready(); before=deepcopy(r._lifecycle['prototype'])
        review=r._lifecycle['prototype']; self.rebind(review)
        self.assertEqual({'files','content_hash'}, {k for k in before if before[k]!=review[k]})
        with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(self.reload(r))
        self.log.user('现在进入原型审核。')
        try:s.interact(self.fx.host())
        except ValueError:pass
        self.assertFalse(s.open_gate);self.assertEqual(0,s.canonical_baseline_count)

    def test_actual_change_and_full_file_set(self):
        s,r,a=self.ready();review=r._lifecycle['prototype'];root=Path(review['artifact_root'])
        original=deepcopy(review)
        for name,content in [('index.html',b'changed'),('extra.js',b'new'),('asset.png',b'\x00\xff')]:
            with self.subTest(name=name):
                p=root/name;old=p.read_bytes() if p.exists() else None;p.write_bytes(content)
                with self.assertRaisesRegex(ValueError,'CONTENT_STALE'):validate_prototype_review(r)
                review['files']=_files(root);review['content_hash']=canonical_hash(review['files'])
                with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)
                if old is None:p.unlink()
                else:p.write_bytes(old)
                review.clear();review.update(deepcopy(original))
        (root/'index.html').unlink()
        with self.assertRaises(ValueError):validate_prototype_review(r)

    def test_recomputed_assessment_hash_and_order_do_not_rebind(self):
        s,r,a=self.ready();review=r._lifecycle['prototype'];self.rebind(review)
        review.update(order=999999,timestamp='2099-01-01',sequence=999999)
        self.rehash(review)
        with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)

    def test_request_updated_result_still_old(self):
        s,r,a=self.ready();review=r._lifecycle['prototype'];self.rebind(review)
        q=review['assessment']['consistency_request']
        q['prototype_files']['index.html']=Path(review['preview_ref']).read_text()
        q['prototype_file_digests']=deepcopy(review['files'])
        q['request_hash']=canonical_hash({k:v for k,v in q.items() if k!='request_hash'})
        self.rehash(review)
        with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)

    def test_missing_binding_and_invalid_result_fail_closed(self):
        s,r,a=self.ready();original=deepcopy(r._lifecycle['prototype'])
        for mutation in ('missing_digest','missing_request','missing_result','request_hash','result_hash','result_fail','checks_missing','deviations'):
            with self.subTest(mutation=mutation):
                v=deepcopy(original);r._lifecycle['prototype']=v;q=v['assessment']['consistency_request'];res=v['assessment']['consistency_result']
                if mutation=='missing_digest':q.pop('prototype_file_digests')
                elif mutation=='missing_request':v['assessment'].pop('consistency_request')
                elif mutation=='missing_result':v['assessment'].pop('consistency_result')
                elif mutation=='request_hash':q['request_hash']='0'*64
                elif mutation=='result_hash':res['request_hash']='0'*64
                elif mutation=='result_fail':res['status']='FAIL'
                elif mutation=='checks_missing':res['checks']={}
                else:res['material_deviations']=['new approval']
                self.rehash(v)
                with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)

    def test_manifest_trace_browser_and_baseline_cross_references(self):
        s,r,a=self.ready();original=deepcopy(r._lifecycle['prototype'])
        for field in ('manifest','trace','browser','q3_acceptance','candidate'):
            with self.subTest(field=field):
                v=json.loads(json.dumps(original));r._lifecycle['prototype']=v
                v['assessment']['consistency_request'][field]['foreign_record']=True
                q=v['assessment']['consistency_request'];q['request_hash']=canonical_hash({k:w for k,w in q.items() if k!='request_hash'})
                v['assessment']['consistency_result']['request_hash']=q['request_hash'];self.rehash(v)
                with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)

    def test_same_prototype_real_reload_and_order_independent_files(self):
        s,r,a=self.ready();original=deepcopy(r._lifecycle['prototype'])
        restored=self.reload(r)
        self.assertEqual(original,validate_prototype_review(restored))
        restored._lifecycle['prototype']['files']=dict(reversed(list(original['files'].items())))
        self.assertEqual(original,validate_prototype_review(restored))
        self.assertEqual(original,q4_packet(restored)['trace_anchors']['prototype_review'])

    def test_cross_prototype_old_assessment(self):
        s,r,a=self.ready();old=deepcopy(r._lifecycle['prototype']);self.prototype(s)
        new=r._lifecycle['prototype'];new['assessment']=old['assessment'];self.rehash(new)
        with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)

    def test_presentation_refresh_current_content_can_open_q4(self):
        s,r,a=self.ready();old=deepcopy(r._lifecycle['prototype'])
        self.rebind(r._lifecycle['prototype'],'<button style="margin:20px">维护资料</button>')
        with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)
        self.assertIsNone(r._lifecycle['required_gate'])
        # Invoke the existing generation path with an independently reviewed B.
        from aipe_vnext_m2.prototype.runner import GoalDirectedPrototypeRunner
        prior=GoalDirectedPrototypeRunner.run
        original_prototype=self.prototype
        original_write=Path.write_text
        def presentation(path,text,*args,**kwargs):
            if path.name=='index.html' and '维护资料' in text:text=text.replace('<button','<button style="margin:20px"')
            return original_write(path,text,*args,**kwargs)
        with patch.object(Path,'write_text',presentation):original_prototype(s)
        current=validate_prototype_review(r)
        self.assertNotEqual(old['content_hash'],current['content_hash'])
        self.assertIn('margin:20px',current['assessment']['consistency_request']['prototype_files']['index.html'])
        self.request(s,a,'现在进入原型审核。');self.assertEqual('HG-Q4',s.open_gate['gate_id'])

    def test_material_fresh_review_rejected_existing_q3_revision_route(self):
        s,r,a=self.ready()
        with self.assertRaisesRegex(ValueError,'UNAUTHORIZED_PRODUCT_MEANING'):self.prototype(s,reject=True)
        self.request(s,a,'进入原型审核')
        self.decide(s,a,'把审批规则改为两级审批。')
        self.assertEqual('HG-Q3',r._lifecycle['required_gate'])
        with self.assertRaises(ValueError):q4_packet(r)
        self.assertFalse(s.open_gate);self.assertEqual(0,s.canonical_baseline_count)

    def test_q3_reaccept_invalidates_old_review_even_outer_refresh(self):
        s,r,a=self.ready();old=deepcopy(r._lifecycle['prototype'])
        self.request(s,a,'进入原型审核');self.decide(s,a,'把审批规则改为两级审批。')
        self.request(s,a);self.decide(s,a)
        r._lifecycle['prototype']=deepcopy(old)
        with self.assertRaisesRegex(ValueError,'Q3_DEFINITION_STALE'):validate_prototype_review(r)
        fact=r.require_q3_acceptance()['decision'];r._lifecycle['prototype'].update(q3_decision_hash=fact['decision_hash'],candidate_ref=fact['candidate_ref'])
        with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)

    def test_q4_open_then_rebound_content_rejects_old_decision(self):
        s,r,a=self.ready();self.request(s,a,'进入原型审核');self.rebind(r._lifecycle['prototype'])
        with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):self.decide(s,a)
        self.assertEqual(0,s.canonical_baseline_count)

    def test_canonicalization_sink_rechecks_content_with_real_issued_evidence(self):
        s,r,a=self.ready();self.request(s,a,'进入原型审核')
        fact=deepcopy(r.require_q3_acceptance());prototype=deepcopy(r._lifecycle['prototype']);reached=[]
        def sink(evidence,candidate):
            reached.append(evidence.evidence_hash);self.rebind(r._lifecycle['prototype'])
            return r._canonical_repository._persist_formal_q4_acceptance(candidate,r._packets['HG-Q4'],evidence,runtime=r,q3_fact=fact,prototype=prototype)
        with patch.object(r,'_apply_q4_acceptance',side_effect=sink):
            with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):self.decide(s,a)
        self.assertEqual(1,len(reached));self.assertEqual(0,s.canonical_baseline_count)
        with self.assertRaises(ValueError):s.engineering_handoff(consumer_policy='Q4_ENABLED')

    def test_real_manifest_trace_reconciliation_schema_reload(self):
        from aipe_vnext_m2.prototype.contracts import create_manifest, create_semantic_trace, create_reconciliation
        s,r,a=self.ready();v=r._lifecycle['prototype'];run=v['artifact_id']
        ref={**v['candidate_ref'], 'candidate_identity':f"{v['candidate_ref']['candidate_id']}@{v['candidate_ref']['candidate_version']}"}
        v['manifest']=create_manifest(prototype_run_id=run,candidate_ref=ref,
            routes=[{'route_id':'home','path':'#/','surface_label':'维护资料','semantic_refs':['INTENT::ACCEPTED']}],
            journey_coverage=[{'journey_ref':'main','route_ids':['home'],'primary':True}],
            fixtures=[{'fixture_id':'local','authority_class':'PROTOTYPE_FIXTURE_ONLY','description':'本地模拟'}],
            design_context_refs=[],artifact_refs=['prototype/index.html'])
        v['trace']=create_semantic_trace(prototype_run_id=run,source_catalog={'INTENT::ACCEPTED':{}},
            entries=[{'kind':k,'prototype_ref':'home','semantic_refs':['INTENT::ACCEPTED']} for k in ('ROUTE','JOURNEY','INTERACTION','WORKFLOW_STATE')])
        old=v['assessment'];v['assessment']=create_reconciliation(source_candidate=ref,prototype_run_id=run,entries=[])
        q=deepcopy(old['consistency_request']);q.update(manifest=deepcopy(v['manifest']),trace=deepcopy(v['trace']))
        q['request_hash']=canonical_hash({k:w for k,w in q.items() if k!='request_hash'})
        result=deepcopy(old['consistency_result']);result['request_hash']=q['request_hash']
        v['assessment'].update(consistency_request=q,consistency_result=result)
        v['known_assumptions']=deepcopy(v['manifest']['fixture_declarations']);self.rehash(v)
        self.assertEqual(v,validate_prototype_review(self.reload(r)))
        original=json.loads(json.dumps(v))
        for record,key in [('manifest','source_candidate_ref'),('assessment','source_candidate')]:
            with self.subTest(record=record):
                changed=json.loads(json.dumps(original));r._lifecycle['prototype']=changed
                changed[record][key]['candidate_identity']='foreign@1'
                if record=='manifest':
                    changed['manifest']['manifest_hash']=canonical_hash({k:w for k,w in changed['manifest'].items() if k!='manifest_hash'})
                    changed['assessment']['consistency_request']['manifest']=deepcopy(changed['manifest'])
                    q=changed['assessment']['consistency_request'];q['request_hash']=canonical_hash({k:w for k,w in q.items() if k!='request_hash'})
                    changed['assessment']['consistency_result']['request_hash']=q['request_hash']
                else:
                    ass=changed['assessment'];ass['reconciliation_hash']=canonical_hash({k:w for k,w in ass.items() if k not in {'reconciliation_hash','consistency_request','consistency_result'}})
                self.rehash(changed)
                with self.assertRaisesRegex(ValueError,'REFERENCE_INCONSISTENT'):validate_prototype_review(r)
