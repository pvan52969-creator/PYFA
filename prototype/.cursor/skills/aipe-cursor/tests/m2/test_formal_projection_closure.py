"""End-to-end final sink tests, including caller-recomputed digests."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from tests.m2 import test_material_narrative_boundary as narrative_fixture
from aipe_vnext_m2.gates.contracts import bind_packet, validate_packet_integrity
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime, FormalGateRejected
from aipe_vnext_m2.product.contracts import content_hash
from aipe_vnext_m2.product.formal_projection import bind_formal_projection, render_formal_packet

FALSE_FACT = narrative_fixture.FALSE_FACT


def caller_rehash(packet):
    """The attacker knows every digest algorithm; no stale-hash rejection credit."""
    value = deepcopy(packet)
    closure = value.get('product_projection')
    if closure:
        closure.pop('closure_hash', None); closure.pop('projection_id', None)
        closure['material_model_hash'] = content_hash({k: v for k, v in value['human_review'].items() if k not in {'title', 'decision_question'}})
        closure['projection_id'] = 'ASSESSED_PROJECTION::' + content_hash(closure)
        closure['closure_hash'] = content_hash(closure)
    value = bind_packet(value)
    assert validate_packet_integrity(value)
    if closure:
        assert closure['closure_hash'] == content_hash({k:v for k,v in closure.items() if k != 'closure_hash'})
    return value


class FormalProjectionClosureTests(unittest.TestCase):
    def setUp(self):
        self.fx = narrative_fixture.MaterialNarrativeBoundaryTests(); self.fx.setUp()

    def tearDown(self):
        self.fx.tearDown()

    def session(self, gate='HG-Q1', basis='SOURCE_GROUNDED'):
        if gate == 'HG-Q1':return self.fx.fx.start(self.fx.host(basis=basis))
        if gate == 'HG-Q2':
            s = self.fx.q1_accepted(); s.continue_product(self.fx.host(basis=basis)); return s
        return self.fx.complete()[0]

    def rejected(self, s, mutate):
        before = s.candidate; original = deepcopy(s._formal_runtime._packets)
        packet = deepcopy(s.review_packet); mutate(packet); packet = caller_rehash(packet)
        with self.assertRaises(FormalGateRejected):s._formal_runtime.open(packet)
        self.assertEqual(before, s.candidate)
        self.assertEqual(original, s._formal_runtime._packets)
        self.assertEqual(0, s.canonical_baseline_count)

    def test_q1_rehashed_fact_cannot_open(self):
        self.rejected(self.session(), lambda p:p['human_review'].update(product_narrative=FALSE_FACT))

    def test_q2_rehashed_fact_cannot_open(self):
        self.rejected(self.session('HG-Q2'), lambda p:p['human_review'].update(direction_summary=FALSE_FACT))

    def test_q3_rehashed_fact_cannot_open(self):
        self.rejected(self.session('HG-Q3'), lambda p:p['human_review'].update(product_goal=FALSE_FACT))

    def test_first_open_rejects_rehashed_card_fact(self):
        original = FormalProductGateRuntime.open
        def adapter(runtime, packet):
            value = deepcopy(packet);value['human_review']['decision_question'] = FALSE_FACT
            try:
                return original(runtime, caller_rehash(value))
            finally:
                self.assertIsNone(runtime.dispatcher.human_gates.load(packet['gate_id']))
        with patch.object(FormalProductGateRuntime, 'open', adapter):
            with self.assertRaises(FormalGateRejected):self.session()

    def test_nonexistent_claim_ref_rejected(self):
        self.rejected(self.session(), lambda p:p['product_projection']['material_claim_refs'][0].update(claim_id='ABSENT'))

    def test_other_candidate_claim_ref_rejected(self):
        self.rejected(self.session(), lambda p:p['product_projection']['material_claim_refs'][0].update(candidate_id='OTHER_CANDIDATE'))

    def test_other_version_claim_ref_rejected(self):
        self.rejected(self.session(), lambda p:p['product_projection']['material_claim_refs'][0].update(candidate_version=1))

    def test_unassessed_claim_ref_rejected(self):
        def mutate(p):
            ref=deepcopy(p['product_projection']['material_claim_refs'][0]);ref['claim_id']='UNASSESSED';ref['support_assessment_ref']={'ref_id':'SUPPORT::'+'0'*64,'sha256':'0'*64}
            p['product_projection']['material_claim_refs'].append(ref)
        self.rejected(self.session(), mutate)

    def test_inference_cannot_be_source_grounded(self):
        self.rejected(self.session(basis='AGENT_INFERENCE'), lambda p:p['product_projection']['material_claim_refs'][0].update(basis_type='SOURCE_GROUNDED'))

    def test_assumption_cannot_be_human_authority(self):
        self.rejected(self.session(basis='WORKING_ASSUMPTION'), lambda p:p['product_projection']['material_claim_refs'][0].update(basis_type='HUMAN_ACCEPTED_DECISION'))

    def test_inference_qualification_cannot_be_removed(self):
        self.rejected(self.session(basis='AGENT_INFERENCE'), lambda p:p['human_review'].update(product_narrative='学生可维护个人资料。'))

    def test_assumption_qualification_cannot_be_removed(self):
        self.rejected(self.session(basis='WORKING_ASSUMPTION'), lambda p:p['human_review'].update(working_assumptions=[]))

    def test_stale_candidate_projection_rejected(self):
        s=self.session();old=deepcopy(s.review_packet)
        s.apply_human_decision(s.issue_canonical_test_human_evidence(gate_id='HG-Q1',response_id='TEST_STALE',responder='TEST_HUMAN'))
        old['candidate_ref']={k:s.candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
        with self.assertRaises(FormalGateRejected):s._formal_runtime.open(caller_rehash(old))

    def test_q1_projection_cannot_be_used_for_q2(self):
        self.rejected(self.session(), lambda p:p.update(gate_id='HG-Q2'))

    def test_q1_projection_cannot_be_used_for_q3(self):
        self.rejected(self.session(), lambda p:p.update(gate_id='HG-Q3'))

    def test_q2_projection_cannot_be_used_for_q3(self):
        self.rejected(self.session('HG-Q2'), lambda p:p.update(gate_id='HG-Q3'))

    def test_attacker_created_self_hashed_source_cannot_authorize_fact(self):
        s=self.session();fake=deepcopy(s.candidate);fake.pop('candidate_hash')
        fake['traceability_refs'][-1]['context']['rationale_summary']=FALSE_FACT
        fake['candidate_hash']=content_hash(fake)
        packet=bind_formal_projection(s.review_packet,fake)
        packet['candidate_ref']=s.review_packet['candidate_ref']
        with self.assertRaises(FormalGateRejected):s._formal_runtime.open(caller_rehash(packet))

    def test_deleted_support_record_cannot_open(self):
        s=self.session();next((s._repository.root/'.support').glob('*.json')).unlink()
        with self.assertRaises(FormalGateRejected):s._formal_runtime.open(s.review_packet)

    def test_trace_authority_basis_tamper_rejected(self):
        self.rejected(self.session(),lambda p:p['trace_anchors']['material_product_projection']['claims'][0].update(basis_type='HUMAN_ACCEPTED_DECISION'))

    def test_unknown_factual_packet_field_rejected(self):
        self.rejected(self.session(),lambda p:p.update(extra_product_fact=FALSE_FACT))

    def test_free_form_heading_rejected(self):
        self.rejected(self.session(),lambda p:p['human_review'].update(title=FALSE_FACT))

    def presentation(self, gate):
        original=FormalProductGateRuntime.open; observed={}
        def adapter(runtime, packet):
            if packet['gate_id'] != gate:return original(runtime,packet)
            candidate=runtime.repository.read(runtime.candidate_id)
            rendered=render_formal_packet(packet,candidate,style='compact',section_order=list(reversed(packet['presentation']['section_order'])))
            opened=original(runtime,rendered)
            observed.update(base=packet,rendered=rendered,opened=opened)
            return opened
        with patch.object(FormalProductGateRuntime,'open',adapter):s=self.session(gate)
        base,rendered=observed['base'],observed['rendered']
        self.assertNotEqual(base['human_review'],rendered['human_review'])
        self.assertEqual(base['product_projection'],rendered['product_projection'])
        self.assertEqual('OPEN',observed['opened']['status'])
        self.assertEqual(rendered['human_review']['title'],observed['opened']['card']['title'])
        self.assertEqual(rendered['human_review']['decision_question'],observed['opened']['card']['summary'])
        self.assertEqual(rendered,s._formal_runtime._packets[gate])

    def test_q1_compact_rendering_allowed(self):self.presentation('HG-Q1')
    def test_q2_compact_rendering_allowed(self):self.presentation('HG-Q2')
    def test_q3_compact_rendering_allowed(self):self.presentation('HG-Q3')

    def test_q3_injected_fact_cannot_reach_canonicalization(self):
        s=self.session('HG-Q3');packet=deepcopy(s.review_packet);packet['human_review']['product_goal']=FALSE_FACT
        with self.assertRaises(FormalGateRejected):s._formal_runtime.open(caller_rehash(packet))
        self.assertEqual(0,s.canonical_baseline_count)
        self.assertNotIn(FALSE_FACT,json.dumps(s._formal_runtime._packets['HG-Q3'],ensure_ascii=False))

    def test_post_open_internal_packet_tamper_rejected_before_human_commit(self):
        s=self.session('HG-Q3');runtime=s._formal_runtime
        packet=deepcopy(runtime._packets['HG-Q3']);packet['human_review']['product_goal']=FALSE_FACT
        runtime._packets['HG-Q3']=caller_rehash(packet)
        with self.assertRaises(FormalGateRejected):s.issue_canonical_test_human_evidence(gate_id='HG-Q3',response_id='TEST_TAMPER',responder='TEST_HUMAN')
        self.assertEqual(0,s.canonical_baseline_count)

    def test_post_human_evidence_packet_tamper_cannot_canonicalize(self):
        s=self.session('HG-Q3');evidence=s.issue_canonical_test_human_evidence(gate_id='HG-Q3',response_id='TEST_AFTER',responder='TEST_HUMAN')
        packet=deepcopy(s._formal_runtime._packets['HG-Q3']);packet['human_review']['product_goal']=FALSE_FACT
        s._formal_runtime._packets['HG-Q3']=caller_rehash(packet)
        with self.assertRaises(FormalGateRejected):s.apply_human_decision(evidence)
        self.assertEqual(0,s.canonical_baseline_count)

    def test_valid_compact_q3_can_canonicalize_with_test_human(self):
        s=self.session('HG-Q3');p=render_formal_packet(s.review_packet,s.candidate,style='compact')
        s._formal_runtime.open(p)
        e=s.issue_canonical_test_human_evidence(gate_id='HG-Q3',response_id='TEST_VALID',responder='TEST_HUMAN')
        final=s.apply_human_decision(e)
        self.assertEqual('PROTOTYPE_DESIGN_AUTHORIZED',final['status'])
        self.assertEqual(s.candidate['candidate_hash'],final['accepted_decision']['candidate_ref']['candidate_hash'])
        self.assertEqual(p['packet_hash'],final['accepted_decision']['packet_hash'])
