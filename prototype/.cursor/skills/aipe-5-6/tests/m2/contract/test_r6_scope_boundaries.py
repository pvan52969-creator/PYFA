import copy
import unittest

from aipe_vnext_m2.prototype import PrototypeContractError, build_prototype_context, create_shadow_binding, validate_shadow_binding
from tests.m2.r6_fixtures import inputs


class R6ScopeBoundaryTests(unittest.TestCase):
    def test_r4_1_is_excluded_before_context_build(self):
        value = inputs(); value["source_paths"] = ["implementation/M2-R4.1-CRITIC-GUIDED-REVISION-v0.1/shadow"]
        with self.assertRaisesRegex(PrototypeContractError, "R4_1_EXPERIMENTAL_INPUT_FORBIDDEN"):
            build_prototype_context(**value)

    def test_r4_and_r5_remain_review_context(self):
        context = build_prototype_context(**inputs())
        self.assertEqual(context["review_context"]["r4"]["authority_class"], "NON_AUTHORITATIVE_REVIEW_CONTEXT")
        self.assertEqual(context["review_context"]["r5"]["authority_class"], "NON_AUTHORITATIVE_REVIEW_CONTEXT")
        self.assertFalse(context["boundaries"]["accepted_decision_creation_allowed"])

    def test_shadow_binding_cannot_be_activated(self):
        binding = create_shadow_binding(candidate_ref={"candidate_hash": "h"}, decision_refs=["D"], review_context_refs=["R4"], prototype_run_id="RUN", manifest_hash="m", reconciliation_hash="r", r6_tree_hash="tree")
        binding["activation"] = "ACTIVE"
        from aipe_vnext_m2.prototype.contracts import canonical_hash
        binding.pop("binding_hash"); binding["binding_hash"] = canonical_hash(binding)
        with self.assertRaisesRegex(PrototypeContractError, "CANNOT_ACTIVATE"):
            validate_shadow_binding(binding, current_r6_tree_hash="tree")

    def test_context_build_does_not_mutate_inputs(self):
        value = inputs(); before = copy.deepcopy(value)
        build_prototype_context(**value)
        self.assertEqual(value, before)


if __name__ == "__main__":
    unittest.main()
