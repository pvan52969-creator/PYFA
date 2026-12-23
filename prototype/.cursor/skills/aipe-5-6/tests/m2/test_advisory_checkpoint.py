"""Real persisted runtime fixtures; no live Human/Host or execution recovery."""
from copy import deepcopy
import json
import multiprocessing
import os
import shutil
import tempfile
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
from aipe_vnext_m2.knowledge.checkpoints import AdvisoryCheckpointStore, CheckpointRejected, BOUNDARIES
from aipe_vnext_m2.knowledge.learnings import ProjectLearningStore, wire
from tests.m2 import test_project_learnings as fx


def process_write(root, candidate, ready, start, output):
    ready.put(True); start.wait(20)
    try:
        store = AdvisoryCheckpointStore(root, candidate)
        value = store.refresh_advisory_checkpoint(production_binding=resolve_active_production_quick_binding())
        output.put(('OK', value.to_dict()['generation']))
    except Exception as exc:
        output.put(('ERROR', str(exc)))


def restart(store, ident=None, env=None):
    code = '''import json,sys
from aipe_vnext_m2.knowledge.checkpoints import AdvisoryCheckpointStore
from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
s=AdvisoryCheckpointStore(sys.argv[1],sys.argv[2])
v=s.bootstrap(production_binding=resolve_active_production_quick_binding(),checkpoint_id=json.loads(sys.argv[3]))
print(json.dumps({'view':v.to_dict(),'summary':v.summary()}))'''
    return json.loads(subprocess.check_output([sys.executable, '-c', code, str(store.workspace),
                      store.project['candidate_id'], json.dumps(ident)], text=True, env=env))


