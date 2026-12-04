"""Corrective 02 production factory tests. Human inputs are SYNTHETIC only."""
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import unittest
from tests.m2.test_recovery_risk import RecoveryRiskTests, expiry, risk
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.validation_semantics import derived
from aipe_vnext_m2.production.validation_evidence import pin, subject
from aipe_vnext_m2.production.validation_recovery import contract_lineage


class DomainAuthorityTests(unittest.TestCase):
    for name in ('setUp','tearDown','request','provider','env','human'):
        locals()[name]=getattr(RecoveryRiskTests,name)

    def factory(self, r, domain, role=None):
        return (role or self.v).validation_request(**{k:r[k] for k in
            ('claim_id','contract_ref','finding_id','severity','producer_context','required_capabilities')},domain=domain)

    def workflow(self):
        # Trusted fixture provisioning precedes Role admission, never a request flag.
        identity=subject(self.v)
        self.policy=self.fx.protected/'validation-workflow.json'
        self.policy.write_text(json.dumps({'schema_version':'AIPE_VALIDATION_WORKFLOW_V1',
            'project_ref':identity['project_ref'],'candidate_ref':identity['candidate_ref'],
            'transitions':[{'transition_id':'validated-to-qualified','from_domain':'VALIDATION',
                'to_domain':'QUALIFICATION','contract_lineage':contract_lineage({'claim_id':'result-equals-one'},None)}]}))
        self.v=self.fx.validation()
        return self.request().to_dict()

    def assert_blocked(self, request, role=None):
        before=len(self.calls);result=(role or self.v).validate(request,self.provider()).to_dict()
        self.assertFalse(result['validation_started'],result)
        self.assertEqual(before,len(self.calls));return result

    def test_01_original_factory_unknown_domain_reproduction(self):
        r=self.request().to_dict()
        first=self.v.validate(derived(r),self.provider({'runner_status':'INTERRUPTED'})).to_dict()
        self.env(2,'UNKNOWN');blocked=self.assert_blocked(derived(r))
        last=self.assert_blocked(self.factory(r,'QUALIFICATION'))
        self.assertEqual(first['attempt']['operation_identity'],last['attempt']['operation_identity'])
        self.assertEqual(3,last['attempt']['attempt_number'])
        self.assertIn(blocked['evidence_ref'],last['attempt']['prior_attempt_refs'])
        self.assertEqual('VALIDATION',last['attempt']['authorized_semantic_domain'])
        self.assertEqual('QUALIFICATION',last['attempt']['requested_domain'])

    def test_02_budget_roundtrip_and_metadata(self):
        r=self.request().to_dict();ids=[]
        for domain in ('VALIDATION','QUALIFICATION','VALIDATION'):
            result=self.v.validate(self.factory(r,domain),self.provider()).to_dict()
            self.assertTrue(result['validation_started']);ids.append(result['attempt']['operation_identity'])
        p=Path(r['contract_ref']['ref']);value=json.loads(p.read_text())
        value.update(wrapper={'nested':deepcopy(value)},new_operation=True,description='renamed')
        other=p.with_name('wrapped-contract.json');other.write_text(json.dumps(dict(reversed(list(value.items())))))
        changed={**r,'contract_ref':pin(other),'producer_context':'renamed'}
        request=self.factory(changed,'QUALIFICATION').to_dict()
        request.update(attempt_id='fresh',provider_id='display',new_operation=True)
        denied=self.assert_blocked(derived(request));ids.append(denied['attempt']['operation_identity'])
        self.assertEqual(1,len(set(ids)));self.assertEqual(4,denied['attempt']['attempt_number'])
        self.assertEqual('AUTOMATIC_ATTEMPT_BUDGET_EXHAUSTED',denied['attempt']['recovery_disposition']['reason'])

    def test_03_extra_attempt_consumed_cannot_cross_domain(self):
        r=self.request().to_dict()
        for _ in range(3):self.assertTrue(self.v.validate(derived(r),self.provider()).to_dict()['validation_started'])
        provider=self.provider();payload=risk.retry_request(self.v,derived(r),provider,expires_at=expiry())
        ident=self.human(payload)['durable_decision']['decision_id']
        extra=self.factory(r,'QUALIFICATION').to_dict();extra['retry_authorization_id']=ident
        self.assertTrue(self.v.validate(derived(extra),provider).to_dict()['validation_started'])
        replay=self.factory(r,'VALIDATION').to_dict();replay['retry_authorization_id']=ident
        before=len(self.calls)
        with self.assertRaisesRegex(AuthorityRejected,'RETRY_HUMAN_AUTHORIZATION_INVALID'):
            self.v.validate(derived(replay),provider)
        self.assertEqual(before,len(self.calls));self.assert_blocked(self.factory(r,'QUALIFICATION'))

    def test_04_authorized_positive_transition_and_idempotence(self):
        r=self.workflow();first=self.v.validate(derived(r),self.provider()).to_dict()
        stage=self.v.validation_stage(predecessor_ref=first['evidence_ref'],transition_id='validated-to-qualified')
        result=stage.validate(self.factory(r,'QUALIFICATION',stage),self.provider()).to_dict()
        self.assertTrue(result['validation_started'],result)
        self.assertEqual('QUALIFICATION',result['attempt']['authorized_semantic_domain'])
        self.assertNotEqual(first['attempt']['operation_identity'],result['attempt']['operation_identity'])
        self.assertEqual(first['attempt']['canonical_operation_root'],result['attempt']['canonical_operation_root'])
        self.assertIn(first['evidence_ref'],result['attempt']['predecessor_safety_refs'])
        second=self.v.validate(derived(r),self.provider()).to_dict()
        same_stage=self.v.validation_stage(predecessor_ref=second['evidence_ref'],transition_id='validated-to-qualified')
        again=same_stage.validate(self.factory(r,'QUALIFICATION',same_stage),self.provider()).to_dict()
        self.assertEqual(result['attempt']['operation_identity'],again['attempt']['operation_identity'])
        self.assertEqual(2,again['attempt']['attempt_number'])

    def test_05_authorized_stage_cannot_wash_predecessor_unknown(self):
        r=self.workflow();first=self.v.validate(derived(r),self.provider()).to_dict()
        stage=self.v.validation_stage(predecessor_ref=first['evidence_ref'],transition_id='validated-to-qualified')
        self.env(2,'UNKNOWN');old=self.assert_blocked(derived(r));self.env(3,'NONE')
        result=self.assert_blocked(self.factory(r,'QUALIFICATION',stage),stage)
        self.assertIn(old['evidence_ref'],result['attempt']['predecessor_safety_refs'])
        self.assertEqual('UNKNOWN_EXTERNAL_EFFECT_STICKY',result['attempt']['recovery_disposition']['reason'])

    def test_06_fake_provenance_and_missing_workflow_rejected(self):
        r=self.request().to_dict();first=self.v.validate(derived(r),self.provider()).to_dict();before=len(self.calls)
        with self.assertRaisesRegex(AuthorityRejected,'TRUSTED_WORKFLOW_TRANSITION_REQUIRED'):
            self.v.validation_stage(predecessor_ref=first['evidence_ref'],transition_id='validated-to-qualified')
        fake=self.factory(r,'QUALIFICATION').to_dict()
        fake['transition_provenance']={'authorized':True,'predecessor_ref':first['evidence_ref']}
        with self.assertRaisesRegex(AuthorityRejected,'REQUEST_CANNOT_ISSUE_TRANSITION_AUTHORITY'):
            self.v.validate(derived(fake),self.provider())
        forged=replace(self.v,payload_json=self.v.payload_json.replace('validated_role_handoff','qualified_role_handoff'))
        with self.assertRaisesRegex(AuthorityRejected,'UNISSUED_OR_TAMPERED_ROLE'):
            forged.validate(self.factory(r,'QUALIFICATION'),self.provider())
        self.assertEqual(before,len(self.calls))

    def test_07_final_admission_rechecks_pinned_policy(self):
        r=self.workflow();first=self.v.validate(derived(r),self.provider()).to_dict()
        stage=self.v.validation_stage(predecessor_ref=first['evidence_ref'],transition_id='validated-to-qualified')
        request=self.factory(r,'QUALIFICATION',stage);self.policy.write_text(self.policy.read_text()+' ')
        before=len(self.calls)
        with self.assertRaises(AuthorityRejected):stage.validate(request,self.provider())
        self.assertEqual(before,len(self.calls))

    def test_08_legacy_domain_hash_cannot_reset_unknown_or_budget(self):
        from aipe_vnext_m2.production.validation_evidence import emit_record, read_record
        from aipe_vnext_m2.gates.contracts import canonical_hash
        r=self.request().to_dict()
        first=self.v.validate(derived(r),self.provider()).to_dict()
        payload=deepcopy(read_record(first['evidence_ref'])['payload'])
        for key in ('canonical_operation_root','authorized_semantic_domain','transition_provenance','requested_domain'):
            payload['attempt'].pop(key,None)
        payload['attempt']['operation_identity']=canonical_hash({'legacy_domain':'QUALIFICATION'})
        payload['attempt']['environment']['external_effect']='UNKNOWN'
        legacy=emit_record(self.v,'VALIDATION_RESULT',payload,inputs=[r['contract_ref']])
        result=self.assert_blocked(self.factory(r,'QUALIFICATION'))
        self.assertIn(legacy,result['attempt']['prior_attempt_refs'])
        self.assertEqual(3,result['attempt']['attempt_number'])
        self.assertEqual('UNKNOWN_EXTERNAL_EFFECT_STICKY',result['attempt']['recovery_disposition']['reason'])

    def test_09_transition_contract_and_predecessor_seal_cannot_be_forged(self):
        from aipe_vnext_m2.gates.contracts import canonical_hash
        r=self.workflow();first=self.v.validate(derived(r),self.provider()).to_dict()
        stage=self.v.validation_stage(predecessor_ref=first['evidence_ref'],transition_id='validated-to-qualified')
        changed=deepcopy(r);path=self.root/'other-formal-contract.json'
        contract=json.loads(Path(r['contract_ref']['ref']).read_text());contract['expected']=99
        path.write_text(json.dumps(contract));changed['contract_ref']=pin(path)
        before=len(self.calls)
        with self.assertRaisesRegex(AuthorityRejected,'TRANSITION_LINEAGE_MISMATCH'):
            stage.validate(self.factory(changed,'QUALIFICATION',stage),self.provider())
        row=json.loads(Path(first['evidence_ref']['ref']).read_text());row['issuer_seal']='fake'
        fake=self.root/'fake-predecessor.json';fake.write_text(json.dumps(row))
        with self.assertRaisesRegex(AuthorityRejected,'UNISSUED_TRANSITION_PREDECESSOR'):
            self.v.validation_stage(predecessor_ref=pin(fake),transition_id='validated-to-qualified')
        self.assertEqual(before,len(self.calls))
