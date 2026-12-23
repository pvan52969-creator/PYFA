"""Batch 2 deterministic semantics and real owner integration; synthetic Host only."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from aipe_vnext_m2.production.validation_semantics import (FAILURES, OUTCOMES, classify_observation, map_legacy, outcome)
from aipe_vnext_m2.production.validation import ValidatorProvider, preconditions
from aipe_vnext_m2.production.validation_evidence import (aggregate, pin, read_record, subject, emit_record, stable_records)
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.inspection.current_issues import current_issue_view, record_corrective, judge_closure
from tests.m2 import test_role_question as fx
from tests.m2 import test_human_decision_authority as human_fx
from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter


def observation(actual=1, expected=1):
    return {'runner_status':'COMPLETE','observed':actual,'fixture_expected':expected,
        'test_result':'PASS' if actual==expected else 'FAIL'}


class SemanticsUnitTests(unittest.TestCase):
    def test_domain_mapping_never_guesses_legacy_fail(self):
        for domain,status in [('OTHER','PASS'),('INSPECTION','COMPLETE'),('NODE_BUSINESS','FAIL'),('OTHER','ACCEPTED'),('OTHER','UNKNOWN')]:
            result=map_legacy(domain,status,evidence_verified=True).to_dict()
            self.assertEqual('BLOCKED',result['outcome_code']);self.assertEqual('LEGACY_UNCLASSIFIED',result['diagnostic'])
        self.assertEqual('SUCCESS',map_legacy('FORMAL_GATE','ACCEPTED',evidence_verified=True).to_dict()['outcome_code'])
        self.assertEqual('BLOCKED',map_legacy('FORMAL_GATE','ACCEPTED').to_dict()['outcome_code'])

    def test_product_fixture_interruption_unknown_and_integrity(self):
        contract={'expected':1}
        for value,expected in [(observation(2,1),'PRODUCT_BEHAVIOR_FAILURE'),
            (observation(1,2),'VALIDATION_EXPECTATION_DEFECT'),(observation(),None),
            ({'runner_status':'INTERRUPTED'},'HOST_OR_RUNTIME_VALIDATION_INTERRUPTION'),
            ({'test_result':'FAIL'},'UNCLASSIFIED'),
            ({**observation(),'test_result':'FAIL'},'EVIDENCE_INTEGRITY_FAILURE')]:
            self.assertEqual(expected,classify_observation(value,contract))

    def test_mapping_and_finality_roles(self):
        for classification,(code,owner,route) in FAILURES.items():
            result=outcome(code,domain='VALIDATION',subject={},evidence_refs=[],classification=classification,
                provenance={},role='VALIDATION',provider='test')
            self.assertEqual(route,result['next_required_role']);self.assertFalse(result['independent_final_success'])
        for role in ('IMPLEMENTATION','CORRECTIVE','REQUIREMENT'):
            with self.assertRaises(AuthorityRejected):
                outcome('SUCCESS',domain='VALIDATION',subject={},evidence_refs=[],provenance={},role=role,provider='test')

    def test_outcome_requires_consistent_failure_mapping(self):
        with self.assertRaises(AuthorityRejected):
            outcome('SUCCESS',domain='VALIDATION',subject={},evidence_refs=[],classification='PRODUCT_BEHAVIOR_FAILURE',
                provenance={},role='VALIDATION',provider='test')


class ValidationIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fx=fx.RoleQuestionIntegrationTests();self.fx.setUp()
        self.v=self.fx.validation();self.runtime=self.fx.a.runtime
        self.root=self.fx.outputs;self.sequence=0
        self.producer_context=self.runtime._codex_decision_adapter.thread_id
        self.calls=[]

    def tearDown(self):self.fx.tearDown()

    def request(self, role=None, *, finding='assertion-1', severity='P2', capabilities=('structured_observation',)):
        role=role or self.v;self.sequence+=1
        source=self.root/'contract-source.json'
        if not source.exists():source.write_text('{"expected":1,"version":1}')
        env=self.root/'environment.json'
        if not env.exists():env.write_text(json.dumps({'external_effect':'NONE','capabilities':['structured_observation'],'generation':1}))
        claim='result-equals-one' if finding=='assertion-1' else finding
        governance={'environment_path':str(env),'minimum_scope':'TARGETED',
            'path_contracts':{'app.txt':{'owners':['product'],'validation_sets':[claim], 'dependencies':[],
                'shared':False,'authority':False,'schema':False,'evidence':False,'cross_cutting':False,'material':False}},
            'dependency_validation_sets':{},'full_validation_sets':[claim],
            'risk':{'description':'Remaining local behavior risk','allowed_boundaries':['CONTINUE_DESIGN'],
                'reversibility':'REVERSIBLE','blast_radius':'LOCAL','evidence_confidence':'VERIFIED',
                'constraints':[],'mandatory_gates':[]}}
        path=self.root/('expected-contract-'+str(self.sequence)+'.json')
        path.write_text(json.dumps({'subject':subject(role),'claim_id':claim,'expected':1,'governance':governance,
            'authority_kind':'VERSIONED_CONTRACT','source_refs':[pin(source)]}))
        return role.validation_request(claim_id=claim,contract_ref=pin(path),finding_id=finding,
            severity=severity,producer_context=self.producer_context,required_capabilities=capabilities)

    def provider(self, value=None, kind='DETERMINISTIC_TESTS'):
        def run(request):
            self.calls.append(request);observed=deepcopy(observation() if value is None else value)
            scope=request['request'].get('revalidation_scope')
            if scope:observed['validation_sets']={k:observed.get('test_result','UNKNOWN') for k in scope['required_validation_sets']}
            return observed
        return ValidatorProvider('fixture-validator',kind,run)

    def audit_role(self, ref, v=None):return (v or self.v).handoff('AUDIT',evidence_refs=[ref])

    def switch_context(self):
        old=self.runtime._codex_decision_adapter
        log=human_fx.SyntheticCodexTranscript(old.path.parent)
        adapter=CodexHumanDecisionAdapter._for_test(self.runtime,log.path,log.thread)
        self.runtime._codex_decision_adapter=adapter
        return adapter

    def test_A_product_failure_creates_current_product_issue(self):
        result=self.v.validate(self.request(severity='P1'),self.provider(observation(2,1))).to_dict()
        self.assertTrue(result['validation_started'],result)
        self.assertEqual('PRODUCT_BEHAVIOR_FAILURE',result['failure_classification'])
        self.assertEqual('NEEDS_CORRECTIVE',result['unified_outcome']['outcome_code'])
        self.assertTrue(result['evidence_ref'],result)
        view=current_issue_view(self.root/'evidence',current_subject=subject(self.v)).to_dict()
        self.assertEqual(1,view['current_open_p1_count']);self.assertEqual('PRODUCT',view['current_open'][0]['owner'])

    def test_B_bad_fixture_is_validation_owned_not_product_failure(self):
        result=self.v.validate(self.request(),self.provider(observation(1,2))).to_dict()
        self.assertEqual('VALIDATION_EXPECTATION_DEFECT',result['failure_classification'],result)
        self.assertEqual('VALIDATION_OWNED_CORRECTIVE',result['next_required_role'])
        self.assertEqual('VALIDATION',result['issue_owner']);self.assertEqual('BLOCKED',result['unified_outcome']['outcome_code'])

    def test_C_missing_capability_stops_before_executor(self):
        result=self.v.validate(self.request(capabilities=('browser',)),self.provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertFalse(self.calls)
        self.assertEqual('ENVIRONMENT_TOOL_CAPABILITY_LIMITATION',result['failure_classification'])
        self.assertEqual([],result['issue_refs'])
        check=next(c for c in result['precondition_result']['checks'] if c['check']=='host_capability')
        self.assertEqual('UNSUPPORTED',check['status'])

    def test_precondition_binding_skill_and_thread_fail_before_run(self):
        request=self.request();r=request.to_dict()
        from aipe_vnext_m2.production.validation_semantics import derived
        r['expected_binding']['skill_tree_hash']='0'*64
        result=self.v.validate(derived(r),self.provider()).to_dict()
        self.assertEqual('AUTHORITY_PRECONDITION_FAILURE',result['failure_classification']);self.assertFalse(self.calls)
        adapter=self.runtime._codex_decision_adapter;lines=adapter.path.read_text().splitlines()
        row=json.loads(lines[0]);row['payload']['thread_source']='agent';lines[0]=json.dumps(row)
        adapter.path.write_text('\n'.join(lines)+'\n')
        result=self.v.validate(request,self.provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertFalse(self.calls)
        self.assertEqual('BLOCKED',result['unified_outcome']['outcome_code'])

    def test_D_invalid_evidence_and_missing_required_are_not_product_fail(self):
        r=self.v.validate(self.request(),self.provider()).to_dict();ref=r['evidence_ref'];self.assertTrue(ref,r)
        bundle=aggregate([ref],expected_subject=subject(self.v),required_providers=['absent']).to_dict()
        self.assertEqual('MISSING_REQUIRED_EVIDENCE',bundle['status'])
        p=Path(ref['ref']);p.write_bytes(p.read_bytes()+b' ')
        bundle=aggregate([ref],expected_subject=subject(self.v)).to_dict()
        self.assertEqual('INVALID_EVIDENCE',bundle['status'])
        self.assertTrue(bundle['invalid_evidence'])

    def test_E_conflict_has_no_winner_and_audit_cannot_invent_evidence(self):
        good=self.v.validate(self.request(),self.provider()).to_dict()
        self.switch_context()
        bad=self.v.validate(self.request(),self.provider(observation(2,1),'SAME_MODEL_VALIDATION')).to_dict()
        refs=[good['evidence_ref'],bad['evidence_ref']]
        a=self.audit_role(bad['evidence_ref']);result=a.audit_evidence(refs,require_independent=True).to_dict()
        self.assertEqual('CONFLICTING_EVIDENCE',result['evidence_bundle']['status'],result)
        self.assertEqual('NEEDS_HUMAN_DECISION',result['unified_outcome']['outcome_code'])
        self.assertEqual(2,len(result['evidence_bundle']['provider_evidence']));self.assertFalse(result['evidence_bundle']['automatic_winner'])
        with self.assertRaises(AuthorityRejected):a.validate(self.request(),self.provider())

    def test_independent_reference_preserves_original_producer(self):
        self.switch_context()
        result=self.v.validate(self.request(),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        ref=result['evidence_ref'];p=ValidatorProvider('import-adapter','INDEPENDENT_REVIEW_REFERENCE',source_ref=ref)
        bundle=p.consume(expected_subject=subject(self.v)).to_dict()
        self.assertEqual('ALL_CONSISTENT',bundle['status'],bundle)
        self.assertEqual('fixture-validator',bundle['provider_evidence'][0]['payload']['validator_provider']['provider_id'])
        self.assertFalse(p.descriptor(result['provenance'],self.producer_context)['final_authority'])
        human=ValidatorProvider('human-ref','HUMAN_VALIDATION_REFERENCE')
        self.assertEqual('MISSING_REQUIRED_EVIDENCE',human.consume(expected_subject=subject(self.v)).to_dict()['status'])

    def test_same_context_is_not_independent_and_no_self_validation_success(self):
        result=self.v.validate(self.request(),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        bundle=aggregate([result['evidence_ref']],expected_subject=subject(self.v),require_independent=True).to_dict()
        self.assertEqual('INDEPENDENT_EVIDENCE_ABSENT',bundle['status'])
        for cap in (self.fx.role(),self.fx.implementation()):
            with self.assertRaises(AuthorityRejected):cap.validate(self.request(),self.provider())

    def test_interruption_and_unclassified_exception_not_product_corrective(self):
        r=self.v.validate(self.request(),self.provider({'runner_status':'INTERRUPTED'})).to_dict()
        self.assertEqual('INTERRUPTED',r['unified_outcome']['outcome_code']);self.assertFalse(r['issue_refs'])
        def crash(_):raise RuntimeError('product failed? text is not classification')
        r=self.v.validate(self.request(finding='runner-exception'),ValidatorProvider('broken-runner','DETERMINISTIC_TESTS',crash)).to_dict()
        self.assertEqual('UNCLASSIFIED',r['failure_classification']);self.assertEqual('BLOCKED',r['unified_outcome']['outcome_code'])

    def test_provider_subject_write_and_fixture_change_do_not_pass(self):
        from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy,ShadowWriter
        def mutate(_):
            root=self.root/'code'
            ShadowWriter(root,PathWritePolicy.create((root,),())).write_text(Path('app.txt'),'repair')
            return observation()
        r=self.v.validate(self.request(),ValidatorProvider('mutator','DETERMINISTIC_TESTS',mutate)).to_dict()
        self.assertEqual('INVALID_EVIDENCE',r['unified_outcome']['outcome_code'])
        self.assertEqual('implementation',(self.root/'code/app.txt').read_text())
        request=self.request(finding='fixture-integrity')
        def fix_fixture(_):
            Path(request.to_dict()['contract_ref']['ref']).write_text('{}')
            return observation()
        r=self.v.validate(request,ValidatorProvider('fixture-mutator','DETERMINISTIC_TESTS',fix_fixture)).to_dict()
        self.assertEqual('INVALID_EVIDENCE',r['unified_outcome']['outcome_code'])

    def closure_chain(self):
        failed=self.v.validate(self.request(severity='P1'),self.provider(observation(2,1))).to_dict()
        f=failed['evidence_ref'];row=read_record(f)
        c=self.v.handoff('CORRECTIVE',evidence_refs=[f],findings=[row['evidence_id']],envelope=self.fx.envelope(self.v))
        c.write_text('production','app.txt','corrected',decision_need=fx.local_need())
        corrective=record_corrective(c,f)
        with self.assertRaises(AuthorityRejected):judge_closure(c,finding_ref=f,corrective_ref=corrective,validation_ref=f)
        still=current_issue_view(self.root/'evidence',current_subject=subject(c)).to_dict()
        self.assertEqual(1,still['current_open_p1_count'])
        v=c.handoff('VALIDATION',evidence_refs=[corrective])
        self.switch_context()
        passed=v.validate(self.request(v,severity='P1'),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        a=self.audit_role(passed['evidence_ref'],v)
        return f,corrective,passed['evidence_ref'],a

    def test_historical_p1_closed_only_after_independent_audit_chain(self):
        f,c,v,a=self.closure_chain()
        before=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        closure=judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=v)
        after=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual('COMPLETE',after['status'],after)
        self.assertEqual(0,after['current_open_p1_count']);self.assertEqual(0,after['current_open_p2_count'])
        self.assertTrue(after['historical_closed']);self.assertTrue(Path(f['ref']).exists())
        self.assertNotEqual(before['generation'],after['generation'])
        self.assertIn(closure,after['current_closed'][0]['closure_refs'])

    def test_concurrent_evidence_no_lost_record_and_stable_view(self):
        r=self.v.validate(self.request(),self.provider()).to_dict();body=read_record(r['evidence_ref'])['payload']
        with ThreadPoolExecutor(max_workers=2) as pool:
            refs=list(pool.map(lambda _:emit_record(self.v,'VALIDATION_RESULT',body),range(2)))
        self.assertNotEqual(refs[0],refs[1])
        rows,invalid,generation=stable_records(self.root/'evidence')
        self.assertFalse(invalid);self.assertTrue(generation)
        self.assertTrue(all(ref in [r['source_ref'] for r in rows] for ref in refs))

    def test_concurrent_closure_views_are_detectable_and_history_preserved(self):
        f,c,v,a=self.closure_chain()
        before=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        with ThreadPoolExecutor(max_workers=2) as pool:
            refs=list(pool.map(lambda _:judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=v),range(2)))
        after=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual(0,after['current_open_p1_count'],after)
        self.assertNotEqual(before['generation'],after['generation'])
        self.assertEqual(2,len(after['current_closed'][0]['closure_refs']))
        self.assertTrue(Path(f['ref']).is_file())

    def test_missing_known_history_does_not_report_zero_open(self):
        failed=self.v.validate(self.request(severity='P1'),self.provider(observation(2,1))).to_dict()
        ref=failed['evidence_ref'];Path(ref['ref']).unlink()
        view=current_issue_view(self.root/'evidence',current_subject=subject(self.v),required_refs=[ref]).to_dict()
        self.assertEqual('INVALID_EVIDENCE',view['status']);self.assertIsNone(view['current_open_p1_count'])
        self.assertTrue(view['blocking'])

    def test_human_label_cannot_upgrade_synthetic_validation(self):
        r=self.v.validate(self.request(),self.provider()).to_dict()
        provider=ValidatorProvider('human','HUMAN_VALIDATION_REFERENCE',source_ref=r['evidence_ref'])
        with self.assertRaisesRegex(AuthorityRejected,'HUMAN_OWNER_ADAPTER'):
            provider.consume(expected_subject=subject(self.v))

    def test_stable_read_exhaustion_fails_closed(self):
        with patch('aipe_vnext_m2.production.validation_evidence._subject_files',side_effect=[{}, {'a':'1'}]*3):
            with self.assertRaisesRegex(AuthorityRejected,'UNSTABLE'):
                stable_records(self.root/'evidence')
