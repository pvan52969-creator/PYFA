"""Run with python3 -B scripts/test_check_rules.py; all fixtures are temporary."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec

from check_rules import check


class RuleScanTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.prd = self.root / "PRD.md"
        self.prd.write_text("问卷整表发放。\n", encoding="utf-8")
        self.plan = {"files": ["PRD.md"], "rules": [
            {"id": "R05", "current": [{"file": "PRD.md", "text": "问卷整表发放"}],
             "old": ["允许分年级先发", "整表发放限制不得带入生产"]}]}

    def scan(self):
        return check(self.root, self.plan)

    def test_control(self):
        self.assertEqual(self.scan()["status"], "no_literal_gap")

    def test_old_tail_despite_new_body(self):
        self.prd.write_text("问卷整表发放。\n## 说明\n整表发放限制不得\n带入生产。", encoding="utf-8")
        result = self.scan()
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["evidence"][1]["locations"], ["L3-L4"])
        self.assertEqual(result["evidence"][1]["index"], 2)

    def test_missing_current(self):
        self.prd.write_text("问卷配置。", encoding="utf-8")
        self.assertEqual(self.scan()["evidence"][0]["kind"], "current_missing")

    def test_history_is_an_observation(self):
        (self.root / "log.md").write_text("历史，已由 R05 替代。允许分年级先发。", encoding="utf-8")
        self.plan["files"].append("log.md")
        row = self.scan()["evidence"][1]
        self.assertEqual((row["kind"], row["file"]), ("review_old", "log.md"))

    def test_duplicate_rule(self):
        self.plan["rules"] *= 2
        with self.assertRaises(ValueError):
            self.scan()

    def test_external_link_rejected(self):
        with tempfile.TemporaryDirectory() as ext:
            target = Path(ext) / "outside.md"
            target.write_text("out", encoding="utf-8")
            (self.root / "link.md").symlink_to(target)
            self.plan["files"].append("link.md")
            with self.assertRaises(ValueError):
                self.scan()

    def test_input_failure_not_clean(self):
        self.plan["files"].append("absent.md")
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("check_rules.py")),
               "-", "--root", str(self.root)]
        result = subprocess.run(cmd, input=json.dumps(self.plan), capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)

    @unittest.skipUnless(find_spec("openpyxl"), "XLSX support requires openpyxl")
    def test_zero_and_missing_are_distinct(self):
        from openpyxl import Workbook
        book = Workbook()
        sheet = book.active
        sheet.title = "考核"
        sheet["F9"] = "主管全部未交计 0 分"
        sheet["F10"] = "全部未交保留待补评"
        book.save(self.root / "list.xlsx")
        book.close()
        self.plan["files"].append("list.xlsx")
        self.plan["rules"].append({"id": "10B-04", "current": [
            {"file": "list.xlsx", "at": "考核!F9", "text": "全部未交保留待补评"}],
            "old": ["主管全部未交计０分"]})
        rows = self.scan()["evidence"]
        self.assertEqual(rows[-2]["kind"], "current_missing")
        self.assertEqual(rows[-1]["locations"], ["考核!F9"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
