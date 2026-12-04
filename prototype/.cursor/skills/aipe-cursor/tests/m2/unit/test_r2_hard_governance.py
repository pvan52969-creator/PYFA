import copy
from pathlib import Path
import sys
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import GuardrailEvaluator

from tests.m2.r2_fixtures import base_facts, candidate, delta, fact, snapshot


class HardGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.candidate = candidate()
        self.evaluator = GuardrailEvaluator()

    def evaluate(self, claims=None, facts=None):
        proposed = delta(self.candidate, claims)
        return self.evaluator.evaluate(self.candidate, proposed, snapshot(self.candidate, facts)).to_dict()

    def assert_block(self, responsibility, claim, authority_fact, reason=None):
        result = self.evaluate([claim], base_facts() + [authority_fact])
        self.assertEqual(result["verdict"], "BLOCK")
        findings = [f for r in result["responsibility_results"] if r["responsibility"] == responsibility for f in r["findings"]]
        self.assertTrue(findings)
        if reason:
            self.assertIn(reason, {f["reason_code"] for f in findings})

    def test_valid_source_passes(self):
        self.assertEqual(self.evaluate()["verdict"], "PASS")

    def test_invalid_source_blocks(self):
        facts = [item for item in base_facts() if item["responsibility"] != "SOURCE"]
        self.assertEqual(self.evaluate(facts=facts)["verdict"], "BLOCK")

    def test_superseded_source_blocks(self):
        facts = base_facts()
        facts[0]["status"] = "SUPERSEDED"
        self.assertEqual(self.evaluate(facts=facts)["verdict"], "BLOCK")

    def test_wrong_reference_type_blocks(self):
        claim = {"responsibility": "REFERENCE", "subject_ref": "REF::1", "entity_type": "ACTION"}
        authority = fact("FACT::REF", "REFERENCE", "REF::1", entity_type="FIELD")
        self.assert_block("REFERENCE", claim, authority, "REFERENCE_ENTITY_TYPE_MISMATCH")

    def test_valid_reference_passes(self):
        claim = {"responsibility": "REFERENCE", "subject_ref": "REF::1", "entity_type": "ACTION", "application_ref": "APP_A"}
        authority = fact("FACT::REF", "REFERENCE", "REF::1", entity_type="ACTION", application_ref="APP_A")
        self.assertEqual(self.evaluate([claim], base_facts() + [authority])["verdict"], "PASS")

    def test_accepted_decision_respected(self):
        claim = {"responsibility": "DECISION", "subject_ref": "DECISION::VALUE", "value": "X"}
        authority = fact("FACT::DECISION_VALUE", "DECISION", "DECISION::VALUE", required_value="X")
        self.assertEqual(self.evaluate([claim], base_facts() + [authority])["verdict"], "PASS")

    def test_accepted_decision_violated(self):
        claim = {"responsibility": "DECISION", "subject_ref": "DECISION::VALUE", "value": "Y"}
        authority = fact("FACT::DECISION_VALUE", "DECISION", "DECISION::VALUE", required_value="X")
        self.assert_block("DECISION", claim, authority, "ACCEPTED_AUTHORITY_VALUE_VIOLATION")

    def test_permission_valid(self):
        claim = {"responsibility": "PERMISSION", "subject_ref": "ACTION::EDIT", "value": "STUDENT"}
        authority = fact("FACT::PERM", "PERMISSION", "ACTION::EDIT", allowed_values=["STUDENT"])
        self.assertEqual(self.evaluate([claim], base_facts() + [authority])["verdict"], "PASS")

    def test_permission_invalid(self):
        claim = {"responsibility": "PERMISSION", "subject_ref": "ACTION::EDIT", "value": "STUDENT"}
        authority = fact("FACT::PERM", "PERMISSION", "ACTION::EDIT", allowed_values=["ADMIN"])
        self.assert_block("PERMISSION", claim, authority, "CLAIM_EXCEEDS_AUTHORIZED_VALUES")

    def test_data_scope_exceeded(self):
        claim = {"responsibility": "DATA_SCOPE", "subject_ref": "OBJECT::APPLICATION", "value": ["SELF", "ALL"]}
        authority = fact("FACT::SCOPE", "DATA_SCOPE", "OBJECT::APPLICATION", allowed_values=["SELF"])
        self.assert_block("DATA_SCOPE", claim, authority)

    def test_data_scope_valid(self):
        claim = {"responsibility": "DATA_SCOPE", "subject_ref": "OBJECT::APPLICATION", "value": ["SELF"]}
        authority = fact("FACT::SCOPE", "DATA_SCOPE", "OBJECT::APPLICATION", allowed_values=["SELF", "DEPARTMENT"])
        self.assertEqual(self.evaluate([claim], base_facts() + [authority])["verdict"], "PASS")

    def test_lifecycle_invalid(self):
        claim = {"responsibility": "LIFECYCLE", "subject_ref": "ACTION::EDIT", "value": "SUBMITTED"}
        authority = fact("FACT::LIFE", "LIFECYCLE", "ACTION::EDIT", allowed_values=["DRAFT"])
        self.assert_block("LIFECYCLE", claim, authority)

    def test_lifecycle_valid(self):
        claim = {"responsibility": "LIFECYCLE", "subject_ref": "ACTION::EDIT", "value": "DRAFT"}
        authority = fact("FACT::LIFE", "LIFECYCLE", "ACTION::EDIT", allowed_values=["DRAFT"])
        self.assertEqual(self.evaluate([claim], base_facts() + [authority])["verdict"], "PASS")

    def test_action_missing_required_input_blocks(self):
        claim = {"responsibility": "ACTION_EXECUTABILITY", "subject_ref": "ACTION::SUBMIT", "required_inputs": ["FIELD::A", "FIELD::B"]}
        authority = fact("FACT::EXEC", "ACTION_EXECUTABILITY", "ACTION::SUBMIT", established_inputs=["FIELD::A"])
        self.assert_block("ACTION_EXECUTABILITY", claim, authority, "ACTION_REQUIRED_INPUT_NOT_ESTABLISHED")

    def test_mutation_without_authority_blocks(self):
        claim = {"responsibility": "ACTION_EXECUTABILITY", "subject_ref": "ACTION::EDIT", "mutation": True}
        authority = fact("FACT::EXEC", "ACTION_EXECUTABILITY", "ACTION::EDIT", mutation_authority=False)
        self.assert_block("ACTION_EXECUTABILITY", claim, authority, "ACTION_MUTATION_AUTHORITY_MISSING")

    def test_product_capability_planned_passes_without_execution_claim(self):
        facts = base_facts()
        facts[2]["capability_status"] = "PLANNED"
        self.assertEqual(self.evaluate(facts=facts)["verdict"], "PASS")

    def test_planned_execution_capability_blocks(self):
        proposed = delta(self.candidate)
        proposed_value = copy.deepcopy(proposed)
        proposed_value.pop("delta_hash")
        proposed_value["capability_dependencies"] = [{"ref_id": "CAP::EXEC", "ref_type": "EXECUTION_CAPABILITY_STATE"}]
        from aipe_vnext_m2.product.contracts import create_delta
        proposed = create_delta(proposed_value)
        facts = [item for item in base_facts() if item["subject_ref"] != "CAP::PRODUCT"]
        facts.append(fact("FACT::CAP_EXEC", "CAPABILITY", "CAP::EXEC", capability_status="PLANNED"))
        result = self.evaluator.evaluate(self.candidate, proposed, snapshot(self.candidate, facts)).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")

    def test_fixture_only_execution_capability_blocks(self):
        claim = {"responsibility": "CAPABILITY", "subject_ref": "CAP::FIXTURE", "capability_view": "EXECUTION"}
        authority = fact("FACT::FIXTURE", "CAPABILITY", "CAP::FIXTURE", capability_status="FIXTURE_ONLY")
        self.assert_block("CAPABILITY", claim, authority, "EXECUTION_CAPABILITY_NOT_AVAILABLE")

    def test_execution_capability_available_passes(self):
        claim = {"responsibility": "CAPABILITY", "subject_ref": "CAP::EXEC", "capability_view": "EXECUTION"}
        authority = fact("FACT::EXEC_AVAILABLE", "CAPABILITY", "CAP::EXEC", capability_status="IMPLEMENTATION_AVAILABLE")
        self.assertEqual(self.evaluate([claim], base_facts() + [authority])["verdict"], "PASS")

    def test_cross_application_unauthorized_blocks(self):
        claim = {"responsibility": "CROSS_APPLICATION", "subject_ref": "PATH::A_B", "source_application_ref": "APP_A", "target_application_ref": "APP_B"}
        authority = fact("FACT::CROSS", "CROSS_APPLICATION", "PATH::A_B", allowed_pairs=[["APP_A", "APP_C"]])
        self.assert_block("CROSS_APPLICATION", claim, authority, "CROSS_APPLICATION_PATH_UNAUTHORIZED")

    def test_cross_application_authorized_passes(self):
        claim = {"responsibility": "CROSS_APPLICATION", "subject_ref": "PATH::A_B", "source_application_ref": "APP_A", "target_application_ref": "APP_B"}
        authority = fact("FACT::CROSS", "CROSS_APPLICATION", "PATH::A_B", allowed_pairs=[["APP_A", "APP_B"]])
        self.assertEqual(self.evaluate([claim], base_facts() + [authority])["verdict"], "PASS")

    def test_candidate_state_hard_constraint(self):
        claim = {"responsibility": "CANDIDATE_STATE", "subject_ref": "DELTA::TYPE", "value": "FORMING"}
        authority = fact("FACT::STATE", "CANDIDATE_STATE", "DELTA::TYPE", allowed_maturities=["DIRECTION_ACCEPTED"])
        self.assert_block("CANDIDATE_STATE", claim, authority)

    def test_active_authority_conflict_has_precedence(self):
        claim = {"responsibility": "PERMISSION", "subject_ref": "ACTION::A", "value": "STUDENT"}
        allow = fact("FACT::ALLOW", "PERMISSION", "ACTION::A", allowed_values=["STUDENT"])
        forbid = fact("FACT::FORBID", "PERMISSION", "ACTION::A", effect="FORBID")
        result = self.evaluate([claim], base_facts() + [allow, forbid])
        self.assertEqual(result["verdict"], "CONFLICT")

    def test_material_missing_authority_requires_decision(self):
        claim = {"responsibility": "DECISION", "subject_ref": "DECISION::MISSING", "material_authority_required": True}
        self.assertEqual(self.evaluate([claim])["verdict"], "REQUIRES_DECISION")


if __name__ == "__main__":
    unittest.main()
