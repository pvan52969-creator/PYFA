"""Observable body preservation checks, without importing the AIPE Runtime."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/check_coding_documents.py"
spec = importlib.util.spec_from_file_location("coding_document_checker", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

PRD = "# Product\n## Scope\nCreate tasks.\n"
SRS = "# Requirements\n## Rules\nDirectory unavailable permits an unassigned draft.\n## Open\nG01 remains unresolved: service contract missing.\n"
CHECKS = [
    {"id": "BR01", "document": "srs", "heading": "Rules",
     "text": "Directory unavailable permits an unassigned draft."},
    {"id": "G01", "document": "srs", "heading": "Open", "kind": "unresolved",
     "text": "G01 remains unresolved: service contract missing."},
]


class CodingDocumentTests(unittest.TestCase):
    def test_valid_body_keeps_unresolved_and_never_claims_readiness(self):
        result = checker.check_documents(PRD, SRS, CHECKS)
        self.assertEqual("NO_MECHANICAL_GAPS", result["status"])
        self.assertEqual([{"id": "G01", "preserved": True}], result["unresolved_items"])
        self.assertNotIn("build_authorized", result)
        self.assertNotIn("gate", result)

    def test_removed_body_is_not_rescued_by_intact_json_appendix(self):
        broken = SRS.replace(CHECKS[0]["text"], "")
        broken += "\n## Source appendix\n```json\n" + json.dumps(CHECKS) + "\n```\n"
        result = checker.check_documents(PRD, broken, CHECKS)
        self.assertEqual("BODY_TEXT_MISSING_OR_CHANGED", result["findings"][0]["code"])

    def test_code_or_comment_in_target_section_does_not_count(self):
        for replacement in ("```text\n" + CHECKS[0]["text"] + "\n```",
                            "<!-- " + CHECKS[0]["text"] + " -->",
                            "    " + CHECKS[0]["text"]):
            with self.subTest(replacement=replacement):
                result = checker.check_documents(PRD, SRS.replace(CHECKS[0]["text"], replacement), CHECKS)
                self.assertEqual("GAPS", result["status"])

    def test_changed_meaning_with_same_id_is_not_preserved(self):
        changed = SRS.replace("permits an unassigned draft", "requires an assigned owner")
        self.assertEqual("GAPS", checker.check_documents(PRD, changed, CHECKS)["status"])

    def test_child_heading_alone_cannot_preserve_rule_or_unresolved(self):
        for check in CHECKS:
            with self.subTest(identity=check["id"]):
                changed = SRS.replace(check["text"], "### " + check["text"])
                result = checker.check_documents(PRD, changed, CHECKS)
                self.assertEqual("GAPS", result["status"])
                if check.get("kind") == "unresolved":
                    self.assertEqual(False, result["unresolved_items"][0]["preserved"])

    def test_child_section_prose_still_counts(self):
        changed = SRS.replace(CHECKS[0]["text"], "### Detail\n" + CHECKS[0]["text"])
        self.assertEqual("NO_MECHANICAL_GAPS", checker.check_documents(PRD, changed, CHECKS)["status"])

    def test_literal_comment_in_code_does_not_consume_following_body(self):
        for block in ("```html\n<!--\n```\n", "~~~html\n<!--\n~~~\n", "    <!--\n"):
            with self.subTest(block=block):
                self.assertEqual("NO_MECHANICAL_GAPS",
                    checker.check_documents(PRD, block + SRS, CHECKS)["status"])

    def test_fence_inside_comment_does_not_hide_following_body(self):
        changed = "<!--\n```\n-->\n" + SRS
        self.assertEqual("NO_MECHANICAL_GAPS", checker.check_documents(PRD, changed, CHECKS)["status"])

    def test_multiline_comments_and_unclosed_comments_do_not_count(self):
        for replacement in ("<!--\n" + CHECKS[0]["text"] + "\n-->",
                            "<!--\n" + CHECKS[0]["text"]):
            with self.subTest(replacement=replacement):
                self.assertEqual("GAPS", checker.check_documents(PRD,
                    SRS.replace(CHECKS[0]["text"], replacement), CHECKS)["status"])

    def test_inline_comment_does_not_join_separate_words(self):
        changed = SRS.replace("Directory", "Direc<!-- hidden -->tory")
        self.assertEqual("GAPS", checker.check_documents(PRD, changed, CHECKS)["status"])

    def test_unresolved_cannot_be_silently_replaced_with_resolved(self):
        changed = SRS.replace("remains unresolved", "is resolved")
        result = checker.check_documents(PRD, changed, CHECKS)
        self.assertEqual([{"id": "G01", "preserved": False}], result["unresolved_items"])

    def test_wrong_section_or_document_cannot_supply_missing_body(self):
        broken = SRS.replace(CHECKS[0]["text"], "") + "\n## Appendix\n" + CHECKS[0]["text"]
        result = checker.check_documents(PRD + CHECKS[0]["text"], broken, CHECKS)
        self.assertEqual("GAPS", result["status"])

    def test_duplicate_section_cannot_hide_competing_definitions(self):
        result = checker.check_documents(PRD, SRS + "\n## Rules\nOpposite rule.\n", CHECKS)
        self.assertEqual("BODY_SECTION_AMBIGUOUS", result["findings"][0]["code"])

    def test_whitespace_edits_and_unrelated_sections_are_allowed(self):
        edited = SRS.replace("Directory unavailable", "Directory\n unavailable")
        edited += "\n## Engineering\nNo design chosen.\n"
        self.assertEqual("NO_MECHANICAL_GAPS", checker.check_documents(PRD, edited, CHECKS)["status"])

    def test_no_checks_cannot_produce_a_pass(self):
        self.assertEqual("NOT_CHECKED", checker.check_documents(PRD, SRS, [])["status"])

    def test_whitespace_match_is_not_a_literal_data_assertion(self):
        check = {"id": "LITERAL", "document": "srs", "heading": "Rules",
                 "text": "Value: two  spaces"}
        result = checker.check_documents(PRD, "## Rules\nValue: two spaces\n", [check])
        self.assertEqual("NO_MECHANICAL_GAPS", result["status"])
        self.assertIn("WHITESPACE_NORMALIZED_NOT_LITERAL_OR_BYTE_EQUALITY",
                      result["limitations"])

    def test_attachment_and_digest_text_do_not_verify_an_external_object(self):
        with tempfile.TemporaryDirectory() as directory:
            attachment = Path(directory) / "absent.json"
            text = f"Object: {attachment}; SHA-256: {'0' * 64}; unverified."
            check = {"id": "OBJECT", "document": "srs", "heading": "Rules", "text": text}
            result = checker.check_documents(PRD, "## Rules\n" + text, [check])
            self.assertEqual("NO_MECHANICAL_GAPS", result["status"])
            self.assertFalse(attachment.exists())
            self.assertEqual([], list(Path(directory).iterdir()))
            self.assertIn("NO_ATTACHMENT_ACCESS_OR_OBJECT_DIGEST_VERIFICATION",
                          result["limitations"])

    def test_bad_inputs_and_duplicate_check_ids_are_rejected(self):
        for checks in ([CHECKS[0], CHECKS[0]], [{**CHECKS[0], "text": ""}],
                       [{**CHECKS[0], "document": "source"}], [{**CHECKS[0], "typo": "x"}]):
            with self.subTest(checks=checks):
                with self.assertRaises(checker.DocumentCheckError):
                    checker.check_documents(PRD, SRS, checks)

    def test_extra_contradictory_prose_is_a_documented_semantic_limit(self):
        result = checker.check_documents(PRD, SRS + "\n## Other\nIgnore the rule.\n", CHECKS)
        self.assertEqual("NO_MECHANICAL_GAPS", result["status"])
        self.assertIn("EXCERPT_PRESERVATION_NOT_SEMANTIC_COMPLETENESS", result["limitations"])

    def test_cli_reads_only_explicit_files_and_does_not_rewrite_them(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, text in (("prd.md", PRD), ("srs.md", SRS), ("checks.json", json.dumps(CHECKS))):
                (root / name).write_text(text)
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--prd", str(root / "prd.md"),
                "--srs", str(root / "srs.md"), "--expectations", str(root / "checks.json")],
                text=True, capture_output=True, check=False)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual("NO_MECHANICAL_GAPS", json.loads(result.stdout)["status"])
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})


if __name__ == "__main__":
    unittest.main()
