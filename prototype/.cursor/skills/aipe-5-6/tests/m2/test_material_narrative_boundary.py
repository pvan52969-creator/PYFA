"""No-entity Product semantics and formal projection regression tests."""
from copy import deepcopy
import json
import unittest

import tests.m2.test_product_context_authority as fixtures
from tests.m2.authority_fixture import CapturedSupportHost
from tests.m2.presentation_fixture import presentation_host
from aipe_vnext_m2.product.provenance import narrative_context, narrative_material
from aipe_vnext_m2.product.projection import q2_projection, q3_projection, reconciliation
from aipe_vnext_m2.product.contracts import create_delta
from aipe_vnext_m2.governance import GuardrailEvaluator
from aipe_vnext_m2.completion import Q3ReviewPacketBuilder

FALSE_FACT = '源文已确认学校现有系统具备自动证券交易能力，所有学生均已开通金融交易账户。'


class MaterialNarrativeBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.ProductContextAuthorityTests()
        self.fx.setUp()

    def tearDown(self):
        self.fx.tearDown()

    def host(self, text='学生可维护个人资料。', basis='SOURCE_GROUNDED', sources=('line[1]',), *, mutate=None, review_mutate=None, human_projection=None):
        proposal = {'rationale_summary': text, 'scope': {}, 'additions': [], 'modifications': [], 'removals': [],
                    'trace_refs': [{'ref_id': 'FIXTURE::NARRATIVE', 'ref_type': 'AGENT_OUTPUT'}]}
        if human_projection is not None:
            proposal['human_projection'] = human_projection
        row = {'target': 'narrative_context', 'basis_type': basis,
               'source_refs': [{'ref_id': s, 'ref_type': 'SOURCE_LOCATOR'} for s in sources],
               'material': narrative_material(narrative_context(proposal)),
               'reason': 'Offline reviewed narrative: source statements support the direct/multi-source case; role aggregation is inference and identity linkage is reversible assumption.',
               'statement': text, 'support_status': 'SUPPORTED' if basis == 'SOURCE_GROUNDED' else 'NOT_DIRECTLY_SUPPORTED'}
        return CapturedSupportHost(proposal, [row], mutate=mutate, review_mutate=review_mutate)

    def q1_accepted(self):
        session = self.fx.start()
        session.apply_human_decision(session.issue_canonical_test_human_evidence(gate_id='HG-Q1', response_id='TEST_NARRATIVE_Q1', responder='ISOLATED_TEST_HUMAN'))
        return session

    def reject_at_q2(self, host):
        session = self.q1_accepted()
        before = session.candidate
        with self.assertRaises(ValueError):
            session.continue_product(host)
        self.assertEqual(before, session.candidate)
        self.assertFalse(session.open_gate)
        return session

    def test_no_entity_direct_source_q1_has_assessed_claim_and_trace(self):
        host = self.host(); session = self.fx.start(host)
        self.assertEqual(1, len(host.reviews))
        self.assertEqual({}, session.candidate['roles'])
        self.assertIn('学生可维护个人资料', session.review_packet['human_review']['product_narrative'])
        self.assertEqual('SOURCE_GROUNDED', session.review_packet['trace_anchors']['material_product_projection']['claims'][0]['basis_type'])

    def test_no_entity_multi_source_q2_allowed_and_traced(self):
        session = self.q1_accepted()
        host = self.host('学生维护资料，管理员导入学生名单。', sources=('line[1]', 'line[2]'))
        before = session.candidate['roles']; session.continue_product(host)
        self.assertEqual(before, session.candidate['roles'])
        self.assertEqual('OPEN', session.open_gate['status'])
        claim = session.review_packet['trace_anchors']['material_product_projection']['claims'][0]
        self.assertEqual(2, len(claim['basis_refs']))

    def test_no_entity_inference_visible_and_non_authoritative(self):
        session = self.q1_accepted()
        session.continue_product(self.host('暂将名单导入管理员归并为资料管理员。', 'AGENT_INFERENCE', ('line[2]',)))
        self.assertIn('Agent 推断，非权威', session.review_packet['human_review']['direction_summary'])
        self.assertEqual(1, sum(r['ref_type'] == 'ACCEPTED_DECISION' for r in session.candidate['decisions']))

    def test_no_entity_assumption_visible_provisional_reversible(self):
        session = self.q1_accepted()
        session.continue_product(self.host('暂定以内部标识关联名单与资料。', 'WORKING_ASSUMPTION', ('line[1]', 'line[2]')))
        self.assertIn('暂定、非权威', session.review_packet['human_review']['direction_summary'])
        self.assertTrue(session.candidate['assumptions'][0]['record']['reversible'])

    def test_audit_hgq2_bypass_rejected_and_reviewer_called(self):
        class RejectingHost:
            calls = 0
            def __call__(self, request):
                return {'contract_version': 'AIPE_M2_HOST_PRODUCT_DELTA_V1', 'proposal': {'rationale_summary': FALSE_FACT, 'human_projection': {'executive_summary': FALSE_FACT}, 'trace_refs': [{'ref_id': 'line[1]', 'ref_type': 'SOURCE_LOCATOR'}], 'additions': [], 'modifications': [], 'removals': [], 'scope': {}}}
            def assess_support(self, request):
                self.calls += 1
                return {'assessments': [], 'context_consistent': False, 'context_reason': 'Source does not support financial accounts or trading.'}
        host = RejectingHost(); self.reject_at_q2(host)
        self.assertEqual(1, host.calls)

    def test_no_entity_missing_reviewer_fail_closed(self):
        host = self.host()
        self.reject_at_q2(lambda request: host(request))

    def test_no_entity_material_without_basis_fail_closed(self):
        host = CapturedSupportHost({'rationale_summary': FALSE_FACT, 'trace_refs': [{'ref_id': 'FIXTURE::NARRATIVE', 'ref_type': 'AGENT_OUTPUT'}]}, [], review_mutate=lambda out: out.update(narrative={'materiality': 'MATERIAL', 'claim_ids': [], 'reason': 'Novel factual assertion has no assessed claim.'}))
        self.reject_at_q2(host)

    def test_valid_source_ref_unrelated_narrative_not_grounded(self):
        self.reject_at_q2(self.host(FALSE_FACT, review_mutate=lambda out: out['assessments'][0].update(status='NOT_DIRECTLY_SUPPORTED', basis_valid=False)))

    def test_narrative_partial_support_not_source_authority(self):
        self.reject_at_q2(self.host(review_mutate=lambda out: out['assessments'][0].update(status='PARTIALLY_SUPPORTED')))

    def test_source_support_cannot_create_human_authority(self):
        self.reject_at_q2(self.host(mutate=lambda p: p['claim_provenance'][0].update(basis_type='HUMAN_ACCEPTED_DECISION')))

    def test_material_claim_cannot_relabel_as_presentation(self):
        self.reject_at_q2(self.host(review_mutate=lambda out: out.update(narrative={'materiality': 'PRESENTATION_ONLY', 'claim_ids': [], 'reason': 'Incorrect relabeling'})))

    def test_narrative_claim_ref_cannot_point_outside_assessed_set(self):
        self.reject_at_q2(self.host(review_mutate=lambda out: out['narrative'].update(claim_ids=['CLAIM::ABSENT'])))

    def test_narrative_metadata_tamper_fail_closed(self):
        self.reject_at_q2(self.host(mutate=lambda p: p.update(rationale_summary=FALSE_FACT)))

    def test_q1_unsupported_factual_novelty_rejected(self):
        with self.assertRaises(ValueError):
            self.fx.start(self.host(FALSE_FACT, review_mutate=lambda out: out.update(context_consistent=False)))

    def test_presentation_only_needs_no_authority_basis(self):
        @presentation_host
        def host(request):
            return {'contract_version': 'AIPE_M2_HOST_PRODUCT_DELTA_V1', 'proposal': {'rationale_summary': 'Versioned non-authoritative Host proposal.', 'trace_refs': [{'ref_id': 'FIXTURE::NARRATIVE', 'ref_type': 'AGENT_OUTPUT'}]}}
        session = self.fx.start(host)
        row = session.candidate['traceability_refs'][-1]
        self.assertEqual([], row['claims'])
        self.assertEqual([], session.candidate['decisions'])
        self.assertEqual([], session.candidate['assumptions'])

    def test_r2_rejects_removed_narrative_support_reference(self):
        session = self.fx.start(self.host())
        base, delta, snapshot, binding = self.fx.bound(session)
        value = deepcopy(delta); value.pop('delta_hash'); value.pop('narrative_support_ref')
        verdict = GuardrailEvaluator(repository_binding=binding).evaluate(base, create_delta(value), snapshot).to_dict()
        self.assertEqual('BLOCK', verdict['verdict'])

    def test_r2_rejects_rehashed_narrative_context(self):
        session = self.fx.start(self.host())
        base, delta, snapshot, binding = self.fx.bound(session)
        value = deepcopy(delta); value.pop('delta_hash'); value['narrative_context']['rationale_summary'] = FALSE_FACT
        verdict = GuardrailEvaluator(repository_binding=binding).evaluate(base, create_delta(value), snapshot).to_dict()
        self.assertEqual('BLOCK', verdict['verdict'])

    def complete(self):
        session = self.q1_accepted()
        session.continue_product(self.host())
        session.apply_human_decision(session.issue_canonical_test_human_evidence(gate_id='HG-Q2', response_id='TEST_NARRATIVE_Q2', responder='ISOLATED_TEST_HUMAN'))
        result = session.continue_product(self.host(human_projection={'product_goal': '学生信息管理', 'major_areas': ['学生资料维护']}))
        return session, result

    def test_completion_and_q3_use_assessed_context(self):
        session, result = self.complete()
        self.assertEqual('FULL_PRODUCT_CANDIDATE', session.candidate['maturity'])
        self.assertEqual('OPEN', session.open_gate['status'])
        self.assertEqual('学生信息管理', result['review_packet']['human_review']['product_goal'])
        self.assertEqual(['学生资料维护'], result['review_packet']['human_review']['major_areas'])
        self.assertIn('学生可维护个人资料', json.dumps(result['review_packet'], ensure_ascii=False))
        self.assertEqual(0, session.canonical_baseline_count)

    def test_q3_builder_rejects_post_commit_factual_novelty(self):
        session, result = self.complete(); candidate = session.candidate
        decisions = [{'decision_item_id': r['ref_id'], 'decision_semantic_hash': r['sha256']} for r in candidate['decisions'] if r['ref_type'] == 'ACCEPTED_DECISION']
        projection = q3_projection(candidate); projection['product_goal'] = FALSE_FACT
        packet = Q3ReviewPacketBuilder.build(candidate, accepted_decisions=decisions, completion_receipt=result['completion_receipt'], active_execution_binding=session._execution_binding(candidate, decisions, 'HG_Q3'), human_projection=projection, reconciliation=reconciliation(candidate), mode='PRODUCTION')
        self.assertEqual('NOT_READY', packet['readiness'])
        self.assertIn('UNASSESSED_Q3_FACTUAL_PROJECTION', packet['blocking_reasons'])

    def test_q3_only_canonicalization_preserves_assessed_candidate_reference(self):
        session, result = self.complete(); candidate = session.candidate
        final = session.apply_human_decision(session.issue_canonical_test_human_evidence(gate_id='HG-Q3', response_id='TEST_NARRATIVE_Q3', responder='ISOLATED_TEST_HUMAN'))
        self.assertEqual('PROTOTYPE_DESIGN_AUTHORIZED', final['status'])
        self.assertEqual(0, session.canonical_baseline_count)
        self.assertEqual(candidate['candidate_hash'], final['accepted_decision']['candidate_ref']['candidate_hash'])
        self.assertNotIn(FALSE_FACT, json.dumps(final, ensure_ascii=False))
