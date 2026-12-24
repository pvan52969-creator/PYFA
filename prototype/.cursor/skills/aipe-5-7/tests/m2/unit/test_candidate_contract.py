from __future__ import annotations

from pathlib import Path
import sys
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.product.contracts import CandidateMaturity, create_candidate, create_delta
from aipe_vnext_m2.product.errors import CandidateError, INVALID_DELTA, INVALID_MATURITY_TRANSITION
from tests.m2.product_fixtures import candidate_content, delta


class CandidateContractTest(unittest.TestCase):
    def test_create_normalizes_identity_and_exposes_exactly_four_states(self) -> None:
        candidate = create_candidate("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
        self.assertEqual(candidate["roles"]["STUDENT"]["human_label"], "学生")
        self.assertEqual(len(CandidateMaturity), 4)
        self.assertEqual(candidate["maturity"], "FORMING")

    def test_alias_collision_rejected(self) -> None:
        content = candidate_content()
        content["roles"].append({"role_id": "LEARNER", "human_label": "Learner", "aliases": ["学生"], "source_refs": []})
        with self.assertRaisesRegex(CandidateError, INVALID_DELTA):
            create_candidate("CANDIDATE_TEST", {}, content)

    def test_noncanonical_human_machine_id_rejected(self) -> None:
        content = candidate_content()
        content["roles"].append({"role_id": "学生", "human_label": "学生", "aliases": [], "source_refs": []})
        with self.assertRaisesRegex(CandidateError, INVALID_DELTA):
            create_candidate("CANDIDATE_TEST", {}, content)

    def test_illegal_maturity_transition_rejected(self) -> None:
        value = delta()
        value["maturity_transition"] = {"from": "FORMING", "to": "FULL_PRODUCT_CANDIDATE", "authorization": "SHADOW_TEST_ONLY"}
        with self.assertRaisesRegex(CandidateError, INVALID_MATURITY_TRANSITION):
            create_delta(value)

    def test_no_sensitive_payload(self) -> None:
        value = delta()
        value["scope"]["api_key"] = "forbidden"
        with self.assertRaisesRegex(CandidateError, INVALID_DELTA):
            create_delta(value)

    def test_candidate_nested_sensitive_payload_is_rejected(self) -> None:
        content = candidate_content()
        content["scope"] = {"nested": [{"AccessToken": "forbidden"}]}
        with self.assertRaisesRegex(CandidateError, INVALID_DELTA):
            create_candidate("CANDIDATE_TEST", {}, content)


if __name__ == "__main__":
    unittest.main()
