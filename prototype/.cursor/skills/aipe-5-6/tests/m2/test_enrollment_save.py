"""Owner save-boundary mechanism controls, not real Host qualification evidence."""
from contextlib import contextmanager,nullcontext
from datetime import datetime,timedelta,timezone
import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
SOURCE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(SOURCE/'scripts/lib'))
from aipe_vnext_m2.production import context_qualification as owner,role_authority as issuer,progression
from aipe_vnext_m2.production import binding_continuity as c
from aipe_vnext_m2.production.validation_evidence import pin
from aipe_vnext_m2.kernel import protected_paths,commit_fence

class EnrollmentSaveMechanismTests(unittest.TestCase):
    def setUp(self):
        self.local=tempfile.TemporaryDirectory(prefix='isolated-enrollment-mechanism-');self.addCleanup(self.local.cleanup)
        self.path=Path(self.local.name).resolve()/'working.json';self.path.write_text('{"original":"bytes"}')
        self.working=object.__new__(progression.WorkingContext)
        self.working.path=self.path;self.working.runtime=SimpleNamespace(binding_continuity_ref=None)
        self.actor=issuer.RoleExecution('','',self.working)
        self.delta={'exact':'local-original-owner-delta'}
        self.pending={'role':self.actor,'owner':self.working,'kind':'producer','source_ref':{'ref':'isolated'},
            'previous_ref':pin(self.path),'delta_text':issuer.wire(self.delta)}
    @contextmanager
    def pending_scope(self):
        token=owner._ENROLLMENT_COMMIT.set(self.pending)
        try:yield
        finally:owner._ENROLLMENT_COMMIT.reset(token)
    def test_public_producer_entry_holds_original_lock_through_save(self):
        self.working.runtime.binding_continuity_ref={'ref':'unexecuted-mechanism-only'}
        sequence=[];held=[]
        @contextmanager
        def lock(runtime):
            self.assertIs(runtime,self.working.runtime);held.append(True);sequence.append('lock')
            try:yield
            finally:held.pop();sequence.append('unlock')
        def read(role,operation,*args):
            self.assertEqual([True],held);sequence.append('read');return self.delta
        def save(working,state):
            self.assertEqual([True],held);self.assertIs(working,self.working)
            self.assertEqual(self.delta,state);sequence.append('save')
            pending=owner._ENROLLMENT_COMMIT.get();self.assertIs(self.actor,pending['role'])
            self.assertEqual(pin(self.path),pending['previous_ref'])
        with patch.object(c,'writer_lock',lock),patch.object(issuer.RoleExecution,'_run_emission_read',read),patch.object(owner,'_save',save):
            owner.record_producer_publication(self.actor,{'ref':'isolated'})
        self.assertEqual(['lock','read','save','unlock'],sequence);self.assertIsNone(owner._ENROLLMENT_COMMIT.get())
    def test_preimage_drift_during_preparation_never_calls_save(self):
        self.working.runtime.binding_continuity_ref={'ref':'unexecuted-mechanism-only'}
        def read(role,operation,*args):self.path.write_text('{"changed":"revision"}');return self.delta
        with patch.object(c,'writer_lock',return_value=nullcontext()),patch.object(issuer.RoleExecution,'_run_emission_read',read),patch.object(owner,'_save') as save:
            with self.assertRaisesRegex(issuer.AuthorityRejected,'CAS_CHANGED'):
                owner.record_producer_publication(self.actor,{'ref':'isolated'})
            save.assert_not_called()
        self.assertIsNone(owner._ENROLLMENT_COMMIT.get())
    def test_delta_mismatch_rejected_before_source_reader(self):
        with self.pending_scope(),patch.object(owner,'_producer_publication_facts') as reader:
            with self.assertRaisesRegex(issuer.AuthorityRejected,'DELTA_CHANGED'):
                owner._verify_enrollment_source(self.actor,{'wrong':'delta'})
            reader.assert_not_called()
    def test_preimage_revision_and_revocation_drift_rejected(self):
        for drift in ({'revision':2},{'revoked_admissions':['original']}):
            with self.subTest(drift=drift):
                self.path.write_text('{"original":"bytes"}');self.pending['previous_ref']=pin(self.path)
                self.path.write_text(json.dumps(drift));changed=self.path.read_bytes()
                with self.pending_scope(),patch.object(owner,'_producer_publication_facts') as reader:
                    with self.assertRaisesRegex(issuer.AuthorityRejected,'CAS_CHANGED'):
                        owner._verify_enrollment_source(self.actor,self.delta)
                    reader.assert_not_called()
                self.assertEqual(changed,self.path.read_bytes())
    def test_recomputed_original_delta_must_be_exact(self):
        with self.pending_scope(),patch.object(owner,'_producer_publication_facts',return_value={'different':'current'}):
            with self.assertRaisesRegex(issuer.AuthorityRejected,'DELTA_CHANGED'):
                owner._verify_enrollment_source(self.actor,self.delta)
    def test_wrong_current_actor_and_owner_rejected(self):
        other=issuer.RoleExecution('','',self.working)
        with self.pending_scope(),patch.object(owner,'_producer_publication_facts') as reader:
            with self.assertRaisesRegex(issuer.AuthorityRejected,'DELTA_CHANGED'):
                owner._verify_enrollment_source(other,self.delta)
            self.pending['owner']=object()
            with self.assertRaisesRegex(issuer.AuthorityRejected,'DELTA_CHANGED'):
                owner._verify_enrollment_source(self.actor,self.delta)
            reader.assert_not_called()
    def save_with_read(self,read):
        with self.pending_scope(),patch.object(issuer.RoleExecution,'_run_emission_read',read):
            self.working._save_enrollment_locked(self.delta)
    def test_guarded_writer_rechecks_actual_temporary_before_replace(self):
        calls=[];original=self.path.read_bytes()
        def read(role,operation,*args):
            calls.append(operation.__func__.__name__)
            if operation.__func__.__name__=='_prepare_enrollment_save':return self.delta
            temporary=protected_paths._PREPARED_TEMPORARY.get()
            self.assertEqual(original,self.path.read_bytes());self.assertIsNotNone(temporary)
            self.assertEqual(args[0],temporary.read_text());self.assertTrue(commit_fence._FINAL.get())
        self.save_with_read(read)
        self.assertEqual(['_prepare_enrollment_save','_verify_enrollment_save_image'],calls)
        self.assertEqual(self.delta,json.loads(self.path.read_text()))
    def test_final_expiry_rejection_preserves_preimage(self):
        original=self.path.read_bytes()
        def read(role,operation,*args):
            if operation.__func__.__name__=='_prepare_enrollment_save':return self.delta
            owner._expiry((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat())
        with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_BLOCKED:STALE'):
            self.save_with_read(read)
        self.assertEqual(original,self.path.read_bytes());self.assertEqual([],list(self.path.parent.glob('.m2-*')))
    def test_nested_save_during_final_check_fails_closed(self):
        original=self.path.read_bytes()
        def read(role,operation,*args):
            if operation.__func__.__name__=='_prepare_enrollment_save':return self.delta
            protected_paths.ShadowWriter(self.path.parent,protected_paths.PathWritePolicy.create((self.path.parent,),())).write_text(Path('nested.json'),'{}')
        with self.assertRaisesRegex(PermissionError,'REENTRANT_STATE_MUTATION'):
            self.save_with_read(read)
        self.assertEqual(original,self.path.read_bytes());self.assertFalse((self.path.parent/'nested.json').exists())
    def test_save_exception_restores_active_scope(self):
        sentinel=object();token=issuer._ACTIVE.set(sentinel)
        def read(role,operation,*args):
            if operation.__func__.__name__=='_prepare_enrollment_save':return self.delta
            raise RuntimeError('isolated final failure')
        try:
            with self.assertRaisesRegex(RuntimeError,'isolated final failure'):self.save_with_read(read)
            self.assertIs(sentinel,issuer._ACTIVE.get())
        finally:issuer._ACTIVE.reset(token)
    def test_noncontinuity_producer_preserves_original_owner_save_branch(self):
        calls=[]
        def facts(role,ref):
            self.assertIsNone(owner._ENROLLMENT_COMMIT.get());calls.append('original-facts');return self.delta
        def save(working,state):
            self.assertIsNone(owner._ENROLLMENT_COMMIT.get());calls.append('original-save')
            self.assertIs(self.working,working);self.assertEqual(self.delta,state)
        with patch.object(owner,'_producer_publication_facts',facts),patch.object(owner,'_save',save), \
                patch.object(owner,'_save_enrollment') as new_path:
            owner.record_producer_publication(self.actor,{'ref':'isolated'})
            new_path.assert_not_called()
        self.assertEqual(['original-facts','original-save'],calls)
    def test_actual_temporary_tamper_rejected_by_exact_owner_image(self):
        temporary=self.path.parent/'.m2-test-exact-image';temporary.write_text('tampered')
        self.pending['prepared_text']='original-text'
        token=protected_paths._PREPARED_TEMPORARY.set(temporary)
        try:
            with self.pending_scope(),patch.object(issuer.RoleExecution,'_prepare_enrollment_save') as read:
                with self.assertRaisesRegex(issuer.AuthorityRejected,'IMAGE_CHANGED'):
                    self.actor._verify_enrollment_save_image('original-text')
                read.assert_not_called()
        finally:protected_paths._PREPARED_TEMPORARY.reset(token)
    def test_wrong_temporary_parent_rejected(self):
        other=self.path.parent/'other';other.mkdir();temporary=other/'.m2-test';temporary.write_text('image')
        self.pending['prepared_text']='image';token=protected_paths._PREPARED_TEMPORARY.set(temporary)
        try:
            with self.pending_scope(),patch.object(issuer.RoleExecution,'_prepare_enrollment_save') as read:
                with self.assertRaisesRegex(issuer.AuthorityRejected,'IMAGE_REQUIRED'):
                    self.actor._verify_enrollment_save_image('image')
                read.assert_not_called()
        finally:protected_paths._PREPARED_TEMPORARY.reset(token)
    def test_recomputed_save_image_must_equal_fixed_serialization(self):
        text='original-text';temporary=self.path.parent/'.m2-test';temporary.write_text(text)
        self.pending['prepared_text']=text;token=protected_paths._PREPARED_TEMPORARY.set(temporary)
        try:
            with self.pending_scope(),patch.object(issuer.RoleExecution,'_prepare_enrollment_save',return_value={'different':'delta'}):
                with self.assertRaisesRegex(issuer.AuthorityRejected,'DELTA_CHANGED'):
                    self.actor._verify_enrollment_save_image(text)
        finally:protected_paths._PREPARED_TEMPORARY.reset(token)
