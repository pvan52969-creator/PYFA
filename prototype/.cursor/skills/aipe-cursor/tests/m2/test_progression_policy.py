"""Synthetic progression qualification: public Session/Adapter and durable sinks."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from aipe_vnext_m2.production.quick import start_normal_product
from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
from aipe_vnext_m2.production.progression import WorkingContext, review_target
from aipe_vnext_m2.gates.consumer import GateReviewConsumer
from aipe_vnext_m2.gates.evidence import create_production_gate_evidence_context
from tests.m2 import test_human_decision_authority as human_fixture


class ProgressionPolicyTests(unittest.TestCase):
    setUp = human_fixture.HumanDecisionAuthorityTests.setUp
    tearDown = human_fixture.HumanDecisionAuthorityTests.tearDown
    decide = human_fixture.HumanDecisionAuthorityTests.decide

    def start(self, mode='NORMAL'):
        if mode == 'QUICK':
            return human_fixture.HumanDecisionAuthorityTests.start(self)[:2]
        s = start_normal_product(goal=self.fx.fx.goal, workspace_root=self.fx.fx.root/'NORMAL',
                                 synthesis_host=self.fx.host(), run_id='NORMAL')
        a = CodexHumanDecisionAdapter._for_test(s._formal_runtime, self.log.path, self.log.thread)
        a.activate_working()
        return s, a

    def request(self, s, a, text=None, host=None):
        self.log.user(text or '进入 ' + s.progression['next_formal_review'] + '审核。')
        return s.interact(host or self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']}))

    def at_gate(self, gate, mode='NORMAL'):
        s,a=self.start(mode)
        if mode=='NORMAL': self.request(s,a)
        for target in ('HG-Q2','HG-Q3'):
            if s.open_gate['gate_id']==gate: break
            self.decide(s,a,'接受，继续。')
            host=self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']})
            if mode=='NORMAL': self.request(s,a,host=host)
            else: s.continue_product(host)
        self.assertEqual(gate,s.open_gate['gate_id'])
        return s,a

    def test_normal_working_never_calls_formal_classifier_or_issues_authority(self):
        s,a=self.start(); before=s.candidate
        with patch('aipe_vnext_m2.production.codex_decision.normalize_decision', side_effect=AssertionError('CLASSIFIER_OUTSIDE_REVIEW')) as ac, patch('aipe_vnext_m2.gates.human_decision.normalize_decision', side_effect=AssertionError('CLASSIFIER_OUTSIDE_REVIEW')) as pc:
            for raw in ('把学院管理员改成只能管理本学院数据。','这个设计我不太喜欢，我们继续看看。','这个角色设计可以。','这个建议先不要执行，我们继续讨论。','先不要调整，我们继续讨论。','ACCEPT','REVISE','REJECT','差不多了','那你先总结一下。'):
                self.log.user(raw); self.assertEqual('WORKING_CONTEXT_UPDATED',s.interact()['status'])
                self.assertFalse(s.open_gate)
            self.assertEqual(0,ac.call_count+pc.call_count)
        self.assertEqual(before,s.candidate)
        self.assertFalse(list((a.port.root/'receipts').glob('*.json')))
        self.assertFalse(list((a.port.root/'context-receipts').glob('*.json')))
        self.assertEqual(10,len(s.working_context.load()['records']))
        self.assertIsNone(s.completion_authorization)

    def test_working_reload_supersession_enters_complete_synthesis_and_projection(self):
        s,a=self.start()
        old=self.log.user('学院管理员可以跨学院查看数据。');s.interact()
        s.working_context.annotate(old,kind='direction',scope='管理员数据范围')
        new=self.log.user('改成只能查看本学院。');s.interact()
        s.working_context.annotate(new,kind='direction',scope='管理员数据范围',supersedes=(old,))
        for kind in ('agent_inference','working_assumption','open_issue','recommendation'):
            s.working_context.note(kind,'待审 '+kind)
        self.assertEqual(new,WorkingContext(a.runtime).load()['records'][0]['superseded_by'])
        host=self.fx.host('暂定学院管理员只查看本学院。','WORKING_ASSUMPTION',())
        self.request(s,a,host=host)
        records=host.requests[-1]['goal']['working_context']['records']
        self.assertNotIn(old,[r['id'] for r in records])
        self.assertIn(new,[r['id'] for r in records])
        self.assertIn('只查看本学院',s.review_packet['human_review']['product_narrative'])
        self.assertFalse([d for d in s.candidate['decisions'] if d['ref_type']=='ACCEPTED_DECISION'])
        self.assertTrue(s.candidate['assumptions'])
        self.assertEqual('WORKING_ASSUMPTION',s.review_packet['trace_anchors']['material_product_projection']['claims'][0]['basis_type'])
        self.assertEqual('FORMING',s.candidate['maturity'])

    def test_normal_agent_work_and_recommendation_never_opens_gate(self):
        s,a=self.start()
        s.working_context.note('recommendation','已达到 Q1 readiness')
        for _ in range(2):
            result=s.continue_product(self.fx.host())
            self.assertEqual('WORKING_CONTEXT',result['interaction_context'])
            self.assertFalse(s.open_gate)
        self.log.user('那你先总结一下。');s.interact()
        self.assertFalse(s.open_gate)

    def test_direct_shared_open_requires_normal_review_request(self):
        s,a=self.start()
        trusted=create_production_gate_evidence_context(s.candidate,a.runtime.repository_binding,a.runtime.production_binding)
        packet=GateReviewConsumer.q1(s.candidate,trusted_evidence_context=trusted,mode='PRODUCTION',convergence_mode='NORMAL')
        with self.assertRaisesRegex(ValueError,'REQUIRES_REVIEW_REQUEST'):
            a.runtime.open(packet)
        self.assertFalse(s.open_gate)

    def test_review_request_never_classifies_or_accepts(self):
        s,a=self.start();before=s.candidate['maturity']
        with patch('aipe_vnext_m2.production.codex_decision.normalize_decision', side_effect=AssertionError('REQUEST_CLASSIFIED')), patch('aipe_vnext_m2.gates.human_decision.normalize_decision', side_effect=AssertionError('REQUEST_CLASSIFIED')):
            self.request(s,a,'进入 Q1 审核，我接受。')
        self.assertEqual(before,s.candidate['maturity'])
        self.assertFalse(s.candidate['decisions'])
        self.assertFalse(list((a.port.root/'receipts').glob('*.json')))
        self.assertEqual([],a._observations(a.port.active_context()))

    def test_invalid_target_no_stage_skip(self):
        s,a=self.start();before=s.candidate
        self.log.user('进入 Q3 审核。')
        with self.assertRaisesRegex(ValueError,'INVALID_REVIEW_TARGET'):s.interact(self.fx.host())
        self.assertEqual(before,s.candidate)
        self.assertFalse(s.open_gate)
        self.request(s,a,'进入 Q1审核')
        self.assertEqual('HG-Q1',s.open_gate['gate_id'])

    def test_explicit_request_grammar_and_nonrequests(self):
        for raw in ('进入 Q2审核','进入审核。','这个阶段可以收口了，进入 Q2','整理一下，现在正式审 Q2','这个阶段可以收口了，正式审一下'):
            self.assertEqual('HG-Q2',review_target(raw,'HG-Q2'))
        for raw in ('感觉差不多','看起来可以','那你先总结一下','先不要进入 Q2审核','是否进入 Q2审核？','如果进入 Q2审核','我不想进入 Q2审核','有人建议进入 Q2审核','他刚才说进入 Q2审核','暂缓进入 Q2审核'):
            self.assertIsNone(review_target(raw,'HG-Q2'))
        for raw in ('进入 Q3审核','进入 D1审核','进入 Q1审核'):
            with self.assertRaises(ValueError):review_target(raw,'HG-Q2')

    def test_request_withdrawal_before_synthesis(self):
        s,a=self.start()
        self.log.user('进入 Q1审核');self.log.user('先不审核，继续讨论。')
        s.interact(self.fx.host())
        self.assertFalse(s.open_gate)
        self.assertIsNone(s.working_context.load()['review_request'])

    def test_request_new_input_during_synthesis_fails_safe(self):
        s,a=self.start()
        base=self.fx.host()
        class Host:
            def __call__(inner,request):
                self.log.user('先不要审核，我改主意了。')
                return base(request)
            def assess_support(inner,request):return base.assess_support(request)
        with self.assertRaisesRegex(ValueError,'STALE_OR_WITHDRAWN'):
            self.request(s,a,host=Host())
        self.assertFalse(s.open_gate)
        self.assertEqual('FORMING',s.candidate['maturity'])

    def test_request_invalid_product_support_keeps_working_and_can_retry(self):
        s,a=self.start();before=s.candidate
        host=self.fx.host('未授权的新产品事实',review_mutate=lambda out:out.update(context_consistent=False))
        with self.assertRaises(ValueError):self.request(s,a,host=host)
        self.assertEqual(before,s.candidate)
        self.assertFalse(s.open_gate)
        s.interact(self.fx.host())
        self.assertEqual('OPEN',s.open_gate['status'])

    def test_q1_q2_q3_normal_progression_authority(self):
        s,a=self.start()
        for gate in ('HG-Q1','HG-Q2','HG-Q3'):
            self.assertEqual('WORKING_CONTEXT',s.progression['interaction_context'])
            self.log.user('这个完整产品差不多了。');s.interact()
            self.assertEqual(0,s.canonical_baseline_count)
            prior_auth=s.completion_authorization
            self.request(s,a)
            self.assertEqual(prior_auth,s.completion_authorization)
            self.assertEqual(gate,s.open_gate['gate_id'])
            self.assertEqual('FORMAL_REVIEW_CONTEXT',s.progression['interaction_context'])
            self.assertEqual('ACCEPT',self.decide(s,a,'按当前方向继续。')['human_decision_evidence']['outcome'])
        self.assertEqual('FULL_PRODUCT_CANDIDATE',s.candidate['maturity'])
        self.assertEqual(0,s.canonical_baseline_count)
        self.assertEqual('AIPE_M2_COMPLETION_AUTHORIZATION_FACT_V1',s.completion_authorization['schema_version'])
        self.assertIsNone(a.runtime.dispatcher.human_gates.load('HG-D1'))

    def test_normal_completion_work_without_auto_q3(self):
        s,a=self.at_gate('HG-Q2');self.decide(s,a)
        self.assertEqual('界面需求梳理',s.progression['current_stage'])
        host=self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']})
        s.continue_product(host)
        self.assertEqual('FULL_PRODUCT_CANDIDATE',s.candidate['maturity'])
        self.assertFalse(s.open_gate)
        self.assertEqual(0,s.canonical_baseline_count)
        self.request(s,a,host=host)
        self.assertEqual('HG-Q3',s.open_gate['gate_id'])

    def test_working_record_tamper_fails_closed(self):
        s,a=self.start();self.log.user('方向');s.interact()
        path=s.working_context.path;state=json.loads(path.read_text())
        state['records'][0]['raw_human_input']='替换'
        path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError,'HASH_INVALID'):s.continue_product(self.fx.host())

    def test_wrong_platform_user_not_working_request(self):
        s,a=self.start()
        self.log.user('进入 Q1审核',role='assistant')
        self.log.user('进入 Q1审核',event=False)
        s.interact(self.fx.host())
        self.assertFalse(s.open_gate)
        self.assertFalse(s.working_context.load()['records'])


    def test_q3_revision_fresh_accept_canonicalizes_without_d1(self):
        s,a=self.at_gate('HG-Q3')
        prior=s.candidate
        self.decide(s,a,'把管理员权限调整成分级授权，其他完整产品内容保持不变。')
        host=self.fx.host('暂定管理员权限分级授权。','WORKING_ASSUMPTION',(),
                          human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']})
        s.continue_product(host)
        self.assertFalse(s.open_gate)
        # Further synthesis must use a new assumption identity if refining again.
        self.request(s,a,host=self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']}))
        receipt=json.loads((s._workspace/'agent-output/completion-receipt.json').read_text())
        self.assertIn('prior_completion_receipt_hash',receipt)
        self.assertNotEqual(prior['candidate_hash'],s.candidate['candidate_hash'])
        self.assertEqual('ACCEPT',self.decide(s,a,'按当前方向继续。')['human_decision_evidence']['outcome'])
        self.assertEqual(0,s.canonical_baseline_count)
        self.assertIsNone(a.runtime.dispatcher.human_gates.load('HG-D1'))

    def test_working_turns_after_revise_never_enter_closed_formal_window(self):
        s,a=self.at_gate('HG-Q2')
        context=a.port.active_context()
        self.decide(s,a,'把学院管理员改为只管理本学院数据。')
        with patch('aipe_vnext_m2.production.codex_decision.normalize_decision',side_effect=AssertionError('OUTSIDE_REVIEW')) as c:
            new=self.log.user('当前整体方向不接受。')
            s.interact()
            historic=a._observations(context)
            self.assertNotIn(new,[r['interaction_id'] for r in historic])
            self.assertEqual(0,c.call_count)
        self.assertEqual('INTENT_ACCEPTED',s.candidate['maturity'])
        self.assertIsNone(s.completion_authorization)


def _presented_context(session, adapter, log):
    # Q3 must be displayed through its real owner before a formal context exists.
    if session.open_gate.get('gate_id') == 'HG-Q3':
        from aipe_vnext_m2.production.q3_presentation import Q3PresentationOwner, runtime_identity
        view = Q3PresentationOwner(adapter.runtime.workspace).observe(
            runtime_identity(adapter.runtime, adapter.thread_id))
        if view['state'] == 'NOT_STARTED':
            adapter.deliver_q3_presentation(lambda attempt: log.write('synthetic_q3_display',
                {'packet_hash': attempt.packet['packet_hash']}))
    return adapter.port.active_context()


def lifecycle(gate,mode):
    def test(self):
        s,a=self.at_gate(gate,mode)
        before=s.candidate;old=_presented_context(s,a,self.log)
        raw='把学院管理员改为只管理本学院数据，其他结构不变，调整后重新确认。'
        result=self.decide(s,a,raw)
        self.assertEqual('REVISE',result['outcome']);self.assertEqual(before,s.candidate)
        self.assertEqual('WORKING_CONTEXT',s.progression['interaction_context'])
        self.assertIn(raw,[r.get('raw_human_input') for r in s.working_context.snapshot()['records']])
        host=self.fx.host(human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']})
        if mode=='NORMAL':
            s.continue_product(host);self.assertFalse(s.open_gate)
            self.request(s,a,host=host)
        else:s.continue_product(host)
        self.assertEqual(gate,s.open_gate['gate_id'])
        self.assertNotEqual(old['context_id'],_presented_context(s,a,self.log)['context_id'])
        self.assertEqual(before['maturity'],s.candidate['maturity'])
    return test


def review_discussion(gate):
    def test(self):
        s,a=self.at_gate(gate)
        before=s.candidate;packet=s.review_packet
        for raw in ('为什么这里选择学院管理员审批？','我还想看看权限模型。','这个角色设计我不喜欢。','这个角色边界还有什么其他方案？','把学院管理员改成只管理本学院数据，这只是待讨论的建议，不代表我授权修改。','我建议把学院管理员改为只管理本学院数据，我们先讨论可行性。'):
            self.assertEqual('NO_FORMAL_DECISION',self.decide(s,a,raw)['status'])
            self.assertEqual(before,s.candidate);self.assertEqual(packet,s.review_packet)
            self.assertEqual('OPEN',s.open_gate['status'])
        self.assertEqual('REQUIRES_DECISION_CLARIFICATION',self.decide(s,a,'这个方向先不要。')['status'])
        self.assertEqual('REJECT',self.decide(s,a,'当前整体方向不接受。')['outcome'])
        self.assertEqual(before,s.candidate);self.assertEqual(0,s.canonical_baseline_count)
    return test


for _gate in ('HG-Q1','HG-Q2','HG-Q3'):
    for _mode in ('NORMAL','QUICK'):
        setattr(ProgressionPolicyTests,'test_revise_lifecycle_'+_mode+'_'+_gate.replace('-','_'),lifecycle(_gate,_mode))
    setattr(ProgressionPolicyTests,'test_discussion_and_reject_'+_gate.replace('-','_'),review_discussion(_gate))


def historical_revise(gate, raw):
    def test(self):
        s,a=self.at_gate(gate)
        before=s.candidate
        self.assertEqual('REVISE',self.decide(s,a,raw)['outcome'])
        self.assertEqual(before,s.candidate)
        self.assertFalse(s.open_gate)
    return test

for _gate,_raw in (
    ('HG-Q1','就业范围删除校友就业跟踪，其他方向保持。'),
    ('HG-Q2','就业范围删除校友就业跟踪。'),
    ('HG-Q3','把管理员权限调整成分级授权，其他完整产品内容保持不变。'),
    ('HG-Q2','把学院管理员权限限制在本学院，其他不变。')):
    setattr(ProgressionPolicyTests,'test_reaudit03_formal_revise_'+_gate.replace('-','_')+'_'+str(len(_raw)),historical_revise(_gate,_raw))


def normal_u100_u107(self):
    s,a=self.start()
    self.request(s,a,'进入 Q1审核')
    self.decide(s,a,'接受，继续。')
    self.assertEqual('产品需求梳理',s.progression['current_stage'])
    with patch('aipe_vnext_m2.production.codex_decision.normalize_decision',side_effect=AssertionError('WORKING_CLASSIFIED')) as calls:
        u100=self.log.user('学院管理员是不是应该只能看自己学院的数据？');s.interact()
        s.working_context.annotate(u100,kind='open_issue',scope='学院管理员数据范围')
        u101=self.log.user('先按学院隔离考虑，我们再看看校级管理员职责。');s.interact()
        s.working_context.annotate(u101,kind='direction',scope='学院管理员数据范围')
        u102=self.log.user('把学院管理员确定为只管理本学院数据。');s.interact()
        s.working_context.annotate(u102,kind='direction',scope='学院管理员数据范围',supersedes=(u101,))
        self.assertEqual(0,calls.call_count)
    host=self.fx.host('暂定学院管理员只管理本学院数据，校级管理员跨学院查看。','WORKING_ASSUMPTION',())
    self.request(s,a,'这个阶段差不多了，进入 Q2审核。',host)
    self.assertEqual('INTENT_ACCEPTED',s.candidate['maturity'])
    self.assertIsNone(s.completion_authorization)
    self.assertEqual('NO_FORMAL_DECISION',self.decide(s,a,'为什么校级管理员还能看到所有学院？')['status'])
    u105='把校级管理员改成只能做规则配置，不直接查看学院业务数据，其他结构不变，调整后重新审核。'
    self.assertEqual('REVISE',self.decide(s,a,u105)['outcome'])
    self.assertEqual('WORKING_CONTEXT',s.progression['interaction_context'])
    revised=self.fx.host('暂定学院管理员只管理本学院数据，校级管理员只做规则配置、不直接查看学院业务数据。','WORKING_ASSUMPTION',())
    revised.rows[0]['record_id']='ASSUMPTION::Q2_REVISED_SCOPE'
    s.continue_product(revised)
    self.assertFalse(s.open_gate)
    self.assertIn(u105,[r.get('raw_human_input') for r in revised.requests[-1]['goal']['working_context']['records']])
    # A second synthesis has new support content; never reuse a provisional ID
    # for a different record under the existing Candidate owner contract.
    revised.rows[0]['record_id']='ASSUMPTION::Q2_REVISED_SCOPE_REVIEW'
    self.request(s,a,'进入 Q2审核。',revised)
    self.assertIn('不直接查看学院业务数据',s.review_packet['human_review']['direction_summary'])
    self.decide(s,a,'接受，继续。')
    self.assertEqual('DIRECTION_ACCEPTED',s.candidate['maturity'])
    self.assertIsNotNone(s.completion_authorization)
    self.assertEqual('界面需求梳理',s.progression['current_stage'])
    self.assertEqual('WORKING_CONTEXT',s.progression['interaction_context'])

ProgressionPolicyTests.test_normal_U100_U107_complete_scenario = normal_u100_u107


class SameTurnReviewTests(unittest.TestCase):
    """Retry 05: real persisted input drives the synthetic Host's projection."""
    setUp = ProgressionPolicyTests.setUp
    tearDown = ProgressionPolicyTests.tearDown
    start = ProgressionPolicyTests.start
    request = ProgressionPolicyTests.request
    decide = ProgressionPolicyTests.decide
    at_gate = ProgressionPolicyTests.at_gate

    def working_stage(self, gate='HG-Q2', mode='NORMAL'):
        if gate == 'HG-Q1':
            return self.start(mode)
        s, a = self.at_gate('HG-Q1' if gate == 'HG-Q2' else 'HG-Q2', mode)
        self.decide(s, a)
        return s, a

    def input_host(self, s, expected, events):
        owner = self
        class InputDrivenHost:
            def __call__(self, request):
                from aipe_vnext_m2.gates.contracts import canonical_hash
                self.request = deepcopy(request)
                snapshot = request['goal']['working_context']
                committed = WorkingContext(s._formal_runtime).snapshot()
                base = {key: value for key, value in snapshot.items() if key not in
                        {'decision_context', 'learning_context', 'convention_context'}}
                owner.assertEqual(committed, base)
                owner.assertEqual(canonical_hash(committed),
                    snapshot['convention_context']['assembly_source_manifest']['working_snapshot_hash'])
                events.append('STAGE_SYNTHESIS')
                texts = [r.get('raw_human_input', r.get('text', '')) for r in snapshot['records']]
                # Read the latest applicable input; never substitute an expected
                # fixture value when the mutation is absent from Host input.
                current = next((t for t in reversed(texts) if any(v in t for v in expected)), '')
                owner.assertTrue(current, 'LATEST_WORKING_MUTATION_MISSING')
                # A clear same-turn correction supersedes the earlier proposal.
                current = current.split('还是改成')[-1]
                for value in expected:
                    owner.assertIn(value, current)
                self.selected = current
                self.snapshot_hash = canonical_hash(base)
                self.host = owner.fx.host('暂定：' + current, 'WORKING_ASSUMPTION', (),
                    human_projection={'product_goal':'学生信息管理','major_areas':['学生资料']})
                return self.host(request)
            def assess_support(self, request):
                return self.host.assess_support(request)
        return InputDrivenHost()

    def combined(self, raw, expected=('本学院',), gate='HG-Q2'):
        from aipe_vnext_m2.gates.contracts import canonical_hash
        s, a = self.working_stage(gate)
        old = self.log.user('学院管理员可以查看跨学院数据。')
        s.interact()
        s.working_context.annotate(old, kind='direction', scope='学院管理员数据范围')
        before = s.working_context.snapshot()
        maturity = s.candidate['maturity']
        auth = s.completion_authorization
        decisions = deepcopy(s.candidate['decisions'])
        events = []
        host = self.input_host(s, expected, events)
        identity = self.log.user(raw)
        original = WorkingContext.save
        def commit(working, value):
            events.append('WORKING_SAVE_BEGIN')
            original(working, value)
            loaded = working.load()
            owner_record = next((r for r in loaded['records'] if r['id'] == identity), None)
            if owner_record:
                events.append('REVIEW_REQUEST_COMMIT' if loaded['review_request'] else 'WORKING_INPUT_COMMIT')
        with patch.object(WorkingContext, 'save', commit), patch(
                'aipe_vnext_m2.production.codex_decision.normalize_decision',
                side_effect=AssertionError('PRE_REVIEW_CLASSIFIER')) as ac, patch(
                'aipe_vnext_m2.gates.human_decision.normalize_decision',
                side_effect=AssertionError('PRE_REVIEW_CLASSIFIER')) as pc:
            s.interact(host)
            self.assertEqual(0, ac.call_count + pc.call_count)
        self.assertLess(events.index('WORKING_INPUT_COMMIT'), events.index('REVIEW_REQUEST_COMMIT'))
        self.assertLess(events.index('REVIEW_REQUEST_COMMIT'), events.index('STAGE_SYNTHESIS'))
        self.assertEqual(gate, s.open_gate['gate_id'])
        self.assertEqual(decisions, s.candidate['decisions'])
        self.assertEqual(auth, s.completion_authorization)
        if gate != 'HG-Q3':
            self.assertEqual(maturity, s.candidate['maturity'])
        self.assertEqual(0, s.canonical_baseline_count)
        synthesis = json.loads((s._workspace/'agent-output/stage-synthesis.json').read_text())
        host_base = {key: value for key, value in host.request['goal']['working_context'].items()
                     if key not in {'decision_context', 'learning_context', 'convention_context'}}
        self.assertEqual(host_base, synthesis['input'])
        self.assertEqual(host.snapshot_hash, canonical_hash(synthesis['input']))
        self.assertNotEqual(canonical_hash(before), host.snapshot_hash)
        self.assertIn(identity, [r['id'] for r in synthesis['input']['records']])
        projection = s.review_packet['human_review']
        for value in expected:
            self.assertIn(value, json.dumps(projection, ensure_ascii=False))
        self.assertEqual([], a._observations(_presented_context(s,a,self.log)))
        self.assertEqual('FORMAL_REVIEW_CONTEXT', s.interact()['status'])
        self.assertIsNone(a.runtime.dispatcher.human_gates.load('HG-D1'))
        claim = s.review_packet['trace_anchors']['material_product_projection']['claims'][0]
        self.assertEqual('WORKING_ASSUMPTION', claim['basis_type'])
        self.interaction_traces = [{'property':'SAME_TURN_WORKING_MUTATIONS_COMMIT_BEFORE_PROGRESSION_ACTION',
            'before':before,'raw':raw,'events':events,'synthesis':synthesis,
            'snapshot_hash':host.snapshot_hash,'classifier_call_count':0,
            'selected_current_direction':host.selected,'formal_projection':projection}]
        return s, a, identity

    def test_p1_explicit_q2_latest_snapshot(self):
        self.combined('把学院管理员改成只管理本学院数据，进入 Q2审核。')

    def test_p1_p2_stage_name_latest_projection(self):
        self.combined('把学院管理员改成只管理本学院数据，现在进入方向审核。')

    def test_generic_review_latest_projection(self):
        self.combined('把学院管理员改成只管理本学院数据，然后进入审核。')

    def test_multiple_mutations_preserved(self):
        self.combined('学院管理员只能管理本学院数据，校级管理员只负责规则配置、不直接查看学院业务数据，然后进入方向审核。',
                      ('本学院','只负责规则配置','不直接查看学院业务数据'))

    def test_discussion_modification_unchanged_remainder(self):
        self.combined('这个权限结构还是有点复杂，把学院管理员限制为本学院数据，其他先不改，然后进入方向审核。',
                      ('本学院','其他先不改'))

    def test_same_turn_semantic_supersession(self):
        s, _, _ = self.combined('学院管理员先考虑跨学院查看，还是改成只看本学院吧，然后进入方向审核。')
        self.assertNotIn('跨学院', json.dumps(s.review_packet['human_review'],ensure_ascii=False))

    def test_q1_scope_commit_before_review(self):
        self.combined('本期不覆盖毕业五年以上校友，现在进入产品意图审核。', ('不覆盖毕业五年以上校友',), 'HG-Q1')

    def test_q3_completion_commit_before_review(self):
        self.combined('管理员权限调整为分级授权，现在进入完整产品审核。', ('分级授权',), 'HG-Q3')

    def test_premature_accept_and_turn_reuse_blocked(self):
        s, a, identity = self.combined('把学院管理员改成只管理本学院，进入方向审核并接受当前方案。')
        context = a.port.active_context()
        with self.assertRaisesRegex(ValueError, 'ONE_ELIGIBLE'):
            a.envelope(context_id=context['context_id'], interaction_id=identity)
        self.assertIsNone(s.completion_authorization)
        result = self.decide(s,a,'接受，继续。')
        self.assertEqual('ACCEPT', result.get('human_decision_evidence',{}).get('outcome'), result)
        self.assertIsNotNone(s.completion_authorization)

    def test_working_commit_failure_blocks_synthesis_and_gate(self):
        s, a = self.working_stage()
        self.log.user('把学院管理员改成只管理本学院，现在进入方向审核。')
        with patch.object(WorkingContext,'save',side_effect=OSError('WORKING_COMMIT_FAILED')), patch.object(
                type(s),'_synthesize_stage',side_effect=AssertionError('SYNTHESIS_AFTER_FAILED_COMMIT')) as synthesis:
            with self.assertRaisesRegex(OSError,'WORKING_COMMIT_FAILED'):
                s.interact(self.fx.host())
            self.assertEqual(0,synthesis.call_count)
        self.assertFalse(s.open_gate)
        self.assertEqual('WORKING_CONTEXT',s.progression['interaction_context'])

    def test_failed_request_commit_retry_preserves_mutation(self):
        s, a = self.working_stage()
        identity = self.log.user('把学院管理员改成只管理本学院，现在进入方向审核。')
        original = WorkingContext.save
        def fail_request(working,value):
            if value['review_request']:
                raise OSError('REVIEW_REQUEST_COMMIT_FAILED')
            return original(working,value)
        with patch.object(WorkingContext,'save',fail_request):
            with self.assertRaisesRegex(OSError,'REVIEW_REQUEST_COMMIT_FAILED'):
                s.interact(self.fx.host())
        self.assertFalse(s.open_gate)
        self.assertIn(identity,[r['id'] for r in s.working_context.snapshot()['records']])
        s.interact(self.input_host(s,('本学院',),[]))
        self.assertEqual('HG-Q2',s.open_gate['gate_id'])
        self.assertEqual(1,len([r for r in s.working_context.load()['records'] if r['id']==identity]))

    def test_synthesis_failure_never_opens_historical_packet(self):
        s, a = self.at_gate('HG-Q2')
        self.decide(s,a,'把学院管理员改成只管理本学院，其他不变。')
        previous = s.review_packet
        identity = self.log.user('学院管理员只管理本学院，现在进入方向审核。')
        def broken(request): raise RuntimeError('SYNTHESIS_FAILED')
        with self.assertRaisesRegex(RuntimeError,'SYNTHESIS_FAILED'):
            s.interact(broken)
        self.assertFalse(s.open_gate)
        self.assertEqual('WORKING_CONTEXT',s.progression['interaction_context'])
        self.assertIn(identity,[r['id'] for r in s.working_context.snapshot()['records']])
        self.assertEqual(previous,s.review_packet)

    def test_quick_synthesis_uses_latest_committed_agent_note(self):
        s,a=self.working_stage(mode='QUICK')
        s.working_context.note('working_assumption','学院管理员只管理本学院')
        host=self.input_host(s,('本学院',),[])
        s.continue_product(host)
        self.assertEqual('HG-Q2',s.open_gate['gate_id'])
        self.assertIn('本学院',json.dumps(s.review_packet['human_review'],ensure_ascii=False))
        self.assertIsNone(s.working_context.load()['review_request'])

    def test_stage_target_resolver(self):
        for gate,raws in {
            'HG-Q1':('现在进入产品意图审核','现在正式审一下当前产品意图'),
            'HG-Q2':('现在进入方向审核','现在正式审核一下当前方向','这个阶段可以收口，进入审核',
                     '总结得差不多了，现在进入方向审核','现在进入审核','进入 review'),
            'HG-Q3':('现在进入完整产品审核','现在正式审核一下完整产品')
        }.items():
            for raw in raws:
                with self.subTest(raw=raw): self.assertEqual(gate,review_target(raw,gate))

    def test_nonreview_discussion_and_summary(self):
        s,a=self.working_stage()
        s.working_context.note('recommendation','接近 Q2 Review readiness')
        for raw in ('我们继续讨论一下方向。','这个方向还有问题。','方向再分析一下。',
                    '那你先总结一下。','这个阶段可以收口了。','如果条件满足，然后进入方向审核。',
                    '先不要进入方向审核。','有人建议进入方向审核。','现在进入方向审核吗？'):
            with self.subTest(raw=raw):
                self.assertIsNone(review_target(raw,'HG-Q2'))
                self.log.user(raw);s.interact(self.fx.host())
                self.assertFalse(s.open_gate)

    def test_wrong_named_or_unknown_target_fails_closed(self):
        s,a=self.working_stage()
        for raw in ('进入完整产品审核','进入产品意图审核','进入财务审核','进入 Q3审核'):
            with self.subTest(raw=raw):
                self.log.user(raw)
                with self.assertRaisesRegex(ValueError,'INVALID_REVIEW_TARGET'):
                    s.interact(self.fx.host())
                self.assertFalse(s.open_gate)
