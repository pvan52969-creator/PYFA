"""B2 synthetic owner integration and explicit presentation/semantic oracles."""
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.production.validation import ValidatorProvider
from aipe_vnext_m2.production.validation_semantics import derived, OUTCOMES, outcome
from aipe_vnext_m2.production.validation_evidence import pin, subject, read_record
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.interaction import compatibility as compat, state
from aipe_vnext_m2.interaction.grammar import CanonicalRequest, grammar_identity, production_route, validation_route
from aipe_vnext_m2.interaction.routing import resolve_intent
from aipe_vnext_m2.interaction.presentation import NEXT
from tests.m2 import test_validation_semantics as vf, test_role_question as qf, test_recovery_risk as rf

B2_RUNNER_VERSION = 'B2_SYNTHETIC_RUNNER_V1'
CALLS = []
EVIDENCE = {}


def fixture_runner(packet):
    CALLS.append(packet)
    return vf.observation(packet['fixture']['input'], packet['fixture']['expected'])


def save(group, rows):
    path = os.environ.get('AIPE_B2_EVIDENCE_DIR')
    if path:
        root = Path(path); root.mkdir(parents=True, exist_ok=True)
        (root / (group + '.json')).write_text(json.dumps(rows, ensure_ascii=False, indent=2))


def configured(root, request):
    provider = ValidatorProvider('b2-fixture', 'DETERMINISTIC_TESTS', fixture_runner)
    r = request.to_dict(); path = Path(r['contract_ref']['ref']); contract = json.loads(path.read_text())
    old_support = contract.get('compatibility', {}).get('support_ref')
    contract['source_refs'] = [ref for ref in contract['source_refs'] if ref != old_support]
    contract.pop('compatibility', None)
    contract['contract_version'] = 'B2_EXPECTED_V1'
    fixture_path = root / 'b2-fixture.json'
    fixture_path.write_text(json.dumps({'fixture_format': 'AIPE_E3_FIXTURE_V1', 'fixture_version': 'B2_FIXTURE_V1',
        'generation': 1, 'declared_relationship': 'EXACT_V1', 'input': 1, 'expected': 1}))
    fixture_ref = pin(fixture_path)
    row = {'id': 'EXACT_V1', 'fixture': {'version': 'B2_FIXTURE_V1', 'source': fixture_ref, 'generation': 1},
           'runner': compat.runner_identity(fixture_runner), 'grammar': {k:v for k,v in grammar_identity().items() if k!='ref'},
           'expected_contract': compat.expected_identity(contract),
           'provider': {'provider_id': provider.provider_id, 'provider_type': provider.provider_type}}
    support_path = root / 'b2-support.json'
    support_path.write_text(json.dumps({'compatibility_format': compat.SCHEMA, 'authority_kind': 'VERSIONED_CONTRACT',
        'subject': r['subject'], 'source_refs': [fixture_ref],
        'generation': 1, 'relationships': [row]}))
    support_ref = pin(support_path)
    contract['compatibility'] = {'schema_version': compat.SCHEMA, 'support_ref': support_ref}
    contract['source_refs'].append(support_ref)
    path.write_text(json.dumps(contract)); r['contract_ref'] = pin(path)
    declaration = {'schema_version': compat.SCHEMA, 'fixture_ref': fixture_ref, 'relationship': 'EXACT_V1',
                   'support_generation': 1, **{k: row[k] for k in ('runner', 'grammar', 'expected_contract')}}
    return derived(r), provider, declaration


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name); CALLS.clear()
        source = self.root / 'source.json'; source.write_text('{"expected":1}')
        contract = self.root / 'contract.json'; contract.write_text(json.dumps({'subject': {'candidate': 'synthetic'},
            'claim_id': 'one', 'expected': 1, 'authority_kind': 'VERSIONED_CONTRACT', 'source_refs': [pin(source)]}))
        self.original = derived({'subject': {'candidate': 'synthetic'}, 'claim_id': 'one', 'contract_ref': pin(contract)})
        self.request, self.provider, self.d = configured(self.root, self.original)
    def tearDown(self): self.tmp.cleanup()
    def modify_fixture(self, **kwargs):
        p = self.root / 'b2-fixture.json'; v = json.loads(p.read_text()); v.update(kwargs); p.write_text(json.dumps(v)); self.d['fixture_ref'] = pin(p)
    def test_positive_qualification(self):
        result = compat.preflight(self.request, self.provider, self.d)
        self.assertEqual('COMPATIBLE', result['status'], result); self.assertFalse(CALLS)
        save('compatibility-positive-preflight', result)
    def test_supported_sources_consumed_by_original_e2_ancestry(self):
        from aipe_vnext_m2.production.validation_evidence import resolve_validation_ancestry,read_ref
        value=self.request.to_dict();contract=json.loads(read_ref(value['contract_ref']))
        result=resolve_validation_ancestry(contract,value)
        self.assertEqual({'depth':0,'parents':[],'meta':False},result)

    def test_fourteen_callback_blocking_cases(self):
        cases = ['missing_fixture_version', 'missing_runner_version', 'missing_grammar_version',
                 'unsupported_fixture_version', 'unsupported_runner_version', 'unsupported_grammar_version',
                 'fixture_hash_tamper', 'runner_identity_drift', 'grammar_identity_drift',
                 'support_relationship_drift', 'wrong_expected_contract', 'unknown_relationship',
                 'missing_required_metadata', 'stale_declared_compatibility']
        rows = []
        for name in cases:
            # Restore each explicit original source; no negative inherits an earlier failure.
            self.request, self.provider, self.d = configured(self.root, self.original)
            self.assertEqual('COMPATIBLE', compat.preflight(self.request, self.provider, self.d)['status'])
            d = self.d
            if name == 'missing_fixture_version': self.modify_fixture(fixture_version=None)
            elif name == 'missing_runner_version': d['runner'].pop('version')
            elif name == 'missing_grammar_version': d['grammar'].pop('version')
            elif name == 'unsupported_fixture_version': self.modify_fixture(fixture_version='V999')
            elif name == 'unsupported_runner_version': d['runner']['version'] = 'V999'
            elif name == 'unsupported_grammar_version': d['grammar']['version'] = 'V999'
            elif name == 'fixture_hash_tamper': (self.root / 'b2-fixture.json').write_text('{}')
            elif name == 'runner_identity_drift': d['runner']['module_sha256'] = '0'*64
            elif name == 'grammar_identity_drift': d['grammar']['sha256'] = '0'*64
            elif name == 'support_relationship_drift': (self.root / 'b2-support.json').write_text('{}')
            elif name == 'wrong_expected_contract': d['expected_contract']['sha256'] = '0'*64
            elif name == 'unknown_relationship': d['relationship'] = 'UNKNOWN'
            elif name == 'missing_required_metadata': self.modify_fixture(generation=None)
            elif name == 'stale_declared_compatibility': d['support_generation'] = 2
            with self.subTest(name=name):
                result = compat.execute_compatible_validation(None, None, validation_request=self.request,
                            provider=self.provider, declaration=d)
                self.assertEqual('COMPATIBILITY_REJECTED', result['compatibility']['status'])
                self.assertIsNone(result['owner_result']); self.assertFalse(CALLS)
                self.assertFalse(result['compatibility']['product_failure'])
                self.assertTrue(all({'expected','actual','source','reason','remedy'} <= set(c) for c in result['compatibility']['checks']))
                rows.append({'case': name, 'result': result, 'callback_count': len(CALLS)})
        save('compatibility-matrix', rows)
    def test_unknown_missing_and_callable_substitution(self):
        for d in (None, {}, {'grammar': []}):
            self.assertEqual('COMPATIBILITY_REJECTED', compat.preflight(self.request, self.provider, d)['status'])
        other = replace(self.provider, executor=lambda _: vf.observation())
        self.assertEqual('COMPATIBILITY_REJECTED', compat.preflight(self.request, other, self.d)['status'])
        with patch(__name__ + '.B2_RUNNER_VERSION', ''):
            self.assertEqual('COMPATIBILITY_REJECTED', compat.preflight(self.request, self.provider, self.d)['status'])
        self.assertFalse(CALLS)
    def test_malformed_metadata_returns_diagnostic_before_callback(self):
        path=Path(self.request.to_dict()['contract_ref']['ref'])
        value=json.loads(path.read_text());value['source_refs']=None;path.write_text(json.dumps(value))
        req=self.request.to_dict();req['contract_ref']=pin(path)
        result=compat.execute_compatible_validation(None,None,validation_request=derived(req),provider=self.provider,declaration=self.d)
        self.assertEqual('COMPATIBILITY_REJECTED',result['compatibility']['status']);self.assertFalse(CALLS)
        self.assertTrue(result['compatibility']['checks'][0]['remedy'])

    def test_same_path_repin_cannot_requalify_fixture_or_expected(self):
        old = deepcopy(self.d)
        self.modify_fixture(generation=2, input=9)
        self.assertEqual('COMPATIBILITY_REJECTED', compat.preflight(self.request, self.provider, self.d)['status'])
        p = Path(self.request.to_dict()['contract_ref']['ref']); v = json.loads(p.read_text()); v['expected'] = 9; p.write_text(json.dumps(v))
        r = self.request.to_dict(); r['contract_ref'] = pin(p)
        self.assertEqual('COMPATIBILITY_REJECTED', compat.preflight(derived(r), self.provider, old)['status'])
        save('fixture-corrective-boundary', {'old_declaration': old, 'new_declaration': self.d,
             'automatic_repair': False, 'new_generation_without_new_authorization_supported_tuple': 'REJECTED'})


