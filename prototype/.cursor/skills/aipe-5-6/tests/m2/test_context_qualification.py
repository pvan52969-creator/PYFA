"""Original owner/issuer controls. All platform and Human inputs are SYNTHETIC."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid
import tempfile
import shlex
import sys

from tests.m2 import test_role_question as fixtures
from aipe_vnext_m2.production.role_authority import AuthorityRejected, fresh_context_entry
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.production.host_context import _collect_test_metadata, qualification_proposal
from aipe_vnext_m2.production.validation_evidence import (platform_provenance,verify_platform,
    verify_execution_provenance,accept_context_qualification)
from aipe_vnext_m2.production.context_qualification import (register_delegation,
    revoke_delegation,revoke_admission,retry_facts,effect_floor,delegation_publication_receipt)
from aipe_vnext_m2.gates.contracts import canonical_hash


class ContextOwnerTests(unittest.TestCase):
    def setUp(self):
        self.fx=fixtures.RoleQuestionIntegrationTests();self.fx.setUp()
        self.fx.fx.decide(self.fx.s,self.fx.a)
        self.owner_role=self.fx.implementation()
        self.owner=WorkingContext(self.fx.a.runtime)
        self.context=str(uuid.uuid4());self.path=self.fx.a.path.parent/('context-'+self.context+'.jsonl')
        self.path.write_text(json.dumps({'ordinal':1,'type':'session_meta','payload':{
            'id':self.context,'session_id':self.context,'thread_source':'agent_created_thread',
            'originator':'codex_work_desktop','cwd':str(self.path.parent)}})+'\n')
        self.creation(self.context)
        self.parent=platform_provenance(self.owner_role)
        self.predecessor=self.owner_role.emit('IMPLEMENTATION_EVIDENCE','Owner predecessor observation')
        self.predecessor={k:self.predecessor[k] for k in ('ref','sha256')}
        self.delegation=register_delegation(self.owner_role,context_id=self.context,
            requested_role='IMPLEMENTATION',creation_ref=self.parent,predecessor_ref=self.predecessor,
            evidence_refs=[self.predecessor],replacement_reason='Original process lost; exact Producer continuation',
            expires_at=(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat())
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{
            'type':'CommandExecution','command':['SYNTHETIC_OWNER_PUBLICATION'],
            'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(delegation_publication_receipt(self.owner_role,self.delegation))}})
        from aipe_vnext_m2.production.validation_evidence import subject
        self.subject=subject(self.owner_role)
        self.environment=patch.dict(os.environ,{'CODEX_THREAD_ID':self.context});self.environment.start()
        self.owner.runtime._e2_live_roles={}

    def tearDown(self):self.environment.stop();self.fx.tearDown()

    def creation(self,context):
        log=self.fx.fx.log
        log.write('event_msg',{'type':'item_completed','item':{'type':'McpToolCall',
            'server':'codex_app','tool':'create_thread','status':'completed',
            'arguments':{'target':{'type':'project','projectId':'SYNTHETIC_TEST_PROJECT',
                'environment':{'type':'local'}},'prompt':'Bounded isolated synthetic context; no inherited authority.'},
            'result':{'isError':False,'content':[{'type':'text','text':json.dumps({'threadId':context,'hostId':'local'})}]}}})

    def proposal(self):
        return qualification_proposal(context_facts=_collect_test_metadata(self.path,self.context),
            fixed_subject=self.subject,requested_role='IMPLEMENTATION',delegation_ref=self.delegation,
            predecessor_ref=self.predecessor,replacement_reason='Original process lost; exact Producer continuation',
            producer_context=self.fx.a.thread_id,evidence_refs=[self.predecessor],
            isolation_ref=self.parent,owner_revision=1)

    def enter(self):
        return fresh_context_entry(self.owner,self.proposal(),envelope=self.fx.envelope(self.owner_role))

    def test_positive_original_owner_fresh_producer_and_same_legal_reuse(self):
        before=retry_facts(self.fx.outputs/'evidence')
        proposal=self.proposal();self.assertNotIn('qualified',proposal)
        assessment=accept_context_qualification(self.owner,proposal)
        facts=json.loads(Path(assessment['ref']).read_text())
        self.assertTrue(all(facts[k] for k in ('T1','T2','T3','T4','T5')))
        self.assertFalse(facts['execution_authorization']);self.assertFalse(facts['Human_approval'])
        role=self.enter();self.assertIs(role,self.enter())
        self.assertEqual('IMPLEMENTATION',role.descriptor()['role_id'])
        role.write_text('production','app.txt','bounded new source',decision_need=fixtures.local_need())
        self.assertEqual('bounded new source',(self.fx.outputs/'code/app.txt').read_text())
        self.assertEqual(before,retry_facts(self.fx.outputs/'evidence'))
        for operation in ('close_finding','declare_independent_pass','approve_requirement'):
            with self.assertRaises(AuthorityRejected):role.require_operation(operation)

    def test_proposal_and_caller_flags_never_create_authority(self):
        proposal=self.proposal();proposal['qualified']=True
        with self.assertRaisesRegex(AuthorityRejected,'TYPED_PROPOSAL'):
            accept_context_qualification(self.owner,proposal)
        state=self.owner.load();state['e2_context_delegations']={}
        with self.assertRaisesRegex(ValueError,'CONTEXT_DELEGATION_OWNER_REQUIRED'):self.owner.save(state)

    def test_each_required_identity_scope_lineage_and_isolation_input(self):
        cases=[('identity',lambda p:p['context_facts'].update(context_id=str(uuid.uuid4()))),
            ('subject',lambda p:p['fixed_subject'].update(artifact_identity='foreign')),
            ('Candidate',lambda p:p['fixed_subject']['candidate_ref'].update(candidate_hash='foreign')),
            ('delegation',lambda p:p.update(delegation_ref=self.predecessor)),
            ('isolation',lambda p:p.update(isolation_ref=None)),
            ('replacement',lambda p:p.update(predecessor_ref=self.delegation)),
            ('evidence',lambda p:p.update(evidence_refs=[])),
            ('revision',lambda p:p.update(owner_revision=0)),
            ('role',lambda p:p.update(requested_role='AUDIT'))]
        for name,change in cases:
            with self.subTest(name=name):
                proposal=deepcopy(self.proposal());change(proposal)
                with self.assertRaises((AuthorityRejected,FileNotFoundError)):
                    accept_context_qualification(self.owner,proposal)
        self.assertEqual([],self.owner.load()['e2_context_delegations'][canonical_hash(self.delegation)]['assessments'])

    def test_default_deny_and_Human_origin_remain_unchanged(self):
        from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
        role=self.enter();proof=platform_provenance(role)
        verify_execution_provenance(proof,context_owner=self.owner)
        with self.assertRaisesRegex(AuthorityRejected,'OPT_IN_CONTEXT_OWNER_REQUIRED'):
            verify_execution_provenance(proof)
        with self.assertRaisesRegex(AuthorityRejected,'PLATFORM_CONTEXT_NOT_VERIFIED'):verify_platform(proof)
        with self.assertRaisesRegex(ValueError,'CODEX_USER_TASK_PROVENANCE_REQUIRED'):
            CodexHumanDecisionAdapter._for_test(self.owner.runtime,self.path,self.context)

    def test_role_revoke_and_context_change_block_previously_issued_action(self):
        role=self.enter();revoke_admission(role)
        with self.assertRaisesRegex(AuthorityRejected,'REVOKED'):role._fresh()
        with self.assertRaises(AuthorityRejected):role.write_text('production','app.txt','forbidden',decision_need=fixtures.local_need())
        self.assertFalse((self.fx.outputs/'code/app.txt').exists())

    def test_delegation_revoke_blocks_issuance_and_relation_consumption(self):
        role=self.enter();proof=platform_provenance(role)
        # Only the original delegating owner can revoke, not the replacement context.
        with patch.dict(os.environ,{'CODEX_THREAD_ID':self.fx.a.thread_id}):
            revoke_delegation(self.owner_role,self.delegation)
        with self.assertRaisesRegex(AuthorityRejected,'REVOKED'):role._fresh()
        with self.assertRaisesRegex(AuthorityRejected,'REVOKED'):
            verify_execution_provenance(proof,context_owner=self.owner)

    def test_subject_and_source_drift_block_without_write(self):
        role=self.enter();(self.fx.outputs/'code').mkdir(exist_ok=True)
        (self.fx.outputs/'code/foreign.txt').write_text('external drift')
        with self.assertRaisesRegex(AuthorityRejected,'SUBJECT_MISMATCH'):role._fresh()
        with self.assertRaises(AuthorityRejected):role.write_text('production','app.txt','forbidden',decision_need=fixtures.local_need())
        self.assertFalse((self.fx.outputs/'code/app.txt').exists())

    def test_wrong_context_and_expired_owner_window_block(self):
        role=self.enter()
        with patch.dict(os.environ,{'CODEX_THREAD_ID':str(uuid.uuid4())}):
            with self.assertRaisesRegex(AuthorityRejected,'CURRENT_EXECUTION_CHANGED'):role._fresh()
        from aipe_vnext_m2.production import context_qualification as owner_module
        class LaterClock:
            fromisoformat=staticmethod(datetime.fromisoformat)
            @staticmethod
            def now(tz):return datetime.now(tz)+timedelta(hours=1)
        with patch.object(owner_module,'datetime',LaterClock):
            with self.assertRaisesRegex(AuthorityRejected,'STALE'):role._fresh()

    def test_assessment_cannot_register_caller_admission(self):
        from types import SimpleNamespace
        from aipe_vnext_m2.production.context_qualification import _register_issued_admission
        assessment=accept_context_qualification(self.owner,self.proposal())
        counterfeit=SimpleNamespace(_working=self.owner,descriptor=lambda:{
            'context_admission':{'assessment_ref':assessment,'admission_id':'caller-id'}})
        with self.assertRaisesRegex(AuthorityRejected,'ORIGINAL_ISSUED_ROLE_REQUIRED'):
            _register_issued_admission(counterfeit)
        self.assertEqual({},self.owner.load()['e2_context_delegations'][canonical_hash(self.delegation)]['admissions'])

    def test_public_hash_without_original_publication_does_not_qualify(self):
        lines=self.fx.fx.log.path.read_text().splitlines(keepends=True)
        row=json.loads(lines[-1]);row['payload']['item']['exit_code']=1
        self.fx.fx.log.path.write_text(''.join(lines[:-1])+json.dumps(row)+'\n')
        with self.assertRaisesRegex(AuthorityRejected,'ORIGINAL_PUBLICATION_NOT_PROVEN'):
            accept_context_qualification(self.owner,self.proposal())

    def test_inherited_role_and_mixed_platform_classes_do_not_qualify(self):
        self.owner.runtime._e2_live_roles={str(self.fx.outputs/'code'):self.owner_role}
        with self.assertRaisesRegex(AuthorityRejected,'INHERITED_LIVE_ROLE'):
            accept_context_qualification(self.owner,self.proposal())
        self.owner.runtime._e2_live_roles={}
        proposal=self.proposal();proposal['context_facts']['synthetic']=False
        with self.assertRaises((AuthorityRejected,ValueError)):
            accept_context_qualification(self.owner,proposal)

    def test_old_artifact_cannot_be_registered_as_current_predecessor(self):
        (self.fx.outputs/'code').mkdir(exist_ok=True)
        (self.fx.outputs/'code/foreign.txt').write_text('new current subject')
        with patch.dict(os.environ,{'CODEX_THREAD_ID':self.fx.a.thread_id}):
            with self.assertRaisesRegex(AuthorityRejected,'PREDECESSOR_ARTIFACT'):
                register_delegation(self.owner_role,context_id=self.context,
                    requested_role='IMPLEMENTATION',creation_ref=self.parent,
                    predecessor_ref=self.predecessor,evidence_refs=[self.predecessor],
                    replacement_reason='Reject stale artifact',
                    expires_at=(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat())

    def test_pending_original_reservation_blocks_dependent_write_and_reentry(self):
        from aipe_vnext_m2.production.validation_recovery import reserve_attempt,CONTINUITY_PROFILE
        from aipe_vnext_m2.production.validation_evidence import pin
        role=self.enter();contract=self.fx.outputs/'pending-contract.json';contract.write_text('{"expected":1}')
        reservation=reserve_attempt(self.fx.outputs/'evidence',{'operation_identity':'a'*64,
            'canonical_operation_root':'b'*64,'generation_id':'current','input_identity':'c'*64,
            'environment':{'persistence_profile':CONTINUITY_PROFILE}},
            {'subject':self.subject,'contract_ref':pin(contract)},legacy_refs=[],owner_limit=3)
        with self.assertRaisesRegex(AuthorityRejected,'RESERVED_ACTION_UNRESOLVED'):
            role.write_text('production','app.txt','forbidden',decision_need=fixtures.local_need())
        with self.assertRaisesRegex(AuthorityRejected,'RESERVED_ACTION_UNRESOLVED'):self.enter()
        self.assertFalse((self.fx.outputs/'code/app.txt').exists())
        self.assertEqual(1,json.loads(Path(reservation['ref']).read_text())['consumed_usage'])

    def test_reservation_after_classification_blocks_final_writer_commit(self):
        from aipe_vnext_m2.production.validation_recovery import reserve_attempt,CONTINUITY_PROFILE
        from aipe_vnext_m2.production.validation_evidence import pin
        role=self.enter();contract=self.fx.outputs/'late-contract.json';contract.write_text('{"expected":1}')
        original=type(role).classify;reservations=[]
        def classify_then_reserve(actor,decision):
            result=original(actor,decision)
            reservations.append(reserve_attempt(self.fx.outputs/'evidence',{'operation_identity':'d'*64,
                'canonical_operation_root':'e'*64,'generation_id':'current','input_identity':'f'*64,
                'environment':{'persistence_profile':CONTINUITY_PROFILE}},
                {'subject':self.subject,'contract_ref':pin(contract)},legacy_refs=[],owner_limit=3))
            return result
        with patch.object(type(role),'classify',classify_then_reserve):
            with self.assertRaisesRegex(AuthorityRejected,'RESERVED_ACTION_UNRESOLVED'):
                role.write_text('production','app.txt','forbidden',decision_need=fixtures.local_need())
        self.assertFalse((self.fx.outputs/'code/app.txt').exists())
        self.assertEqual(1,len(reservations));self.assertTrue(Path(reservations[0]['ref']).exists())

    def test_revocation_after_temporary_preparation_blocks_target_replace(self):
        from aipe_vnext_m2.production import role_authority
        import tempfile as owner_temp
        role=self.enter();native_mkstemp=owner_temp.mkstemp;native_fsync=os.fsync;pending=[]
        def temporary(*args,**kwargs):
            result=native_mkstemp(*args,**kwargs)
            if Path(kwargs.get('dir',''))==self.fx.outputs/'code':pending.append(result[0])
            return result
        def flush_then_revoke(fd):
            native_fsync(fd)
            if fd in pending:
                pending.remove(fd)
                active=role_authority._ACTIVE.set(None)
                try:
                    with patch.dict(os.environ,{'CODEX_THREAD_ID':self.fx.a.thread_id}):
                        revoke_delegation(self.owner_role,self.delegation)
                finally:role_authority._ACTIVE.reset(active)
        with patch.object(owner_temp,'mkstemp',temporary),patch.object(os,'fsync',flush_then_revoke):
            with self.assertRaisesRegex(AuthorityRejected,'REVOKED'):
                role.write_text('production','app.txt','forbidden',decision_need=fixtures.local_need())
        self.assertFalse((self.fx.outputs/'code/app.txt').exists())
        self.assertEqual([],list((self.fx.outputs/'code').glob('.m2-r0-*')))

    def test_typed_provenance_binds_actual_role_scope_and_owned_artifact(self):
        from aipe_vnext_m2.production.context_qualification import verify_evidence_relation
        from aipe_vnext_m2.production.validation_evidence import emit_record,owner_context_read
        role=self.enter();proof=platform_provenance(role);d=role.descriptor()
        verify_evidence_relation(proof,self.owner,producer='IMPLEMENTATION',scope=d['authority_scope'],
            evidence_subject=self.subject)
        for producer in ('VALIDATION','AUDIT'):
            with self.assertRaisesRegex(AuthorityRejected,'CONTEXT_PRODUCER_MISMATCH'):
                verify_evidence_relation(proof,self.owner,producer=producer,scope=d['authority_scope'],evidence_subject=self.subject)
        with self.assertRaisesRegex(AuthorityRejected,'CONTEXT_PRODUCER_MISMATCH'):
            verify_evidence_relation(proof,self.owner,producer='IMPLEMENTATION',scope='foreign',evidence_subject=self.subject)
        foreign=deepcopy(self.subject);foreign['candidate_ref']['candidate_hash']='foreign'
        with self.assertRaisesRegex(AuthorityRejected,'CONTEXT_SUBJECT_MISMATCH'):
            verify_evidence_relation(proof,self.owner,producer='IMPLEMENTATION',scope=d['authority_scope'],evidence_subject=foreign)
        # The original legacy emitter must keep user default-deny even when an
        # opt-in reader owner is present in the ambient consumer context.
        previous=self.owner_role.emit('IMPLEMENTATION_EVIDENCE','Legacy issuer input')
        legacy=self.owner_role.handoff('VALIDATION',evidence_refs=[previous])
        with owner_context_read(self.owner):
            with self.assertRaisesRegex(AuthorityRejected,'LEGACY_EMITTER_CANNOT_USE_TYPED_PROVENANCE'):
                emit_record(legacy,'VALIDATION_RESULT',{},provenance=proof)
        role.write_text('production','app.txt','legal owned descendant',decision_need=fixtures.local_need())
        from aipe_vnext_m2.production.validation_evidence import subject
        verify_evidence_relation(proof,self.owner,producer='IMPLEMENTATION',scope=d['authority_scope'],evidence_subject=subject(role))


class FixedPublicationContractTests(unittest.TestCase):
    def test_fixed_tool_and_full_invocation_require_original_registration(self):
        from aipe_vnext_m2.production.context_qualification import _publication_controller
        from aipe_vnext_m2.production.validation_evidence import pin
        source=Path(__file__).resolve().parents[4]/'batch_b_real_host.py'
        controller={'source_ref':pin(source),'cwd':str(source.parent),
            'command':['/bin/zsh','-lc',shlex.join([sys.executable,'-B',str(source),'start-owner'])]}
        with tempfile.TemporaryDirectory() as temporary:
            contract=Path(temporary)/'ownership.json'
            contract.write_text(json.dumps({'schema_version':'AIPE_VALIDATION_OWNERSHIP_V1',
                'context_publication_controllers':[controller]}))
            facts={'ownership_contract_refs':[pin(contract)]}
            self.assertEqual(controller,_publication_controller(facts,controller))
            for label,change in [('cwd',lambda c:c.update(cwd=str(source.parent.parent))),
                ('launcher',lambda c:c['command'].__setitem__(0,'/bin/bash')),
                ('interpreter',lambda c:c['command'].__setitem__(2,shlex.join(['/other/python','-B',str(source),'start-owner']))),
                ('action',lambda c:c['command'].__setitem__(2,shlex.join([sys.executable,'-B',str(source),'print-receipt']))),
                ('pin',lambda c:c['source_ref'].update(sha256='0'*64))]:
                altered=deepcopy(controller);change(altered)
                with self.subTest(label=label),self.assertRaises(AuthorityRejected):_publication_controller(facts,altered)
            with self.assertRaisesRegex(AuthorityRejected,'PROTECTED_PUBLICATION_CONTRACT'):
                _publication_controller({'ownership_contract_refs':[]},controller)


if __name__=='__main__':unittest.main()
