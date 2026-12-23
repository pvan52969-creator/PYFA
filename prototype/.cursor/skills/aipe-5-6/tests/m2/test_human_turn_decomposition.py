"""Lossless ingress contract; recorded semantics, never a live NLP qualification."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from tests.m2 import test_mixed_product_meaning as fixtures
from aipe_vnext_m2.production.progression import (
    decompose_working_turn, _review_intent, WorkingContext,
)

CASES = [
    ("prefix_exact", "进入原型审核并确认删除按钮只给学院管理员显示。", ["ROLE_PERMISSION"]),
    ("prefix_comma", "进入原型审核，并确认删除按钮只给学院管理员显示。", ["ROLE_PERMISSION"]),
    ("prefix_simultaneous", "进入原型审核，同时删除按钮只给学院管理员显示。", ["ROLE_PERMISSION"]),
    ("prefix_additional", "进入原型审核，另外删除按钮仅学院管理员可见。", ["ROLE_PERMISSION"]),
    ("prefix_contrast", "现在审核原型，不过删除功能只开放给学院管理员。", ["ROLE_PERMISSION"]),
    ("prefix_ready", "原型可以审核了，删除入口权限调整为学院管理员。", ["ROLE_PERMISSION"]),
    ("prefix_semicolon", "进入原型审核；删除按钮只给学院管理员显示。", ["ROLE_PERMISSION"]),
    ("suffix_exact", "删除按钮只给学院管理员显示，进入原型审核。", ["ROLE_PERMISSION"]),
    ("suffix_then", "删除按钮只给学院管理员显示，然后进入原型审核。", ["ROLE_PERMISSION"]),
    ("suffix_now", "删除入口限定学院管理员，现在进入原型审核。", ["ROLE_PERMISSION"]),
    ("suffix_ready", "权限改成学院管理员可见，原型可以审核了。", ["ROLE_PERMISSION"]),
    ("middle", "删除按钮进入原型审核前，只给学院管理员显示。", ["ROLE_PERMISSION"]),
    ("workflow", "进入原型审核，并把提交后的流程改成先学院审核再校级审核。", ["USER_WORKFLOW"]),
    ("state", "进入原型审核，并确认结束后的申请不能再次编辑。", ["STATE_LIFECYCLE", "BUSINESS_RULE"]),
    ("visibility", "进入原型审核，备注区域只给辅导员查看。", ["ROLE_PERMISSION"]),
    ("scope", "进入原型审核，同时把毕业两年内校友纳入服务范围。", ["PRODUCT_SCOPE"]),
    ("multiple", "进入原型审核，同时学院管理员只能看本学院数据，提交后再增加学院审核。", ["ROLE_PERMISSION", "USER_WORKFLOW"]),
    ("pure_revision", "删除按钮只给学院管理员显示。", ["ROLE_PERMISSION"]),
    ("presentation", "进入原型审核，并把删除按钮移到右上角。", ["PRESENTATION"]),
    ("pure_review", "进入原型审核。", []),
    ("pure_review_particle", "现在进入原型审核吧。", []),
    ("ambiguous", "进入原型审核，剩下的按刚才那个限制处理。", None),
    ("no_host", "进入原型审核并确认删除按钮只给学院管理员显示。", None),
    ("confirm", "现在确认原型，删除入口仅学院管理员可见。", ["ROLE_PERMISSION"]),
]


def emit(name, value):
    root = os.environ.get("AIPE_RETRY05_EVIDENCE")
    if root:
        Path(root).mkdir(parents=True, exist_ok=True)
        (Path(root)/(name+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n")


class DecompositionTests(unittest.TestCase):
    def test_matrix(self):
        for name, raw, dimensions in CASES:
            with self.subTest(name=name):
                parts = decompose_working_turn(raw)
                self.assertEqual(raw, parts['raw_text'])
                target, has_revision = _review_intent(raw, 'HG-Q4')
                self.assertEqual(None if name == 'pure_revision' else 'HG-Q4', target)
                self.assertEqual(not name.startswith('pure_review'), has_revision)
                if name == 'prefix_exact':
                    self.assertIn('并确认删除按钮只给学院管理员显示', parts['working_text'])

    def test_no_loss_property(self):
        # Arbitrary payloads and junctions, not a production business/connector list.
        cases = 0
        for payload in ('权限Δ=private', '订单状态不得回退', 'X_未识别语义_🧪', '并确认Z', '切 QUICK'):
            for junction in ('', '，', ';', '\n', '∧', '与此同时', '——'):
                for raw in (payload+junction+'进入原型审核', '进入原型审核'+junction+payload,
                            payload[:2]+'进入原型审核'+junction+payload[2:]):
                    parts = decompose_working_turn(raw)
                    covered = {i for start,end in parts['review_spans'] for i in range(start,end)}
                    remainder = ''.join(char for i,char in enumerate(raw) if i not in covered)
                    self.assertEqual(remainder, parts['working_text'])
                    self.assertEqual(raw, parts['raw_text'])
                    self.assertTrue(parts['has_working_content'] or parts['control_intent'])
                    cases += 1
        emit('no-loss-property', {'PASS': True, 'generated_cases': cases,
             'property': 'Every non-review-span character survives unchanged in working_text; raw is unchanged'})

    def test_negative_and_wrong_stage_compatibility(self):
        for raw in ('先不要进入 Q2审核','是否进入 Q2审核？','如果进入 Q2审核','我不想进入 Q2审核',
                    '有人建议进入 Q2审核','他刚才说进入 Q2审核','暂缓进入 Q2审核'):
            self.assertEqual((None, True), _review_intent(raw, 'HG-Q2'))
        for raw in ('进入 Q3审核','进入 D1审核','进入财务审核'):
            with self.assertRaises(ValueError): _review_intent(raw, 'HG-Q2')

    def test_stage_aliases_and_control_destination(self):
        for gate, label in (('HG-Q1','产品意图'),('HG-Q2','方向'),('HG-Q3','完整产品'),('HG-Q4','原型交互')):
            self.assertEqual((gate, False), _review_intent('现在进入'+label+'审核吧。',gate))
        parts=decompose_working_turn('进入方向审核，后面切 QUICK。')
        self.assertFalse(parts['has_working_content'])
        self.assertEqual('AGENT', parts['control_intent'])
        self.assertIn('后面切 QUICK', parts['working_text'])


class TurnIngressTests(unittest.TestCase):
    setUp = fixtures.MixedMeaningTests.setUp
    tearDown = fixtures.MixedMeaningTests.tearDown
    start = fixtures.MixedMeaningTests.start
    at_gate = fixtures.MixedMeaningTests.at_gate
    request = fixtures.MixedMeaningTests.request
    decide = fixtures.MixedMeaningTests.decide
    prototype_stage = fixtures.MixedMeaningTests.prototype_stage
    prototype = fixtures.MixedMeaningTests.prototype
    ready = fixtures.MixedMeaningTests.ready

    def ingress(self, name, raw, dimensions):
        if name == 'no_host':
            s,a=self.prototype_stage();self.prototype(s);host=None
        else:
            effects=[fixtures.effect(d, {'change':name}) for d in dimensions or []]
            s,a,host=self.ready(effects, ['Unresolved remainder'] if dimensions is None else None)
        runtime=a.runtime
        trace=[]
        committed=WorkingContext.record
        persisted=runtime._persist_formal_state
        assessed=runtime._assess_prototype_meaning
        saved=WorkingContext.save
        def commit(w,*args,**kw):
            value=committed(w,*args,**kw);trace.append('working_commit');return value
        def persist(*args,**kw):
            value=persisted(*args,**kw)
            if runtime._lifecycle.get('prototype_revisions'):trace.append('revision_persisted')
            if runtime._lifecycle.get('required_gate')=='HG-Q3':trace.append('q3_obligation_persisted')
            return value
        def assess(*args,**kw):
            self.assertIn('working_commit',trace);self.assertIn('revision_persisted',trace)
            value=assessed(*args,**kw);trace.append('semantic_assessment');return value
        def save(w,state,**kw):
            if state.get('review_request'):trace.append('review_request')
            return saved(w,state,**kw)
        candidate=deepcopy(s.candidate)
        with patch.object(WorkingContext,'record',commit),patch.object(runtime,'_persist_formal_state',persist),patch.object(runtime,'_assess_prototype_meaning',assess),patch.object(WorkingContext,'save',save):
            turn=self.log.user(raw);result=s.interact(self.fx.host())
        revisions=deepcopy(runtime._lifecycle.get('prototype_revisions',[]))
        assessments=deepcopy(runtime._lifecycle.get('meaning_assessments',[]))
        pure=name.startswith('pure_review')
        presentation=name=='presentation'
        state=s.working_context.load()
        record=next(r for r in state['records'] if r['id']==turn)
        self.assertEqual(raw,record['raw_human_input'])
        self.assertEqual(candidate,s.candidate)
        self.assertEqual(0,s.canonical_baseline_count)
        if pure:
            self.assertEqual([],revisions);self.assertEqual([],host.requests)
            self.assertEqual('HG-Q4',s.open_gate['gate_id'])
        else:
            self.assertEqual(raw,revisions[-1]['raw'])
            self.assertEqual('input',record['kind'])
            self.assertIn(raw,json.dumps(s.working_context.snapshot(),ensure_ascii=False))
            if host:
                self.assertTrue(host.requests)
                self.assertEqual(raw,host.requests[-1]['raw_revision_input'])
            if presentation:
                self.assertEqual('EXPRESSION_ONLY',assessments[-1]['assessment']['derived_materiality'])
                self.assertIsNone(runtime._lifecycle.get('required_gate'))
                self.assertEqual('HG-Q4',s.open_gate['gate_id'])
            else:
                self.assertEqual('HG-Q3',runtime._lifecycle['required_gate'])
                self.assertFalse(s.open_gate)
                if dimensions:
                    self.assertEqual('MATERIAL_PRODUCT_CHANGE',assessments[-1]['assessment']['derived_materiality'])
                    self.assertTrue(set(dimensions)<=set(assessments[-1]['assessment']['affected_product_dimensions']))
                if name!='pure_revision':self.assertEqual('Q4_REQUEST_BLOCKED',result['status'])
            if name!='pure_revision':
                self.assertEqual('HG-Q4',state['review_request']['gate_id'])
                self.assertLess(trace.index('working_commit'),trace.index('revision_persisted'))
                self.assertLess(trace.index('revision_persisted'),trace.index('review_request'))
                if host:self.assertLess(trace.index('semantic_assessment'),trace.index('review_request'))
                if not presentation:self.assertLess(trace.index('q3_obligation_persisted'),trace.index('review_request'))
            else:self.assertIsNone(state['review_request'])
        emit(name, {'PASS':True,'raw':raw,'decomposition':decompose_working_turn(raw),
            'trace':trace,'result':result,'open_gate':s.open_gate,'required_gate':runtime._lifecycle.get('required_gate'),
            'revisions':revisions,'assessments':assessments,'host_calls':len(host.requests) if host else 0,
            'working_record':record,'dimensions':dimensions,'canonical_count':s.canonical_baseline_count})


def turn_test(name, raw, dimensions):
    def test(self):self.ingress(name,raw,dimensions)
    return test

for name,raw,dimensions in CASES:
    setattr(TurnIngressTests,'test_'+name,turn_test(name,raw,dimensions))
