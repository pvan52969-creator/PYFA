"""Bounded contracts. Synthetic Human fixtures; actual process termination."""
from copy import deepcopy
import json
import multiprocessing
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import yaml

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.human_decision import _save
from aipe_vnext_m2.gates.q3_intent import FormalQ3IntentOwner, PREFIX, SCHEMA
from aipe_vnext_m2.production.q3_presentation import Q3PresentationOwner, runtime_identity
from aipe_vnext_m2.production.activation_preparation import inspect_activation_preparation


def seed_intent(root, session, packet, binding):
    owner = FormalQ3IntentOwner(root)
    q2 = {"gate_id": "HG-Q2", "revision": 2, "status": "CLOSED"}
    q2path = owner.gates.parent / "HG-Q2/revision-2.yaml"
    q2path.parent.mkdir(parents=True, exist_ok=True)
    q2path.write_text(yaml.safe_dump(q2))
    _save(root / "human-decisions/session.json", session)
    context = {"gate_id": "HG-Q2", "source_gate_revision": 1}
    context["context_id"] = canonical_hash(context)
    journal = {"status": "COMMITTED", "response": {"payload": {"human_decision": {"decision_context": context}}}}
    journal_path = root / "formal-gate-runtime/human/commit-journals/HG-Q2/source-revision-1.yaml"
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    journal_path.write_text(yaml.safe_dump(journal))
    value = {"source_q2_decision_context": owner._source_context(2), "schema_version": SCHEMA, "workspace": str(root), "project_id": "C",
             "parent_gate": {"gate_id": "HG-Q2", "revision": 2, "record_hash": canonical_hash(q2)},
             "source_q2": {"revision": 2, "record_hash": canonical_hash(q2)},
             "decision_context_source": packet["trace_anchors"], "packet": packet,
             "presentation": binding, "enrollment_obligation": "EXACT_PRESENTATION_REQUIRED_BEFORE_CLAIM"}
    value["intent_id"] = canonical_hash(value)
    _save(owner.root / (value["intent_id"] + ".json"), value)
    gate = {"gate_id": "HG-Q3", "revision": binding["gate_revision"], "status": "OPEN",
            "suspended_execution_id": binding["execution_id"], "candidate_hashes": {"candidate": packet["candidate_ref"]["candidate_hash"]},
            "card": {"evidence_refs": list(packet.get("review_artifact_refs", [])) + [PREFIX + value["intent_id"]]}}
    owner.gates.mkdir(parents=True, exist_ok=True)
    (owner.gates / "revision-1.yaml").write_text(yaml.safe_dump(gate))
    (owner.gates / "current.yaml").write_text(yaml.safe_dump({"record_ref": "revision-1.yaml"}))
    return value


class IntentTests(unittest.TestCase):
    def setUp(self):
        from tests.m2.test_q3_presentation_delivery import DeliveryOwnerTests
        self.fx = DeliveryOwnerTests(); self.fx.setUp()
        self.root = self.fx.root
        self.intent = seed_intent(self.root, self.fx.session, self.fx.packet, self.fx.binding)
        self.owner = FormalQ3IntentOwner(self.root)
    def tearDown(self): self.fx.tearDown()

    def test_determinism_bindings_legacy_and_tamper(self):
        v = self.intent
        self.assertEqual(v['intent_id'], canonical_hash({k:v[k] for k in reversed(list(v)) if k != 'intent_id'}))
        self.assertEqual(self.fx.binding, self.owner.enroll(v['intent_id']))
        self.assertEqual('NOT_STARTED',self.fx.owner.observe(self.fx.binding)['state'])
        self.owner.enroll(v['intent_id'])
        gate = yaml.safe_load((self.owner.gates/'revision-1.yaml').read_text())
        gate['card']['evidence_refs'] = []
        (self.owner.gates/'revision-1.yaml').write_text(yaml.safe_dump(gate))
        with self.assertRaisesRegex(ValueError,'REVISION_MISMATCH'): self.owner.enroll(v['intent_id'])
        with self.assertRaisesRegex(ValueError,'PROVENANCE_MISSING'): self.fx.owner._enroll_new_open(self.fx.binding,self.fx.packet)
        path = self.owner.root/(v['intent_id']+'.json')
        value = json.loads(path.read_text());value['packet']['packet_id']='tamper';_save(path,value)
        with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'): self.owner.enroll(v['intent_id'])

    def test_before_revision_failure_concurrent_create_and_competing_intent(self):
        for p in self.owner.gates.glob('*'): p.unlink()
        for p in self.owner.root.glob('*.json'): p.unlink()
        q2 = yaml.safe_load((self.owner.gates.parent/'HG-Q2/revision-2.yaml').read_text())
        runtime=SimpleNamespace(dispatcher=SimpleNamespace(human_gates=SimpleNamespace(load=lambda gate: q2 if gate=='HG-Q2' else None)),
             human_decision_port=SimpleNamespace(_session=lambda:None,session_path=self.root/'human-decisions/session.json'),
             production_binding=SimpleNamespace(binding_hash='B'))
        context=SimpleNamespace(execution_id='E',project_id='C')
        with self.owner.lock(), patch('aipe_vnext_m2.gates.q3_intent._save',side_effect=OSError('durability')):
            with self.assertRaises(OSError):self.owner.prepare(runtime,self.fx.packet,context,'T')
        self.assertEqual([],list(self.owner.gates.glob('*')))
        def worker():
            with self.owner.lock():self.owner.prepare(runtime,self.fx.packet,context,'T')
        children=[multiprocessing.get_context('fork').Process(target=worker) for _ in range(2)]
        for c in children:c.start()
        for c in children:c.join(20);self.assertEqual(0,c.exitcode)
        self.assertNotEqual(children[0].pid,children[1].pid)
        self.assertEqual(1,len(list(self.owner.root.glob('*.json'))))
        with self.owner.lock():
            a=self.owner.prepare(runtime,self.fx.packet,context,'T')
            b=self.owner.prepare(runtime,self.fx.packet,context,'T')
            self.assertEqual(a,b)
            with self.assertRaisesRegex(ValueError,'COMPETING'):self.owner.prepare(runtime,self.fx.packet,context,'OTHER')


