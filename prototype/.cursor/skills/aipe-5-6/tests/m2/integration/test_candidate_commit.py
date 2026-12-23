from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys
from copy import deepcopy
import hashlib


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository
from aipe_vnext_m2.product.contracts import content_hash, create_delta
from aipe_vnext_m2.governance import GuardrailEvaluator, create_authority_snapshot
from aipe_vnext_m2.governance.repository_binding import create_trusted_test_repository_binding
from aipe_vnext_m2.production.host_contract import build_host_request
from aipe_vnext_m2.production.support import assess_and_attach, source_reference
from aipe_vnext_m2.product.provenance import material_operations
from aipe_vnext_m2.product.errors import (
    ARTIFACT_INTEGRITY_VIOLATION, ATOMIC_COMMIT_FAILED, BASE_VERSION_CONFLICT, DUPLICATE_DELTA_CONFLICT,
    GUARDRAIL_NOT_PASS, CandidateError,
)
from tests.m2.product_fixtures import _fact, authorization_for, candidate_content, delta
from tests.m2.authority_fixture import CapturedSupportHost


class CandidateCommitIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "shadow" / "candidates"
        self.protected = Path(self.temporary.name) / "protected"
        self.protected.mkdir()
        self.policy = PathWritePolicy.create([self.root], [self.protected])
        self.repository = CandidateRepository(self.root, self.policy)
        self.repository.create("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
        self.bindings = {}
        self.authorizations = {}

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _authorization(self, created, verdict="PASS", repository=None):
        repository = repository or self.repository
        base = repository.read(created["base_candidate_id"], created["base_candidate_version"])
        if not any(created.get(kind) for kind in ("additions", "modifications", "removals")):
            return authorization_for(base, created, verdict)
        key = (repository, content_hash(created), verdict)
        if key in self.authorizations:
            return deepcopy(self.authorizations[key])
        binding = self._binding(repository)
        snapshot = create_authority_snapshot({
            "snapshot_id": f"AUTHORITY::{created['delta_id']}", "snapshot_version": "1",
            "candidate_id": base["candidate_id"], "candidate_version": base["candidate_version"],
            "facts": [
                _fact("FACT::SOURCE", "SOURCE", "SRC-1", entity_type="SOURCE"),
                _fact("FACT::DECISION", "DECISION", "HDI-1", decision_status="ACCEPTED"),
                _fact("FACT::PRODUCT_CAP", "CAPABILITY", "CAP-P-1", capability_status="ESTABLISHED"),
                _fact("FACT::EXECUTION_CAP", "CAPABILITY", "CAP-E-1", capability_status="IMPLEMENTATION_AVAILABLE"),
            ],
        })
        source = SKILL_ROOT / "tests/fixtures/candidate-commit-source.txt"
        goal = {"summary": "合成 Candidate 提交测试", "scope": {"included": ["测试页面"]},
                "source": {"source_path": str(source), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}}
        request = build_host_request(goal=goal, candidate=base, stage="SYNTHETIC_CANDIDATE_COMMIT")
        proposal = {k: deepcopy(created[k]) for k in (
            "rationale_summary", "trace_refs", "scope", "additions", "modifications", "removals",
            "assumption_dependencies", "capability_dependencies", "affected_entities")}
        expected = {"UGLY_PAGE": "line[1]", "OTHER_PAGE": "line[2]"}
        rows = []
        for target, material in material_operations(base, created).items():
            operation = material["operation"]
            entity = operation["entity"]
            self.assertEqual(operation["collection"], "pages")
            self.assertIn(entity["page_id"], expected)
            self.assertEqual(entity, {"page_id": entity["page_id"], "human_label": "很丑但合法的页面", "aliases": [], "source_refs": []})
            rows.append({"target": target, "basis_type": "SOURCE_GROUNDED", "material": material,
                         "support_status": "SUPPORTED", "source_locator": expected[entity["page_id"]],
                         "reason": "固定来源明确支持该测试页面及原始标签；不添加权限、身份或产品行为。"})
        host = CapturedSupportHost(proposal, rows)
        response = host(request)
        units = {u["ref_id"]: source_reference(u) for u in request["goal"]["product_context"]["source_units"]}
        for claim, row in zip(response["proposal"]["claim_provenance"], rows):
            claim["basis_refs"] = [units[row["source_locator"]]]
        value = deepcopy(created)
        value.pop("delta_hash", None)
        value["claim_provenance"] = response["proposal"]["claim_provenance"]
        supported = assess_and_attach(binding=binding, candidate=base, delta=create_delta(value),
            context=request["goal"]["product_context"], proposal=response["proposal"],
            reviewer=host.assess_support, snapshot=snapshot)
        created.clear()
        created.update(supported)
        result = GuardrailEvaluator(repository_binding=binding, allow_test_repository_binding=True).evaluate(base, created, snapshot).to_dict()
        self.assertEqual(result["verdict"], "PASS")
        # Preserve the original negative verdict stimulus after valid material preparation.
        if verdict != "PASS":
            result = deepcopy(result)
            result["verdict"] = verdict
        authorization = (result, snapshot)
        # Replay must reuse the exact issued support and evaluated immutable inputs.
        self.authorizations[(repository, content_hash(created), verdict)] = deepcopy(authorization)
        return authorization

    def _binding(self, repository):
        if repository not in self.bindings:
            self.bindings[repository] = create_trusted_test_repository_binding(
                repository, test_runtime_id="CANDIDATE_COMMIT_FIXTURE")
        return self.bindings[repository]

    def _committer(self, repository=None):
        repository = repository or self.repository
        return CandidateCommitter(repository, repository_binding=self._binding(repository),
                                  allow_test_repository_binding=True)

    def test_delta_submission_does_not_mutate_candidate(self) -> None:
        submitted = self.repository.submit_delta(delta())
        self.assertEqual(submitted["schema_version"], "AIPE_PRODUCT_CANDIDATE_DELTA_V1")
        self.assertEqual(self.repository.current_version("CANDIDATE_TEST"), 1)

    def test_pass_commit_is_atomic_traced_and_has_no_product_judgment(self) -> None:
        created = create_delta(delta())
        receipt = self._committer().commit(created, *self._authorization(created))
        candidate = self.repository.read("CANDIDATE_TEST")
        self.assertEqual(receipt["candidate_version"], 2)
        self.assertEqual(candidate["pages"]["UGLY_PAGE"]["human_label"], "很丑但合法的页面")
        self.assertEqual(self.repository.lineage("CANDIDATE_TEST", 2)["previous_version"], 1)
        self.assertIn("pages", self.repository.diff("CANDIDATE_TEST", 2)["collections"])
        self.assertEqual(self.repository.receipt("CANDIDATE_TEST", 2)["guardrail_verdict_ref"], receipt["guardrail_verdict_ref"])

    def test_non_pass_verdicts_are_rejected(self) -> None:
        for status in ("BLOCK", "CONFLICT", "REQUIRES_DECISION"):
            with self.subTest(status=status):
                value = delta(f"DELTA_{status}")
                created = create_delta(value)
                with self.assertRaisesRegex(CandidateError, GUARDRAIL_NOT_PASS):
                    self._committer().commit(created, *self._authorization(created, status))
                self.assertEqual(self.repository.current_version("CANDIDATE_TEST"), 1)

    def test_base_version_conflict_no_last_write_wins(self) -> None:
        first = create_delta(delta("DELTA_FIRST"))
        self._committer().commit(first, *self._authorization(first))
        stale = delta("DELTA_STALE", base_version=1)
        stale["additions"][0]["entity"]["page_id"] = "OTHER_PAGE"
        created = create_delta(stale)
        with self.assertRaisesRegex(CandidateError, BASE_VERSION_CONFLICT):
            self._committer().commit(created, *self._authorization(created))
        self.assertEqual(self.repository.current_version("CANDIDATE_TEST"), 2)

    def test_idempotent_replay_and_changed_payload_conflict(self) -> None:
        created = create_delta(delta())
        committer = self._committer()
        first = committer.commit(created, *self._authorization(created))
        replay = committer.commit(created, *self._authorization(created))
        self.assertEqual(first["commit_id"], replay["commit_id"])
        self.assertEqual(replay["idempotency_verdict"], "IDEMPOTENT_REPLAY")
        self.assertEqual(self.repository.current_version("CANDIDATE_TEST"), 2)
        changed = delta()
        changed["rationale_summary"] = "changed payload"
        changed_created = create_delta(changed)
        with self.assertRaisesRegex(CandidateError, DUPLICATE_DELTA_CONFLICT):
            committer.commit(changed_created, *self._authorization(changed_created))

    def test_legal_maturity_transition(self) -> None:
        value = delta("DELTA_MATURITY")
        value["additions"] = []
        value["affected_entities"] = ["MATURITY"]
        value["maturity_transition"] = {"from": "FORMING", "to": "INTENT_ACCEPTED", "authorization": "SHADOW_TEST_ONLY"}
        created = create_delta(value)
        CandidateCommitter(self.repository).commit(created, *self._authorization(created))
        self.assertEqual(self.repository.read("CANDIDATE_TEST")["maturity"], "INTENT_ACCEPTED")

    def test_committed_candidate_version_detects_tampering(self) -> None:
        path = self.root / "CANDIDATE_TEST" / "versions" / "00000001" / "candidate.json"
        original = path.read_text(encoding="utf-8")
        path.write_text(original.replace("合成测试产品", "被篡改"), encoding="utf-8")
        with self.assertRaisesRegex(CandidateError, ARTIFACT_INTEGRITY_VIOLATION):
            self.repository.read("CANDIDATE_TEST", 1)

    def test_failure_injection_leaves_no_partial_version_or_receipt(self) -> None:
        for point in ("after_candidate_staged", "before_candidate_replace", "after_candidate_replace"):
            with self.subTest(point=point):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary) / "shadow" / "candidates"
                    policy = PathWritePolicy.create([root], [Path(temporary) / "protected"])
                    def fail(actual: str) -> None:
                        if actual == point:
                            raise OSError(f"injected:{point}")
                    repository = CandidateRepository(root, policy, fail)
                    repository.create("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
                    created = create_delta(delta())
                    with self.assertRaisesRegex(CandidateError, ATOMIC_COMMIT_FAILED):
                        self._committer(repository).commit(
                            created, *self._authorization(created, repository=repository)
                        )
                    recovered = CandidateRepository(root, policy)
                    self.assertEqual(recovered.list_versions("CANDIDATE_TEST"), [1])
                    self.assertIsNone(recovered.receipt("CANDIDATE_TEST", 2))


if __name__ == "__main__":
    unittest.main()
