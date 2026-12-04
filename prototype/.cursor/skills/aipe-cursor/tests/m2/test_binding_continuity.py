"""Isolated nonauthoritative owner controls; never actual Host qualification."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import sys
import sysconfig
import unittest
from unittest.mock import patch
from concurrent.futures import ProcessPoolExecutor

SOURCE=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(SOURCE),str(SOURCE/'scripts/lib')]

from tests.m2 import test_role_question as fixtures
from tests.m2.test_role_question import local_need
from aipe_vnext_m2.production import role_authority as issuer
from aipe_vnext_m2.production import context_qualification as owner
from aipe_vnext_m2.production import binding_continuity as inputs
from aipe_vnext_m2.production.validation_evidence import pin, platform_provenance, subject, read_record, read_ref
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.governance.runtime_activation import (_prepare_production_quick_binding,
    _activate_prepared_production_quick_binding, resolve_active_production_quick_binding,
    _production_record_path, _production_pointer_path, current_source_qualification_scope)
from aipe_vnext_m2.governance.repository_bootstrap import initialize_production_runtime_repository_bootstrap
from aipe_vnext_m2.governance.repository_binding import bind_production_runtime_repository
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.inspection.runtime import inspect_runtime_authority

ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
import batch_b_real_host as harness


def _consumer_launch_environment(base_env, *, interpreter, registry, workspace):
    """Transport private producer representation; this does not authenticate an image."""
    env=dict(base_env)
    if env.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE')!='1':
        raise ValueError('PRIVATE_CONSUMER_LAUNCH_ONLY')
    configured=env.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT')
    if not isinstance(configured,str) or not configured:
        raise ValueError('PRIVATE_CONSUMER_ROOT_MISMATCH')
    try:
        registry_path=Path(registry).resolve(strict=True)
        workspace_path=Path(workspace).resolve(strict=True)
        configured_path=Path(configured).resolve(strict=True)
    except (OSError,ValueError,TypeError) as exc:
        raise ValueError('PRIVATE_CONSUMER_ROOT_MISMATCH') from exc
    if (not registry_path.is_dir() or not workspace_path.is_dir()
            or registry_path!=configured_path or registry_path==workspace_path
            or registry_path.parent!=workspace_path.parent):
        raise ValueError('PRIVATE_CONSUMER_ROOT_MISMATCH')
    if not isinstance(interpreter,str) or not interpreter or '\x00' in interpreter:
        raise ValueError('INTERPRETER_PATH_INVALID')
    path=Path(interpreter)
    if not path.is_absolute():raise ValueError('INTERPRETER_PATH_INVALID')
    if interpreter!=sys.executable:raise ValueError('PRODUCER_INTERPRETER_CHANGED')
    try:
        if not path.resolve(strict=True).is_file():raise ValueError('INTERPRETER_PATH_INVALID')
    except OSError as exc:
        raise ValueError('INTERPRETER_PATH_INVALID') from exc
    if not os.access(path,os.X_OK):raise ValueError('INTERPRETER_NOT_EXECUTABLE')
    inherited=env.get('PYTHONEXECUTABLE')
    if 'PYTHONEXECUTABLE' in env and inherited!=interpreter:
        raise ValueError('CONFLICTING_INTERPRETER_REPRESENTATION')
    supported=(sys.platform=='darwin' and sys.implementation.name=='cpython'
        and sys.version_info[:3]==(3,9,6) and bool(sysconfig.get_config_var('PYTHONFRAMEWORK'))
        and sys.prefix==sys.base_prefix and not sys.flags.ignore_environment)
    if '__PYVENV_LAUNCHER__' in env:
        # Framework launcher context is representation transport, not image authentication.
        if not supported or sys.flags.no_site:
            raise ValueError('UNEXPECTED_LAUNCHER_STATE')
        launcher=env['__PYVENV_LAUNCHER__']
        if not isinstance(launcher,str) or not launcher or '\x00' in launcher:
            raise ValueError('UNEXPECTED_LAUNCHER_STATE')
        try:
            launcher_path=Path(launcher)
            # pythonw.c resolves the entry directory and preserves the file name.
            expected=str(path.parent.resolve(strict=True)/path.name)
            consistent=(launcher_path.is_absolute() and launcher==expected
                and launcher==os.environ.get('__PYVENV_LAUNCHER__')
                and launcher==getattr(sys,'_base_executable',None)
                and launcher_path.resolve(strict=True)==path.resolve(strict=True)
                and launcher_path.is_file() and os.access(launcher_path,os.X_OK))
        except (OSError,ValueError,RuntimeError):
            consistent=False
        if not consistent:raise ValueError('UNEXPECTED_LAUNCHER_STATE')
    # A Python home override makes this framework startup context unverified.
    if 'PYTHONHOME' in env:raise ValueError('UNEXPECTED_PYTHONHOME')
    if supported:env['PYTHONEXECUTABLE']=interpreter
    elif 'PYTHONEXECUTABLE' in env:raise ValueError('UNSUPPORTED_IDENTITY_OVERRIDE')
    return env


def competing_register(proposal):
    try:
        return ('WINNER',owner.register_binding_continuity(proposal,expected_revision=0))
    except (issuer.AuthorityRejected,ValueError,OSError,KeyError) as exc:
        return ('REJECTED',str(exc))


_PUBLISHER_CONTROL=None


def competing_publish(_):
    current,relation,envelope,proposal=_PUBLISHER_CONTROL
    try:
        role=issuer.fresh_publisher_entry(current,relation,envelope=envelope)
        ref,receipt=owner.publish_fresh_publisher_delegation(role,expires_at=proposal['valid_until'],
                                                         publication_controller=proposal['publisher_controller'])
        return ('WINNER',ref,receipt)
    except (issuer.AuthorityRejected,ValueError) as exc:
        return ('REJECTED',str(exc),None)


class HostCwdCompatibilityTests(unittest.TestCase):
    """Disposable synthetic verifier inputs; never real Host acceptance evidence."""
    def setUp(self):
        import tempfile
        self.temp=tempfile.TemporaryDirectory(prefix='aipe-cwd-synthetic-')
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name).resolve()
        self.root=self.base/'project space'
        self.controller=self.root/'tests/m2/test_binding_continuity.py'
        self.controller.parent.mkdir(parents=True)
        self.controller.write_text('# ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE\n')
        self.env=patch.dict(os.environ,{'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE':'1',
            'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT':str(self.base/'registry')})
        self.env.start();self.addCleanup(self.env.stop)
        self.scope=current_source_qualification_scope(self.root)
        self.log=self.base/'synthetic.log'
        self.log.write_text('\n'.join(self.scope['required_tests'])+'\nRan '+str(len(self.scope['required_tests']))+' tests\nOK\n')
        inv=inputs.inventory(self.root)
        self.result={'schema_version':'AIPE_SOURCE_QUALIFICATION_RESULT_V1',
            'owner_scope':self.scope,'run_id':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE',
            'cwd':str(self.root),'source_before':inv,'source_after':inv,'exit_code':0,
            'failures':0,'errors':0,'tests':len(self.scope['required_tests']),
            'argv':self.scope['argv'],'controller_ref':pin(self.controller),'log_ref':pin(self.log)}
        self.result_path=self.base/'synthetic-result.json'
        self.result_path.write_text(json.dumps(self.result))
        self.qualified={'schema_version':'AIPE_CURRENT_SOURCE_QUALIFICATION_V1',
            'owner_scope':self.scope,'controller_ref':pin(self.controller),'argv':self.scope['argv'],
            'required_tests':self.scope['required_tests'],'result_ref':pin(self.result_path),
            'run_id':self.result['run_id'],'valid_until':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
            'command':['/bin/zsh','-lc',shlex.join([sys.executable,'-B',str(self.controller),
                'current-source-qualification','--run-id',self.result['run_id'],'--evidence-root',str(self.base)])]}
        receipt={'schema_version':'AIPE_SOURCE_QUALIFICATION_RECEIPT_V1',
            'run_id':self.result['run_id'],'result_ref':pin(self.result_path),
            'controller_ref':pin(self.controller),'cwd':str(self.root),
            'argv':self.scope['argv'],'log_ref':pin(self.log)}
        self.item={'type':'CommandExecution','status':'completed','exit_code':0,
            'command':self.qualified['command'],'cwd':self.root.as_uri(),
            'aggregated_output':json.dumps(receipt,sort_keys=True)}
        self.rows=[{'ordinal':1,'type':'session_meta','payload':{
            'id':'synthetic-cwd-thread','session_id':'synthetic-cwd-thread',
            'thread_source':'user','originator':'Codex Desktop'}},
            {'ordinal':2,'type':'event_msg','payload':{'item':self.item}}]
        self.platform=self.base/'synthetic-platform.jsonl'
        self.qualified_path=self.base/'synthetic-input.json'
        self.proposal={'new_binding':{'skill_root':str(self.root)},
            'valid_until':(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()}
        self._save_platform();self._save_qualified()

    def _save_platform(self):
        self.platform.write_text(''.join(json.dumps(row)+'\n' for row in self.rows))
        raw=self.platform.read_bytes()
        self.qualified['platform_ref']={'path':str(self.platform),'prefix_bytes':len(raw),
            'prefix_sha256':hashlib.sha256(raw).hexdigest(),'thread_id':'synthetic-cwd-thread',
            'synthetic':True,'source':'CodexHumanDecisionAdapter._read'}

    def _save_qualified(self):
        self.qualified_path.write_text(json.dumps(self.qualified))
        self.proposal['qualification_ref']=pin(self.qualified_path)

    def test_cwd_positive_exact_local_representations(self):
        expected='/project space/\u4e2d\u6587'
        values=[expected,'file:///project%20space/%E4%B8%AD%E6%96%87',
            'file:/project%20space/%e4%b8%ad%e6%96%87',
            'file://localhost/project%20space/%E4%B8%AD%E6%96%87']
        for value in values:
            with self.subTest(value=value):self.assertTrue(inputs._host_cwd_matches(value,expected))
        self.assertTrue(inputs._host_cwd_matches('/project%20space','/project%20space'))
        self.assertTrue(inputs._host_cwd_matches('file:///project+space','/project+space'))
        self.assertTrue(inputs._host_cwd_matches('file:///','/'))

    def test_cwd_negative_strict_uri_subset(self):
        expected='/project space'
        values=[None,1,{},[],b'/project space','', 'project space','file:project%20space',
            'https:///project%20space','FILE:///project%20space',
            'file://remote/project%20space','file://%6cocalhost/project%20space',
            'file://user@localhost/project%20space','file://localhost:80/project%20space',
            'file://LOCALHOST/project%20space','file://localhost',
            'file:////project%20space','file://localhost//project%20space',
            'file:///project%','file:///project%2','file:///project%GG',
            'file:///project%2520space','file:///project%2fspace','file:///project%2Fspace',
            'file:///project%5cspace','file:///project%5Cspace','file:///project\\space',
            'file:///project%20space/.','file:///project%20space/../project%20space',
            'file:///./project%20space','file:///%2e/project%20space',
            'file:///%2e%2e/project%20space','file:///project%20space//',
            'file:///project%20space/','file:///project%20space?',
            'file:///project%20space?query','file:///project%20space#',
            'file:///project%20space#fragment','file:///project%FFspace',
            'file:///project%C0%AFspace','file:///project%ED%A0%80space',
            'file:///project%00space','file:///project%0Aspace','file:///project%C2%85space',
            'file:///project space','file:///project\nspace','file:///project\x00space',
            'file:///project\x7fspace','file:///project[space]',
            'file:///project%20space-adjacent','file:///alias',
            'file:///PROJECT%20space','file:///%EF%BC%8Fproject%20space']
        for value in values:
            with self.subTest(value=value):self.assertFalse(inputs._host_cwd_matches(value,expected))
        for value in ('/x\x00','/x\n','/x\x7f'):
            with self.subTest(value=value):self.assertFalse(inputs._host_cwd_matches(value,value))
        self.assertFalse(inputs._host_cwd_matches('file:///project%20space','/other'))
        self.assertFalse(inputs._host_cwd_matches('file:///project%20space','relative'))
        self.assertFalse(inputs._host_cwd_matches('file:///project%20space',None))

    def test_verifier_accepts_local_cwd_without_evidence_mutation(self):
        for value in (str(self.root),self.root.as_uri(),'file:'+self.root.as_uri()[7:],
                      'file://localhost'+self.root.as_uri()[7:]):
            with self.subTest(value=value):
                self.item['cwd']=value;self._save_platform();self._save_qualified()
                before={p:p.read_bytes() for p in (self.platform,self.result_path,self.qualified_path,self.log,self.controller)}
                rows=deepcopy(self.rows)
                self.assertEqual(self.qualified,inputs.qualified_source(self.proposal))
                self.assertEqual(rows,self.rows)
                self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_verifier_rejects_wrong_or_malformed_cwd(self):
        for value in (None,{},str(self.root)+'-adjacent',self.root.as_uri()+'-adjacent',
                      self.root.as_uri().replace('%20','%2520'),'file://remote'+self.root.as_uri()[7:]):
            with self.subTest(value=value):
                self.item['cwd']=value;self._save_platform();self._save_qualified()
                with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_EXECUTION_NOT_PROVEN'):
                    inputs.qualified_source(self.proposal)
        alias=self.base/'alias';alias.symlink_to(self.root,target_is_directory=True)
        self.item['cwd']=alias.as_uri();self._save_platform();self._save_qualified()
        with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_EXECUTION_NOT_PROVEN'):
            inputs.qualified_source(self.proposal)

    def test_verifier_retains_command_receipt_and_completion_checks(self):
        original=deepcopy(self.item)
        for field,value in (('command',['/bin/true']),('status','started'),('exit_code',1),
                            ('aggregated_output','wrong receipt'),
                            ('aggregated_output',original['aggregated_output']+'\n'+original['aggregated_output'])):
            with self.subTest(field=field,value=value):
                self.item.clear();self.item.update(deepcopy(original));self.item[field]=value
                self._save_platform();self._save_qualified()
                with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_EXECUTION_NOT_PROVEN'):
                    inputs.qualified_source(self.proposal)
        self.item.clear();self.item.update(original)
        self.rows.append({'ordinal':3,'type':'event_msg','payload':{'item':deepcopy(original)}})
        self._save_platform();self._save_qualified()
        with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_EXECUTION_NOT_PROVEN'):
            inputs.qualified_source(self.proposal)

    def test_verifier_retains_identity_scope_command_and_expiry_checks(self):
        original=deepcopy(self.qualified)
        for field,value,error in (
            ('valid_until','2000-01-01T00:00:00+00:00','CONTINUITY_STALE'),
            ('required_tests',self.scope['required_tests'][:-1],'QUALIFICATION_OWNER_SCOPE_MISMATCH'),
            ('owner_scope',{},'QUALIFICATION_OWNER_SCOPE_MISMATCH'),
            ('controller_ref',pin(self.log),'QUALIFICATION_OWNER_SCOPE_MISMATCH'),
            ('command',['/bin/true'],'QUALIFICATION_CONTROLLER_INVALID')):
            with self.subTest(field=field):
                self.qualified=deepcopy(original);self.qualified[field]=value;self._save_qualified()
                with self.assertRaisesRegex(issuer.AuthorityRejected,error):inputs.qualified_source(self.proposal)
        self.qualified=original;self._save_qualified()
        self.proposal['valid_until']=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
        with self.assertRaisesRegex(issuer.AuthorityRejected,'CONTINUITY_STALE'):inputs.qualified_source(self.proposal)
        self.proposal['valid_until']=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()
        (self.root/'source-drift.txt').write_text('drift')
        with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_RESULT_INVALID'):inputs.qualified_source(self.proposal)

    def test_verifier_retains_platform_prefix_thread_and_provenance_checks(self):
        original=deepcopy(self.rows[0]['payload'])
        for field,value in (('originator','untrusted'),('thread_source','agent'),
                            ('id','foreign-thread'),('session_id','foreign-thread')):
            with self.subTest(field=field):
                self.rows[0]['payload']=dict(original);self.rows[0]['payload'][field]=value
                self._save_platform();self._save_qualified()
                with self.assertRaisesRegex(issuer.AuthorityRejected,'PLATFORM_CONTEXT_NOT_VERIFIED'):
                    inputs.qualified_source(self.proposal)
        self.rows[0]['payload']=original;self._save_platform();self._save_qualified()
        self.platform.write_text(self.platform.read_text().replace('Codex Desktop','untrusted'))
        with self.assertRaisesRegex(issuer.AuthorityRejected,'PLATFORM_PREFIX_CHANGED'):inputs.qualified_source(self.proposal)


class BindingContinuityTests(unittest.TestCase):
    """One retained fixture/finding across the entire suite; no lineage resets."""
    @classmethod
    def setUpClass(cls):
        cls.fx=fixtures.RoleQuestionIntegrationTests();cls.fx.setUp()
        f=cls.fx;f.fx.decide(f.s,f.a)
        cls.env=patch.dict(os.environ,{'CODEX_THREAD_ID':f.a.thread_id});cls.env.start()
        initial_app=getattr(cls,'INITIAL_APP',0)
        i=f.implementation();i.write_text('production','app.txt',str(initial_app),decision_need=local_need())
        produced=i.emit('IMPLEMENTATION_EVIDENCE','Isolated initial app='+str(initial_app))
        v=i.handoff('VALIDATION',evidence_refs=[produced])
        initial_provider=harness.provider(v,'DETERMINISTIC_TESTS')
        if getattr(cls,'POSITIVE_P03',False):
            from aipe_vnext_m2.production.validation import ValidatorProvider
            def initial_provider_defect(inputs):
                actual=int((Path(v.descriptor()['domain_roots']['production'])/'app.txt').read_text())
                return {'runner_status':'COMPLETE','observed':actual,'fixture_expected':0,
                    'test_result':'PASS' if actual==0 else 'FAIL','action_result':{'effect':'NONE'}}
            initial_provider=ValidatorProvider('isolated-initial-expectation-defect','DETERMINISTIC_TESTS',initial_provider_defect)
        failed=v.validate(harness.request(v,producer_context=f.a.thread_id,label='sfc-initial'),
                          initial_provider).to_dict()
        cls.finding=failed['evidence_ref'];finding_row=read_record(cls.finding)
        if getattr(cls,'POSITIVE_P03',False):
            assert initial_app==1 and finding_row['payload']['failure_classification']=='VALIDATION_EXPECTATION_DEFECT'
        c=v.handoff('CORRECTIVE',evidence_refs=[cls.finding],findings=[finding_row['evidence_id']],envelope=f.envelope(v))
        cls.old_role=c;cls.envelope=f.envelope(c)
        predecessor=c.emit('CORRECTIVE_EVIDENCE','Original isolated finding continuation')
        predecessor={k:predecessor[k] for k in ('ref','sha256')}
        cls.p2=secrets.token_hex(16)
        f.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'McpToolCall',
            'server':'codex_app','tool':'create_thread','status':'completed',
            'arguments':{'target':{'type':'projectless'},'prompt':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'},
            'result':{'isError':False,'content':[{'type':'text','text':json.dumps({'threadId':cls.p2,'hostId':'local'})}]}}})
        creation=platform_provenance(c)
        cls.old_ref=owner.register_delegation(c,context_id=cls.p2,requested_role='CORRECTIVE',
            creation_ref=creation,predecessor_ref=predecessor,evidence_refs=[predecessor,cls.finding],
            replacement_reason='Same original isolated corrective finding',
            expires_at=(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat())
        f.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(owner.delegation_publication_receipt(c,cls.old_ref))}})
        # Prove expiry with the original reader in real UTC. Fresh child owners
        # must not inherit a globally shifted test clock or future issued_at.
        import time
        historical_body,historical_record=owner._delegation(f.working,cls.old_ref)
        expires=datetime.fromisoformat(historical_body['expires_at'])
        history_before=inputs.inventory(f.a.runtime.workspace)
        retry_before=owner.retry_facts(f.outputs/'evidence')
        deadline=time.monotonic()+130
        while datetime.now(timezone.utc)<=expires:
            if time.monotonic()>=deadline:raise AssertionError('ISOLATED_HISTORY_EXPIRY_WAIT_EXCEEDED')
            time.sleep(min(10,max(0.01,(expires-datetime.now(timezone.utc)).total_seconds()+0.01)))
        try:owner._delegation(f.working,cls.old_ref)
        except issuer.AuthorityRejected as exc:
            if str(exc)!='QUALIFICATION_BLOCKED:STALE':raise
        else:raise AssertionError('EXPIRED_HISTORY_ACCEPTED')
        assert pin(Path(cls.old_ref['ref']))==cls.old_ref
        assert inputs.inventory(f.a.runtime.workspace)==history_before
        assert owner.retry_facts(f.outputs/'evidence')==retry_before
        print('ACTUAL_OLD_DELEGATION_EXPIRY_PROOF '+json.dumps({'ref':cls.old_ref,
            'expiry':historical_body['expires_at'],'reader_diagnostic':'QUALIFICATION_BLOCKED:STALE',
            'history_byte_identity':True,'retry_usage_reset':False,'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'}),flush=True)
        cls.workspace=f.a.runtime.workspace;cls.registry=Path(os.environ['AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT'])
        old=f.a.runtime.production_binding.descriptor();old_root=Path(old['skill_root'])
        cls.archive=cls.workspace.parent/'retained-source'
        shutil.copytree(old_root,cls.archive,ignore=shutil.ignore_patterns('__pycache__','.pytest_cache','*.pyc','.DS_Store'))
        newroot=cls.workspace.parent/'corrected-source'
        shutil.copytree(cls.archive,newroot)
        quick=newroot/'scripts/lib/aipe_vnext_m2/production/quick.py'
        quick.write_text(quick.read_text()+'\n# Isolated runtime-only continuity control.\n')
        auth=cls.workspace.parent/'source-authorization.txt'
        auth.write_text('AUTHORIZED_FINAL_IMPLEMENTATION_SCOPE_A_TO_E same-fixture isolated source corrective '
                        'PASS_FOCUSED_ARCHITECTURE_REREVIEW CONTINUITY_CONTRACT.md IMPLEMENTATION_HANDOFF.md')
        f.fx.log.write('response_item',{'type':'message','role':'user','content':[
            {'type':'input_text','text':auth.read_text()}]})
        archroot=cls.workspace.parent/'architecture';archroot.mkdir()
        archrefs=[]
        for name in ('CONTEXT_RECOVERY.md','CONTINUITY_CONTRACT.md','FOCUSED_REREVIEW_PACKET.md','IMPLEMENTATION_HANDOFF.md'):
            path=archroot/name;path.write_text('ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE '+name);archrefs.append(pin(path))
        reviewer=secrets.token_hex(16)
        appointment=archroot/'reviewer-appointment.txt'
        appointment.write_text('ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE Human designates this Independent Architecture Reviewer '
                               'for same-fixture source/binding continuity: CONTINUITY_CONTRACT.md '
                               'IMPLEMENTATION_HANDOFF.md FOCUSED_REREVIEW_PACKET.md. No runtime Role or authority.')
        report=archroot/'review.md';report.write_text('PASS_FOCUSED_ARCHITECTURE_REREVIEW isolated fixture')
        review={'result':'PASS_FOCUSED_ARCHITECTURE_REREVIEW','subject':'same-fixture source/binding continuity relation',
                'contract_disposition':'ACCEPTED_AT_ARCHITECTURE_LAYER','reviewer':{'current_context':reviewer,
                    'human_request':{'path':str(appointment),'sha256':pin(appointment)['sha256']}},
                'inputs':[{'path':ref['ref'],'sha256':ref['sha256']} for ref in archrefs],
                'report':{'path':str(report),'sha256':pin(report)['sha256']},
                'runtime_premise':{'current_binding_hash':old['binding_hash'],
                    'candidate_tuple':{k:f.a.runtime.repository.read(f.a.runtime.candidate_id)[k]
                                       for k in ('candidate_id','candidate_version','candidate_hash')}},
                'current_protected_snapshot':{str(cls.workspace/name):digest
                                              for name,digest in inputs.inventory(cls.workspace).items()}}
        reviewpath=archroot/'review.json';reviewpath.write_text(json.dumps(review))
        reviewlog=cls.workspace.parent/'reviewer.jsonl'
        meta=json.loads(Path(platform_provenance(c)['path']).read_text().splitlines()[0])
        meta['payload'].update(id=reviewer,session_id=reviewer)
        rows=[meta,{'ordinal':2,'type':'response_item','payload':{'role':'user',
              'content':[{'type':'input_text','text':appointment.read_text()}]}}]
        for number,path in enumerate((report,reviewpath),3):
            rows.append({'ordinal':number,'type':'event_msg','payload':{'type':'item_completed','item':{
                'type':'FileChange','status':'completed','changes':{str(path):{'type':'add','content':path.read_text()}}}}})
        reviewlog.write_text(''.join(json.dumps(row)+'\n' for row in rows))
        raw=reviewlog.read_bytes();reviewproof={'thread_id':reviewer,'path':str(reviewlog),'prefix_bytes':len(raw),
            'prefix_sha256':hashlib.sha256(raw).hexdigest(),'synthetic':True,'source':'CodexHumanDecisionAdapter._read'}
        qualification=cls.workspace.parent/'qualification.json'
        log=cls.workspace.parent/'qualification.log'
        scope=current_source_qualification_scope(newroot)
        cls._consumer_interpreter=scope['argv'][0]
        log.write_text(''.join(name+' ... ok\n' for name in scope['required_tests'])+'Ran '+str(len(scope['required_tests']))+' tests in 0.1s\nOK\n')
        controller=pin(newroot/'tests/m2/test_binding_continuity.py');run_id=secrets.token_hex(16)
        result_path=cls.workspace.parent/'qualification-result.json';inv=inputs.inventory(newroot)
        argv=scope['argv']
        result={'schema_version':'AIPE_SOURCE_QUALIFICATION_RESULT_V1','owner_scope':scope,'run_id':run_id,'cwd':str(newroot),
                'source_before':inv,'source_after':inv,'exit_code':0,'tests':len(scope['required_tests']),'errors':0,'failures':0,
                'argv':argv,'log_ref':pin(log),'controller_ref':controller}
        result_path.write_text(json.dumps(result))
        command=['/bin/zsh','-lc',shlex.join([sys.executable,'-B',controller['ref'],'current-source-qualification',
                 '--run-id',run_id,'--evidence-root',str(result_path.parent)])]
        receipt={'schema_version':'AIPE_SOURCE_QUALIFICATION_RECEIPT_V1','run_id':run_id,'result_ref':pin(result_path),
                 'controller_ref':controller,'cwd':str(newroot),'argv':argv,'log_ref':pin(log)}
        f.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':command,'cwd':str(newroot),'status':'completed','exit_code':0,'aggregated_output':json.dumps(receipt,sort_keys=True)}})
        origin=platform_provenance(c)
        valid_until=(datetime.now(timezone.utc)+timedelta(hours=24)).isoformat()
        qualification.write_text(json.dumps({'schema_version':'AIPE_CURRENT_SOURCE_QUALIFICATION_V1',
            'run_id':run_id,'result_ref':pin(result_path),'platform_ref':origin,'command':command,'argv':argv,
            'controller_ref':controller,'required_tests':scope['required_tests'],'owner_scope':scope,'valid_until':valid_until,
            'evidence_class':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'}))
        new=_prepare_production_quick_binding(skill_root=newroot,qualification_hash=pin(qualification)['sha256'])
        _activate_prepared_production_quick_binding(new.binding_id)
        history=cls.workspace.parent/'working-history.json'
        history.write_bytes((cls.workspace/'human-decisions/working.json').read_bytes())
        candidate=f.a.runtime.repository.read(f.a.runtime.candidate_id)
        body=json.loads(json.loads(Path(cls.old_ref['ref']).read_text())['claim'])
        old_inventory=inputs.inventory(cls.archive);new_inventory=inputs.inventory(newroot)
        diff={name:{'old':old_inventory.get(name),'new':digest} for name,digest in new_inventory.items()
              if old_inventory.get(name)!=digest}
        src=newroot/'scripts/lib/aipe_vnext_m2/production/publisher_reentry.py'
        controller={'source_ref':pin(src),'cwd':str(src.parent),
            'command':['/bin/zsh','-lc',shlex.join([sys.executable,'-B',str(src),'publisher-reentry'])]}
        cls.proposal={'schema_version':inputs.SCHEMA,'nonce':secrets.token_hex(24),
            'workspace':str(cls.workspace),'repository_root':str(f.a.runtime.repository.root),'registry':str(cls.registry),
            'candidate_id':candidate['candidate_id'],'fixed_subject':body['fixed_subject'],
            'product_session_id':json.loads((cls.workspace/'human-decisions/session.json').read_text())['product_session_id'],
            'session_ref':pin(cls.workspace/'human-decisions/session.json'),
            'formal_ref':pin(cls.workspace/'human-decisions/formal-state.json'),'working_history_ref':pin(history),
            'candidate_inventory':inputs.inventory(f.a.runtime.repository.root),'decision_hash':canonical_hash(candidate['decisions']),
            'historical_delegation_ref':cls.old_ref,'finding_ref':cls.finding,'retry_refs':owner.retry_facts(f.outputs/'evidence'),
            'usage_refs':[pin(path) for path in sorted((f.outputs/'evidence/VALIDATION').glob('*.json'))
                          if 'AIPE_VALIDATION_EVIDENCE_V1' in json.loads(path.read_text()).get('claim','')],
            'old_binding':old,'old_binding_record_ref':pin(_production_record_path(old['binding_id'])),
            'old_source_root':str(old_root),'old_source_inventory':old_inventory,'retained_source_root':str(cls.archive),
            'new_binding':new.descriptor(),'current_pointer_ref':pin(_production_pointer_path()),
            'qualification_ref':pin(qualification),'authorization_ref':pin(auth),'authorization_platform_ref':origin,
            'architecture_refs':archrefs,'architecture_review_evidence_ref':pin(reviewpath),'architecture_platform_ref':reviewproof,'corrective_diff':diff,
            'protected_inventory':{name:digest for name,digest in inputs.inventory(cls.workspace).items()
                                   if name!='human-decisions/working.json'},
            'publisher_context':f.a.thread_id,'publisher_controller':controller,'receiver_controllers':[],
            'consumer_scopes':['facts','publisher','CORRECTIVE','VALIDATION','AUDIT'],
            'valid_until':valid_until,'expected_revision':0}
        # Simulate the old process exit without importing or exporting its key.
        cls.key_patch=patch.object(issuer,'_KEY',secrets.token_bytes(32));cls.key_patch.start()
        f.a.runtime._e2_live_roles={}

    @classmethod
    def tearDownClass(cls):
        cls.key_patch.stop();cls.env.stop();cls.fx.tearDown()

    def assert_rejected(self, change, reason):
        p=deepcopy(self.proposal);change(p)
        before=inputs.inventory(self.workspace)
        with self.assertRaisesRegex((issuer.AuthorityRejected,ValueError),reason):
            owner.assess_binding_continuity(p)
        self.assertEqual(before,inputs.inventory(self.workspace))

    def test_00_positive_owner_preflight(self):
        result=owner.assess_binding_continuity(self.proposal)
        self.assertFalse(result['authority_granted'])

    def test_01_expired_delegation_replay(self):
        with self.assertRaisesRegex(issuer.AuthorityRejected,'STALE'):owner._delegation(self.fx.working,self.old_ref)

    def test_02_old_role_replay(self):
        with self.assertRaisesRegex(issuer.AuthorityRejected,'UNISSUED'):self.old_role.descriptor()

    def test_03_wrong_finding(self):self.assert_rejected(lambda p:p.update(finding_ref=p['historical_delegation_ref']),'CONTINUITY_FINDING_MISMATCH')
    def test_04_finding_drift(self):self.assert_rejected(lambda p:p['finding_ref'].update(sha256='0'*64),'CONTINUITY_FINDING_MISMATCH')
    def test_05_Candidate_drift(self):self.assert_rejected(lambda p:p['fixed_subject']['candidate_ref'].update(candidate_hash='0'*64),'CONTINUITY_SUBJECT_MISMATCH')
    def test_06_binding_drift(self):self.assert_rejected(lambda p:p['new_binding'].update(binding_hash='0'*64),'CURRENT_BINDING_NOT_QUALIFIED')
    def test_07_project_drift(self):self.assert_rejected(lambda p:p.update(workspace=str(self.workspace.parent)),'CONTINUITY_PRIVATE_FIXTURE_REQUIRED')
    def test_08_retry_mismatch(self):self.assert_rejected(lambda p:p['retry_refs'].append(p['finding_ref']),'CONTINUITY_RETRY_MISMATCH')
    def test_09_usage_mismatch(self):self.assert_rejected(lambda p:p.update(usage_refs=[]),'CONTINUITY_USAGE_UNPROVEN')
    def test_10_protected_artifact_drift(self):self.assert_rejected(lambda p:p['protected_inventory'].update({'e2-owned/code/app.txt':'0'*64}),'PROTECTED_STATE_CHANGED')
    def test_11_stale_assessment(self):self.assert_rejected(lambda p:p.update(valid_until='2000-01-01T00:00:00+00:00'),'CONTINUITY_STALE')
    def test_12_unauthorized_context(self):self.assert_rejected(lambda p:p.update(publisher_context='foreign'),'CONTINUITY_UNAUTHORIZED_CONTEXT')
    def test_13_foreign_relation(self):self.assert_rejected(lambda p:p.update(registry=str(self.workspace)),'CONTINUITY_PRIVATE_FIXTURE_REQUIRED')
    def test_14_type_confusion(self):self.assert_rejected(lambda p:p.update(accepted=True),'CONTINUITY_CALLER_AUTHORITY_INVALID')
    def test_15_old_source_drift(self):self.assert_rejected(lambda p:p['old_source_inventory'].update({'scripts/lib/aipe_vnext_m2/production/quick.py':'0'*64}),'PREVIOUS_BINDING_NOT_VERIFIED')
    def test_16_unqualified_source(self):self.assert_rejected(lambda p:p['qualification_ref'].update(sha256='0'*64),'EVIDENCE_HASH_MISMATCH')
    def test_17_legacy_without_relation_denies(self):
        from aipe_vnext_m2.gates.formal import FormalGateRejected
        repository=self.fx.a.runtime.repository
        binding=resolve_active_production_quick_binding()
        rb=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repository,binding),repository)
        with self.assertRaisesRegex(FormalGateRejected,'RESTORED_FORMAL_SESSION_MISMATCH'):
            FormalProductGateRuntime(self.workspace,repository,rb,binding,self.proposal['candidate_id'])

    def test_18_partial_protection(self):
        self.assert_rejected(lambda p:p.update(protected_inventory={}), 'PROTECTED_STATE_CHANGED_OR_UNPROVEN')

    def test_19_cross_root_protection(self):
        self.assert_rejected(lambda p:p['protected_inventory'].update({'../foreign':'0'*64}),
                             'CONTINUITY_CROSS_ROOT_INVALID')

    def test_20_noncanonical_Human_ref(self):
        self.assert_rejected(lambda p:p.update(session_ref=p['formal_ref']),'CONTINUITY_OWNER_LOCATOR_INVALID')

    def test_21_unrelated_Architecture_reviewer(self):
        self.assert_rejected(lambda p:p['architecture_platform_ref'].update(thread_id=p['publisher_context']),
                             'CONTINUITY_REVIEW_PROVENANCE_INVALID')

    def test_28_missing_native_reviewer_appointment_denies(self):
        p=deepcopy(self.proposal)
        review=inputs.read(p['architecture_review_evidence_ref'])
        del review['reviewer']['human_request']
        target=self.workspace.parent/'missing-appointment-review.json'
        target.write_text(json.dumps(review))
        p['architecture_review_evidence_ref']=pin(target)
        with self.assertRaisesRegex(issuer.AuthorityRejected,'CONTINUITY_REVIEW_APPOINTMENT_NOT_VERIFIED'):
            owner.assess_binding_continuity(p)
        self.assertEqual(self.old_ref['sha256'],pin(Path(self.old_ref['ref']))['sha256'])

    def test_22_Candidate_owner_exact_tuple(self):
        p=deepcopy(self.proposal);p['fixed_subject']['candidate_ref']['candidate_hash']='0'*64
        with self.assertRaisesRegex(issuer.AuthorityRejected,'CONTINUITY_CANDIDATE_MISMATCH'):
            self.fx.a.runtime.repository.assess_candidate_binding_consumption(p)

    def test_23_wrong_qualification_command(self):
        p=deepcopy(self.proposal)
        qualified=inputs.read(p['qualification_ref']);qualified['command']=['/bin/true']
        path=self.workspace.parent/'invalid-command-qualification.json';path.write_text(json.dumps(qualified))
        p['qualification_ref']=pin(path)
        with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_CONTROLLER_INVALID'):
            inputs.qualified_source(p)

    def test_24_source_drift_at_relation_commit_fence(self):
        from aipe_vnext_m2.kernel.protected_paths import ShadowWriter
        original=ShadowWriter.write_text
        source=Path(self.proposal['new_binding']['skill_root'])/'scripts/lib/aipe_vnext_m2/production/quick.py'
        before=source.read_bytes()
        def inject(writer,relative,content,**kwargs):
            fence=kwargs.get('before_commit')
            if fence is not None and str(relative).endswith('.continuity'):
                def drift():
                    source.write_bytes(before+b'\n# actual final-fence drift\n')
                    try:fence()
                    finally:source.write_bytes(before)
                kwargs['before_commit']=drift
            return original(writer,relative,content,**kwargs)
        state=(self.workspace/'human-decisions/working.json').read_bytes()
        with patch.object(ShadowWriter,'write_text',inject):
            with self.assertRaisesRegex((ValueError,issuer.AuthorityRejected),'STALE|QUALIFICATION|QUALIFIED|BINDING'):
                owner.register_binding_continuity(self.proposal,expected_revision=0)
        self.assertEqual(state,(self.workspace/'human-decisions/working.json').read_bytes())
        self.assertEqual(before,source.read_bytes())
        self.assertFalse(list((self.workspace/'e2-owned/evidence/.binding-continuity').glob('*.continuity')))

    def test_25_controller_entrypoint_missing_input_denies(self):
        import subprocess
        env=dict(os.environ);env.pop('AIPE_PRIVATE_PUBLISHER_REENTRY_INPUT',None)
        source=self.proposal['publisher_controller']['source_ref']['ref']
        result=subprocess.run([sys.executable,'-B',source,'publisher-reentry'],
                              cwd=str(Path(source).parent),env=env,capture_output=True,text=True)
        self.assertNotEqual(0,result.returncode)
        self.assertIn('PUBLISHER_PINNED_INPUT_REQUIRED',result.stderr)

    def test_26_qualification_scope_cannot_be_weakened(self):
        original=self.proposal['qualification_ref'];value=inputs.read(original)
        target=self.workspace.parent/'weakened-qualification.json'
        value['required_tests']=value['required_tests'][:-1]
        target.write_text(json.dumps(value))
        proposal=deepcopy(self.proposal);proposal['qualification_ref']=pin(target)
        with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_OWNER_SCOPE_MISMATCH'):
            inputs.qualified_source(proposal)

    def test_27_qualification_controller_cannot_be_substituted(self):
        value=inputs.read(self.proposal['qualification_ref'])
        value['controller_ref']=pin(Path(self.proposal['new_binding']['skill_root'])/'scripts/lib/aipe_vnext_m2/production/publisher_reentry.py')
        target=self.workspace.parent/'substituted-qualification.json';target.write_text(json.dumps(value))
        proposal=deepcopy(self.proposal);proposal['qualification_ref']=pin(target)
        with self.assertRaisesRegex(issuer.AuthorityRejected,'QUALIFICATION_OWNER_SCOPE_MISMATCH'):
            inputs.qualified_source(proposal)

    def test_80_concurrent_registration_single_winner(self):
        import multiprocessing
        with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('fork')) as pool:
            results=list(pool.map(competing_register,[deepcopy(self.proposal),deepcopy(self.proposal)]))
        self.assertEqual(1,sum(status=='WINNER' for status,_ in results),results)
        self.assertEqual(1,sum(status=='REJECTED' for status,_ in results),results)
        type(self).relation_ref=next(value for status,value in results if status=='WINNER')

    def test_81_duplicate_registration(self):
        with self.assertRaisesRegex(issuer.AuthorityRejected,'CAS_STALE'):
            owner.register_binding_continuity(self.proposal,expected_revision=0)

    def test_82_current_inspection_and_canonical_bytes(self):
        repository=self.fx.a.runtime.repository;binding=resolve_active_production_quick_binding()
        rb=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repository,binding),repository)
        runtime=FormalProductGateRuntime(self.workspace,repository,rb,binding,self.proposal['candidate_id'],
                                        binding_continuity_ref=self.relation_ref)
        runtime._codex_decision_adapter=self.fx.a.runtime._codex_decision_adapter
        type(self).current=WorkingContext(runtime)
        result=inspect_runtime_authority(workspace_root=self.workspace,candidate_id=self.proposal['candidate_id'],
            production_binding=binding,runtime=runtime).to_dict()
        if result['authority_data_integrity']!='COMPLETE':
            print('CURRENT_INSPECTION_DIAGNOSTICS '+json.dumps(result['diagnostics']),flush=True)
        self.assertEqual('COMPLETE',result['authority_data_integrity'],result['diagnostics'])
        type(self).inspection_passed=True
        self.assertEqual(self.proposal['candidate_inventory'],inputs.inventory(repository.root))

    def test_83_fresh_publisher_and_single_publication(self):
        self.assertTrue(getattr(type(self),'inspection_passed',False),'DEPENDENT_PUBLISHER_TEST_STOP_INSPECTION_FAILED')
        role=issuer.fresh_publisher_entry(self.current,self.relation_ref,envelope=self.envelope)
        with self.assertRaisesRegex(issuer.AuthorityRejected,'REISSUE_DENIED'):role.refreshed()
        with self.assertRaisesRegex(issuer.AuthorityRejected,'CLASSIFY_DENIED'):role.classify(local_need())
        for action in ('close_finding','approve_requirement','write_source'):
            with self.subTest(action=action),self.assertRaises(issuer.AuthorityRejected):role.require_operation(action)
        with self.assertRaisesRegex(issuer.AuthorityRejected,'SOURCE_WRITE_DENIED'):
            role.write_text('production','app.txt','1',decision_need=local_need())
        with self.assertRaisesRegex(issuer.AuthorityRejected,'ARBITRARY_EMISSION_DENIED'):
            role.emit('CORRECTIVE_EVIDENCE','arbitrary')
        with self.assertRaisesRegex(issuer.AuthorityRejected,'HANDOFF_DENIED'):
            role.handoff('VALIDATION',evidence_refs=[self.finding])
        new,receipt=owner.publish_fresh_publisher_delegation(role,expires_at=self.proposal['valid_until'],
            publication_controller=self.proposal['publisher_controller'])
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(receipt)}})
        new_body,record=owner._delegation(self.current,new)
        self.assertNotEqual(self.old_ref,new);self.assertIn('issued_at',new_body)
        self.assertEqual([],record['assessments']);self.assertEqual({},record['admissions'])
        self.assertEqual(self.proposal['retry_refs'],owner.retry_facts(self.fx.outputs/'evidence'))
        with self.assertRaises(issuer.AuthorityRejected):owner.publish_fresh_publisher_delegation(role,
            expires_at=self.proposal['valid_until'],publication_controller=self.proposal['publisher_controller'])
        with self.assertRaises(issuer.AuthorityRejected):role._fresh()
        self.assertEqual(self.old_ref['sha256'],pin(Path(self.old_ref['ref']))['sha256'])


class PublisherControlBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):BindingContinuityTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):BindingContinuityTests.tearDownClass.__func__(cls)

    def current_owner(self):
        relation=owner.register_binding_continuity(self.proposal,expected_revision=0)
        repository=self.fx.a.runtime.repository;binding=resolve_active_production_quick_binding()
        rb=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repository,binding),repository)
        runtime=FormalProductGateRuntime(self.workspace,repository,rb,binding,self.proposal['candidate_id'],
                                        binding_continuity_ref=relation)
        runtime._codex_decision_adapter=self.fx.a.runtime._codex_decision_adapter
        return WorkingContext(runtime),relation


class PublisherExpiryCrashTests(PublisherControlBase):
    def test_actual_tempfile_expiry_retains_unresolved_reservation(self):
        from aipe_vnext_m2.kernel.protected_paths import ShadowWriter
        current,relation=self.current_owner()
        role=issuer.fresh_publisher_entry(current,relation,envelope=self.envelope)
        expiry=(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()
        before=current.load();original=ShadowWriter.write_text;reached=[]
        class Expired(datetime):
            @classmethod
            def now(cls,tz=None):return datetime.fromisoformat(expiry)+timedelta(seconds=1)
        def inject(writer,relative,content,**kwargs):
            if str(relative).endswith('.json') and json.loads(content).get('claim','').find('publisher_assessment_ref')>=0:
                fence=kwargs['before_commit']
                self.assertIsNotNone(fence)
                def expires():
                    reached.append(True)
                    with patch.object(owner,'datetime',Expired):fence()
                kwargs['before_commit']=expires
            return original(writer,relative,content,**kwargs)
        with patch.object(ShadowWriter,'write_text',inject):
            with self.assertRaisesRegex(issuer.AuthorityRejected,'STALE'):
                owner.publish_fresh_publisher_delegation(role,expires_at=expiry,
                    publication_controller=self.proposal['publisher_controller'])
        self.assertEqual([True],reached)
        after=current.load()
        self.assertEqual(before['e2_context_delegations'],after['e2_context_delegations'])
        self.assertEqual('RESERVED',after['e2_publisher_reentries'][canonical_hash(relation)]['status'])
        self.assertEqual(self.proposal['retry_refs'],owner.retry_facts(self.fx.outputs/'evidence'))
        self.assertEqual(self.old_ref['sha256'],pin(Path(self.old_ref['ref']))['sha256'])
        with self.assertRaisesRegex(issuer.AuthorityRejected,'DUPLICATE_OR_UNRESOLVED'):
            owner.publish_fresh_publisher_delegation(role,expires_at=expiry,
                publication_controller=self.proposal['publisher_controller'])


class PublisherConcurrentTests(PublisherControlBase):
    def test_two_real_publishers_single_winner(self):
        global _PUBLISHER_CONTROL
        import multiprocessing
        current,relation=self.current_owner()
        _PUBLISHER_CONTROL=(current,relation,self.envelope,self.proposal)
        with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('fork')) as pool:
            results=list(pool.map(competing_publish,[0,1]))
        _PUBLISHER_CONTROL=None
        self.assertEqual(1,sum(row[0]=='WINNER' for row in results),results)
        self.assertEqual(1,sum(row[0]=='REJECTED' for row in results),results)
        ref,receipt=next((row[1],row[2]) for row in results if row[0]=='WINNER')
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(receipt)}})
        body,record=owner._delegation(current,ref)
        self.assertEqual(self.p2,body['context_id'])
        self.assertEqual('COMMITTED',current.load()['e2_publisher_reentries'][canonical_hash(relation)]['status'])
        self.assertEqual([],record['assessments']);self.assertEqual({},record['admissions'])
        self.assertEqual(self.proposal['retry_refs'],owner.retry_facts(self.fx.outputs/'evidence'))


class PublisherControllerTests(PublisherControlBase):
    def test_actual_controller_process_and_original_reader(self):
        import subprocess
        current,relation=self.current_owner()
        path=self.workspace.parent/'publisher-input.json'
        path.write_text(json.dumps({'relation_ref':relation,'envelope':self.envelope,
                                    'expires_at':self.proposal['valid_until']}))
        env=dict(os.environ);env['AIPE_PRIVATE_PUBLISHER_REENTRY_INPUT']=json.dumps(pin(path))
        controller=self.proposal['publisher_controller'];source=controller['source_ref']['ref']
        result=subprocess.run([sys.executable,'-B',source,'publisher-reentry'],cwd=controller['cwd'],
                              env=env,capture_output=True,text=True)
        self.assertEqual(0,result.returncode,result.stderr)
        receipt=json.loads(result.stdout);ref=receipt['delegation_ref']
        # This records the actual subprocess result in the explicitly synthetic
        # platform fixture; it is never real Host/platform qualification evidence.
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':result.returncode,
            'aggregated_output':result.stdout}})
        body,record=owner._delegation(current,ref)
        self.assertEqual(self.p2,body['context_id'])
        self.assertEqual(self.proposal['new_binding']['binding_hash'],body['source_facts']['binding_hash'])
        self.assertEqual([],record['assessments']);self.assertEqual({},record['admissions'])
        self.assertEqual(self.old_ref['sha256'],pin(Path(self.old_ref['ref']))['sha256'])


class ReceiverAdmissionTests(PublisherControlBase):
    def test_original_receiver_assessment_admission_and_write_denial(self):
        from aipe_vnext_m2.production.host_context import _collect_test_metadata,qualification_proposal
        current,relation=self.current_owner()
        publisher=issuer.fresh_publisher_entry(current,relation,envelope=self.envelope)
        expiry=(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()
        ref,receipt=owner.publish_fresh_publisher_delegation(publisher,expires_at=expiry,
            publication_controller=self.proposal['publisher_controller'])
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(receipt,sort_keys=True)}})
        body,record=owner._delegation(current,ref)
        before=inputs.inventory(self.workspace)
        current.runtime._e2_live_roles={}
        context=self.workspace.parent/'isolated-p2-context.jsonl'
        context.write_text(json.dumps({'ordinal':1,'type':'session_meta','payload':{
            'id':self.p2,'session_id':self.p2,'thread_source':'agent_created_thread',
            'originator':'codex_work_desktop','cwd':str(self.workspace.parent)}})+'\n')
        with patch.dict(os.environ,{'CODEX_THREAD_ID':self.p2}):
            proposal=qualification_proposal(context_facts=_collect_test_metadata(context,self.p2),
                fixed_subject=body['fixed_subject'],requested_role=body['requested_role'],delegation_ref=ref,
                predecessor_ref=body['predecessor_ref'],replacement_reason=body['replacement_reason'],
                producer_context=body['producer_context'],evidence_refs=body['evidence_refs'],
                isolation_ref=body['creation_ref'],owner_revision=record['revision'])
            from aipe_vnext_m2.kernel.protected_paths import ShadowWriter
            original=ShadowWriter.write_text;reached=[]
            class Expired(datetime):
                @classmethod
                def now(cls,tz=None):return datetime.fromisoformat(expiry)+timedelta(seconds=1)
            def inject(writer,relative,content,**kwargs):
                if str(relative).endswith('.assessment'):
                    fence=kwargs['before_commit']
                    def expires():
                        reached.append(True)
                        with patch.object(owner,'datetime',Expired):fence()
                    kwargs['before_commit']=expires
                return original(writer,relative,content,**kwargs)
            original_index=current.load()['e2_context_delegations']
            with patch.object(ShadowWriter,'write_text',inject):
                with self.assertRaisesRegex(issuer.AuthorityRejected,'STALE'):
                    owner.accept_proposal(current,proposal)
            self.assertEqual([True],reached)
            self.assertEqual(original_index,current.load()['e2_context_delegations'])
            self.assertFalse(list((self.workspace/'e2-owned/evidence/.context-assessments').glob('*.assessment')))
            self.assertFalse(current.runtime._e2_live_roles)
            role=issuer.fresh_context_entry(current,proposal,envelope=self.envelope)
            admission=role.descriptor()['context_admission']
            actual=current.load()['e2_context_delegations'][canonical_hash(ref)]
            self.assertEqual(1,len(actual['assessments']))
            self.assertIn(admission['admission_id'],actual['admissions'])
            self.assertEqual(self.p2,actual['admissions'][admission['admission_id']]['context_id'])
            callback=[]
            with self.assertRaisesRegex(issuer.AuthorityRejected,'CONTINUITY_PROTECTED_ARTIFACT_WRITE_DENIED'):
                role.write_text('production','app.txt','1',decision_need=local_need(),
                                before_commit=lambda:callback.append(True))
            self.assertEqual([],callback)
            self.assertEqual('0',(self.workspace/'e2-owned/code/app.txt').read_text())
            emitted=role.emit('CORRECTIVE_EVIDENCE','Observed immutable app=0; no closure claim')
            emitted_ref={key:emitted[key] for key in ('ref','sha256')}
            fact_row,fact_proof=owner._registered_emission_fact(self.proposal,emitted_ref)
            self.assertEqual('CORRECTIVE',fact_row['issuer'])
            self.assertEqual(self.p2,fact_proof['thread_id'])
            owner.verify_relation(fact_proof,current)
            self.assertEqual(1,len(current.load()['e2_context_delegations'][canonical_hash(ref)]['emissions']))
            owner.revoke_admission(role)
            historical_row,historical_proof=owner._registered_emission_fact(self.proposal,emitted_ref)
            self.assertEqual(fact_row,historical_row)
            self.assertEqual(fact_proof,historical_proof)
            with self.assertRaisesRegex(issuer.AuthorityRejected,'REVOKED_OR_SUBSTITUTED'):
                role._fresh()
            with self.assertRaises(issuer.AuthorityRejected):
                owner.verify_relation(fact_proof,current)
            self.assertEqual(self.proposal['retry_refs'],owner.retry_facts(self.fx.outputs/'evidence'))
            self.assertEqual(self.old_ref['sha256'],pin(Path(self.old_ref['ref']))['sha256'])
            for path,digest in self.proposal['protected_inventory'].items():
                self.assertEqual(digest,pin(self.workspace/path)['sha256'])


class OriginalValidationConsumerTests(PublisherControlBase):
    def test_new_source_receiver_action_raw_and_original_U4(self):
        from aipe_vnext_m2.production.host_context import _collect_test_metadata,qualification_proposal
        from aipe_vnext_m2.inspection.current_issues import record_corrective
        import subprocess
        current,relation=self.current_owner()
        publisher=issuer.fresh_publisher_entry(current,relation,envelope=self.envelope)
        expiry=(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()
        ref,receipt=owner.publish_fresh_publisher_delegation(publisher,expires_at=expiry,
            publication_controller=self.proposal['publisher_controller'])
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(receipt,sort_keys=True)}})
        body,record=owner._delegation(current,ref)
        current.runtime._e2_live_roles={}
        p2path=self.workspace.parent/'isolated-action-p2.jsonl'
        p2path.write_text(json.dumps({'ordinal':1,'type':'session_meta','payload':{'id':self.p2,'session_id':self.p2,
            'thread_source':'agent_created_thread','originator':'codex_work_desktop','cwd':str(self.workspace.parent)}})+'\n')
        r2=secrets.token_hex(16)
        self.fx.fx.log.write('event_msg',{'type':'item_completed','item':{'type':'McpToolCall','server':'codex_app',
            'tool':'create_thread','status':'completed','arguments':{'target':{'type':'projectless'},
                'prompt':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'},'result':{'isError':False,
                'content':[{'type':'text','text':json.dumps({'threadId':r2,'hostId':'local'})}]}}})
        adapter=self.fx.a.runtime._codex_decision_adapter
        raw,_=adapter._read()
        creation={'thread_id':adapter.thread_id,'path':str(adapter.path),'prefix_bytes':len(raw),
                  'prefix_sha256':hashlib.sha256(raw).hexdigest(),'synthetic':True,
                  'source':'CodexHumanDecisionAdapter._read'}
        owner.verify_platform(creation)
        with patch.dict(os.environ,{'CODEX_THREAD_ID':self.p2}):
            proposal=qualification_proposal(context_facts=_collect_test_metadata(p2path,self.p2),
                fixed_subject=body['fixed_subject'],requested_role=body['requested_role'],delegation_ref=ref,
                predecessor_ref=body['predecessor_ref'],replacement_reason=body['replacement_reason'],
                producer_context=body['producer_context'],evidence_refs=body['evidence_refs'],
                isolation_ref=body['creation_ref'],owner_revision=record['revision'])
            role=issuer.fresh_context_entry(current,proposal,envelope=self.envelope)
            corrective=record_corrective(role,self.finding)
            r2ref=owner.register_delegation(role,context_id=r2,requested_role='VALIDATION',creation_ref=creation,
                predecessor_ref=self.finding,evidence_refs=[self.finding,corrective],
                replacement_reason='Same isolated finding raw revalidation; no artifact rewrite',expires_at=expiry,
                producer_delegation_ref=ref)
            r2receipt=owner.delegation_publication_receipt(role,r2ref)
            r2body=json.loads(json.loads(read_ref(r2ref))['claim'])
        event={'ordinal':2,'type':'event_msg','payload':{'type':'item_completed','item':{'type':'CommandExecution',
            'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
            'aggregated_output':json.dumps(r2receipt,sort_keys=True)}}}
        with p2path.open('a') as stream:stream.write(json.dumps(event)+'\n')
        r2path=self.workspace.parent/'isolated-action-r2.jsonl'
        r2path.write_text(json.dumps({'ordinal':1,'type':'session_meta','payload':{'id':r2,'session_id':r2,
            'thread_source':'agent_created_thread','originator':'codex_work_desktop','cwd':str(self.workspace.parent)}})+'\n')
        packet={'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE','relation_ref':relation,'delegation_ref':r2ref,
                'context_path':str(r2path),'finding_ref':self.finding,'corrective_ref':corrective,
                'positive_p03':getattr(self,'POSITIVE_P03',False),
                'terminal_controls':getattr(self,'POSITIVE_P03',False),
                'terminal_stop_mode':getattr(self,'TERMINAL_STOP_MODE',None)}
        packet_path=self.workspace.parent/'isolated-action-input.json';packet_path.write_text(json.dumps(packet))
        controller=Path(self.proposal['new_binding']['skill_root'])/'tests/m2/continuity_consumer_controller.py'
        env=_consumer_launch_environment(
            dict(os.environ,CODEX_THREAD_ID=r2,AIPE_ISOLATED_CONSUMER_INPUT=json.dumps(pin(packet_path))),
            interpreter=self._consumer_interpreter,registry=self.registry,workspace=self.workspace)
        result=subprocess.run([sys.executable,'-B',str(controller),'isolated-current-source-consumer'],
            cwd=str(controller.parent),env=env,capture_output=True,text=True)
        report=self.workspace.parent/'isolated-action-process.json'
        report.write_text(json.dumps({'returncode':result.returncode,'stdout':result.stdout,'stderr':result.stderr}))
        mode=getattr(self,'TERMINAL_STOP_MODE',None)
        if mode:
            stop_path=self.workspace.parent/'isolated-terminal-stop.json'
            self.assertTrue(stop_path.is_file(),result.stderr+result.stdout)
            stop=json.loads(stop_path.read_text())
            self.assertEqual(mode,stop['mode']);self.assertEqual(1,stop['callback_count'])
            self.assertEqual('ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE',stop['classification'])
            self.assertEqual(str(Path(stop['reservation_ref']['ref']).with_suffix('.terminal')),stop['target_path'])
            self.assertEqual(stop['raw_ref'],pin(Path(stop['raw_ref']['ref'])))
            self.assertEqual(stop['reservation_ref'],pin(Path(stop['reservation_ref']['ref'])))
            terminal=Path(stop['target_path']);temporary=Path(stop['temporary_ref']['ref'])
            if mode=='revoke':
                self.assertEqual(0,result.returncode,result.stderr+result.stdout)
                self.assertFalse(terminal.exists());self.assertFalse(temporary.exists())
                facts=json.loads(result.stdout)
                self.assertEqual('QUALIFICATION_BLOCKED:ROLE_REVOKED_OR_SUBSTITUTED',facts['terminal_stop']['diagnostic'])
                state=json.loads((self.workspace/'human-decisions/working.json').read_text())
                self.assertEqual(1,sum(stop['admission']['admission_id'] in entry['revoked_admissions']
                    for entry in state['e2_context_delegations'].values()))
            else:
                self.assertEqual(71 if mode=='crash_before_link' else 72,result.returncode)
                self.assertEqual('',result.stdout)
                self.assertEqual(stop['temporary_ref'],pin(temporary))
                self.assertEqual(mode=='crash_after_link',terminal.exists())
                self.assertTrue(list(terminal.parent.glob('.pending-*')))
                if terminal.exists():
                    self.assertEqual({'reservation_ref':stop['reservation_ref'],'result_ref':stop['raw_ref']},
                        json.loads(terminal.read_text()))
                    self.assertEqual(temporary.read_bytes(),terminal.read_bytes())
                from aipe_vnext_m2.production.validation_recovery import attempt_history
                reserved=json.loads(read_ref(stop['reservation_ref']))
                with self.assertRaisesRegex(issuer.AuthorityRejected,'ATTEMPT_PUBLICATION_UNKNOWN'):
                    attempt_history(self.fx.outputs/'evidence',reserved['operation_identity'])
            capture=ROOT/'evidence/BATCH_E_PUBLISHER_REENTRY_CORRECTIVE_01'/(
                'TERMINAL_NATIVE_'+mode+'_'+secrets.token_hex(12))
            shutil.copytree(self.workspace.parent,capture)
            (capture/'CAPTURE_CLASSIFICATION.json').write_text(json.dumps({
                'classification':'READ_ONLY_NONAUTHORITATIVE_SNAPSHOT','original_root':str(self.workspace.parent),
                'mode':mode,'process_exit_code':result.returncode,'authority_reuse':False}))
            print('TERMINAL_NATIVE_CAPTURE '+json.dumps({'mode':mode,'path':str(capture),
                'result':pin(report),'stop':pin(stop_path)}),flush=True)
            return
        self.assertEqual(0,result.returncode,result.stderr+result.stdout)
        facts=json.loads(result.stdout)
        self.assertEqual(1,facts['callback_count']);self.assertFalse(facts['finding_closed'])
        self.assertEqual('ORIGINAL_SAME_LIVE_OWNER_NO_CALLBACK',facts['U4'])
        if getattr(self,'POSITIVE_P03',False):
            self.assertEqual('SUCCESS',facts['unified_outcome']['outcome_code'])
            self.assertEqual(7,len(facts['terminal_controls']))
            audit_packet_path=self.workspace.parent/'isolated-audit-input.json'
            audit_packet_path.write_text(json.dumps(facts['audit_packet']))
            audit_env=_consumer_launch_environment(
                dict(env,AIPE_ISOLATED_CONSUMER_INPUT=json.dumps(pin(audit_packet_path))),
                interpreter=self._consumer_interpreter,registry=self.registry,workspace=self.workspace)
            audit=subprocess.run([sys.executable,'-B',str(controller),'isolated-current-source-audit'],
                cwd=str(controller.parent),env=audit_env,capture_output=True,text=True)
            (self.workspace.parent/'isolated-audit-process.json').write_text(json.dumps({
                'returncode':audit.returncode,'stdout':audit.stdout,'stderr':audit.stderr}))
            self.assertEqual(0,audit.returncode,audit.stderr+audit.stdout)
            audit_facts=json.loads(audit.stdout)
            self.assertTrue(audit_facts['finding_closed'])
            self.assertFalse(audit_facts['global_Independent_PASS'])
            self.assertNotEqual(facts['admission']['admission_id'],audit_facts['admission']['admission_id'])
            self.assertNotEqual(facts['admission']['assessment_ref'],audit_facts['admission']['assessment_ref'])
        else:self.assertNotEqual('SUCCESS',facts['unified_outcome']['outcome_code'])
        self.assertEqual(str(getattr(self,'INITIAL_APP',0)),(self.workspace/'e2-owned/code/app.txt').read_text())
        self.assertEqual(self.old_ref['sha256'],pin(Path(self.old_ref['ref']))['sha256'])


class PositiveOriginalValidationConsumerTests(PublisherControlBase):
    """Fresh disposable test fixture; exact app=1 stays unchanged across binding.

    Initial provider's expected=0 is the actual isolated defect, so independent
    expected=1 validates it without changing Candidate, artifact or contract.
    """
    INITIAL_APP=1
    POSITIVE_P03=True

    def test_positive_current_source_validation_audit_scoped_closure(self):
        OriginalValidationConsumerTests.test_new_source_receiver_action_raw_and_original_U4(self)


class OriginalTerminalRevocationTests(PublisherControlBase):
    TERMINAL_STOP_MODE='revoke'
    def test_original_owner_revoke_at_terminal_fence(self):
        OriginalValidationConsumerTests.test_new_source_receiver_action_raw_and_original_U4(self)

class OriginalTerminalCrashBeforeTests(PublisherControlBase):
    TERMINAL_STOP_MODE='crash_before_link'
    def test_actual_process_crash_before_terminal_link(self):
        OriginalValidationConsumerTests.test_new_source_receiver_action_raw_and_original_U4(self)

class OriginalTerminalCrashAfterTests(PublisherControlBase):
    TERMINAL_STOP_MODE='crash_after_link'
    def test_actual_process_crash_after_terminal_link(self):
        OriginalValidationConsumerTests.test_new_source_receiver_action_raw_and_original_U4(self)


def current_source_qualification():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['current-source-qualification'])
    parser.add_argument('--run-id',required=True)
    parser.add_argument('--evidence-root',required=True)
    args=parser.parse_args()
    target=Path(args.evidence_root).resolve(strict=True)
    if not args.run_id.isalnum() or len(args.run_id)<24:raise ValueError('FINITE_EXACT_RUN_ID_REQUIRED')
    before=inputs.inventory(SOURCE)
    log=target/(args.run_id+'.log');result_path=target/(args.run_id+'.result.json')
    if log.exists() or result_path.exists():raise ValueError('NO_QUALIFICATION_EVIDENCE_REPLACEMENT')
    scope=current_source_qualification_scope(SOURCE)
    argv=scope['argv']
    with log.open('x') as stream:
        from tests.m2.test_platform_parser_freshness import (PlatformParserFreshnessTests,HumanAttachmentBindingTests,
            HistoricalAuthorityBoundaryTests,OriginalActionBoundaryTests)
        from tests.m2.test_history_read_frame import HistoryFrameMechanismTests
        suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(klass)
            for klass in (BindingContinuityTests,PublisherExpiryCrashTests,PublisherConcurrentTests,PublisherControllerTests,ReceiverAdmissionTests,OriginalValidationConsumerTests,PositiveOriginalValidationConsumerTests,OriginalTerminalRevocationTests,OriginalTerminalCrashBeforeTests,OriginalTerminalCrashAfterTests,HistoryFrameMechanismTests,PlatformParserFreshnessTests,HumanAttachmentBindingTests,
                          HistoricalAuthorityBoundaryTests,OriginalActionBoundaryTests))
        from tests.m2 import test_emission_read_composition
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(test_emission_read_composition))
        from tests.m2 import test_preparation_frames, test_enrollment_save, test_publisher_crash_points
        for module in (test_preparation_frames, test_enrollment_save, test_publisher_crash_points):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
        result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    after=inputs.inventory(SOURCE)
    completed_log=log.read_text()
    success=result.wasSuccessful() and before==after and all(name+' (' in completed_log and name in completed_log for name in scope['required_tests'])
    payload={'schema_version':'AIPE_SOURCE_QUALIFICATION_RESULT_V1','run_id':args.run_id,
             'owner_scope':scope,'cwd':str(SOURCE),'source_before':before,'source_after':after,'argv':argv,
             'controller_ref':pin(Path(__file__).resolve()),'log_ref':pin(log),
             'exit_code':0 if success else 1,'tests':result.testsRun,'failures':len(result.failures),
             'errors':len(result.errors),'evidence_class':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'}
    with result_path.open('x') as stream:stream.write(json.dumps(payload,sort_keys=True)+'\n')
    receipt={'schema_version':'AIPE_SOURCE_QUALIFICATION_RECEIPT_V1','run_id':args.run_id,
             'result_ref':pin(result_path),'controller_ref':payload['controller_ref'],
             'cwd':str(SOURCE),'argv':argv,'log_ref':pin(log)}
    print(json.dumps(receipt,sort_keys=True))
    raise SystemExit(0 if success else 1)


if __name__=='__main__':
    current_source_qualification()
