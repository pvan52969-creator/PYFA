from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import GuardrailEvaluator
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository
from aipe_vnext_m2.product.errors import CandidateError, GUARDRAIL_NOT_PASS

from tests.m2.r2_fixtures import base_facts, candidate, delta, fact, snapshot


class GuardrailCommitIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        root = Path(self.temporary.name) / "shadow"
        self.repository = CandidateRepository(root, PathWritePolicy.create([root], [Path(self.temporary.name) / "protected"]))
        base = candidate()
        content = {key: base[key] for key in (
            "intent", "scope", "roles", "business_objects", "capabilities", "journeys", "workflows",
            "lifecycles", "permissions", "data_scopes", "applications", "navigation", "pages",
            "page_responsibilities", "actions", "fields", "exceptions", "solution_choices", "decisions",
            "assumptions", "prototype_refs", "finding_refs", "traceability_refs", "product_capability_refs",
            "execution_capability_refs",
        )}
        self.base = self.repository.create(base["candidate_id"], {"fixture": True}, content)

    def tearDown(self):
        self.temporary.cleanup()

    def test_pass_only_commits(self):
        proposed = delta(self.base)
        authority = snapshot(self.base)
        verdict = GuardrailEvaluator().evaluate(self.base, proposed, authority).to_dict()
        receipt = CandidateCommitter(self.repository).commit(proposed, verdict, authority)
        self.assertEqual(receipt["candidate_version"], 2)
        self.assertEqual(self.repository.read(self.base["candidate_id"])["candidate_version"], 2)

    def test_block_is_rejected_and_candidate_unchanged(self):
        claim = {"responsibility": "PERMISSION", "subject_ref": "ACTION::ADMIN", "value": "STUDENT"}
        proposed = delta(self.base, [claim])
        facts = base_facts() + [fact("FACT::ADMIN", "PERMISSION", "ACTION::ADMIN", allowed_values=["ADMIN"])]
        authority = snapshot(self.base, facts)
        verdict = GuardrailEvaluator().evaluate(self.base, proposed, authority).to_dict()
        self.assertEqual(verdict["verdict"], "BLOCK")
        with self.assertRaises(CandidateError) as caught:
            CandidateCommitter(self.repository).commit(proposed, verdict, authority)
        self.assertEqual(caught.exception.code, GUARDRAIL_NOT_PASS)
        self.assertEqual(self.repository.read(self.base["candidate_id"])["candidate_version"], 1)


if __name__ == "__main__":
    unittest.main()
