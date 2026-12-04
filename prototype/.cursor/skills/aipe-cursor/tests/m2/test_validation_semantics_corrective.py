"""B2-IR-01/02 closure regressions through existing formal owner entries."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.validation_semantics import derived
from aipe_vnext_m2.production.validation_evidence import aggregate, pin, subject, read_record, emit_record
from aipe_vnext_m2.inspection.current_issues import current_issue_view, judge_closure, record_corrective
from tests.m2.test_validation_semantics import ValidationIntegrationTests as Fixture, observation
from tests.m2 import test_role_question as fx


class CorrectiveTests(unittest.TestCase):
    setUp=Fixture.setUp
    tearDown=Fixture.tearDown
    request=Fixture.request
    provider=Fixture.provider
    switch_context=Fixture.switch_context
    audit_role=Fixture.audit_role
    closure_chain=Fixture.closure_chain

    def test_ir01_fake_string_and_trusted_same_context_never_independent(self):
        request=self.request().to_dict();request['producer_context']='unverified-other-producer-thread'
        result=self.v.validate(derived(request),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertEqual('SUCCESS',result['unified_outcome']['outcome_code'],result)
        self.assertEqual('SAME_CONTEXT',result['validator_provider']['independence_level'])
        bundle=aggregate([result['evidence_ref']],expected_subject=subject(self.v),require_independent=True).to_dict()
        self.assertEqual('INDEPENDENT_EVIDENCE_ABSENT',bundle['status'])
        self.assertTrue(bundle['independent_evidence_absent'])
        # Display metadata can even equal the validator after a genuine context switch.
        self.switch_context();request=self.request().to_dict()
        request['producer_context']=self.runtime._codex_decision_adapter.thread_id
        result=self.v.validate(derived(request),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertEqual('INDEPENDENT_CONTEXT',result['validator_provider']['independence_level'],result)
        self.assertEqual('ALL_CONSISTENT',aggregate([result['evidence_ref']],expected_subject=subject(self.v),require_independent=True).to_dict()['status'])

    def test_ir01_missing_and_mismatched_request_provenance_stops_execution(self):
        base=self.request().to_dict()
        for anchor in (None,{'ref':str(self.root/'absent'),'sha256':'0'*64}):
            request=deepcopy(base);request['producer_provenance_ref']=anchor
            result=self.v.validate(derived(request),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
            self.assertFalse(result['validation_started']);self.assertFalse(self.calls)
            self.assertEqual('NOT_ESTABLISHED',result['validator_provider']['independence_level'])
            self.assertEqual('BLOCKED',result['unified_outcome']['outcome_code'])

    def test_ir01_producer_evidence_hash_mismatch_fails_closed(self):
        request=self.request();ref=request.to_dict()['producer_provenance_ref']
        path=Path(ref['ref']);path.write_bytes(path.read_bytes()+b' ')
        result=self.v.validate(request,self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertFalse(result['validation_started']);self.assertFalse(self.calls)
        self.assertNotEqual('INDEPENDENT_CONTEXT',result['validator_provider']['independence_level'])

    def test_ir01_consumer_rejects_wrong_subject_anchor_and_missing_provenance(self):
        self.switch_context();result=self.v.validate(self.request(),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        payload=read_record(result['evidence_ref'])['payload']
        # A second valid producer record cannot be substituted for another subject.
        row=json.loads(Path(payload['request']['producer_provenance_ref']['ref']).read_text())
        from aipe_vnext_m2.gates.contracts import canonical_hash
        for key,value in [('artifact_identity','0'*64),('execution_provenance',None),
                ('execution_provenance',{**row['execution_provenance'],'thread_id':'forged-thread'})]:
            altered=deepcopy(row);altered[key]=value
            altered['evidence_id']=canonical_hash({k:v for k,v in altered.items() if k not in {'evidence_id','issuer_seal'}})
            path=self.root/('wrong-producer-'+key+'.json');path.write_text(json.dumps(altered))
            p=deepcopy(payload);p['request']['producer_provenance_ref']=pin(path);p['validator_provider']['producer_provenance_ref']=pin(path)
            ref=emit_record(self.v,'VALIDATION_RESULT',p)
            self.assertEqual('INVALID_EVIDENCE',aggregate([ref],expected_subject=subject(self.v),require_independent=True).to_dict()['status'])

    def test_ir01_aggregate_rechecks_producer_source_after_execution(self):
        self.switch_context();result=self.v.validate(self.request(),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        ref=result['validator_provider']['producer_provenance_ref'];path=Path(ref['ref']);path.write_bytes(path.read_bytes()+b' ')
        self.assertEqual('INVALID_EVIDENCE',aggregate([result['evidence_ref']],expected_subject=subject(self.v),require_independent=True).to_dict()['status'])

    def prepared(self):
        failed=self.v.validate(self.request(severity='P1'),self.provider(observation(2,1))).to_dict()
        f=failed['evidence_ref'];row=read_record(f)
        c=self.v.handoff('CORRECTIVE',evidence_refs=[f],findings=[row['evidence_id']],envelope=self.fx.envelope(self.v))
        c.write_text('production','app.txt','corrected',decision_need=fx.local_need())
        correction=record_corrective(c,f)
        return f,correction,c.handoff('VALIDATION',evidence_refs=[correction])

    def wrong_revalidation(self, change):
        f,c,v=self.prepared();self.switch_context()
        request=self.request(v,severity='P1').to_dict()
        contract=json.loads(Path(request['contract_ref']['ref']).read_text())
        if change=='claim':
            contract['claim_id']='unrelated-healthcheck';request['claim_id']='unrelated-healthcheck'
        elif change=='requirement':
            contract['expected']=7
        elif change=='source':
            source=self.root/'different-requirement.json';source.write_text('{"expected":1,"version":2}')
            contract['source_refs']=[pin(source)]
        path=self.root/'revalidation-contract.json';path.write_text(json.dumps(contract));request['contract_ref']=pin(path)
        passed=v.validate(derived(request),self.provider(observation(contract['expected'],contract['expected']),'SAME_MODEL_VALIDATION')).to_dict()
        self.assertEqual('SUCCESS',passed['unified_outcome']['outcome_code'],passed)
        a=self.audit_role(passed['evidence_ref'],v)
        with self.assertRaisesRegex(AuthorityRejected,'CLOSURE_(CLAIM|REQUIREMENT)'):
            judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=passed['evidence_ref'])
        view=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual(1,view['current_open_p1_count'],view)
        self.assertTrue(Path(f['ref']).exists())
        return f,c,passed['evidence_ref'],a

    def test_ir02_same_requirement_different_claim_rejected(self):
        self.wrong_revalidation('claim')

    def test_ir02_same_claim_different_expected_requirement_rejected(self):
        self.wrong_revalidation('requirement')

    def test_ir02_same_claim_new_requirement_source_rejected(self):
        self.wrong_revalidation('source')

    def test_ir02_derived_view_rechecks_invalid_closure_claim_chain(self):
        f,c,v,a=self.wrong_revalidation('claim')
        judgement=a.audit_evidence([v],require_independent=True).to_dict()
        emit_record(a,'AUDIT_JUDGEMENT',{'closure_for':read_record(f)['payload']['finding_id'],
            'finding_ref':f,'corrective_ref':c,'validation_ref':v,'judgement_ref':judgement['evidence_ref'],
            'closed_subject':subject(a),'formal_closure_result':'SUPPORTED_SCOPED_ISSUE_CLOSURE'},
            inputs=[f,c,v,judgement['evidence_ref']])
        view=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual('INVALID_EVIDENCE',view['status']);self.assertFalse(view['current_closed'])
        self.assertTrue(view['current_open']);self.assertIsNone(view['current_open_p1_count'])

    def test_ir02_corrective_without_independent_revalidation_stays_open(self):
        f,c,v=self.prepared()
        result=v.validate(self.request(v,severity='P1'),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        a=self.audit_role(result['evidence_ref'],v)
        with self.assertRaises(AuthorityRejected):judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=result['evidence_ref'])
        view=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual(1,view['current_open_p1_count'])

    def test_ir02_correct_claim_lineage_requires_formal_audit_closure(self):
        f,c,v,a=self.closure_chain()
        before=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual(1,before['current_open_p1_count'])
        judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=v)
        after=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
        self.assertEqual('COMPLETE',after['status'],after);self.assertEqual(0,after['current_open_p1_count'])
        self.assertTrue(after['historical_closed']);self.assertTrue(Path(f['ref']).exists())
