"""Isolated mechanism controls; mocked predicates never establish authority."""
import os,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
SOURCE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(SOURCE/'scripts/lib'))
from tests.m2 import test_history_read_frame as history
from aipe_vnext_m2.production import binding_continuity as c, context_qualification as owner, role_authority as issuer

METHODS=('_prepare_validation_record','_prepare_emission_row','_context_emission_facts',
    '_producer_publication_facts','_prepare_enrollment_save','_verify_enrollment_save_image')
class PreparationFrameMechanismTests(unittest.TestCase):
    setUp=history.HistoryFrameMechanismTests.setUp
    ref=history.HistoryFrameMechanismTests.ref
    relation=history.HistoryFrameMechanismTests.relation
    save_state=history.HistoryFrameMechanismTests.save_state
    def role(self,ref=None):
        return issuer.RoleExecution('','',SimpleNamespace(runtime=SimpleNamespace(binding_continuity_ref=ref)))
    def run_framed(self,name,operation):
        ref=self.relation();actor=self.role(ref)
        with patch.object(issuer.RoleExecution,'descriptor',return_value={'role_id':'CORRECTIVE'}), \
                patch.object(issuer.RoleExecution,name,operation), \
                patch.object(owner,'_final_historical_read_currentness') as final:
            result=actor._run_emission_read(getattr(actor,name))
            self.assertEqual(1,final.call_count)
            self.assertIs(actor,final.call_args.kwargs['actor'])
            return result
    def test_every_preparation_memoizes_only_historical_facts(self):
        for name in METHODS:
            with self.subTest(name=name):
                calls=[]
                def audit(p):calls.append(True);return {'facts':[]}
                def operation(actor):
                    first=c.historical_owner_audit(self.proposal);first['facts'].append('changed-local-copy')
                    return c.historical_owner_audit(self.proposal)
                with patch.object(c,'_historical_owner_audit',audit):
                    self.assertEqual({'facts':[]},self.run_framed(name,operation))
                self.assertEqual([True],calls);self.assertIsNone(c._HISTORY_FRAME.get())
                # relation() uses an exact fresh local directory per subcase.
                import shutil
                shutil.rmtree(self.workspace/'e2-owned')
    def test_preparation_never_enables_fixed_image_assessment_reuse(self):
        for name in METHODS:
            with self.subTest(name=name):
                def operation(actor):self.assertFalse(c._fixed_emission_read_owner(actor._working))
                self.run_framed(name,operation)
                import shutil
                shutil.rmtree(self.workspace/'e2-owned')
    def test_same_actor_fresh_reexecutes_per_call(self):
        for name in METHODS:
            with self.subTest(name=name):
                calls=[]
                def fresh(actor):calls.append(True);return {'fresh':len(calls)}
                def operation(actor):
                    self.assertEqual({'fresh':1},c._run_historical_read(self.proposal,actor._fresh_owner))
                    self.assertEqual({'fresh':2},c._run_historical_read(self.proposal,actor._fresh_owner))
                with patch.object(issuer.RoleExecution,'_fresh_owner',fresh):self.run_framed(name,operation)
                self.assertEqual([True,True],calls)
                import shutil
                shutil.rmtree(self.workspace/'e2-owned')
    def test_other_actor_and_nested_preparation_denied(self):
        for name in METHODS:
            with self.subTest(name=name):
                def operation(actor):
                    for nested in (self.role()._fresh_owner,getattr(actor,name)):
                        with self.assertRaisesRegex(issuer.AuthorityRejected,'REENTRY_OR_SCOPE_INVALID'):
                            c._run_historical_read(self.proposal,nested)
                self.run_framed(name,operation)
                import shutil
                shutil.rmtree(self.workspace/'e2-owned')
    def test_nested_fresh_recursion_denied(self):
        for name in METHODS:
            with self.subTest(name=name):
                def fresh(actor):
                    with self.assertRaisesRegex(issuer.AuthorityRejected,'REENTRY_OR_SCOPE_INVALID'):
                        c._run_historical_read(self.proposal,actor._fresh_owner)
                def operation(actor):c._run_historical_read(self.proposal,actor._fresh_owner)
                with patch.object(issuer.RoleExecution,'_fresh_owner',fresh):self.run_framed(name,operation)
                import shutil
                shutil.rmtree(self.workspace/'e2-owned')
    def test_effect_guard_and_active_context_restoration(self):
        for name in METHODS:
            with self.subTest(name=name):
                sentinel=object();token=issuer._ACTIVE.set(sentinel)
                def operation(actor):
                    self.assertIsNone(issuer._ACTIVE.get())
                    with self.assertRaisesRegex(issuer.AuthorityRejected,'CANNOT_PUBLISH_ISSUE_OR_ACT'):
                        c._require_no_history_frame_effect()
                try:self.run_framed(name,operation);self.assertIs(sentinel,issuer._ACTIVE.get())
                finally:issuer._ACTIVE.reset(token)
                import shutil
                shutil.rmtree(self.workspace/'e2-owned')
    def test_input_drift_rejects_and_cleans_frame(self):
        for name in METHODS:
            with self.subTest(name=name):
                def operation(actor):(self.root/'new/source.txt').write_text('isolated drift')
                with self.assertRaisesRegex(issuer.AuthorityRejected,'INPUT_CHANGED'):self.run_framed(name,operation)
                self.assertIsNone(c._HISTORY_FRAME.get());self.assertIsNone(issuer._ACTIVE.get())
                import shutil
                shutil.rmtree(self.workspace/'e2-owned')
                (self.root/'new/source.txt').unlink()
    def test_exception_restores_original_active_scope(self):
        sentinel=object();token=issuer._ACTIVE.set(sentinel)
        def operation(actor):raise RuntimeError('isolated mechanism failure')
        try:
            with self.assertRaisesRegex(RuntimeError,'isolated mechanism failure'):
                self.run_framed(METHODS[0],operation)
            self.assertIs(sentinel,issuer._ACTIVE.get());self.assertIsNone(c._HISTORY_FRAME.get())
        finally:issuer._ACTIVE.reset(token)
    def test_legacy_preparation_has_no_frame(self):
        actor=self.role();sentinel=object();token=issuer._ACTIVE.set(sentinel);calls=[]
        def operation(role):
            calls.append(True);self.assertIsNone(c._HISTORY_FRAME.get())
            self.assertIs(sentinel,issuer._ACTIVE.get());return 'original-legacy-result'
        try:
            with patch.object(issuer.RoleExecution,METHODS[0],operation):
                self.assertEqual('original-legacy-result',actor._run_emission_read(getattr(actor,METHODS[0])))
            self.assertEqual([True],calls)
        finally:issuer._ACTIVE.reset(token)
    def test_arbitrary_callback_remains_denied(self):
        ref=self.relation();actor=self.role(ref)
        with self.assertRaisesRegex(issuer.AuthorityRejected,'READ_OWNER_REQUIRED'):
            actor._run_emission_read(lambda:None)
        self.assertIsNone(c._HISTORY_FRAME.get());self.assertIsNone(issuer._ACTIVE.get())