class CrashTests(unittest.TestCase):
    def test_actual_activation_windows_D_to_I_and_conflicts(self):
        from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests
        from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
        from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
        import aipe_vnext_m2.production.activation_preparation as ap
        fx=LifecycleDrivingControlTests();fx.setUp()
        try:
            session,adapter=fx.at_gate('HG-Q3')
            runtime=adapter.runtime;root=runtime.workspace
            binding=runtime_identity(runtime,adapter.thread_id);owner=Q3PresentationOwner(root)
            attempt=adapter.prepare_q3_presentation();owner.complete(binding,attempt)
            baseline={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
            correlation=adapter.correlation_root/'active.json';correlation_before=correlation.read_bytes()
            results=[]
            def restore():
                for p in root.rglob('*'):
                    if p.is_file() and p not in baseline:p.unlink()
                for p,b in baseline.items():p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
                correlation.write_bytes(correlation_before)
            def fresh():
                r=FormalProductGateRuntime(root,runtime.repository,runtime.repository_binding,runtime.production_binding,runtime.candidate_id)
                return CodexHumanDecisionAdapter._for_test(r,adapter.path,adapter.thread_id)
            for window in ('D','E','F','G','H','I'):
                restore()
                def process_a():
                    a=fresh()
                    if window=='D':os._exit(73)
                    original_write=Q3PresentationOwner._write
                    def owner_write(o,path,record):
                        original_write(o,path,record)
                        if record.get('activation',{}).get('state')=='PREPARED' and window in ('E','I'):os._exit(73)
                    original_save=ap._save
                    def save(path,value):
                        original_save(path,value)
                        if ((window=='F' and path==a.port.root/'active.json')
                            or (window=='G' and path.parent==a.port.root/'contexts')
                            or (window=='H' and path==a.correlation_root/'active.json')):os._exit(73)
                    with patch.object(Q3PresentationOwner,'_write',owner_write),patch.object(ap,'_save',save):a.activate('HG-Q3')
                    os._exit(99)
                c=multiprocessing.get_context('fork').Process(target=process_a);c.start();c.join(60)
                self.assertFalse(c.is_alive());self.assertEqual(73,c.exitcode,window)
                persisted=json.loads(owner._path(binding).read_text()).get('activation',{}).get('prepared')
                if window=='I':fx.log.user('ACCEPT after PREPARED')
                output=root/'process-b.json'
                def process_b():
                    a=fresh()
                    if window=='D':context=a.activate('HG-Q3')
                    else:
                        with patch.object(a,'_read',side_effect=AssertionError('TRANSCRIPT_REREAD')):
                            context=a.continue_prepared_activation()
                    with patch.object(a,'_read',side_effect=AssertionError('TRANSCRIPT_REREAD')):
                        assert context==a.continue_prepared_activation()
                    _save(output,{'pid':os.getpid(),'context':context,'view':inspect_activation_preparation(root,binding)})
                b=multiprocessing.get_context('fork').Process(target=process_b);b.start();b.join(60)
                self.assertFalse(b.is_alive());self.assertEqual(0,b.exitcode,window)
                result=json.loads(output.read_text());self.assertNotEqual(c.pid,result['pid'])
                if persisted:self.assertEqual(persisted['context'],result['context'])
                self.assertEqual('COMPLETED',result['view']['state'])
                results.append({'window':window,'a_pid':c.pid,'a_exit':c.exitcode,'b_pid':b.pid,'exact_prepared':bool(persisted)})
            evidence=os.environ.get('AIPE_CONTRACT_EVIDENCE')
            if evidence:_save(Path(evidence)/'activation-crashes.json',{'results':results,'synthetic_platform':True})
            # Competing destination and corrupted preparation fail closed without writes.
            restore()
            original=Q3PresentationOwner._write
            def stop(o,path,record):
                original(o,path,record)
                if record.get('activation',{}).get('state')=='PREPARED':raise RuntimeError('stop')
            with patch.object(Q3PresentationOwner,'_write',stop):
                with self.assertRaises(RuntimeError):adapter.activate('HG-Q3')
            state=owner._path(binding).read_bytes()
            _save(correlation,{'context_id':'other'})
            with self.assertRaisesRegex(ValueError,'CONFLICT'):adapter.continue_prepared_activation()
            self.assertEqual(state,owner._path(binding).read_bytes())
            correlation.write_bytes(correlation_before)
            record=json.loads(state);record['activation']['prepared']['context']['nonce']='tamper'
            owner._write(owner._path(binding),record)
            with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'):adapter.continue_prepared_activation()
            # Every publication destination is checked before the first write.
            for target in (adapter.port.root/'active.json',
                           adapter.port.root/'contexts'/(json.loads(state)['activation']['prepared']['context']['context_id']+'.json'),
                           correlation):
                restore();owner._path(binding).write_bytes(state)
                _save(target,{'context_id':'competing'})
                before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
                with self.assertRaisesRegex(ValueError,'CONFLICT'):adapter.continue_prepared_activation()
                self.assertEqual(before,{p:p.read_bytes() for p in root.rglob('*') if p.is_file()})
            restore();owner._path(binding).write_bytes(state)
            duplicate=owner.root/'competing.json';duplicate.write_bytes(state)
            with self.assertRaisesRegex(ValueError,'COMPETING_PREPARED'):adapter.continue_prepared_activation()
            duplicate.unlink()
            for field,value in (('packet_hash','wrong'),('source_gate_revision',999),('product_session_id','wrong')):
                record=json.loads(state);prep=record['activation']['prepared'];context=prep['context'];context[field]=value
                context['context_id']=canonical_hash({k:v for k,v in context.items() if k!='context_id'})
                prep['context_hash']=canonical_hash(context)
                prep['prepared_hash']=canonical_hash({k:v for k,v in prep.items() if k!='prepared_hash'})
                owner._write(owner._path(binding),record)
                with self.assertRaisesRegex(ValueError,'BINDING_OR_HASH'):adapter.continue_prepared_activation()
            restore()
            with patch.object(Q3PresentationOwner,'_write',side_effect=OSError('PREPARED fsync failed')):
                with self.assertRaises(OSError):adapter.activate('HG-Q3')
            self.assertEqual(baseline[adapter.port.root/'active.json'],(adapter.port.root/'active.json').read_bytes())
            self.assertEqual('NOT_STARTED',owner.observe(binding)['activation_state'])
            # Two processes may publish only one prepared context and one boundary.
            read_count=root/'prepare-read-count'
            def concurrent():
                a=fresh();read=a._read
                def counted():
                    with read_count.open('a') as f:f.write('read\n');f.flush();os.fsync(f.fileno())
                    return read()
                with patch.object(a,'_read',counted):context=a.activate('HG-Q3')
                _save(root/('race-'+str(os.getpid())+'.json'),{'context_id':context['context_id']})
            children=[multiprocessing.get_context('fork').Process(target=concurrent) for _ in range(2)]
            for child in children:child.start()
            for child in children:child.join(60);self.assertFalse(child.is_alive());self.assertEqual(0,child.exitcode)
            self.assertEqual(1,len(read_count.read_text().splitlines()))
            self.assertEqual(1,len({json.loads(p.read_text())['context_id'] for p in root.glob('race-*.json')}))
            restore();owner.begin_activation(binding)
            with self.assertRaisesRegex(ValueError,'LEGACY_STARTED'):adapter.activate('HG-Q3')
        finally:fx.tearDown()


class FormalCrashTests(unittest.TestCase):
    def test_A_B_C_actual_formal_owner_processes(self):
        from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests
        from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
        from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
        from aipe_vnext_m2.gates.q3_intent import inspect_formal_intent
        fx=LifecycleDrivingControlTests();fx.setUp()
        try:
            session,adapter=fx.at_gate('HG-Q2');fx.decide(session,adapter)
            runtime=adapter.runtime;root=runtime.workspace
            results=[]
            for window in ('A','B'):
                # A creates revision on continuation, so B uses that exact intent
                # after removing only its never-claimed enrollment fixture.
                if window=='A':
                    def process_a():
                        original=FormalQ3IntentOwner.prepare
                        def crash(owner,*args,**kwargs):
                            original(owner,*args,**kwargs);os._exit(74)
                        with patch.object(FormalQ3IntentOwner,'prepare',crash):fx.request(session,adapter)
                        os._exit(99)
                    a=multiprocessing.get_context('fork').Process(target=process_a);a.start();a.join(90)
                    self.assertFalse(a.is_alive());self.assertEqual(74,a.exitcode)
                    owner=FormalQ3IntentOwner(root)
                    self.assertFalse(list(owner.gates.glob('revision-*.yaml')))
                else:
                    # Exercise a real enrollment-before-return crash in a new process.
                    pass
                owner=FormalQ3IntentOwner(root)
                intent=owner.load(next(owner.root.glob('*.json')).stem)
                output=root/('formal-process-'+window+'.json')
                def process_b():
                    if window=='A':
                        r=FormalProductGateRuntime(root,runtime.repository,runtime.repository_binding,runtime.production_binding,runtime.candidate_id)
                        r._codex_decision_adapter=CodexHumanDecisionAdapter._for_test(r,adapter.path,adapter.thread_id)
                        def before_enrollment(o,intent_id):os._exit(75)
                        with patch.object(FormalQ3IntentOwner,'_enroll_locked',before_enrollment):r.open(intent['packet'])
                        os._exit(99)
                    else:
                        b=FormalQ3IntentOwner(root).enroll(intent['intent_id'])
                        _save(output,{'pid':os.getpid(),'view':inspect_formal_intent(root),'presentation':Q3PresentationOwner(root).observe(b)})
                b=multiprocessing.get_context('fork').Process(target=process_b);b.start();b.join(90)
                self.assertFalse(b.is_alive());self.assertEqual(75 if window=='A' else 0,b.exitcode)
                if window=='A':
                    self.assertTrue((owner.gates/'revision-1.yaml').exists())
                    self.assertFalse(Q3PresentationOwner(root)._path(intent['presentation']).exists())
                    self.assertEqual('ENROLLMENT_REQUIRED',Q3PresentationOwner(root).observe(intent['presentation'])['state'])
                    self.assertNotEqual(a.pid,b.pid)
                else:
                    result=json.loads(output.read_text())
                    self.assertEqual('VALID',result['view']['validity'])
                    self.assertEqual('NOT_STARTED',result['presentation']['state'])
                results.append({'window':window,'pid':b.pid,'exit':b.exitcode})
            # A legacy Gate has no provenance; no later process may infer an intent.
            path=owner.gates/'revision-1.yaml'
            gate=yaml.safe_load(path.read_text());gate['card']['evidence_refs']=[];path.write_text(yaml.safe_dump(gate))
            intent_path=owner.root/(intent['intent_id']+'.json');intent_path.unlink()
            def legacy():
                assert inspect_formal_intent(root)['validity']=='UNVERIFIED_LEGACY'
                try:owner.enroll(intent['intent_id'])
                except (OSError,ValueError):os._exit(0)
                os._exit(99)
            c=multiprocessing.get_context('fork').Process(target=legacy);c.start();c.join(30);self.assertEqual(0,c.exitcode)
            self.assertFalse(intent_path.exists());results.append({'window':'C','pid':c.pid,'exit':c.exitcode})
            evidence=os.environ.get('AIPE_CONTRACT_EVIDENCE')
            if evidence:_save(Path(evidence)/'formal-crashes.json',{'results':results,'synthetic_platform':True})
        finally:fx.tearDown()
