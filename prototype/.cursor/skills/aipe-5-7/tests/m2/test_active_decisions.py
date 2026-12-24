"""Reader graph defense and persisted synthetic Human authority regressions."""
from contextlib import ExitStack
import builtins
import io
from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.durable_decision import materialize, VERSION
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.inspection.runtime import RuntimeAuthorityInspection
from aipe_vnext_m2.inspection.active_decisions import derive_active_decisions, read_active_decisions
from tests.m2.test_durable_decision_contract import DurableDecisionIntegrationTests
from tests.m2.test_runtime_authority_inspection import tree


PROJECT = {'product_session_id': 'S', 'candidate_id': 'C', 'workspace_identity': '1'*64}
CANDIDATE = {'candidate_id': 'C', 'candidate_version': 1, 'candidate_hash': '2'*64}


def event(number, predecessor=None, operation='NEW', scope=None):
    request = {'schema_version': VERSION, 'decision_type': 'CONSTRAINT',
        'decision_payload': {'statement': 'Keep explicit authority'},
        'scope': scope or {'scope_type': 'PROJECT', 'project_ref': PROJECT},
        'relation': {'operation': operation}}
    if predecessor:
        key = 'reaffirms_decision_id' if operation == 'REAFFIRM' else 'supersedes_decision_id'
        request['relation'].update({key: predecessor['decision_id'], 'predecessor_hash': predecessor['decision_hash']})
        if operation == 'REAFFIRM':
            request['decision_payload'] = predecessor['decision_payload']
    context = {'candidate_ref': CANDIDATE, 'gate_id': 'HG-Q1', 'source_gate_revision': number,
               'context_id': f'{number:064x}', 'packet_hash': '3'*64, 'production_binding_hash': '4'*64}
    evidence = {'outcome': 'ACCEPT', 'response_id': 'USER_TURN_'+f'{number:064x}',
                'commit_id': f'{number:024x}', 'response_hash': '5'*64, 'evidence_hash': '6'*64}
    return materialize(request, {'decision_context': context}, evidence,
                       'human-decisions/receipts/'+f'{number:064x}'+'.json', PROJECT)


def inspection(events):
    facts = []; contexts = []; sources = []; transactions = []
    for e in events:
        ref = '/workspace/' + e['source_human_authority']['receipt_ref']
        facts.append({'receipt_ref': ref, 'event': e})
        contexts.append({'receipt_ref': ref, 'context': e['source_human_authority']})
        sources.append({'ref': ref, 'source_type': 'HUMAN_DECISION',
                        'validation_status': 'COMPLETE', 'sha256': '7'*64})
        transactions.append({'ref': ref, 'status': 'COMPLETE', 'persisted_status': 'APPLIED'})
    return {'schema_version': 'AIPE_RUNTIME_AUTHORITY_INSPECTION_V1',
        'identity': {**PROJECT, 'workspace': '/workspace', 'candidate': CANDIDATE},
        'authority_data_integrity': 'COMPLETE', 'transaction_completeness': 'COMPLETE',
        'durable_decision_facts': facts, 'retained_review_contexts': contexts,
        'sources': sources, 'transactions': transactions, 'diagnostics': []}


def derive(value, **kw):
    return derive_active_decisions(RuntimeAuthorityInspection(json.dumps(value)), **kw).to_dict()


def rehash(e):
    e['decision_hash'] = canonical_hash({k:e[k] for k in
        ('decision_id','decision_type','decision_payload','scope')})
    e['event_hash'] = canonical_hash({k:v for k,v in e.items() if k != 'event_hash'})


