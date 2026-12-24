"""Behaviour tests for the optional, standalone lightweight handoff checker."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from scripts.check_product_handoff import inspect_handoff, main


FORM = """# 交接
## 1. 版本
产品版本： B7
## 2. 范围
示例
## 3. 材料
| 内容 | 来源 | 范围 | 结论 |
| --- | --- | --- | --- |
| PRD | [目标](../定义%20B7.md) | 用户 | 满足 已查目标 |
| 业务模型 | [正文](../定义%20B7.md#关系) | 关系 | 满足 见规则 |
| Demo | 无 | 纯后台 | 不适用 无界面 |
| SRS | [正文](../定义%20B7.md) | 规则 | 满足 有反例 |
| 业务验收 | 本页 §7 | 表头 | 缺口 逐字校对缺样本，产品补 |
| 本交接单 | 本页 | 当前 | 满足 见 §8 |
## 4. 规则
状态不变
## 5. 演示
无页面
## 6. 依赖
样本未到
## 7. 预期
未执行
## 8. 局部范围
只允许规划
"""


class HandoffStructureTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name) / "project"
        self.file = self.root / "docs" / "HANDOFF.md"
        self.file.parent.mkdir(parents=True)
        self.spec = self.root / "定义 B7.md"
        self.spec.write_text("fixture", encoding="utf-8")
        self.file.write_text(FORM, encoding="utf-8")

    def check(self, text, expected="B7"):
        self.file.write_text(text, encoding="utf-8")
        return inspect_handoff(self.file, self.root, expected)[0]

    def test_partial_evidence_keeps_actual_scope(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        issues, status = inspect_handoff(self.file, self.root, "B7")
        self.assertEqual([], issues)
        self.assertEqual("缺口", status["业务验收"])
        self.assertEqual("不适用", status["Demo"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_missing_or_wrong_product_version(self):
        for version in ("", "待核实", "B6", "B7\n产品版本： B8"):
            with self.subTest(version=version):
                self.assertTrue(self.check(FORM.replace("产品版本： B7", "产品版本： " + version)))

    def test_missing_duplicate_or_empty_section_fails(self):
        for doc in (FORM.replace("## 5.", "### 5."), FORM + "## 8. 新增\n多余",
                    FORM.replace("状态不变", ""), FORM.replace("状态不变", "【待填】")):
            self.assertTrue(self.check(doc))

    def test_no_silent_omission_or_invalid_scope(self):
        for doc in (FORM.replace("| PRD |", "| Demo |"), FORM.replace("满足 有反例", "满足"),
                    FORM.replace("不适用 无界面", "不适用"), FORM.replace("缺口 逐字校对缺样本，产品补", "略"),
                    FORM.replace("[目标](../定义%20B7.md)", "尚无资料")):
            self.assertTrue(self.check(doc))

    def test_broken_links_flagged_in_any_section(self):
        self.assertTrue(self.check(FORM + "\n[空]()"))
        self.assertTrue(self.check(FORM + "\n[另附](missing.md)"))
        self.assertTrue(self.check(FORM + "\n[样本](../)"))
        self.assertFalse(self.check(FORM + "\n[本节](#预期)"))

    def test_no_network_or_absolute_or_external_path(self):
        outside = self.root.parent / "outside.md"
        outside.write_text("restricted", encoding="utf-8")
        (self.root / "via-link.md").symlink_to(outside)
        for target in ("https://example.invalid/sample", "//server", "../via-link.md", str(self.spec),
                       "../../outside.md", "%2e%2e/%2e%2e/outside.md", "%00", "%ff", "file:///tmp"):
            with self.subTest(path=target):
                self.assertTrue(self.check(FORM + f"\n[link]({target})"))

    def test_comments_and_examples_cannot_stand_in_for_material(self):
        self.assertFalse(self.check(FORM + "\n<!-- [样本](missing) -->\n```md\n## 3. 示例\n```\n"))
        self.assertTrue(self.check("<!--" + FORM + "-->"))
        self.assertTrue(self.check("```md\n" + FORM + "```\n"))

    def test_exit_codes_and_scope(self):
        args = [str(self.file), "--root", str(self.root)]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(0, main(args))
            self.assertEqual(1, main(args + ["--expected-version", "B6"]))
            self.assertEqual(1, main([str(self.root.parent), "--root", str(self.root)]))
            self.assertEqual(1, main(["missing", "--root", str(self.root)]))
            with self.assertRaises(SystemExit) as error:
                main([str(self.file)])
            self.assertEqual(2, error.exception.code)


if __name__ == "__main__":
    unittest.main()
