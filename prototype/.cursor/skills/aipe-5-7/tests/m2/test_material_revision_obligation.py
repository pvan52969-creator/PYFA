"""Audit 01 P1 regression. Synthetic Human fixtures; never production authority."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests as Fixture
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.prototype.lifecycle import q4_packet


class MaterialRevisionObligationTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    start = Fixture.start
    at_gate = Fixture.at_gate
    request = Fixture.request
    decide = Fixture.decide
    prototype_stage = Fixture.prototype_stage
    prototype = Fixture.prototype

    def material(self):
        s,a = self.prototype_stage()
        self.prototype(s)
        self.request(s,a,'进入原型审核')
        packet = deepcopy(s.review_packet)
        self.decide(s,a,'把审批规则改为两级审批。')
        return s,a,packet

    def test_A_original_audit01_attack_chain(self):
        s,a = self.prototype_stage()
        initial = deepcopy(a.runtime.require_q3_acceptance())
        self.prototype(s); self.request(s,a,'进入原型审核')
        self.assertEqual('REVISE',self.decide(s,a,'把按钮间距改为更宽。')['outcome'])
        self.assertEqual('HG-Q4',s.progression['next_formal_review'])
        self.prototype(s); self.request(s,a,'进入原型审核')
        packet = deepcopy(s.review_packet)
        self.decide(s,a,'把审批规则改为两级审批。')
        with self.assertRaisesRegex(ValueError,'UNRESOLVED_MATERIAL_REVISION'):
            s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason='Agent classifies this as expression only.')
        self.assertEqual('HG-Q3',a.runtime._lifecycle['required_gate'])
        self.assertEqual(initial,a.runtime._lifecycle['q3_acceptance'])
        with self.assertRaises(ValueError): self.prototype(s)
        with self.assertRaises(ValueError): a.runtime.open(packet)
        self.assertEqual(0,s.canonical_baseline_count)
        with self.assertRaises(ValueError): s.engineering_handoff(consumer_policy='Q4_ENABLED')

    def test_B_C_D_N_monotonic_until_canonical_q3_reaccept(self):
        s,a,packet = self.material()
        r = a.runtime
        original = deepcopy(r._lifecycle['prototype_revisions'])
        for _ in range(2):
            s.classify_prototype_revision(impact='PRODUCT_MEANING',reason='Conservative product revision assessment')
        for gate in ('HG-Q1','HG-Q2'):
            r._lifecycle['required_gate'] = gate
            s.classify_prototype_revision(impact='PRODUCT_MEANING',reason='Conservative product revision assessment')
            self.assertEqual(gate,r._lifecycle['required_gate'])
        r._lifecycle['required_gate'] = 'HG-Q3'
        history = deepcopy(r._lifecycle['prototype_revisions'])
        self.assertEqual(original,history[:len(original)])
        self.assertEqual(len(original)+1,len(history))
        for payload in ({'required_gate':None}, {'impact':'PROTOTYPE_EXPRESSION'},
                        {'material_revision_resolved':True}, {'q3_reaccepted':True},
                        {'prototype_consistent':True}, {'resolved':True}):
            with self.subTest(payload=payload):
                r._lifecycle.update(payload)  # Isolated malformed stored-state fixture.
                with self.assertRaisesRegex(ValueError,'UNRESOLVED_MATERIAL_REVISION'):
                    r.require_q3_acceptance()
                with self.assertRaises(ValueError):
                    s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason='stale assessment')
        for reason in ('expression-only','duplicate classification','replace prototype note'):
            with self.assertRaises(ValueError):
                s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason=reason)
        for payload in ({'required_gate':None},{'material_revision_resolved':True},{'q3_reaccepted':True}):
            with self.assertRaises(TypeError):
                s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason='caller override',**payload)
        self.assertEqual(history,r._lifecycle['prototype_revisions'])
        r._persist_formal_state()
        restored = FormalProductGateRuntime(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
        self.assertEqual(history,restored._lifecycle['prototype_revisions'])
        with self.assertRaisesRegex(ValueError,'UNRESOLVED_MATERIAL_REVISION'):
            restored.require_q3_acceptance()
        self.assertEqual(0,restored.canonical_baseline_count)

    def test_E_malformed_record_q4_open_independent_guard(self):
        s,a,packet = self.material()
        r = a.runtime
        r._lifecycle['required_gate'] = None
        r._lifecycle['prototype'] = deepcopy(packet['trace_anchors']['prototype_review'])
        r._lifecycle['revision_classification'] = {'impact':'PROTOTYPE_EXPRESSION','required_gate':None}
        with self.assertRaisesRegex(ValueError,'UNRESOLVED_MATERIAL_REVISION'): r.open(packet)
        original = deepcopy(r._lifecycle['prototype_revisions'])
        r._lifecycle['prototype_revisions'][0]['impact'] = 'PROTOTYPE_EXPRESSION'
        with self.assertRaisesRegex(ValueError,'MATERIAL_REVISION_RECORD_INVALID'): r.open(packet)
        r._lifecycle['prototype_revisions'] = []
        with self.assertRaisesRegex(ValueError,'MATERIAL_REVISION_HISTORY_MISSING_OR_REPLACED'): r.open(packet)
        r._lifecycle.pop('prototype_revisions')  # Older controlled V1 state reconstructs the obligation.
        with self.assertRaisesRegex(ValueError,'UNRESOLVED_MATERIAL_REVISION'): r.open(packet)
        self.assertEqual(original[0]['source'],r._lifecycle['prototype_revisions'][0]['source'])
        self.assertEqual(0,s.canonical_baseline_count)

    def test_F_G_valid_q4_accept_direct_sink_and_engineering(self):
        s,a = self.prototype_stage(); self.prototype(s); self.request(s,a,'进入原型审核')
        r = a.runtime
        fact = deepcopy(r.require_q3_acceptance())
        prototype = deepcopy(r._lifecycle['prototype'])
        reached = []
        def direct_sink(evidence,candidate):
            self.assertEqual('HG-Q4',evidence.gate_id)
            self.assertEqual('ACCEPT',evidence.outcome)
            reached.append(evidence.evidence_hash)
            r._record_prototype_revision('新增审批步骤',source='ISOLATED_STORED_RECORD_FIXTURE')
            r._lifecycle['required_gate'] = None
            return r._canonical_repository._persist_formal_q4_acceptance(
                candidate,r._packets['HG-Q4'],evidence,runtime=r,q3_fact=fact,prototype=prototype)
        with patch.object(r,'_apply_q4_acceptance',side_effect=direct_sink):
            with self.assertRaisesRegex(ValueError,'UNRESOLVED_MATERIAL_REVISION'): self.decide(s,a)
        self.assertEqual(1,len(reached))
        self.assertEqual(0,s.canonical_baseline_count)
        identity = "CANONICAL::%s::%08d" % (s.candidate['candidate_id'],s.candidate['candidate_version'])
        with self.assertRaisesRegex(ValueError,'CANONICAL_BASELINE_NOT_FOUND'):
            r._canonical_repository.require_engineering_baseline(identity,consumer_policy='Q4_ENABLED')
        with self.assertRaises(ValueError): s.engineering_handoff(consumer_policy='Q4_ENABLED')

    def test_H_L_M_q3_reaccept_new_definition_stale_then_refresh(self):
        s,a,packet = self.material()
        r = a.runtime
        old = deepcopy(r._lifecycle['q3_acceptance'])
        history = deepcopy(r._lifecycle['prototype_revisions'])
        self.request(s,a); self.assertEqual('HG-Q3',s.open_gate['gate_id'])
        self.decide(s,a)
        current = r.require_q3_acceptance()
        self.assertNotEqual(old['decision']['candidate_ref'],current['decision']['candidate_ref'])
        self.assertNotEqual(old['decision']['decision_hash'],current['decision']['decision_hash'])
        self.assertEqual(history,r._lifecycle['prototype_revisions'])
        self.assertEqual([x['revision_hash'] for x in history],current['decision']['reviewed_material_revision_hashes'])
        r._lifecycle['prototype'] = deepcopy(packet['trace_anchors']['prototype_review'])
        with self.assertRaisesRegex(ValueError,'PROTOTYPE_Q3_DEFINITION_STALE'): q4_packet(r)
        self.prototype(s); self.request(s,a,'进入原型审核')
        result = self.decide(s,a)
        self.assertEqual('CANONICALIZED',result['status'])
        self.assertFalse(result['hg_d1_executed']); self.assertFalse(result['build_authorized'])
        self.assertEqual(result['baseline'],s.engineering_handoff(consumer_policy='Q4_ENABLED'))

    def test_I_q3_revise_does_not_close(self):
        self.q3_nonaccept('把审批规则改为三级审批。','REVISE')

    def test_J_q3_reject_does_not_close(self):
        self.q3_nonaccept('REJECT','REJECT')

    def q3_nonaccept(self,text,outcome):
        s,a,packet = self.material()
        self.request(s,a)
        self.assertEqual(outcome,self.decide(s,a,text)['outcome'])
        a.runtime._lifecycle['required_gate'] = None
        with self.assertRaisesRegex(ValueError,'UNRESOLVED_MATERIAL_REVISION'): a.runtime.require_q3_acceptance()
        with self.assertRaises(ValueError): a.runtime.open(packet)
        self.assertEqual(0,s.canonical_baseline_count)

    def test_K_expression_and_material_boundaries(self):
        derive = FormalProductGateRuntime._revision_impact
        for raw in ('layout','button placement','spacing','visual hierarchy','component representation',
                    '调整布局','修改按钮位置','调整间距','调整视觉层级','修改组件表达'):
            with self.subTest(expression=raw): self.assertEqual('PROTOTYPE_EXPRESSION',derive(raw))
        for raw in ('新 Role Permission','new approval step','new Feature','new State','change Business Rule',
                    'change Product Scope','change Material Journey','新增业务对象','删除已确认 Capability',
                    '调整布局并新增审批步骤'):
            with self.subTest(material=raw): self.assertEqual('PRODUCT_MEANING',derive(raw))
        s,a = self.prototype_stage(); self.prototype(s); self.request(s,a,'进入原型审核')
        self.assertEqual('REVISE',self.decide(s,a,'把按钮间距改为更宽。')['outcome'])
        s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason='layout only')
        self.assertIsNone(a.runtime._lifecycle['required_gate'])
        a.runtime.require_no_unresolved_material_revision()
        self.prototype(s); self.request(s,a,'进入原型审核')
        self.assertEqual('CANONICALIZED',self.decide(s,a)['status'])
