"""Recovery through the real owner; all Human and Host inputs are synthetic."""
import builtins
from contextlib import ExitStack
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.m2 import test_lifecycle_driving_control as lifecycle_fixture
from tests.m2.test_runtime_authority_inspection import tree
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.completion import contracts
from aipe_vnext_m2.production.q2_effect import owner_for_runtime, operation_identity, bind_request
from aipe_vnext_m2.gates.transaction_completeness import validated_formal_boundaries


class Q2ReconstructionTests(unittest.TestCase):
    def setUp(self):
        self.fx = lifecycle_fixture.LifecycleDrivingControlTests(); self.fx.setUp()
        self.session, self.adapter = self.fx.at_gate('HG-Q2')
        self.fx.decide(self.session, self.adapter)
        self.original = self.adapter.runtime

    def tearDown(self):
        self.fx.tearDown()

    def fresh(self):
        r = self.original
        return FormalProductGateRuntime(r.workspace, r.repository, r.repository_binding,
                                        r.production_binding, r.candidate_id)

    def recover(self, runtime):
        before = tree(self.fx.fx.fx.root)
        issued = set(contracts._ISSUED_COMPLETION_AUTHORIZATIONS)
        result = runtime.reconstruct_q2_runtime()
        self.assertEqual(before, tree(self.fx.fx.fx.root))
        if result['status'] == 'BLOCKED':
            self.assertIsNone(runtime._completion_authorization)
            self.assertEqual(issued, set(contracts._ISSUED_COMPLETION_AUTHORIZATIONS))
        return result

    def test_positive_write_guard_and_scope(self):
        runtime = self.fresh()
        def guarded(original):
            def read(file, mode='r', *args, **kwargs):
                if any(x in mode for x in 'wax+'):
                    raise AssertionError('PERSISTENT_WRITE')
                return original(file, mode, *args, **kwargs)
            return read
        with ExitStack() as stack:
            stack.enter_context(patch('builtins.open', guarded(builtins.open)))
            stack.enter_context(patch('io.open', guarded(io.open)))
            for action in ('mkdir', 'remove', 'unlink', 'rename', 'replace', 'rmdir'):
                stack.enter_context(patch.object(os, action, side_effect=AssertionError('MUTATION')))
            result = self.recover(runtime)
        self.assertEqual('CONTINUABLE', result['status'], result)
        fact = runtime.require_completion_authorization()
        old = self.original.require_completion_authorization()
        self.assertIsNot(fact, old)
        self.assertEqual(fact.descriptor(), old.descriptor())
        self.assertIs(contracts._COMPLETION_RUNTIME_READERS[id(fact)](), runtime)
        self.assertIsNot(contracts._ISSUED_COMPLETION_AUTHORIZATIONS[id(fact)][0],
                         contracts._ISSUED_COMPLETION_AUTHORIZATIONS[id(old)][0])

    def test_negative_persisted_matrix(self):
        r = self.original
        receipt = next(p for p,b in validated_formal_boundaries(r) if b['context']['gate_id']=='HG-Q2')
        session = r.workspace/'human-decisions/session.json'
        pointer = r.repository.root/r.candidate_id/'current.json'
        candidate_path = next(p for p in (r.repository.root/r.candidate_id/'versions').glob('*/candidate.json')
                              if json.loads(p.read_text())['candidate_hash']==r.repository.read(r.candidate_id)['candidate_hash'])
        cases = [
            ('incomplete',receipt,lambda v:v.update(status='PROCESSING')),
            ('missing_APPLIED',receipt,lambda v:v.update(status='EVIDENCE_ISSUED')),
            ('modified_receipt',receipt,lambda v:v.update(envelope_hash='0'*64)),
            ('candidate_material_changed',candidate_path,lambda v:v['intent'].update(summary='changed material')),
            ('candidate_changed',pointer,lambda v:v.update(candidate_version=1)),
            ('session_changed',session,lambda v:v.update(product_session_id='OTHER')),
            ('workspace_changed',session,lambda v:v.update(workspace='/different')),
            ('task_changed',receipt,lambda v:v['envelope']['observed_user_turn'].update(thread_id='OTHER')),
        ]
        for name,path,change in cases:
            with self.subTest(case=name):
                runtime=self.fresh(); raw=path.read_bytes()
                try:
                    value=json.loads(raw);change(value);path.write_text(json.dumps(value))
                    self.assertEqual('BLOCKED',self.recover(runtime)['status'])
                finally:path.write_bytes(raw)
        runtime=self.fresh();raw=receipt.read_bytes()
        try:
            receipt.unlink()
            self.assertEqual('BLOCKED',self.recover(runtime)['status'])
        finally:receipt.write_bytes(raw)
        runtime=self.fresh()
        runtime.production_binding=replace(runtime.production_binding,binding_hash='0'*64)
        self.assertEqual('BLOCKED',self.recover(runtime)['status'])
        transcript=self.fx.log.path;raw=transcript.read_bytes()
        try:
            transcript.write_bytes(raw.replace(b'"session_id":', b'"wrong_session_id":'))
            self.assertEqual('BLOCKED',self.recover(self.fresh())['status'])
            transcript.unlink()
            self.assertEqual('BLOCKED',self.recover(self.fresh())['status'])
        finally:transcript.write_bytes(raw)

    def test_effect_matrix(self):
        r=self.original;owner=owner_for_runtime(r)
        path,boundary=next((p,b) for p,b in validated_formal_boundaries(r) if b['context']['gate_id']=='HG-Q2')
        identity=operation_identity(owner.scope,json.loads(path.read_text()),boundary)
        request={"request_hash":"a"*64}
        identity=bind_request(identity,request)
        db=owner.path;raw=db.read_bytes()
        for name in ('corrupt','operation_mismatch','started','terminal_incomplete','duplicate_conflict'):
            with self.subTest(case=name):
                try:
                    if name=='corrupt':db.write_bytes(b'broken')
                    elif name=='operation_mismatch':
                        owner._claim(dict(identity,q2_context_id='different'),request)
                    elif name=='duplicate_conflict':
                        owner._claim(identity,request)
                        with self.assertRaises(ValueError): owner._claim(identity,request)
                    else:
                        start=owner._claim(identity,request)
                        if name=='terminal_incomplete':
                            owner._close(identity,start,success=True,result={'response':{}})
                    self.assertEqual('BLOCKED',self.recover(self.fresh())['status'])
                finally:db.write_bytes(raw)

    def test_context_unresolved_and_freshness(self):
        from aipe_vnext_m2.production.progression import WorkingContext
        from aipe_vnext_m2.production.decision_context import DecisionContext
        real=WorkingContext.decision_context
        def unresolved(w):
            value=real(w).to_dict();value['unresolved_decisions'].append({'reason':'UNRESOLVED_SCOPE'})
            return DecisionContext(json.dumps(value))
        with patch.object(WorkingContext,'decision_context',unresolved):
            result=self.recover(self.fresh())
            self.assertEqual('BLOCKED',result['status']);self.assertIn('UNRESOLVED',result['diagnostic'])
        count=0
        def stale(w):
            nonlocal count
            value=real(w).to_dict();count+=1
            value['source_view_identity']['view_hash']=str(count)
            return DecisionContext(json.dumps(value))
        with patch.object(WorkingContext,'decision_context',stale):
            result=self.recover(self.fresh())
            self.assertEqual('BLOCKED',result['status']);self.assertIn('INPUT_CHANGED',result['diagnostic'])
