from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy  # noqa: E402
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository  # noqa: E402
from aipe_vnext_m2.product.contracts import CandidateMaturity, create_delta  # noqa: E402
from aipe_vnext_m2.product.errors import CandidateError, CANDIDATE_NOT_FOUND  # noqa: E402
from tests.m2.product_fixtures import authorization_for, candidate_content, delta  # noqa: E402


class CandidatePropertyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name) / "shadow"
        self.repository = CandidateRepository(root, PathWritePolicy.create([root], [Path(self.temporary.name) / "protected"]))
        self.repository.create("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_all_legal_transitions_and_lineage_receipt_properties(self) -> None:
        transitions = [
            ("FORMING", "INTENT_ACCEPTED"),
            ("INTENT_ACCEPTED", "DIRECTION_ACCEPTED"),
            ("DIRECTION_ACCEPTED", "FULL_PRODUCT_CANDIDATE"),
        ]
        committer = CandidateCommitter(self.repository)
        for index, (source, target) in enumerate(transitions, start=1):
            value = delta(f"DELTA_MATURITY_{index}", base_version=index)
            value["additions"] = []
            value["maturity_transition"] = {"from": source, "to": target, "authorization": "SHADOW_TEST_ONLY"}
            created = create_delta(value)
            base = self.repository.read("CANDIDATE_TEST", index)
            committer.commit(created, *authorization_for(base, created))
        self.assertEqual(self.repository.read("CANDIDATE_TEST")["maturity"], "FULL_PRODUCT_CANDIDATE")
        self.assertEqual({item.value for item in CandidateMaturity}, {
            "FORMING", "INTENT_ACCEPTED", "DIRECTION_ACCEPTED", "FULL_PRODUCT_CANDIDATE"
        })
        for version in self.repository.list_versions("CANDIDATE_TEST"):
            lineage = self.repository.lineage("CANDIDATE_TEST", version)
            if version == 1:
                self.assertIsNone(lineage["previous_version"])
                self.assertIsNone(self.repository.receipt("CANDIDATE_TEST", version))
            else:
                self.assertEqual(lineage["previous_version"], version - 1)
                self.assertIsNotNone(self.repository.receipt("CANDIDATE_TEST", version))

    def test_delta_base_version_must_exist(self) -> None:
        with self.assertRaisesRegex(CandidateError, CANDIDATE_NOT_FOUND):
            self.repository.submit_delta(delta("DELTA_MISSING_BASE", base_version=99))


if __name__ == "__main__":
    unittest.main()
