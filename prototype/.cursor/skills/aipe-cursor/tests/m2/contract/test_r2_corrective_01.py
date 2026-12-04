from __future__ import annotations

import copy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import jsonschema
import yaml


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import (  # noqa: E402
    GuardrailContractError,
    GuardrailEvaluator,
    create_authority_snapshot,
    validate_authority_snapshot,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy  # noqa: E402
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository  # noqa: E402
from aipe_vnext_m2.product.contracts import TOP_LEVEL_SECTIONS, create_candidate, create_delta  # noqa: E402
from aipe_vnext_m2.product.errors import CandidateError, GUARDRAIL_NOT_PASS  # noqa: E402

from tests.m2.r2_fixtures import base_facts, candidate, delta, fact, snapshot  # noqa: E402


class GovernanceDerivedCoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base = candidate()
        self.evaluator = GuardrailEvaluator()

    @staticmethod
    def _changed_delta(base, delta_id, **operations):
        value = copy.deepcopy(delta(base, delta_id=delta_id))
        value.pop("delta_hash")
        value.update(operations)
        return create_delta(value)

    def _evaluate(self, proposed, extra_facts):
        authority = snapshot(self.base, base_facts() + extra_facts)
        return self.evaluator.evaluate(self.base, proposed, authority).to_dict()

    def test_addition_semantics_are_derived_without_producer_claims(self) -> None:
        fixtures = (
            (
                "R2_DERIVE_PERMISSION",
                "PERMISSION",
                {"collection": "actions", "entity": {
                    "action_id": "ACTION::ENROLL", "human_label": "报名", "aliases": [],
                    "source_refs": [], "applicable_role_refs": ["STUDENT"],
                }},
                fact("FACT::PERMISSION", "PERMISSION", "ACTION::ENROLL", allowed_values=["STUDENT"]),
            ),
            (
                "R2_DERIVE_DATA_SCOPE",
                "DATA_SCOPE",
                {"collection": "actions", "entity": {
                    "action_id": "ACTION::VIEW_SELF", "human_label": "查看本人", "aliases": [],
                    "source_refs": [], "data_scope_refs": ["SELF"],
                }},
                fact("FACT::DATA_SCOPE", "DATA_SCOPE", "ACTION::VIEW_SELF", allowed_values=["SELF"]),
            ),
            (
                "R2_DERIVE_LIFECYCLE",
                "LIFECYCLE",
                {"collection": "actions", "entity": {
                    "action_id": "ACTION::SUBMIT", "human_label": "提交", "aliases": [],
                    "source_refs": [], "allowed_from_states": ["DRAFT"],
                }},
                fact("FACT::LIFECYCLE", "LIFECYCLE", "ACTION::SUBMIT", allowed_values=["DRAFT"]),
            ),
            (
                "R2_DERIVE_EXECUTION",
                "ACTION_EXECUTABILITY",
                {"collection": "actions", "entity": {
                    "action_id": "ACTION::SAVE", "human_label": "保存", "aliases": [],
                    "source_refs": [], "required_inputs": ["FIELD::NAME"], "mutation": True,
                }},
                fact(
                    "FACT::EXECUTION",
                    "ACTION_EXECUTABILITY",
                    "ACTION::SAVE",
                    established_inputs=["FIELD::NAME"],
                    mutation_authority=True,
                ),
            ),
            (
                "R2_DERIVE_CROSS_APP",
                "CROSS_APPLICATION",
                {"collection": "actions", "entity": {
                    "action_id": "ACTION::HANDOFF", "human_label": "转交", "aliases": [],
                    "source_refs": [], "source_application_ref": "APP::A",
                    "target_application_ref": "APP::B",
                }},
                fact(
                    "FACT::CROSS_APP",
                    "CROSS_APPLICATION",
                    "ACTION::HANDOFF",
                    allowed_pairs=[["APP::A", "APP::B"]],
                ),
            ),
            (
                "R2_DERIVE_CAPABILITY",
                "CAPABILITY",
                {"collection": "capabilities", "entity": {
                    "capability_id": "CAP::REPORTING", "human_label": "报表", "aliases": [],
                    "source_refs": [], "capability_status": "PLANNED",
                }},
                fact(
                    "FACT::CAPABILITY_NEW",
                    "CAPABILITY",
                    "CAP::REPORTING",
                    capability_status="PLANNED",
                ),
            ),
        )
        for delta_id, responsibility, addition, authority_fact in fixtures:
            with self.subTest(responsibility=responsibility):
                proposed = self._changed_delta(self.base, delta_id, additions=[addition])
                result = self._evaluate(proposed, [authority_fact])
                self.assertEqual(result["verdict"], "PASS")
                self.assertEqual(result["coverage_status"], "COMPLETE")
                self.assertIn(responsibility, result["required_responsibilities"])
                self.assertTrue(any(
                    item["responsibility"] == responsibility for item in result["derived_claims"]
                ))

    def test_unauthorized_derived_permission_blocks_without_hint(self) -> None:
        proposed = self._changed_delta(self.base, "R2_DERIVE_PERMISSION_BLOCK", additions=[{
            "collection": "actions",
            "entity": {
                "action_id": "ACTION::ADMIN", "human_label": "管理", "aliases": [],
                "source_refs": [], "applicable_role_refs": ["STUDENT"],
            },
        }])
        result = self._evaluate(
            proposed,
            [fact("FACT::ADMIN", "PERMISSION", "ACTION::ADMIN", allowed_values=["ADMIN"])],
        )
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertIn(
            "CLAIM_EXCEEDS_AUTHORIZED_VALUES",
            {finding["reason_code"] for item in result["responsibility_results"] for finding in item["findings"]},
        )

    def test_modification_and_removal_are_covered(self) -> None:
        content = {section: copy.deepcopy(self.base[section]) for section in TOP_LEVEL_SECTIONS}
        content["actions"] = [{
            "action_id": "ACTION::EXISTING", "human_label": "既有操作", "aliases": [],
            "source_refs": [], "applicable_role_refs": ["STUDENT"],
        }]
        governed_base = create_candidate("R2_GOVERNED_BASE", {"fixture": True}, content)
        for operation, payload in (
            ("modifications", [{
                "collection": "actions", "entity_id": "ACTION::EXISTING",
                "changes": {"applicable_role_refs": ["STUDENT"]},
            }]),
            ("removals", [{"collection": "actions", "entity_id": "ACTION::EXISTING"}]),
        ):
            with self.subTest(operation=operation):
                proposed = self._changed_delta(
                    governed_base,
                    f"R2_DERIVE_{operation.upper()}",
                    **{operation: payload},
                )
                authority = snapshot(
                    governed_base,
                    base_facts() + [fact(
                        f"FACT::{operation.upper()}",
                        "PERMISSION",
                        "ACTION::EXISTING",
                        allowed_values=["STUDENT"],
                    )],
                )
                result = self.evaluator.evaluate(governed_base, proposed, authority).to_dict()
                self.assertEqual(result["verdict"], "PASS")
                self.assertIn("PERMISSION", result["required_responsibilities"])

    def test_producer_hint_cannot_mask_governance_derived_claim(self) -> None:
        proposed = self._changed_delta(self.base, "R2_HINT_NOT_AUTHORITY", additions=[{
            "collection": "actions",
            "entity": {
                "action_id": "ACTION::HINT", "human_label": "提示测试", "aliases": [],
                "source_refs": [], "applicable_role_refs": ["STUDENT"],
                "guardrail_claims": [{
                    "responsibility": "PERMISSION", "subject_ref": "ACTION::HINT", "value": "ADMIN",
                }],
            },
        }])
        result = self._evaluate(
            proposed,
            [fact("FACT::HINT", "PERMISSION", "ACTION::HINT", allowed_values=["ADMIN"])],
        )
        self.assertEqual(result["verdict"], "BLOCK")
        derived = [item for item in result["derived_claims"] if item["responsibility"] == "PERMISSION"]
        self.assertEqual(derived[0]["claim"]["value"], "STUDENT")

    def test_unknown_authority_semantic_fails_coverage_closed(self) -> None:
        proposed = self._changed_delta(self.base, "R2_UNKNOWN_AUTHORITY_FIELD", additions=[{
            "collection": "actions",
            "entity": {
                "action_id": "ACTION::UNKNOWN", "human_label": "未知权限语义", "aliases": [],
                "source_refs": [], "permission_contract_v2": "CUSTOM",
            },
        }])
        result = self._evaluate(proposed, [])
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertEqual(result["coverage_status"], "INCOMPLETE")
        self.assertTrue(result["uncovered_claims"])
        self.assertIn(
            "GUARDRAIL_COVERAGE_INCOMPLETE",
            {finding["reason_code"] for item in result["responsibility_results"] for finding in item["findings"]},
        )

    def test_solution_freedom_is_excluded_from_hard_claim_derivation(self) -> None:
        proposed = self._changed_delta(self.base, "R2_SOLUTION_FREEDOM", additions=[{
            "collection": "pages",
            "entity": {
                "page_id": "PAGE::CHOICE", "human_label": "合法方案选择", "aliases": [],
                "source_refs": [], "modal": True, "field_priority": ["FIELD::NAME"],
            },
        }])
        result = self._evaluate(proposed, [])
        self.assertEqual(result["verdict"], "PASS")
        paths = {item["source_path"] for item in result["derived_claims"]}
        self.assertFalse(any("modal" in path or "field_priority" in path for path in paths))


class ExactCommitAuthorizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        root = Path(self.temporary.name) / "shadow"
        self.repository = CandidateRepository(
            root,
            PathWritePolicy.create([root], [Path(self.temporary.name) / "protected"]),
        )
        fixture = candidate()
        content = {section: fixture[section] for section in TOP_LEVEL_SECTIONS}
        self.base = self.repository.create(fixture["candidate_id"], {"fixture": True}, content)
        self.proposed = delta(self.base, delta_id="R2_EXACT_COMMIT")
        self.authority = snapshot(self.base)
        self.verdict = GuardrailEvaluator().evaluate(
            self.base, self.proposed, self.authority
        ).to_dict()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _assert_rejected(self, verdict=None, authority=None) -> None:
        with self.assertRaises(CandidateError) as caught:
            CandidateCommitter(self.repository).commit(
                self.proposed,
                verdict or self.verdict,
                authority or self.authority,
            )
        self.assertEqual(caught.exception.code, GUARDRAIL_NOT_PASS)
        self.assertEqual(self.repository.current_version(self.base["candidate_id"]), 1)

    def test_exact_policy_and_snapshot_binding_matrix(self) -> None:
        mutations = {
            "policy_id": ("guardrail_policy_identity", "OTHER_POLICY"),
            "policy_version": ("guardrail_policy_version", "9.9.9"),
            "policy_hash": ("guardrail_policy_hash", "0" * 64),
            "snapshot_id": ("authority_snapshot_identity", "OTHER_SNAPSHOT"),
            "snapshot_version": ("authority_snapshot_version", "999"),
            "snapshot_hash": ("authority_snapshot_hash", "0" * 64),
            "delta_id": ("delta_id", "OTHER_DELTA"),
            "delta_hash": ("delta_hash", "0" * 64),
        }
        for name, (field, replacement) in mutations.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(self.verdict)
                changed[field] = replacement
                self._assert_rejected(verdict=changed)

    def test_valid_exact_authorization_commits(self) -> None:
        receipt = CandidateCommitter(self.repository).commit(
            self.proposed, self.verdict, self.authority
        )
        self.assertEqual(receipt["candidate_version"], 2)

    def test_stale_or_different_snapshot_is_rejected(self) -> None:
        stale = snapshot(self.base, candidate_version=2)
        self._assert_rejected(authority=stale)
        different = snapshot(self.base, snapshot_id="R2_DIFFERENT_SNAPSHOT")
        self._assert_rejected(authority=different)

    def test_coverage_and_responsibility_evidence_must_be_exact(self) -> None:
        mutations = []
        incomplete = copy.deepcopy(self.verdict)
        incomplete["coverage_status"] = "INCOMPLETE"
        mutations.append(incomplete)
        missing_claim = copy.deepcopy(self.verdict)
        missing_claim["derived_claims"] = missing_claim["derived_claims"][1:]
        mutations.append(missing_claim)
        contradictory = copy.deepcopy(self.verdict)
        contradictory["responsibility_results"][0]["decision"] = "BLOCK"
        mutations.append(contradictory)
        for changed in mutations:
            with self.subTest(mutation=changed):
                self._assert_rejected(verdict=changed)

    def test_exact_context_with_hard_guardrail_block_is_rejected(self) -> None:
        value = copy.deepcopy(self.proposed)
        value.pop("delta_hash")
        value["additions"] = [{
            "collection": "actions",
            "entity": {
                "action_id": "ACTION::BLOCKED", "human_label": "被拒绝操作", "aliases": [],
                "source_refs": [], "applicable_role_refs": ["STUDENT"],
            },
        }]
        proposed = create_delta(value)
        authority = snapshot(
            self.base,
            base_facts() + [fact(
                "FACT::BLOCKED", "PERMISSION", "ACTION::BLOCKED", allowed_values=["ADMIN"]
            )],
        )
        verdict = GuardrailEvaluator().evaluate(self.base, proposed, authority).to_dict()
        self.assertEqual(verdict["verdict"], "BLOCK")
        with self.assertRaises(CandidateError) as caught:
            CandidateCommitter(self.repository).commit(proposed, verdict, authority)
        self.assertEqual(caught.exception.code, GUARDRAIL_NOT_PASS)

    def test_idempotent_replay_revalidates_exact_snapshot(self) -> None:
        committer = CandidateCommitter(self.repository)
        committer.commit(self.proposed, self.verdict, self.authority)
        different = snapshot(self.base, snapshot_id="R2_REPLAY_DIFFERENT_SNAPSHOT")
        with self.assertRaises(CandidateError) as caught:
            committer.commit(self.proposed, self.verdict, different)
        self.assertEqual(caught.exception.code, GUARDRAIL_NOT_PASS)
        replay = committer.commit(self.proposed, self.verdict, self.authority)
        self.assertEqual(replay["idempotency_verdict"], "IDEMPOTENT_REPLAY")


class AuthoritySnapshotConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = candidate()
        cls.valid = snapshot(cls.base)
        cls.schema = yaml.safe_load(
            (SKILL_ROOT / "contracts/schemas/AIPE_M2_AUTHORITY_SNAPSHOT_V1.yaml").read_text(
                encoding="utf-8"
            )
        )

    @staticmethod
    def _mutated(value, operation):
        result = copy.deepcopy(value)
        operation(result)
        return result

    def test_schema_invalid_implies_runtime_invalid_matrix(self) -> None:
        cases = {
            "unknown_top_level": lambda item: item.update({"unknown": True}),
            "missing_required": lambda item: item.pop("snapshot_id"),
            "wrong_type": lambda item: item.update({"candidate_version": "1"}),
            "invalid_status": lambda item: item["facts"][0].update({"status": "STALE"}),
            "invalid_precedence": lambda item: item["facts"][0].update({"precedence": -1}),
            "malformed_authority_ref": lambda item: item["facts"][0].update({"authority_ref": ""}),
            "permission_shape": lambda item: item["facts"][0].update({
                "responsibility": "PERMISSION", "allowed_values": "STUDENT",
            }),
            "data_scope_shape": lambda item: item["facts"][0].update({
                "responsibility": "DATA_SCOPE", "allowed_values": [],
            }),
            "lifecycle_shape": lambda item: item["facts"][0].update({
                "responsibility": "LIFECYCLE", "allowed_values": [1],
            }),
            "capability_state": lambda item: item["facts"][0].update({
                "responsibility": "CAPABILITY", "capability_status": "MAYBE",
            }),
            "cross_app_pair": lambda item: item["facts"][0].update({
                "responsibility": "CROSS_APPLICATION", "allowed_pairs": [["APP::A"]],
            }),
        }
        validator = jsonschema.Draft202012Validator(self.schema)
        for name, mutation in cases.items():
            with self.subTest(name=name):
                value = self._mutated(self.valid, mutation)
                self.assertFalse(validator.is_valid(value))
                with self.assertRaises(GuardrailContractError):
                    validate_authority_snapshot(value)

    def test_valid_schema_and_runtime_control(self) -> None:
        jsonschema.Draft202012Validator(self.schema).validate(self.valid)
        self.assertEqual(validate_authority_snapshot(self.valid), self.valid)

    def test_schema_valid_semantically_incomplete_fact_is_rejected(self) -> None:
        value = copy.deepcopy(self.valid)
        value["facts"][0]["responsibility"] = "PERMISSION"
        value["authority_snapshot_hash"] = "0" * 64
        self.assertTrue(jsonschema.Draft202012Validator(self.schema).is_valid(value))
        with self.assertRaises(GuardrailContractError):
            validate_authority_snapshot(value)

    def test_create_canonicalizes_and_hashes_only_valid_snapshot(self) -> None:
        value = copy.deepcopy(self.valid)
        value.pop("authority_snapshot_hash")
        value["facts"] = list(reversed(value["facts"]))
        recreated = create_authority_snapshot(value)
        self.assertEqual(
            [item["fact_id"] for item in recreated["facts"]],
            sorted(item["fact_id"] for item in recreated["facts"]),
        )
        self.assertEqual(validate_authority_snapshot(recreated), recreated)


if __name__ == "__main__":
    unittest.main()
