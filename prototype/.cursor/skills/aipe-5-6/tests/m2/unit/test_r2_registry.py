from pathlib import Path
import sys
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance.contracts import GuardrailResponsibility
from aipe_vnext_m2.governance.registry import (
    GuardrailDefinition,
    GuardrailRegistry,
    GuardrailRegistryError,
    default_registry,
)


class GuardrailRegistryTests(unittest.TestCase):
    def test_all_responsibilities_registered_once(self):
        registry = default_registry()
        self.assertEqual([item.responsibility for item in registry.ordered()], list(GuardrailResponsibility))

    def test_deterministic_policy_order(self):
        self.assertEqual(default_registry().ordered(), default_registry().ordered())

    def test_duplicate_id_rejected(self):
        definition = GuardrailDefinition("M2-GR-SOURCE", GuardrailResponsibility.SOURCE, "A", "I", "S")
        registry = GuardrailRegistry([definition])
        with self.assertRaises(GuardrailRegistryError):
            registry.register(definition)

    def test_duplicate_responsibility_rejected(self):
        registry = GuardrailRegistry([GuardrailDefinition("M2-GR-SOURCE-A", GuardrailResponsibility.SOURCE, "A", "I", "S")])
        with self.assertRaises(GuardrailRegistryError):
            registry.register(GuardrailDefinition("M2-GR-SOURCE-B", GuardrailResponsibility.SOURCE, "A", "I", "S"))

    def test_unknown_registration_rejected(self):
        with self.assertRaises(GuardrailRegistryError):
            GuardrailRegistry().register(object())

    def test_candidate_family_not_registry_identity(self):
        with self.assertRaises(GuardrailRegistryError):
            GuardrailDefinition("M2-C21-CHECK", GuardrailResponsibility.SOURCE, "A", "I", "S")

    def test_solution_identity_rejected(self):
        with self.assertRaises(GuardrailRegistryError):
            GuardrailDefinition("M2-GR-TOOLBAR", GuardrailResponsibility.SOURCE, "A", "I", "S")


if __name__ == "__main__":
    unittest.main()
