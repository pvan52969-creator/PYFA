from pathlib import Path
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.boundaries import (  # noqa: E402
    scan_import_boundaries,
    validate_ownership_manifest,
)


class ImportBoundaryContractTest(unittest.TestCase):
    def test_m2_namespace_imports_and_current_tree_has_no_violation(self) -> None:
        import aipe_vnext_m2

        self.assertEqual(aipe_vnext_m2.DEVELOPMENT_IDENTITY, "M2_R0_FOUNDATION_DEV")
        self.assertEqual(scan_import_boundaries(SKILL_ROOT), [])

    def test_ownership_manifest_declares_r0_responsibilities(self) -> None:
        manifest = validate_ownership_manifest(
            SKILL_ROOT / "policies/m2/responsibility-ownership-v1.yaml"
        )
        self.assertEqual(manifest["scope"], "R0_FOUNDATION_ONLY")

    def test_reverse_and_forbidden_imports_are_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            m1 = root / "scripts/lib/aipe_vnext_m1"
            m2_kernel = root / "scripts/lib/aipe_vnext_m2/kernel"
            m2_other = root / "scripts/lib/aipe_vnext_m2/other"
            m1.mkdir(parents=True)
            m2_kernel.mkdir(parents=True)
            m2_other.mkdir(parents=True)
            (m1 / "bad.py").write_text("import aipe_vnext_m2\n", encoding="utf-8")
            (m2_kernel / "bad.py").write_text("import aipe_vnext_m2.synthesis\n", encoding="utf-8")
            (m2_other / "bad.py").write_text("import aipe_vnext_m1.runtime\n", encoding="utf-8")
            rules = {violation.rule for violation in scan_import_boundaries(root)}
            self.assertEqual(
                rules,
                {
                    "M1_MUST_NOT_IMPORT_M2",
                    "M2_READS_M1_ONLY_THROUGH_FACADE",
                    "KERNEL_FORBIDDEN_LAYER_IMPORT",
                },
            )


if __name__ == "__main__":
    unittest.main()

