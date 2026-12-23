from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.qualification.custody_paths import CustodyPathRejected, safe_destination


class HistoricalWriteBoundaryTests(unittest.TestCase):
    def test_destination_inside_current_workspace_is_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            workspace = Path(raw).resolve()
            self.assertEqual(
                safe_destination(workspace, workspace / "evidence" / "result.json"),
                workspace / "evidence" / "result.json",
            )

    def test_parent_and_sibling_destinations_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            workspace = Path(raw).resolve() / "corrective-02"
            workspace.mkdir()
            for candidate in (workspace.parent / "historical.json", workspace / ".." / "sibling.json"):
                with self.subTest(candidate=candidate):
                    with self.assertRaisesRegex(CustodyPathRejected, "DESTINATION_OUTSIDE"):
                        safe_destination(workspace, candidate)

    def test_symlink_escape_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw).resolve()
            workspace = base / "corrective-02"
            outside = base / "historical"
            workspace.mkdir()
            outside.mkdir()
            (workspace / "escape").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(CustodyPathRejected):
                safe_destination(workspace, workspace / "escape" / "result.json")


if __name__ == "__main__":
    unittest.main()
