from pathlib import Path
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.packaging.identity import (  # noqa: E402
    protected_baseline_identity,
    tree_identity,
)


class ProtectedIdentityProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "source.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "contract.yaml").write_text("version: 1\n", encoding="utf-8")
        (self.root / "evidence").mkdir()
        (self.root / "evidence/result.json").write_text('{"status":"PASS"}\n', encoding="utf-8")
        (self.root / "runtime.json").write_text('{"mode":"SAFE"}\n', encoding="utf-8")
        (self.root / "run.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def protected(self) -> str:
        return protected_baseline_identity(self.root).tree_hash

    def test_a1_added_pycache_is_excluded(self) -> None:
        before = self.protected()
        cache = self.root / "__pycache__"
        cache.mkdir()
        (cache / "x.pyc").write_bytes(b"one")
        self.assertEqual(before, self.protected())

    def test_a2_modified_pyc_is_excluded(self) -> None:
        cache = self.root / "__pycache__"
        cache.mkdir()
        artifact = cache / "x.pyc"
        artifact.write_bytes(b"one")
        before = self.protected()
        artifact.write_bytes(b"two")
        self.assertEqual(before, self.protected())

    def test_a3_removed_pyc_is_excluded(self) -> None:
        artifact = self.root / "x.pyo"
        artifact.write_bytes(b"one")
        before = self.protected()
        artifact.unlink()
        self.assertEqual(before, self.protected())

    def test_a4_full_filesystem_observation_changes(self) -> None:
        before = tree_identity(self.root).tree_hash
        (self.root / "x.pyc").write_bytes(b"runtime")
        self.assertNotEqual(before, tree_identity(self.root).tree_hash)

    def assert_persistent_change_detected(self, relative: str, replacement: str) -> None:
        before = self.protected()
        (self.root / relative).write_text(replacement, encoding="utf-8")
        self.assertNotEqual(before, self.protected())

    def test_b1_source_mutation_fails(self) -> None:
        self.assert_persistent_change_detected("source.py", "VALUE = 2\n")

    def test_b2_yaml_contract_mutation_fails(self) -> None:
        self.assert_persistent_change_detected("contract.yaml", "version: 2\n")

    def test_b3_accepted_json_evidence_mutation_fails(self) -> None:
        self.assert_persistent_change_detected("evidence/result.json", '{"status":"FAIL"}\n')

    def test_b4_persistent_configuration_mutation_fails(self) -> None:
        self.assert_persistent_change_detected("runtime.json", '{"mode":"UNSAFE"}\n')

    def test_b5_executable_script_mutation_fails(self) -> None:
        self.assert_persistent_change_detected("run.sh", "#!/bin/sh\nexit 1\n")

    def test_c_mixed_source_and_pyc_mutation_fails(self) -> None:
        cache = self.root / "__pycache__"
        cache.mkdir()
        artifact = cache / "source.pyc"
        artifact.write_bytes(b"one")
        before = self.protected()
        artifact.write_bytes(b"two")
        (self.root / "source.py").write_text("VALUE = 2\n", encoding="utf-8")
        self.assertNotEqual(before, self.protected())


if __name__ == "__main__":
    unittest.main()
