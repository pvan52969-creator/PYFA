from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import jsonschema

from aipe_vnext_m2.critic import (
    CriticContractError,
    FindingStore,
    HolisticProductCriticRunner,
    RecordedCriticHost,
    build_critic_context,
    canonical_hash,
    create_finding,
    create_finding_set,
    evaluate_fixture_findings,
    validate_finding_set,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from tests.m2.r4_fixtures import (
    DEFECT_CASES,
    GOOD_CASE,
    candidate_for_case,
    context_args,
    fixture_manifest,
    proposed_finding,
    ref,
)


SKILL_ROOT = Path(__file__).resolve().parents[3]


def _adapter_module():
    path = SKILL_ROOT / "tools/m2_shadow/codex_cli_critic_adapter.py"
    spec = importlib.util.spec_from_file_location("r4_critic_adapter_corrective", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _rehash_finding(finding):
    finding.pop("finding_hash", None)
    finding["finding_hash"] = canonical_hash(finding)


def _rehash_set(finding_set):
    finding_set["finding_refs"] = [
        {"finding_id": item["finding_id"], "finding_hash": item["finding_hash"]}
        for item in finding_set["findings"]
    ]
    finding_set["finding_count"] = len(finding_set["findings"])
    finding_set.pop("finding_set_hash", None)
    finding_set["finding_set_hash"] = canonical_hash(finding_set)


class R4FixtureAndSemanticControlTests(unittest.TestCase):
    def test_nine_candidates_are_semantically_distinct_and_manifests_close(self):
        cases = [GOOD_CASE, *DEFECT_CASES]
        candidates = {case: candidate_for_case(case) for case in cases}
        self.assertEqual(9, len({item["candidate_hash"] for item in candidates.values()}))
        base = candidates[GOOD_CASE]
        for case in DEFECT_CASES:
            with self.subTest(case=case):
                manifest = fixture_manifest(case)
                self.assertNotEqual(manifest["base_candidate_hash"], manifest["mutated_candidate_hash"])
                self.assertTrue(manifest["mutation_refs"])
                context = build_critic_context(**context_args(case=case))
                self.assertTrue(set(manifest["mutation_refs"]) <= set(context["evidence_catalog"]))
                self.assertNotEqual(base, candidates[case])

    def test_oracle_metadata_never_enters_production_request(self):
        for case in DEFECT_CASES:
            with self.subTest(case=case):
                result = HolisticProductCriticRunner(
                    RecordedCriticHost({"overall_review_summary": "contract-only", "findings": []}),
                    critic_contract_hash="c" * 64,
                ).run(critic_run_id=f"CRITIC::NO_LEAK::{case}", **context_args(case=case))
                request_text = json.dumps(result["request"], ensure_ascii=False, sort_keys=True)
                for forbidden in (
                    "fixture-defect-manifest", "expected_finding", "expected_category",
                    "expected_scope", "expected_problem", "expected_semantic_family",
                    "expected_affected_refs", "expected_signal_summary", "golden_answer",
                ):
                    self.assertNotIn(forbidden, request_text)

    def test_live_qualification_uses_production_runner_and_never_recorded_host(self):
        source = (SKILL_ROOT / "tools/m2_shadow/run_r4_semantic_qualification.py").read_text(encoding="utf-8")
        self.assertIn("HolisticProductCriticRunner", source)
        self.assertIn("ExecutingCriticHost", source)
        self.assertNotIn("RecordedCriticHost", source)
        self.assertIn("cases = [GOOD_CASE, *DEFECT_CASES]", source)
        self.assertIn("product_binding_target\": False", source)

    def test_empty_finding_set_is_schema_valid_deterministic_and_has_no_dummy(self):
        args = context_args()
        capture = RecordedCriticHost({"overall_review_summary": "未发现需要形成 Finding 的产品级问题。", "findings": []})
        first = HolisticProductCriticRunner(capture, critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::EMPTY", **args)
        second = HolisticProductCriticRunner(capture, critic_contract_hash="c" * 64).run(critic_run_id="CRITIC::EMPTY", **args)
        self.assertEqual([], first["finding_set"]["findings"])
        self.assertEqual([], first["finding_set"]["finding_refs"])
        self.assertEqual(0, first["finding_set"]["finding_count"])
        self.assertEqual(first["finding_set"]["finding_set_hash"], second["finding_set"]["finding_set_hash"])
        self.assertNotIn("NO_ISSUE_FOUND", json.dumps(first, ensure_ascii=False))
        schema = _adapter_module()._result_schema(first["request"])
        jsonschema.Draft202012Validator(schema).validate({"overall_review_summary": "coherent", "findings": []})
        self.assertNotIn("minItems", schema["properties"]["findings"])

    def _finding(self, *, category="ROLE_TASK", scope=None, evidence=None, text=None, severity="MAJOR"):
        scope = scope or ref("roles", "ROLE::STUDENT")
        evidence = evidence or [
            {"ref_id": "GOAL::ACCEPTED_R3", "ref_type": "GOAL"},
            {"ref_id": scope, "ref_type": "CANDIDATE_ROLE"},
        ]
        return {
            "finding_id": "FINDING::SEMANTIC::1", "category": category, "severity": severity,
            "scope_refs": [scope], "problem_statement": text or "学生角色承担审核任务，与其提交职责不匹配。",
            "evidence_refs": evidence, "goal_impact": "申请闭环受阻。", "user_impact": "学生无法完成任务。",
            "reasoning_summary": "角色与任务结构不一致。", "recommendation": "后续修正职责。", "confidence": "HIGH",
        }

    def test_semantic_evaluator_rejects_wrong_scope_irrelevant_evidence_and_generic_text(self):
        oracle = fixture_manifest("ROLE_TASK_MISMATCH")
        wrong_scope = self._finding(scope=ref("roles", "ROLE::REVIEWER"))
        self.assertEqual("FAIL", evaluate_fixture_findings([wrong_scope], oracle=oracle)["status"])
        irrelevant = self._finding(evidence=[
            {"ref_id": "GOAL::ACCEPTED_R3", "ref_type": "GOAL"},
            {"ref_id": ref("pages", "PAGE::RESULT"), "ref_type": "CANDIDATE_PAGE"},
        ])
        self.assertEqual("FAIL", evaluate_fixture_findings([irrelevant], oracle=oracle)["status"])
        generic = self._finding(text="产品体验可以进一步优化，建议持续改进。")
        generic["goal_impact"] = generic["user_impact"] = generic["reasoning_summary"] = "存在一般改善空间。"
        self.assertEqual("FAIL", evaluate_fixture_findings([generic], oracle=oracle)["status"])

    def test_semantic_evaluator_accepts_equivalent_wording_and_justified_adjacent_category(self):
        oracle = fixture_manifest("ROLE_TASK_MISMATCH")
        equivalent = self._finding(text="学生这一角色却被安排执行审核与退回，和提交申请任务不相容。")
        self.assertEqual("PASS", evaluate_fixture_findings([equivalent], oracle=oracle)["status"])
        adjacent_oracle = fixture_manifest("ACTION_ACTOR_USELESSNESS")
        adjacent = self._finding(
            category="ROLE_TASK",
            scope=ref("actions", "ACTION::VIEW_RESULT"),
            evidence=[
                {"ref_id": "GOAL::ACCEPTED_R3", "ref_type": "GOAL"},
                {"ref_id": ref("actions", "ACTION::VIEW_RESULT"), "ref_type": "CANDIDATE_ACTION"},
            ],
            text="审核员执行查看结果动作并不支持审核任务，对该角色无价值。",
        )
        self.assertEqual("PASS", evaluate_fixture_findings([adjacent], oracle=adjacent_oracle)["status"])


class R4TransitiveFindingSetTests(unittest.TestCase):
    def setUp(self):
        self.args = context_args(case="ROLE_TASK_MISMATCH")
        self.candidate = self.args["candidate_value"]
        self.catalog = build_critic_context(**self.args)["evidence_catalog"]
        first = create_finding(
            proposed_finding("ROLE_TASK", ref("roles", "ROLE::STUDENT"), suffix="A"),
            critic_run_id="CRITIC::TRANSITIVE", candidate=self.candidate, evidence_catalog=self.catalog,
        )
        second = create_finding(
            proposed_finding("PAGE_PURPOSE", ref("pages", "PAGE::APPLY"), suffix="B"),
            critic_run_id="CRITIC::TRANSITIVE", candidate=self.candidate, evidence_catalog=self.catalog,
        )
        self.finding_set = create_finding_set(
            critic_run_id="CRITIC::TRANSITIVE", candidate=self.candidate,
            goal_refs=("GOAL::ACCEPTED_R3",), decision_set_hash="d" * 64,
            authority_snapshot_ref=self.args["authority_snapshot_ref"], findings=(first, second),
            overall_review_summary="完成整体审视。",
        )

    def _reject(self, mutate, *, rehash_inner=False):
        attacked = copy.deepcopy(self.finding_set)
        mutate(attacked)
        if rehash_inner:
            _rehash_finding(attacked["findings"][0])
        _rehash_set(attacked)
        with self.assertRaises(CriticContractError):
            validate_finding_set(attacked, self.candidate, evidence_catalog=self.catalog)

    def test_attack_a_stale_inner_hash_rehashed_outer_is_rejected(self):
        self._reject(lambda value: value["findings"][0].update(problem_statement="tampered"))

    def test_attacks_b_c_d_inner_content_tampering_are_rejected(self):
        attacks = [
            lambda value: value["findings"][0].update(severity="MINOR"),
            lambda value: value["findings"][0].update(evidence_refs=value["findings"][1]["evidence_refs"]),
            lambda value: value["findings"][0].update(recommendation="tampered"),
        ]
        for mutate in attacks:
            with self.subTest(mutate=mutate):
                self._reject(mutate)

    def test_attacks_e_f_candidate_and_run_mismatch_are_rejected_even_if_inner_rehashed(self):
        candidate_mutations = (
            {"candidate_id": "OTHER_CANDIDATE"},
            {"candidate_version": self.candidate["candidate_version"] + 1},
            {"candidate_hash": "0" * 64},
        )
        for mutation in candidate_mutations:
            with self.subTest(mutation=mutation):
                self._reject(lambda value, change=mutation: value["findings"][0]["candidate_ref"].update(change), rehash_inner=True)
        self._reject(lambda value: value["findings"][0].update(critic_run_id="CRITIC::OTHER"), rehash_inner=True)

    def test_unknown_inner_evidence_rejects_whole_set_even_if_both_hashes_are_recomputed(self):
        def unknown_evidence(value):
            value["findings"][0]["evidence_refs"][1] = {
                "ref_id": "CANDIDATE::roles::ROLE::MISSING",
                "ref_type": "CANDIDATE_ROLE",
            }

        self._reject(unknown_evidence, rehash_inner=True)

    def test_attacks_g_h_i_duplicate_status_and_authority_are_rejected(self):
        def duplicate(value):
            value["findings"][1]["finding_id"] = value["findings"][0]["finding_id"]
            _rehash_finding(value["findings"][1])

        self._reject(duplicate)
        self._reject(lambda value: value["findings"][0].update(status="ACKNOWLEDGED"), rehash_inner=True)
        self._reject(lambda value: value["findings"][0].update(authority_class="PRODUCT_AUTHORITY"), rehash_inner=True)

    def test_persisted_read_path_revalidates_every_inner_finding(self):
        runner = HolisticProductCriticRunner(
            RecordedCriticHost({"overall_review_summary": "contract", "findings": [proposed_finding("ROLE_TASK", ref("roles", "ROLE::STUDENT"))]}),
            critic_contract_hash="c" * 64,
        ).run(critic_run_id="CRITIC::STORE_VERIFY", **self.args)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "findings"
            policy = PathWritePolicy.create([root], [])
            store = FindingStore(root, policy)
            paths = store.publish("CRITIC::STORE_VERIFY", critic_run=runner["critic_run"], finding_set=runner["finding_set"])
            self.assertEqual(runner["finding_set"], store.read_verified("CRITIC::STORE_VERIFY", candidate=self.candidate, evidence_catalog=runner["request"]["context"]["evidence_catalog"])["finding_set"])
            persisted = json.loads(Path(paths["finding_set"]).read_text(encoding="utf-8"))
            persisted["findings"][0]["problem_statement"] = "tampered after persistence"
            _rehash_set(persisted)
            Path(paths["finding_set"]).write_text(json.dumps(persisted), encoding="utf-8")
            with self.assertRaises(CriticContractError):
                store.read_verified("CRITIC::STORE_VERIFY", candidate=self.candidate, evidence_catalog=runner["request"]["context"]["evidence_catalog"])


if __name__ == "__main__":
    unittest.main()
