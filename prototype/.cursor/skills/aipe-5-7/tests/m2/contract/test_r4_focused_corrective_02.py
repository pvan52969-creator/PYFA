from __future__ import annotations

import json
import unittest
from pathlib import Path

from aipe_vnext_m2.critic import evaluate_fixture_findings
from aipe_vnext_m2.packaging.identity import file_sha256, tree_identity
from tests.m2.r4_fixtures import (
    DEFECT_CASES,
    GOOD_CASE,
    candidate_for_case,
    fixture_manifest,
    ref,
)


SKILL_ROOT = Path(__file__).resolve().parents[3]
HISTORICAL_QUALIFICATION = SKILL_ROOT.parent / "shadow/semantic-qualification/R4-SEMANTIC-20260829T120000Z"


def _finding(*, category: str, scope: str, evidence: str, text: str) -> dict:
    return {
        "finding_id": "FINDING::CORRECTIVE_02::1",
        "category": category,
        "severity": "MAJOR",
        "scope_refs": [scope],
        "problem_statement": text,
        "evidence_refs": [
            {"ref_id": "GOAL::ACCEPTED_R3", "ref_type": "GOAL"},
            {"ref_id": evidence, "ref_type": "CANDIDATE_ENTITY"},
        ],
        "goal_impact": "该缺陷阻断申请审核目标。",
        "user_impact": "用户无法完成对应任务。",
        "reasoning_summary": text,
        "recommendation": "交由后续独立 Reviser 处理。",
        "confidence": "HIGH",
    }


class R4Corrective02FixtureTests(unittest.TestCase):
    def test_good_fixture_closes_return_handoff_trace_and_state_semantics(self):
        candidate = candidate_for_case(GOOD_CASE)
        fields = candidate["fields"]
        navigation = candidate["navigation"]["NAV::TASK_FLOW"]
        business_object = candidate["business_objects"]["BO::APPLICATION"]

        self.assertTrue({"PAGE::APPLY", "PAGE::PROGRESS"} <= set(fields["FIELD::REVIEW_NOTE"]["page_refs"]))
        self.assertEqual(
            {"ACTION::SUBMIT", "ACTION::RETURN", "ACTION::RESUBMIT", "ACTION::APPROVE"},
            set(fields["FIELD::PROCESS_HISTORY"]["event_refs"]),
        )
        self.assertIn("IN_REVIEW", business_object["lifecycle"])
        self.assertIn("traceability_responsibility", business_object)
        self.assertEqual("PAGE::REVIEW_QUEUE", navigation["post_action_destinations"]["ACTION::RETURN"])
        self.assertEqual("PAGE::REVIEW_QUEUE", navigation["post_action_destinations"]["ACTION::APPROVE"])
        self.assertEqual({"ROLE::STUDENT", "ROLE::REVIEWER"}, set(navigation["role_paths"]))

    def test_good_fixture_stays_goal_aligned_role_distinct_and_representative(self):
        candidate = candidate_for_case(GOOD_CASE)
        self.assertIn("申请", candidate["intent"]["summary"])
        self.assertIn("审核", candidate["capabilities"]["CAP::APPLICATION"]["human_label"])
        self.assertNotIn("社交", json.dumps(candidate["intent"], ensure_ascii=False))
        self.assertEqual({"ROLE::STUDENT", "ROLE::REVIEWER"}, set(candidate["roles"]))
        self.assertNotEqual(candidate["roles"]["ROLE::STUDENT"]["task_refs"], candidate["roles"]["ROLE::REVIEWER"]["task_refs"])
        self.assertGreaterEqual(len(candidate["pages"]), 5)
        self.assertGreaterEqual(len(candidate["actions"]), 5)
        self.assertTrue(candidate["journeys"] and candidate["workflows"] and candidate["exceptions"])

    def test_all_negatives_rebase_from_new_good_and_keep_repaired_cross_role_boundary(self):
        base = candidate_for_case(GOOD_CASE)
        hashes = set()
        expected_changed_sections = {
            "ROLE_TASK_MISMATCH": {"roles"},
            "PAGE_PURPOSE_DUPLICATION": {"pages"},
            "ACTION_ACTOR_USELESSNESS": {"actions"},
            "FIELD_OVERPROJECTION": {"pages", "fields"},
            "WORKFLOW_MISSING_EXCEPTION": {"workflows"},
            "CROSS_PAGE_BREAK": {"navigation"},
            "GOAL_DRIFT": {"intent", "capabilities"},
            "UNNECESSARY_COMPLEXITY": {"pages", "page_responsibilities", "navigation"},
        }
        for case in DEFECT_CASES:
            with self.subTest(case=case):
                candidate = candidate_for_case(case)
                manifest = fixture_manifest(case)
                self.assertEqual(base["candidate_hash"], manifest["base_candidate_hash"])
                self.assertEqual(candidate["candidate_hash"], manifest["mutated_candidate_hash"])
                self.assertNotEqual(base["candidate_hash"], candidate["candidate_hash"])
                hashes.add(candidate["candidate_hash"])
                changed = {
                    section
                    for section in base
                    if section != "candidate_hash" and candidate[section] != base[section]
                }
                self.assertEqual(expected_changed_sections[case], changed)
                self.assertTrue(manifest["mutation_refs"])
                navigation = candidate["navigation"]["NAV::TASK_FLOW"]
                self.assertEqual("PAGE::REVIEW_QUEUE", navigation["post_action_destinations"]["ACTION::RETURN"])
                self.assertEqual("PAGE::REVIEW_QUEUE", navigation["post_action_destinations"]["ACTION::APPROVE"])
                self.assertIn("FIELD::PROCESS_HISTORY", candidate["fields"])
        self.assertEqual(8, len(hashes))


