"""Recorded Host semantics over the real session ingress; no live NLP claim."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from tests.m2.test_lifecycle_driving_control import LifecycleDrivingControlTests as Fixture
from tests.m2.test_product_meaning_delta import StageSupportHost, MeaningDeltaContractTests
from aipe_vnext_m2.production.progression import WorkingContext


def effect(dimension, after, before=None, refs=None):
    return dict(dimension=dimension, target=dimension, before=before, after=after,
                baseline_refs=refs or {}, reason='Recorded full-turn normalization')


class Extraction:
    def __init__(self, effects, unresolved=None):
        self.effects, self.unresolved = effects, unresolved or []
        self.requests = []
    def assess_support(self, request):
        self.requests.append(deepcopy(request))
        return dict(request_hash=request['request_hash'], raw_revision_input=request['raw_revision_input'],
                    effects=deepcopy(self.effects), unresolved=self.unresolved)


class MixedMeaningTests(unittest.TestCase):
    setUp=Fixture.setUp
    tearDown=Fixture.tearDown
    start=Fixture.start
    at_gate=Fixture.at_gate
    request=Fixture.request
    decide=Fixture.decide
    prototype_stage=Fixture.prototype_stage
    prototype=Fixture.prototype

    def ready(self, effects=None, unresolved=None):
        extractor=Extraction(effects or [], unresolved)
        original=self.fx.host
        self.fx.host=lambda *a, **kw: StageSupportHost(original(*a, **kw), extractor)
        s,a=self.prototype_stage();self.prototype(s)
        return s,a,extractor

    def material_turn(self, raw, dimensions):
        s,a,h=self.ready([effect(d, {'new':True}) for d in dimensions])
        before=deepcopy(s.candidate)
        self.log.user(raw);result=s.interact(self.fx.host())
        self.assertFalse(s.open_gate)
        self.assertEqual('HG-Q3',s.progression['next_formal_review'])
        self.assertEqual(before,s.candidate)
        records=a.runtime._lifecycle['prototype_revisions']
        self.assertEqual(raw,records[-1]['raw'])
        value=a.runtime._lifecycle['meaning_assessments'][-1]['assessment']
        self.assertEqual('MATERIAL_PRODUCT_CHANGE',value['derived_materiality'])
        self.assertTrue(set(dimensions)<=set(value['affected_product_dimensions']))
        if '原型审核' in raw:
            self.assertEqual('HG-Q3_RECONFIRMATION_REQUIRED',result['reason'])
            self.assertEqual('HG-Q4',s.working_context.load()['review_request']['gate_id'])
        return s,a,h

    def test_A_permission_review(self):
        self.material_turn('删除按钮只给学院管理员显示，进入原型审核。',['ROLE_PERMISSION'])
    def test_B_field_permission_review(self):
        self.material_turn('这个字段学生能看，老师不能看，现在进入原型审核。',['ROLE_PERMISSION'])
    def test_C_workflow_review(self):
        self.material_turn('提交后先让学院审核，然后进入原型审核。',['USER_WORKFLOW'])
    def test_D_state_review(self):
        self.material_turn('已结束申请不能再次编辑，进入原型审核。',['STATE_LIFECYCLE','BUSINESS_RULE'])
    def test_E_visibility_review(self):
        self.material_turn('备注区只给辅导员显示，进入原型审核。',['ROLE_PERMISSION'])
    def test_M_revision_only(self):
        self.material_turn('删除按钮只给学院管理员显示。',['ROLE_PERMISSION'])
    def test_I_mixed_permission(self):
        s,a,h=self.ready([effect('PRESENTATION','red'),effect('ROLE_PERMISSION','college_admin_only')])
        self.log.user('删除按钮改成红色，并且只给学院管理员显示。');s.interact(self.fx.host())
        value=a.runtime._lifecycle['meaning_assessments'][-1]['assessment']
        self.assertEqual(2,len(value['normalized_semantic_effect']))
        self.assertEqual('MATERIAL_PRODUCT_CHANGE',value['derived_materiality'])
    def test_J_mixed_workflow(self):
        s,a,h=self.ready([effect('USER_WORKFLOW',['college']),effect('PRESENTATION','top_right')])
        self.log.user('提交按钮放右上角，点击后先进入学院审核。');s.interact(self.fx.host())
        self.assertEqual('HG-Q3',s.progression['next_formal_review'])
    def test_K_unresolved_presentation(self):
        s,a,h=self.ready([effect('PRESENTATION','hidden')],['Deletion capability uncertain'])
        self.log.user('把删除功能从页面去掉，进入原型审核。');s.interact(self.fx.host())
        self.assertFalse(s.open_gate)
        self.assertEqual('HG-Q3',s.progression['next_formal_review'])
    def test_L_review_only(self):
        s,a,h=self.ready()
        self.log.user('现在进入原型审核。');s.interact(self.fx.host())
        self.assertEqual('HG-Q4',s.open_gate['gate_id'])
        self.assertEqual([],h.requests)
    def test_no_host_exact_p1_fails_closed(self):
        s,a=self.prototype_stage();self.prototype(s)
        self.log.user('删除按钮只给学院管理员显示，进入原型审核。')
        result=s.interact(self.fx.host())
        self.assertEqual('Q4_REQUEST_BLOCKED',result['status'])
        self.assertFalse(s.open_gate)
    def test_control_after_revision(self):
        s,a,h=self.ready([effect('ROLE_PERMISSION','college_admin_only')])
        self.log.user('删除按钮只给学院管理员显示，后面切 QUICK。');s.interact()
        from tests.m2.confirmation_fixture import confirm
        confirm(self,s)
        self.assertEqual('HG-Q3',s.progression['next_formal_review'])
        self.assertTrue(h.requests)
        self.assertEqual('HG-Q3',s.working_context.load()['control_events'][-1]['current_stage'])
    def test_continue_is_not_accept(self):
        self.material_turn('删除按钮只给学院管理员显示，按这个继续。',['ROLE_PERMISSION'])
    def test_N_ordering(self):
        s,a,h=self.ready([effect('ROLE_PERMISSION','college_admin_only')]);r=a.runtime;events=[]
        record=WorkingContext.record;assess=r._assess_prototype_meaning;guard=r.require_no_unresolved_material_revision
        save=WorkingContext.save
        from aipe_vnext_m2.production import progression
        stage=progression.stage
        def eligibility(runtime):
            events.append("gate_eligibility");return stage(runtime)
        def committed(w,*args,**kwargs):
            out=record(w,*args,**kwargs);events.append('working_commit');return out
        def derived(*args):
            self.assertTrue(s.working_context.snapshot()['records']);out=assess(*args);events.append('materiality');return out
        def checked():
            try:return guard()
            finally:events.append('obligation_evaluation')
        def saved(w,state,**kw):
            if state.get('review_request'):events.append('review_request')
            return save(w,state,**kw)
        with patch.object(WorkingContext,'record',committed),patch.object(r,'_assess_prototype_meaning',derived),patch.object(r,'require_no_unresolved_material_revision',checked),patch.object(WorkingContext,'save',saved),patch.object(progression,'stage',eligibility):
            self.log.user('删除按钮只给学院管理员显示，进入原型审核。');s.interact(self.fx.host())
        self.assertLess(events.index('working_commit'),events.index('materiality'))
        self.assertLess(events.index('materiality'),events.index('review_request'))
        self.assertIn('obligation_evaluation',events[events.index('materiality')+1:events.index('review_request')])
        self.assertIn('gate_eligibility',events[events.index('review_request')+1:])
    def test_H_same_text_baseline_comparison(self):
        c=MeaningDeltaContractTests()
        for before in ('college_admin_only','college_and_school_admin'):
            value=c.evaluate('删除按钮只给学院管理员显示，进入原型审核。',Extraction([
                effect('PRESENTATION','button'),effect('ROLE_PERMISSION','college_admin_only',before,{'/permission':before})]),{'permission':before})
            self.assertEqual(None if before=='college_admin_only' else 'HG-Q3',value['required_gate'])
    def test_O_permission_q3_reaccept_recovery(self):
        s,a,h=self.material_turn('删除按钮只给学院管理员显示，进入原型审核。',['ROLE_PERMISSION'])
        old=deepcopy(a.runtime._lifecycle['q3_acceptance'])
        text='只有学院管理员拥有删除权限。'
        host=self.fx.host(text,'WORKING_ASSUMPTION',())
        host.base.rows[0]['record_id']='ASSUMPTION::DELETE_PERMISSION'
        self.request(s,a,'进入界面方案审核。',host=host)
        self.assertEqual('HG-Q3',s.open_gate['gate_id'])
        self.decide(s,a)
        self.assertNotEqual(old['decision']['decision_hash'],a.runtime.require_q3_acceptance()['decision']['decision_hash'])
        import json
        self.assertIn(text,json.dumps(a.runtime.require_q3_acceptance()['accepted_definition'],ensure_ascii=False))
        self.prototype(s);self.request(s,a,'进入原型审核。')
        self.assertEqual('HG-Q4',s.open_gate['gate_id'])
        self.assertEqual(0,s.canonical_baseline_count)

    def test_Q4_formal_permission_returns_q3(self):
        s,a,h=self.ready([effect('ROLE_PERMISSION','college_admin_only')])
        self.request(s,a,'进入原型审核。')
        result=self.decide(s,a,'删除按钮只给学院管理员显示。')
        self.assertEqual('REVISE',result['outcome'])
        self.assertEqual('HG-Q3',s.progression['next_formal_review'])

    def test_H_accepted_permission_same_turn_no_return(self):
        text='只有学院管理员拥有删除权限。'
        class BaselineExtraction:
            def assess_support(inner, request):
                refs={}
                def walk(value,path=''):
                    if value==text:refs[path]=value
                    elif isinstance(value,dict):
                        for k,v in value.items():walk(v,path+'/'+k.replace('~','~0').replace('/','~1'))
                    elif isinstance(value,list):
                        for i,v in enumerate(value):walk(v,path+'/'+str(i))
                walk(request['accepted_definition'])
                return Extraction([effect('PRESENTATION','button_visibility'),
                    effect('ROLE_PERMISSION','college_admin_only','college_admin_only',refs)]).assess_support(request)
        s,a=self.at_gate('HG-Q2');self.decide(s,a)
        self.request(s,a,host=StageSupportHost(self.fx.host(text,'WORKING_ASSUMPTION',()),BaselineExtraction()))
        self.decide(s,a);old=deepcopy(a.runtime.require_q3_acceptance())
        self.prototype(s)
        self.log.user('删除按钮只给学院管理员显示，进入原型审核。');s.interact(self.fx.host())
        self.assertEqual('HG-Q4',s.open_gate['gate_id'])
        self.assertEqual(old,a.runtime.require_q3_acceptance())
        self.assertIsNone(a.runtime._lifecycle['meaning_assessments'][-1]['assessment']['required_gate'])

    def test_aggregate_order_independent(self):
        c=MeaningDeltaContractTests();effects=[effect('PRESENTATION','red'),effect('ROLE_PERMISSION','college'),effect('USER_WORKFLOW','approval')]
        for rows in (effects,list(reversed(effects))):
            value=c.evaluate('UI with multiple protected effects',Extraction(rows))
            self.assertEqual('MATERIAL_PRODUCT_CHANGE',value['derived_materiality'])
            self.assertEqual({'ROLE_PERMISSION','USER_WORKFLOW'},set(value['affected_product_dimensions']))


def presentation_test(raw):
    def test(self):
        s,a,h=self.ready([effect('PRESENTATION',raw)])
        self.log.user(raw+'，进入原型审核。');s.interact(self.fx.host())
        self.assertEqual('HG-Q4',s.open_gate['gate_id'])
        self.assertEqual('EXPRESSION_ONLY',a.runtime._lifecycle['meaning_assessments'][-1]['assessment']['derived_materiality'])
    return test

for i,raw in enumerate(['删除按钮挪到右上角','按钮颜色改成红色','详情页改成左右分栏','列表改成卡片展示','错误提示改到页面顶部','Tab改成折叠面板','调整字段排列顺序','增加加载动画','按钮隐藏起来，不影响权限']):
    setattr(MixedMeaningTests,'test_presentation_%02d'%i,presentation_test(raw))