class ActiveDecisionGraphTests(unittest.TestCase):
    def test_new_independent_and_immutable(self):
        a,b=event(1),event(2)
        view=derive_active_decisions(RuntimeAuthorityInspection(json.dumps(inspection([b,a]))))
        result=view.to_dict()
        self.assertEqual('COMPLETE',result['status'])
        self.assertEqual(2,len(result['active_decisions']))
        self.assertTrue(all(r['applicability']['status']=='APPLICABLE' for r in result['active_decisions']))
        result['active_decisions'].clear()
        self.assertEqual(2,len(view.to_dict()['active_decisions']))
        with self.assertRaises(FrozenInstanceError): view.payload_json='{}'
        with self.assertRaises(TypeError): derive_active_decisions({})

    def test_repeated_reaffirm_then_multihop(self):
        a=event(1); r1=event(2,a,'REAFFIRM'); r2=event(3,a,'REAFFIRM')
        result=derive(inspection([r2,a,r1]))
        self.assertEqual(1,len(result['active_decisions']))
        self.assertEqual(2,len(result['active_decisions'][0]['lineage']['reaffirmations']))
        b=event(4,a,'SUPERSEDE'); c=event(5,b,'SUPERSEDE')
        result=derive(inspection([c,r2,a,b,r1]))
        self.assertEqual('COMPLETE',result['status'],result['diagnostics'])
        self.assertEqual([c['decision_id']],[x['decision_id'] for x in result['active_decisions']])
        self.assertEqual(2,len(result['historical_decisions']))
        self.assertEqual([a['decision_id'],b['decision_id']],result['active_decisions'][0]['lineage']['ancestor_decision_ids'])
        self.assertEqual(result,derive(inspection([r1,b,a,r2,c])))

    def test_scope_exactness_and_explicit_gate_context(self):
        for kind in ('ARTIFACT','GATE'):
            scope={'scope_type':kind,'project_ref':PROJECT,'candidate_ref':CANDIDATE}
            if kind=='ARTIFACT': scope['artifact_type']='PRODUCT_CANDIDATE'
            else: scope.update(gate_id='HG-Q1',source_gate_revision=1)
            a=event(1,scope=scope); i=inspection([a])
            row=derive(i)['active_decisions'][0]
            self.assertEqual('APPLICABLE' if kind=='ARTIFACT' else 'ACTIVE_BUT_APPLICABILITY_UNRESOLVED',row['applicability']['status'])
            self.assertEqual('APPLICABLE',derive(i,review_context_id=a['source_human_authority']['context_id'])['active_decisions'][0]['applicability']['status'])
            i['identity']['candidate']={**CANDIDATE,'candidate_version':2}
            if kind=='ARTIFACT': self.assertEqual('NOT_APPLICABLE',derive(i)['active_decisions'][0]['applicability']['status'])
            self.assertEqual('UNRESOLVED',derive(i,review_context_id='unverified')['status'])
            if kind=='GATE':
                b=event(2); i=inspection([a,b])
                rows=derive(i,review_context_id=b['source_human_authority']['context_id'])['active_decisions']
                self.assertEqual('NOT_APPLICABLE',next(r for r in rows if r['decision_id']==a['decision_id'])['applicability']['status'])

    def test_broken_graphs_fail_closed(self):
        a=event(1); b=event(2,a,'SUPERSEDE')
        cases={}
        cases['missing']=[b]
        cases['conflict']=[a,b,event(3,a,'SUPERSEDE')]
        cases['duplicate_identity']=[a,deepcopy(a)]
        self_edge=deepcopy(b); self_edge['relation']['supersedes_decision_id']=b['decision_id']; rehash(self_edge)
        cases['self']=[self_edge]
        cyc=deepcopy(a);cyc['relation']={'operation':'SUPERSEDE','supersedes_decision_id':b['decision_id'],'predecessor_hash':b['decision_hash']};rehash(cyc)
        cases['cycle']=[cyc,b]
        bad=deepcopy(a);bad['decision_payload']['statement']='';rehash(bad);cases['malformed_predecessor']=[bad,b]
        cross=deepcopy(b);cross['scope']=deepcopy(b['scope']);cross['scope']['project_ref']['candidate_id']='OTHER';rehash(cross);cases['cross_project']=[a,cross]
        cross=deepcopy(b);cross['scope']={'scope_type':'ARTIFACT','artifact_type':'PRODUCT_CANDIDATE','project_ref':PROJECT,'candidate_ref':CANDIDATE};rehash(cross);cases['cross_scope']=[a,cross]
        r=event(3,a,'REAFFIRM');cases['reaffirm_after_supersede']=[a,b,r]
        cases['reaffirm_missing']=[r]
        r=deepcopy(r);r['scope']['project_ref']={**PROJECT,'candidate_id':'OTHER'};rehash(r);cases['reaffirm_cross_project']=[a,r]
        for label,events in cases.items():
            with self.subTest(label=label):
                result=derive(inspection(events))
                self.assertEqual('UNRESOLVED',result['status'])
                self.assertFalse(result['active_decisions'])
                self.assertEqual(len(events),len(result['unresolved_decisions']))
        for field,value in [('relation',{'operation':'MAGIC'}),('scope',{'scope_type':'PAGE'}),('event_hash','0'*64)]:
            bad=deepcopy(a);bad[field]=value
            self.assertEqual('UNRESOLVED',derive(inspection([bad]))['status'])

    def test_inspection_failure_and_inconsistent_snapshot(self):
        a=event(1)
        for field,value in [('authority_data_integrity','INCONSISTENT'),('transaction_completeness','INCOMPLETE'),('retained_review_contexts',[])]:
            i=inspection([a]);i[field]=value
            self.assertEqual('UNRESOLVED',derive(i)['status'])
        i=inspection([a]);i['transactions'][0]['persisted_status']='EVIDENCE_ISSUED'
        self.assertFalse(derive(i)['active_decisions'])
        i=inspection([a]);del i['durable_decision_facts']
        self.assertEqual('UNRESOLVED',derive(i)['status'])