def retain(name, root, runtime):
    import shutil
    dest = os.environ.get('AIPE_B2_EVIDENCE_DIR')
    if not dest: return
    target = Path(dest)/'sources'/name
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root, target/'e2-owned', dirs_exist_ok=True)
    shutil.copytree(runtime.human_decision_port.root, target/'human-decisions', dirs_exist_ok=True)
    adapter = runtime._codex_decision_adapter
    if adapter is not None: shutil.copy2(adapter.path, target/'platform.jsonl')
    (target/'source-map.json').write_text(json.dumps({'original_root':str(root), 'retained_root':str(target/'e2-owned'),
        'original_port_root':str(runtime.human_decision_port.root), 'retained_port_root':str(target/'human-decisions'),
        'synthetic':True}, indent=2))


def raw_fixture():
    return {'subject': {'project_ref': {'project': 'synthetic'}, 'candidate_ref': {'candidate_id': 'synthetic'}, 'artifact_identity': 'synthetic'},
        'candidate': {'candidate_id': 'synthetic'}, 'scope': 'SYNTHETIC_VALIDATION_ONLY',
        'freshness': 'CURRENT_AT_READ', 'role': 'VALIDATION', 'stage': 'VALIDATION', 'gate': None,
        'question': None, 'risks': [], 'human_submission': None, 'sources': {'fixture': 'explicit presentation oracle; not current authority'},
        'issues': {'status': 'COMPLETE', 'severity_counts': {'P1': 0, 'P2': 0, 'P3': 0}, 'current_open_p1_count': 0,
                   'current_open_p2_count': 0, 'current_open': [], 'historical_closed': []},
        'admission': {'permitted': True, 'reason_codes': []}, 'validation': None}


