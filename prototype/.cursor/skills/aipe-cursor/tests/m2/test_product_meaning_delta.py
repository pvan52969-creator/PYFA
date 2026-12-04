"""Semantic Host recordings are synthetic extraction fixtures, never materiality flags.

The default no-Host attack exercises actual production classification. Recorded
before/after facts exercise the existing Agent reasoning boundary, not live NLP.
"""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from aipe_vnext_m2.production.meaning_delta import DIMENSIONS, assess, pending, presentation_only
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from tests.m2.test_material_revision_obligation import MaterialRevisionObligationTests as Fixture

VARIANTS = {
 "DATA_RETENTION": ("资料保存90天，到期自动删除。", "材料仅保留三个月，期满系统自动清理。", "超过一个季度的资料由系统自动移除。", "数据生命周期改为90天，超期自动销毁。", "历史材料最多保存90日，之后不再保留。"),
 "ROLE_PERMISSION": ("学院管理员只能管理本学院数据。", "学院管理员不能查看其他学院信息。", "管理范围按所属学院隔离。", "院级管理员的数据权限限定在本院。"),
 "USER_WORKFLOW": ("提交后增加学院审核。", "学生提交后先由学院确认，再进入校级处理。", "现有单级审批调整为院校两级审批。"),
 "STATE_LIFECYCLE": ("申请超过7天未处理自动关闭。", "待处理事项一周后自动失效。", "七日内未审批的申请系统自动结束。"),
 "PRODUCT_SCOPE": ("服务对象增加毕业两年内校友。", "毕业两年内校友也纳入本期服务。", "覆盖范围扩展至毕业不超过两年的校友。"),
}
EXPRESSIONS = ("把提交按钮从底部移到右上角。", "列表改成卡片展示。", "错误提示改成顶部Toast。", "详情信息分成三个Tab。", "按钮文案从“保存”改为“确认保存”。", "按钮移到右上角", "把操作入口放到页面右上方")
MEANINGS = {
 "DATA_RETENTION": {"duration": {"value": 90, "unit": "day", "calendar_policy": "fixture_fixed_30_day_month"}, "expiry": "delete"},
 "ROLE_PERMISSION": {"actor": "college_admin", "data_scope": "own_college"},
 "USER_WORKFLOW": {"approval_stages": ["college", "university"]},
 "STATE_LIFECYCLE": {"pending_days": 7, "expiry": "close"},
 "PRODUCT_SCOPE": {"alumni_years_since_graduation_max": 2},
}


class RecordedExtraction:
    """Captured normalized effects, with exact request echo and baseline references."""
    def __init__(self, dimension, before, after, refs=None, unresolved=None):
        self.dimension, self.before, self.after = dimension, before, after
        self.refs, self.unresolved = refs or {}, unresolved or []
        self.requests = []
    def assess_support(self, request):
        self.requests.append(deepcopy(request))
        return {"request_hash": request["request_hash"], "raw_revision_input": request["raw_revision_input"],
            "effects": [{"dimension": self.dimension, "target": "existing_product_rule",
                "baseline_refs": deepcopy(self.refs), "before": deepcopy(self.before), "after": deepcopy(self.after),
                "reason": "Synthetic captured Agent normalization of the full input against accepted definition"}],
            "unresolved": self.unresolved}


class StageSupportHost:
    """Same synthesis/support Host through Q3; no replacement at classification."""
    def __init__(self, base, extractor):self.base, self.extractor=base, extractor
    def __call__(self, request):return self.base(request)
    def assess_support(self, request):
        if request.get("review_kind") == "PRODUCT_MEANING_DELTA":
            return self.extractor.assess_support(request)
        return self.base.assess_support(request)