class CheckpointTests(unittest.TestCase):
    for _name in ('setUp','tearDown','start','request','decide','at_gate','prototype','prototype_stage','inspect','payload','submit','related'):
        locals()[_name] = getattr(fx.LearningIntegrationTests, _name)

    def setup_checkpoint(self, gate='HG-Q1'):
        session, adapter = self.at_gate(gate)
        store = AdvisoryCheckpointStore(session._workspace, session._candidate_id)
        return session, adapter, store

    def create(self, session, store):
        return store.create_advisory_checkpoint(production_binding=session._runtime_binding).to_dict()

    def view(self, session, store, ident=None):
        return store.validate(production_binding=session._runtime_binding, checkpoint_id=ident).to_dict()

    def knowledge(self, session, kind='FACT', **updates):
        store = ProjectLearningStore(session._workspace, session._candidate_id)
        if not (store.workspace/'evidence/source.json').exists():
            fx.put(store.workspace, 'evidence/source.json', {'schema_version':'TEST_SOURCE_V1'})
        value = fx.subject(store, kind, 'Formal Q3 full crash recovery deferred; inspect exact sources.')
        value.update(updates)
        ident = store.record_learning(value, promotion=fx.promotion(store, value))
        return store, ident, value

    def test_creation_fresh_lineage_no_execution_no_payload(self):
        s,a,store = self.setup_checkpoint(); knowledge,ident,_ = self.knowledge(s,'CONVENTION')
        before = fx.tree(s._workspace); capability = a.runtime._completion_authorization
        from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
        with patch.object(FormalProductGateRuntime,'__init__',side_effect=AssertionError('runtime construction')), \
             patch.object(s._host_edge,'invoke',side_effect=AssertionError('Host called')) as host:
            first = self.create(s,store)
            result = self.view(s,store)
            self.assertEqual('FRESH',result['freshness'],result)
            second = self.create(s,store)
            self.assertEqual('FRESH',self.view(s,store,first['checkpoint_id'])['freshness'])
            self.assertEqual(0,host.call_count)
        self.assertEqual(before,{k:v for k,v in fx.tree(s._workspace).items() if not k.startswith('advisory-checkpoints')})
        self.assertIs(capability,a.runtime._completion_authorization)
        self.assertEqual(first['checkpoint_id'],second['previous_checkpoint_ref'])
        self.assertEqual([1,2],[first['generation'],second['generation']])
        self.assertEqual(first,json.loads((store.history/'00000001.json').read_text()))
        self.assertEqual([ident],result['current']['convention_refs'])
        text=wire(first)
        for key in ('decision_payload','content','runtime_capabilities','completion_authorization','runtime_seal','nonce','working_context','executor_handle'):
            self.assertNotIn('"'+key+'"',text)
        self.assertEqual(BOUNDARIES,first['unsupported_recovery_boundaries'])
        self.assertFalse(first['next_recommended_action']['execution_authorization'])
        self.assertTrue(first['recorded']['last_known_safe_milestone']['authority_refs'])

    def test_learning_partial_stale_supersede_and_source_removed(self):
        s,a,store=self.setup_checkpoint();knowledge,old,value=self.knowledge(s)
        cp=self.create(s,store);value['content']['statement']='New current learning'
        new=knowledge.supersede_learning(old,value,promotion=fx.promotion(knowledge,value))
        result=self.view(s,store)
        self.assertEqual('PARTIALLY_STALE',result['freshness'],result)
        self.assertEqual(['learning_context'],result['stale_components'])
        self.assertEqual([new],result['current']['learning_refs'])
        self.assertEqual([old],result['recorded']['learning_refs'])
        self.create(s,store);knowledge.mark_stale(new,reason='Explicitly stale')
        self.assertEqual('PARTIALLY_STALE',self.view(s,store)['freshness'])
        (knowledge.workspace/'evidence/source.json').unlink()
        self.assertFalse(self.view(s,store)['current']['learning_refs'])

    def test_convention_scope_partial_stale(self):
        s,a,store=self.setup_checkpoint();knowledge,old,value=self.knowledge(s,'CONVENTION')
        self.create(s,store)
        value['scope']={'scope_type':'GATE','project_ref':knowledge.project,'gate_id':'HG-Q3'}
        value['content']['statement']='Only Q3 convention'
        knowledge.mark_stale(old,reason='Scope replaced explicitly')
        knowledge.record_learning(value,promotion=fx.promotion(knowledge,value))
        result=self.view(s,store)
        self.assertEqual('PARTIALLY_STALE',result['freshness'],result)
        self.assertEqual(['convention_context'],result['stale_components'])
        self.assertFalse(result['current']['convention_refs'])

    def test_candidate_gate_change_new_process(self):
        s,a,store=self.setup_checkpoint('HG-Q2');cp=self.create(s,store)
        self.decide(s,a);self.request(s,a)
        result=restart(store)['view']
        self.assertEqual('STALE',result['freshness'],result)
        self.assertIn('candidate',result['stale_components']);self.assertIn('gate',result['stale_components'])
        self.assertEqual('HG-Q2',result['recorded']['current_gate']['gate_id'])
        self.assertEqual('HG-Q3',result['current']['current_gate']['gate_id'])

    def test_decision_update_no_old_active(self):
        s,a,store=self.setup_checkpoint();payload=self.payload(s,a);old=self.submit(s,a,payload)
        self.create(s,store);self.request(s,a)
        update=self.related(payload,old,'SUPERSEDE');update['decision_payload']['statement']='Only Human can approve changes.'
        new=self.submit(s,a,update);result=self.view(s,store)
        self.assertEqual('STALE',result['freshness'],result)
        self.assertIn('decision_view',result['stale_components'])
        self.assertIn('decision_context',result['stale_components'])
        self.assertEqual([new['decision_id']],result['current']['active_decision_refs'])
        self.assertNotIn(old['decision_id'],[r['decision_id'] for r in result['working_context_sections']['decision_context']['applicable_active_decisions']])

    def test_restart_no_chat_representative(self):
        s,a,store=self.setup_checkpoint();self.submit(s,a,self.payload(s,a))
        self.knowledge(s,'PITFALL');self.knowledge(s,'CONVENTION')
        cp=self.create(s,store);before=(store.history/'00000001.json').read_bytes()
        self.log.path.unlink()
        first=restart(store);second=restart(store)
        self.assertEqual('FRESH',first['view']['freshness'],first)
        self.assertEqual(first,second)
        self.assertEqual(before,(store.history/'00000001.json').read_bytes())
        self.assertIn('no execution authorization',first['summary'])
        self.assertIn('FORMAL_Q3_FULL_CRASH_RECOVERY_UNSUPPORTED',first['summary'])
        self.assertTrue(first['view']['working_context_sections']['convention_context']['conventions'])
        self.assertTrue(first['view']['working_context_sections']['decision_context']['applicable_active_decisions'])

    def test_invalid_missing_tamper_foreign_and_no_write(self):
        s,a,store=self.setup_checkpoint();before=fx.tree(s._workspace)
        self.assertEqual('INVALID',self.view(s,store)['freshness']);self.assertEqual(before,fx.tree(s._workspace))
        cp=self.create(s,store);p=store.history/'00000001.json';p.write_text('{}')
        self.assertEqual('INVALID',self.view(s,store)['freshness'])
        p.write_text(wire(cp));bad=deepcopy(cp);bad['recorded']['runtime_token']='forbidden'
        bad['checkpoint_id']=canonical_hash({k:v for k,v in bad.items() if k!='checkpoint_id'});p.write_text(wire(bad))
        self.assertEqual('INVALID',self.view(s,store)['freshness'])
        with self.assertRaises(CheckpointRejected):self.create(s,store)
        p.write_text(wire(cp));foreign=AdvisoryCheckpointStore(s._workspace,'other')
        self.assertEqual('INVALID',self.view(s,foreign)['freshness'])

    def test_concurrent_process_refresh(self):
        s,a,store=self.setup_checkpoint();self.create(s,store)
        ctx=multiprocessing.get_context('spawn');ready=ctx.Queue();out=ctx.Queue();start=ctx.Event()
        processes=[ctx.Process(target=process_write,args=(str(store.workspace),store.project['candidate_id'],ready,start,out)) for _ in range(3)]
        for p in processes:p.start()
        for _ in processes:ready.get(timeout=30)
        start.set()
        for p in processes:p.join(40);self.assertEqual(0,p.exitcode)
        results=[out.get(timeout=5) for _ in processes]
        self.assertCountEqual([('OK',2),('OK',3),('OK',4)],results)
        self.assertEqual(4,store.latest().to_dict()['generation'])
        self.assertEqual('FRESH',restart(store)['view']['freshness'])

    def test_binding_change_blocks_new_process(self):
        s,a,store=self.setup_checkpoint();self.create(s,store)
        from aipe_vnext_m2.governance.runtime_activation import (
            _prepare_production_quick_binding, _activate_prepared_production_quick_binding)
        from tests.m2.authority_fixture import TREE
        other=self.fx.fx.root/'other-skill'
        shutil.copytree(TREE,other,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        module=other/'scripts/lib/aipe_vnext_m2/production/quick.py'
        module.write_bytes(module.read_bytes()+b'\n# Synthetic alternate binding fixture.\n')
        binding=_prepare_production_quick_binding(skill_root=other,qualification_hash='3'*64)
        _activate_prepared_production_quick_binding(binding.binding_id)
        result=restart(store)['view']
        self.assertEqual('INVALID',result['freshness']);self.assertTrue(result['recovery_blocked'])
        self.assertFalse(result['working_context_sections'])
        self.assertIn('AUTHORITY_INSPECTION_NOT_COMPLETE',str(result['diagnostics']))

    def test_evidence_tamper_and_missing_candidate_invalid(self):
        s,a,store=self.setup_checkpoint();cp=self.create(s,store)
        path=Path(cp['recorded']['last_known_safe_milestone']['authority_refs'][0]['ref'])
        before=path.read_bytes();path.write_bytes(b'{}')
        self.assertEqual('INVALID',self.view(s,store)['freshness'])
        path.write_bytes(before);path.unlink()
        self.assertEqual('INVALID',restart(store)['view']['freshness'])
        path.write_bytes(before)

    def test_orphan_temp_and_broken_lineage_fail_closed(self):
        s,a,store=self.setup_checkpoint();cp=self.create(s,store)
        (store.history/'.pending-crash').write_text('{')
        self.assertEqual('FRESH',self.view(s,store)['freshness'])
        second=self.create(s,store);self.assertEqual(2,second['generation'])
        (store.history/'00000001.json').unlink()
        self.assertEqual('INVALID',self.view(s,store)['freshness'])
        with self.assertRaises(CheckpointRejected):self.create(s,store)

    def test_same_gate_revision_changed(self):
        s,a,store=self.setup_checkpoint();first=self.create(s,store)
        self.assertEqual('REVISE',self.decide(s,a,'REVISE: 调整后再审')['outcome'])
        self.request(s,a)
        result=self.view(s,store)
        self.assertEqual('STALE',result['freshness'],result)
        self.assertEqual(first['recorded']['current_gate']['gate_id'],result['current']['current_gate']['gate_id'])
        self.assertNotEqual(first['recorded']['current_gate']['revision'],result['current']['current_gate']['revision'])


class TwoProcessRestartTests(unittest.TestCase):
    def test_process_a_exits_before_process_b_no_memory(self):
        code = """import json,os
from pathlib import Path
from tests.m2.test_advisory_checkpoint import CheckpointTests
from tests.m2 import test_project_learnings as fx
from aipe_vnext_m2.knowledge.learnings import ProjectLearningStore
t=CheckpointTests();t.setUp();s,a,store=t.setup_checkpoint()
t.submit(s,a,t.payload(s,a))
knowledge,_,_=t.knowledge(s,'CONVENTION')
report=Path(__import__('tests.m2.test_advisory_checkpoint',fromlist=['x']).__file__).resolve().parents[4].parent.parent/'governance/AIPE_5_1_E1_RECOVERY_SCOPE_REBASE.md'
copy=s._workspace/'evidence/recovery-scope-rebase.md';copy.write_bytes(report.read_bytes())
value=fx.subject(knowledge,'PITFALL','Full Formal Q3 recovery deferred to 5.2.')
value['source']['refs'].append(knowledge.reference('evidence/recovery-scope-rebase.md'))
value['evidence_refs']=list(value['source']['refs'])
knowledge.record_learning(value,promotion=fx.promotion(knowledge,value))
cp=t.create(s,store);t.log.path.unlink()
t.fx.fx.temp._finalizer.detach()
print(json.dumps({'root':str(t.fx.fx.root),'workspace':str(store.workspace),'candidate':store.project['candidate_id'],
 'checkpoint':cp,'env':{k:os.environ[k] for k in ('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE','AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT')}}))
"""
        created=json.loads(subprocess.check_output([sys.executable,'-c',code],text=True))
        try:
            store=AdvisoryCheckpointStore(created['workspace'],created['candidate'])
            env={**os.environ,**created['env']}
            before=fx.tree(store.workspace)
            first=restart(store,env=env);second=restart(store,env=env)
            self.assertEqual(before,fx.tree(store.workspace))
            self.assertEqual('FRESH',first['view']['freshness'],first)
            self.assertEqual(first,second)
            self.assertTrue(first['view']['current']['active_decision_refs'])
            self.assertTrue(first['view']['current']['learning_refs'])
            self.assertTrue(first['view']['current']['convention_refs'])
            self.assertFalse(first['view']['execution_authorization'])
            self.assertEqual(created['checkpoint'],store.latest().to_dict())
            output=os.environ.get('AIPE_CHECKPOINT_EVIDENCE_DIR')
            if output:
                root=Path(output);root.mkdir(parents=True,exist_ok=True)
                (root/'representative-restart.json').write_text(wire({
                    'qualification':'SYNTHETIC_PERSISTED_E1_FIXTURE_NOT_LIVE_AUTHORITY',
                    'process_a_exited':True,'process_b_fresh':True,'authority_unchanged':True,
                    'checkpoint':created['checkpoint'],'view':first['view']}))
                (root/'representative-summary.txt').write_text(first['summary']+'\n')
        finally:
            shutil.rmtree(created['root'])
