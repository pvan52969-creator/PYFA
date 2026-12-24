"""Batch A owner integration. Synthetic Human/Role fixtures are test-only."""
from copy import deepcopy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.validation import ValidatorProvider
from aipe_vnext_m2.production.validation_evidence import completion_view, pin, read_record, emit_record
from aipe_vnext_m2.production.validation_recovery import (
    CONTINUITY_PROFILE, attempt_history, reserve_attempt, recover_attempts, complete_reserved_attempt)
from aipe_vnext_m2.production.validation_semantics import derived
from tests.m2 import test_validation_semantics as fixtures
observation=fixtures.observation


def action_result(output='1\n', exit_code=0, effect='NONE'):
    return {'completed':True,'exit_code':exit_code,'output':output,
        'output_sha256':hashlib.sha256(output.encode()).hexdigest(),'effect':effect}


def save_owner_test_facts(case):
    """Retain test observations before cleanup, without seals or capabilities."""
    destination=os.environ.get('AIPE_BATCH_A_EVIDENCE_ROOT')
    if not destination:return
    records=[];reservations=[]
    for path in sorted((case.root/'evidence').rglob('*')):
        if not path.is_file() or path.is_symlink():continue
        try:row=json.loads(path.read_text())
        except (ValueError,OSError):continue
        if row.get('schema_version')=='AIPE_VALIDATION_RESERVATION_V1':
            reservations.append({'ref':pin(path),'facts':row})
        try:body=json.loads(row['claim']) if 'claim' in row else {}
        except (ValueError,TypeError):continue
        payload=body.get('payload') or {}
        if row.get('kind')=='VALIDATION_RESULT':
            records.append({'raw_owner_record_ref':pin(path),'subject':body.get('subject'),
                'issuer':row.get('issuer'),'synthetic_provenance':payload.get('provenance',{}).get('synthetic'),
                'validation_started':payload.get('validation_started'),
                'attempt':payload.get('attempt'),'action_completion':payload.get('action_completion'),
                'action_result':(payload.get('observation') or {}).get('action_result'),
                'outcome':payload.get('unified_outcome')})
    output=Path(destination)/('owner-facts-'+case.id().rsplit('.',1)[-1]+'.json')
    output.write_text(json.dumps({'case':case.id(),'evidence_class':'ISOLATED_TEST_OBSERVATION',
        'fixture_proof_is_runtime_authority':False,'synthetic_Human_is_Real_Human':False,
        'test_Role_is_Implementation_Producer_authority':False,'callback_count':len(case.calls),
        'original_owner_records':records,'reservations':reservations,
        'raw_test_record_locators_are_historical_after_cleanup':True,
        'issuer_seals_or_live_capabilities_copied':False},indent=2)+'\n')