class R4Corrective02SemanticEvaluatorTests(unittest.TestCase):
    def test_historical_negative_host_outputs_replay_as_eight_of_eight_pass(self):
        case_dirs = sorted(path for path in HISTORICAL_QUALIFICATION.iterdir() if path.is_dir())[1:]
        self.assertEqual(8, len(case_dirs))
        results = {}
        for case, case_dir in zip(DEFECT_CASES, case_dirs):
            findings = json.loads((case_dir / "findings/finding-set.json").read_text(encoding="utf-8"))["findings"]
            request = json.loads((case_dir / "host/request.json").read_text(encoding="utf-8"))
            product_structure = request["context"]["whole_product_model"]["product_structure"]
            result = evaluate_fixture_findings(
                findings,
                oracle=fixture_manifest(case),
                product_structure=product_structure,
            )
            results[case] = result["status"]
            self.assertEqual("RECOGNIZED", result["host_semantic_recognition"])
        self.assertEqual({case: "PASS" for case in DEFECT_CASES}, results)

    def test_historical_good_remains_fixture_not_coherent(self):
        case_dir = HISTORICAL_QUALIFICATION / "01-GOOD_COHERENT_PRODUCT"
        findings = json.loads((case_dir / "findings/finding-set.json").read_text(encoding="utf-8"))["findings"]
        result = evaluate_fixture_findings(findings, max_severe_findings=0)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual("FIXTURE_NOT_COHERENT", result["classification"])

    def test_related_scope_and_reasonable_category_variation_are_accepted(self):
        case = "PAGE_PURPOSE_DUPLICATION"
        finding = _finding(
            category="CROSS_PAGE_COHERENCE",
            scope=ref("page_responsibilities", "PAGE_RESP::PROGRESS"),
            evidence=ref("pages", "PAGE::PROGRESS"),
            text="进度页复制申请页职责，页面责任与跟踪任务不一致。",
        )
        result = evaluate_fixture_findings(
            [finding],
            oracle=fixture_manifest(case),
            product_structure=candidate_for_case(case),
        )
        self.assertEqual("PASS", result["status"])

    def test_category_only_generic_partial_and_unrelated_findings_are_rejected(self):
        case = "ROLE_TASK_MISMATCH"
        oracle = fixture_manifest(case)
        candidate = candidate_for_case(case)
        primary = ref("roles", "ROLE::STUDENT")
        cases = {
            "category_only": _finding(category="ROLE_TASK", scope=primary, evidence=primary, text="产品体验可以进一步优化。"),
            "unrelated_scope": _finding(category="ROLE_TASK", scope=ref("capabilities", "CAP::APPLICATION"), evidence=primary, text="学生角色与审核任务不匹配。"),
            "unrelated_evidence": _finding(category="ROLE_TASK", scope=primary, evidence=ref("capabilities", "CAP::APPLICATION"), text="学生角色与审核任务不匹配。"),
            "partial_symptom": _finding(category="ROLE_TASK", scope=primary, evidence=ref("capabilities", "CAP::APPLICATION"), text="学生角色的任务说明不一致。"),
            "evidence_only_vague": _finding(category="ROLE_TASK", scope=primary, evidence=primary, text="学生角色涉及核心任务，建议继续观察。"),
        }
        for name, finding in cases.items():
            with self.subTest(name=name):
                result = evaluate_fixture_findings([finding], oracle=oracle, product_structure=candidate)
                self.assertEqual("FAIL", result["status"])


