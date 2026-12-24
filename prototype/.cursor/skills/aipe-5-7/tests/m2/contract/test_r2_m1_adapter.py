from pathlib import Path
import sys
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.compatibility.m1_guardrail import M1HardGovernanceAdapter


class M1HardGovernanceAdapterTests(unittest.TestCase):
    def setUp(self):
        self.adapter = M1HardGovernanceAdapter()

    def test_c21_hard_execution_subset(self):
        path = {
            "application_ref": "APP", "page_ref": "PAGE", "action_ref": "ACTION", "ui_scope": "PAGE_TOOLBAR",
            "trigger_context": {"role": "STUDENT"}, "execution_mode": "READ_ONLY_HANDLER", "effect_type": "READ_ONLY",
        }
        self.assertEqual(self.adapter.c21_execution_authority(path, [])["status"], "PASS")

    def test_c21_mutation_authority_violation(self):
        path = {
            "application_ref": "APP", "page_ref": "PAGE", "action_ref": "ACTION", "ui_scope": "PAGE_TOOLBAR",
            "trigger_context": {"role": "STUDENT"}, "execution_mode": "DIRECT_STATE_TRANSITION",
            "effect_type": "STATE_TRANSITION", "result_state": "SUBMITTED",
        }
        self.assertEqual(self.adapter.c21_execution_authority(path, [])["status"], "BLOCK")

    def test_c22_target_scope_subset(self):
        row = {
            "action_ref": "ACTION", "target_scope": "SINGLE_RECORD", "record_cardinality": "ONE",
            "current_record_required": True, "target_business_object_ref": "OBJECT",
            "required_context": {"record_identity": "REQUIRED"}, "ui_scope": "ROW_SCOPED",
        }
        self.assertEqual(self.adapter.c22_scope_and_trigger(row)["status"], "PASS")

    def test_c23_runtime_applicability_is_allowed(self):
        action = {
            "action_ref": "ACTION", "target_scope": "SINGLE_RECORD", "applicability_contract_ref": "APP::ACTION",
            "role_rule": "EXPLICIT", "applicable_role_refs": ["STUDENT"],
            "permission_rule": "NO_ADDITIONAL_PERMISSION", "state_rule": "ANY_VISIBLE_RECORD_STATE",
            "variant_rule": "ALL_RECORD_VARIANTS", "data_scope_rule": "INHERIT_RECORD_VISIBILITY_SCOPE",
            "visibility_rule": "RESOLVE_FROM_CONTEXT", "precondition_rule": "NO_PRECONDITION", "preconditions": [],
        }
        context = {"record_id": "1", "business_object_ref": "OBJECT", "current_user_role": "STUDENT",
                   "current_user_permissions": [], "application_ref": "APP", "page_ref": "PAGE"}
        result = self.adapter.c23_allowed(action, context)
        self.assertEqual(result["semantic"], "APPLICABLE_EQUALS_ALLOWED")
        self.assertEqual(result["runtime_applicability"]["decision"], "VISIBLE")

    def test_c30_role_tokens_are_atomic(self):
        result = self.adapter.c30_role_reference_collection(["REVIEW_EXPERT"], ["REVIEW_EXPERT"])
        self.assertEqual(result["verdict"], "VALID_ROLE_SET")
        self.assertEqual(result["canonical_roles"], ["REVIEW_EXPERT"])


if __name__ == "__main__":
    unittest.main()
