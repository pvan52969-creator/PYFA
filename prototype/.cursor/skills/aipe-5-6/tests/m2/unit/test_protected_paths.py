from pathlib import Path
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE_ROOT = SKILL_ROOT.parent
CURRENT_ROOT = Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")
CANARY_ROOT = Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试")
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.protected_paths import (  # noqa: E402
    PathWritePolicy,
    WriteBoundaryError,
)


class ProtectedPathPolicyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = PathWritePolicy.create([WORKSPACE_ROOT], [CURRENT_ROOT, CANARY_ROOT])

    def test_allows_r0_workspace_target(self) -> None:
        result = self.policy.validate_write_target(WORKSPACE_ROOT / "shadow/evidence/result.json")
        self.assertTrue(result.is_relative_to(WORKSPACE_ROOT.resolve()))

    def test_blocks_installed_current_and_nested_target(self) -> None:
        for target in (CURRENT_ROOT, CURRENT_ROOT / "nested/result.json"):
            with self.subTest(target=target), self.assertRaises(WriteBoundaryError):
                self.policy.validate_write_target(target)

    def test_blocks_real_canary(self) -> None:
        with self.assertRaises(WriteBoundaryError):
            self.policy.validate_write_target(CANARY_ROOT / "aipe-quick/runtime/registry.yaml")

    def test_blocks_relative_traversal(self) -> None:
        with self.assertRaises(WriteBoundaryError):
            self.policy.validate_write_target(Path("../../../outside.txt"), relative_to=WORKSPACE_ROOT / "shadow")

    def test_blocks_symlink_resolution_into_protected_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary)
            allowed = fixture / "allowed"
            protected = fixture / "protected"
            allowed.mkdir()
            protected.mkdir()
            (allowed / "escape").symlink_to(protected, target_is_directory=True)
            policy = PathWritePolicy.create([allowed], [protected])
            with self.assertRaises(WriteBoundaryError):
                policy.validate_write_target(allowed / "escape/payload.txt")


if __name__ == "__main__":
    unittest.main()

