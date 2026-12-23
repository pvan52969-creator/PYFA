"""F02/F05 focused Producer tests; isolated fixtures, not independent closure."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from aipe_vnext_m2 import product_shell as shell
from aipe_vnext_m2.packaging import distribution as dist
from aipe_vnext_m2.packaging.profiles import ProfileRejected
from aipe_vnext_m2.production.validation_evidence import pin
from tests.m2 import test_e3_batch2 as b2

ROOT=Path(__file__).resolve().parents[2]
BASELINE='8cc5869a1328f8499e1a2c50e030f365aa48e9486fdac8396573b0510e6bdd87'


def save(name,data):
    if os.environ.get('AIPE_B3_EVIDENCE_DIR'):
        p=Path(os.environ['AIPE_B3_EVIDENCE_DIR']);p.mkdir(parents=True,exist_ok=True)
        (p/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))


def qualification(root,fx):
    identity=dist.candidate_identity(root)['identity']
    report=Path(os.environ.get('AIPE_B3_REVIEW_REPORT',str(ROOT.parents[2]/'AIPE_5_1_E3_BATCH_3_INDEPENDENT_REVIEW_01/REVIEW_REPORT.md')))
    return {'candidate_identity':identity,'source_lineage':BASELINE,'baseline_review_ref':pin(report),
            'validation_linkage':{'candidate_identity':identity,'status':'NOT_EVALUATED_FOR_RELEASE'},
            'fixture_runner':{'request':fx.request,'provider':fx.provider,'declaration':fx.d}}


def build(root,path):
    fx=b2.CompatibilityTests();fx.setUp()
    try:return dist.build_package(root,path,qualification=qualification(root,fx))
    finally:fx.tearDown()


def inventory(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'DIRECTORY'
            for p in root.rglob('*')}


class ProfileTests(unittest.TestCase):
    def test_profile_eligibility_matrix(self):
        rows=[]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'candidate';shutil.copytree(ROOT,root,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            path=root/'manifests/aipe-profiles.json';original=json.loads(path.read_text())
            cases=[('empty',{}),*[(f'missing {name}',{k:v for k,v in original.items() if k!=name}) for name in original]]
            for label,profile,field,value in [('malformed','Skill','binding',[]),
                  ('wrong skill','Skill','payload_tree_identity','bad'),('stale candidate','Candidate','payload_tree_identity','old'),
                  ('historical docs','Docs','role','HISTORICAL'),('cross version','Docs','linked_skill_version','old'),
                  ('wrong runner','Fixture/Runner','runner_sha256','bad')]:
                bad=deepcopy(original)
                if field=='binding':bad[profile][field]=value
                else:bad[profile]['binding'][field]=value
                cases.append((label,bad))
            for label,value in cases:
                path.write_text(json.dumps(value))
                with self.assertRaises(ProfileRejected) as caught:dist.metadata(root)
                with self.assertRaises(ProfileRejected):dist.build_package(root,Path(tmp)/'rejected.tar.gz')
                self.assertFalse((Path(tmp)/'rejected.tar.gz').exists())
                rows.append({'case':label,'rejected':caught.exception.detail})
            path.write_text(json.dumps(original))
            # Valid profiles do not replace earlier package checks.
            (root/'docs/user.md').unlink()
            with self.assertRaises(ValueError):dist.metadata(root)
            rows.append({'case':'valid profiles missing mandatory doc','rejected':True})
        fx=b2.CompatibilityTests();fx.setUp()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                good=qualification(ROOT,fx)
                for label,change in [('stale exact candidate',lambda c:c.update(candidate_identity='old')),
                                      ('unrelated lineage',lambda c:c.update(source_lineage='bad')),
                                      ('incompatible fixture',lambda c:c['fixture_runner'].update(declaration={}))]:
                    bad={**good,'fixture_runner':dict(good['fixture_runner'])};change(bad)
                    with self.assertRaises(ProfileRejected) as caught:dist.build_package(ROOT,Path(tmp)/'bad.tar.gz',qualification=bad)
                    rows.append({'case':label,'rejected':caught.exception.detail})
                package=dist.build_package(ROOT,Path(tmp)/'valid.tar.gz',qualification=good)
                self.assertEqual('ELIGIBLE',package['profile_eligibility']['status'])
                rows.append({'case':'valid four profiles','status':'ELIGIBLE','package_sha256':package['package_sha256']})
                save('b3-f05-after',{'empty_rejected':True,'valid_package':package})
        finally:fx.tearDown()
        save('profile-eligibility-matrix',rows)


class RecoveryTests(unittest.TestCase):
    def test_project_root_only_fresh_process_and_partial_history(self):
        from tests.m2.test_validation_semantics import ValidationIntegrationTests,observation
        fx=ValidationIntegrationTests();fx.setUp()
        try:
            root=fx.runtime.workspace
            result=fx.v.validate(fx.request(severity='P1'),fx.provider(observation(2,1))).to_dict()
            before=inventory(root)
            code='import json,sys;from aipe_vnext_m2.product_shell import route;print(json.dumps(route("继续这个项目",project_root=sys.argv[1]),ensure_ascii=False))'
            proc=subprocess.run([sys.executable,'-B','-c',code,str(root)],env={**os.environ,'PYTHONPATH':str(ROOT/'scripts/lib')},capture_output=True,text=True)
            self.assertEqual(0,proc.returncode,proc.stderr)
            response=json.loads(proc.stdout);recovered=response['recovered']
            self.assertEqual(fx.runtime.repository.read(fx.runtime.candidate_id)['candidate_hash'],recovered['current_candidate']['candidate_hash'])
            self.assertNotEqual('UNKNOWN',recovered['current_stage'],recovered)
            self.assertNotEqual('UNKNOWN',recovered['current_gate'],recovered)
            self.assertEqual(1,recovered['blockers'][0]['current_open_p1_count'],recovered)
            self.assertEqual('STOP_BLOCKED',recovered['next_action'])
            self.assertFalse(response['executed']);self.assertFalse(recovered['execution_authorization'])
            self.assertEqual(before,inventory(root))
            rows=[{'case':'A/E healthy no runtime fresh subprocess','result':response}]
            historical=root/'old-reviewer-PASS.json';historical.write_text('{"stage":"REVIEW","result":"PASS"}')
            again=shell.route('继续这个项目',project_root=root)['recovered']
            self.assertEqual(recovered['current_stage'],again['current_stage'])
            rows.append({'case':'D historical reviewer ignored','result':again})
            from aipe_vnext_m2.interaction import state
            self.assertEqual(state.next_action({'scope':'CONTINUE_DESIGN','freshness':'CURRENT_AT_READ',
                'unknowns':[{'kind':'AUTHORITY','scope':'EXECUTION_REENTRY',
                'reason':'READ_ONLY_RECOVERY_DOES_NOT_RESTORE_LIVE_ADMISSION'}]}),again['next_action'])
            # Remove formal facts in the isolated fixture, leaving Candidate current.
            shutil.rmtree(root/'formal-gate-runtime')
            partial=shell.route('继续这个项目',project_root=root)['recovered']
            self.assertEqual(recovered['current_candidate'],partial['current_candidate'])
            self.assertEqual('UNKNOWN',partial['active_decisions'])
            rows.append({'case':'B partial facts','result':partial})
            # A corrupt current owner cannot fall back to an old Candidate copy.
            pointer=root/'candidate-repository'/fx.runtime.candidate_id/'current.json'
            if pointer.exists():pointer.write_text('{}')
            else:
                paths=list((root/'candidate-repository'/fx.runtime.candidate_id).glob('*current*'))
                self.assertTrue(paths);paths[0].write_text('{}')
            stale=shell.route('继续这个项目',project_root=root)['recovered']
            self.assertEqual('UNKNOWN',stale['current_candidate'])
            rows.append({'case':'D stale current no historical fallback','result':stale})
            save('b3-f02-after',response);save('recovery-matrix',rows)
        finally:fx.tearDown()

    def test_legacy_unknown_and_unresolved_intent_still_recovers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'legacy.txt').write_text('old PASS is not current')
            before=inventory(root)
            for text in ('继续这个项目','继续做这个 Feature'):
                result=shell.route(text,project_root=root);r=result['recovered']
                self.assertEqual('UNKNOWN',r['current_candidate']);self.assertTrue(r['missing'])
                self.assertIn('bootstrap',r['suggested_human_action'])
                self.assertFalse(result['execution_authorization'])
            self.assertIsNone(result['intent']['operation'])
            self.assertEqual(before,inventory(root))
