"""C isolated contracts/owner integration; synthetic Human never qualifies E."""
from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aipe_vnext_m2.production import human_risk as risk
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.interaction import outcome_projection as outcomes,human_windows as windows,state

FACTORS={'impact':'LOW','reversibility':'REVERSIBLE','authority':'UNCHANGED',
    'lifecycle':'NONE','evidence_risk':'ROUTINE','blast_radius':'LOCAL'}


def raw(code='SUCCESS'):
    return {'scope':'validation-A','stage':'VALIDATION','candidate':{'id':'A'},'gate':None,
        'freshness':'CURRENT_AT_READ','admission':{'permitted':True},
        'issues':{'status':'COMPLETE','current_open_p1_count':0,'current_open_p2_count':0,
            'severity_counts':{'P1':0,'P2':0}},
        'validation':{'payload':{'unified_outcome':{'outcome_code':code}}},
        'completion':{'conditions':dict.fromkeys(outcomes.CONDITIONS,True)},'sources':{},'unknowns':[]}


class ProjectionTests(unittest.TestCase):
    def test_six_factors_quick_normal_each_strict_unknown(self):
        self.assertEqual('QUICK',risk.local_obligations(FACTORS,scope='A')['recommended_projection'])
        self.assertEqual('NORMAL',risk.local_obligations({**FACTORS,'impact':'ORDINARY'},scope='A')['recommended_projection'])
        for key,values in risk.STRICT_TRIGGERS:
            for value in values:
                row=risk.local_obligations({**FACTORS,key:value},scope='A',shared_dependencies=['B'])
                self.assertEqual('LOCAL_STRICT',row['effective_protection_floor'])
                self.assertEqual(['A','B'],row['affected_scopes']);self.assertIn('INDEPENDENT_REVIEW',row['required_obligations'])
        for key in FACTORS:
            self.assertEqual([key],risk.local_obligations({**FACTORS,key:'UNKNOWN'},scope='A')['unknown_factors'])
        with self.assertRaises(AuthorityRejected):risk.local_obligations({**FACTORS,'PROJECT_MODE':'QUICK'},scope='A')

    def test_quick_cannot_remove_mandatory_or_hard(self):
        v=risk.local_obligations(FACTORS,scope='A',mandatory=['INDEPENDENT_REVIEW'])
        self.assertIn('INDEPENDENT_REVIEW',v['required_obligations']);self.assertFalse(v['HARD_floor_reducible'])
        with self.assertRaises(AuthorityRejected):risk.local_obligations(FACTORS,scope='A',mandatory=['SKIP_GATE'])
        safe=risk.local_obligations(FACTORS,scope='unrelated')
        self.assertNotIn('INDEPENDENT_REVIEW',safe['required_obligations'])

    def test_all_six_outcomes_keep_eight_dimensions_and_old_enum(self):
        from aipe_vnext_m2.production.validation_semantics import OUTCOMES
        self.assertEqual(7,len(OUTCOMES))
        for code in outcomes.OUTCOMES:
            result=outcomes.project(raw(code));self.assertEqual(code,result['outcome'])
            self.assertTrue({'outcome','completeness','scope','stage','gate','candidate','lifecycle','next_action'}<=result.keys())
            self.assertFalse(result['execution_authorization']);self.assertFalse(result['global_success'])
        v=outcomes.project(raw('INTERRUPTED'));self.assertEqual('BLOCKED',v['outcome']);self.assertEqual('INTERRUPTED',v['completeness'])
        for code in ('PASS_E3','ALLOWED','COMPLETE'):
            self.assertEqual('BLOCKED',outcomes.project(raw(code))['outcome'])

    def test_unknown_partial_stale_loaded_and_multiple_reasons(self):
        r=raw();r['completion']['conditions']['effect_known']=False
        self.assertEqual('BLOCKED',outcomes.project(r)['outcome'])
        r=raw();r['lifecycle']={'released':True,'loaded':True,'frozen':False}
        self.assertEqual('UNKNOWN',outcomes.project(r)['lifecycle']['loaded'])
        r['issues']['current_open_p1_count']=None;r['issues']['severity_counts']['P1']=None
        self.assertIsNone(outcomes.project(r)['issue_counts']['P1']);self.assertEqual('BLOCKED',outcomes.project(r)['outcome'])
        r=raw();r['freshness']='STALE';r['gate']={'status':'OPEN'};r['issues']['current_open_p1_count']=1
        r['unknowns']=[{'kind':'EVIDENCE','class':'HARD','reason':'HASH_INVALID'}]
        result=outcomes.project(r);self.assertEqual('INVALID_EVIDENCE',result['outcome'])
        self.assertIn('CURRENT_HUMAN_OBLIGATION',result['secondary_reasons']);self.assertIn('ORIGINAL_FINDING_REMAINS_OPEN',result['secondary_reasons'])
        self.assertEqual('SUCCESS',outcomes.project(raw())['outcome'])

    def test_window_reject_reprepare_clarification_host_and_unknown_metric(self):
        def item(n,decision=None,reason='DECISION',scope='A',prepared='one'):
            return {'input_identity':{'thread_id':'synthetic','interaction_id':str(n),'turn_id':str(n)},
                'ordering_identity':n,'synthetic':True,'prepared_window_verified':True,
                'decision':decision,'reason':reason,'scope':scope,
                'prepared_refs':[{'ref':prepared,'sha256':'fixture'}],'context_ref':{'ref':'context','sha256':'fixture'}}
        result=windows.project([item(1),item(2,reason='MISSING_INFORMATION'),item(3,'REJECT'),
            item(4,prepared='two'),item(5,reason='HOST_AUTHORIZATION',scope='host')])
        self.assertEqual(3,result['observed_window_count']);self.assertEqual(5,result['synthetic_input_count'])
        self.assertIsNone(result['real_Human_window_count']);self.assertEqual('UNKNOWN',result['normal_target_evaluation'])
        self.assertFalse(result['approval_authority']);self.assertFalse(result['scope_approvals_merged'])
        with self.assertRaises(AuthorityRejected):windows.project([item(1),item(1)])
        with self.assertRaises(AuthorityRejected):windows.project([item(2),item(1)])
        self.assertEqual('UNKNOWN',windows.project([])['normal_target_evaluation'])


