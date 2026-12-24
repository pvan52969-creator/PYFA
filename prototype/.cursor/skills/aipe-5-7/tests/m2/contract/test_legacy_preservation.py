import hashlib
import os
from pathlib import Path
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
CURRENT_ROOT = Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")
BASELINE_HASH = "6fd12d89719ed0c77eed893ca9ba138f4a07a95803b54b577cd35b54cd86855b"


def entry_digest(path: Path) -> tuple:
    if path.is_symlink():
        return "L", hashlib.sha256(os.readlink(path).encode("utf-8")).hexdigest()
    return "F", hashlib.sha256(path.read_bytes()).hexdigest()


class LegacyPreservationContractTest(unittest.TestCase):
    def test_all_legacy_paths_remain_byte_identical(self) -> None:
        checked = 0
        for current in sorted(CURRENT_ROOT.rglob("*")):
            if not (current.is_file() or current.is_symlink()):
                continue
            relative = current.relative_to(CURRENT_ROOT)
            copied = SKILL_ROOT / relative
            self.assertTrue(copied.exists() or copied.is_symlink(), f"Missing legacy path: {relative}")
            self.assertEqual(entry_digest(copied), entry_digest(current), str(relative))
            checked += 1
        self.assertEqual(checked, 418)

    def test_baseline_hash_is_frozen_in_evidence(self) -> None:
        evidence = SKILL_ROOT.parent / "evidence/baseline-copy.json"
        self.assertIn(BASELINE_HASH, evidence.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