class ProjectionTests(unittest.TestCase):
    def test_seven_outcomes_and_three_layer_semantics(self):
        expected = {'SUCCESS': 'CONTINUE', 'SUCCESS_WITH_CONCERNS': 'CONTINUE', 'NEEDS_HUMAN_DECISION': 'ASK_HUMAN',
                    'NEEDS_CORRECTIVE': 'RUN_CORRECTIVE', 'BLOCKED': 'STOP_BLOCKED',
                    'INVALID_EVIDENCE': 'STOP_BLOCKED', 'INTERRUPTED': 'STOP_BLOCKED'}
        self.assertEqual(set(expected), set(OUTCOMES)); rows = []
        for code, action in expected.items():
            raw = raw_fixture(); raw['validation'] = {'payload': {'unified_outcome': outcome(code,
                domain='VALIDATION', subject=raw['subject'], evidence_refs=[], provenance={'synthetic': True}, role='VALIDATION', provider='oracle')}}
            view = state.project(raw)
            self.assertEqual(action, view['level1']['next_action_code'])
            self.assertEqual(view['level1']['facts'], view['level2']['facts']); self.assertEqual(view['level2']['facts'], view['level3']['facts'])
            self.assertFalse(view['level1']['execution_authorization']); self.assertEqual('NOT_EVALUATED', view['level1']['facts']['release_readiness'])
            rows.append({'raw_owner_state': raw, 'expected_action': action, 'view': view})
        save('human-state-outcomes', rows)
    def test_six_next_actions_and_conflict_priority(self):
        cases = []
        def add(name, raw, expected):
            view = state.project(raw); self.assertEqual(expected, view['level1']['next_action_code'], name)
            cases.append({'case': name, 'raw_owner_state': raw, 'expected': expected, 'view': view})
        raw = raw_fixture(); add('not yet validated', deepcopy(raw), 'RUN_VALIDATION')
        raw['role'] = 'CORRECTIVE'; raw['validation'] = {'payload': {'unified_outcome': {'outcome_code': 'SUCCESS'}}}
        add('corrective completed needs independent owner', deepcopy(raw), 'RUN_INDEPENDENT_REVIEW')
        raw['role'] = 'VALIDATION'; add('eligible still not permission', deepcopy(raw), 'CONTINUE')
        raw['issues']['current_open_p2_count'] = 1; add('P2', deepcopy(raw), 'RUN_CORRECTIVE')
        raw['gate'] = {'status': 'OPEN'}; raw['question'] = {'action': 'INHERIT_CONVENTION'}
        add('mandatory Gate beats inherit', deepcopy(raw), 'ASK_HUMAN')
        raw['issues']['current_open_p1_count'] = 1; raw['risks'] = [{'acceptance': {'risk_accepted': True}}]
        add('P1 beats accepted P2', deepcopy(raw), 'STOP_BLOCKED')
        raw['issues']['current_open_p1_count'] = 0; raw['issues']['severity_counts']['P2'] = None
        add('UNKNOWN beats suggestion', deepcopy(raw), 'STOP_BLOCKED')
        raw = raw_fixture(); raw['freshness'] = 'STALE'; add('stale', raw, 'STOP_BLOCKED')
        raw=raw_fixture();raw['admission']={'permitted':False,'reason_codes':['E2_UNKNOWN_EXTERNAL_EFFECT']}
        add('owner UNKNOWN before any validation result',deepcopy(raw),'STOP_BLOCKED')
        raw['admission']['reason_codes']=['E2_CURRENT_EXECUTION_PROVENANCE_REQUIRED']
        add('missing authority before any validation result',deepcopy(raw),'STOP_BLOCKED')
        raw['admission']['reason_codes']=['E2_CURRENT_VALIDATION_EVIDENCE_REQUIRED']
        add('owner explicitly requires validation',deepcopy(raw),'RUN_VALIDATION')
        self.assertEqual({c['expected'] for c in cases}, set(dict(NEXT))); save('next-action-matrix', cases)
    def test_six_question_action_projection(self):
        rows=[]
        for action in state.QUESTION_ACTIONS:
            raw=raw_fixture(); raw['question']={'action':action,'question':{'recommendation':'NO_RECOMMENDATION','options':[],'why_this_matters':'Synthetic fixture'},'decision_refs':[],'convention_refs':[]}
            view=state.project(raw); self.assertEqual('NO_RECOMMENDATION',view['level1']['facts']['recommendation'])
            rows.append({'raw_owner_state':raw,'view':view})
        save('human-state-question-oracle',rows)
    def test_accept_received_is_not_committed_and_missing_counts_unknown(self):
        rows=[]
        for applied in (False,True):
            raw=raw_fixture();raw['human_submission']={'received':'ACCEPT','applied':applied}
            raw['admission']={'permitted':applied,'reason_codes':[] if applied else ['E2_MANDATORY_GATE_OPEN']}
            raw['issues']['status']='INVALID_EVIDENCE';raw['issues']['severity_counts']={'P1':None,'P2':None,'P3':None}
            view=state.project(raw);self.assertIsNone(view['level1']['facts']['issue_counts']['P1'])
            if not applied:self.assertIn('尚未推进',view['level1']['result'])
            self.assertEqual('STOP_BLOCKED',view['level1']['next_action_code']);rows.append({'raw_owner_state':raw,'view':view})
        save('human-state-admission-oracle',rows)
    def test_parity_with_independent_intent_oracle(self):
        rows=[]
        for text,expected in [('验证当前实现','VALIDATE'),('现在项目什么状态','STATUS'),('直接通过','DECIDE'),('不要直接通过',None)]:
            result=resolve_intent(text)
            self.assertEqual(expected, result['operation'])
            self.assertFalse(result['execution_authorization'])
            rows.append({'text':text,'expected':expected,'actual':result})
        subject_ref={'project':'oracle'};candidate={'candidate_id':'C','candidate_version':1,'candidate_hash':'a'*64}
        expected={'VALIDATE':('VALIDATION','RoleExecution.validate'), 'STATUS':('DERIVED','WorkingContext'),
                  'DECIDE':('PRODUCTION','HumanDecisionPort'), 'CORRECT':('CORRECTIVE','RoleExecution.write_text')}
        for operation,(mode,owner) in expected.items():
            request=CanonicalRequest.create(operation,subject_ref,candidate);p=production_route(request);v=validation_route(request)
            self.assertEqual(p['semantic_operation_identity'],v['semantic_operation_identity'])
            self.assertEqual(mode,p['definition']['mode']);self.assertEqual(owner,v['definition']['owner'])
            self.assertFalse(p['execution_authorization']);self.assertFalse(v['execution_authorization'])
        for operation in ('ACCEPT','RELEASE','UNKNOWN'):
            with self.assertRaises(ValueError):CanonicalRequest.create(operation,subject_ref,candidate)
        save('parity-semantic-oracle',{'routes':expected,'human_intent_observations':rows,'unknown_operations_rejected':['ACCEPT','RELEASE','UNKNOWN']})


class OwnerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fx=vf.ValidationIntegrationTests();self.fx.setUp();CALLS.clear()
    def tearDown(self):
        retain(self._testMethodName, self.fx.root, self.fx.runtime)
        self.fx.tearDown()
    def configured(self):return configured(self.fx.root,self.fx.request())
    def canonical(self):
        s=subject(self.fx.v);return CanonicalRequest.create('VALIDATE',s['project_ref'],s['candidate_ref'])
    def test_positive_both_surfaces_enter_real_validation_owner(self):
        rows=[]
        for surface in ('PRODUCTION','VALIDATION'):
            request,provider,declaration=self.configured()
            result=compat.execute_compatible_validation(self.canonical(),self.fx.v,validation_request=request,
                        provider=provider,declaration=declaration,surface=surface)
            self.assertEqual('SUCCESS',result['owner_result']['unified_outcome']['outcome_code'],result)
            self.assertTrue(result['owner_result']['evidence_ref']);self.assertTrue(result['compatibility']['provider_callback_executed'])
            self.assertEqual('VALIDATION',read_record(result['owner_result']['evidence_ref'])['original_producer'])
            rows.append(result)
        self.assertEqual(2,len(CALLS));save('parity-real-owner',rows)
    def test_pre_callback_window_recheck(self):
        request,provider,d=self.configured()
        from aipe_vnext_m2.production.role_authority import RoleExecution
        original=RoleExecution.validate
        def mutate(role,*args,**kw):
            (self.fx.root/'b2-fixture.json').write_text('{}')
            return original(role,*args,**kw)
        with patch.object(RoleExecution,'validate',mutate):
            result=compat.execute_compatible_validation(self.canonical(),self.fx.v,validation_request=request,provider=provider,declaration=d)
        self.assertFalse(CALLS);self.assertEqual('COMPATIBILITY_REJECTED',result['compatibility']['status'])
        self.assertFalse(result['compatibility']['validation_started']);self.assertTrue(result.get('owner_diagnostic'))
        save('compatibility-window',result)
    def test_owner_question_and_stale_source_view(self):
        role=self.fx.fx.role();rows=[]
        for need in (qf.need(blocking=True),qf.need(),qf.local_need(),qf.need(risk_acceptance=True)):
            raw=state.collect(role,scope='question',need=need);view=state.project(raw)
            self.assertEqual(raw['question']['action'],view['level1']['facts']['question_action']);rows.append({'raw':raw,'view':view})
        previous=state.collect(role,scope='status')
        self.fx.fx.working.note('working_assumption', 'new direction')
        view=state.refresh_view(previous,role,scope='status')
        self.assertEqual('CURRENT_AT_READ',view['level1']['facts']['freshness'])
        self.assertFalse(view['level1']['facts']['refresh']['previous_current'])
        self.assertFalse(view['level1']['execution_authorization'])
        save('human-state-real-question',rows);save('human-state-source-drift',view)
    def test_real_issue_missing_history_and_current_result(self):
        result=self.fx.v.validate(self.fx.request(severity='P1'),self.fx.provider(vf.observation(2,1))).to_dict();ref=result['evidence_ref']
        raw=state.collect(self.fx.v,scope='validation',validation_ref=ref,required_refs=[ref]);view=state.project(raw)
        self.assertEqual(1,view['level1']['facts']['issue_counts']['P1']);self.assertEqual('STOP_BLOCKED',view['level1']['next_action_code'])
        Path(ref['ref']).unlink();missing=state.collect(self.fx.v,scope='validation',required_refs=[ref]);mv=state.project(missing)
        self.assertIsNone(mv['level1']['facts']['issue_counts']['P1']);save('human-state-real-issues',[{'raw':raw,'view':view},{'raw':missing,'view':mv}])
    def test_forged_role_or_foreign_validation_not_current(self):
        with self.assertRaises(AuthorityRejected):state.collect('VALIDATION',scope='scope')
        with self.assertRaises(AuthorityRejected):state.collect(self.fx.v,scope='')
        result=self.fx.v.validate(self.fx.request(),self.fx.provider()).to_dict()
        role=self.fx.fx.implementation();role.write_text('production','app.txt','changed',decision_need=qf.local_need())
        v=role.handoff('VALIDATION',evidence_refs=[role.emit('IMPLEMENTATION_EVIDENCE','Changed actual subject')])
        stale=state.collect(v,scope='validation',validation_ref=result['evidence_ref'])
        self.assertIsNone(stale['validation'])
        self.assertTrue(any(x['reason']=='STATUS_VALIDATION_SUBJECT_STALE' for x in stale['unknowns']))
        self.assertEqual('STOP_BLOCKED',state.project(stale)['level1']['next_action_code'])


class AdditionalOwnerTests(unittest.TestCase):
    def test_decision_convention_inheritance_mandatory_and_stale(self):
        fx=qf.RoleQuestionIntegrationTests();fx.setUp();rows=[]
        try:
            event=fx.fx.submit(fx.s,fx.a,fx.fx.payload(fx.s,fx.a))
            for need,expected in [(qf.need(decision_id=event['decision_id']),'INHERIT_DURABLE_DECISION'),
                                  (qf.need(decision_id=event['decision_id'],mandatory_gate=True),'MUST_ASK_HUMAN')]:
                raw=state.collect(fx.role(),scope='question',need=need)
                self.assertEqual(expected,raw['question']['action']);rows.append({'raw':raw,'view':state.project(raw)})
            store,ident,_=fx.fx.knowledge(fx.s,'CONVENTION',claim={'key':'style:/indent','value':'spaces'})
            raw=state.collect(fx.role(),scope='question',need=qf.need(convention_key='style:/indent'))
            self.assertEqual('INHERIT_CONVENTION',raw['question']['action']);rows.append({'raw':raw,'view':state.project(raw)})
            store.mark_stale(ident,reason='Needs review')
            raw=state.collect(fx.role(),scope='question',need=qf.need(convention_key='style:/indent'))
            self.assertEqual('ASK_HUMAN',raw['question']['action']);rows.append({'raw':raw,'view':state.project(raw)})
            save('human-state-real-inheritance',rows)
        finally:
            retain(self._testMethodName,fx.outputs,fx.a.runtime);fx.tearDown()

    def test_risk_real_acceptance_open_expiry_scope_and_source_drift(self):
        fx=rf.RecoveryRiskTests();fx.setUp();rows=[]
        try:
            audit,finding,proposal,ident=fx.accepted(edit=lambda c:c['governance']['risk'].update(validation_not_performed=['browser'], unknowns=['real-user-walkthrough']))
            query={'scope':'residual-risk','risk_requests':[{'finding_ref':finding,'boundary':'CONTINUE_DESIGN','decision_id':ident}]}
            raw=state.collect(audit,**query)
            self.assertEqual('CURRENT_OPEN',raw['risks'][0]['issue_state'])
            self.assertTrue(raw['risks'][0]['acceptance']['risk_accepted'])
            self.assertEqual(['browser'],raw['risks'][0]['unverified'])
            self.assertTrue(raw['risks'][0]['declared_expiry'])
            self.assertFalse(raw['risks'][0]['acceptance']['gate_accept'])
            rows.append({'case':'accepted-open','raw':raw,'view':state.project(raw)})
            # Frozen future clock at the original owner expiry predicate, not a presentation override.
            with patch('aipe_vnext_m2.production.human_risk.unexpired',return_value=False):
                expired=state.collect(audit,**query)
                self.assertFalse(expired['risks'][0]['acceptance']['risk_accepted'])
                rows.append({'case':'expired','raw':expired,'view':state.project(expired)})
            from aipe_vnext_m2.production import human_risk
            denied=human_risk.acceptance_view(audit,ident,boundary='RELEASE',finding_ref=finding).to_dict()
            self.assertFalse(denied['progression_permitted']);rows.append({'case':'wrong-boundary','raw_owner_state':denied})
            contract_path=Path(read_record(finding)['payload']['request']['contract_ref']['ref'])
            contract_path.write_text('{}')
            drift=state.refresh_view(raw,audit,**query)
            self.assertEqual('STOP_BLOCKED',drift['level1']['next_action_code'])
            self.assertTrue(drift['level1']['facts']['unknowns'])
            self.assertFalse(drift['level1']['execution_authorization'])
            rows.append({'case':'source-drift','view':drift});save('human-state-real-risk',rows)
        finally:
            retain(self._testMethodName,fx.root,fx.runtime);fx.tearDown()

    def test_historical_closure_does_not_hide_new_occurrence(self):
        from aipe_vnext_m2.inspection.current_issues import judge_closure, current_issue_view
        fx=vf.ValidationIntegrationTests();fx.setUp()
        try:
            f,c,v,a=fx.closure_chain()
            before=state.collect(a,scope='issue-history')
            self.assertGreater(before['issues']['current_open_p1_count'],0)
            closure=judge_closure(a,finding_ref=f,corrective_ref=c,validation_ref=v)
            raw=state.collect(a,scope='issue-history')
            self.assertEqual(0,raw['issues']['current_open_p1_count']);self.assertTrue(raw['issues']['historical_closed'])
            # A new occurrence is a new original owner validation; prior closure cannot cover it.
            # Use the exact issued validator that produced the successful current record.
            # Existing closure fixture exposes AUDIT only; obtain validator through a real new implementation handoff.
            impl=fx.fx.implementation();produced=impl.emit('IMPLEMENTATION_EVIDENCE','Another exact subject')
            val=impl.handoff('VALIDATION',evidence_refs=[produced])
            failure=val.validate(fx.request(val,severity='P1'),fx.provider(vf.observation(2,1))).to_dict()
            later=state.collect(val,scope='issue-history',required_refs=[failure['evidence_ref']])
            self.assertGreater(later['issues']['current_open_p1_count'],0);self.assertTrue(later['issues']['historical_closed'])
            save('human-state-real-history',[{'raw':before,'view':state.project(before)},
                 {'raw':raw,'view':state.project(raw),'closure':closure},{'raw':later,'view':state.project(later)}])
        finally:
            retain(self._testMethodName,fx.root,fx.runtime);fx.tearDown()

    def test_real_human_accept_applied_and_admission_rejected(self):
        from tests.m2 import test_universal_final_admission as uf
        rows=[]
        for allowed in (True,False):
            fx=uf.UniversalAdmissionTests();fx.setUp()
            try:
                if allowed:fx.pass_validation()
                else:fx.failure()
                result=fx.submit('ADAPTER');fx.assert_submission(result,allowed)
                if allowed:ref=pin(Path(result['result']['human_decision_receipt']))
                else:
                    paths=list((fx.runtime.human_decision_port.root/'interaction-traces').glob('admission-*.json'))
                    self.assertEqual(1,len(paths));ref=pin(paths[0])
                human=state._human_submission(fx.runtime,ref)
                self.assertEqual('ACCEPT',human['received']);self.assertEqual(allowed,human['applied'])
                raw=raw_fixture();raw.update(human_submission=human,sources={'HumanDecisionPort':ref})
                raw['admission']={'permitted':allowed,'reason_codes':[] if allowed else result['admission']['reason_codes']}
                view=state.project(raw)
                if not allowed:self.assertIn('尚未推进',view['level1']['result'])
                rows.append({'raw_owner_state':human,'view':view,'admission':result['admission']})
                retain(self._testMethodName+str(allowed),fx.root,fx.runtime)
            finally:fx.tearDown()
        save('human-state-real-accept-admission',rows)


