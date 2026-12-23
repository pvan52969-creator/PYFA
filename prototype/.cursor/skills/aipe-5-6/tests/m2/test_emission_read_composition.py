"""Isolated controls; no current Host qualification or production authority."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib,inspect,json,os,secrets,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
SOURCE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(SOURCE/'scripts/lib'))
from aipe_vnext_m2.production import context_qualification as owner,codex_decision
from aipe_vnext_m2.production import role_authority as issuer
from aipe_vnext_m2.production import binding_continuity as continuity
from aipe_vnext_m2.production.validation_evidence import pin
from aipe_vnext_m2.gates.contracts import canonical_hash

class EvidenceRelationCompositionMechanismTests(unittest.TestCase):
    """Verifier call-count/fault mechanisms; mocked assessments are never proof."""
    def setUp(self):
        self.ref={'ref':'/isolated/assessment','sha256':'0'*64}
        self.f={'context_id':'isolated','actual_origin':'agent_created_thread','synthetic':True,
                'source':{'path':'/isolated/context','prefix_bytes':0}}
        self.scope={'bounded':'only'};self.subject={'project_ref':{'id':'p'},'candidate_ref':{'id':'c'},'artifact_identity':'a'}
        self.body={'requested_role':'CORRECTIVE','fixed_subject':self.subject,'source_facts':{'subject_files':{}}}
        self.record={'admissions':{'new':{'assessment_ref':self.ref,'role_id':'CORRECTIVE',
            'context_id':'isolated','authority_scope':self.scope}},'revoked_admissions':[]}
        self.value={'source':owner.RELATION,'assessment_ref':self.ref,'thread_id':'isolated',
            'actual_origin':'agent_created_thread','synthetic':True,'path':'/isolated/context',
            'requested_role':'CORRECTIVE','admission_id':'new','prefix_bytes':0,
            'prefix_sha256':hashlib.sha256(b'').hexdigest()}
        self.working=object()
    def invoke(self,*,framed=False,after_prefix=None,producer='CORRECTIVE',scope=None,subject=None):
        def assessment(*args,**kwargs):return deepcopy(self.body),{'context_facts':deepcopy(self.f)},deepcopy(self.record)
        def records(path):
            if after_prefix:after_prefix()
            return b'',[]
        with patch.object(owner,'verify_assessment',side_effect=assessment) as calls,             patch.object(codex_decision,'_records',side_effect=records),             patch.object(continuity,'_fixed_emission_read_owner',return_value=framed):
            result=owner.verify_evidence_relation(self.value,self.working,producer=producer,
                scope=self.scope if scope is None else scope,evidence_subject=self.subject if subject is None else subject)
            return result,calls.call_count
    def test_general_relation_rechecks_after_prefix(self):
        result,count=self.invoke();self.assertIs(result,self.value);self.assertEqual(2,count)
    def test_exact_fenced_relation_single_assessment(self):
        result,count=self.invoke(framed=True);self.assertIs(result,self.value);self.assertEqual(1,count)
    def test_general_post_prefix_revocation_rejected(self):
        with self.assertRaisesRegex(issuer.AuthorityRejected,'EXECUTION_RELATION_MISMATCH'):
            self.invoke(after_prefix=lambda:self.record['revoked_admissions'].append('new'))
    def test_general_post_prefix_admission_changed_rejected(self):
        def drift():self.record['admissions']['new']['assessment_ref']={'ref':'/other','sha256':'1'*64}
        with self.assertRaisesRegex(issuer.AuthorityRejected,'EXECUTION_RELATION_MISMATCH'):self.invoke(after_prefix=drift)
    def test_exact_fenced_scope_and_subject_still_checked(self):
        for changes,reason in (({'producer':'AUDIT'},'PRODUCER_MISMATCH'),
                ({'scope':{'bounded':'other'}},'PRODUCER_MISMATCH'),
                ({'subject':{**self.subject,'candidate_ref':{'id':'other'}}},'SUBJECT_MISMATCH'),
                ({'subject':{**self.subject,'artifact_identity':'other'}},'ARTIFACT_MISMATCH')):
            with self.subTest(changes=changes),self.assertRaisesRegex(issuer.AuthorityRejected,reason):
                self.invoke(framed=True,**changes)
    def test_public_relation_api_remains_original_value(self):
        with patch.object(owner,'verify_assessment',return_value=(self.body,{'context_facts':self.f},self.record)),                patch.object(codex_decision,'_records',return_value=(b'',[])):
            self.assertIs(self.value,owner.verify_relation(self.value,self.working))

from tests.m2.test_binding_continuity import PublisherControlBase,ROOT
def capture_native_fixture(test,label):
    import shutil
    target=ROOT/'evidence/BATCH_E_PUBLISHER_REENTRY_CORRECTIVE_01'/('EMISSION_NATIVE_'+label+'_'+secrets.token_hex(12))
    shutil.copytree(test.workspace.parent,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    facts={'classification':'READ_ONLY_NONAUTHORITATIVE_SNAPSHOT','original_root':str(test.workspace.parent),
        'mode':label,'authority_reuse':False,'inventory':continuity.inventory(target)}
    record=target/'CAPTURE_CLASSIFICATION.json';record.write_text(json.dumps(facts,sort_keys=True))
    print('EMISSION_NATIVE_CAPTURE '+json.dumps({'path':str(target),'capture_ref':pin(record)}),flush=True)
class NativePrefixDriftBase(PublisherControlBase):
    def run_native_prefix_drift(self,mode,*,in_emission=False):
        from aipe_vnext_m2.production.host_context import _collect_test_metadata,qualification_proposal
        current,relation=self.current_owner()
        publisher=issuer.fresh_publisher_entry(current,relation,envelope=self.envelope)
        ref,receipt=owner.publish_fresh_publisher_delegation(publisher,
            expires_at=(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat(),
            publication_controller=self.proposal['publisher_controller'])
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(receipt,sort_keys=True)}})
        body,record=owner._delegation(current,ref)
        from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
        from aipe_vnext_m2.governance.repository_bootstrap import initialize_production_runtime_repository_bootstrap
        from aipe_vnext_m2.governance.repository_binding import bind_production_runtime_repository
        from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
        from aipe_vnext_m2.production.progression import WorkingContext
        repository=current.runtime.repository;binding=resolve_active_production_quick_binding()
        rb=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repository,binding),repository)
        receiving=FormalProductGateRuntime(self.workspace,repository,rb,binding,self.proposal['candidate_id'],
            binding_continuity_ref=relation)
        receiving._codex_decision_adapter=self.fx.a.runtime._codex_decision_adapter
        self.assertFalse(getattr(receiving,'_e2_live_roles',{}))
        current=WorkingContext(receiving)
        context=self.workspace.parent/'isolated-prefix-p2.jsonl'
        context.write_text(json.dumps({'ordinal':1,'type':'session_meta','payload':{'id':self.p2,
            'session_id':self.p2,'thread_source':'agent_created_thread','originator':'codex_work_desktop',
            'cwd':str(self.workspace.parent)}})+'\n')
        with patch.dict(os.environ,{'CODEX_THREAD_ID':self.p2}):
            proposal=qualification_proposal(context_facts=_collect_test_metadata(context,self.p2),
                fixed_subject=body['fixed_subject'],requested_role=body['requested_role'],delegation_ref=ref,
                predecessor_ref=body['predecessor_ref'],replacement_reason=body['replacement_reason'],
                producer_context=body['producer_context'],evidence_refs=body['evidence_refs'],
                isolation_ref=body['creation_ref'],owner_revision=record['revision'])
            role=issuer.fresh_context_entry(current,proposal,envelope=self.envelope)
            proof=owner.execution_relation(role);retry=owner.retry_facts(self.fx.outputs/'evidence')
            original=codex_decision._records;reached=[];actions=[]
            before_files=set((self.fx.outputs/'evidence/CORRECTIVE').glob('*.json'))
            def records(path):
                raw,rows=original(path)
                caller=inspect.currentframe().f_back.f_code.co_name
                frame=continuity._fixed_emission_read_owner(current)
                if not reached and caller=='_verify_relation_facts' and Path(path)==context and frame==in_emission:
                    reached.append(True)
                    if mode=='revocation' and not in_emission:
                        owner.revoke_admission(role)
                    elif mode in {'revision','revocation'}:
                        # Explicit uncooperative test fault, not accepted owner authority.
                        state=current.load();entry=state['e2_context_delegations'][canonical_hash(ref)]
                        if mode=='revision':entry['revision']+=1
                        else:entry['revoked_admissions'].append(role.descriptor()['context_admission']['admission_id'])
                        state['working_hash']=canonical_hash({k:v for k,v in state.items() if k!='working_hash'})
                        (self.workspace/'human-decisions/working.json').write_text(json.dumps(state,sort_keys=True))
                    else:
                        source=Path(self.proposal['new_binding']['skill_root'])
                        self.assertEqual(source,self.workspace.parent/'corrected-source')
                        target=source/'scripts/lib/aipe_vnext_m2/production/quick.py'
                        with target.open('a') as stream:stream.write('\n# isolated negative source drift\n')
                return raw,rows
            original_validate=issuer.RoleExecution.validate
            def counted_validate(*args,**kwargs):
                actions.append(True);return original_validate(*args,**kwargs)
            with patch.object(codex_decision,'_records',records),\
                    patch.object(issuer.RoleExecution,'validate',counted_validate):
                rejection=ValueError if mode=='source' and not in_emission else issuer.AuthorityRejected
                with self.assertRaises(rejection) as rejected:
                    if in_emission:role.emit('CORRECTIVE_EVIDENCE','Isolated current prefix drift')
                    else:owner.verify_evidence_relation(proof,current,producer='CORRECTIVE',
                        scope=role.descriptor()['authority_scope'],evidence_subject=body['fixed_subject'])
            self.assertEqual([True],reached);self.assertEqual([],actions)
            expected=('HISTORY_FRAME_INPUT_CHANGED' if in_emission else
                {'revocation':'EXECUTION_RELATION_MISMATCH','revision':'UNREGISTERED_OR_STALE_ASSESSMENT',
                 'source':'PRODUCTION_QUICK_BINDING_RECORD_STALE'}[mode])
            self.assertIn(expected,str(rejected.exception))
            self.assertEqual('0',(self.workspace/'e2-owned/code/app.txt').read_text())
            self.assertEqual(retry,owner.retry_facts(self.fx.outputs/'evidence'))
            self.assertEqual(self.old_ref,pin(Path(self.old_ref['ref'])))
            self.assertEqual(before_files,set((self.fx.outputs/'evidence/CORRECTIVE').glob('*.json')))
            facts={'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE','mode':mode,
                'in_emission_frame':in_emission,'diagnostic':str(rejected.exception),'prefix_fault_count':len(reached),
                'action_count':len(actions),'retry_usage_unchanged':True,'old_delegation_unchanged':True,
                'new_evidence_linked':False,'fresh_delegation_ref':ref}
            report=self.workspace.parent/('native-prefix-'+mode+('-frame' if in_emission else '')+'.json')
            report.write_text(json.dumps(facts,sort_keys=True))
            print('ACTUAL_PREFIX_DRIFT_REJECTION '+json.dumps(facts,sort_keys=True),flush=True)
            capture_native_fixture(self,mode+('-frame' if in_emission else '-general'))

class NativePrefixRevocationTests(NativePrefixDriftBase):
    def test_original_general_reader_prefix_owner_revoke_denies(self):self.run_native_prefix_drift('revocation')
class NativePrefixRevisionTests(NativePrefixDriftBase):
    def test_original_general_reader_prefix_owner_revision_denies(self):self.run_native_prefix_drift('revision')
class NativePrefixSourceTests(NativePrefixDriftBase):
    def test_original_general_reader_prefix_source_drift_denies(self):self.run_native_prefix_drift('source')
class NativeEmissionPrefixRevocationTests(NativePrefixDriftBase):
    def test_original_emission_frame_prefix_revocation_denies(self):self.run_native_prefix_drift('revocation',in_emission=True)
class NativeEmissionPrefixRevisionTests(NativePrefixDriftBase):
    def test_original_emission_frame_prefix_revision_denies(self):self.run_native_prefix_drift('revision',in_emission=True)
class NativeEmissionPrefixSourceTests(NativePrefixDriftBase):
    def test_original_emission_frame_prefix_source_denies(self):self.run_native_prefix_drift('source',in_emission=True)

from tests.m2 import test_history_read_frame as history_tests
class FixedImageFrameMechanismTests(unittest.TestCase):
    """Mocked owner composition probes only; no issuer/admission facts."""
    setUp=history_tests.HistoryFrameMechanismTests.setUp
    ref=history_tests.HistoryFrameMechanismTests.ref
    relation=history_tests.HistoryFrameMechanismTests.relation
    save_state=history_tests.HistoryFrameMechanismTests.save_state
    def role(self,working=None):
        return issuer.RoleExecution('', '', working or SimpleNamespace(runtime=SimpleNamespace(binding_continuity_ref=None)))
    def descriptor(self,**extra):return {'role_id':'CORRECTIVE',**extra}
    def invoke_frame(self,image):
        actor=self.role();reference=self.relation();actor._working.runtime.binding_continuity_ref=reference
        with patch.object(issuer.RoleExecution,'descriptor',return_value=self.descriptor()),             patch.object(issuer.RoleExecution,'_verify_emission_image',image),             patch.object(owner,'_final_historical_read_currentness') as final:
            result=continuity._run_historical_read(self.proposal,actor._verify_emission_image)
            self.assertEqual(1,final.call_count)
            return result
    def test_fixed_image_single_historical_audit_per_composition(self):
        calls=[]
        def audit(_):calls.append(True);return {'historical_fact_only':True}
        def image(role):
            first=continuity.historical_owner_audit(self.proposal)
            second=continuity.historical_owner_audit(self.proposal)
            self.assertEqual(first,second)
            self.assertTrue(continuity._fixed_emission_read_owner(role._working))
            return first
        with patch.object(continuity,'_historical_owner_audit',audit):self.invoke_frame(image)
        self.assertEqual(1,len(calls));self.assertIsNone(continuity._HISTORY_FRAME.get())
    def test_fixed_image_nested_same_actor_fresh_and_cleanup(self):
        calls=[]
        def fresh(role):calls.append(True);return {'fresh_each_call':True}
        def image(role):
            for _ in range(2):continuity._run_historical_read(self.proposal,role._fresh_owner)
            self.assertFalse(continuity._HISTORY_FRAME.get()['actor_fresh_active'])
        with patch.object(issuer.RoleExecution,'_fresh_owner',fresh):self.invoke_frame(image)
        self.assertEqual(2,len(calls));self.assertIsNone(continuity._HISTORY_FRAME.get())
    def test_fixed_image_wrong_actor_and_nested_image_reject(self):
        def fresh(role):return {}
        def image(role):
            for operation in (self.role()._fresh_owner,role._verify_emission_image):
                with self.assertRaisesRegex(issuer.AuthorityRejected,'REENTRY_OR_SCOPE_INVALID'):
                    continuity._run_historical_read(self.proposal,operation)
        with patch.object(issuer.RoleExecution,'_fresh_owner',fresh):self.invoke_frame(image)
    def test_fixed_image_fresh_recursion_rejects(self):
        def fresh(role):
            with self.assertRaisesRegex(issuer.AuthorityRejected,'REENTRY_OR_SCOPE_INVALID'):
                continuity._run_historical_read(self.proposal,role._fresh_owner)
        def image(role):continuity._run_historical_read(self.proposal,role._fresh_owner)
        with patch.object(issuer.RoleExecution,'_fresh_owner',fresh):self.invoke_frame(image)
    def test_fixed_image_wrong_context_and_fork_key_reject(self):
        def fresh(role):return {}
        def image(role):
            with patch.dict(os.environ,{'CODEX_THREAD_ID':'other'}):
                self.assertFalse(continuity._fixed_emission_read_owner(role._working))
                with self.assertRaisesRegex(issuer.AuthorityRejected,'REENTRY_OR_SCOPE_INVALID'):
                    continuity._run_historical_read(self.proposal,role._fresh_owner)
            with patch.object(continuity.os,'getpid',return_value=os.getpid()+1):
                self.assertFalse(continuity._fixed_emission_read_owner(role._working))
                with self.assertRaisesRegex(issuer.AuthorityRejected,'REENTRY_OR_SCOPE_INVALID'):
                    continuity._run_historical_read(self.proposal,role._fresh_owner)
        with patch.object(issuer.RoleExecution,'_fresh_owner',fresh):self.invoke_frame(image)
    def test_fixed_image_exception_and_nested_fresh_cleanup(self):
        def fresh(role):raise ValueError('mechanism failure')
        def image(role):
            with self.assertRaisesRegex(ValueError,'mechanism failure'):
                continuity._run_historical_read(self.proposal,role._fresh_owner)
            self.assertFalse(continuity._HISTORY_FRAME.get()['actor_fresh_active'])
            raise RuntimeError('outer mechanism failure')
        with patch.object(issuer.RoleExecution,'_fresh_owner',fresh),self.assertRaisesRegex(RuntimeError,'outer mechanism failure'):
            self.invoke_frame(image)
        self.assertIsNone(continuity._HISTORY_FRAME.get())
    def test_fixed_image_effect_guard_and_wrong_owner(self):
        def image(role):
            self.assertFalse(continuity._fixed_emission_read_owner(object()))
            with self.assertRaisesRegex(issuer.AuthorityRejected,'CANNOT_PUBLISH_ISSUE_OR_ACT'):
                continuity._require_no_history_frame_effect()
        self.invoke_frame(image)
    def test_fixed_image_predicate_flags_cannot_be_weakened(self):
        cases=[({'context_admission':{},'binding_continuity_ref':{}},'plain',True,False,False),
            ({'context_admission':{'id':'new'},'binding_continuity_ref':{'ref':'exact'}},'plain',False,False,False),
            ({'context_admission':{'id':'new'}},json.dumps({'schema_version':'AIPE_VALIDATION_EVIDENCE_V1'}),False,False,False),
            ({},'plain',False,False,False)]
        role=self.role()
        for extra,claim,context,qualification,guarded in cases:
            row={'claim':claim}
            if not extra:row['current_interaction']=True
            with self.subTest(extra=extra),patch.object(issuer.RoleExecution,'descriptor',return_value=self.descriptor(**extra)),                    patch.object(issuer.RoleExecution,'_fresh') as fresh:
                with self.assertRaisesRegex(issuer.AuthorityRejected,'PREDICATE_FLAGS_CHANGED'):
                    role._verify_emission_image(json.dumps(row),row,context,qualification,guarded)
                fresh.assert_not_called()
    def test_fixed_image_legacy_unqualified_return_preserved(self):
        role=self.role();row={'claim':'legacy evidence'}
        with patch.object(issuer.RoleExecution,'descriptor',return_value=self.descriptor()),                patch.object(issuer.RoleExecution,'_fresh') as fresh:
            self.assertIsNone(role._verify_emission_image(json.dumps(row),row,False,False,False))
            fresh.assert_not_called()
    def test_fixed_image_changed_serialized_row_rejects(self):
        role=self.role();row={'claim':'original evidence'}
        with patch.object(issuer.RoleExecution,'descriptor',return_value=self.descriptor()):
            with self.assertRaisesRegex(issuer.AuthorityRejected,'ORIGINAL_EMISSION_IMAGE_CHANGED'):
                role._verify_emission_image(json.dumps({'claim':'different evidence'}),row,False,False,False)

class NativeShortClaimExpiryTests(PublisherControlBase):
    def test_original_short_claim_expiry_after_last_scan_denies(self):
        current,relation=self.current_owner()
        publisher=issuer.fresh_publisher_entry(current,relation,envelope=self.envelope)
        expiry=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        parent=continuity.read(publisher.descriptor()['publisher_admission']['assessment_ref'])
        self.assertLess(datetime.fromisoformat(expiry),datetime.fromisoformat(parent['expires_at']))
        original=continuity._history_fingerprint;reached=[]
        class AfterClaim(datetime):
            @classmethod
            def now(cls,tz=None):return datetime.fromisoformat(expiry)+timedelta(seconds=1)
        clock=patch.object(owner,'datetime',AfterClaim);self.addCleanup(clock.stop)
        def scan(p):
            result=original(p);frame=continuity._HISTORY_FRAME.get()
            if (not reached and continuity._fixed_emission_read_owner(current) and
                inspect.currentframe().f_back.f_code.co_name=='_run_historical_read' and
                getattr(inspect.currentframe().f_back.f_locals.get('operation'),'__func__',None) is
                    issuer.RoleExecution._verify_emission_image and not frame['actor_fresh_active']):
                reached.append(True);clock.start()
            return result
        before=set((self.fx.outputs/'evidence/CORRECTIVE').glob('*.json'))
        retry=owner.retry_facts(self.fx.outputs/'evidence')
        with patch.object(continuity,'_history_fingerprint',scan):
            with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_BLOCKED:STALE'):
                owner.publish_fresh_publisher_delegation(publisher,expires_at=expiry,
                    publication_controller=self.proposal['publisher_controller'])
        self.assertEqual([True],reached)
        self.assertEqual(before,set((self.fx.outputs/'evidence/CORRECTIVE').glob('*.json')))
        self.assertEqual(retry,owner.retry_facts(self.fx.outputs/'evidence'))
        self.assertEqual(self.old_ref,pin(Path(self.old_ref['ref'])))
        capture_native_fixture(self,'short-claim-expiry')
        print('ACTUAL_SHORT_CLAIM_EXPIRY_REJECTED_AFTER_FINAL_SCAN',flush=True)
