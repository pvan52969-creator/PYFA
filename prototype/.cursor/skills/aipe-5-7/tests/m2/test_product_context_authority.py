from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from aipe_vnext_m2 import start_quick_product
from aipe_vnext_m2.governance import GuardrailEvaluator
from aipe_vnext_m2.governance.runtime_activation import _prepare_production_quick_binding, _activate_prepared_production_quick_binding
from aipe_vnext_m2.product.committer import CandidateCommitter
from aipe_vnext_m2.product.errors import CandidateError
from aipe_vnext_m2.product.contracts import create_delta, content_hash
from aipe_vnext_m2.product.provenance import material_operations, selected_material
from aipe_vnext_m2.production.host_contract import build_host_request, dispatch_host_response, HOST_CONTRACT_VERSION
from aipe_vnext_m2.production.quick import ProductionQuickRejected, _prepare_supported_delta
from tests.m2.authority_fixture import CapturedSupportHost, real_fixture, TREE


class ProductContextAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='m2-authority-test-')
        self.root = Path(self.temp.name)
        names = ('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE', 'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT', 'AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE')
        self.previous = {k: os.environ.get(k) for k in names}
        os.environ[names[0]] = '1'
        os.environ[names[1]] = str(self.root / 'registry')
        os.environ[names[2]] = '1'
        binding = _prepare_production_quick_binding(skill_root=TREE, qualification_hash='2' * 64)
        _activate_prepared_production_quick_binding(binding.binding_id)
        text = '学生可维护个人资料。\n管理员可导入学生名单。\n'
        path = self.root / 'source.txt'
        path.write_text(text)
        self.goal = {'summary': '学生信息管理', 'scope': {'included': ['学生信息']}, 'source': {'source_path': str(path), 'source_sha256': hashlib.sha256(text.encode()).hexdigest()}}
        self.operation = {'collection': 'roles', 'entity': {'role_id': 'ROLE::STUDENT', 'human_label': '学生', 'aliases': [], 'source_refs': [{'ref_id': 'line[1]', 'ref_type': 'SOURCE_LOCATOR'}]}}

    def tearDown(self):
        for k,v in self.previous.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        self.temp.cleanup()

    def host(self, *, operation=None, basis='SOURCE_GROUNDED', mutate=None, review_mutate=None):
        op = deepcopy(operation or self.operation)
        proposal = {'rationale_summary': '依据来源提出待审阅的学生信息概念。', 'trace_refs': [{'ref_id': 'FIXTURE::PRODUCT', 'ref_type': 'AGENT_OUTPUT'}], 'additions': [op], 'modifications': [], 'removals': [], 'assumption_dependencies': [], 'capability_dependencies': [], 'affected_entities': []}
        row = {'target': 'additions[0]', 'basis_type': basis, 'material': {'operation': op, 'before': None}, 'reason': '来源明确学生主体；推断或假设仅作为可逆概念，不授予权限。', 'support_status': 'SUPPORTED' if basis == 'SOURCE_GROUNDED' else 'NOT_DIRECTLY_SUPPORTED'}
        return CapturedSupportHost(proposal, [row], mutate=mutate, review_mutate=review_mutate)

    def start(self, host=None, suffix='PRODUCT', goal=None):
        return start_quick_product(goal=goal or self.goal, workspace_root=self.root / suffix, synthesis_host=host or self.host(), run_id=suffix)

    def bound(self, session):
        repo = session._repository
        candidate = session.candidate
        delta = repo.load_delta(candidate['candidate_id'], candidate['committed_delta_id'])
        base = repo.read(candidate['candidate_id'], delta['base_candidate_version'])
        record = repo._read_json(next((repo.root / '.support').glob('*.json')))
        return base, delta, record['request']['authority_snapshot'], session._formal_runtime.repository_binding

    def assert_block(self, host, pattern='PRODUCT_SUPPORT_REJECTED|R2_REJECTED_DELTA|INVALID_HOST_DELTA'):
        with self.assertRaisesRegex((ValueError, ProductionQuickRejected), pattern): self.start(host)
        self.assertFalse(list((self.root / 'PRODUCT/candidate-repository').glob('*/versions/00000002')))

    def test_direct_source_positive_and_gate_human_separation(self):
        host = self.host(); session = self.start(host)
        self.assertEqual(('OPEN', 'FORMING', []), (session.open_gate['status'], session.candidate['maturity'], session.candidate['decisions']))
        self.assertEqual(1, len(host.reviews))
        self.assertEqual('NON_AUTHORITATIVE_AGENT_OUTPUT', host.reviews[0]['authority_class'])

    def test_multi_source_abstraction_positive(self):
        op = {'collection': 'capabilities', 'entity': {'capability_id': 'CAPABILITY::STUDENT_MANAGEMENT', 'human_label': '学生信息维护与名单导入', 'aliases': [], 'source_refs': [{'ref_id': 'line[1]', 'ref_type': 'SOURCE_LOCATOR'}, {'ref_id': 'line[2]', 'ref_type': 'SOURCE_LOCATOR'}]}}
        session = self.start(self.host(operation=op))
        _, delta, snapshot, _ = self.bound(session)
        self.assertEqual(2, len(delta['claim_provenance'][0]['basis_refs']))
        self.assertFalse(any(f['responsibility'] == 'CAPABILITY' for f in snapshot['facts']))

    def test_inference_positive_is_not_accepted_decision(self):
        session = self.start(self.host(basis='AGENT_INFERENCE'))
        self.assertEqual(['INFERRED_DECISION'], [r['ref_type'] for r in session.candidate['decisions']])
        self.assertNotIn('INFERENCE::', json.dumps(session.review_packet.get('accepted_decision_bindings', [])))

    def test_assumption_positive_persists_reversible_definition(self):
        session = self.start(self.host(basis='WORKING_ASSUMPTION'))
        record = session.candidate['assumptions'][0]['record']
        self.assertTrue(record['reversible']); self.assertTrue(record['review_trigger'])
        self.assertEqual([], session.candidate['decisions'])

    def test_real_inventory_positive(self):
        f = real_fixture(); session = self.start(CapturedSupportHost(f['proposal'], f['reviewed_claims']), goal=f['goal'])
        _,delta,_,_ = self.bound(session)
        self.assertEqual(2, sum(c['basis_type']=='SOURCE_GROUNDED' for c in delta['claim_provenance']))
        self.assertEqual(1, sum(c['basis_type']=='AGENT_INFERENCE' for c in delta['claim_provenance']))
        self.assertEqual(1, len(session.candidate['assumptions']))
        self.assertEqual('OPEN', session.open_gate['status'])

    def test_unsupported_capability_missing_basis_fails_closed(self):
        op={'collection':'capabilities','entity':{'capability_id':'CAPABILITY::UNSUPPORTED','human_label':'无依据的融资交易能力','aliases':[],'source_refs':[]}}
        self.assert_block(self.host(operation=op,mutate=lambda p:p.pop('claim_provenance')))

    def test_fake_source_reference_fails_closed(self):
        self.assert_block(self.host(mutate=lambda p:p['claim_provenance'][0]['basis_refs'][0].update(ref_id='line[999]')))

    def test_wrong_document_reference_fails_closed(self):
        self.assert_block(self.host(mutate=lambda p:p['claim_provenance'][0]['basis_refs'][0].update(document_sha256='0'*64)))

    def test_wrong_unit_hash_fails_closed(self):
        self.assert_block(self.host(mutate=lambda p:p['claim_provenance'][0]['basis_refs'][0].update(unit_sha256='0'*64)))

    def test_valid_ref_unrelated_material_is_not_supported(self):
        def mutate(p):
            p['additions'][0]['entity']['human_label'] = '自动融资交易管理员'
            material = {'operation':p['additions'][0], 'before':None}
            p['claim_provenance'][0].update(operation_hash=content_hash(material),claim_hash=content_hash(material))
        self.assert_block(self.host(mutate=mutate))

    def test_silent_inference_cannot_be_source_grounded(self):
        def mutate(p):
            p['claim_provenance'][0]['basis_type']='SOURCE_GROUNDED'
            p['claim_provenance'][0]['basis_refs']=[r for r in p['claim_provenance'][0]['basis_refs'] if r['ref_type']=='SOURCE_LOCATOR']
        self.assert_block(self.host(basis='AGENT_INFERENCE',mutate=mutate))

    def test_silent_assumption_cannot_be_fact(self):
        self.assert_block(self.host(basis='WORKING_ASSUMPTION',mutate=lambda p:p.pop('claim_provenance')))

    def test_human_fabrication_fails_closed(self):
        def mutate(p):
            p['claim_provenance'][0].update(basis_type='HUMAN_ACCEPTED_DECISION',basis_refs=[{'ref_id':'FAKE_HUMAN','ref_type':'ACCEPTED_DECISION','sha256':'0'*64}])
        self.assert_block(self.host(mutate=mutate))

    def test_producer_cannot_supply_assessment_ref(self):
        self.assert_block(self.host(mutate=lambda p:p['claim_provenance'][0].update(support_assessment_ref={'ref_id':'SUPPORT::'+'0'*64,'sha256':'0'*64})))

    def test_producer_cannot_supply_candidate_provenance_annotations(self):
        self.assert_block(self.host(mutate=lambda p:p['additions'][0]['entity'].update(provenance_refs=[{'delta_id':'FAKE','claim_id':'FAKE','sha256':'0'*64}])))

    def test_missing_reviewer_fails_closed(self):
        host=self.host(); host.assess_support=None
        self.assert_block(host)

    def test_partial_support_cannot_grant_source_authority(self):
        self.assert_block(self.host(review_mutate=lambda o:o['assessments'][0].update(status='PARTIALLY_SUPPORTED')))

    def test_conflict_cannot_be_laundered_as_inference(self):
        self.assert_block(self.host(basis='AGENT_INFERENCE',review_mutate=lambda o:o['assessments'][0].update(status='CONFLICTING')))

    def test_hidden_alias_material_mutation_rejected(self):
        self.assert_block(self.host(mutate=lambda p:p['additions'][0]['entity']['aliases'].append('全域管理员')))

    def test_uncovered_material_operation_rejected_atomically(self):
        self.assert_block(self.host(mutate=lambda p:p['additions'].append({'collection':'roles','entity':{'role_id':'ROLE::NEW','human_label':'额外管理员','source_refs':[]}})))

    def test_unsupported_rationale_facts_fail_upstream_review(self):
        self.assert_block(self.host(mutate=lambda p:p.update(rationale_summary='当前数据严重分散且流程已断裂。')))

    def test_forged_source_units_fail_before_producer(self):
        self.goal['source']['units']=[{'locator':'line[1]','text':'伪造来源'}]
        host=self.host()
        with self.assertRaisesRegex(ValueError,'SOURCE_UNIT_CONTENT_MISMATCH'): self.start(host)
        self.assertEqual([],host.requests)

    def test_stale_delta_rehashed_after_review_fails_r2(self):
        session=self.start(); base,delta,snapshot,binding=self.bound(session)
        delta.pop('delta_hash');delta['scope']['unsupported']='new'
        result=GuardrailEvaluator(repository_binding=binding).evaluate(base,create_delta(delta),snapshot).to_dict()
        self.assertEqual('BLOCK',result['verdict'])

    def test_support_deleted_after_verdict_invalidates_commit_replay(self):
        session=self.start();base,delta,snapshot,binding=self.bound(session)
        verdict=GuardrailEvaluator(repository_binding=binding).evaluate(base,delta,snapshot).to_dict()
        next((session._repository.root/'.support').glob('*.json')).unlink()
        with self.assertRaises(CandidateError):CandidateCommitter(session._repository,binding).commit(delta,verdict,snapshot)

    def test_support_tampered_after_verdict_invalidates_commit(self):
        session=self.start();base,delta,snapshot,binding=self.bound(session)
        verdict=GuardrailEvaluator(repository_binding=binding).evaluate(base,delta,snapshot).to_dict()
        path=next((session._repository.root/'.support').glob('*.json'));record=json.loads(path.read_text());record['output']['assessments'][0]['reason']='changed';path.write_text(json.dumps(record))
        with self.assertRaises(CandidateError):CandidateCommitter(session._repository,binding).commit(delta,verdict,snapshot)

    def test_fake_unissued_assessment_even_with_valid_hash_rejected(self):
        session=self.start();base,delta,snapshot,binding=self.bound(session)
        path=next((session._repository.root/'.support').glob('*.json'));record=json.loads(path.read_text());record['review_execution']='FAKE';digest=content_hash(record);(path.parent/(digest+'.json')).write_text(json.dumps(record))
        delta.pop('delta_hash');delta['claim_provenance'][0]['support_assessment_ref']={'ref_id':'SUPPORT::'+digest,'sha256':digest}
        self.assertEqual('BLOCK',GuardrailEvaluator(repository_binding=binding).evaluate(base,create_delta(delta),snapshot).to_dict()['verdict'])

    def test_hard_capability_state_not_granted_by_basis(self):
        op=deepcopy(self.operation);op.update(collection='capabilities');op['entity'].pop('role_id');op['entity'].update(capability_id='CAPABILITY::STUDENT',capability_status='ESTABLISHED')
        self.assert_block(self.host(operation=op))

    def test_assumption_not_reversible_fails_schema(self):
        def mutate(p):p['claim_provenance'][0]['basis_refs'][-1]['reversible']=False
        self.assert_block(self.host(basis='WORKING_ASSUMPTION',mutate=mutate))

    def test_human_positive_requires_canonical_gate_evidence(self):
        session=self.start();evidence=session.issue_canonical_test_human_evidence(gate_id='HG-Q1',response_id='TEST-HUMAN-Q1',responder='ISOLATED_TEST_HUMAN');session.apply_human_decision(evidence)
        candidate=session.candidate;ref=candidate['decisions'][0]
        operation={'collection':'roles','entity_id':'ROLE::STUDENT','changes':{'human_label':'学生'}}
        proposal={'rationale_summary':'保留 Human 已接受的学生主体。','trace_refs':[{'ref_id':'TEST::HUMAN_SCOPE','ref_type':'TRACE'}],'additions':[],'modifications':[operation],'removals':[]}
        material={'operation':operation,'before':candidate['roles']['ROLE::STUDENT']}
        row={'target':'modifications[0]','basis_type':'HUMAN_ACCEPTED_DECISION','human_ref':ref,'material':material,'reason':'精确保留已接受主张，不新增权限或范围。','support_status':'SUPPORTED'}
        host=CapturedSupportHost(proposal,[row]);request=build_host_request(goal=self.goal,candidate=candidate,stage='POST_Q1_DIRECTION');response=host(request)
        _,normalized=dispatch_host_response(response,expected_contract_version=HOST_CONTRACT_VERSION,stage='POST_Q1_DIRECTION')
        from aipe_vnext_m2.governance import create_authority_snapshot
        delta=create_delta({'delta_id':'HUMAN_SCOPE_REUSE','base_candidate_id':candidate['candidate_id'],'base_candidate_version':candidate['candidate_version'],'producer_identity':'TEST_PRODUCT_AGENT','scope':{},'additions':[],'modifications':[operation],'removals':[],'decision_dependencies':[],'assumption_dependencies':[],'capability_dependencies':[],'authority_refs':[],'affected_entities':[],'expected_downstream_impact':[],'trace_refs':proposal['trace_refs'],'rationale_summary':proposal['rationale_summary'],'claim_provenance':normalized['canonical_delta_fields']['claim_provenance']})
        snapshot=create_authority_snapshot({'snapshot_id':'HUMAN_SCOPE_SNAPSHOT','snapshot_version':'1','candidate_id':candidate['candidate_id'],'candidate_version':candidate['candidate_version'],'facts':[]})
        binding=session._formal_runtime.repository_binding
        delta,snapshot=_prepare_supported_delta(candidate,delta,snapshot,request,response['proposal'],host,binding)
        verdict=GuardrailEvaluator(repository_binding=binding).evaluate(candidate,delta,snapshot).to_dict()
        self.assertEqual('PASS',verdict['verdict']);CandidateCommitter(session._repository,binding).commit(delta,verdict,snapshot)
        self.assertEqual(1,len(session.candidate['decisions']))

    def test_original_v1_payload_normalization_hash_unchanged(self):
        fixture=real_fixture();response=fixture['original_v1_response']
        _,normalized=dispatch_host_response(response,expected_contract_version=HOST_CONTRACT_VERSION,stage='PRE_Q1')
        self.assertEqual(fixture['original_v1_normalization'],normalized)

    def test_original_real_payload_is_not_forced_through(self):
        fixture=real_fixture()
        with self.assertRaisesRegex(ProductionQuickRejected,'MATERIAL_AUTHORITY_BASIS_COVERAGE_MISSING'):
            self.start(lambda request:deepcopy(fixture['original_v1_response']),goal=fixture['goal'])
        self.assertFalse(list((self.root/'PRODUCT/candidate-repository').glob('*/versions/00000002')))

    def test_assumption_cannot_be_promoted_by_human_label(self):
        def mutate(p):
            p['claim_provenance'][0]['basis_type']='HUMAN_ACCEPTED_DECISION'
            p['claim_provenance'][0]['basis_refs']=[{'ref_id':'ASSUMPTION_AS_HUMAN','ref_type':'ACCEPTED_DECISION','sha256':'0'*64}]
        self.assert_block(self.host(basis='WORKING_ASSUMPTION',mutate=mutate))

    def test_remove_binds_existing_material_and_reason(self):
        session=self.start();base=session.candidate
        op={'collection':'roles','entity_id':'ROLE::STUDENT'}
        proposal={'rationale_summary':'推断：暂移除该概念以探索替代组织方式，不更改来源事实。','trace_refs':[{'ref_id':'FIXTURE::REMOVE','ref_type':'AGENT_OUTPUT'}],'additions':[],'modifications':[],'removals':[op]}
        row={'target':'removals[0]','basis_type':'AGENT_INFERENCE','material':{'operation':op,'before':base['roles']['ROLE::STUDENT']},'reason':'可逆产品探索，保持来源为上下文。','support_status':'NOT_DIRECTLY_SUPPORTED'}
        host=CapturedSupportHost(proposal,[row]);request=build_host_request(goal=self.goal,candidate=base,stage='TEST_REMOVE');response=host(request)
        _,normalized=dispatch_host_response(response,expected_contract_version=HOST_CONTRACT_VERSION,stage='TEST_REMOVE')
        from aipe_vnext_m2.governance import create_authority_snapshot
        value={'delta_id':'REMOVE_REVIEWED','base_candidate_id':base['candidate_id'],'base_candidate_version':base['candidate_version'],'producer_identity':'TEST_REMOVE','scope':{},'additions':[],'modifications':[],'removals':[op],'decision_dependencies':[],'assumption_dependencies':[],'capability_dependencies':[],'authority_refs':[],'affected_entities':[],'expected_downstream_impact':[],'trace_refs':proposal['trace_refs'],'rationale_summary':proposal['rationale_summary'],'claim_provenance':normalized['canonical_delta_fields']['claim_provenance']}
        snapshot=create_authority_snapshot({'snapshot_id':'REMOVE_SNAPSHOT','snapshot_version':'1','candidate_id':base['candidate_id'],'candidate_version':base['candidate_version'],'facts':[]});binding=session._formal_runtime.repository_binding
        delta,snapshot=_prepare_supported_delta(base,create_delta(value),snapshot,request,response['proposal'],host,binding)
        verdict=GuardrailEvaluator(repository_binding=binding).evaluate(base,delta,snapshot).to_dict();self.assertEqual('PASS',verdict['verdict']);CandidateCommitter(session._repository,binding).commit(delta,verdict,snapshot)
        self.assertEqual({},session.candidate['roles'])

    def test_mixed_basis_field_partition_is_exhaustive(self):
        host=self.host()
        first=deepcopy(host.rows[0]);first['selectors']=['role_id','human_label','source_refs']
        second=deepcopy(first);second.update(selectors=['aliases'],basis_type='AGENT_INFERENCE',support_status='NOT_DIRECTLY_SUPPORTED')
        host.rows=[first,second]
        # This fixture's two field assessments intentionally differ by selector.
        def review(output):
            output['assessments'][0].update(status='SUPPORTED',basis_valid=True)
            output['assessments'][1].update(status='NOT_DIRECTLY_SUPPORTED',basis_valid=True)
        host.review_mutate=review
        session=self.start(host);self.assertEqual(1,len(session.candidate['decisions']))

    def test_producer_internal_hint_cannot_skip_capability_state(self):
        host=self.host()
        hint={'responsibility':'CAPABILITY','subject_ref':'CAPABILITY::UNAVAILABLE','capability_view':'EXECUTION','basis_integrity':True}
        host.proposal['scope']={'guardrail_claims':[hint]}
        self.assert_block(host)

    def test_provisional_records_survive_repository_reopen(self):
        from aipe_vnext_m2.product.store import CandidateRepository
        session=self.start(self.host(basis='WORKING_ASSUMPTION'))
        reopened=CandidateRepository(session._repository.root,session._repository.policy)
        self.assertEqual(session.candidate,reopened.read(session.candidate['candidate_id']))
        self.assertTrue(reopened.read(session.candidate['candidate_id'])['assumptions'][0]['record']['reversible'])

    def test_existing_canonical_human_journal_is_required(self):
        session=self.start();ev=session.issue_canonical_test_human_evidence(gate_id='HG-Q1',response_id='TEST-HUMAN-MISSING',responder='TEST_HUMAN');session.apply_human_decision(ev)
        from aipe_vnext_m2.production.support import _resolve_human
        candidate=session.candidate;binding=session._formal_runtime.repository_binding
        _resolve_human(binding,candidate,candidate['decisions'][0])
        next((self.root/'PRODUCT/formal-gate-runtime/human/commit-journals').rglob('*.yaml')).unlink()
        with self.assertRaisesRegex(ValueError,'HUMAN_COMMIT_MISSING'):_resolve_human(binding,candidate,candidate['decisions'][0])

    def test_presentation_only_modification_needs_no_new_material_basis(self):
        session=self.start();candidate=session.candidate
        from aipe_vnext_m2.governance import create_authority_snapshot
        delta=create_delta({'delta_id':'PRESENTATION_ONLY','base_candidate_id':candidate['candidate_id'],'base_candidate_version':candidate['candidate_version'],'producer_identity':'TEST_PRESENTATION','scope':{},'additions':[],'modifications':[{'collection':'roles','entity_id':'ROLE::STUDENT','changes':{'layout':'compact'}}],'removals':[],'decision_dependencies':[],'assumption_dependencies':[],'capability_dependencies':[],'authority_refs':[],'affected_entities':[],'expected_downstream_impact':[],'trace_refs':[],'rationale_summary':'只调整显示密度，不更改角色身份或权限。'})
        snapshot=create_authority_snapshot({'snapshot_id':'PRESENTATION_SNAPSHOT','snapshot_version':'1','candidate_id':candidate['candidate_id'],'candidate_version':candidate['candidate_version'],'facts':[]})
        binding=session._formal_runtime.repository_binding
        verdict=GuardrailEvaluator(repository_binding=binding).evaluate(candidate,delta,snapshot).to_dict()
        self.assertEqual('PASS',verdict['verdict'])
        self.assertFalse(any(c['contract_reason']=='MATERIAL_AUTHORITY_BASIS_REQUIRED' for c in verdict['derived_claims']))
        CandidateCommitter(session._repository,binding).commit(delta,verdict,snapshot)
        self.assertEqual('compact',session.candidate['roles']['ROLE::STUDENT']['layout'])


if __name__=='__main__':unittest.main()