class CalibrationProjectionTests(unittest.TestCase):
    def success(self):
        raw=raw_fixture();raw['validation']={'payload':{'unified_outcome':{'outcome_code':'SUCCESS'}}}
        raw['admission']['boundary']='CONTINUE_DESIGN'
        return raw

    def test_typed_unknown_and_unrelated_reading(self):
        rows=[]
        for kind,expected in [('AUTHORITY','STOP_BLOCKED'),('EVIDENCE','STOP_BLOCKED'),
                              ('INFORMATIONAL','CONTINUE')]:
            raw=self.success();raw['unknowns']=[{'kind':kind,'class':'ADVISORY' if kind=='INFORMATIONAL' else 'HARD','scope':'test'}]
            view=state.project(raw);self.assertEqual(expected,view['level1']['next_action_code'])
            self.assertTrue(view['level1']['facts']['available_read_only_actions'])
            self.assertFalse(view['level1']['facts']['project_global_blocked'])
            rows.append({'raw':raw,'expected':expected,'view':view})
        raw=self.success();raw['issues']['severity_counts']['P3']=None
        view=state.project(raw);self.assertEqual('CONTINUE',view['level1']['next_action_code'])
        self.assertIsNone(view['level1']['facts']['issue_counts']['P3'])
        rows.append({'raw':raw,'view':view})
        raw=self.success();raw['compatibility']={'status':'UNKNOWN'}
        view=state.project(raw);self.assertEqual('ASK_HUMAN',view['level1']['next_action_code'])
        self.assertEqual('GUARDED',view['level1']['facts']['unknowns'][0]['class'])
        rows.append({'raw':raw,'view':view});save('unknown-classification',rows)

    def test_scope_and_role_are_not_stage(self):
        rows=[]
        for stage in ('业务需求梳理','独立核验'):
            raw=self.success();raw.update(role='AUDIT',stage=stage,scope='feature-one')
            raw['admission']={'permitted':False,'boundary':'CONTINUE_DESIGN','reason_codes':['E2_MANDATORY_GATE_OPEN']}
            view=state.project(raw)
            self.assertEqual('当前阶段：'+stage,view['level1']['stage'])
            self.assertEqual(stage,view['level3']['stage_code'])
            self.assertNotIn('正在',view['level1']['stage'])
            self.assertEqual('READ_STATUS',view['level1']['facts']['current_operation'])
            self.assertEqual('CONTINUE_DESIGN',view['level1']['facts']['blocked_scope']['boundary'])
            self.assertFalse(view['level1']['facts']['project_global_blocked'])
            for level in view.values():self.assertEqual(view['level1']['facts'],level['facts'])
            rows.append({'raw':raw,'view':view})
        save('role-stage',rows);save('under-constrained',rows);save('scoped-status',rows)

    def test_accepted_p2_uses_scoped_owner_facts_not_boolean(self):
        rows=[];raw=self.success();raw['scope']='CONTINUE_DESIGN';raw['issues'].update(current_open_p2_count=1,current_open=[{'finding_id':'F','severity':'P2'}])
        raw['issues']['severity_counts']['P2']=1
        raw['validation']['payload']['unified_outcome']['outcome_code']='NEEDS_CORRECTIVE'
        self.assertEqual('RUN_CORRECTIVE',state.next_action(raw))
        raw['risks']=[{'acceptance':{'risk_accepted':True}}]
        self.assertEqual('RUN_CORRECTIVE',state.next_action(raw))
        raw['admission']['facts']={'scopes':[{'subject':raw['subject'],'issues':deepcopy(raw['issues']),'accepted':['owner-event-hash']}]}
        view=state.project(raw);self.assertEqual('CONTINUE',view['level1']['next_action_code'])
        self.assertIn('仍 OPEN',view['level1']['result']);self.assertFalse(view['level1']['facts']['corrective_completion_is_closure'])
        rows.append({'case':'synthetic-owner-facts-oracle','raw':deepcopy(raw),'view':view})
        for case in ('expired','wrong-scope','P1','mandatory'):
            changed=deepcopy(raw)
            if case=='expired':changed['admission'].update(permitted=False,reason_codes=['E2_RISK_ACCEPTANCE_REQUIRED_OR_STALE'])
            elif case=='wrong-scope':changed['admission']['facts']['scopes'][0]['subject']={'different':True}
            elif case=='P1':changed['issues']['current_open_p1_count']=1
            else:changed['gate']={'status':'OPEN'}
            view=state.project(changed);self.assertNotEqual('CONTINUE',view['level1']['next_action_code'])
            rows.append({'case':case,'raw':changed,'view':view})
        save('accepted-p2-oracle',rows)

    def test_refresh_shows_new_scoped_facts(self):
        old=self.success();old['identity']=state._identity(old);rows=[]
        for relevant in (False,True):
            new=deepcopy(old)
            if relevant:new['candidate']={'candidate_id':'NEW'}
            else:new['sources']['unrelated_history_append']='informational'
            new['identity']=state._identity(new)
            with patch.object(state,'collect',return_value=new):view=state.refresh_view(old,None)
            self.assertEqual('CURRENT_AT_READ',view['level1']['facts']['freshness'])
            self.assertFalse(view['level1']['facts']['refresh']['previous_current'])
            self.assertEqual(relevant,view['level1']['facts']['refresh']['relevant_change'])
            self.assertEqual('CONTINUE',view['level1']['next_action_code'])
            self.assertFalse(view['level1']['execution_authorization'])
            rows.append({'synthetic_fresh_owner_return':True,'relevant':relevant,'old':old,'view':view})
        unchanged=deepcopy(old)
        with patch.object(state,'collect',return_value=unchanged):first=state.refresh_view(old,None)
        with patch.object(state,'collect',return_value=deepcopy(old)):second=state.refresh_view(first['level3']['raw_owner_state'],None)
        self.assertTrue(second['level1']['facts']['refresh']['previous_current'])
        save('scoped-refresh',rows)

    def test_exploration_cannot_be_presented_as_formal_success(self):
        raw=self.success();raw['validation']={'mode':'EXPLORATORY','authority_level':'NON_AUTHORITATIVE',
            'payload':{'unified_outcome':{'outcome_code':'SUCCESS'}}}
        view=state.project(raw)
        self.assertIsNone(view['level1']['facts']['original_outcome'])
        self.assertEqual('STOP_BLOCKED',view['level1']['next_action_code'])
        self.assertEqual('NOT_EVALUATED',view['level1']['facts']['release_readiness'])
        save('exploratory-projection-containment',{'raw':raw,'view':view})