class LocalOwnerTests(unittest.TestCase):
    def test_actual_same_runtime_profile_commit_postcheck_and_no_second_effect(self):
        from tests.m2 import test_role_question as roles,test_validation_semantics as validators
        from tests.m2.product_fixtures import delta,authorization_for
        from aipe_vnext_m2.product import CandidateCommitter
        from aipe_vnext_m2.product.contracts import create_delta
        from aipe_vnext_m2.production import execution_admission as admission
        fx=roles.RoleQuestionIntegrationTests();fx.setUp()
        try:
            fx.fx.decide(fx.s,fx.a)
            runtime=fx.a.runtime;candidate=runtime.repository.read(runtime.candidate_id)
            scope=str((fx.outputs/'code').resolve());policy_path=fx.protected/'session-execution.json'
            policy_path.write_text(json.dumps({'candidate_ref':{k:candidate[k] for k in
                ('candidate_id','candidate_version','candidate_hash')},'production_root':scope,
                'boundaries':['CONTINUE_DESIGN'],'governance_projection':{'scope':scope,
                    'factors':FACTORS,'shared_dependencies':[],'mandatory_obligations':[]}}))
            producer=fx.implementation();producer.write_text('production','app.txt','1',decision_need=roles.local_need())
            ref=producer.emit('IMPLEMENTATION_EVIDENCE','Current isolated profile source')
            validator=producer.handoff('VALIDATION',evidence_refs=[ref])
            harness=validators.ValidationIntegrationTests();harness.fx=fx;harness.v=validator
            harness.runtime=runtime;harness.root=fx.outputs;harness.sequence=0;harness.calls=[]
            harness.producer_context=runtime._codex_decision_adapter.thread_id
            validator.validate(harness.request(),harness.provider())
            value=delta('C_PROFILE_EMPTY_DELTA',candidate['candidate_version'])
            value.update(base_candidate_id=runtime.candidate_id,additions=[],affected_entities=[],
                authority_refs=[],decision_dependencies=[],assumption_dependencies=[],capability_dependencies=[],
                trace_refs=[],expected_downstream_impact=[],scope={'collections':[]})
            created=create_delta(value);authorization=authorization_for(candidate,created)
            self.assertEqual('PASS',authorization[0]['verdict'])
            with admission.session_effect(runtime) as effect:
                receipt=CandidateCommitter(runtime.repository).commit(created,*authorization)
                self.assertTrue(effect.committed);self.assertEqual(candidate['candidate_version']+1,receipt['candidate_version'])
                self.assertTrue(effect.check()['scopes'][0]['local_protection'][0]['strict_exit_supported'])
                # Public diagnostics cannot rewrite the owner's fixed final
                # precommit observation or turn it into permission for a new effect.
                effect.facts['scopes'][0]['local_protection']=[]
                self.assertTrue(effect.check()['scopes'][0]['local_protection'])
                with self.assertRaisesRegex(AuthorityRejected,'IMMUTABLE'):
                    effect._commit_facts_text='{}'
                with self.assertRaisesRegex(AuthorityRejected,'SECOND_EFFECT'):
                    CandidateCommitter(runtime.repository).commit(created,*authorization)
                calls=[]
                with self.assertRaisesRegex(AuthorityRejected,'SECOND_EFFECT'):
                    effect.host(lambda request:calls.append(request))({'test':'no-dispatch'})
                self.assertEqual([],calls)
                from types import SimpleNamespace
                from aipe_vnext_m2.production.stage_readiness import Q2_DIMENSIONS
                from aipe_vnext_m2.gates.contracts import canonical_hash
                current=runtime.repository.read(runtime.candidate_id)
                request={'review_kind':'STAGE_COMPLETENESS','gate_id':'HG-Q2','candidate':current,
                    'working_context':{},'required_dimensions':list(Q2_DIMENSIONS),'instruction':'fixture'}
                request['request_hash']=canonical_hash(request)
                guarded=effect.host(SimpleNamespace(assess_support=lambda value:calls.append(value)))
                with self.assertRaisesRegex(AuthorityRejected,'SECOND_EFFECT'):
                    guarded.assess_support(request)
                with admission._stage_observation(runtime,request):
                    guarded.assess_support(request)
                    with self.assertRaisesRegex(AuthorityRejected,'SECOND_EFFECT'):
                        guarded.assess_support(request)
                self.assertEqual([request],calls)
                with admission._stage_observation(runtime,request):
                    with self.assertRaisesRegex(AuthorityRejected,'SECOND_EFFECT'):
                        guarded.assess_support(request)
                with self.assertRaisesRegex(AuthorityRejected,'SECOND_EFFECT'):
                    admission.check_effect(runtime,'CONTINUE_DESIGN')
                source=fx.outputs/'code/app.txt';source.write_text('drift')
                with self.assertRaises(AuthorityRejected):effect.check()
                source.write_text('1')
                policy_bytes=policy_path.read_bytes();policy_path.write_bytes(policy_bytes+b' ')
                with self.assertRaises(AuthorityRejected):effect.check()
                policy_path.write_bytes(policy_bytes)
                self.assertTrue(effect.check()['scopes'])
                evidence_path=Path(next(iter(effect.consumed_facts()['scopes'][0]['local_protection'][0]['source_refs']))['ref'])
                original=evidence_path.read_bytes();evidence_path.write_bytes(original+b' ')
                with self.assertRaises(AuthorityRejected):effect.check()
                evidence_path.write_bytes(original)
            with self.assertRaises(AuthorityRejected):admission.admit(runtime,'CONTINUE_DESIGN')
        finally:fx.tearDown()

    def test_original_commit_and_recovery_entry_cannot_borrow_scoped_source_context(self):
        from tests.m2 import test_role_question as roles,test_validation_semantics as validators
        from tests.m2.integration.test_candidate_commit import CandidateCommitIntegrationTest
        from tests.m2.product_fixtures import delta
        from aipe_vnext_m2.product.contracts import create_delta
        from aipe_vnext_m2.production import execution_admission as admission
        fx=roles.RoleQuestionIntegrationTests();fx.setUp()
        commit=CandidateCommitIntegrationTest();commit.setUp()
        try:
            fx.fx.decide(fx.s,fx.a)
            producer=fx.implementation()
            producer.write_text('production','app.txt','1',decision_need=roles.local_need())
            evidence=producer.emit('IMPLEMENTATION_EVIDENCE','Actual scoped fixture')
            validator=producer.handoff('VALIDATION',evidence_refs=[evidence])
            harness=validators.ValidationIntegrationTests()
            harness.fx=fx;harness.v=validator;harness.runtime=fx.a.runtime;harness.root=fx.outputs
            harness.sequence=0;harness.calls=[];harness.producer_context=fx.a.runtime._codex_decision_adapter.thread_id
            validator.validate(harness.request(),harness.provider())
            self.assertTrue(admission.admit(fx.a.runtime,'CONTINUE_DESIGN')['permitted'])
            producer=producer.refreshed()
            created=create_delta(delta());authorization=commit._authorization(created)
            before=commit.repository.read('CANDIDATE_TEST')
            with producer.scoped_continuation():
                with self.assertRaisesRegex(AuthorityRejected,'CANNOT_RUN_CANDIDATE_EFFECT'):
                    commit._committer().commit(created,*authorization)
                with self.assertRaisesRegex(AuthorityRejected,'CANNOT_RUN_CANDIDATE_EFFECT'):
                    admission.before_candidate_commit(fx.a.runtime.repository)
                with self.assertRaisesRegex(AuthorityRejected,'CANNOT_RUN_CANDIDATE_EFFECT'):
                    admission.before_recovery_commit(fx.a.runtime.repository,fx.a.runtime.candidate_id,
                        artifact_identity='not-consumed',commit_id='not-consumed')
            self.assertEqual(before,commit.repository.read('CANDIDATE_TEST'))
            self.assertIsNone(commit.repository.find_receipt('CANDIDATE_TEST',created['delta_id']))
            receipt=commit._committer().commit(created,*authorization)
            self.assertEqual(2,receipt['candidate_version'])
            self.assertTrue(admission.admit(fx.a.runtime,'CONTINUE_DESIGN')['permitted'])
        finally:commit.tearDown();fx.tearDown()

    def test_actual_typed_independent_strict_read_then_drift_and_revoke(self):
        from datetime import datetime,timedelta,timezone
        from tests.m2 import test_context_qualification as contexts,test_role_question as roles
        from tests.m2 import test_validation_semantics as validators
        from aipe_vnext_m2.production import execution_admission as admission
        from aipe_vnext_m2.production.role_authority import fresh_context_entry
        from aipe_vnext_m2.production.host_context import qualification_proposal,_collect_test_metadata
        from aipe_vnext_m2.production.validation_evidence import platform_provenance,subject,pin
        from aipe_vnext_m2.production.context_qualification import register_delegation,delegation_publication_receipt,revoke_admission
        import uuid
        original=roles.RoleQuestionIntegrationTests.implementation
        def protected_policy(owner,r=None):
            candidate=owner.a.runtime.repository.read(owner.a.runtime.candidate_id)
            path=owner.protected/'session-execution.json'
            if not path.exists():
                scope=str((owner.outputs/'code').resolve())
                path.write_text(json.dumps({'candidate_ref':{k:candidate[k] for k in
                    ('candidate_id','candidate_version','candidate_hash')},'production_root':scope,
                    'boundaries':['CONTINUE_DESIGN'],'governance_projection':{'scope':scope,
                        'factors':{**FACTORS,'authority':'CHANGED'},'shared_dependencies':[],
                        'mandatory_obligations':[]}}))
            return original(owner,r)
        fx=contexts.ContextOwnerTests()
        original_delegation=contexts.register_delegation
        def fixture_delegation(*args,**kwargs):
            kwargs['expires_at']=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
            return original_delegation(*args,**kwargs)
        with patch.object(roles.RoleQuestionIntegrationTests,'implementation',protected_policy), \
                patch.object(contexts,'register_delegation',fixture_delegation):fx.setUp()
        try:
            producer=fx.enter()
            producer.write_text('production','app.txt','1',decision_need=roles.local_need())
            # Original legacy Validation supplies the retained predecessor; it
            # cannot count as the new independently qualified result.
            current_predecessor=fx.owner_role.emit('IMPLEMENTATION_EVIDENCE','Current isolated source subject')
            legacy=fx.owner_role.handoff('VALIDATION',evidence_refs=[current_predecessor])
            harness=validators.ValidationIntegrationTests()
            harness.fx=fx.fx;harness.v=legacy;harness.runtime=fx.owner.runtime;harness.root=fx.fx.outputs
            harness.sequence=0;harness.calls=[];harness.producer_context=fx.fx.a.thread_id
            previous=legacy.validate(harness.request(),harness.provider()).to_dict()['evidence_ref']
            reviewer_id=str(uuid.uuid4());fx.creation(reviewer_id)
            creation=platform_provenance(fx.owner_role)
            reviewer_path=fx.path.parent/('context-'+reviewer_id+'.jsonl')
            reviewer_path.write_text(json.dumps({'ordinal':1,'type':'session_meta','payload':{
                'id':reviewer_id,'session_id':reviewer_id,'thread_source':'agent_created_thread',
                'originator':'codex_work_desktop','cwd':str(reviewer_path.parent)}})+'\n')
            from aipe_vnext_m2.gates.contracts import canonical_hash
            state_value=fx.owner.load()
            produced=state_value['e2_context_delegations'][canonical_hash(fx.delegation)]['producer_evidence_ref']
            expiry=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
            delegation=register_delegation(producer,context_id=reviewer_id,requested_role='VALIDATION',
                creation_ref=creation,predecessor_ref=previous,evidence_refs=[previous,produced],
                replacement_reason='Isolated C independent fixture',expires_at=expiry,
                producer_delegation_ref=fx.delegation)
            def publish(path,actor,ref):
                rows=path.read_text().splitlines();ordinal=max(json.loads(row)['ordinal'] for row in rows)+1
                with path.open('a') as stream:stream.write(json.dumps({'ordinal':ordinal,'type':'event_msg',
                    'payload':{'type':'item_completed','item':{'type':'CommandExecution',
                        'command':['SYNTHETIC_OWNER_PUBLICATION'],'status':'completed','exit_code':0,
                        'aggregated_output':json.dumps(delegation_publication_receipt(actor,ref))}}})+'\n')
            def enter(ref):
                body=json.loads(json.loads(Path(ref['ref']).read_text())['claim'])
                fx.owner.runtime._e2_live_roles={}
                proposal=qualification_proposal(context_facts=_collect_test_metadata(reviewer_path,reviewer_id),
                    fixed_subject=body['fixed_subject'],requested_role=body['requested_role'],delegation_ref=ref,
                    predecessor_ref=body['predecessor_ref'],replacement_reason=body['replacement_reason'],
                    producer_context=body['producer_context'],evidence_refs=body['evidence_refs'],
                    isolation_ref=body['creation_ref'],owner_revision=1)
                return fresh_context_entry(fx.owner,proposal)
            publish(fx.path,producer,delegation)
            with patch.dict(os.environ,{'CODEX_THREAD_ID':reviewer_id}):
                validator=enter(delegation);harness.v=validator;harness.producer_context=fx.context
                result=validator.validate(harness.request(),harness.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
                self.assertEqual('SUCCESS',result['unified_outcome']['outcome_code'])
                audit_ref=register_delegation(validator,context_id=reviewer_id,requested_role='AUDIT',
                    creation_ref=creation,predecessor_ref=result['evidence_ref'],evidence_refs=[result['evidence_ref']],
                    replacement_reason='Original independent Audit fixture',expires_at=expiry)
                publish(reviewer_path,validator,audit_ref)
                auditor=enter(audit_ref)
                auditor.audit_evidence([result['evidence_ref']],require_independent=True)
            producer=producer.refreshed()
            try:admitted=admission.admit_scoped_continuation(producer)
            except AuthorityRejected:
                from aipe_vnext_m2.production.validation_evidence import stable_records
                _,invalid,_=stable_records(fx.fx.outputs/'evidence',context_owner=fx.owner)
                self.fail('Original owner rejected current typed fixture: '+json.dumps(invalid))
            local=admitted['facts']['scopes'][0]['local_protection'][0]
            self.assertTrue(local['strict_exit_supported']);self.assertTrue(local['completed_obligations']['INDEPENDENT_REVIEW'])
            target=fx.fx.outputs/'code/app.txt';target.write_text('drift')
            with self.assertRaises(AuthorityRejected):admission.admit_scoped_continuation(producer)
            target.write_text('1')
            with patch.dict(os.environ,{'CODEX_THREAD_ID':reviewer_id}):revoke_admission(auditor)
            with self.assertRaises(AuthorityRejected):admission.admit_scoped_continuation(producer)
        finally:fx.tearDown()

    def test_actual_scoped_owner_excludes_unrelated_strict_but_keeps_dependencies_and_global_floor(self):
        from tests.m2 import test_role_question as roles, test_validation_semantics as validators
        from aipe_vnext_m2.production import execution_admission as admission
        fx=roles.RoleQuestionIntegrationTests();fx.setUp()
        try:
            original_gate=deepcopy(fx.a.runtime.dispatcher.human_gates.load('HG-Q1'))
            fx.fx.decide(fx.s,fx.a)
            base=fx.outputs
            root_a=str((base/'A/code').resolve())
            def prepare(name,factors,dependencies=()):
                fx.outputs=base/name;fx.protected=fx.outputs/'approved'
                fx.protected.mkdir(parents=True)
                (fx.protected/'spec.md').write_text('Synthetic approved baseline')
                candidate=fx.a.runtime.repository.read(fx.a.runtime.candidate_id)
                policy={'candidate_ref':{k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')},
                    'production_root':str((fx.outputs/'code').resolve()),'boundaries':['CONTINUE_DESIGN'],
                    'governance_projection':{'scope':str((fx.outputs/'code').resolve()),'factors':factors,
                        'shared_dependencies':list(dependencies),'mandatory_obligations':[]}}
                (fx.protected/'session-execution.json').write_text(json.dumps(policy))
                producer=fx.implementation()
                producer.write_text('production','app.txt','1',decision_need=roles.local_need())
                evidence=producer.emit('IMPLEMENTATION_EVIDENCE','Actual isolated fixture source')
                validator=producer.handoff('VALIDATION',evidence_refs=[evidence])
                harness=validators.ValidationIntegrationTests()
                harness.fx=fx;harness.v=validator;harness.runtime=fx.a.runtime;harness.root=fx.outputs
                harness.sequence=0;harness.calls=[];harness.producer_context=fx.a.runtime._codex_decision_adapter.thread_id
                result=validator.validate(harness.request(),harness.provider()).to_dict()
                self.assertEqual('SUCCESS',result['unified_outcome']['outcome_code'])
                return producer.refreshed()
            strict=prepare('A',{**FACTORS,'authority':'CHANGED'})
            safe=prepare('B',FACTORS)
            dependent=prepare('C',FACTORS,[root_a])
            unknown=prepare('D',FACTORS,[str(base/'unbound/code')])
            with self.assertRaisesRegex(AuthorityRejected,'INDEPENDENT_REVIEW'):
                admission.admit_scoped_continuation(strict)
            with self.assertRaisesRegex(AuthorityRejected,'INDEPENDENT_REVIEW'):
                admission.admit_scoped_continuation(dependent)
            with self.assertRaisesRegex(AuthorityRejected,'DEPENDENCY_NOT_BOUND'):
                admission.admit_scoped_continuation(unknown)
            with self.assertRaises(AuthorityRejected):admission.admit(fx.a.runtime,'CONTINUE_DESIGN')
            result=admission.admit_scoped_continuation(safe)
            self.assertEqual([safe.descriptor()['domain_roots']['production']],
                [row['scope'] for row in result['facts']['scopes']])
            self.assertFalse(result['execution_authorization'])
            with patch('aipe_vnext_m2.production.progression.active_gate',return_value=original_gate):
                with self.assertRaisesRegex(AuthorityRejected,'MANDATORY_GATE_OPEN'):
                    admission.admit_scoped_continuation(safe)
            with self.assertRaisesRegex(AuthorityRejected,'ISSUED_CURRENT_SCOPE_ROLE_REQUIRED'):
                admission.admit_scoped_continuation({'scope':safe.descriptor()['domain_roots']['production']})
            with safe.scoped_continuation():
                with self.assertRaisesRegex(AuthorityRejected,'CANNOT_RUN_CANDIDATE_EFFECT'):
                    admission.check_effect(fx.a.runtime,'CONTINUE_DESIGN')
                path=safe.write_text('production','app.txt','2',decision_need=roles.local_need())
                self.assertEqual('2',path.read_text())
                with self.assertRaisesRegex(AuthorityRejected,'ACTOR_OR_REUSE_INVALID'):
                    safe.write_text('production','app.txt','3',decision_need=roles.local_need())
            self.assertEqual('2',path.read_text())
        finally:fx.tearDown()

    def test_exact_contract_and_missing_evidence_cannot_exit_strict(self):
        d={'candidate_ref':{'id':'C'},'domain_roots':{'production':'/isolated/A'}}
        role=SimpleNamespace(_fresh=lambda:None,descriptor=lambda:d)
        policy={**d,'production_root':'/isolated/A','boundaries':['CONTINUE_DESIGN'],
            'governance_projection':{'scope':'/isolated/A','factors':{**FACTORS,'authority':'CHANGED'},
                'shared_dependencies':[],'mandatory_obligations':[]}}
        expected={'project_ref':{},'candidate_ref':d['candidate_ref'],'artifact_identity':'fixture'}
        issues={'status':'COMPLETE','current_open':[]}
        with patch.object(risk,'subject',return_value=expected):
            v=risk.local_protection(role,policy,boundary='CONTINUE_DESIGN',records=[],issues=issues)
            self.assertFalse(v['strict_exit_supported']);self.assertIn('INDEPENDENT_REVIEW',v['missing_obligations'])
            drift=deepcopy(policy);drift['candidate_ref']={'id':'OTHER'}
            with self.assertRaises(AuthorityRejected):risk.local_protection(role,drift,boundary='CONTINUE_DESIGN',records=[],issues=issues)

    def test_original_validation_completion_and_state_collector(self):
        from tests.m2 import test_continuity_attempts as fixtures
        fx=fixtures.ContinuityIntegrationTests();fx.setUp()
        try:
            result=fx.v.validate(fx.configured(),fx.actual_provider()).to_dict()
            self.assertTrue(result['validation_started'],result)
            collected=state.collect(fx.v,scope='validation-A',validation_ref=result['evidence_ref'])
            self.assertTrue(all(collected['completion']['conditions'].values()))
            self.assertEqual('SUCCESS',state.project(collected)['level1']['dimensions']['original_owner_outcome'])
            Path(result['evidence_ref']['ref']).unlink()
            stale=state.refresh_view(collected,fx.v,scope='validation-A',validation_ref=result['evidence_ref'])
            self.assertNotEqual('SUCCESS',stale['level1']['dimensions']['outcome'])
        finally:fx.tearDown()

    def test_legacy_success_is_not_six_condition_completion(self):
        from tests.m2 import test_validation_semantics as fixtures
        fx=fixtures.ValidationIntegrationTests();fx.setUp()
        try:
            result=fx.v.validate(fx.request(),fx.provider()).to_dict()
            collected=state.collect(fx.v,scope='validation-A',validation_ref=result['evidence_ref'])
            self.assertEqual('INCOMPLETE',collected['completion']['completeness'])
            self.assertNotEqual('SUCCESS',state.project(collected)['level1']['dimensions']['outcome'])
            self.assertEqual('NEEDS_HUMAN_DECISION',state.project(collected)['level1']['dimensions']['outcome'])
            self.assertEqual('SUCCESS',result['unified_outcome']['outcome_code'])
        finally:fx.tearDown()

    def test_original_platform_window_reader_synthetic_is_not_real(self):
        from tests.m2 import test_human_decision_authority as fixtures
        from aipe_vnext_m2.production.validation_evidence import pin
        fx=fixtures.HumanDecisionAuthorityTests();fx.setUp()
        try:
            session,adapter,context=fx.start()
            path=adapter.port.root/'contexts'/(context['context_id']+'.json')
            identity=fx.log.user('REJECT')
            request={'context_ref':pin(path),'interaction_id':identity,'prepared_refs':[pin(path)],
                'scope':'HG-Q1','reason':'DECISION'}
            result=windows.measure(adapter.runtime,[request])
            self.assertEqual(1,result['synthetic_window_count']);self.assertIsNone(result['real_Human_window_count'])
            self.assertEqual('UNKNOWN',result['normal_target_evaluation'])
            self.assertEqual('OWNER_BOUND',result['prepared_window_metric'])
            copied=adapter.path.parent/'caller-context.json';copied.write_bytes(path.read_bytes())
            unbound=windows.measure(adapter.runtime,[{**request,'context_ref':pin(copied)}])
            self.assertIsNone(unbound['observed_window_count']);self.assertEqual('UNKNOWN',unbound['prepared_window_metric'])
            wrong_scope=windows.measure(adapter.runtime,[{**request,'scope':'RELEASE'}])
            self.assertIsNone(wrong_scope['observed_window_count'])
            with self.assertRaises(AuthorityRejected):windows.measure(adapter.runtime,[{**request,'interaction_id':'invented'}])
        finally:fx.tearDown()
