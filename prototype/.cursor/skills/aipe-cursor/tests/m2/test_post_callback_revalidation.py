"""Reachable callback boundaries; complete fixture snapshots, synthetic Human seam."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.m2.test_formal_recovery_guard import FormalRecoveryGuardTests as Fixture
from aipe_vnext_m2.gates.recovery_guard import require_no_unresolved_formal_recovery
from aipe_vnext_m2.gates.transaction_completeness import validated_formal_boundaries, discover_formal_transactions


class PostCallbackRevalidationTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    start = Fixture.start
    request = Fixture.request
    decide = Fixture.decide
    at_gate = Fixture.at_gate
    prototype = Fixture.prototype
    prototype_stage = Fixture.prototype_stage
    snapshot = Fixture.snapshot

    def temporal(self, gate='HG-Q1', boundary='synthesis', change='missing', recover=False):
        s,a = self.at_gate(gate, mode='QUICK')
        first = self.decide(s,a,'ACCEPT')
        before = s.candidate
        if gate == 'HG-Q1':
            self.assertEqual(3,before['candidate_version'])
            self.assertEqual('INTENT_ACCEPTED',before['maturity'])
        path = Path(first['human_decision_receipt'])
        raw = path.read_bytes()
        captured = {}
        base = self.fx.host()
        case = self
        def change_state():
            require_no_unresolved_formal_recovery(a.runtime)
            captured['before_change'] = case.snapshot()
            if change == 'missing':
                path.unlink()
                with case.assertRaisesRegex(ValueError,'FORMAL_TRANSACTION_RECOVERY_REQUIRED'):
                    validated_formal_boundaries(a.runtime)
            elif change == 'incomplete':
                path.unlink()
                transactions = discover_formal_transactions(a.runtime)
                case.assertTrue(any(t['status'] == 'COMMITTED' and not t['receipt_present']
                                    for t in transactions))
            elif change == 'pending':
                receipt = json.loads(raw)
                receipt['status'] = 'EVIDENCE_ISSUED'
                path.write_text(json.dumps(receipt))
            with case.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):
                require_no_unresolved_formal_recovery(a.runtime)
            captured['manifest'] = case.snapshot()
            captured['candidate'] = s.candidate
            captured['lifecycle'] = deepcopy(a.runtime._lifecycle)
            captured['gate'] = deepcopy(s.open_gate)
            captured['authorization'] = s.completion_authorization
        class Host:
            def __call__(self,request):
                result = base(request)
                if boundary == 'synthesis':change_state()
                return result
            def assess_support(self,request):
                result = base.assess_support(request)
                if boundary == 'support' and request.get('review_kind') != 'STAGE_COMPLETENESS':change_state()
                return result
        with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):
            s.continue_product(Host())
        self.assertTrue(captured)
        self.assertEqual(captured['manifest'],self.snapshot())
        self.assertEqual(captured['candidate'],s.candidate)
        self.assertEqual(captured['lifecycle'],a.runtime._lifecycle)
        self.assertEqual(captured['gate'],s.open_gate)
        self.assertEqual(captured['authorization'],s.completion_authorization)
        self.last_temporal = {'at_callback':captured,'after_call':self.snapshot(),'changes_after_callback':[]}
        if recover:
            r = a.runtime
            restarted = type(r)(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
            with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):
                restarted.human_decision_port.require_no_pending_submission()
            self.assertEqual(captured['manifest'],self.snapshot())
            path.write_bytes(raw)
            require_no_unresolved_formal_recovery(restarted)
            fresh = self.fx.host()
            s.continue_product(fresh)
            self.assertTrue(fresh.requests)
            self.assertEqual(before['candidate_version']+1,s.candidate['candidate_version'])
            self.assertEqual(len(base.requests),1)

    def test_exact_p1_11_no_forward_commit(self):
        self.temporal()

    def test_support_callback_before_evidence_persistence(self):
        self.temporal(boundary='support')

    def test_completion_synthesis_callback(self):
        self.temporal(gate='HG-Q2')

    def test_completion_support_callback(self):
        self.temporal(gate='HG-Q2',boundary='support')

    def test_committed_incomplete_during_callback(self):
        self.temporal(change='incomplete')

    def test_pending_recovery_during_callback(self):
        self.temporal(change='pending')

    def test_restart_recovery_then_fresh_retry(self):
        self.temporal(recover=True)

    def test_normal_readonly_and_restored_callback_commit(self):
        for change in ('none','readonly','restored'):
            with self.subTest(change=change):
                if change != 'none':self.tearDown();self.setUp()
                s,a = self.at_gate('HG-Q1',mode='QUICK')
                first = self.decide(s,a,'ACCEPT')
                before = s.candidate
                path = Path(first['human_decision_receipt']);raw = path.read_bytes()
                base = self.fx.host()
                class Host:
                    def __call__(inner,request):
                        result = base(request)
                        if change == 'readonly':validated_formal_boundaries(a.runtime)
                        if change == 'restored':
                            path.unlink();path.write_bytes(raw)
                        require_no_unresolved_formal_recovery(a.runtime)
                        return result
                    def assess_support(inner,request):return base.assess_support(request)
                s.continue_product(Host())
                self.assertEqual(before['candidate_version']+1,s.candidate['candidate_version'])
                self.assertEqual('HG-Q2',s.open_gate['gate_id'])

    def test_stage_readiness_callback_no_forward_state(self):
        s,a = self.at_gate('HG-Q1',mode='QUICK');first = self.decide(s,a)
        path = Path(first['human_decision_receipt']);base = self.fx.host();captured = {};case = self
        class Host:
            def __call__(inner,request):return base(request)
            def assess_support(inner,request):
                result = base.assess_support(request)
                if request.get('review_kind') == 'STAGE_COMPLETENESS':
                    path.unlink();captured['manifest']=case.snapshot();captured['candidate']=s.candidate
                    captured['lifecycle']=deepcopy(a.runtime._lifecycle)
                return result
        with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):s.continue_product(Host())
        self.assertTrue(captured)
        self.assertEqual(captured['manifest'],self.snapshot())
        self.assertEqual(captured['candidate'],s.candidate)
        self.assertEqual(captured['lifecycle'],a.runtime._lifecycle)
        self.assertFalse(s.open_gate)

    def prototype_temporal(self, boundary):
        from aipe_vnext_m2.prototype.runner import GoalDirectedPrototypeRunner
        s,a = self.at_gate('HG-Q3');first = self.decide(s,a,'ACCEPT')
        path = Path(first['human_decision_receipt'])
        root = s._workspace/'temporal-prototype';artifact=root/'prototype';artifact.mkdir(parents=True)
        (artifact/'index.html').write_text('<button>维护资料</button>')
        runner=GoalDirectedPrototypeRunner(None,None,r6_tree_hash='1'*64,prototype_contract_hash='2'*64,reconciliation_contract_hash='3'*64)
        output={'run_root':str(root),'manifest':{'prototype_run_id':root.name,'fixture_declarations':[]},
            'trace':{'entries':[{'semantic_refs':['INTENT::ACCEPTED']}]},'reconciliation':{'status':'PASS'},
            'browser_validation':{'status':'PASS','test_substitution':True}}
        captured={}
        def lose():
            path.unlink();captured['manifest']=self.snapshot();captured['lifecycle']=deepcopy(a.runtime._lifecycle)
        def run(**kwargs):
            if boundary=='runner':lose()
            return output
        def review(request):
            if boundary=='reviewer':lose()
            return {'request_hash':request['request_hash'],'status':'PASS','material_deviations':[],
                'checks':{k:{'status':'PASS','evidence':'Synthetic consistency fixture'} for k in request['required_checks']}}
        with patch.object(GoalDirectedPrototypeRunner,'run',side_effect=run):
            with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):s.generate_prototype(runner,consistency_reviewer=review)
        self.assertTrue(captured)
        self.assertEqual(captured['manifest'],self.snapshot())
        self.assertEqual(captured['lifecycle'],a.runtime._lifecycle)
        self.assertIsNone(a.runtime._lifecycle['prototype'])

    def test_prototype_runner_recovery(self):self.prototype_temporal('runner')
    def test_prototype_reviewer_recovery(self):self.prototype_temporal('reviewer')

    def test_meaning_callback_recovery_does_not_resolve_obligation(self):
        s,a = self.at_gate('HG-Q3');first=self.decide(s,a,'ACCEPT')
        self.prototype(s);self.request(s,a,'进入原型审核')
        path=Path(first['human_decision_receipt']);base=self.fx.host();captured={};case=self
        class Host:
            def assess_support(inner,request):
                result=base.assess_support(request)
                path.unlink();captured['manifest']=case.snapshot();captured['lifecycle']=deepcopy(a.runtime._lifecycle)
                return result
        a.runtime._prototype_meaning_host=Host()
        with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):self.decide(s,a,'REVISE: 调整按钮间距')
        self.assertTrue(captured)
        self.assertEqual(captured['lifecycle'],a.runtime._lifecycle)
        self.assertEqual(captured['manifest'],self.snapshot())

    def test_guardrail_work_to_commit_boundary(self):
        from aipe_vnext_m2.governance import GuardrailEvaluator
        s,a = self.at_gate('HG-Q1',mode='QUICK');first=self.decide(s,a)
        path=Path(first['human_decision_receipt']);captured={}
        original=GuardrailEvaluator.evaluate
        def evaluate(inner,*args,**kwargs):
            result=original(inner,*args,**kwargs)
            path.unlink();captured['manifest']=self.snapshot();captured['candidate']=s.candidate
            return result
        with patch.object(GuardrailEvaluator,'evaluate',evaluate):
            with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):s.continue_product(self.fx.host())
        self.assertTrue(captured)
        self.assertEqual(captured['manifest'],self.snapshot())
        self.assertEqual(captured['candidate'],s.candidate)

    def test_material_working_input_during_callback_preserves_review_boundary(self):
        s,a=self.at_gate('HG-Q1',mode='QUICK');self.decide(s,a)
        base=self.fx.host()
        class Host:
            def __call__(inner,request):
                result=base(request)
                self.log.user('学生资料增加联系方式。')
                return result
            def assess_support(inner,request):return base.assess_support(request)
        with self.assertRaisesRegex(ValueError,'STALE_OR_WITHDRAWN|STATE_CHANGED|REQUIRES_REVIEW_REQUEST'):
            s.continue_product(Host())
        self.assertFalse(s.open_gate)
        self.assertIn('联系方式',json.dumps(s.working_context.snapshot(),ensure_ascii=False))

    def test_candidate_changed_during_callback_uses_existing_commit_precondition(self):
        s,a=self.at_gate('HG-Q1',mode='QUICK');self.decide(s,a)
        base=self.fx.host('学生维护资料，管理员导入学生名单。',sources=('line[1]','line[2]'));captured={}
        class Host:
            def __call__(inner,request):
                result=base(request)
                s.continue_product(self.fx.host())
                captured['candidate']=s.candidate
                return result
            def assess_support(inner,request):return base.assess_support(request)
        with self.assertRaisesRegex(RuntimeError,'DUPLICATE_DELTA_CONFLICT|BASE_VERSION_CONFLICT'):
            s.continue_product(Host())
        self.assertTrue(captured)
        self.assertEqual(captured['candidate'],s.candidate)