class MeaningDeltaContractTests(unittest.TestCase):
    def runtime(self, definition=None):
        definition = definition or {"rules": {}}
        decision = {"decision_hash": "accepted-A", "accepted_definition_hash": canonical_hash(definition)}
        return SimpleNamespace(_lifecycle={"q3_acceptance": {"decision": decision, "accepted_definition": definition}, "prototype_revisions": []})
    def evaluate(self, raw, host, definition=None):
        runtime = self.runtime(definition)
        record = {"raw": raw, "q3_decision_hash": "accepted-A", "revision_hash": canonical_hash(raw)}
        runtime._lifecycle["prototype_revisions"].append(record)
        return assess(runtime, record, host)
    def test_cross_paraphrase_no_host_fails_closed(self):
        for dimension, variants in VARIANTS.items():
            for raw in variants:
                with self.subTest(dimension=dimension, raw=raw):
                    self.assertEqual("PRODUCT_MEANING", FormalProductGateRuntime._revision_impact(raw))
                    self.assertEqual("HG-Q3", pending(raw, "A")["required_gate"])
    def test_cross_paraphrase_normalized_delta(self):
        for dimension, variants in VARIANTS.items():
            results = [self.evaluate(raw, RecordedExtraction(dimension, None, MEANINGS[dimension])) for raw in variants]
            self.assertTrue(all(x["derived_materiality"] == "MATERIAL_PRODUCT_CHANGE" for x in results))
            self.assertTrue(all(x["required_gate"] == "HG-Q3" for x in results))
            self.assertTrue(all(x["normalized_semantic_effect"] == results[0]["normalized_semantic_effect"] for x in results))
    def test_expression_negative_and_mixed_clause(self):
        for raw in EXPRESSIONS:
            self.assertTrue(presentation_only(raw), raw)
            self.assertEqual("HG-Q3", pending(raw, "A")["required_gate"])
            self.assertFalse(presentation_only(raw + "管理员只可操作本院资料"))
        for raw in ("删除按钮只对学院管理员显示", "提交后自动进入校级复审", "新增数据保存期限字段，控制系统90天后自动删除", "酌情处理相关业务条件", "缩短保有时长并在届满后抹除所有副本"):
            self.assertEqual("HG-Q3", pending(raw, "A")["required_gate"])
    def test_baseline_relative_restatement_change_and_archive(self):
        before = MEANINGS["DATA_RETENTION"]
        definition = {"rules": {"retention": before}}
        refs = {"/rules/retention": before}
        same = self.evaluate(VARIANTS["DATA_RETENTION"][1], RecordedExtraction("DATA_RETENTION", before, before, refs), definition)
        self.assertEqual("SEMANTIC_RESTATEMENT", same["derived_materiality"])
        self.assertIsNone(same["required_gate"])
        for after in (dict(before, duration={"value":180,"unit":"day"}), dict(before, expiry="archive_indefinitely")):
            value = self.evaluate("修改当前规则", RecordedExtraction("DATA_RETENTION", before, after, refs), definition)
            self.assertEqual("MATERIAL_PRODUCT_CHANGE", value["derived_materiality"])
    def test_permission_relative_to_baseline(self):
        own = MEANINGS["ROLE_PERMISSION"]
        for before in (own, {"actor":"college_admin", "data_scope":"all_colleges"}):
            for raw in VARIANTS["ROLE_PERMISSION"]:
                value = self.evaluate(raw, RecordedExtraction("ROLE_PERMISSION", before, own, {"/rules":before}), {"rules":before})
                self.assertEqual(None if before == own else "HG-Q3", value["required_gate"])
    def test_uncertain_calendar_equivalence_is_not_assumed(self):
        before = {"days":90}; definition={"rule":before}
        host=RecordedExtraction("DATA_RETENTION", before, before, {"/rule":before}, ["calendar quarter may vary in days"])
        self.assertEqual("HG-Q3",self.evaluate("一个季度后清理",host,definition)["required_gate"])
    def test_stale_bad_refs_empty_and_caller_flags_rejected(self):
        runtime=self.runtime(); record={"raw":"arbitrary rule", "q3_decision_hash":"old-A", "revision_hash":"r"}
        runtime._lifecycle["prototype_revisions"]=[record]
        with self.assertRaisesRegex(ValueError,"STALE_BASELINE"):assess(runtime,record,RecordedExtraction("BUSINESS_RULE",None,{"x":1}))
        for host in (RecordedExtraction("BUSINESS_RULE",{"x":1},{"x":1}), RecordedExtraction("BUSINESS_RULE",None,None)):
            with self.assertRaises(ValueError):self.evaluate("arbitrary rule",host)
        class Flags:
            def assess_support(self, request):return {"material":False,"required_gate":None}
        with self.assertRaises(ValueError):self.evaluate("arbitrary rule",Flags())
        host=RecordedExtraction("BUSINESS_RULE",1,1,{"/rules":123})
        with self.assertRaisesRegex(ValueError,"VALUE_MISMATCH"):self.evaluate("arbitrary rule",host)


