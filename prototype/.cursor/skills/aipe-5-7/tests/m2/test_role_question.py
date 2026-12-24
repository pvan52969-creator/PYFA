"""Batch 1 real owner tests; all Human turns here are SYNTHETIC fixtures."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from aipe_vnext_m2.production.role_authority import (
    RoleExecution, AuthorityRejected, ROLES, OPERATIONS, role_contract)
from aipe_vnext_m2.production.decision_question import DecisionNeed, classify
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter
from tests.m2 import test_advisory_checkpoint as checkpoint_fixtures


def question():
    return {'stakes': 'Requirement behavior affects the authorized implementation.',
        'options': [{'id':'A','label':'Use approved rule','pros':'Stable scope','cons':'Less flexibility'},
                    {'id':'B','label':'Revise requirement','pros':'Can address new need','cons':'Requires review'}],
        'recommendation':'NO_RECOMMENDATION', 'impact':'Implementation and validation scope',
        'reversibility':'Revision requires explicit Human authority'}


def local_need():
    return need(impact='LOW',local=True,reversible=True,choice='Write scoped local artifact',rationale='Local reversible change within authorized scope')


def need(**kw):
    return DecisionNeed(**({'issue':'Who can modify student records?', 'requested_action':'choose business rule',
        'scope':'student records', 'question':question()} | kw))


class ContractTests(unittest.TestCase):
    def test_complete_contract_matrix(self):
        for role in ROLES:
            c=role_contract(role)
            self.assertEqual(set(OPERATIONS),set(c['allowed_operations'])|set(c['forbidden_operations']))
            self.assertFalse(c['approval_authority'])
            self.assertIn('declare_independent_pass',c['forbidden_operations'])
            self.assertTrue(c['contract_identity'])

    def test_role_string_and_forged_capability_denied(self):
        forged=RoleExecution('{"role_id":"AUDIT"}','0'*64,None)
        with self.assertRaisesRegex(AuthorityRejected,'UNISSUED'): forged.descriptor()


class RoleQuestionIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fx=checkpoint_fixtures.CheckpointTests();self.fx.setUp()
        self.s,self.a,_=self.fx.setup_checkpoint()
        self.working=WorkingContext(self.a.runtime)
        self.outputs=Path(self.s._workspace)/'e2-owned'
        self.protected=self.outputs/'approved'
        self.protected.mkdir(parents=True);(self.protected/'spec.md').write_text('Human approved')

    def tearDown(self):
        self.fx.tearDown()

    def role(self):
        # Synthetic trusted-workflow metadata; request metadata cannot issue this proof.
        from aipe_vnext_m2.production.validation_evidence import subject
        initial=self.working.requirement_authority(production_root=self.outputs/'code',
            draft_root=self.outputs/'draft',evidence_root=self.outputs/'evidence',protected_roots=[self.protected])
        owner=self.protected/'validation-ownership.json'
        if not owner.exists():
            identity=subject(initial)
            owner.write_text(json.dumps({'schema_version':'AIPE_VALIDATION_OWNERSHIP_V1',
                'project_ref':identity['project_ref'],'candidate_ref':identity['candidate_ref'],'complete':True,
                'path_contracts':{'app.txt':{'owners':['product'],'validation_sets':['result-equals-one'],
                    'dependencies':[],'shared':False,'authority':False,'schema':False,'evidence':False,
                    'cross_cutting':False,'material':False}},
                'dependency_validation_sets':{},'full_validation_sets':['result-equals-one']}))
        return self.working.requirement_authority(production_root=self.outputs/'code',
            draft_root=self.outputs/'draft', evidence_root=self.outputs/'evidence', protected_roots=[self.protected])

    def envelope(self,r):
        d=r.descriptor()
        return {'schema_version':'AIPE_AUTHORIZED_EXECUTION_ENVELOPE_V1',
            'authorization':{'status':'AUTHORIZED'},
            'engineering_baseline':{'hash':d['candidate_ref']['candidate_hash']},
            'execution_scope':{'file_scope':[d['domain_roots']['production']]},
            'allowed_deltas':{'implementation':['LOCAL_CODE_CHANGE']}}

    def implementation(self,r=None):
        r=r or self.role();e=r.emit('REQUIREMENT_PROVENANCE','Draft scope reviewed by workflow.')
        return r.handoff('IMPLEMENTATION',evidence_refs=[e],envelope=self.envelope(r))

    def validation(self):
        i=self.implementation();i.write_text('production','app.txt','implementation',decision_need=local_need())
        e=i.emit('IMPLEMENTATION_EVIDENCE','Produced scoped artifact.')
        return i.handoff('VALIDATION',evidence_refs=[e])

    def test_requirement_real_shadow_write_denied(self):
        r=self.role()
        with self.assertRaisesRegex(AuthorityRejected,'ROLE_PATH'):r.write_text('production','app.txt','bad')
        self.assertFalse((self.outputs/'code/app.txt').exists())
        path=r.write_text('requirement_draft','draft.md','draft proposal',decision_need=local_need())
        self.assertEqual('draft proposal',path.read_text())

    def test_implementation_approved_requirement_and_decision_denied(self):
        i=self.implementation();before=self.s.candidate
        with i.activate():
            with self.assertRaises(AuthorityRejected):self.a.runtime.repository.create('CANDIDATE::FORBIDDEN', {}, {})
            with self.assertRaisesRegex(AuthorityRejected,'HUMAN_AUTHORITY'):self.a.port.submit(None)
            with self.assertRaisesRegex(AuthorityRejected,'PROTECTED_AUTHORITY'):
                PathWritePolicy.create((self.protected,),()).validate_write_target(self.protected/'spec.md')
        self.assertEqual(before,self.s.candidate)
        self.assertEqual('Human approved',(self.protected/'spec.md').read_text())

    def test_validation_cannot_write_subject_or_fixture(self):
        v=self.validation();path=self.outputs/'code/app.txt';before=path.read_bytes()
        for domain in ('production','requirement_draft'):
            with self.assertRaises(AuthorityRejected):v.write_text(domain,'app.txt','repair')
        with v.activate():
            with self.assertRaises(AuthorityRejected):
                ShadowWriter(path.parent,PathWritePolicy.create((path.parent,),())).write_text(Path('app.txt'),'repair')
        self.assertEqual(before,path.read_bytes())

    def test_audit_cannot_supply_subject_evidence(self):
        v=self.validation();e=v.emit('VALIDATION_RESULT','Observation')
        a=v.handoff('AUDIT',evidence_refs=[e])
        with self.assertRaisesRegex(AuthorityRejected,'ISSUER_KIND'):a.emit('IMPLEMENTATION_EVIDENCE','invented')
        with self.assertRaises(AuthorityRejected):a.write_text('production','app.txt','invented')
        audit=a.emit('AUDIT_JUDGEMENT','EVIDENCE_INSUFFICIENT',finding=True)
        self.assertTrue(audit['finding']);self.assertFalse(audit['independent_final_authority'])

    def test_corrective_lineage_and_no_independent_pass(self):
        v=self.validation();e=v.emit('VALIDATION_RESULT','Observed defect',finding=True)
        with self.assertRaisesRegex(AuthorityRejected,'FINDING_LINEAGE'):
            v.handoff('CORRECTIVE',evidence_refs=[e],envelope=self.envelope(v))
        c=v.handoff('CORRECTIVE',evidence_refs=[e],findings=[e['evidence_id']],envelope=self.envelope(v))
        c.write_text('production','app.txt','corrected',decision_need=local_need())
        with self.assertRaisesRegex(AuthorityRejected,'OPERATION_DENIED'):c.require_operation('declare_independent_pass')
        ce=c.emit('CORRECTIVE_EVIDENCE','Corrected; independent review still required.')
        a=c.handoff('AUDIT',evidence_refs=[ce]);self.assertEqual([e['evidence_id']],ce['corrective_of'])
        self.assertEqual('AUDIT',a.descriptor()['role_id'])
        self.assertTrue(Path(e['ref']).exists())
        v2=c.handoff('VALIDATION',evidence_refs=[ce]);self.assertEqual([],v2.descriptor()['handoff']['target_writable_domains'])

    def test_handoff_identity_scope_context_and_tamper(self):
        r=self.role();i=self.implementation(r);e=i.emit('IMPLEMENTATION_EVIDENCE','Scoped output')
        v=i.handoff('VALIDATION',evidence_refs=[e]);h=v.descriptor()['handoff']
        for key in ('subject_identity','candidate_identity','authority_scope','evidence_refs','decision_context_identity','convention_refs'):
            self.assertIn(key,h)
        self.assertFalse(h['target_writable_domains'])
        self.assertEqual('NOT_ESTABLISHED_BY_HANDOFF',h['independence'])
        with self.assertRaises(AuthorityRejected):replace(v,payload_json=v.payload_json.replace('VALIDATION','AUDIT')).descriptor()
        Path(e['ref']).write_text('{}')
        with self.assertRaisesRegex(AuthorityRejected,'EVIDENCE_INVALID'):i.handoff('VALIDATION',evidence_refs=[e])

    def test_envelope_required_and_role_switch_not_free(self):
        r=self.role();e=r.emit('REQUIREMENT_PROVENANCE','Draft')
        with self.assertRaises(AuthorityRejected):r.handoff('AUDIT',evidence_refs=[e])
        with self.assertRaisesRegex(AuthorityRejected,'MISSING_AUTHORIZED'):r.handoff('IMPLEMENTATION',evidence_refs=[e])
        bad=self.envelope(r);bad['engineering_baseline']['hash']='0'*64
        with self.assertRaisesRegex(AuthorityRejected,'HASH_MISMATCH'):r.handoff('IMPLEMENTATION',evidence_refs=[e],envelope=bad)

    def test_blocking_high_impact_reversible_risk(self):
        r=self.role()
        for n,category,action in [(need(blocking=True),'BLOCKING_DECISION','MUST_ASK_HUMAN'),
                (need(),'HIGH_IMPACT_PREFERENCE','ASK_HUMAN'),
                (need(impact='LOW',local=True,reversible=True,choice='Use local helper',rationale='Local reversible extraction'),
                 'REVERSIBLE_IMPLEMENTATION_CHOICE','AI_MAY_DECIDE'),
                (need(risk_acceptance=True),'HUMAN_RISK_ACCEPTANCE','NEEDS_HUMAN_RISK_DECISION')]:
            result=r.classify(n);self.assertEqual((category,action),(result['decision_class'],result['action']))
            self.assertFalse(result['gate_accept']);self.assertFalse(result['execution_authorization'])
            self.assertNotIn(result['action'],{'PASS','WAIVED','ACCEPTED_RISK'})

    def test_question_quality_and_unknown_choice(self):
        r=self.role()
        for field in ('stakes','options','recommendation','impact','reversibility'):
            q=question();del q[field]
            with self.assertRaises(AuthorityRejected):r.classify(need(question=q))
        with self.assertRaisesRegex(AuthorityRejected,'RATIONALE'):r.classify(need(impact='LOW',local=True,reversible=True))
        self.assertEqual('MUST_ASK_HUMAN',r.classify(need(impact='LOW',local=False,reversible=True))['action'])

    def test_synthetic_human_owner_end_to_end(self):
        r=self.role();self.assertEqual('ASK_HUMAN',r.classify(need())['action'])
        # Actual Port/Writer/Reader/WorkingContext owners; input is explicitly a synthetic platform fixture.
        payload=self.fx.payload(self.s,self.a);event=self.fx.submit(self.s,self.a,payload)
        r=self.role();n=need(decision_id=event['decision_id'])
        result=r.classify(n);self.assertEqual('INHERIT_DURABLE_DECISION',result['action'])
        self.assertIn('QUESTION_SUPPRESSED_BY_EXISTING_AUTHORITY',str(result['diagnostics']))
        i=self.implementation(r);self.assertEqual('INHERIT_DURABLE_DECISION',i.classify(n)['action'])
        i.write_text('production','app.txt','scoped implementation',decision_need=n)
        e=i.emit('IMPLEMENTATION_EVIDENCE','Generated app.txt');v=i.handoff('VALIDATION',evidence_refs=[e])
        with self.assertRaises(AuthorityRejected):v.write_text('production','app.txt','repair')
        self.assertEqual('MUST_ASK_HUMAN',r.classify(replace(n,reconsider=True))['action'])
        self.assertEqual('MUST_ASK_HUMAN',r.classify(replace(n,mandatory_gate=True))['action'])
        self.assertEqual('NEEDS_HUMAN_RISK_DECISION',r.classify(replace(n,risk_acceptance=True))['action'])

    def test_convention_smoke_fresh_stale_superseded_and_gate(self):
        store,old,subject=self.fx.knowledge(self.s,'CONVENTION',claim={'key':'style:/indent','value':'spaces'})
        n=need(convention_key='style:/indent');r=self.role();result=r.classify(n)
        self.assertEqual('INHERIT_CONVENTION',result['action']);self.assertFalse(result['gate_accept'])
        self.assertEqual('MUST_ASK_HUMAN',r.classify(replace(n,mandatory_gate=True))['action'])
        from tests.m2 import test_project_learnings as fx
        value=deepcopy(subject);value['content']['statement']='Use same documented indentation.'
        new=store.supersede_learning(old,value,promotion=fx.promotion(store,value))
        self.assertEqual([new],r.classify(n)['convention_refs'])
        result=self.role().classify(n);self.assertEqual([new],result['convention_refs']);self.assertNotIn(old,result['convention_refs'])
        store.mark_stale(new,reason='Needs review')
        self.assertEqual('ASK_HUMAN',self.role().classify(n)['action'])

    def test_structured_convention_conflict_not_guessed(self):
        for val in ('spaces','tabs'):
            self.fx.knowledge(self.s,'CONVENTION',content={'statement':'Indentation '+val},claim={'key':'style:/indent','value':val})
        result=self.role().classify(need(convention_key='style:/indent'))
        self.assertEqual('ASK_HUMAN',result['action']);self.assertIn('CONVENTION_CONFLICT',str(result['diagnostics']))

    def test_same_question_identity_and_no_torn_context(self):
        r=self.role();self.assertEqual(r.classify(need())['question_identity'],r.classify(need())['question_identity'])
        working=self.working.execution_snapshot();working['decision_context']['status']='UNRESOLVED'
        with self.assertRaisesRegex(AuthorityRejected,'CONTEXT_MISMATCH'):classify(r,working,need())

    def test_scope_escape_and_nested_role_denied(self):
        r=self.role()
        with self.assertRaises(AuthorityRejected):r.write_text('requirement_draft','../code/app.txt','bad',decision_need=local_need())
        with r.activate():
            with self.assertRaisesRegex(AuthorityRejected,'NESTED_ROLE'): 
                with r.activate():pass

    def test_subject_changed_after_handoff_rejected(self):
        v=self.validation()
        (self.outputs/'code/app.txt').write_text('external change')
        with self.assertRaisesRegex(AuthorityRejected,'SUBJECT_CHANGED'):v.classify(need())

    def test_non_boolean_choice_flags_rejected(self):
        r=self.role()
        with self.assertRaisesRegex(AuthorityRejected,'BOOLEAN'):
            r.classify(need(local='yes',reversible=True,impact='LOW',choice='x',rationale='x'))

    def test_decision_superseded_not_inherited(self):
        payload=self.fx.payload(self.s,self.a);old=self.fx.submit(self.s,self.a,payload)
        self.fx.request(self.s,self.a)
        successor=self.fx.related(payload,old,'SUPERSEDE')
        successor['decision_payload']['statement']='Only reviewed modifications are allowed.'
        new=self.fx.submit(self.s,self.a,successor)
        r=self.role()
        self.assertEqual('ASK_HUMAN',r.classify(need(decision_id=old['decision_id']))['action'])
        self.assertEqual([new['decision_id']],r.classify(need(decision_id=new['decision_id']))['decision_refs'])

    def test_handoff_rejects_other_ownership_scope(self):
        r=self.role();e=r.emit('REQUIREMENT_PROVENANCE','Scope one')
        other=self.working.requirement_authority(production_root=self.outputs/'other-code',
            draft_root=self.outputs/'other-draft',evidence_root=self.outputs/'other-evidence',protected_roots=[self.protected])
        with self.assertRaisesRegex(AuthorityRejected,'SUBJECT_OR_ISSUER'):
            other.handoff('IMPLEMENTATION',evidence_refs=[e],envelope=self.envelope(other))

    def test_blocking_question_cannot_execute_bounded_write(self):
        i=self.implementation()
        with self.assertRaisesRegex(AuthorityRejected,'HUMAN_DECISION_REQUIRED'):
            i.write_text('production','app.txt','unauthorized',decision_need=need(blocking=True))
        self.assertFalse((self.outputs/'code/app.txt').exists())
        with self.assertRaisesRegex(AuthorityRejected,'DECISION_NEED_REQUIRED'):
            i.write_text('production','app.txt','without classification')
