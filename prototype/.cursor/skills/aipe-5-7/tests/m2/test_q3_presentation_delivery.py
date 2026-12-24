"""Product contract qualification; callbacks are synthetic, never platform delivery."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.gates.contracts import bind_packet
from aipe_vnext_m2.production.q3_presentation import (
    Q3PresentationOwner, identity, runtime_identity, inspect_q3_presentation, PresentationAttempt,
)

WORKER = r'''
import json, os, sys
from pathlib import Path
from aipe_vnext_m2.production.q3_presentation import Q3PresentationOwner, identity
root=Path(sys.argv[1]); action=sys.argv[2]
binding=json.loads((root/'binding.json').read_text());owner=Q3PresentationOwner(root)
source=json.loads((root/'identity-source.json').read_text())
assert binding==identity(root,source['session'],source['packet'],source['gate'],'T','B')
if action=='race':
 import time
 (root/('ready-'+str(os.getpid()))).write_text('ready')
 deadline=time.monotonic()+20
 while not (root/'go').exists():
  if time.monotonic()>deadline:raise RuntimeError('barrier timeout')
  time.sleep(.01)
if action=='observe':
 print(json.dumps(owner.observe(binding)));sys.exit()
try:
 attempt=owner.claim(binding)
except ValueError:
 print('BLOCKED');sys.exit()
if action=='before':os._exit(71)
with (root/'callbacks').open('a') as f:
 f.write(attempt.presentation_id+'\n');f.flush();os.fsync(f.fileno())
if action=='after':os._exit(72)
owner.complete(binding,attempt)
print('COMPLETED')
'''


class DeliveryOwnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.owner=Q3PresentationOwner(self.root)
        self.packet=bind_packet({'schema_version':'AIPE_M2_GATE_REVIEW_PACKET_V1','gate_id':'HG-Q3',
            'mode':'PRODUCTION','authority_class':'DERIVED_NON_AUTHORITATIVE_VIEW','activation_state':'NOT_ACTIVE',
            'packet_id':'P','candidate_ref':{'candidate_id':'C','candidate_version':1,'candidate_hash':'h'},
            'trace_anchors':{'active_execution_binding_hash':'e','completion_receipt_hash':'q2','source_repository_identity':'r'},
            'human_review':{'title':'测试展示'}})
        self.session={'product_session_id':'S','candidate_id':'C','production_binding_hash':'B','workspace':str(self.root)}
        self.gate={'revision':1,'suspended_execution_id':'E','candidate_hashes':{'candidate':'h'}}
        self.binding=identity(self.root,self.session,self.packet,self.gate,'T','B')
        (self.root/'binding.json').write_text(json.dumps(self.binding))
        (self.root/'identity-source.json').write_text(json.dumps({'session':self.session,'packet':self.packet,'gate':self.gate}))
        self.env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':os.pathsep.join(sys.path)}

    def tearDown(self):self.tmp.cleanup()
    def enroll(self):
        from tests.m2.test_q3_intent_preparation import seed_intent
        intent = seed_intent(self.root, self.session, self.packet, self.binding)
        self.owner._enroll_new_open(self.binding,self.packet,formal_intent_id=intent['intent_id'])
    def run_worker(self,action):
        return subprocess.run([sys.executable,'-B','-c',WORKER,str(self.root),action],env=self.env,capture_output=True,text=True,timeout=30)
    def count(self):
        p=self.root/'callbacks';return len(p.read_text().splitlines()) if p.exists() else 0
    def state(self):
        p=self.run_worker('observe');self.assertEqual(0,p.returncode,p.stderr);return json.loads(p.stdout)['state']

    def test_A_fresh_enrollment_without_attempt_process_B_can_claim(self):
        self.enroll();self.assertEqual('NOT_STARTED',self.state())
        self.assertEqual('COMPLETED',self.run_worker('complete').stdout.strip());self.assertEqual(1,self.count())

    def test_B_crash_before_display_unknown_no_replay(self):
        self.enroll();self.assertEqual(71,self.run_worker('before').returncode)
        self.assertEqual('OUTCOME_UNKNOWN',self.state());self.assertEqual('BLOCKED',self.run_worker('complete').stdout.strip())
        self.assertEqual(0,self.count())

    def test_C_crash_after_display_before_ack_unknown_no_replay(self):
        self.enroll();self.assertEqual(72,self.run_worker('after').returncode)
        self.assertEqual('OUTCOME_UNKNOWN',self.state());self.assertEqual('BLOCKED',self.run_worker('complete').stdout.strip())
        self.assertEqual(1,self.count())

    def test_D_completed_process_B_no_second_callback(self):
        self.enroll();self.assertEqual(0,self.run_worker('complete').returncode)
        self.assertEqual('COMPLETED',self.state());self.assertEqual('BLOCKED',self.run_worker('complete').stdout.strip())
        self.assertEqual(1,self.count())

    def test_E_concurrent_claim_only_one_callback(self):
        self.enroll()
        processes=[subprocess.Popen([sys.executable,'-B','-c',WORKER,str(self.root),'race'],env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
        import time
        deadline=time.monotonic()+20
        while len(list(self.root.glob('ready-*'))) != 2:
            if time.monotonic()>deadline:self.fail('workers did not reach barrier')
            time.sleep(.01)
        (self.root/'go').write_text('go')
        self.assertNotEqual(processes[0].pid, processes[1].pid)
        outputs=[]
        for p in processes:
            out,err=p.communicate(timeout=30);self.assertEqual(0,p.returncode,err);outputs.append(out.strip())
        self.assertCountEqual(['COMPLETED','BLOCKED'],outputs);self.assertEqual(1,self.count())

    def test_F_exact_packet_identity_stable_order_sensitive_content(self):
        same=identity(self.root,self.session,dict(reversed(list(self.packet.items()))),self.gate,'T','B')
        self.assertEqual(self.binding,same)
        other=bind_packet({**self.packet,'human_review':{'title':'不同的内容'}})
        self.assertNotEqual(self.binding['presentation_id'],identity(self.root,self.session,other,self.gate,'T','B')['presentation_id'])
        self.enroll();self.assertEqual(self.binding['presentation_id'],json.loads(self.run_worker('observe').stdout)['presentation_id'])
        for field in ('task_id','product_session_id','gate_revision','execution_id','q2_completion_evidence_hash','production_binding_hash'):
            self.assertIn(field,self.binding)

    def test_G_legacy_no_enrollment_fails_closed(self):
        self.assertEqual('UNVERIFIED_LEGACY',self.state())
        self.assertEqual('BLOCKED',self.run_worker('complete').stdout.strip());self.assertEqual(0,self.count())

    def test_ack_requires_exact_attempt_packet_and_token(self):
        self.enroll();a=self.owner.claim(self.binding)
        coerced=a.packet;coerced['candidate_ref']['candidate_version']=True
        with self.assertRaisesRegex(ValueError,'ACK_BINDING'):
            self.owner.complete(self.binding,replace(a,packet_json=json.dumps(coerced)))
        for bad in (replace(a,delivery_token='wrong'),replace(a,attempt_ref='wrong'),replace(a,presentation_id='wrong'),replace(a,packet_json='{}')):
            with self.assertRaisesRegex(ValueError,'ACK_BINDING'):self.owner.complete(self.binding,bad)
        self.owner.complete(self.binding,a)
        before={str(p):p.read_bytes() for p in self.owner.root.iterdir()}
        self.owner.complete(self.binding,a)
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.owner.root.iterdir()})

    def test_durable_write_failure_yields_no_display_capability(self):
        self.enroll()
        with patch('aipe_vnext_m2.production.q3_presentation._save',side_effect=OSError('fsync failed')):
            with self.assertRaises(OSError):self.owner.claim(self.binding)
        self.assertEqual('NOT_STARTED',self.state());self.assertEqual(0,self.count())

    def test_ack_write_failure_keeps_unknown(self):
        self.enroll();attempt=self.owner.claim(self.binding)
        with patch('aipe_vnext_m2.production.q3_presentation._save',side_effect=OSError('ack fsync')):
            with self.assertRaises(OSError):self.owner.complete(self.binding,attempt)
        self.assertEqual('OUTCOME_UNKNOWN',self.state())
        self.assertEqual('BLOCKED',self.run_worker('complete').stdout.strip())

    def test_activation_partial_never_restarts(self):
        self.enroll();attempt=self.owner.claim(self.binding);self.owner.complete(self.binding,attempt)
        self.owner.begin_activation(self.binding)
        with self.assertRaisesRegex(ValueError,'NO_REACTIVATION'):self.owner.begin_activation(self.binding)
        self.assertEqual('COMPLETED',self.state())
        with self.assertRaisesRegex(ValueError,'LEGACY_STARTED'):self.owner.finish_activation(self.binding,'context','ref')

    def test_corrupt_record_preserved_no_claim(self):
        self.enroll();path=self.owner._path(self.binding);path.write_text('{')
        self.assertEqual('INVALID',self.state());self.assertEqual('BLOCKED',self.run_worker('complete').stdout.strip())
        self.assertEqual('{',path.read_text())


class CallerIntegrationTests(unittest.TestCase):
    def setUp(self):
        from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests
        self.fx=LifecycleDrivingControlTests();self.fx.setUp()
    def tearDown(self):self.fx.tearDown()
    def q3(self):return self.fx.at_gate('HG-Q3')

    def test_actual_formal_caller_boundary_and_lineage(self):
        s,a=self.q3();b=runtime_identity(a.runtime,a.thread_id);owner=Q3PresentationOwner(s._workspace)
        self.assertEqual('NOT_STARTED',owner.observe(b)['state'])
        with self.assertRaisesRegex(ValueError,'PRESENTATION_REQUIRED'):a.activate('HG-Q3')
        from tests.m2.test_runtime_authority_inspection import tree
        def protected():
            return {k:v for k,v in tree(s._workspace).items()
                    if not k.startswith('human-decisions/q3-presentations')
                    and not k.startswith('human-decisions/contexts') and k != 'human-decisions/active.json'}
        protected_before=protected()
        before=s.candidate;count=[]
        context=a.deliver_q3_presentation(lambda attempt: count.append(attempt.packet))
        self.assertEqual(1,len(count));self.assertEqual(before,s.candidate)
        self.assertEqual(protected_before,protected())
        self.assertIsNone(a.runtime._lifecycle.get('q3_acceptance'))
        self.assertEqual(b,context['platform_boundary']['q3_presentation'])
        self.assertEqual(context,a.activate('HG-Q3'))
        with self.assertRaisesRegex(ValueError,'BLOCKED:COMPLETED'):a.deliver_q3_presentation(lambda _:count.append('bad'))
        self.assertEqual(1,len(count))
        view=inspect_q3_presentation(s._workspace,s._runtime_binding.binding_hash)
        self.assertEqual('COMPLETED',view['state'],view);self.assertEqual(context['context_id'],view['activation_context_ref'])
        # A different process observes the real persisted Formal enrollment.
        script = """
