"""Project learning lifecycle, process safety and real consumer qualification."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.knowledge.learnings import ProjectLearningStore, LearningRejected, TYPES, wire
from aipe_vnext_m2.production.learning_context import project_learning_context
from aipe_vnext_m2.production.progression import WorkingContext
from tests.m2 import test_durable_decision_contract as decision_fixtures
from tests.m2.test_runtime_authority_inspection import tree


def put(root, name, value):
    path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(wire(value));return name


def subject(store, kind='FACT', text='Known project fact'):
    ref=store.reference('evidence/source.json',contract_version='TEST_SOURCE_V1')
    content={'statement':text}
    if kind=='PITFALL':
        content={'what_happened':text,'trigger':'Old snapshot reused','consequence':'Provenance unknown',
                 'mitigation':'Require exact revision provenance from its owner'}
    return {'learning_type':kind,'content':content,'scope':{'scope_type':'PROJECT','project_ref':store.project},
            'source':{'kind':'VALIDATION_EVIDENCE','identity':'source-1','refs':[ref]},'evidence_refs':[ref],
            'confidence':'HIGH','provenance':{'producer':'targeted-test','method':'explicit API; synthetic evidence'}}


def promotion(store,value,human=False):
    digest=canonical_hash(value);refs=[]
    for n in range(1 if human else 2):
        receipt={'schema_version':'AIPE_LEARNING_SUPPORT_V1','project_ref':store.project,'subject_hash':digest,
                 'event_id':f'{digest}:{n}','actor':'DETERMINISTIC_VALIDATOR','outcome':'PASS','validator':'targeted-check-v1'}
        if human:receipt.update(actor='HUMAN',action='CONFIRM_PROJECT_LEARNING',persistence='PROJECT',human_source_ref='evidence/source.json')
        name=put(store.workspace,f'evidence/support-{digest}-{n}.json',receipt)
        refs.append(store.reference(name,contract_version='AIPE_LEARNING_SUPPORT_V1'))
    return {'policy':'HUMAN_EXPLICIT_V1' if human else 'REPEATED_DETERMINISTIC_EVIDENCE_V1','refs':refs}


def process_writer(root,action,value,support,old,ready,start,queue):
    store=ProjectLearningStore(root,'C');ready.put(os.getpid());start.wait(15)
    try:
        ident=(store.supersede_learning(old,value,promotion=support) if action=='supersede'
               else store.record_learning(value,promotion=support))
        queue.put(('OK',ident))
    except LearningRejected as exc:queue.put(('REJECTED',str(exc)))


def restart(store):
    code='''import json,sys
from aipe_vnext_m2.knowledge.learnings import ProjectLearningStore
from aipe_vnext_m2.production.learning_context import project_learning_context
v=ProjectLearningStore(sys.argv[1],sys.argv[2]).read_view()
print(json.dumps({'view':v.to_dict(),'projection':project_learning_context(v).to_dict()}))
'''
    return json.loads(subprocess.check_output([sys.executable,'-c',code,str(store.workspace),store.project['candidate_id']],text=True))


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        put(self.root,'human-decisions/session.json',{'candidate_id':'C','workspace':str(self.root),
            'production_binding_hash':'binding-1','product_session_id':'session-1'})
        put(self.root,'evidence/source.json',{'schema_version':'TEST_SOURCE_V1','actor':'HUMAN',
            'raw_human_input':'Keep as project knowledge','persistence':'PROJECT'})
        self.store=ProjectLearningStore(self.root,'C')

    def tearDown(self):self.tmp.cleanup()

    def active(self,kind='FACT',text='Known project fact',**updates):
        value=subject(self.store,kind,text);value.update(updates);support=promotion(self.store,value,human=kind=='PREFERENCE')
        return self.store.record_learning(value,promotion=support),value,support

    def test_types_empty_read_only_immutable_filters(self):
        before=tree(self.root)
        with patch.object(Path,'mkdir',side_effect=AssertionError('READ_WRITE')):empty=self.store.read_view()
        self.assertEqual(before,tree(self.root));self.assertEqual([],empty.to_dict()['learnings'])
        for kind in TYPES:self.active(kind)
        view=self.store.read_view();self.assertEqual(5,len(view.to_dict()['active_learnings']))
        self.assertEqual(1,len(view.select(learning_type='CONVENTION',freshness='FRESH',confidence='HIGH')))
        with self.assertRaises(FrozenInstanceError):view.payload_json='{}'
        view.to_dict()['learnings'].clear();self.assertEqual(5,len(view.to_dict()['learnings']))

    def test_candidate_promotion_stale(self):
        value=subject(self.store);ident=self.store.record_learning(value)
        self.assertEqual([ident],self.store.read_view().to_dict()['candidate_learnings'])
        self.assertFalse(project_learning_context(self.store.read_view()).to_dict()['learnings'])
        support=promotion(self.store,value)
        for _ in range(2):self.store.promote_learning(ident,promotion=support)
        self.assertEqual([ident],self.store.read_view().to_dict()['active_learnings'])
        self.store.mark_stale(ident,reason='Known fixture limitation')
        self.assertEqual([ident],self.store.read_view().to_dict()['stale_learnings'])
        self.assertFalse(project_learning_context(self.store.read_view()).to_dict()['learnings'])
        with self.assertRaises(LearningRejected):self.store.promote_learning(ident,promotion=support)

    def test_duplicate_identity_coexistence(self):
        ident,value,support=self.active();before=tree(self.store.root)
        self.assertEqual(ident,ProjectLearningStore(self.root,'C').record_learning(value,promotion=support))
        self.assertEqual(before,tree(self.store.root))
        changed=deepcopy(value);changed['content']['statement']='  Known project fact  '
        self.assertEqual(ident,self.store.learning_id(changed))
        with self.assertRaisesRegex(LearningRejected,'LOGICAL_IDENTITY_CONFLICT'):self.store.record_learning(changed)
        self.active(text='Another coexisting fact');self.assertEqual(2,len(self.store.read_view().to_dict()['active_learnings']))

    def test_supersede_explicit_atomic_immutable(self):
        ident,value,_=self.active();old_bytes={p:p.read_bytes() for p in self.store.events.glob('*.json')}
        value['content']['statement']='Corrected fact';support=promotion(self.store,value)
        new=self.store.supersede_learning(ident,value,promotion=support)
        self.assertEqual(new,self.store.supersede_learning(ident,value,promotion=support))
        self.assertTrue(all(p.read_bytes()==data for p,data in old_bytes.items()))
        rows={r['learning_id']:r for r in self.store.read_view().to_dict()['learnings']}
        self.assertEqual(('SUPERSEDED','STALE',new),tuple(rows[ident][k] for k in ('status','freshness','superseded_by')))
        self.assertEqual([new],[r['learning_id'] for r in project_learning_context(self.store.read_view()).to_dict()['learnings']])
        value['content']['statement']='Competing fact'
        with self.assertRaisesRegex(LearningRejected,'COMPETING_SUCCESSOR'):
            self.store.supersede_learning(ident,value,promotion=promotion(self.store,value))

    def test_invalid_writer_inputs(self):
        mutations=[lambda v:v.update(learning_type='MEMORY'),lambda v:v['scope'].update(scope_type='PAGE'),
            lambda v:v['source'].update(kind='MODEL_INFERRED'),
            lambda v:v['source']['refs'][0].update(project_ref={'candidate_id':'OTHER'}),
            lambda v:v['source']['refs'][0].update(ref='../escape'),lambda v:v.update(provenance={}),
            lambda v:v.update(confidence='CERTAIN'),lambda v:v.update(learning_type='PITFALL'),
            lambda v:v['scope'].update(project_ref={})]
        for mutate in mutations:
            value=subject(self.store);mutate(value)
            with self.assertRaises(ValueError):self.store.record_learning(value)
        self.assertEqual([],self.store.read_view().to_dict()['learnings'])
        with self.assertRaises(LearningRejected):self.store.supersede_learning('missing',subject(self.store),promotion=promotion(self.store,subject(self.store)))
        with self.assertRaises(LearningRejected):ProjectLearningStore(self.root,'foreign').record_learning(subject(self.store))

    def test_promotion_policy_confidence_not_authority(self):
        for kind,source_kind in [('FACT','RUNTIME_OBSERVED'),('PREFERENCE','VALIDATION_EVIDENCE')]:
            value=subject(self.store,kind);value['source']['kind']=source_kind
            with self.assertRaises(LearningRejected):self.store.record_learning(value,promotion=promotion(self.store,value))
        value=subject(self.store);support=promotion(self.store,value);support['refs']=support['refs'][:1]
        with self.assertRaises(LearningRejected):self.store.record_learning(value,promotion=support)
        support=promotion(self.store,value);value['content']['statement']='changed after confirmation'
        with self.assertRaises(LearningRejected):self.store.record_learning(value,promotion=support)
        ident=self.store.record_learning(value);self.assertEqual([ident],self.store.read_view().to_dict()['candidate_learnings'])

    def test_human_preference_project_not_task(self):
        value=subject(self.store,'PREFERENCE');value['source']['kind']='HUMAN_EXPLICIT'
        self.store.record_learning(value,promotion=promotion(self.store,value,human=True))
        source=json.loads((self.root/'evidence/source.json').read_text());source['persistence']='TASK';put(self.root,'evidence/source.json',source)
        value=subject(self.store,'PREFERENCE','Another preference');value['source']['kind']='HUMAN_EXPLICIT'
        with self.assertRaisesRegex(LearningRejected,'HUMAN_PROJECT_SOURCE_REQUIRED'):
            self.store.record_learning(value,promotion=promotion(self.store,value,human=True))

    def test_freshness_missing_changed_contract(self):
        self.active();source=self.root/'evidence/source.json';original=source.read_bytes()
        for data,code in [(None,'SOURCE_REF_MISSING'),(original+b' ','ARTIFACT_IDENTITY_CHANGED'),
                          (b'{"schema_version":"V2"}','SOURCE_CONTRACT_VERSION_MISMATCH')]:
            if data is None:source.unlink()
            else:source.write_bytes(data)
            view=self.store.read_view();self.assertEqual('STALE',view.to_dict()['learnings'][0]['freshness'])
            self.assertIn(code,str(view.to_dict()['diagnostics']));self.assertFalse(project_learning_context(view).to_dict()['learnings'])
            source.write_bytes(original)
        self.assertEqual('FRESH',self.store.read_view().to_dict()['learnings'][0]['freshness'])

    def test_binding_candidate_unknown(self):
        ref={'candidate_id':'C','candidate_version':1,'candidate_hash':'a'*64}
        self.active(dependencies={'binding_hash':'binding-1','candidate_ref':ref})
        self.assertEqual('UNKNOWN',self.store.read_view().to_dict()['learnings'][0]['freshness'])
        self.assertFalse(project_learning_context(self.store.read_view()).to_dict()['learnings'])
        self.assertEqual('FRESH',self.store.read_view(binding_hash='binding-1',candidate_ref=ref).to_dict()['learnings'][0]['freshness'])
        for binding,candidate,code in [('binding-2',ref,'BINDING_CHANGED'),('binding-1',{**ref,'candidate_version':2},'CANDIDATE_IDENTITY_CHANGED')]:
            self.assertIn(code,str(self.store.read_view(binding_hash=binding,candidate_ref=candidate).to_dict()['diagnostics']))

    def test_projection_scope_confidence_no_io(self):
        self.active(confidence='LOW')
        art=subject(self.store,'OPERATIONAL');art['scope']={'scope_type':'ARTIFACT','project_ref':self.store.project,'artifact_ref':self.store.reference('evidence/source.json')}
        gate=subject(self.store,'CONVENTION');gate['scope']={'scope_type':'GATE','project_ref':self.store.project,'gate_id':'HG-Q2','revision':2}
        for value in (art,gate):self.store.record_learning(value,promotion=promotion(self.store,value))
        view=self.store.read_view()
        with patch.object(Path,'read_bytes',side_effect=AssertionError('PROJECTION_IO')):
            self.assertFalse(project_learning_context(view).to_dict()['learnings'])
            result=project_learning_context(view,applicability={'artifact_refs':[art['scope']['artifact_ref']],'gate_id':'HG-Q2','revision':2})
        self.assertEqual(2,len(result.to_dict()['learnings']));self.assertFalse(result.to_dict()['execution_authorization'])
        self.assertTrue(all(r['advisory'] for r in result.to_dict()['learnings']))
        with self.assertRaises(FrozenInstanceError):result.payload_json='{}'
        with self.assertRaises(LearningRejected):project_learning_context(view,minimum_confidence='LOW')

    def test_precedence_conflicts(self):
        higher=[]
        for authority in ('REQUIREMENT_OR_HUMAN_APPROVED_SPEC','DURABLE_DECISION','FORMAL_RUNTIME_AUTHORITY'):
            self.active(text=authority,claim={'key':authority,'value':'allow'})
            higher.append({'authority':authority,'ref':'original:'+authority,'key':authority,'value':'deny'})
        before=deepcopy(higher);result=project_learning_context(self.store.read_view(),higher_authority=higher).to_dict()
        self.assertEqual(before,higher);self.assertFalse(result['learnings'])
        self.assertEqual(3,len([d for d in result['diagnostics'] if d['code']=='HIGHER_AUTHORITY_CONFLICT']))

    def test_corruption_partial_and_atomic_failure(self):
        value=subject(self.store)
        with patch('os.replace',side_effect=OSError('injected publication failure')):
            with self.assertRaises(OSError):self.store.record_learning(value)
        self.assertFalse(self.store.read_view().to_dict()['learnings']);self.assertFalse(list(self.store.events.glob('.pending-*')))
        self.active();put(self.store.events,'.pending-crash',{'partial':'unpublished'})
        self.assertEqual('COMPLETE',self.store.read_view().to_dict()['status'])
        next(self.store.events.glob('*.json')).write_text('{}')
        view=self.store.read_view();self.assertEqual('INVALID',view.to_dict()['status'])
        self.assertFalse(project_learning_context(view).to_dict()['learnings'])
        with self.assertRaises(LearningRejected):self.store.record_learning(subject(self.store,'OPERATIONAL'))

    def parallel(self,cases):
        ctx=multiprocessing.get_context('spawn');ready=ctx.Queue();queue=ctx.Queue();start=ctx.Event()
        workers=[ctx.Process(target=process_writer,args=(str(self.root),*case,ready,start,queue)) for case in cases]
        for worker in workers:worker.start()
        pids=[ready.get(timeout=20) for _ in workers];self.assertEqual(len(workers),len(set(pids)))
        start.set();results=[queue.get(timeout=20) for _ in workers]
        for worker in workers:worker.join(20);self.assertEqual(0,worker.exitcode)
        return results

    def test_multiprocess_new_duplicate_supersede(self):
        one=subject(self.store);two=subject(self.store,'OPERATIONAL')
        self.assertTrue(all(r[0]=='OK' for r in self.parallel([('new',v,promotion(self.store,v),None) for v in (one,two)])))
        duplicate=subject(self.store,'CONVENTION');support=promotion(self.store,duplicate)
        results=self.parallel([('new',duplicate,support,None)]*3)
        self.assertEqual(1,len({r[1] for r in results}));self.assertTrue(all(r[0]=='OK' for r in results))
        old=self.store.learning_id(one);values=[subject(self.store,text=x) for x in ('new A','new B')]
        results=self.parallel([('supersede',v,promotion(self.store,v),old) for v in values])
        self.assertEqual(['OK','REJECTED'],sorted(r[0] for r in results));self.assertIn('COMPETING_SUCCESSOR',str(results))
        self.assertEqual(1,len(self.store.read_view().to_dict()['superseded_learnings']))

    def test_source_project_binding_and_supersede_scope(self):
        ident,value,_=self.active()
        scoped=subject(self.store,text='Replacement')
        scoped['scope']={'scope_type':'GATE','project_ref':self.store.project,'gate_id':'HG-Q1','revision':1}
        with self.assertRaisesRegex(LearningRejected,'INCOMPATIBLE_SUPERSEDE_SCOPE'):
            self.store.supersede_learning(ident,scoped,promotion=promotion(self.store,scoped))
        with self.assertRaisesRegex(LearningRejected,'CANDIDATE_CANNOT_SUPERSEDE'):
            self.store.supersede_learning(ident,subject(self.store,text='Candidate replacement'),promotion=None)
        data={'schema_version':'TEST_SOURCE_V1','project_ref':{**self.store.project,'candidate_id':'FOREIGN'}}
        put(self.root,'evidence/source.json',data)
        value=subject(self.store,text='Foreign source')
        with self.assertRaisesRegex(LearningRejected,'CROSS_PROJECT_SOURCE'):self.store.record_learning(value)

    def test_read_rejects_supersession_cycle_and_duplicate_successors(self):
        first,one,_=self.active()
        two=subject(self.store,text='Second')
        second=self.store.supersede_learning(first,two,promotion=promotion(self.store,two))
        events={json.loads(p.read_text())['learning_id']:(p,json.loads(p.read_text())) for p in self.store.events.glob('*.json')}
        path,event=events[first];path.unlink();event['supersedes']=second;event.pop('event_hash')
        event['event_hash']=canonical_hash(event)
        (self.store.events/(event['event_hash']+'.json')).write_text(wire(event))
        self.assertEqual('INVALID',self.store.read_view().to_dict()['status'])
        self.assertIn('SUPERSESSION_CYCLE',str(self.store.read_view().to_dict()['diagnostics']))

    def test_restart_new_interpreter(self):
        self.active('PITFALL');view=self.store.read_view()
        self.assertEqual({'view':view.to_dict(),'projection':project_learning_context(view).to_dict()},restart(self.store))


class LearningIntegrationTests(unittest.TestCase):
    for _name in ('setUp','tearDown','start','request','decide','at_gate','prototype','prototype_stage','inspect','payload','submit','related'):
        locals()[_name]=getattr(decision_fixtures.DurableDecisionIntegrationTests,_name)

    def test_real_report_pitfall_host_restart_authority_unchanged(self):
        session,adapter=self.at_gate('HG-Q1');runtime=adapter.runtime
        store=ProjectLearningStore(runtime.workspace,runtime.candidate_id)
        task=Path(__file__).resolve().parents[4]
        report=task.parent/'AIPE_5_1_E1_Q3_SNAPSHOT_OWNER_CONTRACT_01/IMPLEMENTATION_REPORT.md'
        self.assertTrue(report.is_file(),report)
        put(runtime.workspace,'evidence/source.json',{'schema_version':'TEST_SOURCE_V1','report_sha256':hashlib.sha256(report.read_bytes()).hexdigest()})
        copied=runtime.workspace/'evidence/BLOCKED_Q3_SNAPSHOT_OWNER_CONTRACT_01.md';copied.write_bytes(report.read_bytes())
        value=subject(store,'PITFALL','Runtime snapshot without exact revision provenance cannot support safe Formal Q3 recovery.')
        value['source']['identity']='BLOCKED_Q3_SNAPSHOT_OWNER_CONTRACT_01'
        value['source']['refs'].append(store.reference(str(copied.relative_to(runtime.workspace))))
        value['evidence_refs']=list(value['source']['refs']);support=promotion(store,value)
        before=tree(runtime.workspace);capability=runtime._completion_authorization
        ident=store.record_learning(value,promotion=support);working=WorkingContext(runtime).execution_snapshot()
        self.assertEqual([ident],[r['learning_id'] for r in working['learning_context']['learnings']])
        self.assertFalse(working['decision_context']['applicable_active_decisions']);self.assertIs(capability,runtime._completion_authorization)
        self.assertEqual(before,{k:v for k,v in tree(runtime.workspace).items() if not k.startswith('project-learnings')})
        captured=[]
        def capture(host,*,goal,candidate,stage):
            captured.append(goal['working_context']['learning_context']);return {},{},{'goal':goal}
        with patch.object(session._host_edge,'invoke',side_effect=capture):session._invoke_host(lambda request:{},stage='PRE_Q1')
        self.assertEqual(working['learning_context'],captured[0])
        self.assertEqual(canonical_hash(WorkingContext(runtime).snapshot()),runtime._synthesis_working_hash)
        self.log.path.unlink()  # Re-reading knowledge requires no platform transcript.
        projection = dict(working['learning_context'])
        inputs = projection.pop('assembly_inputs')
        self.assertEqual(canonical_hash(working['decision_context']), inputs['decision_context_hash'])
        self.assertEqual(working['convention_context']['assembly_inputs'], inputs)
        # Standalone projection has no live runtime assembly provenance.
        self.assertEqual({'view':store.read_view().to_dict(),'projection':projection},restart(store))

    def test_actual_decision_requirement_conflict_validation_consumer(self):
        session,adapter=self.at_gate('HG-Q1');decision=self.submit(session,adapter,self.payload(session,adapter))
        runtime=adapter.runtime;store=ProjectLearningStore(runtime.workspace,runtime.candidate_id)
        put(runtime.workspace,'evidence/source.json',{'schema_version':'TEST_SOURCE_V1','evidence':'test'})
        for key in ('decision:'+decision['decision_id'],'requirement:/intent/summary'):
            value=subject(store,text=key);value['claim']={'key':key,'value':'conflicting replacement'}
            store.record_learning(value,promotion=promotion(store,value))
        working=WorkingContext(runtime).execution_snapshot();self.assertFalse(working['learning_context']['learnings'])
        self.assertEqual(decision['decision_id'],working['decision_context']['applicable_active_decisions'][0]['decision_id'])
        self.assertEqual(2,len([d for d in working['learning_context']['diagnostics'] if d['code']=='HIGHER_AUTHORITY_CONFLICT']))
        captured=[];host=self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']});assess=host.assess_support
        def capture(request):
            if request.get('review_kind')=='STAGE_COMPLETENESS':captured.append(request['working_context']['learning_context'])
            return assess(request)
        with patch.object(host,'assess_support',side_effect=capture):self.request(session,adapter,host=host)
        self.assertTrue(captured);self.assertFalse(captured[0]['learnings'])