def experimental_observer(packet, *, expected=1, raise_error=False):
    CALLS.append(packet)
    if raise_error:raise RuntimeError('experimental error')
    return vf.observation(packet['actual'],expected)


def formal_failure_runner(packet):
    CALLS.append(packet)
    return vf.observation(2,1)


class AcceptedRiskScopeTests(unittest.TestCase):
    def accepted(self):
        raw=raw_fixture();raw['scope']='CONTINUE_DESIGN'
        raw['issues'].update(current_open_p2_count=1,
                             current_open=[{'finding_id':'P2-one','status':'OPEN'}])
        raw['issues']['severity_counts']['P2']=1
        raw['admission'].update(boundary='CONTINUE_DESIGN',facts={'scopes':[
            {'subject':deepcopy(raw['subject']),'accepted':['owner-event-hash'],
             'issues':deepcopy(raw['issues'])}]})
        return raw

    def test_exact_and_cross_scope_three_layer_matrix(self):
        rows=[]
        # Only the exact boundary exists in the owner contract, no inferred children/aliases.
        for scope in ('CONTINUE_DESIGN','RELEASE','DEPLOY','GATE_ACCEPT','ALL',
                      'CONTINUE_DESIGN/feature-one','feature-one',None):
            raw=self.accepted();raw['scope']=scope;before=deepcopy(raw)
            view=state.project(raw);matching=scope=='CONTINUE_DESIGN'
            for level in view.values():
                self.assertEqual('CONTINUE' if matching else 'STOP_BLOCKED',level['next_action_code'])
                self.assertEqual(view['level1']['facts'],level['facts'])
                self.assertEqual(matching,level['facts']['risk_continuation'])
                self.assertFalse(level['execution_authorization'])
                self.assertFalse(level['facts']['project_global_blocked'])
                self.assertEqual('NOT_EVALUATED',level['facts']['release_readiness'])
            self.assertEqual(before,raw)
            self.assertEqual('OPEN',view['level2']['issues']['current_open'][0]['status'])
            if matching:
                self.assertIsNone(view['level1']['facts']['blocked_scope'])
                self.assertIn('CONTINUE_DESIGN',view['level1']['result'])
            else:
                blocked=view['level1']['facts']['blocked_scope']
                self.assertEqual(scope,blocked['display_scope'])
                self.assertEqual('CONTINUE_DESIGN',blocked['accepted_boundary'])
                self.assertIn('不覆盖当前 scope',view['level1']['result'])
                self.assertIn(str(scope),view['level1']['result'])
                self.assertIn('CONTINUE_DESIGN',view['level1']['result'])
                self.assertNotIn('已认可该范围',view['level1']['result'])
                self.assertTrue(view['level2']['blocker'])
            rows.append({'case':scope,'raw':raw,'view':view})
        save('scope-matrix',rows);save('l1-l2-l3',rows)

    def test_matching_scope_cannot_bypass_invalid_acceptance_p1_or_gate(self):
        rows=[]
        for case in ('expired','candidate-drift','subject-drift','P1','mandatory-gate'):
            raw=self.accepted()
            if case=='expired':
                raw['admission'].update(permitted=False,reason_codes=['E2_RISK_ACCEPTANCE_REQUIRED_OR_STALE'])
            elif case=='candidate-drift':
                raw['subject']['candidate_ref']={'candidate_id':'changed'}
                raw['candidate']=deepcopy(raw['subject']['candidate_ref'])
            elif case=='subject-drift':raw['subject']['artifact_identity']='changed'
            elif case=='P1':
                raw['issues']['current_open_p1_count']=1;raw['issues']['severity_counts']['P1']=1
            else:raw['gate']={'status':'OPEN'}
            view=state.project(raw)
            self.assertNotEqual('CONTINUE',view['level1']['next_action_code'])
            self.assertFalse(view['level1']['facts']['corrective_completion_is_closure'])
            rows.append({'case':case,'raw':raw,'view':view})
        save('matching-scope-guards',rows)

    def test_cross_scope_formal_success_does_not_expand_risk_boundary(self):
        raw=self.accepted();raw['scope']='RELEASE'
        raw['validation']={'payload':{'unified_outcome':{'outcome_code':'SUCCESS'}}}
        self.assertEqual('STOP_BLOCKED',state.next_action(raw))
        self.assertFalse(state.project(raw)['level1']['facts']['risk_continuation'])


