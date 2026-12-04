"""Lightweight private launch controls; no original fixture setup or qualification run."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(SOURCE),str(SOURCE/'scripts/lib')]
from tests.m2 import test_binding_continuity as fixture


class QualificationLaunchContextTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='aipe-launch-context-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.registry=self.root/'registry';self.registry.mkdir()
        self.workspace=self.root/'workspace';self.workspace.mkdir()
        self.env={'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE':'1',
            'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT':str(self.registry),
            'CODEX_THREAD_ID':'private-context','PYTHONPATH':'preserved',
            'AIPE_ISOLATED_CONSUMER_INPUT':'preserved-packet'}

    def launch(self,env=None,interpreter=None,registry=None,workspace=None):
        return fixture._consumer_launch_environment(self.env if env is None else env,
            interpreter=sys.executable if interpreter is None else interpreter,
            registry=self.registry if registry is None else registry,
            workspace=self.workspace if workspace is None else workspace)

    def supported(self):
        # Unit coverage of the policy branch, not evidence of another host's startup.
        from contextlib import ExitStack
        stack=ExitStack()
        stack.enter_context(patch.object(fixture.sys,'platform','darwin'))
        stack.enter_context(patch.object(fixture.sys,'version_info',(3,9,6)))
        stack.enter_context(patch.object(fixture.sys,'implementation',SimpleNamespace(name='cpython')))
        stack.enter_context(patch.object(fixture.sys,'base_prefix',sys.prefix))
        stack.enter_context(patch.object(fixture.sys,'flags',SimpleNamespace(ignore_environment=0)))
        stack.enter_context(patch.object(fixture.sysconfig,'get_config_var',return_value='Python'))
        return stack

    def test_LC01_supported_positive_context(self):
        with self.supported():
            env=self.launch()
            self.assertEqual(sys.executable,env['PYTHONEXECUTABLE'])
            self.assertEqual(env,self.launch(env))

    def test_LC02_conflicting_inherited_representation(self):
        for value in ('','/different/interpreter',None):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'CONFLICTING_INTERPRETER_REPRESENTATION'):
                self.launch(dict(self.env,PYTHONEXECUTABLE=value))

    def test_LC03_stale_producer_representation(self):
        with self.assertRaisesRegex(ValueError,'PRODUCER_INTERPRETER_CHANGED'):
            self.launch(interpreter='/stale/producer/python')

    def test_LC04_invalid_interpreter_path(self):
        for value in ('','relative/python',42,'/invalid\x00python'):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'INTERPRETER_PATH_INVALID'):
                self.launch(interpreter=value)
        missing=str(self.root/'missing');directory=str(self.root)
        for value in (missing,directory):
            with self.subTest(value=value),patch.object(fixture.sys,'executable',value):
                with self.assertRaisesRegex(ValueError,'INTERPRETER_PATH_INVALID'):self.launch()
        path=self.root/'not-executable';path.write_text('fixture');path.chmod(0o600)
        with patch.object(fixture.sys,'executable',str(path)):
            with self.assertRaisesRegex(ValueError,'INTERPRETER_NOT_EXECUTABLE'):self.launch()

    def test_LC05_invalid_private_fixture_context(self):
        with self.assertRaisesRegex(ValueError,'PRIVATE_CONSUMER_LAUNCH_ONLY'):
            self.launch(dict(self.env,AIPE_R7_PRIVATE_TEST_RUNTIME_STATE='0'))
        for value in ('',str(self.root/'missing'),str(self.workspace)):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'PRIVATE_CONSUMER_ROOT_MISMATCH'):
                self.launch(dict(self.env,AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT=value))
        other=self.root/'nested'/'workspace';other.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError,'PRIVATE_CONSUMER_ROOT_MISMATCH'):self.launch(workspace=other)
        with self.assertRaisesRegex(ValueError,'PRIVATE_CONSUMER_ROOT_MISMATCH'):self.launch(workspace=self.registry)

    def test_LC06_unexpected_launcher_state(self):
        for key,error in [('__PYVENV_LAUNCHER__','UNEXPECTED_LAUNCHER_STATE'),('PYTHONHOME','UNEXPECTED_PYTHONHOME')]:
            for value in ('',sys.prefix):
                with self.subTest(key=key,value=value),self.assertRaisesRegex(ValueError,error):
                    self.launch(dict(self.env,**{key:value}))

    def test_LC07_unsupported_platform(self):
        overrides=[('platform','linux'),('version_info',(3,9,7)),
            ('implementation',SimpleNamespace(name='pypy')),('prefix','/unverified/venv'),
            ('flags',SimpleNamespace(ignore_environment=1))]
        for key,value in overrides:
            with self.subTest(key=key),self.supported(),patch.object(fixture.sys,key,value):
                self.assertNotIn('PYTHONEXECUTABLE',self.launch())
                with self.assertRaisesRegex(ValueError,'UNSUPPORTED_IDENTITY_OVERRIDE'):
                    self.launch(dict(self.env,PYTHONEXECUTABLE=sys.executable))
        with self.supported(),patch.object(fixture.sysconfig,'get_config_var',return_value=''):
            self.assertNotIn('PYTHONEXECUTABLE',self.launch())

    def test_LC08_environment_isolation(self):
        before=dict(os.environ);base=dict(self.env)
        with self.supported():env=self.launch()
        self.assertEqual(before,dict(os.environ));self.assertEqual(base,self.env)
        self.assertIsNot(env,self.env)
        for key,value in base.items():self.assertEqual(value,env[key])

    def test_LC09_exact_scope_semantics(self):
        scope=fixture.current_source_qualification_scope(SOURCE)
        q={'schema_version':'AIPE_CURRENT_SOURCE_QUALIFICATION_V1','owner_scope':scope,
            'controller_ref':scope['controller_ref'],'argv':scope['argv'],'required_tests':scope['required_tests']}
        for condition in ('interpreter','controller_ref','controller_digest','required_tests','owner'):
            altered=deepcopy(q)
            if condition=='interpreter':
                altered['argv'][0]=str(Path(sys.executable).resolve())+'/different'
            elif condition=='controller_ref':altered['controller_ref']['ref']+='.different'
            elif condition=='controller_digest':altered['controller_ref']['sha256']='0'*64
            elif condition=='required_tests':altered['required_tests'].pop()
            else:altered['owner_scope']['owner']='different-owner'
            path=self.root/(condition+'.json');path.write_text(json.dumps(altered))
            proposal={'new_binding':{'skill_root':str(SOURCE)},'qualification_ref':fixture.pin(path)}
            with self.subTest(condition=condition),self.assertRaisesRegex(
                    fixture.issuer.AuthorityRejected,'QUALIFICATION_OWNER_SCOPE_MISMATCH'):
                fixture.inputs.qualified_source(proposal)
        # Even two literal aliases resolving to the same file remain unequal.
        alias=str(Path(sys.executable).parent/'..'/Path(sys.executable).parent.name/Path(sys.executable).name)
        self.assertEqual(Path(sys.executable).resolve(),Path(alias).resolve())
        self.assertNotEqual(sys.executable,alias)
        altered=deepcopy(q);altered['argv'][0]=alias
        path=self.root/'alias.json';path.write_text(json.dumps(altered))
        with self.assertRaisesRegex(fixture.issuer.AuthorityRejected,'QUALIFICATION_OWNER_SCOPE_MISMATCH'):
            fixture.inputs.qualified_source({'new_binding':{'skill_root':str(SOURCE)},'qualification_ref':fixture.pin(path)})

    def test_LC10_required_scope_preservation(self):
        scope=fixture.current_source_qualification_scope(SOURCE)
        self.assertEqual(142,len(scope['required_tests']))
        digest=hashlib.sha256(json.dumps(scope['required_tests'],separators=(',',':')).encode()).hexdigest()
        self.assertEqual('201a9b8a6be7593bdecc2dac8a939006b1628de40845abef94126ec42716863e',digest)
        self.assertNotIn('tests.m2.test_qualification_launch_context',scope['argv'])

    def test_LC11_supported_actual_startup(self):
        supported=(sys.platform=='darwin' and sys.implementation.name=='cpython'
            and sys.version_info[:3]==(3,9,6) and bool(fixture.sysconfig.get_config_var('PYTHONFRAMEWORK'))
            and sys.prefix==sys.base_prefix and not sys.flags.ignore_environment)
        if not supported:self.skipTest('Actual framework startup requires the reviewed macOS CPython3.9.6 host')
        # Deliberately isolated input; inherited launcher conflicts are tested in LC06.
        base=dict(self.env,PYTHONPATH=str(SOURCE/'scripts/lib'))
        env=self.launch(base)
        code=('import json,sys; from aipe_vnext_m2.governance.runtime_activation import current_source_qualification_scope; '
              'print(json.dumps({"executable":sys.executable,"scope":current_source_qualification_scope(sys.argv[1])}))')
        process=subprocess.run([sys.executable,'-B','-c',code,str(SOURCE)],env=env,
            capture_output=True,text=True,timeout=10)
        self.assertEqual(0,process.returncode,process.stderr)
        observed=json.loads(process.stdout)
        self.assertEqual(sys.executable,observed['executable'])
        self.assertEqual(fixture.current_source_qualification_scope(SOURCE),observed['scope'])
        print('LC11_STARTUP_OBSERVATION '+json.dumps(observed,sort_keys=True))

    def inherited_environment(self):
        env=dict(os.environ)
        env.update(self.env)
        env['PYTHONPATH']=str(SOURCE/'scripts/lib')
        return env

    def test_LC12_actual_framework_parent_environment(self):
        self.assertEqual('darwin',sys.platform)
        self.assertEqual('cpython',sys.implementation.name)
        self.assertEqual((3,9,6),sys.version_info[:3])
        self.assertTrue(fixture.sysconfig.get_config_var('PYTHONFRAMEWORK'))
        self.assertEqual(sys.prefix,sys.base_prefix)
        self.assertFalse(sys.flags.ignore_environment or sys.flags.no_site)
        before=dict(os.environ)
        self.assertIn('__PYVENV_LAUNCHER__',before)
        scope=fixture.current_source_qualification_scope(SOURCE)
        captured=scope['argv'][0]
        incoming=self.inherited_environment()
        original=dict(incoming)
        env=self.launch(incoming,interpreter=captured)
        self.assertEqual(before['__PYVENV_LAUNCHER__'],env['__PYVENV_LAUNCHER__'])
        self.assertEqual(captured,env['PYTHONEXECUTABLE'])
        self.assertTrue(before==dict(os.environ),'GLOBAL_ENV_CHANGED')
        self.assertTrue(original==incoming,'INPUT_ENV_CHANGED')
        code=('import json,os,sys; from aipe_vnext_m2.governance.runtime_activation import current_source_qualification_scope; '
            'print(json.dumps({"executable":sys.executable,"base_executable":sys._base_executable,'
            '"prefix":sys.prefix,"base_prefix":sys.base_prefix,'
            '"launcher":os.environ.get("__PYVENV_LAUNCHER__"),'
            '"scope":current_source_qualification_scope(sys.argv[1])}))')
        begin=time.monotonic()
        process=subprocess.run([sys.executable,'-B','-c',code,str(SOURCE)],env=env,
            capture_output=True,text=True,timeout=10)
        duration=time.monotonic()-begin
        self.assertEqual(0,process.returncode,process.stderr)
        observed=json.loads(process.stdout)
        self.assertEqual(captured,observed['executable'])
        self.assertEqual(scope,observed['scope'])
        print('LC12_INHERITED_OBSERVATION '+json.dumps({'parent_raw':captured,
            'parent_base':sys._base_executable,'parent_launcher':before['__PYVENV_LAUNCHER__'],
            'expected_launcher':str(Path(captured).parent.resolve()/Path(captured).name),
            'global_env_unchanged':before==dict(os.environ),'input_env_unchanged':original==incoming,
            'child_startup_seconds':duration,'child_timeout_seconds':10,'child':observed},sort_keys=True))

    def test_LC13_conflicting_launcher_representation(self):
        env=self.inherited_environment()
        launcher=env['__PYVENV_LAUNCHER__'];path=Path(launcher)
        alias=str(path.parent/'..'/path.parent.name/path.name)
        self.assertEqual(path.resolve(),Path(alias).resolve())
        foreign=self.root/'foreign-launcher';foreign.write_text('fixture');foreign.chmod(0o700)
        for value in ('',None,'relative/python','/nonexistent/launcher',str(foreign),alias,'bad\x00path'):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'UNEXPECTED_LAUNCHER_STATE'):
                self.launch(dict(env,**{'__PYVENV_LAUNCHER__':value}))
        with patch.object(fixture.sys,'_base_executable','/stale/base'):
            with self.assertRaisesRegex(ValueError,'UNEXPECTED_LAUNCHER_STATE'):self.launch(env)
        parent_env=dict(os.environ,**{'__PYVENV_LAUNCHER__':alias})
        with patch.object(fixture.os,'environ',parent_env):
            with self.assertRaisesRegex(ValueError,'UNEXPECTED_LAUNCHER_STATE'):self.launch(env)

    def test_LC14_conflicting_pythonexecutable(self):
        env=self.inherited_environment()
        for value in ('','/conflicting/interpreter',None):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'CONFLICTING_INTERPRETER_REPRESENTATION'):
                self.launch(dict(env,PYTHONEXECUTABLE=value))

    def test_LC15_stale_producer_interpreter(self):
        with self.assertRaisesRegex(ValueError,'PRODUCER_INTERPRETER_CHANGED'):
            self.launch(self.inherited_environment(),interpreter='/stale/producer')

    def test_LC16_unsupported_platform_or_interpreter(self):
        env=self.inherited_environment()
        cases=[('platform','linux'),('version_info',(3,9,7)),
            ('implementation',SimpleNamespace(name='pypy')),
            ('flags',SimpleNamespace(ignore_environment=1,no_site=0)),
            ('flags',SimpleNamespace(ignore_environment=1,no_site=0,isolated=1)),
            ('flags',SimpleNamespace(ignore_environment=0,no_site=1))]
        for key,value in cases:
            with self.subTest(key=key,value=value),patch.object(fixture.sys,key,value):
                with self.assertRaisesRegex(ValueError,'UNEXPECTED_LAUNCHER_STATE'):self.launch(env)
        with patch.object(fixture.sysconfig,'get_config_var',return_value=''):
            with self.assertRaisesRegex(ValueError,'UNEXPECTED_LAUNCHER_STATE'):self.launch(env)
        with patch.object(fixture.sys,'platform','linux'):
            self.assertNotIn('PYTHONEXECUTABLE',self.launch())

    def test_LC17_virtual_environment_context(self):
        with patch.object(fixture.sys,'prefix','/unsupported/venv'):
            with self.assertRaisesRegex(ValueError,'UNEXPECTED_LAUNCHER_STATE'):
                self.launch(self.inherited_environment())
            self.assertNotIn('PYTHONEXECUTABLE',self.launch())
            with self.assertRaisesRegex(ValueError,'UNSUPPORTED_IDENTITY_OVERRIDE'):
                self.launch(dict(self.env,PYTHONEXECUTABLE=sys.executable))

    def test_LC18_inherited_environment_isolation(self):
        before=dict(os.environ);incoming=self.inherited_environment();original=dict(incoming)
        env=self.launch(incoming)
        self.assertIsNot(env,incoming)
        self.assertTrue(before==dict(os.environ),'GLOBAL_ENV_CHANGED')
        self.assertTrue(original==incoming,'INPUT_ENV_CHANGED')
        for key in ('CODEX_THREAD_ID','AIPE_ISOLATED_CONSUMER_INPUT','PYTHONPATH',
                    'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE','AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT',
                    '__PYVENV_LAUNCHER__'):
            self.assertEqual(incoming[key],env[key])

    def test_LC19_original_qualification_scope_semantics(self):
        scope=fixture.current_source_qualification_scope(SOURCE)
        q={'schema_version':'AIPE_CURRENT_SOURCE_QUALIFICATION_V1','owner_scope':scope,
            'controller_ref':scope['controller_ref'],'argv':scope['argv'],'required_tests':scope['required_tests']}
        for key in ('owner_scope','controller_ref','argv','required_tests'):
            altered=deepcopy(q)
            if key=='owner_scope':altered[key]['owner']='different-owner'
            elif key=='controller_ref':altered[key]=dict(altered[key],sha256='0'*64)
            elif key=='argv':altered[key]=['/different/interpreter']+altered[key][1:]
            else:altered[key]=altered[key][:-1]
            path=self.root/(key+'.json');path.write_text(json.dumps(altered))
            with self.subTest(key=key),self.assertRaisesRegex(fixture.issuer.AuthorityRejected,'QUALIFICATION_OWNER_SCOPE_MISMATCH'):
                fixture.inputs.qualified_source({'new_binding':{'skill_root':str(SOURCE)},'qualification_ref':fixture.pin(path)})
        path=self.root/'pin.json';path.write_text(json.dumps(q));ref=fixture.pin(path)
        path.write_text(json.dumps(q)+'\n')
        with self.assertRaisesRegex(fixture.issuer.AuthorityRejected,'EVIDENCE_HASH_MISMATCH'):
            fixture.inputs.qualified_source({'new_binding':{'skill_root':str(SOURCE)},'qualification_ref':ref})

    def test_LC20_existing_regression_compatibility(self):
        names=unittest.defaultTestLoader.getTestCaseNames(type(self))
        for number in range(1,21):
            self.assertTrue(any(name.startswith('test_LC%02d_'%number) for name in names))
        scope=fixture.current_source_qualification_scope(SOURCE)
        self.assertIn('test_26_qualification_scope_cannot_be_weakened',scope['required_tests'])
        self.assertIn('test_27_qualification_controller_cannot_be_substituted',scope['required_tests'])
        self.assertNotIn('tests.m2.test_qualification_launch_context',scope['argv'])


if __name__=='__main__':unittest.main(verbosity=2)
