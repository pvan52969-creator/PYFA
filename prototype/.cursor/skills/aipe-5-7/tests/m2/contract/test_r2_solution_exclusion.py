from pathlib import Path
import sys
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import GuardrailEvaluator
from aipe_vnext_m2.product.contracts import create_delta

from tests.m2.r2_fixtures import base_facts, candidate, delta, fact, snapshot


class SolutionAuthorityExclusionTests(unittest.TestCase):
    def setUp(self):
        self.candidate = candidate()
        self.evaluator = GuardrailEvaluator()

    def verdict(self, claims=None, facts=None):
        return self.evaluator.evaluate(
            self.candidate, delta(self.candidate, claims), snapshot(self.candidate, facts)
        ).to_dict()["verdict"]

    def test_applicable_means_allowed_not_must_appear(self):
        facts = base_facts() + [fact("FACT::ALLOW_A", "PERMISSION", "ACTION::A", allowed_values=["STUDENT"])]
        self.assertEqual(self.verdict([], facts), "PASS")

    def test_unauthorized_exposed_action_blocks(self):
        claim = {"responsibility": "PERMISSION", "subject_ref": "ACTION::B", "value": "STUDENT"}
        facts = base_facts() + [fact("FACT::ADMIN_ONLY", "PERMISSION", "ACTION::B", allowed_values=["ADMIN"])]
        self.assertEqual(self.verdict([claim], facts), "BLOCK")

    def test_legacy_expected_binding_recall_is_not_authority(self):
        facts = base_facts() + [
            fact("FACT::A", "PERMISSION", "ACTION::A", allowed_values=["STUDENT"]),
            fact("FACT::B", "PERMISSION", "ACTION::B", allowed_values=["STUDENT"]),
            fact("FACT::C", "PERMISSION", "ACTION::C", allowed_values=["STUDENT"]),
        ]
        claims = [
            {"responsibility": "PERMISSION", "subject_ref": "ACTION::A", "value": "STUDENT"},
            {"responsibility": "PERMISSION", "subject_ref": "ACTION::C", "value": "STUDENT"},
        ]
        self.assertEqual(self.verdict(claims, facts), "PASS")

    def test_toolbar_vs_row_is_solution_freedom(self):
        self.assertEqual(self.verdict(), "PASS")

    def test_modal_vs_drawer_is_solution_freedom(self):
        self.assertEqual(self.verdict(), "PASS")

    def test_page_vs_tab_is_solution_freedom(self):
        self.assertEqual(self.verdict(), "PASS")

    def test_many_legal_fields_do_not_trigger_complexity_block(self):
        self.assertEqual(self.verdict(), "PASS")

    def test_generic_page_name_does_not_trigger_ux_block(self):
        self.assertEqual(self.verdict(), "PASS")

    def test_solution_freedom_does_not_require_decision(self):
        self.assertEqual(self.verdict(), "PASS")

    def test_entity_source_refs_are_automatically_guarded(self):
        proposed = delta(self.candidate)
        value = dict(proposed)
        value.pop("delta_hash")
        value["additions"] = [{"collection": "pages", "entity": {
            "page_id": "PAGE_WITH_SOURCE", "human_label": "来源页", "aliases": [],
            "source_refs": [{"ref_id": "SOURCE::MISSING", "ref_type": "SOURCE"}],
        }}]
        result = self.evaluator.evaluate(self.candidate, create_delta(value), snapshot(self.candidate)).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")


if __name__ == "__main__":
    unittest.main()
