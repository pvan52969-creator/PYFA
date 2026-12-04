"""Advisory inheritance qualification; source/promotion receipts are synthetic."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
import multiprocessing
import subprocess
import sys
import unittest
from unittest.mock import patch
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.knowledge.learnings import ProjectLearningStore, LearningRejected, wire
from aipe_vnext_m2.production.convention_context import resolve_conventions
from aipe_vnext_m2.production.progression import WorkingContext
from tests.m2 import test_project_learnings as fx


def fresh_process(store, context):
    code = '''import json,sys
from aipe_vnext_m2.knowledge.learnings import ProjectLearningStore
from aipe_vnext_m2.production.convention_context import resolve_conventions
c=json.loads(sys.argv[3]);s=ProjectLearningStore(sys.argv[1],sys.argv[2])
v=s.read_view(binding_hash=c.get('binding_hash'),candidate_ref=c.get('candidate_ref'))
print(json.dumps(resolve_conventions(v,execution_context=c).to_dict()))'''
    return json.loads(subprocess.check_output([sys.executable, '-c', code, str(store.workspace),
                      store.project['candidate_id'], wire(context)], text=True))


class ConventionTests(unittest.TestCase):
    setUp = fx.LearningTests.setUp
    tearDown = fx.LearningTests.tearDown

    def context(self, **extra):
        return {'project_ref':self.store.project, 'consumer':'IMPLEMENTATION', **extra}

    def add(self, text='All database access uses Repository', active=True, **updates):
        value = fx.subject(self.store, 'CONVENTION', text); value.update(updates)
        ident = self.store.record_learning(value, promotion=fx.promotion(self.store,value) if active else None)
        return ident, value

    def project(self, context=None, **kwargs):
        context = context or self.context()
        view = self.store.read_view(binding_hash=context.get('binding_hash'), candidate_ref=context.get('candidate_ref'))
        return resolve_conventions(view, execution_context=context, **kwargs).to_dict()

    def ids(self, value):
        return [r['convention_id'] for r in value['conventions']]

    def test_project_signal_immutable_read_only(self):
        ident,_=self.add();before=fx.tree(self.root)
        p=resolve_conventions(self.store.read_view(),execution_context=self.context())
        self.assertEqual([ident],self.ids(p.to_dict()))
        row=p.to_dict()['conventions'][0]
        self.assertEqual('KNOWN_PROJECT_CONVENTION',row['signal'])
        self.assertTrue(row['advisory']);self.assertFalse(row['execution_authorization'])
        self.assertEqual(['ALL'],row['applies_to']);self.assertNotIn('promotion',row)
        with self.assertRaises(FrozenInstanceError):p.payload_json='{}'
        p.to_dict()['conventions'].clear();self.assertEqual([ident],self.ids(p.to_dict()))
        self.assertEqual(before,fx.tree(self.root))
        self.assertFalse(self.ids(self.project(self.context(project_ref={'candidate_id':'other'}))))

    def test_artifact_exact_type_ref_hash_missing_switch_legacy(self):
        scope={'scope_type':'ARTIFACT','project_ref':self.store.project,'artifact_type':'TEST_SOURCE',
               'artifact_ref':self.store.reference('evidence/source.json')}
        ident,_=self.add(scope=scope);target={k:scope[k] for k in ('artifact_type','artifact_ref')}
        self.assertFalse(self.ids(self.project()))
        self.assertEqual([ident],self.ids(self.project(self.context(applicable_artifacts=[target]))))
        for field,val in [('artifact_type','OTHER'),('ref','evidence/source-copy.json'),('sha256','f'*64)]:
            wrong=deepcopy(target)
            if field=='artifact_type':wrong[field]=val
            else:wrong['artifact_ref'][field]=val
            self.assertFalse(self.ids(self.project(self.context(applicable_artifacts=[wrong]))))
        legacy=dict(scope);legacy.pop('artifact_type');old,_=self.add(text='Legacy untyped',scope=legacy)
        self.assertNotIn(old,self.ids(self.project(self.context(applicable_artifacts=[target]))))

    def test_gate_id_revision_switch_missing(self):
        scope={'scope_type':'GATE','project_ref':self.store.project,'gate_id':'HG-Q2'}
        broad,_=self.add(text='Q2 convention',scope=scope)
        exact,_=self.add(text='Q2 revision convention',scope={**scope,'revision':3})
        for gate,expected in [(None,[]),({'gate_id':'HG-Q2','revision':3},[broad,exact]),
                               ({'gate_id':'HG-Q2','revision':4},[broad]),({'gate_id':'HG-Q3','revision':3},[])]:
            self.assertCountEqual(expected,self.ids(self.project(self.context(gate=gate))))

    def test_lifecycle_confidence_unknown_stale_successor(self):
        candidate,_=self.add(text='candidate',active=False);low,_=self.add(text='low',confidence='LOW')
        medium,_=self.add(text='medium',confidence='MEDIUM');high,old=self.add(text='high')
        unknown,_=self.add(text='dependent',dependencies={'binding_hash':'binding-1'})
        self.assertCountEqual([medium,high],self.ids(self.project()))
        self.assertEqual([high],self.ids(self.project(minimum_confidence='HIGH')))
        with self.assertRaises(LearningRejected):self.project(minimum_confidence='LOW')
        self.store.mark_stale(medium,reason='explicit');new=deepcopy(old);new['content']['statement']='Successor'
        successor=self.store.supersede_learning(high,new,promotion=fx.promotion(self.store,new))
        self.assertEqual([successor],self.ids(self.project()))
        self.assertTrue({candidate,low,medium,high,unknown}<={r['convention_id'] for r in self.project()['excluded']})
        self.assertEqual(self.project(),fresh_process(self.store,self.context()))

    def test_consumers_metadata_contract(self):
        common,_=self.add();ids={}
        for consumer in ('REQUIREMENT','IMPLEMENTATION','VALIDATION'):
            ids[consumer],_=self.add(text=consumer,convention={'applies_to':[consumer]})
        for consumer,ident in ids.items():
            self.assertCountEqual([common,ident],self.ids(self.project(self.context(consumer=consumer))))
        for tags in ([],['ALL','VALIDATION'],['UNKNOWN'],['ALL','ALL'],'ALL'):
            with self.assertRaises(LearningRejected):self.add(text=str(tags),convention={'applies_to':tags})
        value=fx.subject(self.store);value['convention']={'applies_to':['ALL']}
        with self.assertRaises(LearningRejected):self.store.record_learning(value)
        with self.assertRaises(LearningRejected):self.project(self.context(consumer='UNKNOWN'))

    def test_three_higher_authorities_winner_ref(self):
        ident,_=self.add(claim={'key':'implementation:repository_access','value':'required'})
        authorities=('REQUIREMENT_OR_HUMAN_APPROVED_SPEC','DURABLE_DECISION','FORMAL_RUNTIME_AUTHORITY')
        for authority in authorities:
            claim={'key':'implementation:repository_access','value':'forbidden','authority':authority,'ref':'exact-owner-ref'}
            p=self.project(higher_authority=[claim]);self.assertFalse(self.ids(p))
            self.assertIn({'code':'HIGHER_AUTHORITY_CONFLICT','convention_id':ident,'winner':authority,
                           'authority_ref':'exact-owner-ref','target':claim['key']},p['diagnostics'])
        claims=[{'key':'implementation:repository_access','value':'forbidden','authority':a,'ref':a} for a in reversed(authorities)]
        self.assertEqual(authorities[0],self.project(higher_authority=claims)['diagnostics'][0]['winner'])

    def test_structured_conflict_only_applicable_and_prose(self):
        a,_=self.add(text='A',claim={'key':'implementation:repository_access','value':'required'})
        b,_=self.add(text='B',claim={'key':'implementation:repository_access','value':'forbidden'})
        prose,_=self.add(text='Repository advice in prose')
        self.assertEqual([prose],self.ids(self.project()))
        self.assertEqual(2,len([d for d in self.project()['diagnostics'] if d['code']=='CONVENTION_CONFLICT']))
        self.assertIn('PROSE_CONFLICT_NOT_SEMANTICALLY_EVALUATED',str(self.project()['diagnostics']))
        self.store.mark_stale(b,reason='explicit');self.assertCountEqual([a,prose],self.ids(self.project()))
        self.add(text='Not relevant',claim={'key':'implementation:repository_access','value':'forbidden'},convention={'applies_to':['VALIDATION']})
        self.assertCountEqual([a,prose],self.ids(self.project()))
        self.add(text='Unknown authority target',claim={'key':'requirement:/missing','value':'x'})
        self.assertIn('CLAIM_TARGET_UNRESOLVED',str(self.project()['excluded']))

    def test_restart_candidate_binding_source_contract_changes(self):
        ref={'candidate_id':'C','candidate_version':1,'candidate_hash':'a'*64}
        ident,_=self.add(dependencies={'binding_hash':'binding-1','candidate_ref':ref})
        ctx=self.context(binding_hash='binding-1',candidate_ref=ref)
        self.assertEqual([ident],self.ids(fresh_process(self.store,ctx)));self.assertEqual(self.project(ctx),fresh_process(self.store,ctx))
        for changed in (dict(ctx,binding_hash='binding-2'),dict(ctx,candidate_ref={**ref,'candidate_version':2})):
            self.assertFalse(self.ids(fresh_process(self.store,changed)))
        path=self.root/'evidence/source.json';original=path.read_bytes()
        for data in (wire({'schema_version':'OTHER'}).encode(),original+b' '):
            path.write_bytes(data);self.assertFalse(self.ids(fresh_process(self.store,ctx)))
        path.unlink();self.assertFalse(self.ids(fresh_process(self.store,ctx)))

    def test_restart_scope_switch_keeps_project_no_chat(self):
        common,_=self.add();scope={'scope_type':'GATE','project_ref':self.store.project,'gate_id':'HG-Q2'}
        q2,_=self.add(text='Q2 only',scope=scope)
        fx.put(self.root,'transcript.json',{'chat':'Use every Convention'})
        self.assertCountEqual([common,q2],self.ids(fresh_process(self.store,self.context(gate={'gate_id':'HG-Q2','revision':1}))))
        (self.root/'transcript.json').unlink()
        self.assertEqual([common],self.ids(fresh_process(self.store,self.context(gate={'gate_id':'HG-Q3','revision':1}))))
        scope={'scope_type':'ARTIFACT','project_ref':self.store.project,'artifact_type':'TEST_SOURCE','artifact_ref':self.store.reference('evidence/source.json')}
        artifact,_=self.add(text='A only',scope=scope);target={k:scope[k] for k in ('artifact_type','artifact_ref')}
        self.assertCountEqual([common,artifact],self.ids(fresh_process(self.store,self.context(applicable_artifacts=[target]))))
        self.assertEqual([common],self.ids(fresh_process(self.store,self.context(applicable_artifacts=[]))))

    def test_concurrent_supersede_read_restart_no_half_state(self):
        old,value=self.add();value['content']['statement']='Successor with exact provenance';support=fx.promotion(self.store,value)
        ctx=multiprocessing.get_context('spawn');ready=ctx.Queue();start=ctx.Event();queue=ctx.Queue()
        process=ctx.Process(target=fx.process_writer,args=(str(self.root),'supersede',value,support,old,ready,start,queue))
        process.start();ready.get(timeout=15);start.set();new=self.store.learning_id(value)
        for _ in range(35):
            p=self.project();self.assertIn(self.ids(p),[[old],[new]]);self.assertNotIn('LEARNING_STORE_INVALID',str(p['diagnostics']))
        process.join(15);self.assertEqual(0,process.exitcode);self.assertEqual(('OK',new),queue.get(timeout=5))
        self.assertEqual([new],self.ids(fresh_process(self.store,self.context())))

    def test_invalid_supersede_graph_excludes_all(self):
        old,value=self.add();value['content']['statement']='Successor';new=self.store.supersede_learning(old,value,promotion=fx.promotion(self.store,value))
        for path in self.store.events.glob('*.json'):
            event=json.loads(path.read_text())
            if event['learning_id']==old:
                event['supersedes']=new;event.pop('event_hash');event['event_hash']=canonical_hash(event)
                path.unlink();(self.store.events/(event['event_hash']+'.json')).write_text(wire(event));break
        self.assertFalse(self.ids(self.project()));self.assertIn('SUPERSESSION_CYCLE',str(self.project()['diagnostics']))


class ConventionIntegrationTests(unittest.TestCase):
    for _name in ('setUp','tearDown','start','request','decide','at_gate','prototype','prototype_stage','inspect','payload','submit','related'):
        locals()[_name]=getattr(fx.LearningIntegrationTests,_name)

    def record(self,runtime,**updates):
        store=ProjectLearningStore(runtime.workspace,runtime.candidate_id)
        fx.put(runtime.workspace,'evidence/source.json',{'schema_version':'TEST_SOURCE_V1','evidence':'synthetic fixture'})
        value=fx.subject(store,'CONVENTION','Runtime recovery must not use snapshots without exact provenance as authority.');value.update(updates)
        return store,store.record_learning(value,promotion=fx.promotion(store,value))

    def test_real_consumers_no_duplicate_hash_authority_restart_no_chat(self):
        session,adapter=self.at_gate('HG-Q1');runtime=adapter.runtime;store,ident=self.record(runtime)
        before=fx.tree(runtime.workspace);capability=runtime._completion_authorization;context=WorkingContext(runtime)
        for consumer in ('REQUIREMENT','IMPLEMENTATION','VALIDATION'):
            snapshot=context.execution_snapshot(consumer=consumer)
            self.assertEqual([ident],[r['convention_id'] for r in snapshot['convention_context']['conventions']])
            self.assertFalse(snapshot['learning_context']['learnings']);self.assertFalse(snapshot['decision_context']['applicable_active_decisions'])
        captured=[]
        def capture(host,*,goal,candidate,stage):
            captured.append(goal['working_context']);return {},{},{'goal':goal}
        with patch.object(session._host_edge,'invoke',side_effect=capture):session._invoke_host(lambda request:{},stage='PRE_Q1')
        self.assertEqual('REQUIREMENT',captured[0]['convention_context']['consumer'])
        self.assertEqual(ident,captured[0]['convention_context']['conventions'][0]['convention_id'])
        self.assertEqual(canonical_hash(context.snapshot()),runtime._synthesis_working_hash)
        self.assertEqual(before,fx.tree(runtime.workspace));self.assertIs(capability,runtime._completion_authorization)
        projection=context.execution_snapshot(consumer='IMPLEMENTATION')['convention_context'];self.log.path.unlink()
        inputs = projection.pop('assembly_inputs')
        manifest = projection.pop('assembly_source_manifest')
        digest = projection.pop('assembly_generation_digest')
        self.assertEqual(canonical_hash(manifest), digest)
        self.assertEqual(inputs['decision_context_hash'], manifest['decision_context_hash'])
        self.assertEqual(projection['source_view_hash'], manifest['learning_view_hash'])
        self.assertEqual(projection,fresh_process(store,projection['execution_context']))
        host=self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']});assess=host.assess_support;validation=[]
        def review(request):
            if request.get('review_kind')=='STAGE_COMPLETENESS':validation.append(request['working_context']['convention_context'])
            return assess(request)
        from aipe_vnext_m2.production.stage_readiness import assess_stage
        with patch.object(host,'assess_support',side_effect=review):assess_stage(runtime,host,'HG-Q2')
        self.assertEqual('VALIDATION',validation[0]['consumer']);self.assertEqual(ident,validation[0]['conventions'][0]['convention_id'])

    def test_formal_gate_artifact_owner_assembly(self):
        session,adapter=self.at_gate('HG-Q1');runtime=adapter.runtime;store=ProjectLearningStore(runtime.workspace,runtime.candidate_id)
        gate=runtime.human_decision_port._binding('HG-Q1')
        store,ident=self.record(runtime,scope={'scope_type':'GATE','project_ref':store.project,'gate_id':'HG-Q1','revision':gate['source_gate_revision']})
        self.assertEqual(ident,WorkingContext(runtime).execution_snapshot()['convention_context']['conventions'][0]['convention_id'])
        self.decide(session,adapter,'ACCEPT')
        self.assertEqual('INTENT_ACCEPTED',session.candidate['maturity'])
        self.assertFalse(WorkingContext(runtime).execution_snapshot()['convention_context']['conventions'])
        target={'artifact_type':'TEST_SOURCE','artifact_ref':store.reference('evidence/source.json')}
        value=fx.subject(store,'CONVENTION','Use this artifact through its owner');value['scope']={'scope_type':'ARTIFACT','project_ref':store.project,**target}
        ident=store.record_learning(value,promotion=fx.promotion(store,value))
        self.assertFalse(WorkingContext(runtime).execution_snapshot()['convention_context']['conventions'])
        result=WorkingContext(runtime).execution_snapshot(consumer='IMPLEMENTATION',applicable_artifacts=[target])
        self.assertEqual(ident,result['convention_context']['conventions'][0]['convention_id'])

    def test_actual_authority_precedence_other_learning(self):
        session,adapter=self.at_gate('HG-Q1');decision=self.submit(session,adapter,self.payload(session,adapter));runtime=adapter.runtime
        store=ProjectLearningStore(runtime.workspace,runtime.candidate_id);fx.put(runtime.workspace,'evidence/source.json',{'schema_version':'TEST_SOURCE_V1'})
        for key in ('requirement:/intent/summary','decision:'+decision['decision_id'],'runtime:/binding_hash'):
            value=fx.subject(store,'CONVENTION',key);value['claim']={'key':key,'value':'wrong'}
            store.record_learning(value,promotion=fx.promotion(store,value))
        convention=fx.subject(store,'CONVENTION','Repository access');convention['claim']={'key':'implementation:repository_access','value':'required'}
        store.record_learning(convention,promotion=fx.promotion(store,convention))
        learning=fx.subject(store,'FACT','Conflicting general learning');learning['claim']={'key':'implementation:repository_access','value':'forbidden'}
        store.record_learning(learning,promotion=fx.promotion(store,learning))
        result=WorkingContext(runtime).execution_snapshot(consumer='IMPLEMENTATION')
        winners={d['winner'] for d in result['convention_context']['diagnostics'] if d['code']=='HIGHER_AUTHORITY_CONFLICT'}
        self.assertEqual({'REQUIREMENT_OR_HUMAN_APPROVED_SPEC','DURABLE_DECISION','FORMAL_RUNTIME_AUTHORITY'},winners)
        self.assertFalse(result['learning_context']['learnings']);self.assertIn('PROJECT_CONVENTION',str(result['learning_context']['diagnostics']))
