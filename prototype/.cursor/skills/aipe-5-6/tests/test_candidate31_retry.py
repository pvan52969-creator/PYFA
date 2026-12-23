import unittest

from aipe_vnext_m1.human.semantic_projection_correctness import (
    aggregate_retry_gates,
    business_page_name,
    classify_projection_facts,
    human_data_scope,
    human_role_name,
    is_read_only_semantic,
    is_generic_page_identity,
    resolve_page_business_identity,
    text_defects,
)


class Candidate31RetryTests(unittest.TestCase):
    def test_route_and_page_id_are_rejected(self):
        self.assertTrue(text_defects(["在/projects/applications中处理项目"])["route_as_business_identity"])
        with self.assertRaisesRegex(ValueError, "TECHNICAL_PAGE_IDENTITY"):
            business_page_name("PG-PORTAL-PROJECT-EXPERT")

    def test_purpose_and_task_cannot_become_page_identity(self):
        for value in (
            "发现并查看与当前需求相关的内容",
            "完成当前申请或登记所需信息并提交",
            "定位待处理记录，并按当前业务状态允许完成审核决定",
        ):
            self.assertTrue(is_generic_page_identity(value), value)
            with self.assertRaisesRegex(ValueError, "PAGE_IDENTITY_AUTHORITY_MISSING_OR_FORBIDDEN"):
                resolve_page_business_identity([{
                    "authority_type": "PAGE_PURPOSE",
                    "authority_ref": "purpose",
                    "value": value,
                }])

    def test_governed_page_identity_wins_over_forbidden_fallbacks(self):
        result = resolve_page_business_identity([
            {"authority_type": "PAGE_PURPOSE", "authority_ref": "purpose", "value": "发现并查看与当前需求相关的内容"},
            {"authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY", "authority_ref": "canonical#page", "value": "创业项目"},
        ])
        self.assertEqual("创业项目", result["page_business_identity"])
        self.assertEqual("CANONICAL_PAGE_BUSINESS_IDENTITY", result["identity_authority_type"])

    def test_legitimate_duplicate_names_are_not_rejected(self):
        left = resolve_page_business_identity([{"authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY", "authority_ref": "a#page", "value": "专家评审事项"}])
        right = resolve_page_business_identity([{"authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY", "authority_ref": "b#page", "value": "专家评审事项"}])
        self.assertEqual(left["page_business_identity"], right["page_business_identity"])

    def test_page_identity_negative_mutations(self):
        invalid = [
            {"authority_type": "PRIMARY_TASK", "authority_ref": "task", "value": "填写资料并提交"},
            {"authority_type": "PAGE_PURPOSE", "authority_ref": "purpose", "value": "展示创业项目"},
            {"authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY", "authority_ref": "route", "value": "/projects"},
            {"authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY", "authority_ref": "page", "value": "PG-PROJECT"},
            {"authority_type": "BUSINESS_OBJECT_DESCRIPTION", "authority_ref": "object", "value": "创业项目数据"},
            {"authority_type": "NAVIGATION_GROUP_LABEL", "authority_ref": "nav", "value": "创新创业"},
            {"authority_type": "PARENT_PAGE_LABEL", "authority_ref": "parent", "value": "创业服务"},
            {"authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY", "authority_ref": "generic", "value": "完成当前申请或登记所需信息并提交"},
        ]
        for candidate in invalid:
            with self.assertRaises(ValueError):
                resolve_page_business_identity([candidate], expected_page_ref="PG-EXPECTED")
        with self.assertRaisesRegex(ValueError, "PAGE_IDENTITY_AUTHORITY_MISSING_OR_FORBIDDEN"):
            resolve_page_business_identity([{
                "authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY", "authority_ref": "wrong#page",
                "page_ref": "PG-OTHER", "value": "创业项目",
            }], expected_page_ref="PG-EXPECTED")

    def test_system_is_not_human_role(self):
        self.assertEqual("评审专家", human_role_name("REVIEW_EXPERT"))
        with self.assertRaisesRegex(ValueError, "SYSTEM_IS_NOT_A_HUMAN_ROLE"):
            human_role_name("SYSTEM")

    def test_specific_relationship_scope(self):
        self.assertEqual(["与当前业务关系直接关联的数据"], human_data_scope(["RELATIONSHIP"]))

    def test_readonly_semantics(self):
        for kind in ("VIEW", "QUERY", "SEARCH", "FILTER", "STATISTICS", "ANALYTICS", "EXPORT"):
            self.assertTrue(is_read_only_semantic(kind), kind)

    def test_independent_fact_comparison(self):
        base = {"projection_fact_ref": "PAGE::A::P::TASK", "fact_type": "PRIMARY_PAGE_TASK", "human_business_meaning": "业务表达", "authority_refs": ["AUTH"]}
        result = classify_projection_facts([{**base, "human_business_meaning": "自然中文表达"}], [base])
        self.assertEqual(1.0, result["precision"])
        self.assertEqual(1.0, result["recall"])
        wrong = classify_projection_facts([{**base, "authority_refs": ["WRONG"]}], [base])
        self.assertEqual(1, wrong["false_positive"])

    def test_retry_gate_passes_and_rejects_split(self):
        values = retry_metrics()
        result = aggregate_retry_gates(values)
        self.assertEqual("PASS", result["status"])
        self.assertGreaterEqual(len(result["gates"]), 44)
        values["transaction_split"] = 1
        result = aggregate_retry_gates(values)
        self.assertEqual("FAIL", result["gates"]["MG-C31R-HUMAN-TRANSACTION-DEDUPLICATION"])


def retry_metrics():
    values = {
        "active_skill_current": True, "semantic_support_current": True,
        "expert_remediation_closed": True, "previous_blockers_closed": True,
        "assignment_projection_valid": True, "scoring_projection_valid": True,
        "human_decisions_projected": 2, "independent_fact_reconstruction": True,
        "precision": 1.0, "recall": 1.0, "chinese_first": True,
        "hgq2_readiness": "READY_AFTER_CANDIDATE31_STAGE_B",
        "protected_invariance": True, "determinism": True,
    }
    zero = "old_projection_authority_contamination unsupported_application route_as_business_identity page_id_as_business_identity purpose_as_page_identity task_as_page_identity generic_page_identity generic_template_title_collision identity_collision critical_generic_purpose_substitution critical_generic_task_substitution missing_page_purpose missing_page_task unsupported_role system_human_role machine_enum_human_wording raw_predicate_human_wording anonymous_critical_fields unsupported_field_responsibility query_false_state_change readonly_false_state_change invalid_page_binding superseded_action_projection unbound_action_projection nonaction_as_action duplicate_human_action transaction_split unsupported_result anonymous_lifecycle unsupported_permission unsupported_data_scope cross_page_conflict cross_application_leakage authentication_leakage unsupported_facts critical_omissions technical_noise real_canary_modified_files"
    values.update({key: 0 for key in zero.split()})
    return values


if __name__ == "__main__":
    unittest.main()
