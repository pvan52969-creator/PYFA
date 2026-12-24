"""Pipeline dependency and immutable-input qualification; synthetic Host only."""
from copy import deepcopy
from pathlib import Path
import json
import sqlite3
import unittest
from unittest.mock import patch

from tests.m2.test_q2_product_effect import Q2ProductEffectTests
from aipe_vnext_m2.production.q2_effect import (
    Q2EffectOwner, Q2EffectRejected, Q2Operation, bind_request, operation_id,
)
from aipe_vnext_m2.gates.contracts import canonical_hash


class PipelineEffectTests(unittest.TestCase):
    def setUp(self):
        fx = Q2ProductEffectTests(); fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.owner = fx.owner
        self.base = {k:v for k,v in fx.identity.items() if k not in {'request_ref','compatibility','dependency','stage'}}
        self.context = {'candidate':deepcopy(self.base['candidate_ref']), 'frozen_source':'exact source'}
        self.synthesis_request = {'request_hash':'a'*64,'goal':{'product_context':self.context}}
        self.response = {'proposal':{'meaning':'exact meaning'}}
        self.support_request = {'proposal':self.response['proposal'],'product_context':self.context,
                                'delta':{'operations':['a']}}

    def synthesis(self):
        self.owner.invoke(self.base, lambda r:self.response, self.synthesis_request, lambda r:(r['proposal'],{}))
        return self.owner.observe(self.base)

    def support_identity(self):
        return self.owner.downstream_identity(self.base, Q2Operation.SUPPORT, self.support_request, stage='PRE_COMMIT_SUPPORT_REVIEW')

    def test_mixed_states_exact_input_and_one_call_per_operation(self):
        syn = self.synthesis(); identity = self.support_identity(); calls=[]
        self.assertEqual('NOT_STARTED',self.owner.observe(identity)['effect_state'])
        result, ref = self.owner.assess(identity,lambda r:calls.append(r) or {'accepted':True},self.support_request,lambda r:r)
        self.assertEqual(1,len(calls))
        fresh=Q2EffectOwner(self.owner.root.parent,self.owner.scope)
        self.assertEqual(self.support_request,fresh.read_request(identity))
        self.assertEqual((result,ref),fresh.assess(identity,lambda r:self.fail('REPLAY'),self.support_request,lambda r:r))
        request={'candidate':dict(self.base['candidate_ref'],candidate_version=4),'stage':'HG-Q3'}
        ready=fresh.downstream_identity(self.base,Q2Operation.READINESS,request,candidate_ref=request['candidate'],stage='HG-Q3')
        self.assertEqual('NOT_STARTED',fresh.observe(ready)['effect_state'])
        fresh.assess(ready,lambda r:calls.append(r) or {'ready':True},request,lambda r:r)
        self.assertEqual(2,len(calls))
        pipeline=fresh.observe_pipeline(self.base,dict(request['candidate'],candidate_version=5))
        self.assertEqual('STALE_CANDIDATE',pipeline[Q2Operation.READINESS.value]['freshness'])
        self.assertEqual(syn,fresh.observe(self.base) | {'store_revision':syn['store_revision'],'store_head':syn['store_head']})

    def test_unknown_support_blocks_only_its_downstream(self):
        self.synthesis(); identity=self.support_identity()
        self.owner._claim(identity,self.support_request)
        pipeline=self.owner.observe_pipeline(self.base)
        self.assertEqual('COMPLETED_SUCCESS',pipeline[Q2Operation.SYNTHESIS.value]['effect_state'])
        self.assertEqual('OUTCOME_UNKNOWN',pipeline[Q2Operation.SUPPORT.value]['effect_state'])
        self.assertEqual('NOT_STARTED',pipeline[Q2Operation.READINESS.value]['effect_state'])
        with self.assertRaises(Q2EffectRejected):
            self.owner.downstream_identity(self.base,Q2Operation.READINESS,{},stage='HG-Q3')
        with self.assertRaises(Q2EffectRejected):
            self.owner.assess(identity,lambda r:self.fail('REPLAY'),self.support_request,lambda r:r)

    def test_different_semantics_never_share_identity_or_bypass_claim(self):
        first=bind_request(self.base,self.synthesis_request)
        second=bind_request(self.base,{**self.synthesis_request,'new':'meaning'})
        self.assertNotEqual(operation_id(first),operation_id(second))
        self.owner._claim(first,self.synthesis_request)
        with self.assertRaises(Q2EffectRejected):self.owner._claim(second,{**self.synthesis_request,'new':'meaning'})

    def test_legacy_enrollment_is_not_missing_operation(self):
        marker=self.owner.root/'enrolled.json'
        value=json.loads(marker.read_text());value['scope']['schema_version']='AIPE_Q2_PRODUCT_EFFECT_V1'
        marker.write_text(json.dumps(value))
        self.assertEqual({'UNVERIFIED_LEGACY'}, {v['effect_state'] for v in self.owner.observe_pipeline(self.base).values()})

    def test_parser_change_rejected_before_reinterpreting(self):
        self.synthesis();identity=self.support_identity()
        self.owner.assess(identity,lambda r:{'ok':True},self.support_request,lambda r:r)
        with patch('aipe_vnext_m2.production.q2_effect.compatibility',return_value={'new':'implementation'}):
            with self.assertRaisesRegex(Q2EffectRejected,'PARSER_INCOMPATIBLE'):
                self.owner.assess(identity,lambda r:self.fail('REPLAY'),self.support_request,lambda r:self.fail('REINTERPRETED'))
        with self.assertRaisesRegex(Q2EffectRejected,'NORMALIZATION_MISMATCH'):
            self.owner.assess(identity,lambda r:self.fail('REPLAY'),self.support_request,lambda r:{'changed':True})

    def test_request_corruption_and_dependency_result_tamper_fail_closed(self):
        self.synthesis();identity=self.support_identity()
        wrong=deepcopy(identity);wrong['dependency']['result_hash']='0'*64
        with self.assertRaises(Q2EffectRejected):self.owner._claim(wrong,self.support_request)
        with sqlite3.connect(self.owner.path) as db:
            db.execute('DROP TRIGGER immutable_request_update')
            db.execute("UPDATE requests SET content='{}'")
        self.assertEqual('INVALID',self.owner.observe(self.base)['effect_state'])
        with self.assertRaises(Q2EffectRejected):self.owner.read_request(self.base)

    def test_support_input_must_match_exact_synthesis(self):
        self.synthesis();request=deepcopy(self.support_request);request['proposal']['meaning']='other'
        with self.assertRaisesRegex(Q2EffectRejected,'SUPPORT_INPUT_MISMATCH'):
            self.owner.downstream_identity(self.base,Q2Operation.SUPPORT,request,stage='PRE_COMMIT_SUPPORT_REVIEW')

    def test_failure_not_retried_and_request_object_cannot_mutate_snapshot(self):
        identity=bind_request(self.base,self.synthesis_request)
        def host(request):
            request.clear()
            return {'bad':True}
        def reject(response):raise ValueError('contract rejected')
        with self.assertRaises(ValueError):self.owner._execute(identity,host,self.synthesis_request,reject)
        self.assertEqual('COMPLETED_FAILURE',self.owner.observe(identity)['effect_state'])
        self.assertEqual(self.synthesis_request,self.owner.read_request(identity))
        with self.assertRaises(Q2EffectRejected):self.owner.assess(identity,lambda r:self.fail('REPLAY'),self.synthesis_request,reject)

    def test_unbound_synthesis_dispatcher_rejected_before_host(self):
        from aipe_vnext_m2.production.host_contract import ProductionHostEdge
        edge=ProductionHostEdge(response_dispatcher=lambda r,**kw: ({},{}))
        with self.assertRaisesRegex(ValueError,'Q2_EFFECT_PARSER_UNBOUND'):
            edge.invoke(lambda r:self.fail('UNBOUND_HOST'),goal={},candidate={},stage='PRODUCT_COMPLETION',q2_effect=(self.owner,self.base))
        self.assertEqual('NOT_STARTED',self.owner.observe(self.base)['effect_state'])

    def test_readiness_semantics_keep_candidate_decisions_and_working_inputs(self):
        from aipe_vnext_m2.production.stage_readiness import _request_semantics
        original={'request_hash':'old','candidate':{'candidate_hash':'a'},'working_context':{'records':['original'],
            'decision_context':{'status':'COMPLETE','unresolved_decisions':[], 'applicable_active_decisions':['fact'],
                'source_view_identity':{'view_hash':'old','input_manifest_hash':'old','identity':{'task':'t'}}}}}
        derived=deepcopy(original);derived['request_hash']='new'
        derived['working_context']['decision_context']['source_view_identity'].update(view_hash='new',input_manifest_hash='new')
        self.assertEqual(_request_semantics(original),_request_semantics(derived))
        for field in ('candidate','working_context'):
            changed=deepcopy(derived)
            if field=='candidate':changed['candidate']['candidate_hash']='different'
            else:changed['working_context']['records']=['different']
            self.assertNotEqual(_request_semantics(original),_request_semantics(changed))
        changed=deepcopy(derived);changed['working_context']['decision_context']['applicable_active_decisions']=['different']
        self.assertNotEqual(_request_semantics(original),_request_semantics(changed))