class ActiveDecisionIntegrationTests(unittest.TestCase):
    for _name in ('setUp','tearDown','start','request','decide','at_gate','prototype',
                  'prototype_stage','inspect','payload','submit','related'):
        locals()[_name]=getattr(DurableDecisionIntegrationTests,_name)

    def read(self,s,**kw):
        before=tree(self.fx.fx.root)
        def read_only(original):
            def checked(file, mode='r', *args, **kwargs):
                if any(flag in mode for flag in ('w','a','x','+')):
                    raise AssertionError('READER_WRITE_ATTEMPT')
                return original(file, mode, *args, **kwargs)
            return checked
        with ExitStack() as stack:
            stack.enter_context(patch('builtins.open',read_only(builtins.open)))
            stack.enter_context(patch('io.open',read_only(io.open)))
            stack.enter_context(patch.object(FormalProductGateRuntime,'__init__',side_effect=AssertionError('RUNTIME_CONSTRUCTED')))
            for action in ('mkdir','remove','unlink','rename','replace','rmdir'):
                stack.enter_context(patch.object(os,action,side_effect=AssertionError('READER_MUTATION_ATTEMPT')))
            result=read_active_decisions(workspace_root=s._workspace,candidate_id=s._candidate_id,
                                        production_binding=s._runtime_binding,**kw)
        self.assertEqual(before,tree(self.fx.fx.root))
        return result.to_dict()

    def test_persisted_chain_and_downstream(self):
        s,a=self.at_gate('HG-Q1');payload=self.payload(s,a);d1=self.submit(s,a,payload)
        self.request(s,a);self.submit(s,a,self.related(payload,d1,'REAFFIRM'))
        result=self.read(s)
        self.assertEqual('COMPLETE',result['status'],result['diagnostics'])
        self.assertEqual(1,len(result['active_decisions']))
        self.assertEqual(1,len(result['active_decisions'][0]['lineage']['reaffirmations']))
        self.request(s,a);d2=self.submit(s,a,self.related(payload,d1,'SUPERSEDE'))
        self.prototype(s);self.request(s,a,'进入原型交互审核')
        d3=self.submit(s,a,self.related(payload,d2,'SUPERSEDE'))
        result=self.read(s)
        self.assertEqual('COMPLETE',result['status'],result['diagnostics'])
        self.assertEqual(d3['decision_id'],result['active_decisions'][0]['decision_id'])
        self.assertEqual(2,len(result['historical_decisions']))
        # All three downstream projections use this detached view without I/O.
        with patch.object(Path,'read_bytes',side_effect=AssertionError('DOWNSTREAM_RECEIPT_ACCESS')):
            for role in ('Requirement','Implementation','Validation'):
                rows=[{'role':role,'constraint':r['decision_payload']['statement'],
                       'scope':r['scope'],'evidence':r['source_human_authority'], 'lineage':r['lineage']}
                      for r in result['active_decisions'] if r['applicability']['status']=='APPLICABLE']
                self.assertEqual(1,len(rows))

    def test_legacy_reconfirmation_and_determinism(self):
        s,a=self.at_gate('HG-Q1');self.decide(s,a)
        self.assertEqual([],self.read(s)['active_decisions'])
        self.request(s,a);d1=self.submit(s,a,self.payload(s,a));self.request(s,a);self.decide(s,a)
        s.revise_product_definition(earliest_gate='HG-Q1')
        for gate in ('HG-Q1','HG-Q2'): self.request(s,a);self.decide(s,a)
        before=self.read(s)
        self.assertEqual([d1['decision_id']],[r['decision_id'] for r in before['active_decisions']])
        self.assertFalse(before['historical_decisions'])
        self.assertEqual(2,sum(json.loads(p.read_text()).get('reconfirmation') is True
            for p in (s._workspace/'accepted-decisions').glob('*.json')))
        for p in s._workspace.rglob('*'):os.utime(p,(1,1))
        original=Path.glob
        with patch.object(Path,'glob',lambda p,pattern:iter(reversed(list(original(p,pattern))))):
            self.assertEqual(before,self.read(s))
        self.assertEqual(before,self.read(s))

    def test_q2_restart_and_incomplete_authority(self):
        s,a=self.at_gate('HG-Q2');event=self.submit(s,a,self.payload(s,a))
        r=a.runtime
        fresh=FormalProductGateRuntime(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
        self.log.path.unlink()
        result=self.read(s,runtime=fresh)
        self.assertEqual('COMPLETE',result['status'],result['diagnostics'])
        self.assertEqual(event['decision_id'],result['active_decisions'][0]['decision_id'])
        self.assertEqual('ABSENT',result['runtime_capabilities']['completion_authorization'])
        self.assertEqual('RUNTIME_RECONSTRUCTION_REQUIRED',result['execution_continuability'])
        self.assertIsNone(fresh._completion_authorization)
        p=s._workspace/event['source_human_authority']['receipt_ref']; original=p.read_bytes()
        receipt=json.loads(original);receipt['status']='EVIDENCE_ISSUED';p.write_text(json.dumps(receipt))
        self.assertEqual('UNRESOLVED',self.read(s)['status'])
        p.write_bytes(original)
        receipt=json.loads(original);receipt['result']['durable_decision']['decision_payload']['statement']='tampered'
        p.write_text(json.dumps(receipt))
        self.assertFalse(self.read(s)['active_decisions'])
        p.write_bytes(original)
