"""Synthetic Human transactions through the existing Adapter/Port, no live smoke."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.m2.test_runtime_authority_inspection import RuntimeAuthorityInspectionTests, tree
from aipe_vnext_m2.gates.durable_decision import (
    MARKER, VERSION, DecisionContractRejected, parse_request, validate_request,
    validate_relations, inspect_writer_history, project_ref,
)
from aipe_vnext_m2.gates.human_decision import normalize_decision
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime


def authority_tree(root):
    # The existing Adapter audits observed input before writer validation.
    # Exclude only its non-authoritative diagnostic trace, not transaction owners.
    return {k:v for k,v in tree(root).items()
            if not k.startswith('human-decisions/interaction-traces')}


class DurableDecisionIntegrationTests(unittest.TestCase):
    setUp = RuntimeAuthorityInspectionTests.setUp
    tearDown = RuntimeAuthorityInspectionTests.tearDown
    start = RuntimeAuthorityInspectionTests.start
    request = RuntimeAuthorityInspectionTests.request
    decide = RuntimeAuthorityInspectionTests.decide
    at_gate = RuntimeAuthorityInspectionTests.at_gate
    prototype = RuntimeAuthorityInspectionTests.prototype
    prototype_stage = RuntimeAuthorityInspectionTests.prototype_stage
    inspect = RuntimeAuthorityInspectionTests.inspect

    def payload(self, s, a, scope_type='PROJECT'):
        context = a.port.active_context()
        scope = {'scope_type': scope_type, 'project_ref': project_ref(self.inspect(s)['identity'])}
        if scope_type != 'PROJECT':
            scope['candidate_ref'] = context['candidate_ref']
        if scope_type == 'ARTIFACT':
            scope['artifact_type'] = 'PRODUCT_CANDIDATE'
        if scope_type == 'GATE':
            scope.update(gate_id=context['gate_id'], source_gate_revision=context['source_gate_revision'])
        return {'schema_version': VERSION, 'decision_type': 'BUSINESS_RULE',
                'decision_payload': {'statement': '仅本学院管理员可修改本学院学生资料。'},
                'scope': scope, 'relation': {'operation': 'NEW'}}

    def submit(self, s, a, value):
        self.decide(s, a, MARKER + json.dumps(value, ensure_ascii=False))
        _, history = inspect_writer_history(a.runtime)
        context = a.runtime.human_decision_port.root / 'receipts'
        records = [json.loads(p.read_text()) for p in context.glob('*.json')]
        event = next(r['result']['durable_decision'] for r in records
                     if r['envelope']['observed_user_turn']['raw_human_input'] == MARKER + json.dumps(value, ensure_ascii=False))
        self.assertIn(event, history)
        return event

    def related(self, payload, predecessor, operation):
        value = deepcopy(payload)
        key = 'reaffirms_decision_id' if operation == 'REAFFIRM' else 'supersedes_decision_id'
        value['relation'] = {'operation': operation, key: predecessor['decision_id'],
                             'predecessor_hash': predecessor['decision_hash']}
        return value

    def test_new_reaffirm_supersede_chain_and_legacy_gate_separation(self):
        s,a = self.at_gate('HG-Q1')
        payload = self.payload(s,a)
        d1 = self.submit(s,a,payload)
        self.request(s,a)
        reaffirm = self.related(payload,d1,'REAFFIRM')
        r1 = self.submit(s,a,reaffirm)
        self.assertEqual(d1['decision_id'], r1['decision_id'])
        self.assertNotEqual(d1['event_hash'], r1['event_hash'])
        self.request(s,a)
        second = self.related(payload,d1,'SUPERSEDE')
        second['decision_payload']['statement'] = '管理员可查看，修改必须经复核。'
        d2 = self.submit(s,a,second)
        self.prototype(s); self.request(s,a,'进入原型交互审核')
        before=authority_tree(s._workspace)
        with self.assertRaisesRegex(DecisionContractRejected,'CONFLICTING_SUCCESSOR'):
            self.decide(s,a,MARKER+json.dumps(second,ensure_ascii=False))
        self.assertEqual(before,authority_tree(s._workspace))
        third = self.related(second,d2,'SUPERSEDE')
        third['decision_payload']['statement'] = '管理员只可查看，禁止修改。'
        d3 = self.submit(s,a,third)
        self.assertNotEqual(d2['decision_id'],d3['decision_id'])
        self.assertEqual('COMPLETE', self.inspect(s)['authority_data_integrity'])
        self.assertEqual(4,len(inspect_writer_history(a.runtime)[1]))
        # Gate facts remain their existing type; no decision payload is retrofitted.
        for p in (s._workspace/'accepted-decisions').glob('*.json'):
            self.assertNotIn('durable_decision',json.loads(p.read_text()))

    def test_reconfirmation_does_not_supersede_or_mutate_history(self):
        s,a=self.at_gate('HG-Q1'); payload=self.payload(s,a)
        first=self.submit(s,a,payload)
        self.request(s,a);self.decide(s,a)
        self.request(s,a);self.decide(s,a)
        old={str(p):p.read_bytes() for p in (s._workspace/'accepted-decisions').glob('*.json')}
        s.revise_product_definition(earliest_gate='HG-Q1')
        for gate in ('HG-Q1','HG-Q2'):
            self.request(s,a);self.decide(s,a)
        self.assertEqual([first],inspect_writer_history(a.runtime)[1])
        for p,data in old.items(): self.assertEqual(data,Path(p).read_bytes())
        self.assertEqual(2,sum(json.loads(p.read_text()).get('reconfirmation') is True
            for p in (s._workspace/'accepted-decisions').glob('*.json')))

    def test_q2_restart_payload_without_transcript_or_capability(self):
        s,a=self.at_gate('HG-Q2'); payload=self.payload(s,a)
        event=self.submit(s,a,payload)
        runtime=a.runtime
        fresh=FormalProductGateRuntime(runtime.workspace,runtime.repository,runtime.repository_binding,
                                       runtime.production_binding,runtime.candidate_id)
        self.log.path.unlink()
        before=tree(self.fx.fx.root)
        self.assertEqual([event],inspect_writer_history(fresh)[1])
        inspected=self.inspect(s,runtime=fresh)
        self.assertEqual('ABSENT',inspected['runtime_capabilities']['completion_authorization'])
        self.assertEqual('RUNTIME_RECONSTRUCTION_REQUIRED',inspected['execution_continuability'])
        self.assertIsNone(fresh._completion_authorization)
        self.assertEqual(before,tree(self.fx.fx.root))

    def test_all_scope_types_and_deterministic_history(self):
        s,a=self.at_gate('HG-Q1'); d1=self.submit(s,a,self.payload(s,a,'ARTIFACT'))
        self.request(s,a); d2=self.submit(s,a,self.payload(s,a,'GATE'))
        self.assertNotEqual(d1['scope'],d2['scope'])
        before=inspect_writer_history(a.runtime)
        for p in s._workspace.rglob('*'): os.utime(p,(1,1))
        original=Path.glob
        with patch.object(Path,'glob',lambda p,pattern: iter(reversed(list(original(p,pattern))))):
            after=inspect_writer_history(a.runtime)
        self.assertEqual(before,after)

    def test_writer_rejections_precede_transaction_mutation(self):
        s,a=self.at_gate('HG-Q1'); payload=self.payload(s,a)
        d1=self.submit(s,a,payload);self.request(s,a)
        cases=[]
        missing=self.related(payload,d1,'SUPERSEDE');missing['relation'].pop('supersedes_decision_id');cases.append(missing)
        unknown=self.related(payload,d1,'REAFFIRM');unknown['relation']['reaffirms_decision_id']='DURABLE::'+'0'*64;cases.append(unknown)
        bad_hash=self.related(payload,d1,'SUPERSEDE');bad_hash['relation']['predecessor_hash']='0'*64;cases.append(bad_hash)
        cross=self.related(payload,d1,'REAFFIRM');cross['scope']['project_ref']['candidate_id']='OTHER';cases.append(cross)
        changed=self.related(payload,d1,'REAFFIRM');changed['decision_payload']['statement']='新语义';cases.append(changed)
        scope=self.payload(s,a,'ARTIFACT');scope=self.related(scope,d1,'SUPERSEDE');cases.append(scope)
        for value in cases:
            with self.subTest(value=value):
                # Transcript is intentionally outside the inspected workspace.
                before=authority_tree(s._workspace)
                if 'supersedes_decision_id' not in value['relation'] and value['relation']['operation']=='SUPERSEDE':
                    result=self.decide(s,a,MARKER+json.dumps(value,ensure_ascii=False))
                    self.assertEqual('INVALID_DURABLE_DECISION',result['status'])
                    self.assertNotIn('human_decision_evidence',result)
                else:
                    with self.assertRaises(ValueError): self.decide(s,a,MARKER+json.dumps(value,ensure_ascii=False))
                self.assertEqual(before,authority_tree(s._workspace))
        self.submit(s,a,self.related(payload,d1,'REAFFIRM'))

    def test_payload_tamper_and_unclosed_predecessor_fail_inspection(self):
        s,a=self.at_gate('HG-Q1');self.submit(s,a,self.payload(s,a));self.request(s,a)
        p=next((s._workspace/'human-decisions/receipts').glob('*.json'));original=p.read_bytes()
        receipt=json.loads(original)
        for mutate in (lambda v:v.update(status='EVIDENCE_ISSUED'),
                       lambda v:v['result']['durable_decision']['decision_payload'].update(statement='伪造')):
            value=deepcopy(receipt);mutate(value);p.write_text(json.dumps(value))
            with self.assertRaisesRegex(DecisionContractRejected,'AUTHORITY_INSPECTION_NOT_COMPLETE'):
                inspect_writer_history(a.runtime)
            p.write_bytes(original)


class RelationContractTests(unittest.TestCase):
    def node(self, ident, predecessor=None, scope=None):
        return {'decision_id':ident,'decision_hash':ident+'hash','decision_type':'CONSTRAINT',
                'decision_payload':{'statement':ident},
                'scope':scope or {'scope_type':'PROJECT','project_ref':{'candidate_id':'P'}},
                'relation':({'operation':'NEW'} if predecessor is None else
                            {'operation':'SUPERSEDE','supersedes_decision_id':predecessor,
                             'predecessor_hash':predecessor+'hash'})}

    def test_graph_negative_matrix(self):
        a=self.node('A'); b=self.node('B','A'); c=self.node('C','B')
        validate_relations([c,a,b])
        cases=[([self.node('A','A')],'SELF_SUPERSEDE'),
               ([self.node('A','C'),b,c],'SUPERSESSION_CYCLE'),
               ([b],'PREDECESSOR_NOT_FOUND'),
               ([a,b,self.node('C','A')],'CONFLICTING_SUCCESSOR')]
        bad=deepcopy(b);bad['relation']['predecessor_hash']='wrong';cases.append(([a,bad],'HASH_MISMATCH'))
        cross=deepcopy(b);cross['scope']['project_ref']['candidate_id']='other';cases.append(([a,cross],'CROSS_PROJECT'))
        for values,error in cases:
            with self.subTest(error=error),self.assertRaisesRegex(DecisionContractRejected,error):validate_relations(values)

    def test_scope_parallel_and_unresolved(self):
        a=self.node('A',scope={'scope_type':'ARTIFACT','project_ref':{'candidate_id':'P'},'candidate_ref':'one'})
        b=self.node('B',scope={'scope_type':'ARTIFACT','project_ref':{'candidate_id':'P'},'candidate_ref':'two'})
        validate_relations([a,b])
        c=self.node('C','A',scope=b['scope'])
        with self.assertRaisesRegex(DecisionContractRejected,'INCOMPATIBLE_SCOPE'):validate_relations([a,c])
        c['scope']={'scope_type':'PROJECT','project_ref':{'candidate_id':'P'}}
        with self.assertRaisesRegex(DecisionContractRejected,'UNRESOLVED_SCOPE_OVERLAP'):validate_relations([a,c])

    def test_no_inference_and_strict_input(self):
        self.assertNotIn('durable_decision_request',normalize_decision('ACCEPT'))
        self.assertNotIn('durable_decision_request',normalize_decision('整体方向接受。'))
        with self.assertRaises(ValueError):normalize_decision('ACCEPT',interpretation={'durable_decision_request':{}})
        for raw in (MARKER+'{}',MARKER+'{"x":1,"x":2}',MARKER+'NaN','REJECT\nAIPE_DURABLE_DECISION_V1\n{}'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):parse_request(raw)

    def test_schema_rejects_missing_extra_and_wrong_typed_fields(self):
        value={'schema_version':VERSION,'decision_type':'CONSTRAINT',
               'decision_payload':{'statement':'保留审计记录'},
               'scope':{'scope_type':'PROJECT','project_ref':{'candidate_id':'P',
                        'product_session_id':'S','workspace_identity':'1'*64}},
               'relation':{'operation':'NEW'}}
        validate_request(value)
        variants=[]
        for key in value:
            bad=deepcopy(value);bad.pop(key);variants.append(bad)
        bad=deepcopy(value);bad['decision_payload']['statement']='  ';variants.append(bad)
        bad=deepcopy(value);bad['scope']['scope_type']='PAGE';variants.append(bad)
        bad=deepcopy(value);bad['relation']['supersedes_decision_id']='DURABLE::'+'2'*64;variants.append(bad)
        for operation,key in [('REAFFIRM','reaffirms_decision_id'),('SUPERSEDE','supersedes_decision_id')]:
            good=deepcopy(value);good['relation']={'operation':operation,key:'DURABLE::'+'2'*64,'predecessor_hash':'3'*64}
            validate_request(good)
            for missing in (key,'predecessor_hash'):
                bad=deepcopy(good);bad['relation'].pop(missing);variants.append(bad)
        for bad in variants:
            with self.subTest(value=bad),self.assertRaises(DecisionContractRejected):validate_request(bad)


if __name__ == '__main__':
    unittest.main()