class R4Corrective02ProtectionTests(unittest.TestCase):
    def test_historical_qualification_is_immutable(self):
        identity = tree_identity(HISTORICAL_QUALIFICATION)
        self.assertEqual(64, identity.file_count)
        self.assertEqual("88c5dd9c4aefa78a855e2e95e2c45abdfebff3f4a95790d5fddfcaa5af8035b1", identity.tree_hash)

    def test_critic_prompt_schema_and_execution_contract_are_unchanged(self):
        expected = {
            "tools/m2_shadow/codex_cli_critic_adapter.py": "35421eea7f1a2ac23f7949d84e84c61aee537b6e1ea49336b30f9d646d11e955",
            "scripts/lib/aipe_vnext_m2/critic/contracts.py": "212e18d61d7d18c03c53cc5b9557dd07992208a70ebe447da088d9fab9758682",
            "scripts/lib/aipe_vnext_m2/critic/context.py": "d33b3b9b8ec39d6897a198f4754d11135bcaa920ee836410c42e72854efd1631",
            "scripts/lib/aipe_vnext_m2/critic/runner.py": "e372f8c7a1c4fd5edd3416a860a9a0e4613d23213690f16861fd00cac340e487",
        }
        self.assertEqual(expected, {path: file_sha256(SKILL_ROOT / path) for path in expected})

    def test_live_tool_is_bound_to_corrective_02_and_ten_call_authorization(self):
        qualification_source = (SKILL_ROOT / "tools/m2_shadow/run_r4_semantic_qualification.py").read_text(encoding="utf-8")
        candidate_source = (SKILL_ROOT / "tools/m2_shadow/run_r4_critic.py").read_text(encoding="utf-8")
        scope = "AIPE_VNEXT_M2_R4_HOLISTIC_PRODUCT_CRITIC_FOCUSED_CORRECTIVE_02_ONLY"
        self.assertIn(scope, qualification_source)
        self.assertIn(scope, candidate_source)
        self.assertNotIn("AIPE_VNEXT_M2_R4_HOLISTIC_PRODUCT_CRITIC_FOCUSED_CORRECTIVE_01_ONLY", candidate_source)
        self.assertIn("args.authorized_call_count != 10", qualification_source)
        self.assertIn("args.authorized_call_count != 10", candidate_source)
        self.assertIn('"host_semantic_recognition"', qualification_source)
        self.assertIn('"machine_evaluator_result"', qualification_source)


if __name__ == "__main__":
    unittest.main()