class ExploratoryOwnerTests(unittest.TestCase):
    def setUp(self):
        self.fx=vf.ValidationIntegrationTests();self.fx.setUp();CALLS.clear()
        self.tmp=tempfile.TemporaryDirectory();self.output=Path(self.tmp.name)
        self.request,self.provider,self.declaration=configured(self.fx.root,self.fx.request())
    def tearDown(self):
        retain(self._testMethodName,self.fx.root,self.fx.runtime)
        dest=os.environ.get('AIPE_B2_EVIDENCE_DIR')
        if dest:
            import shutil
            shutil.copytree(self.output,Path(dest)/'exploration-outputs'/self._testMethodName,dirs_exist_ok=True)
        self.tmp.cleanup();self.fx.tearDown()
    def query(self, *, declaration=None, expected=1, actual=1, raise_error=False):
        from functools import partial
        provider=replace(self.provider,executor=partial(experimental_observer,expected=expected,raise_error=raise_error))
        return {'validation_request':self.request,'provider':provider,'declaration':declaration,
                'input_value':{'actual':actual},'output_root':self.output}
    def authorize(self,query, *, role='user'):
        offer=compat.exploration_offer(self.fx.v,**query)
        ident=self.fx.fx.fx.log.user(offer['human_confirmation'],role=role)
        return ident,offer
    def formal_state(self):
        import hashlib
        r=self.fx.root/'evidence'
        return {'candidate':deepcopy(self.fx.fx.s.candidate),'gate':deepcopy(self.fx.fx.s.open_gate),
                'formal_evidence':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in r.rglob('*') if p.is_file()}}

    def test_explicit_human_bound_exploration_and_no_self_override(self):
        q=self.query()
        from aipe_vnext_m2.production.execution_admission import admit,FinalAdmissionRejected
        def admission_facts():
            try: value=admit(self.fx.runtime,'EXPLORATORY_CONTAINMENT_READ')
            except FinalAdmissionRejected as exc:value=exc.result
            return {k:value.get(k) for k in ('permitted','boundary','reason_codes','current_candidate')}
        admission_before=admission_facts()
        before=self.formal_state()
        missing=compat.execute_compatible_validation(None,None,validation_request=self.request,provider=self.provider,declaration=None)
        self.assertFalse(missing['compatibility']['provider_callback_executed']);self.assertFalse(CALLS)
        with self.assertRaises(AuthorityRejected):compat.execute_exploratory(self.fx.v,**q,human_interaction_id='agent-created')
        agent,_=self.authorize(q,role='assistant')
        with self.assertRaises(AuthorityRejected):compat.execute_exploratory(self.fx.v,**q,human_interaction_id=agent)
        self.assertFalse(CALLS)
        ident,offer=self.authorize(q)
        result=compat.execute_exploratory(self.fx.v,**q,human_interaction_id=ident)
        self.assertEqual('RETURNED',result['observation_state'],result)
        self.assertEqual('UNKNOWN',result['compatibility_state'])
        self.assertEqual('PASS',result['output']['test_result'])
        self.assertEqual('NON_AUTHORITATIVE',result['authority_level'])
        self.assertFalse(result['formal_validation_eligible']);self.assertFalse(result['gate_advancement'])
        self.assertEqual(before,self.formal_state());self.assertEqual(1,len(CALLS))
        with self.assertRaisesRegex(AuthorityRejected,'ALREADY_USED'):compat.execute_exploratory(self.fx.v,**q,human_interaction_id=ident)
        for changed in ({**q,'input_value':{'actual':2}},self.query(expected=2)):
            with self.assertRaisesRegex(AuthorityRejected,'EXACT_HUMAN'):compat.execute_exploratory(self.fx.v,**changed,human_interaction_id=ident)
        with self.assertRaises(ValueError):compat.exploration_offer(self.fx.v,**{**q,'output_root':self.fx.root})
        self.assertEqual(1,len(CALLS));self.assertEqual(before,self.formal_state())
        self.assertEqual(admission_before,admission_facts())
        path=next(self.output.glob('*.json'))
        view=state.current_view(self.fx.v,scope='formal-validation',validation_ref=pin(path))
        self.assertIsNone(view['level1']['facts']['original_outcome'])
        self.assertEqual('STOP_BLOCKED',view['level1']['next_action_code'])
        save('exploratory-owner-containment',{'admission_before':admission_before,'admission_after':admission_facts(),'rejected_formal_view':view})
        save('formal-vs-exploratory-authority',{'result':result,'formal_before':before,'formal_after':self.formal_state(),'self_override_denied':True,'replay_denied':True})

    def test_exploratory_failure_and_later_formal_results(self):
        rows=[]
        # Ordinary unsupported declaration remains blocked for the formal callback.
        bad=deepcopy(self.declaration);bad['runner']['version']='UNSUPPORTED'
        blocked=compat.execute_compatible_validation(None,None,validation_request=self.request,provider=self.provider,declaration=bad)
        self.assertFalse(CALLS);rows.append({'case':'formal-incompatible-no-override','result':blocked})
        for error in (False,True):
            q=self.query(declaration=bad,actual=2,raise_error=error)
            if not error:q['provider']=replace(q['provider'],executor=experimental_observer)
            ident,_=self.authorize(q);before=self.formal_state()
            result=compat.execute_exploratory(self.fx.v,**q,human_interaction_id=ident)
            self.assertEqual('ERROR' if error else 'RETURNED',result['observation_state'])
            if not error:
                self.assertEqual('FAIL',result['output']['test_result'])
                self.assertEqual('INCOMPATIBLE',result['compatibility_state'])
            self.assertEqual(before,self.formal_state());rows.append({'case':'exploratory-error' if error else 'exploratory-observed-failure','result':result})
        for path in self.output.glob('*.json'):
            with self.assertRaises((ValueError,KeyError,TypeError,OSError)):read_record(pin(path))
        # Formal success after exploratory history still comes only from E2.
        canonical=CanonicalRequest.create('VALIDATE',subject(self.fx.v)['project_ref'],subject(self.fx.v)['candidate_ref'])
        passed=compat.execute_compatible_validation(canonical,self.fx.v,validation_request=self.request,provider=self.provider,declaration=self.declaration)
        self.assertEqual('SUCCESS',passed['owner_result']['unified_outcome']['outcome_code'],passed)
        rows.append({'case':'later-formal-success','result':passed})
        second=self.fx.root/'second-fixture';second.mkdir()
        req,provider,d=configured(second,self.fx.request(finding='second-claim'))
        provider=replace(provider,executor=formal_failure_runner)
        contract_path=Path(req.to_dict()['contract_ref']['ref']);contract=json.loads(contract_path.read_text())
        old=contract['compatibility']['support_ref'];support_path=Path(old['ref']);support=json.loads(support_path.read_text())
        support['relationships'][0]['runner']=compat.runner_identity(formal_failure_runner)
        # New synthetic support for this independently authored second claim only.
        support_path=self.fx.root/'second-support.json';support_path.write_text(json.dumps(support));new=pin(support_path)
        contract['compatibility']['support_ref']=new;contract['source_refs']=[new if v==old else v for v in contract['source_refs']]
        contract_path.write_text(json.dumps(contract));value=req.to_dict();value['contract_ref']=pin(contract_path)
        d['runner']=compat.runner_identity(formal_failure_runner)
        failed=compat.execute_compatible_validation(canonical,self.fx.v,validation_request=derived(value),provider=provider,declaration=d)
        self.assertEqual('NEEDS_CORRECTIVE',failed['owner_result']['unified_outcome']['outcome_code'],failed)
        rows.append({'case':'later-formal-failure','result':failed});save('formal-vs-exploratory-history',rows)


