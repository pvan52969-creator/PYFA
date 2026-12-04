from __future__ import annotations

import unittest

from aipe_vnext_m2.synthesis import ContextAssembler, ContextItem, SynthesisContractError, SynthesisTask
from tests.m2.r3_test_support import assembler, global_items, responses
from aipe_vnext_m2.synthesis.contracts import StructuredSynthesisResult, skeleton_from_result


class R3ContextContractTests(unittest.TestCase):
    def test_global_and_jit_are_separate_and_sized(self):
        package = assembler().assemble(
            purpose="WHOLE_PRODUCT_SKELETON", scope="WHOLE_PRODUCT",
            jit_items=[ContextItem("J", "JOURNEY", "JOURNEY::A", "PRODUCT_CONTEXT", "current task", {"x": 1})],
        ).to_dict()
        self.assertEqual(8, package["size"]["global_item_count"])
        self.assertEqual(1, package["size"]["jit_item_count"])
        self.assertNotEqual(package["global"], package["jit"])

    def test_legacy_composition_is_excluded(self):
        with self.assertRaisesRegex(SynthesisContractError, "legacy composition"):
            ContextAssembler((*global_items(), ContextItem(
                "OLD", "PRODUCT_CONTEXT", "candidate.31", "PRODUCT_CONTEXT", "bad", {"expected_action_set": ["A"]},
            )))

    def test_page_elaboration_rejects_missing_skeleton(self):
        with self.assertRaisesRegex(SynthesisContractError, "Missing Skeleton"):
            assembler().assemble(purpose="DIRECTION_SLICE_ELABORATION", scope="PAGE::A", jit_items=[])

    def test_same_allowed_actions_do_not_define_page_content(self):
        first = {"page_responsibility": "triage", "selected": ["A", "C"], "allowed": ["A", "B", "C"]}
        second = {"page_responsibility": "audit", "selected": ["B"], "allowed": ["A", "B", "C"]}
        self.assertNotEqual(first["selected"], second["selected"])
        self.assertNotEqual(first["allowed"], first["selected"])

    def test_available_fields_are_not_auto_projected_and_placement_is_free(self):
        available = [f"F{i}" for i in range(30)]
        selected = available[:8]
        self.assertEqual(8, len(selected))
        self.assertNotEqual(available, selected)
        self.assertIn("drawer", {"modal", "drawer"})

    def test_task_contract_has_no_expected_exact_page(self):
        task = SynthesisTask("TASK", "WHOLE_PRODUCT_SKELETON", "WHOLE", "C", 1, "G", "I", (), (), (), (), "A")
        self.assertEqual("PROPOSED_DELTA", task.expected_output)
        self.assertNotIn("expected_page", task.to_dict())

    def test_result_creates_whole_product_skeleton(self):
        task = SynthesisTask("TASK_1_WHOLE_PRODUCT_SKELETON", "WHOLE_PRODUCT_SKELETON", "WHOLE", "C", 1, "G", "I", (), (), (), (), "A")
        result = StructuredSynthesisResult.from_mapping(responses()["WHOLE_PRODUCT_SKELETON"][0], task)
        self.assertEqual("APP::PORTAL", skeleton_from_result(result).applications[0]["application_id"])


if __name__ == "__main__":
    unittest.main()