class MeaningDeltaRuntimeTests(unittest.TestCase):
    setUp=Fixture.setUp
    tearDown=Fixture.tearDown
    start=Fixture.start
    at_gate=Fixture.at_gate
    request=Fixture.request
    decide=Fixture.decide
    prototype_stage=Fixture.prototype_stage
    prototype=Fixture.prototype
    def test_latest_audit_exact_public_api_and_structured_delta(self):
        s,a=self.prototype_stage();r=a.runtime
        before=deepcopy(r.require_q3_acceptance());self.prototype(s);self.request(s,a,"进入原型审核")
        packet=deepcopy(s.review_packet)
        self.assertEqual("REVISE",self.decide(s,a,"把学生资料保存期限改为90天，到期自动删除。")["outcome"])
        for reason in ("Agent classifies this as expression only.", "old benign wording", "材料仅保留三个月，期满系统自动清理。"):
            with self.assertRaisesRegex(ValueError,"UNRESOLVED_MATERIAL_REVISION"):
                s.classify_prototype_revision(impact="PROTOTYPE_EXPRESSION", reason=reason)
        with self.assertRaises(TypeError):
            s.classify_prototype_revision(impact="PROTOTYPE_EXPRESSION",reason="replace reviewer",host=RecordedExtraction("DATA_RETENTION",None,MEANINGS["DATA_RETENTION"]))
        self.assertEqual(before,r._lifecycle["q3_acceptance"])
        r._lifecycle["required_gate"]=None
        with self.assertRaises(ValueError):r.open(packet)
        with self.assertRaises(ValueError):self.prototype(s)
        with self.assertRaises(ValueError):s.engineering_handoff(consumer_policy="Q4_ENABLED")
        r._persist_formal_state()
        restored=FormalProductGateRuntime(r.workspace,r.repository,r.repository_binding,r.production_binding,r.candidate_id)
        with self.assertRaises(ValueError):restored.require_q3_acceptance()
        self.assertEqual(0,s.canonical_baseline_count)
    def test_bound_support_host_derives_material_not_caller(self):
        host=RecordedExtraction("DATA_RETENTION",None,MEANINGS["DATA_RETENTION"])
        s,a=self.at_gate("HG-Q2");self.decide(s,a)
        self.request(s,a,host=StageSupportHost(self.fx.host(),host));self.decide(s,a)
        self.prototype(s);self.request(s,a,"进入原型审核")
        self.decide(s,a,"把学生资料保存期限改为90天，到期自动删除。")
        r=a.runtime
        result=r._lifecycle["meaning_assessments"][-1]["assessment"]
        self.assertEqual("MATERIAL_PRODUCT_CHANGE",result["derived_materiality"])
        self.assertTrue({"DATA_RETENTION","DATA_LIFECYCLE","BUSINESS_RULE"} <= set(result["affected_product_dimensions"]))
        for raw in ("old benign assessment", "材料仅保留三个月，期满系统自动清理。"):
            with self.assertRaises(ValueError):s.classify_prototype_revision(impact="PROTOTYPE_EXPRESSION",reason=raw)
        self.assertEqual(1,len(host.requests))
        self.assertEqual("HG-Q3",r._lifecycle["required_gate"])

    def test_semantic_restatement_against_canonical_q3_definition(self):
        text="资料保存90天，到期自动删除。三个月及季度在此产品按90天定义。"
        s,a=self.at_gate("HG-Q2");self.decide(s,a)
        class BaselineExtraction:
            def assess_support(inner, request):
                refs={}
                def visit(value,path=""):
                    if value==text:refs[path]=value
                    elif isinstance(value,dict):
                        for k,v in value.items():visit(v,path+"/"+k.replace("~","~0").replace("/","~1"))
                    elif isinstance(value,list):
                        for i,v in enumerate(value):visit(v,path+"/"+str(i))
                visit(request["accepted_definition"])
                return RecordedExtraction("DATA_RETENTION",MEANINGS["DATA_RETENTION"],MEANINGS["DATA_RETENTION"],refs).assess_support(request)
        self.request(s,a,host=StageSupportHost(self.fx.host(text,"WORKING_ASSUMPTION",()),BaselineExtraction()))
        self.assertEqual("HG-Q3",s.open_gate["gate_id"]);self.decide(s,a)
        r=a.runtime;before=deepcopy(r.require_q3_acceptance());definition=before["accepted_definition"]
        refs={}
        def walk(value,path=""):
            if value==text:refs[path]=value
            elif isinstance(value,dict):
                for k,v in value.items():walk(v,path+"/"+k.replace("~","~0").replace("/","~1"))
            elif isinstance(value,list):
                for i,v in enumerate(value):walk(v,path+"/"+str(i))
        walk(definition);self.assertTrue(refs)
        self.prototype(s);self.request(s,a,"进入原型审核")
        self.decide(s,a,"把文案改成：材料保留三个月，期满自动清理。")
        meaning=MEANINGS["DATA_RETENTION"]
        host=RecordedExtraction("DATA_RETENTION",meaning,meaning,refs)
        s.classify_prototype_revision(impact="PROTOTYPE_EXPRESSION",reason="equivalent restatement")
        self.assertIsNone(r._lifecycle["required_gate"])
        self.assertEqual(before,r.require_q3_acceptance())
        self.prototype(s);self.request(s,a,"进入原型审核")
        self.assertEqual("CANONICALIZED",self.decide(s,a)["status"])


class RetentionRecoveryTests(unittest.TestCase):
    setUp=Fixture.setUp
    tearDown=Fixture.tearDown
    start=Fixture.start
    at_gate=Fixture.at_gate
    request=Fixture.request
    decide=Fixture.decide
    prototype_stage=Fixture.prototype_stage
    prototype=Fixture.prototype
    q3_nonaccept=Fixture.q3_nonaccept
    def material(self):
        s,a=self.prototype_stage();self.prototype(s);self.request(s,a,"进入原型审核")
        packet=deepcopy(s.review_packet)
        self.decide(s,a,"把学生资料保存期限改为90天，到期自动删除。")
        return s,a,packet
    test_retention_reaccept_stale_refresh=Fixture.test_H_L_M_q3_reaccept_new_definition_stale_then_refresh
    test_retention_q3_revise=Fixture.test_I_q3_revise_does_not_close
    test_retention_q3_reject=Fixture.test_J_q3_reject_does_not_close
