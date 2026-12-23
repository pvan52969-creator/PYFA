"""Inspection of real persisted synthetic lifecycle fixtures; no Human smoke."""
from dataclasses import FrozenInstanceError
import hashlib
import json
import os
from pathlib import Path
import unittest
import builtins
import io
from contextlib import ExitStack
from unittest.mock import patch

import yaml

from tests.m2 import test_lifecycle_driving_control as lifecycle_fixture
from aipe_vnext_m2.inspection import inspect_runtime_authority
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.product.store import CandidateRepository


def tree(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'DIR'
            for p in sorted(root.rglob('*'))}


class RuntimeAuthorityInspectionTests(unittest.TestCase):
    setUp = lifecycle_fixture.LifecycleDrivingControlTests.setUp
    tearDown = lifecycle_fixture.LifecycleDrivingControlTests.tearDown
    start = lifecycle_fixture.LifecycleDrivingControlTests.start
    request = lifecycle_fixture.LifecycleDrivingControlTests.request
    decide = lifecycle_fixture.LifecycleDrivingControlTests.decide
    at_gate = lifecycle_fixture.LifecycleDrivingControlTests.at_gate
    prototype = lifecycle_fixture.LifecycleDrivingControlTests.prototype
    prototype_stage = lifecycle_fixture.LifecycleDrivingControlTests.prototype_stage

    def inspect(self, s, **kw):
        all_before = tree(self.fx.fx.root)
        workspace_before = tree(s._workspace)
        def read_open(original):
            def checked(file, mode='r', *args, **kwargs):
                if any(flag in mode for flag in ('w','a','x','+')):
                    raise AssertionError('INSPECTION_WRITE_ATTEMPT')
                return original(file, mode, *args, **kwargs)
            return checked
        native_open=os.open
        def checked_os_open(path, flags, *args, **kwargs):
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
                raise AssertionError('INSPECTION_WRITE_ATTEMPT')
            return native_open(path, flags, *args, **kwargs)
        with ExitStack() as stack:
            stack.enter_context(patch.object(CandidateRepository, 'recover', side_effect=AssertionError('RECOVERY_CALLED')))
            stack.enter_context(patch.object(FormalProductGateRuntime, '__init__', side_effect=AssertionError('RUNTIME_CONSTRUCTED')))
            stack.enter_context(patch('builtins.open',read_open(builtins.open)))
            stack.enter_context(patch('io.open',read_open(io.open)))
            stack.enter_context(patch('os.open',checked_os_open))
            for action in ('mkdir','remove','unlink','rename','replace','rmdir'):
                stack.enter_context(patch.object(os, action, side_effect=AssertionError('INSPECTION_MUTATION_ATTEMPT')))
            r = inspect_runtime_authority(workspace_root=s._workspace, candidate_id=s._candidate_id,
                                          production_binding=s._runtime_binding, **kw)
        self.assertEqual(workspace_before, tree(s._workspace))
        self.assertEqual(all_before, tree(self.fx.fx.root))
        return r.to_dict()

    def q2(self):
        s,a=self.at_gate('HG-Q2'); self.decide(s,a)
        return s,a

    def test_normal_lifecycle(self):
        s,a=self.start()
        for gate in ('HG-Q1','HG-Q2','HG-Q3'):
            with self.subTest(gate=gate):
                r=self.inspect(s)
                self.assertEqual('COMPLETE',r['authority_data_integrity'],r['diagnostics'])
                self.request(s,a)
                self.decide(s,a)
                r=self.inspect(s)
                self.assertEqual('COMPLETE',r['authority_data_integrity'],r['diagnostics'])
        formal=s._workspace/'human-decisions/formal-state.json'
        old=self.mutate(formal,lambda v:v['lifecycle'].update(q3_acceptance=None))
        self.assertEqual('INCOMPLETE',self.inspect(s)['authority_data_integrity']);formal.write_bytes(old)
        self.prototype(s); self.request(s,a,'进入原型交互审核'); self.decide(s,a)
        r=self.inspect(s)
        self.assertEqual('COMPLETE',r['authority_data_integrity'],r['diagnostics'])
        self.assertEqual(1,len(r['identity']['canonical_baselines']))

    def test_q2_restart_and_no_transcript_dependency(self):
        s,a=self.q2();r=a.runtime
        fresh=FormalProductGateRuntime(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
        original=self.inspect(s,runtime=r)
        self.assertEqual('PRESENT_NOT_REVALIDATED',original['runtime_capabilities']['completion_authorization'])
        self.log.path.unlink()
        observed=self.inspect(s,runtime=fresh)
        self.assertEqual('COMPLETE',observed['authority_data_integrity'],observed['diagnostics'])
        self.assertEqual('COMPLETE',observed['transaction_completeness'])
        self.assertEqual('ABSENT',observed['runtime_capabilities']['completion_authorization'])
        self.assertEqual('RUNTIME_RECONSTRUCTION_REQUIRED',observed['execution_continuability'])
        self.assertIsNone(fresh._completion_authorization)

    def test_deterministic_and_immutable(self):
        s,a=self.start()
        r=self.inspect(s)
        for p in s._workspace.rglob('*'): os.utime(p,(1,1))
        self.assertEqual(r,self.inspect(s))
        original_glob = Path.glob
        with patch.object(Path, 'glob', lambda p, pattern: iter(reversed(list(original_glob(p, pattern))))):
            self.assertEqual(r,self.inspect(s))
        result=inspect_runtime_authority(workspace_root=s._workspace,candidate_id=s._candidate_id,
                                        production_binding=s._runtime_binding)
        with self.assertRaises(FrozenInstanceError): result.payload_json='{}'
        d=result.to_dict();d.clear();self.assertEqual(r,result.to_dict())

    def test_staging_orphans_not_cleaned(self):
        s,a=self.start()
        p=s._repository.root/'.staging'/'unfinished';p.mkdir(parents=True);(p/'x').write_text('retain')
        r=self.inspect(s)
        self.assertEqual('INCOMPLETE',r['authority_data_integrity'])
        self.assertIn('REPOSITORY_STAGING_REQUIRES_RECOVERY',[d['code'] for d in r['diagnostics']])

    def mutate(self, path, update):
        old=path.read_bytes()
        value=json.loads(old) if path.suffix=='.json' else yaml.safe_load(old)
        update(value)
        path.write_text(json.dumps(value) if path.suffix=='.json' else yaml.safe_dump(value))
        return old

    def test_human_transaction_negative_matrix(self):
        s,a=self.q2()
        path=next(p for p in (s._workspace/'human-decisions/receipts').glob('*.json')
                  if json.loads(p.read_text())['canonical_human_evidence']['gate_id']=='HG-Q2')
        original=path.read_bytes()
        cases=[('processing',lambda v:v.update(status='PROCESSING'),'INCOMPLETE'),
               ('issued',lambda v:v.update(status='EVIDENCE_ISSUED'),'INCOMPLETE'),
               ('receipt_hash',lambda v:v.update(envelope_hash='0'*64),'INCONSISTENT'),
               ('fake_applied_result',lambda v:v['result']['candidate']['intent'].update(summary='tampered'),'INCONSISTENT'),
               ('unknown_status',lambda v:v.update(status='UNKNOWN_STATE'),'INCONSISTENT')]
        for name,change,status in cases:
            with self.subTest(case=name):
                self.mutate(path,change)
                r=self.inspect(s)
                self.assertEqual(status,r['authority_data_integrity'],r['diagnostics'])
                self.assertNotEqual('LIVE_VALIDATION_REQUIRED',r['execution_continuability'])
                path.write_bytes(original)
        path.unlink()
        r=self.inspect(s);self.assertEqual('INCOMPLETE',r['authority_data_integrity'],r['diagnostics'])
        path.write_bytes(original)
        journal=s._formal_runtime.dispatcher.human_gate_commits.path_for('HG-Q2',
                    json.loads(original)['envelope']['decision_context']['source_gate_revision'])
        old=self.mutate(journal,lambda v:v.update(commit_id='changed'))
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);journal.write_bytes(old)
        self.assertEqual('COMPLETE',self.inspect(s)['transaction_completeness'])

    def test_identity_binding_and_lifecycle_matrix(self):
        from dataclasses import replace
        s,a=self.start()
        ref={k:s.candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
        stale=dict(ref,candidate_version=999)
        self.assertEqual('INCONSISTENT',self.inspect(s,expected_candidate_ref=stale)['authority_data_integrity'])
        before=tree(self.fx.fx.root)
        r=inspect_runtime_authority(workspace_root=s._workspace/'wrong',candidate_id=s._candidate_id,
                                   production_binding=s._runtime_binding).to_dict()
        self.assertEqual('INCOMPLETE',r['authority_data_integrity']);self.assertEqual(before,tree(self.fx.fx.root))
        r=inspect_runtime_authority(workspace_root=s._workspace,candidate_id='CANDIDATE_WRONG',
                                   production_binding=s._runtime_binding).to_dict()
        self.assertNotEqual('COMPLETE',r['authority_data_integrity']);self.assertEqual(before,tree(self.fx.fx.root))
        r=inspect_runtime_authority(workspace_root=s._workspace,candidate_id=s._candidate_id,
                                   production_binding=replace(s._runtime_binding,binding_hash='0'*64)).to_dict()
        self.assertNotEqual('COMPLETE',r['authority_data_integrity']);self.assertEqual(before,tree(self.fx.fx.root))
        pointer=s._repository.root/s._candidate_id/'current.json'
        old=self.mutate(pointer,lambda v:v.update(candidate_id='CANDIDATE_OTHER'))
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);pointer.write_bytes(old)
        self.request(s,a)
        formal=s._workspace/'human-decisions/formal-state.json'
        old=self.mutate(formal,lambda v:v['lifecycle'].update(policy='Q3_FINAL'))
        self.assertEqual('UNSUPPORTED',self.inspect(s)['authority_data_integrity']);formal.write_bytes(old)
        session=s._workspace/'human-decisions/session.json'
        old=self.mutate(session,lambda v:v.update(workspace=str(self.fx.fx.root/'OTHER')))
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);session.write_bytes(old)

    def test_snapshot_missing_and_stale(self):
        s,a=self.q2();p=s._workspace/'formal-gate-runtime/runtime-snapshot.yaml';old=p.read_bytes();p.unlink()
        r=self.inspect(s);self.assertEqual('COMPLETE',r['authority_data_integrity'],r['diagnostics'])
        self.assertIn('SNAPSHOT_ABSENT',[d['code'] for d in r['diagnostics']]);p.write_bytes(old)
        self.mutate(p,lambda v:v.update(current_node='OTHER_NODE'))
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);p.write_bytes(old)

    def test_malformed_and_cross_project_refs(self):
        s,a=self.at_gate('HG-Q1');self.decide(s,a)
        p=next((s._workspace/'human-decisions/receipts').glob('*.json'));old=p.read_bytes()
        p.write_text('{broken')
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);p.write_bytes(old)
        self.mutate(p,lambda v:v['canonical_human_evidence'].update(response_id='../../outside'))
        r=self.inspect(s);self.assertIn('UNSAFE_MACHINE_ID',[d['code'] for d in r['diagnostics']]);p.write_bytes(old)
        ext=self.fx.fx.root/'outside.json';ext.write_text('{}')
        link=s._workspace/'linked.json';link.symlink_to(ext)
        self.assertEqual('UNSUPPORTED',self.inspect(s)['authority_data_integrity']);link.unlink()

    def test_read_only_repository_cannot_write(self):
        from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
        from aipe_vnext_m2.product.errors import CandidateError
        s,a=self.start();before=tree(self.fx.fx.root)
        repo=CandidateRepository(s._repository.root,PathWritePolicy.create((s._workspace,),()),read_only=True)
        self.assertEqual(s.candidate,repo.read(s._candidate_id))
        for fn in (repo.recover,lambda:repo._mkdir(repo.root/'no'),
                   lambda:repo._write_json(repo.root/'no.json',{}),
                   lambda:repo._remove(repo.root/s._candidate_id),
                   lambda:repo._replace(repo.root/s._candidate_id,repo.root/'no')):
            with self.assertRaisesRegex(CandidateError,'READ_ONLY_REPOSITORY'):fn()
        self.assertEqual(before,tree(self.fx.fx.root))

    def test_orphan_version_not_cleaned(self):
        s,a=self.start();p=s._repository.root/s._candidate_id/'versions/99999999';p.mkdir()
        r=self.inspect(s);self.assertIn('ORPHAN_VERSION_REQUIRES_RECOVERY',[d['code'] for d in r['diagnostics']])

    def test_execution_results_failed_attempt_and_unknown_effect(self):
        from aipe_vnext_m1.persistence import ContextStore, ImmutableResultStore, EventStore, EvidenceStore
        from aipe_vnext_m1.runtime.context import ExecutionContext
        s,a=self.start();root=s._workspace/'formal-gate-runtime'
        for attempt,result in [(0,'PASS'),(1,'FAIL')]:
            c=ExecutionContext.create(project_id=s._candidate_id,profile='VNEXT_QUICK',graph_id='TEST_GRAPH',
                graph_version='1',node_id='TEST_NODE',attempt=attempt,project_root=str(s._workspace),
                input_refs=(),input_hashes={'candidate':s.candidate['candidate_hash']},authorization_ref=s._runtime_binding.binding_hash)
            ContextStore(root).commit(c.to_dict())
            ImmutableResultStore(root).commit({'schema_version':'AIPE_NODE_RESULT_V1','node_id':c.current_node,
                'execution_id':c.execution_id,'business_result':result,'control_outcome':'CONTINUE' if result=='PASS' else 'BLOCKED',
                'input_hashes':c.input_hashes,'artifacts':[],'gaps':[],'repair_round':attempt,'human_input_required':False,
                'auto_transition_allowed':False},attempt)
        r=self.inspect(s);self.assertEqual('COMPLETE',r['authority_data_integrity'],r['diagnostics'])
        self.assertEqual(2,len([x for x in r['sources'] if x['source_type']=='IMMUTABLE_RESULT']))
        event={'schema_version':'AIPE_RUNTIME_EVENT_V1','event_id':'unknown-effect','event_type':'RECOVERY_BLOCKED',
               'occurred_at':'2026-09-23T00:00:00Z','project_id':s._candidate_id,'profile':'VNEXT_QUICK',
               'execution_id':c.execution_id,'correlation_id':c.correlation_id,'causation_id':c.causation_id,
               'graph_id':c.graph_id,'graph_version':c.graph_version,'node_id':c.current_node,
               'payload':{'reason':'AMBIGUOUS_NON_IDEMPOTENT_EXECUTION'},'evidence_refs':[]}
        EventStore(root).append(event)
        r=self.inspect(s);self.assertEqual('UNKNOWN',r['authority_data_integrity']);self.assertEqual('REQUIRED',r['recovery_required'])

    def test_evidence_integrity(self):
        from aipe_vnext_m1.persistence import EvidenceStore, ContextStore
        from aipe_vnext_m1.runtime.context import ExecutionContext
        s,a=self.start();store=EvidenceStore(s._workspace/'formal-gate-runtime')
        c=ExecutionContext.create(project_id=s._candidate_id,profile='VNEXT_QUICK',graph_id='TEST_GRAPH',
            graph_version='1',node_id='TEST',attempt=0,project_root=str(s._workspace),input_refs=(),
            input_hashes={'candidate':s.candidate['candidate_hash']},authorization_ref=s._runtime_binding.binding_hash)
        ContextStore(s._workspace/'formal-gate-runtime').commit(c.to_dict())
        record={'schema_version':'AIPE_MACHINE_EVIDENCE_RECORD_V1','evidence_id':'EV1','execution_id':c.execution_id,
                'node_id':'TEST','check':'TEST_CHECK','input_hashes':c.input_hashes,
                'result':'PASS','repair_round':0,'artifact_refs':[]}
        p=store.register(record);old=p.read_bytes()
        self.assertEqual('COMPLETE',self.inspect(s)['authority_data_integrity'])
        p.write_text(old.decode()+'#changed\n')
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);p.unlink()
        self.assertEqual('INCOMPLETE',self.inspect(s)['authority_data_integrity'])
        p.write_bytes(old)
        old_index=self.mutate(store.index,lambda v:v['entries'][0].update(record_ref='../../outside'))
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);store.index.write_bytes(old_index)

    def test_binding_pointer_support_and_gate_corruption(self):
        from aipe_vnext_m2.governance.runtime_activation import _production_pointer_path
        s,a=self.at_gate('HG-Q1')
        pointer=_production_pointer_path()
        old=self.mutate(pointer,lambda v:v.update(active_binding_hash='0'*64))
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);pointer.write_bytes(old)
        supports=list((s._repository.root/'.support').glob('*.json'))
        self.assertTrue(supports)
        p=supports[0];old=p.read_bytes();p.unlink()
        self.assertEqual('INCOMPLETE',self.inspect(s)['authority_data_integrity']);p.write_bytes(old)
        self.mutate(p,lambda v:v.update(output_hash='0'*64))
        self.assertEqual('INCONSISTENT',self.inspect(s)['authority_data_integrity']);p.write_bytes(old)
        p=s._workspace/'formal-gate-runtime/human/gates/HG-Q1/current.yaml'
        old=self.mutate(p,lambda v:v.update(record_ref='revision-999.yaml'))
        self.assertNotEqual('COMPLETE',self.inspect(s)['authority_data_integrity']);p.write_bytes(old)
        self.assertEqual('COMPLETE',self.inspect(s)['authority_data_integrity'])

if __name__ == '__main__': unittest.main()