class ContinuityIntegrationTests(unittest.TestCase):
    for name in ('setUp','request','switch_context'):
        locals()[name]=getattr(fixtures.ValidationIntegrationTests,name)

    def tearDown(self):
        try:save_owner_test_facts(self)
        finally:fixtures.ValidationIntegrationTests.tearDown(self)

    def configured(self, **kwargs):
        request=self.request(**kwargs).to_dict();path=Path(request['contract_ref']['ref'])
        value=json.loads(path.read_text());value['governance']['continuity']=True
        path.write_text(json.dumps(value));request['contract_ref']=pin(path)
        environment=self.root/'environment.json';env=json.loads(environment.read_text())
        env['persistence_profile']=CONTINUITY_PROFILE;environment.write_text(json.dumps(env))
        return derived(request)

    def actual_provider(self, *, effect='NONE', interrupted=False):
        def execute(_):
            self.calls.append(True)
            ran=subprocess.run([sys.executable,'-B','-c','print(1)'],capture_output=True,text=True,check=False)
            return {**observation(),'runner_status':'INTERRUPTED' if interrupted else 'COMPLETE',
                'action_result':action_result(ran.stdout,ran.returncode,effect)}
        return ValidatorProvider('owned-process-result','DETERMINISTIC_TESTS',execute)

    def test_owner_reservation_precedes_callback_and_complete_reuses(self):
        request=self.configured();provider=self.actual_provider()
        execute=provider.executor
        def checked(value):
            self.assertEqual(1,len(list((self.root/'evidence/.continuity-attempts').rglob('*.attempt'))))
            return execute(value)
        provider=ValidatorProvider(provider.provider_id,provider.provider_type,checked)
        first=self.v.validate(request,provider).to_dict()
        self.assertEqual('COMPLETE',first['completion']['completeness'],first)
        self.assertTrue(first['terminal_ref']);self.assertEqual(1,len(self.calls))
        second=self.v.validate(request,provider).to_dict()
        self.assertTrue(second['reused_completed_action']);self.assertEqual(1,len(self.calls))
        self.assertEqual(first['evidence_ref'],second['evidence_ref'])

    def test_existing_three_admissions_cross_context_no_reset(self):
        request=self.configured()
        for generation in (1,2,3):
            env=json.loads((self.root/'environment.json').read_text());env['generation']=generation
            (self.root/'environment.json').write_text(json.dumps(env))
            result=self.v.validate(request,self.actual_provider(interrupted=True)).to_dict()
            self.assertTrue(result['validation_started'],result)
        self.switch_context()
        result=self.v.validate(request,self.actual_provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertEqual(3,len(self.calls))
        operation=result['attempt']['operation_identity']
        self.assertEqual(3,recover_attempts(self.v,operation)['consumed_usage'])
        self.assertFalse(recover_attempts(self.v,operation)['execution_authorization'])

    def test_completion_missing_each_action_condition(self):
        request=self.configured();result=self.v.validate(request,self.actual_provider()).to_dict()
        body=read_record(result['evidence_ref'])['payload']
        for field in ('completed','callback_returned','output','output_sha256','effect'):
            with self.subTest(field=field):
                incomplete=deepcopy(body);incomplete['action_completion'].pop(field)
                ref=emit_record(self.v,'VALIDATION_RESULT',incomplete,
                    inputs=[request.to_dict()['contract_ref']],provenance=body['provenance'])
                view=completion_view(self.v,ref,request_value=request.to_dict(),input_identity=result['attempt']['input_identity'])
                self.assertEqual('INCOMPLETE',view['completeness']);self.assertFalse(view['reusable'])
        different=deepcopy(request.to_dict());different['subject']={'unknown':'different'}
        self.assertFalse(completion_view(self.v,result['evidence_ref'],request_value=different,
            input_identity=result['attempt']['input_identity'])['conditions']['exact_subject_known'])
        self.assertFalse(completion_view(self.v,result['evidence_ref'],request_value=request.to_dict(),
            input_identity='changed-assumptions')['conditions']['current_owner_recognizes_result'])
        self.assertEqual(1,len(self.calls))

    def test_original_owner_rejects_caller_receipt_and_truncated_evidence(self):
        request=self.configured();result=self.v.validate(request,self.actual_provider()).to_dict()
        counterfeit=self.root/'caller-receipt.json';counterfeit.write_text(json.dumps(action_result()))
        with self.assertRaisesRegex(AuthorityRejected,'OUTSIDE_ORIGINAL_OWNER'):
            completion_view(self.v,pin(counterfeit),request_value=request.to_dict(),input_identity=result['attempt']['input_identity'])
        row=json.loads(Path(result['evidence_ref']['ref']).read_text())
        row['issuer_seal']='not-an-owner-issued-seal'
        owned=Path(result['evidence_ref']['ref']);saved=owned.read_bytes();owned.write_text(json.dumps(row))
        with self.assertRaisesRegex(AuthorityRejected,'ORIGINAL_ISSUER_NOT_CURRENT'):
            completion_view(self.v,pin(owned),request_value=request.to_dict(),input_identity=result['attempt']['input_identity'])
        owned.write_bytes(saved)
        original=Path(result['evidence_ref']['ref']);original.write_text('{')
        with self.assertRaises((ValueError,AuthorityRejected)):complete_reserved_attempt(self.v,result['attempt']['reservation_ref'])

    def test_u4_terminal_reconstruction_never_replays_effect(self):
        request=self.configured()
        with patch('aipe_vnext_m2.production.validation_recovery.commit_attempt',side_effect=OSError('crash before terminal')):
            result=self.v.validate(request,self.actual_provider()).to_dict()
        self.assertEqual('TERMINAL_NOT_COMMITTED',result['completion']['reason'])
        reservation=result['attempt']['reservation_ref']
        terminal=complete_reserved_attempt(self.v,reservation)
        self.assertEqual(terminal,complete_reserved_attempt(self.v,reservation))
        self.assertEqual(1,len(self.calls))

    def test_unknown_effect_cannot_be_cleared_by_new_environment_or_context(self):
        request=self.configured();self.v.validate(request,self.actual_provider(effect='UNKNOWN'))
        env=json.loads((self.root/'environment.json').read_text());env.update(generation=2,external_effect='NONE')
        (self.root/'environment.json').write_text(json.dumps(env));self.switch_context()
        result=self.v.validate(request,self.actual_provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertEqual(1,len(self.calls))
        self.assertEqual('UNKNOWN_EXTERNAL_EFFECT_STICKY',result['attempt']['recovery_disposition']['reason'])

    def test_final_source_fence_consumes_reservation_without_callback(self):
        request=self.configured()
        from aipe_vnext_m2.production import validation_recovery as owner
        original=owner.reserve_attempt
        def drift(*args,**kwargs):
            ref=original(*args,**kwargs)
            (self.root/'contract-source.json').write_text('{"expected":2}')
            return ref
        with patch.object(owner,'reserve_attempt',side_effect=drift):
            result=self.v.validate(request,self.actual_provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertEqual([],self.calls)
        self.assertTrue(result['attempt']['reservation_ref'])
        self.assertEqual(1,len(attempt_history(self.root/'evidence',result['attempt']['operation_identity'])))

    def test_unqualified_environment_has_zero_callbacks(self):
        request=self.configured();env=json.loads((self.root/'environment.json').read_text())
        env['persistence_profile']='NFS';(self.root/'environment.json').write_text(json.dumps(env))
        result=self.v.validate(request,self.actual_provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertEqual([],self.calls)
        self.assertIn('CONTINUITY_PERSISTENCE_UNQUALIFIED',result['unified_outcome']['diagnostics'])

    def test_final_history_fence_has_zero_callbacks(self):
        request=self.configured()
        from aipe_vnext_m2.production import validation_recovery as owner
        original=owner.reserve_attempt
        def drift(*args,**kwargs):
            ref=original(*args,**kwargs)
            (self.root/'evidence'/'unexpected-history.json').write_text('{}')
            return ref
        with patch.object(owner,'reserve_attempt',side_effect=drift):
            result=self.v.validate(request,self.actual_provider()).to_dict()
        self.assertFalse(result['validation_started']);self.assertEqual([],self.calls)
        self.assertIn('CONTINUITY_EVIDENCE_CHANGED_AFTER_RESERVATION',result['unified_outcome']['diagnostics'])
        self.assertTrue(result['attempt']['reservation_ref'])

    def test_legacy_missing_counter_is_unknown_after_context_switch(self):
        request=self.configured();result=self.v.validate(request,self.actual_provider()).to_dict()
        body=deepcopy(read_record(result['evidence_ref'])['payload'])
        body['attempt'].pop('reservation_ref');body['attempt'].pop('attempt_number')
        emit_record(self.v,'VALIDATION_RESULT',body,inputs=[request.to_dict()['contract_ref']],
            provenance=body['provenance'])
        self.switch_context()
        with self.assertRaisesRegex(AuthorityRejected,'LEGACY_ATTEMPT_USAGE_UNKNOWN'):
            self.v.validate(request,self.actual_provider())
        self.assertEqual(1,len(self.calls))

    def test_legacy_surviving_third_counter_does_not_become_one_used(self):
        legacy_request=self.request().to_dict()
        first=self.v.validate(derived(legacy_request),self.actual_provider()).to_dict()
        body=deepcopy(read_record(first['evidence_ref'])['payload']);body['attempt']['attempt_number']=3
        emit_record(self.v,'VALIDATION_RESULT',body,inputs=[legacy_request['contract_ref']],provenance=body['provenance'])
        Path(first['evidence_ref']['ref']).unlink()
        request=self.configured();self.switch_context()
        with self.assertRaisesRegex(AuthorityRejected,'LEGACY_ATTEMPT_HISTORY_INCOMPLETE_USAGE_UNKNOWN'):
            self.v.validate(request,self.actual_provider())
        self.assertEqual(1,len(self.calls))

    def test_default_initial_plus_one_third_callback_is_zero(self):
        request=self.configured()
        from aipe_vnext_m2.production import validation_recovery as owner
        original=owner.reserve_attempt
        def default_owner(*args,**kwargs):
            kwargs.pop('owner_limit',None)
            return original(*args,**kwargs)
        # Qualify the shared default mechanism; production VALIDATION explicitly
        # retains its existing three-admission policy in a separate test.
        with patch.object(owner,'reserve_attempt',default_owner):
            for generation in (1,2,3):
                env=json.loads((self.root/'environment.json').read_text());env['generation']=generation
                (self.root/'environment.json').write_text(json.dumps(env))
                result=self.v.validate(request,self.actual_provider(interrupted=True)).to_dict()
                self.assertEqual(generation<3,result['validation_started'],result)
        self.assertEqual(2,len(self.calls))
        self.assertIn('AUTOMATIC_ATTEMPT_BUDGET_EXHAUSTED',result['unified_outcome']['diagnostics'])

    def test_opt_out_cannot_skip_existing_reserved_history(self):
        request=self.configured();self.v.validate(request,self.actual_provider())
        value=request.to_dict();path=Path(value['contract_ref']['ref'])
        contract=json.loads(path.read_text());contract['governance']['continuity']=False
        path.write_text(json.dumps(contract));value['contract_ref']=pin(path)
        with self.assertRaisesRegex(AuthorityRejected,'OWNER_OPT_IN'):
            self.v.validate(derived(value),self.actual_provider())
        self.assertEqual(1,len(self.calls))

    def test_namespace_keeps_old_checkpoint_and_recovery_readable(self):
        from aipe_vnext_m2.knowledge.checkpoints import AdvisoryCheckpointStore
        from aipe_vnext_m2.product_recovery import recover_project
        store=AdvisoryCheckpointStore(self.runtime.workspace,self.runtime.candidate_id)
        store.create_advisory_checkpoint(production_binding=self.runtime.production_binding)
        checkpoint=store.history/'00000001.json';old=checkpoint.read_bytes()
        baseline=recover_project(self.runtime.workspace)
        self.assertEqual('UNKNOWN',store.read_continuity_refs()['status'])
        source=self.root/'continuity-source.txt';source.write_text('owner evidence locator')
        ref=store.capture_continuity_refs(completed_evidence_refs=[pin(source)])
        self.assertEqual('REFERENCES_ONLY',store.read_continuity_refs()['status'])
        for mode in ('valid','stale','invalid'):
            if mode=='stale':source.write_text('changed')
            if mode=='invalid':Path(ref['ref']).write_text('{}')
            current=recover_project(self.runtime.workspace)
            for key in ('current_candidate','current_gate','current_stage'):
                self.assertEqual(baseline[key],current[key])
            if mode!='valid':self.assertEqual('INVALID_EVIDENCE',current['continuity']['status'])
            self.assertEqual(old,checkpoint.read_bytes())

    def test_actual_owner_six_process_exit_points(self):
        from aipe_vnext_m2.production import validation as action_owner
        from aipe_vnext_m2.production import validation_recovery as attempt_owner
        cases=[]
        for point in ('before_reserve','after_reserve','callback','after_callback','receipt','terminal'):
            with self.subTest(point=point):
                request=self.configured(finding='fault-'+point).to_dict()
                contract_path=Path(request['contract_ref']['ref']);contract=json.loads(contract_path.read_text())
                source=self.root/('source-'+point+'.json');source.write_text(json.dumps({'case':point,'expected':1}))
                contract['source_refs']=[pin(source)];contract_path.write_text(json.dumps(contract))
                request['contract_ref']=pin(contract_path);request=derived(request)
                ledger=self.root/('effects-'+point)
                def invoke(_):
                    with ledger.open('a') as stream:stream.write('ONE_CALLBACK\n');stream.flush();os.fsync(stream.fileno())
                    if point=='callback':os._exit(73)
                    ran=subprocess.run([sys.executable,'-B','-c','print(1)'],capture_output=True,text=True)
                    return {**observation(),'action_result':action_result(ran.stdout,ran.returncode)}
                provider=ValidatorProvider('fault-'+point,'DETERMINISTIC_TESTS',invoke)
                child=os.fork()  # Isolated inherited test issuer; not fresh Host/Role proof.
                if child==0:
                    reserve=attempt_owner.reserve_attempt;classify=action_owner.classify_observation;commit=attempt_owner.commit_attempt
                    def reserve_fault(*args,**kwargs):
                        if point=='before_reserve':os._exit(73)
                        result=reserve(*args,**kwargs)
                        if point=='after_reserve':os._exit(73)
                        return result
                    def classify_fault(*args,**kwargs):
                        if point=='after_callback':os._exit(73)
                        return classify(*args,**kwargs)
                    def terminal_fault(*args,**kwargs):
                        if point=='receipt':os._exit(73)
                        result=commit(*args,**kwargs)
                        if point=='terminal':os._exit(73)
                        return result
                    try:
                        with patch.object(attempt_owner,'reserve_attempt',reserve_fault), \
                             patch.object(action_owner,'classify_observation',classify_fault), \
                             patch.object(attempt_owner,'commit_attempt',terminal_fault):
                            self.v.validate(request,provider)
                    except BaseException:os._exit(74)
                    os._exit(75)
                _,status=os.waitpid(child,0);self.assertEqual(73,os.waitstatus_to_exitcode(status))
                before=ledger.read_text().splitlines() if ledger.exists() else []
                if point=='before_reserve':
                    result=self.v.validate(request,provider).to_dict();self.assertTrue(result['validation_started'])
                elif point in {'receipt','terminal'}:
                    from aipe_vnext_m2.production.validation_evidence import stable_records
                    records,invalid,_=stable_records(self.root/'evidence');self.assertFalse(invalid)
                    record=next(row for row in records if row['payload'].get('claim_id')=='fault-'+point)
                    complete_reserved_attempt(self.v,record['payload']['attempt']['reservation_ref'])
                    result=self.v.validate(request,provider).to_dict();self.assertTrue(result['reused_completed_action'])
                else:
                    result=self.v.validate(request,provider).to_dict();self.assertFalse(result['validation_started'])
                after=ledger.read_text().splitlines() if ledger.exists() else []
                self.assertLessEqual(len(after),1)
                self.assertEqual(len(before),len(after)) if point!='before_reserve' else None
                cases.append({'point':point,'process_exit':73,'callbacks_before_recovery':len(before),
                    'callbacks_after_recovery':len(after),'synthetic_Human':True,'inherited_test_issuer':True,
                    'fresh_Host_or_Role_qualification':False})
        evidence=os.environ.get('AIPE_BATCH_A_EVIDENCE_ROOT')
        if evidence:
            target=Path(evidence)/'six-fault-points.json';target.write_text(json.dumps(cases,indent=2))


class ContinuityWorkflowTests(unittest.TestCase):
    from tests.m2 import test_recovery_domain_authority as domain_fixtures
    for name in ('setUp','request','provider','workflow','factory','env','human'):
        locals()[name]=getattr(domain_fixtures.DomainAuthorityTests,name)

    def tearDown(self):
        try:save_owner_test_facts(self)
        finally:self.domain_fixtures.DomainAuthorityTests.tearDown(self)

    def test_original_authorized_transition_preserves_root_and_does_not_reset_unknown(self):
        r=self.workflow()
        path=Path(r['contract_ref']['ref']);contract=json.loads(path.read_text())
        contract['governance']['continuity']=True;path.write_text(json.dumps(contract));r['contract_ref']=pin(path)
        env=self.root/'environment.json';value=json.loads(env.read_text())
        value['persistence_profile']=CONTINUITY_PROFILE;env.write_text(json.dumps(value))
        first=self.v.validate(derived(r),self.provider()).to_dict()
        stage=self.v.validation_stage(predecessor_ref=first['evidence_ref'],transition_id='validated-to-qualified')
        result=stage.validate(self.factory(r,'QUALIFICATION',stage),self.provider()).to_dict()
        self.assertTrue(result['validation_started'],result)
        self.assertEqual('QUALIFICATION',result['attempt']['authorized_semantic_domain'])
        self.assertEqual(first['attempt']['canonical_operation_root'],result['attempt']['canonical_operation_root'])
        self.assertNotEqual(first['attempt']['operation_identity'],result['attempt']['operation_identity'])
        reused=stage.validate(self.factory(r,'QUALIFICATION',stage),self.provider()).to_dict()
        self.assertTrue(reused['reused_completed_action']);self.assertEqual(2,len(self.calls))
        value.update(generation=2,external_effect='UNKNOWN');env.write_text(json.dumps(value))
        blocked=stage.validate(self.factory(r,'QUALIFICATION',stage),self.provider()).to_dict()
        self.assertFalse(blocked['validation_started']);self.assertEqual(2,len(self.calls))
        self.assertEqual('UNKNOWN_EXTERNAL_EFFECT_STICKY',blocked['attempt']['recovery_disposition']['reason'])


class ReservationPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.contract=self.root/'contract.json';self.contract.write_text(json.dumps({'expected':1}))
        self.operation='a'*64
        self.attempt={'operation_identity':self.operation,'canonical_operation_root':'b'*64,'generation_id':'first',
            'input_identity':'c'*64,'environment':{'persistence_profile':CONTINUITY_PROFILE}}
        self.request={'subject':{'test':'isolated'},'contract_ref':pin(self.contract)}

    def tearDown(self):self.temp.cleanup()

    def test_owner_zero_preserved_and_missing_history_unknown(self):
        self.attempt.update(retry_authorization_id='test-only-extra',human_extra_admitted=True)
        with self.assertRaisesRegex(AuthorityRejected,'BUDGET_EXHAUSTED'):
            reserve_attempt(self.root,self.attempt,self.request,legacy_refs=[],owner_limit=0)
        self.assertEqual([],attempt_history(self.root,self.operation))
        first=reserve_attempt(self.root,self.attempt,self.request,legacy_refs=[],owner_limit=2)
        self.assertEqual(1,json.loads(Path(first['ref']).read_text())['consumed_usage'])
        with self.assertRaisesRegex(AuthorityRejected,'UNRESOLVED'):
            reserve_attempt(self.root,self.attempt,self.request,legacy_refs=[],owner_limit=3)

    def test_process_restart_observes_consumed_usage(self):
        reserve_attempt(self.root,self.attempt,self.request,legacy_refs=[],owner_limit=2)
        code='from aipe_vnext_m2.production.validation_recovery import attempt_history;import sys,json;print(json.dumps(attempt_history(sys.argv[1],sys.argv[2])[-1]["value"]["consumed_usage"]))'
        run=subprocess.run([sys.executable,'-B','-c',code,str(self.root),self.operation],capture_output=True,text=True)
        self.assertEqual(0,run.returncode,run.stderr);self.assertEqual(1,json.loads(run.stdout))

    def test_two_process_race_one_reservation_and_callback(self):
        code='''import fcntl,json,sys,time
from pathlib import Path
from aipe_vnext_m2.production.validation_recovery import reserve_attempt
root=Path(sys.argv[1]);args=json.loads(sys.argv[2])
while not (root/'start').exists():time.sleep(.01)
try:
 with (root/'.validation.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  reserve_attempt(root,args['attempt'],args['request'],legacy_refs=[],owner_limit=2)
  with (root/'effect-ledger').open('a') as stream:stream.write('ONE_EFFECT\\n')
 print('EXECUTED')
except Exception as exc:print('BLOCKED:'+str(exc))
'''
        argv=[sys.executable,'-B','-c',code,str(self.root),json.dumps({'attempt':self.attempt,'request':self.request})]
        workers=[subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
        (self.root/'start').touch();outputs=[p.communicate(timeout=30) for p in workers]
        self.assertTrue(all(p.returncode==0 for p in workers),outputs)
        self.assertEqual(1,sum(out.startswith('EXECUTED') for out,_ in outputs),outputs)
        self.assertEqual(['ONE_EFFECT'],(self.root/'effect-ledger').read_text().splitlines())

    def test_pending_and_corrupt_history_fail_closed(self):
        ref=reserve_attempt(self.root,self.attempt,self.request,legacy_refs=[])
        parent=Path(ref['ref']).parent;(parent/'.pending-killed').write_text('{')
        with self.assertRaisesRegex(AuthorityRejected,'PUBLICATION_UNKNOWN'):attempt_history(self.root,self.operation)
        (parent/'.pending-killed').unlink();Path(ref['ref']).write_text('{')
        with self.assertRaises(ValueError):attempt_history(self.root,self.operation)

    def test_symlink_namespace_refused(self):
        other=self.root/'elsewhere';other.mkdir();(self.root/'.continuity-attempts').symlink_to(other,target_is_directory=True)
        with self.assertRaisesRegex(AuthorityRejected,'PATH_INVALID'):
            reserve_attempt(self.root,self.attempt,self.request,legacy_refs=[])
