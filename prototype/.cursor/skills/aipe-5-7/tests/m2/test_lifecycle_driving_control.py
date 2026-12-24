"""Six-gate controlled V1 qualification; all Human observations are synthetic.

Prototype runner output is substituted only in profile tests. Existing R6 suites
exercise artifact/browser inspection. No test is Real Human Validation.
"""
from tests.m2.confirmation_fixture import confirm, formal_handoff
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.m2 import test_progression_policy as fixture
from aipe_vnext_m2.gates.contracts import canonical_hash, validate_packet_integrity
from aipe_vnext_m2.production.progression import WorkingContext, apply_control, control_intent
from aipe_vnext_m2.prototype.runner import GoalDirectedPrototypeRunner
from aipe_vnext_m2.prototype.lifecycle import q4_packet
from aipe_vnext_m2.completion.canonicalization import CanonicalBaselineRepository


class LifecycleDrivingControlTests(unittest.TestCase):
    setUp = fixture.ProgressionPolicyTests.setUp
    tearDown = fixture.ProgressionPolicyTests.tearDown
    start = fixture.ProgressionPolicyTests.start
    request = fixture.ProgressionPolicyTests.request
    at_gate = fixture.ProgressionPolicyTests.at_gate
    decide = fixture.ProgressionPolicyTests.decide

    def prototype_stage(self):
        s,a=self.at_gate('HG-Q3')
        result=self.decide(s,a)
        self.assertEqual('PROTOTYPE_DESIGN_AUTHORIZED',result['status'])
        self.assertEqual(0,s.canonical_baseline_count)
        self.assertEqual('HG-Q4',s.progression['next_formal_review'])
        self.assertEqual('HUMAN',s.progression['progression_control'])
        return s,a

    def prototype(self,s, *, reject=False):
        root=s._workspace/('prototype-test-'+str(len(list(s._workspace.glob('prototype-test-*')))))
        artifact=root/'prototype';artifact.mkdir(parents=True)
        (artifact/'index.html').write_text('<button onclick="this.textContent=\'已完成\'">维护资料</button>')
        if reject:
            (artifact/'index.html').write_text('<button>新增未经产品定义的审批步骤</button>')
        runner=GoalDirectedPrototypeRunner(None,None,r6_tree_hash='1'*64,prototype_contract_hash='2'*64,reconciliation_contract_hash='3'*64)
        result={'run_root':str(root),'manifest':{'prototype_run_id':root.name,'fixture_declarations':[{'authority_class':'PROTOTYPE_FIXTURE_ONLY','description':'本地模拟'}]},
                'trace':{'entries':[{'semantic_refs':['INTENT::ACCEPTED']}]},'reconciliation':{'status':'PASS'},'browser_validation':{'status':'PASS','test_substitution':True}}
        def assess(request):
            self.assertIn('index.html',request['prototype_files'])
            unsupported = '新增未经产品定义的审批步骤' in request['prototype_files']['index.html']
            return {'request_hash':request['request_hash'],'status':'FAIL' if unsupported else 'PASS',
                    'material_deviations':['unsupported new approval step'] if unsupported else [],
                    'checks':{k:{'status':'PASS','evidence':'Synthetic profile fixture, R6 tested separately'} for k in request['required_checks']}}
        with patch.object(GoalDirectedPrototypeRunner,'run',return_value=result):
            return s.generate_prototype(runner,consistency_reviewer=assess)

    def test_L1_C1_LC2_invariants_and_dead_q3_sink(self):
        from aipe_vnext_m2.kernel.graph import FORMAL_GATES, STAGE_AND_GATE_LABELS
        from aipe_vnext_m2.product.contracts import CandidateMaturity
        from aipe_vnext_m2.product.provenance import BASIS_TYPES
        self.assertEqual(('HG-Q1','HG-Q2','HG-Q3','HG-Q4','HG-D1','HG-D2'),tuple(FORMAL_GATES))
        self.assertEqual(('研发实现与验证','交付验收'),STAGE_AND_GATE_LABELS['HG-D2'])
        self.assertEqual(4,len(CandidateMaturity));self.assertEqual(4,len(BASIS_TYPES))
        s,a=self.start()
        with self.assertRaisesRegex(ValueError,'Q3_FINAL_CANONICALIZATION_REMOVED'):
            a.runtime._canonical_repository._persist_formal_q3_acceptance({}, {}, {})
        packet=s.review_packet;packet['gate_id']='HG-UNKNOWN';packet['packet_hash']=canonical_hash({k:v for k,v in packet.items() if k!='packet_hash'})
        self.assertFalse(validate_packet_integrity(packet))
        with self.assertRaisesRegex(ValueError,'HUMAN_CONTROL_PROVENANCE'):
            apply_control(a.runtime,{'raw_human_input':'切 QUICK','interaction_id':'agent'},formal=False)

    def test_L2_L4_L5_L6_L10_C2_C3_LC3_LC5_P1_P2_P5(self):
        s,a=self.prototype_stage()
        with self.assertRaisesRegex(ValueError,'INTERACTIVE_PROTOTYPE'):q4_packet(a.runtime)
        with self.assertRaisesRegex(ValueError,'CANONICAL_Q4_HUMAN_EVIDENCE'):
            a.runtime._canonical_repository._persist_formal_q4_acceptance(s.candidate,{}, {'q4_accepted':True},runtime=a.runtime,q3_fact={},prototype={})
        self.prototype(s)
        self.assertFalse(s.continue_product(self.fx.host()).get('open_gate'))
        with self.assertRaisesRegex(ValueError,'REQUIRES_REVIEW_REQUEST'):a.runtime.open(q4_packet(a.runtime))
        self.request(s,a,'进入原型交互审核')
        self.assertEqual('HG-Q4',s.open_gate['gate_id'])
        before=s.candidate;result=self.decide(s,a)
        baseline=result['baseline']
        self.assertEqual(before,s.candidate)
        self.assertEqual('FORMAL_HG_Q4_ACCEPTANCE',baseline['canonicalization_provenance'])
        self.assertNotEqual(baseline['hg_q3_gate_decision_hash'],baseline['hg_q4_gate_decision_hash'])
        self.assertEqual(1,s.canonical_baseline_count)
        self.assertEqual('研发方案规划',s.progression['current_stage'])
        self.assertFalse(result['hg_d1_executed']);self.assertFalse(result['build_authorized'])
        self.assertEqual(baseline,s.engineering_handoff(consumer_policy='Q4_ENABLED'))
        legacy=deepcopy(baseline)
        for key in ('lifecycle_policy','accepted_prototype','hg_q4_gate_decision_id','hg_q4_gate_decision_hash','hg_q4_review_packet_id','hg_q4_review_packet_hash'):
            legacy.pop(key)
        legacy['canonicalization_provenance']='FORMAL_HG_Q3_ACCEPTANCE'
        legacy.pop('baseline_hash');legacy['baseline_hash']=canonical_hash(legacy)
        repo=CanonicalBaselineRepository(s._workspace/'historical-fixture')
        repo._write_atomic(repo.baselines/(legacy['canonical_baseline_id']+'.json'),legacy)
        self.assertEqual(legacy,repo.read(legacy['canonical_baseline_id']))
        with self.assertRaisesRegex(ValueError,'ENGINEERING_REQUIRES_Q4'):
            repo.require_engineering_baseline(legacy['canonical_baseline_id'],consumer_policy='Q4_ENABLED')
        import jsonschema
        old_schema=deepcopy(repo._schema());old_schema.pop('allOf')
        for key in set(baseline)-set(legacy):old_schema['properties'].pop(key)
        self.assertTrue(list(jsonschema.Draft202012Validator(old_schema).iter_errors(baseline)))

        with self.assertRaisesRegex(ValueError,'LEGACY_CONSUMER'):s.engineering_handoff(consumer_policy='Q3_FINAL')
        with self.assertRaisesRegex(ValueError,'STALE|REPLAY|RECOVERY|NO_ACTIVE'):s.submit_codex_decision(context_id=result['human_decision_evidence']['human_decision']['decision_context']['context_id'])
        self.assertEqual(1,s.canonical_baseline_count)

    def test_L7_L8_Q4_revision_routing(self):
        s,a=self.prototype_stage();self.prototype(s);self.request(s,a,'进入原型审核')
        self.assertEqual('REVISE',self.decide(s,a,'把按钮间距改为更宽。')['outcome'])
        self.assertEqual('HG-Q4',s.progression['next_formal_review'])
        self.prototype(s);self.request(s,a,'进入原型审核')
        stale_packet = deepcopy(s.review_packet)
        self.decide(s,a,'把审批规则改为两级审批。')
        self.assertEqual('HG-Q3',s.progression['next_formal_review'])
        with self.assertRaisesRegex(ValueError,'Q3_ACCEPTED_DEFINITION'):self.prototype(s)
        self.assertEqual(0,s.canonical_baseline_count)
        self.request(s,a);self.decide(s,a)
        with self.assertRaises(ValueError):a.runtime.open(stale_packet)
        with self.assertRaisesRegex(ValueError,'INTERACTIVE_PROTOTYPE'):q4_packet(a.runtime)

    def test_C4_stale_prototype_cannot_consume_q4_decision(self):
        s,a=self.prototype_stage();self.prototype(s);self.request(s,a,'进入原型审核')
        path=Path(a.runtime._lifecycle['prototype']['preview_ref']);path.write_text('changed artifact')
        with self.assertRaisesRegex(ValueError,'PROTOTYPE_CONTENT_STALE'):self.decide(s,a)
        self.assertEqual(0,s.canonical_baseline_count)

    def test_Q4_reject_retained_and_control_cannot_resume(self):
        s,a=self.prototype_stage();self.prototype(s);self.request(s,a,'进入原型审核')
        result=self.decide(s,a,'REJECT')
        self.assertEqual('REJECT',result['outcome']);self.assertEqual(0,s.canonical_baseline_count)
        self.assertFalse(s.open_gate)
        s.classify_prototype_revision(impact='PROTOTYPE_EXPRESSION',reason='重新进行视觉设计，Product definition 没有变化')
        with self.assertRaisesRegex(ValueError,'REJECTION_REQUIRES_NEW_REVIEW'):self.prototype(s)
        self.log.user('重新设计原型的布局。');s.interact()
        self.prototype(s)
        self.assertEqual('HG-Q4',s.progression['next_formal_review'])
        self.assertFalse(s.open_gate)

    def test_L9_P3_P4_unsupported_meaning_and_q4_control(self):
        s,a=self.prototype_stage()
        with self.assertRaisesRegex(ValueError,'UNAUTHORIZED_PRODUCT_MEANING'):self.prototype(s,reject=True)
        self.assertIsNone(a.runtime._lifecycle['prototype'])
        self.log.user('切 QUICK');s.interact()
        with self.assertRaisesRegex(ValueError,'Q4_DYNAMIC_CONTROL_DISABLED'):confirm(self,s)
        self.assertEqual('HUMAN',s.progression['progression_control'])
        self.assertFalse(s.open_gate)

    def test_D1_D2_D3_D4_D5_D7_F5_S1_S2(self):
        s,a=self.start();before=s.candidate
        forged=s.working_context.load();forged['progression_control']='AGENT'
        with self.assertRaisesRegex(ValueError,'NO_AGENT_SELF_TAKEOVER'):s.working_context.save(forged)
        self.log.user('切 QUICK');s.interact();confirm(self,s)
        self.assertEqual(before,s.candidate)
        self.assertTrue(s.working_context.load()['handoff_self_review_required'])
        self.assertEqual([],s.working_context.snapshot()['records'])
        s.continue_product(self.fx.host());self.assertEqual('HG-Q1',s.open_gate['gate_id'])
        self.assertEqual('PASS',s.working_context.load()['handoff_self_review']['status'])
        self.decide(s,a)
        self.log.user('先停自动推进，学院管理员权限只管理本学院，这里我来继续。');s.interact()
        self.assertEqual('HUMAN',s.progression['progression_control'])
        self.assertEqual('INTENT_ACCEPTED',s.candidate['maturity'])
        self.assertIn('本学院',json.dumps(s.working_context.snapshot(),ensure_ascii=False))
        identity=self.log.user('学院管理员只管理本学院，后面你自己推进，切 QUICK。')
        host=self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']})
        s.interact(host)
        confirm(self,s)
        s.continue_product(host)
        self.assertIn(identity,[r['id'] for r in host.requests[-1]['goal']['working_context']['records']])
        self.assertEqual('HG-Q2',s.open_gate['gate_id'])
        self.decide(s,a)
        self.log.user('切 NORMAL');s.interact();self.assertEqual('HUMAN',s.progression['progression_control'])
        old=s.candidate;self.log.user('切 QUICK');s.interact();confirm(self,s);self.assertEqual(old,s.candidate)
        self.assertEqual(5,len(s.working_context.load()['control_events']))

    def test_F1_F2_F3_F4_open_control_never_resolves_gate(self):
        s,a=self.at_gate('HG-Q1');before=s.candidate;packet=s.review_packet;ctx=a.port.active_context()
        self.assertEqual('PENDING_CONFIRMATION',self.decide(s,a,'后面切 QUICK。')['status'])
        self.decide(s,a,'确认')
        self.assertEqual(packet,s.review_packet);self.assertEqual(ctx,a.port.active_context());self.assertEqual(before,s.candidate)
        result=self.decide(s,a,'接受当前方案。')
        self.assertEqual('ACCEPT',result['human_decision_evidence']['outcome'])
        self.assertEqual('AGENT',s.progression['progression_control'])
        s.continue_product(self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']}))
        self.decide(s,a,'把管理员权限改为只管理本学院，后面切 NORMAL。')
        self.assertEqual('HUMAN',s.progression['progression_control']);self.assertFalse(s.open_gate)

    def test_S3_combined_work_review_control_uses_current_snapshot(self):
        s,a=self.start()
        identity=self.log.user('学院管理员只管理本学院，切 QUICK，然后进入业务需求审核。')
        host=self.fx.host();s.interact(host)
        confirm(self,s)
        s.interact(host)
        self.assertIn(identity,[r['id'] for r in host.requests[-1]['goal']['working_context']['records']])
        self.assertEqual('HG-Q1',s.open_gate['gate_id']);self.assertEqual(0,s.canonical_baseline_count)

    def test_review_request_defers_future_control_until_resolution(self):
        s,a=self.start()
        self.log.user('进入审核，审核后后面你继续推进。')
        s.interact(self.fx.host())
        confirm(self,s)
        self.log.user('进入审核')
        s.interact(self.fx.host())
        self.assertEqual('HG-Q1',s.open_gate['gate_id'])
        self.assertEqual('HUMAN',s.progression['progression_control'])
        self.assertEqual('AGENT',s.working_context.load()['post_review_control'])
        self.assertEqual([],s.working_context.snapshot()['records'])
        self.decide(s,a,'当前方案接受，下一阶段我来主导。')
        self.assertEqual('HUMAN',s.progression['progression_control'])
        self.assertFalse(s.open_gate)

    def test_S4_D8_takeover_during_host_stops_auto_open(self):
        s,a=self.at_gate('HG-Q1','QUICK');self.decide(s,a)
        base=self.fx.host()
        class Host:
            def __call__(inner,request):
                self.log.user('切 NORMAL');return base(request)
            def assess_support(inner,request):return base.assess_support(request)
        with self.assertRaisesRegex(ValueError,'REQUIRES_REVIEW_REQUEST|STATE_CHANGED|STALE_OR_WITHDRAWN'):s.continue_product(Host())
        self.assertFalse(s.open_gate);self.assertEqual('HUMAN',s.progression['progression_control'])

    def test_incomplete_definition_and_legacy_baseline_fail_closed(self):
        from aipe_vnext_m2.production.stage_readiness import assess_stage
        s,a=self.start(); self.request(s,a); self.decide(s,a)
        base=self.fx.host()
        class Incomplete:
            def __call__(inner,request): return base(request)
            def assess_support(inner,request):
                if request.get('review_kind') == 'STAGE_COMPLETENESS':
                    return {'request_hash':request['request_hash'],'dimensions':{},'material_conflicts':[]}
                return base.assess_support(request)
        with self.assertRaisesRegex(ValueError,'COMPLETENESS_REVIEW_INVALID'):s.continue_product(Incomplete())
        self.assertFalse(s.open_gate)
        with self.assertRaisesRegex(ValueError,'LEGACY_CONSUMER'):
            s._formal_runtime._canonical_repository.require_engineering_baseline('OLD',consumer_policy='Q3_FINAL')

    def test_upstream_reconfirmation_retains_full_maturity(self):
        s,a=self.prototype_stage();candidate_id=s.candidate['candidate_id']
        s.revise_product_definition(earliest_gate='HG-Q1')
        for gate in ('HG-Q1','HG-Q2','HG-Q3'):
            self.request(s,a)
            self.assertEqual(gate,s.open_gate['gate_id'])
            self.decide(s,a)
            self.assertEqual('FULL_PRODUCT_CANDIDATE',s.candidate['maturity'])
            self.assertEqual(candidate_id,s.candidate['candidate_id'])
        self.assertEqual('HG-Q4',s.progression['next_formal_review'])
        self.assertEqual(0,s.canonical_baseline_count)

    def test_control_language_negative_and_takeover_failed_work_commit(self):
        for raw in ('如果切 QUICK','建议切 QUICK','他说切 QUICK','不要切 QUICK','切 QUICK吗？','原型后面你自己弄。'):
            self.assertIsNone(control_intent(raw)[0])
        for raw in ('这里我来','这里先由我主导','这轮评审后我来主导','下一阶段我来主导'):
            self.assertEqual('HUMAN',control_intent(raw)[0])
        for raw in ('后面你自己继续','剩下你来完成，关键节点找我','关键节点再找我','审核后后面你继续推进'):
            self.assertEqual('AGENT',control_intent(raw)[0])
        s,a=self.start();self.log.user('切 QUICK');s.interact();confirm(self,s)
        self.log.user('暂停自动推进，权限改为本学院。')
        original=WorkingContext.save
        def failed_input(w,state,**kwargs):
            if any('权限改为' in r.get('raw_human_input','') for r in state['records']):raise OSError('WORKING_COMMIT_FAILED')
            original(w,state,**kwargs)
        with patch.object(WorkingContext,'save',failed_input):
            with self.assertRaisesRegex(OSError,'WORKING_COMMIT_FAILED'):s.interact()
        self.assertEqual('HUMAN',s.progression['progression_control'])
        self.assertFalse(s.open_gate)
