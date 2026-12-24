"""Isolated mechanism controls, never current Host or owner qualification proof."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(SOURCE/'scripts/lib'))
from aipe_vnext_m2.production import binding_continuity as c, context_qualification as owner
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.gates.contracts import canonical_hash


class HistoryFrameMechanismTests(unittest.TestCase):
    def setUp(self):
        self.local=tempfile.TemporaryDirectory(prefix='sfc-frame-local-')
        self.external=tempfile.TemporaryDirectory(prefix='sfc-frame-external-')
        self.root=Path(self.local.name).resolve();self.out=Path(self.external.name).resolve()
        self.workspace=self.root/'workspace';self.registry=self.root/'registry'
        for p in (self.workspace,self.registry,self.workspace/'candidate-repository',
                  self.root/'old',self.root/'retained',self.root/'new',self.workspace/'human-decisions'):
            p.mkdir(parents=True,exist_ok=True)
        expiry=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
        self.proposal={'schema_version':c.SCHEMA,'workspace':str(self.workspace),'registry':str(self.registry),
            'repository_root':str(self.workspace/'candidate-repository'),
            'retained_source_root':str(self.root/'retained'),'old_source_root':str(self.root/'old'),
            'new_binding':{'skill_root':str(self.root/'new')},'consumer_scopes':['facts'],
            'valid_until':expiry,'nonce':'a'*48,'publisher_context':'isolated-test'}
        self.env=patch.dict(os.environ,{'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE':'1',
            'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT':str(self.registry),'CODEX_THREAD_ID':'isolated-test'})
        self.env.start();self.addCleanup(self.env.stop)
        self.addCleanup(self.local.cleanup);self.addCleanup(self.external.cleanup)

    def ref(self,path,value):
        path.write_text(json.dumps(value))
        return {'ref':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}

    def relation(self):
        directory=self.workspace/'e2-owned/evidence/.binding-continuity';directory.mkdir(parents=True)
        ref=self.ref(directory/'current.json',{'proposal':self.proposal,'generation':1,
                                              'valid_until':self.proposal['valid_until']})
        self.state={'e2_binding_continuities':{'revision':1,'records':{canonical_hash(ref):
                    {'ref':ref,'generation':1,'active':True}}}}
        self.save_state();return ref

    def save_state(self):
        body={k:v for k,v in self.state.items() if k!='working_hash'}
        self.state={**body,'working_hash':canonical_hash(body)}
        (self.workspace/'human-decisions/working.json').write_text(json.dumps(self.state))

    def test_external_required_refs_are_all_fingerprinted(self):
        for name in ('authorization_ref','architecture_review_evidence_ref','qualification_ref'):
            with self.subTest(name=name):
                self.proposal[name]=self.ref(self.out/(name+'.json'),{'input':'exact'})
        before=c._history_fingerprint(self.proposal)
        for name in ('authorization_ref','architecture_review_evidence_ref','qualification_ref'):
            with self.subTest(name=name):
                p=Path(self.proposal[name]['ref']);original=p.read_bytes();p.write_bytes(b'{"input":"drift"}')
                self.assertNotEqual(before,c._history_fingerprint(self.proposal));p.write_bytes(original)

    def test_second_level_and_embedded_claim_refs(self):
        leaf=self.ref(self.out/'appointment.json',{'text':'exact'})
        report=self.ref(self.out/'report.json',{'claim':json.dumps({'human_request':{'path':leaf['ref'],'sha256':leaf['sha256']}})})
        self.proposal['architecture_review_evidence_ref']=report
        before=c._history_fingerprint(self.proposal)
        Path(leaf['ref']).write_text('{"text":"drift"}')
        self.assertNotEqual(before,c._history_fingerprint(self.proposal))

    def test_missing_required_ref_rejected(self):
        self.proposal['authorization_ref']={'ref':str(self.out/'missing.md'),'sha256':'0'*64}
        with self.assertRaisesRegex(AuthorityRejected,'REQUIRED_REF_UNAVAILABLE'):c._history_fingerprint(self.proposal)

    def test_required_ref_directory_rejected(self):
        self.proposal['authorization_ref']={'ref':str(self.out),'sha256':'0'*64}
        with self.assertRaisesRegex(AuthorityRejected,'REQUIRED_REF_UNAVAILABLE'):c._history_fingerprint(self.proposal)

    def test_external_symlink_rejected(self):
        leaf=self.out/'leaf.md';leaf.write_text('exact');link=self.out/'link.md';link.symlink_to(leaf)
        self.proposal['authorization_ref']={'ref':str(link),'sha256':'0'*64}
        with self.assertRaisesRegex(AuthorityRejected,'SYMLINK_INVALID'):c._history_fingerprint(self.proposal)

    def test_external_ancestor_symlink_rejected(self):
        d=self.out/'real';d.mkdir();(d/'leaf.md').write_text('exact');(self.out/'link').symlink_to(d)
        self.proposal['authorization_ref']={'ref':str(self.out/'link/leaf.md'),'sha256':'0'*64}
        with self.assertRaisesRegex(AuthorityRejected,'SYMLINK_INVALID'):c._history_fingerprint(self.proposal)

    def test_cycle_and_duplicate_are_bounded(self):
        a=self.out/'a.json';b=self.out/'b.json'
        a.write_text(json.dumps({'next':{'path':str(b)}}));b.write_text(json.dumps({'next':{'path':str(a)}}))
        self.proposal['refs']=[{'ref':str(a)},{'ref':str(a)}]
        result=c._history_fingerprint(self.proposal)
        self.assertEqual({str(a),str(b)},{v['locator'] for v in result['dependencies'].values()})

    def test_final_scan_crosses_relation_expiry(self):
        ref=self.relation();calls=[];original=c._history_fingerprint
        class Later(datetime):
            @classmethod
            def now(cls,tz=None):return datetime.fromisoformat(self.proposal['valid_until'])+timedelta(seconds=1)
        def scan(p):
            result=original(p);calls.append(True)
            if len(calls)==2:clock.start()
            return result
        clock=patch.object(owner,'datetime',Later);self.addCleanup(clock.stop)
        operation=lambda workspace,reference,consumer_scope='facts':{'mechanism_only':True}
        with patch.object(owner,'_verify_binding_continuity_owner',operation),patch.object(c,'_history_fingerprint',scan):
            with self.assertRaisesRegex(AuthorityRejected,'QUALIFICATION_BLOCKED:STALE'):
                c._run_historical_read(self.proposal,operation,self.workspace,ref)
        self.assertIsNone(c._HISTORY_FRAME.get());self.assertEqual(2,len(calls))

    def test_final_revision_rejected(self):
        ref=self.relation();self.state['e2_binding_continuities']['revision']=2;self.save_state()
        with self.assertRaisesRegex(AuthorityRejected,'CONTINUITY_STALE'):
            owner._final_historical_read_currentness(self.proposal,ref,'facts')

    def test_final_inactive_rejected(self):
        ref=self.relation();self.state['e2_binding_continuities']['records'][canonical_hash(ref)]['active']=False;self.save_state()
        with self.assertRaisesRegex(AuthorityRejected,'CONTINUITY_STALE'):
            owner._final_historical_read_currentness(self.proposal,ref,'facts')

    def test_history_deepcopy_and_effect_denial(self):
        ref=self.relation();calls=[]
        def audit(_):calls.append(True);return {'facts':[]}
        def operation(workspace,reference,consumer_scope='facts'):
            first=c.historical_owner_audit(self.proposal);first['facts'].append('tampered')
            second=c.historical_owner_audit(self.proposal)
            with self.assertRaisesRegex(AuthorityRejected,'CANNOT_PUBLISH_ISSUE_OR_ACT'):c._require_no_history_frame_effect()
            return second
        with patch.object(owner,'_verify_binding_continuity_owner',operation),patch.object(c,'_historical_owner_audit',audit):
            result=c._run_historical_read(self.proposal,operation,self.workspace,ref)
        self.assertEqual({'facts':[]},result);self.assertEqual([True],calls);self.assertIsNone(c._HISTORY_FRAME.get())

    def test_exception_cleans_frame(self):
        ref=self.relation()
        def operation(*args,**kwargs):raise ValueError('isolated control')
        with patch.object(owner,'_verify_binding_continuity_owner',operation):
            with self.assertRaisesRegex(ValueError,'isolated control'):
                c._run_historical_read(self.proposal,operation,self.workspace,ref)
        self.assertIsNone(c._HISTORY_FRAME.get())

    def test_arbitrary_callback_rejected(self):
        with self.assertRaisesRegex(AuthorityRejected,'READ_OWNER_REQUIRED'):
            c._run_historical_read(self.proposal,lambda:None)

    def historical_input(self):
        original=self.root/'old/historical.json';retained=self.root/'retained/historical.json'
        original.write_text('{"historical":"exact"}');retained.write_bytes(original.read_bytes())
        ref={'ref':str(original),'sha256':hashlib.sha256(original.read_bytes()).hexdigest()}
        self.proposal['old_source_inventory']={'historical.json':ref['sha256']}
        self.proposal['historical_source_ref']=ref
        return original,retained,ref

    def test_missing_original_exact_retained_is_supported(self):
        original,retained,ref=self.historical_input();original.unlink()
        self.assertEqual(retained.read_bytes(),c.historical_source(ref,self.proposal))
        self.assertTrue(c._history_fingerprint(self.proposal))

    def test_changed_original_exact_retained_is_supported_and_fenced(self):
        original,retained,ref=self.historical_input();original.write_text('{"historical":"current"}')
        self.assertEqual(retained.read_bytes(),c.historical_source(ref,self.proposal))
        before=c._history_fingerprint(self.proposal);original.unlink()
        self.assertNotEqual(before,c._history_fingerprint(self.proposal))

    def test_missing_retained_is_rejected(self):
        original,retained,ref=self.historical_input();original.unlink();retained.unlink()
        with self.assertRaisesRegex(AuthorityRejected,'HISTORY_FRAME_REQUIRED_REF_UNAVAILABLE'):c._history_fingerprint(self.proposal)

    def test_changed_retained_is_rejected(self):
        original,retained,ref=self.historical_input();original.unlink();retained.write_text('drift')
        with self.assertRaisesRegex(AuthorityRejected,'EVIDENCE_HASH_MISMATCH'):c._history_fingerprint(self.proposal)

    def test_unlisted_missing_original_is_rejected(self):
        original,retained,ref=self.historical_input();original.unlink();self.proposal['old_source_inventory']={}
        with self.assertRaisesRegex(AuthorityRejected,'REQUIRED_REF_UNAVAILABLE'):c._history_fingerprint(self.proposal)

    def test_retained_symlink_is_rejected(self):
        original,retained,ref=self.historical_input();original.unlink()
        other=self.out/'historical.json';other.write_bytes(retained.read_bytes());retained.unlink();retained.symlink_to(other)
        with self.assertRaisesRegex(AuthorityRejected,'SYMLINK_INVALID'):c._history_fingerprint(self.proposal)

    def test_same_locator_two_digests_remain_distinct(self):
        original,retained,old_ref=self.historical_input();original.write_text('{"current":"new"}')
        new_ref={'ref':str(original),'sha256':hashlib.sha256(original.read_bytes()).hexdigest()}
        self.proposal['current_source_ref']=new_ref
        before=c._history_fingerprint(self.proposal)
        matches=[v for v in before['dependencies'].values() if v.get('locator')==str(original)]
        self.assertEqual(2,len(matches))
        self.assertEqual({old_ref['sha256'],new_ref['sha256']},{v['declared_sha256'] for v in matches})
        original.write_text('{"current":"changed"}')
        self.assertNotEqual(before,c._history_fingerprint(self.proposal))
        retained.write_text('old drift')
        with self.assertRaisesRegex(AuthorityRejected,'EVIDENCE_HASH_MISMATCH'):c._history_fingerprint(self.proposal)

    def test_missing_original_reappearance_changes_fingerprint(self):
        original,retained,ref=self.historical_input();original.unlink();before=c._history_fingerprint(self.proposal)
        original.write_bytes(retained.read_bytes())
        self.assertNotEqual(before,c._history_fingerprint(self.proposal))

    def test_retained_ancestor_symlink_rejected(self):
        original,retained,ref=self.historical_input();original.unlink()
        other=self.out/'retained';other.mkdir();(other/'historical.json').write_bytes(retained.read_bytes())
        retained.unlink();retained.parent.rmdir();retained.parent.symlink_to(other)
        with self.assertRaisesRegex(AuthorityRejected,'SYMLINK_INVALID'):c._history_fingerprint(self.proposal)

    def test_old_json_recurses_selected_old_bytes_only(self):
        original,retained,old_ref=self.historical_input()
        leaf=self.out/'legal-old.json';leaf.write_text('{"history":"exact"}')
        retained.write_text(json.dumps({'dependency':{'ref':str(leaf),'sha256':hashlib.sha256(leaf.read_bytes()).hexdigest()}}))
        old_ref['sha256']=hashlib.sha256(retained.read_bytes()).hexdigest()
        self.proposal['old_source_inventory']['historical.json']=old_ref['sha256']
        original.write_text(json.dumps({'dependency':{'path':str(self.out/'missing-new.json')}}))
        old_only=c._history_fingerprint(self.proposal)
        self.assertIn(str(leaf),{v['locator'] for v in old_only['dependencies'].values()})
        self.proposal['current_source_ref']={'ref':str(original),'sha256':hashlib.sha256(original.read_bytes()).hexdigest()}
        with self.assertRaisesRegex(AuthorityRejected,'REQUIRED_REF_UNAVAILABLE'):c._history_fingerprint(self.proposal)

if __name__=='__main__':unittest.main()