import json,sys
from pathlib import Path
from aipe_vnext_m2.production.q3_presentation import inspect_q3_presentation
print(json.dumps(inspect_q3_presentation(Path(sys.argv[1]),sys.argv[2])))
"""
        process=subprocess.run([sys.executable,'-B','-c',script,str(s._workspace),s._runtime_binding.binding_hash],
            env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':os.pathsep.join(sys.path)},
            capture_output=True,text=True,timeout=30)
        self.assertEqual(0,process.returncode,process.stderr)
        restarted=json.loads(process.stdout)
        self.assertEqual(b['presentation_id'],restarted['presentation_id'])
        self.assertEqual('COMPLETED',restarted['state'])
        correlation=a.correlation_root/'active.json';old=correlation.read_bytes();correlation.unlink()
        with self.assertRaisesRegex(ValueError,'LINEAGE_INVALID'):a.activate('HG-Q3')
        correlation.write_bytes(old)
        result=self.fx.decide(s,a)
        self.assertEqual('PROTOTYPE_DESIGN_AUTHORIZED',result['status'])

    def test_callback_failure_and_missing_context_never_replay(self):
        s,a=self.q3()
        def fail(_):raise RuntimeError('delivery unknown')
        with self.assertRaises(RuntimeError):a.deliver_q3_presentation(fail)
        with self.assertRaisesRegex(ValueError,'OUTCOME_UNKNOWN'):a.prepare_q3_presentation()
        with self.assertRaisesRegex(ValueError,'OUTCOME_UNKNOWN'):a.activate('HG-Q3')

    def test_completed_missing_active_context_blocks_reactivation(self):
        s,a=self.q3();a.deliver_q3_presentation(lambda _:None)
        (a.port.root/'active.json').unlink()
        with self.assertRaises(ValueError):a.activate('HG-Q3')
        with self.assertRaisesRegex(ValueError,'COMPLETED'):a.prepare_q3_presentation()

    def test_pre_ack_user_turn_excluded_from_input_boundary(self):
        s,a=self.q3();attempt=a.prepare_q3_presentation()
        self.fx.log.user('ACCEPT')
        context=a.complete_q3_presentation(attempt)
        self.assertEqual([],a._observations(context))
        self.fx.log.user('ACCEPT');self.assertEqual(1,len(a._observations(context)))

    def test_inspection_readonly_and_legacy(self):
        from tests.m2.test_runtime_authority_inspection import tree
        from aipe_vnext_m2.inspection import inspect_runtime_authority
        s,a=self.q3();before=tree(self.fx.fx.fx.root)
        v=inspect_runtime_authority(workspace_root=s._workspace,candidate_id=s._candidate_id,production_binding=s._runtime_binding).to_dict()
        self.assertEqual('NOT_STARTED',v['q3_presentation_state']['state'],v['q3_presentation_state'])
        self.assertEqual(before,tree(self.fx.fx.fx.root))
        owner=Q3PresentationOwner(s._workspace);owner._path(runtime_identity(a.runtime,a.thread_id)).unlink()
        self.assertEqual('ENROLLMENT_REQUIRED',inspect_q3_presentation(s._workspace,s._runtime_binding.binding_hash)['state'])
        with self.assertRaisesRegex(ValueError,'REQUIRES_REVIEW_REQUEST'):
            a.runtime.open(s.review_packet)
        with self.assertRaisesRegex(ValueError,'ENROLLMENT_REQUIRED'):a.prepare_q3_presentation()
