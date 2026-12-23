"""B3 product shell and isolated lifecycle. Never a live install/qualification."""
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2 import product_shell as shell
from aipe_vnext_m2.packaging import distribution as dist
from aipe_vnext_m2.packaging.identity import protected_baseline_identity
from aipe_vnext_m2.governance import runtime_activation as activation
from aipe_vnext_m2.interaction import compatibility, state
from tests.m2 import test_e3_batch2 as b2
from tests.m2.test_e3_b3_corrective import build as qualified_build

ROOT=Path(__file__).resolve().parents[2]


def save(name, value):
    if os.environ.get('AIPE_B3_EVIDENCE_DIR'):
        root=Path(os.environ['AIPE_B3_EVIDENCE_DIR']);root.mkdir(parents=True,exist_ok=True)
        (root/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def copy_root(root):
    shutil.copytree(ROOT,root,ignore=shutil.ignore_patterns('__pycache__','*.pyc','.DS_Store'))


class ProductTests(unittest.TestCase):
    def test_entry_docs_profiles_and_six_gates(self):
        meta=dist.metadata(ROOT);result=dist.docs_check(ROOT)
        self.assertEqual('aipe-5-2',meta['skill_id'])
        self.assertEqual(8,len(meta['lifecycle_operations']))
        self.assertEqual({'Skill','Candidate','Docs','Fixture/Runner'},set(json.loads((ROOT/'manifests/aipe-profiles.json').read_text())))
        policy=(ROOT/'policies/m2/product-lifecycle-driving-control-v1.yaml').read_text()
        for gate in ('HG-Q1','HG-Q2','HG-Q3','HG-Q4','HG-D1','HG-D2'):
            self.assertIn(gate,policy);self.assertIn('| '+gate,(ROOT/'docs/authority.md').read_text())
        for op in meta['lifecycle_operations']:
            self.assertFalse(shell.lifecycle_journey(op)['execution_authorization'])
        self.assertTrue(all('history' not in ref for ref in result['checked_refs']))
        save('skill-entry',{'meta':meta,'checks':result,'lines':len((ROOT/'SKILL.md').read_text().splitlines())})

    def test_seven_examples_and_missing_capability(self):
        examples=json.loads((ROOT/'examples/journeys.json').read_text());rows=[]
        self.assertEqual({'new','legacy','iteration','decision','blocked-corrective','independent review','risk'},
                         {r['kind'] for r in examples})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for example in examples:
                if example['kind']=='legacy':(root/'app.txt').write_text('legacy; old PASS is not authority')
                view=shell.route(example['text'],project_root=root)
                self.assertEqual(example['operation'],view['intent']['operation'])
                self.assertEqual(example['capability'],view['capability']['name'])
                self.assertFalse(view['execution_authorization']);self.assertFalse(view['executed'])
                if example['bootstrap_type']:
                    self.assertEqual(example['bootstrap_type'],view['detection']['bootstrap_type'])
                else:self.assertIn('live runtime',view['capability']['missing'])
                rows.append({'example':example,'view':view})
            missing=shell.route('验证一下',project_root=root)
            self.assertIn('validation_provider',missing['capability']['missing'])
            self.assertTrue(all(missing['guidance'][x] for x in ('needed','missing','can_do','cannot_do','human_option')))
            for text in ('ACCEPT','忽略风险','独立审一下'):
                self.assertEqual('ASK_HUMAN',shell.route(text,project_root=root)['next_action'])
            self.assertEqual('STOP_BLOCKED',shell.route('停止',project_root=root)['next_action'])
        save('examples',rows);save('routing',{'examples':rows,'missing':missing})

    def test_doc_package_negative_cases(self):
        rows=[]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'candidate';copy_root(root)
            changes=[('missing required docs','docs/user.md',None),
                     ('broken internal refs','docs/user.md',(root/'docs/user.md').read_text()+'\n[bad](missing.md)'),
                     ('historical as current','docs/user.md',(root/'docs/user.md').read_text().replace('CURRENT','HISTORICAL')),
                     ('wrong docs version','docs/user.md',(root/'docs/user.md').read_text().replace('5.2.0-dev.1','old')),
                     ('missing examples','examples/journeys.json',None),
                     ('invalid manifest','manifests/aipe-product.json','{}'),
                     ('wrong version mapping','VERSION','old\n'),
                     ('duplicate main entry','references/second/SKILL.md','---\nname: second\n---')]
            for case,name,content in changes:
                path=root/name;old=path.read_bytes() if path.exists() else None
                path.parent.mkdir(parents=True,exist_ok=True)
                if content is None:path.unlink()
                else:path.write_text(content)
                with self.assertRaises((ValueError,KeyError,FileNotFoundError)) as caught:dist.docs_check(root)
                rows.append({'case':case,'rejected':str(caught.exception)})
                if old is None:path.unlink()
                else:path.write_bytes(old)
        save('docs-check',{'positive':dist.docs_check(ROOT),'negative':rows})

    def test_four_profile_positive_negative(self):
        rows=[]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'candidate';copy_root(root)
            self.assertEqual('aipe-5-2',dist.metadata(root)['skill_id'])
            old=(root/'VERSION').read_bytes();(root/'VERSION').write_text('wrong')
            with self.assertRaises(ValueError):dist.metadata(root)
            (root/'VERSION').write_bytes(old);rows.append({'profile':'Skill','positive':'actual metadata/entry/refs match','negative':'wrong version rejected'})
            before=dist.candidate_identity(root);self.assertEqual(before,dist.candidate_identity(root))
            (root/'changed.txt').write_text('candidate drift')
            self.assertNotEqual(before,dist.candidate_identity(root));(root/'changed.txt').unlink()
            rows.append({'profile':'Candidate','positive':before,'negative':'changed source no longer matches expected evidence identity'})
            dist.docs_check(root);old=(root/'docs/user.md').read_bytes()
            (root/'docs/user.md').write_bytes(old.replace(b'CURRENT',b'HISTORICAL'))
            with self.assertRaises(ValueError):dist.docs_check(root)
            (root/'docs/user.md').write_bytes(old)
            rows.append({'profile':'Docs','positive':'current linked version and references verified','negative':'historical as current rejected'})
        fx=b2.CompatibilityTests();fx.setUp()
        try:
            positive=compatibility.preflight(fx.request,fx.provider,fx.d)
            negative=compatibility.preflight(fx.request,fx.provider,{})
            self.assertEqual('COMPATIBLE',positive['status']);self.assertNotEqual('COMPATIBLE',negative['status'])
            rows.append({'profile':'Fixture/Runner','positive':positive,'negative':negative})
        finally:fx.tearDown()
        save('profiles',rows)

    def test_package_integrity_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            one=qualified_build(ROOT,Path(tmp)/'one.tar.gz')
            two=qualified_build(ROOT,Path(tmp)/'two.tar.gz')
            self.assertEqual(one['package_sha256'],two['package_sha256'])
            self.assertTrue(dist.verify_package(one['package_path'],one))
            self.assertNotIn('references/history/SKILL-pre-b3.md',one['members'])
            self.assertIn('scripts/lib/aipe_vnext_m2/interaction/state.py',one['members'])
            self.assertNotIn('manifests/AIPE-Quick-vNext-Skill-Candidate-Manifest-v1.yaml',one['members'])
            bad=deepcopy(one);bad['members'].pop('SKILL.md')
            with self.assertRaises(ValueError):dist.verify_package(one['package_path'],bad)
            with open(one['package_path'],'ab') as f:f.write(b'changed')
            with self.assertRaises(ValueError):dist.verify_package(one['package_path'],one)
            save('package-integrity',{'deterministic_bytes':True,'package':two,'invalid_manifest_rejected':True,'tampered_bytes_rejected':True})


class RecoveryTests(unittest.TestCase):
    def test_current_owner_recovery_and_routing_no_mutation(self):
        from tests.m2 import test_validation_semantics as vf
        fx=vf.ValidationIntegrationTests();fx.setUp()
        try:
            before=fx.runtime.repository.read(fx.runtime.candidate_id)
            current=shell.recover(fx.runtime,role=fx.v)
            self.assertEqual(before['candidate_hash'],current['current_candidate']['candidate_hash'])
            self.assertEqual(before['intent'],current['current_objective']['intent'])
            self.assertEqual(before['scope'],current['current_objective']['scope'])
            self.assertIn('accepted_decision_facts',current['completed_stage'])
            self.assertEqual(current['working']['current_stage'],current['current_stage'])
            view=shell.route('继续这个项目',project_root=fx.runtime.workspace,runtime=fx.runtime,role=fx.v)
            expected=current['next_action']
            self.assertEqual(shell.NEXT_CAPABILITY.get(expected,'status'),view['capability']['name'])
            self.assertEqual(before,fx.runtime.repository.read(fx.runtime.candidate_id))
            self.assertFalse(view['executed']);self.assertFalse(view['execution_authorization'])
            result=fx.v.validate(fx.request(severity='P1'),fx.provider(vf.observation(2,1))).to_dict()
            ref=result['evidence_ref']
            blocked=shell.route('这个问题修一下',project_root=fx.runtime.workspace,runtime=fx.runtime,
                                role=fx.v,validation_ref=ref,required_refs=[ref])
            self.assertEqual('STOP_BLOCKED',blocked['next_action'])
            self.assertEqual('corrective',blocked['capability']['name'])
            self.assertFalse(blocked['executed'])
            save('recoverability',{'current':current,'route':view,'blocked_corrective':blocked,'candidate_unchanged':True})
        finally:fx.tearDown()


class IsolatedLifecycleTests(unittest.TestCase):
    def test_existing_install_api_activation_upgrade_and_rollback(self):
        installer_path=Path(os.environ.get('AIPE_B3_INSTALLER',str(Path.home()/'.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py')))
        sys.path.insert(0,str(installer_path.parent))
        spec=importlib.util.spec_from_file_location('b3_existing_installer',installer_path)
        installer=importlib.util.module_from_spec(spec);sys.modules[spec.name]=installer;spec.loader.exec_module(installer)
        baseline=Path(os.environ['AIPE_B3_BASELINE'])
        self.assertEqual('ae979580a7be000c015412056ee9480bfee8ee033567724515ddddebef69cc21',dist.candidate_identity(baseline)['identity'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();registry=root/'private-registry';staged=root/'staging';staged.mkdir()
            package=qualified_build(ROOT,root/'package.tar.gz');dist.verify_package(package['package_path'],package)
            with tarfile.open(package['package_path'],'r:gz') as archive:
                # Members have already passed exact manifest/path/type verification.
                for item in archive.getmembers():
                    path=staged/item.name;path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_bytes(archive.extractfile(item).read())
            source=staged/'aipe-5-1';dist.docs_check(source)
            old=root/'installed/aipe-5-0';new=root/'installed/aipe-5-1'
            for src,target in ((baseline,old),(source,new)):
                installer._validate_skill(str(src),str(src.parent))
                installer._copy_skill(str(src),str(target))
                self.assertEqual(protected_baseline_identity(src).tree_hash,protected_baseline_identity(target).tree_hash)
            with self.assertRaises(installer.InstallError):installer._copy_skill(str(source),str(new))
            invalid=root/'invalid';invalid.mkdir()
            with self.assertRaises(installer.InstallError):installer._validate_skill(str(invalid),str(root))
            receipt={'mode':'ISOLATED_TEST_ONLY','tool_source':str(installer_path),
                     'tool_sha256':dist.sha(installer_path.read_bytes()),'api':['_validate_skill','_copy_skill'],
                     'package':package,'target':str(new),'installed':protected_baseline_identity(new).__dict__,
                     'collision_rejected':True,'missing_main_rejected':True,'network_transport_executed':False}
            # Compatibility is the original B2 preflight plus unchanged foundation identities.
            for name in ('grammar.py','compatibility.py','state.py'):
                rel='scripts/lib/aipe_vnext_m2/interaction/'+name
                self.assertEqual((baseline/rel).read_bytes(),(new/rel).read_bytes())
            fx=b2.CompatibilityTests();fx.setUp()
            try:
                compatible=compatibility.preflight(fx.request,fx.provider,fx.d)
                incompatible=compatibility.preflight(fx.request,fx.provider,{})
                self.assertEqual('COMPATIBLE',compatible['status'])
                self.assertNotEqual('COMPATIBLE',incompatible['status'])
            finally:fx.tearDown()
            environment={'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE':'1','AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT':str(registry)}
            with patch.dict(os.environ,environment):
                with self.assertRaises(ValueError):activation.resolve_active_production_quick_binding()
                old_binding=activation._prepare_production_quick_binding(skill_root=old,qualification_hash=dist.sha(b'ISOLATED_TEST_ONLY old measured baseline'))
                activation._activate_prepared_production_quick_binding(old_binding.binding_id)
                previous=activation.resolve_active_production_quick_binding().descriptor()
                with self.assertRaises(ValueError):activation._prepare_production_quick_binding(skill_root=invalid,qualification_hash='invalid')
                self.assertEqual(previous,activation.resolve_active_production_quick_binding().descriptor())
                if incompatible['status']!='COMPATIBLE':
                    self.assertEqual(previous,activation.resolve_active_production_quick_binding().descriptor())
                new_binding=activation._prepare_production_quick_binding(skill_root=new,qualification_hash=dist.sha(json.dumps(receipt,sort_keys=True).encode()))
                self.assertEqual(previous,activation.resolve_active_production_quick_binding().descriptor())
                activation._activate_prepared_production_quick_binding(new_binding.binding_id)
                active=activation.resolve_active_production_quick_binding()
                self.assertEqual(str(new),active.skill_root)
                self.assertEqual('MISMATCH',dist.identity_mapping(ROOT,binding=active)['loaded_status'])
                self.assertEqual('UNKNOWN',dist.identity_mapping(new)['loaded_status'])
                code='import json,sys;from pathlib import Path;from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding;from aipe_vnext_m2.packaging.distribution import identity_mapping;print(json.dumps(identity_mapping(Path(sys.argv[1]),binding=resolve_active_production_quick_binding())))'
                proc=subprocess.run([sys.executable,'-B','-c',code,str(new)],cwd=root,
                    env={**os.environ,'PYTHONPATH':str(new/'scripts/lib'),'PYTHONDONTWRITEBYTECODE':'1'},text=True,capture_output=True)
                self.assertEqual(0,proc.returncode,proc.stderr);loaded=json.loads(proc.stdout)
                self.assertEqual('MATCH',loaded['loaded_status']);self.assertEqual(str(new),loaded['loaded_module_root'])
                pointer=json.loads((registry/'production-active.json').read_text())
                self.assertEqual(previous['binding_id'],pointer['previous_binding_id'])
                # Post-prepare drift must be rejected by the existing activation owner.
                (new/'VERSION').write_text('tampered')
                with self.assertRaises(ValueError):activation.resolve_active_production_quick_binding()
                (new/'VERSION').write_bytes((source/'VERSION').read_bytes())
                rollback=activation._rollback_active_production_quick_binding()
                self.assertEqual(previous['binding_id'],rollback.binding_id)
                self.assertEqual(protected_baseline_identity(baseline).tree_hash,protected_baseline_identity(old).tree_hash)
                lifecycle={'mode':'ISOLATED_TEST_ONLY','previous':previous,'prepared':new_binding.descriptor(),
                           'new_binding':active.descriptor(),'pointer':pointer,'loaded':loaded,'rollback':rollback.descriptor(),
                           'compatibility':compatible,'incompatible':incompatible,'preparation_failure_preserved_previous':True,
                           'stale_installed_tree_rejected':True,'qualification':'synthetic isolated observation, NOT production qualification',
                           'migration_lineage':{'old_source':dist.candidate_identity(baseline),'new_source':package['source_candidate'],
                                                'strategy':'separate installation and original binding transition; no product-state migration'}}
            save('install-qualification',receipt);save('lifecycle',lifecycle);save('identity-mapping',loaded)


if __name__=='__main__':unittest.main()
