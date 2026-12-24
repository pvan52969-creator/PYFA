from __future__ import annotations

import inspect
import sys
import unittest
from pathlib import Path

from aipe_vnext_m2.convergence import ConvergenceMode, issue_convergence_context


class Python39NativeCompatibilityTests(unittest.TestCase):
    def test_native_class_groups_preserve_complete_modules_without_duplicates(self):
        from aipe_vnext_m2.qualification.native import TEST_GROUPS

        def identities(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    yield from identities(item)
                else:
                    yield item.id()

        for prefix, module in (
            ("PROGRESSION_POLICY", "tests.m2.test_progression_policy"),
            ("AUDITABLE_HUMAN_DECISION", "tests.m2.test_human_decision_authority"),
        ):
            expected = list(identities(unittest.defaultTestLoader.loadTestsFromName(module)))
            actual = []
            for name, targets in TEST_GROUPS.items():
                if name.startswith(prefix):
                    for target in targets:
                        actual.extend(identities(unittest.defaultTestLoader.loadTestsFromName(target)))
            self.assertTrue(expected)
            self.assertEqual(len(actual), len(set(actual)))
            self.assertCountEqual(expected, actual)

    def test_production_interpreter_is_exact_supported_runtime(self):
        self.assertEqual((3, 9, 6), sys.version_info[:3])

    def test_convergence_dataclass_uses_no_python310_slots_parameter(self):
        module_path = Path(inspect.getfile(issue_convergence_context)).resolve()
        self.assertNotIn("slots=True", module_path.read_text(encoding="utf-8"))

    def test_quick_and_normal_inventory_remains_unchanged(self):
        self.assertEqual(["QUICK", "NORMAL"], [item.value for item in ConvergenceMode])

    def test_native_policy_uses_runtime_owned_exact_binding(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / "policies/m2/r9-python39-native-qualification-v2.yaml").read_text(encoding="utf-8")
        for marker in (
            "caller_receipt_json_supported: false",
            "executable_tree_hash_exact: true",
            "executable_binary_sha256_binding: true",
            "fail_closed_on_missing_or_mismatch: true",
        ):
            self.assertIn(marker, source)


if __name__ == "__main__":
    unittest.main()