class CalibrationOwnerTests(unittest.TestCase):
    def test_real_p2_acceptance_admission_and_expiry(self):
        from tests.m2 import test_universal_final_admission as uf
        from aipe_vnext_m2.production import execution_admission as admission
        from aipe_vnext_m2.production.progression import active_gate
        fx=uf.UniversalAdmissionTests();fx.setUp();rows=[]
        try:
            a,f,proposal,ident=fx.accept_risk()
            query={'scope':'CONTINUE_DESIGN','validation_ref':f,
                   'risk_requests':[{'finding_ref':f,'boundary':'CONTINUE_DESIGN','decision_id':ident}]}
            original=state.collect(a,**query)
            self.assertTrue(original['risks'][0]['acceptance']['progression_permitted'])
            self.assertEqual('ASK_HUMAN',state.next_action(original))
            rows.append({'case':'accepted-risk-with-real-mandatory-gate','raw':original,'view':state.project(original)})
            with patch('aipe_vnext_m2.production.human_risk.unexpired',return_value=False):
                expired=state.collect(a,**query)
                self.assertFalse(expired['risks'][0]['acceptance']['risk_accepted'])
                self.assertNotEqual('CONTINUE',state.next_action(expired))
                rows.append({'case':'expired-real-owner','raw':expired,'view':state.project(expired)})
            from aipe_vnext_m2.production import human_risk
            wrong=human_risk.acceptance_view(a,ident,boundary='RELEASE',finding_ref=f).to_dict()
            self.assertFalse(wrong['progression_permitted']);rows.append({'case':'wrong-scope-real-owner','owner':wrong})
            # Observe actual admission returns during a real synthetic Human ACCEPT.
            # No policy/admission result is mocked and no Gate is manually changed.
            owner_admit=admission.admit
            def observe(runtime,*args,**kw):
                result=owner_admit(runtime,*args,**kw)
                if result.get('permitted') and any(x.get('accepted') for x in (result.get('facts') or {}).get('scopes',[])):
                    raw=deepcopy(original);raw['admission']=deepcopy(result);raw['gate']=deepcopy(active_gate(runtime))
                    view=state.project(raw)
                    self.assertTrue(state._accepted_p2(raw))
                    self.assertNotEqual('RUN_CORRECTIVE',view['level1']['next_action_code'])
                    self.assertFalse(view['level1']['facts']['corrective_completion_is_closure'])
                    rows.append({'case':'actual-accepted-admission-at-consumption','raw':raw,'view':view})
                    for requested in ('RELEASE','DEPLOY','GATE_ACCEPT','ALL'):
                        other=deepcopy(raw);other['scope']=requested
                        scoped=state.project(other)
                        self.assertNotEqual('CONTINUE',scoped['level1']['next_action_code'])
                        self.assertEqual(requested,scoped['level1']['facts']['blocked_scope']['display_scope'])
                        self.assertFalse(scoped['level1']['facts']['risk_continuation'])
                        rows.append({'case':'actual-owner-cross-scope-'+requested,'raw':other,'view':scoped})
                return result
            with patch.object(admission,'admit',side_effect=observe):
                submission=fx.submit('ADAPTER')
            fx.assert_submission(submission,True)
            self.assertTrue(any(x['case']=='actual-accepted-admission-at-consumption' and x['view']['level1']['next_action_code']=='CONTINUE' for x in rows))
            self.assertFalse(human_risk.acceptance_view(a,ident,boundary='CONTINUE_DESIGN',finding_ref=f).to_dict()['risk_accepted'])
            save('accepted-p2-real-owner',{'observations':rows,'submission':submission,
                 'capture_semantics':'owner facts projected at original admission boundary; not a current reusable capability'})
        finally:
            retain(self._testMethodName,fx.root,fx.runtime);fx.tearDown()

    def test_real_informational_history_and_relevant_drift(self):
        fx=vf.ValidationIntegrationTests();fx.setUp()
        try:
            old=state.collect(fx.v,scope='status')
            # An unrelated task output is not current issue/validation truth.
            (fx.root/'unrelated-display.txt').write_text('Human-facing explanatory note')
            fresh=state.refresh_view(old,fx.v,scope='status')
            self.assertEqual('CURRENT_AT_READ',fresh['level1']['facts']['freshness'])
            self.assertNotEqual('STOP_BLOCKED',fresh['level1']['next_action_code'])
            self.assertFalse(fresh['level1']['facts']['project_global_blocked'])
            # An untrusted/absent Human source is never downgraded to display-only.
            bad=state.current_view(fx.v,scope='status',human_source={'ref':str(fx.root/'missing.json'),'sha256':'0'*64})
            self.assertEqual('STOP_BLOCKED',bad['level1']['next_action_code'])
            self.assertTrue(any(x['kind']=='AUTHORITY' for x in bad['level1']['facts']['unknowns']))
            self.assertIsNotNone(bad['level1']['facts']['subject'])
            save('unknown-and-refresh-real-owner',{'fresh':fresh,'authority_unknown':bad})
        finally:
            retain(self._testMethodName,fx.root,fx.runtime);fx.tearDown()
