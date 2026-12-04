from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from tools.run_full_regression_remediation_retry_01 import aggregate_suites
from tools.run_full_regression_remediation_retry_02 import archive_attempt


class RegressionAggregatorTruthTests(unittest.TestCase):
    def test_all_pass(self) -> None:
        result = aggregate_suites([{"name": "A", "total": 3, "exit_code": 0, "status": "PASS"}])
        self.assertEqual(("PASS", 3, 0), (result["status"], result["pass"], result["fail"]))

    def test_one_failure_is_fail_and_nonzero_eligible(self) -> None:
        result = aggregate_suites([{"name": "A", "total": 3, "failures": 1,
                                    "exit_code": 1, "status": "FAIL"}])
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(1, result["fail"])

    def test_environment_failure_is_not_pass(self) -> None:
        result = aggregate_suites([{"name": "BROWSER", "total": 1, "errors": 1,
                                    "exit_code": 1, "status": "FAIL"}])
        self.assertEqual(("FAIL", 1), (result["status"], result["error"]))

    def test_failed_suite_not_rewritten_by_isolated_retry(self) -> None:
        result = aggregate_suites(
            [{"name": "FULL", "total": 2, "failures": 1, "exit_code": 1, "status": "FAIL"}],
            diagnostic_retries=[{"name": "ONE_TEST", "status": "PASS"}],
        )
        self.assertEqual("FAIL", result["status"])
        self.assertFalse(result["diagnostic_retries_change_full_attempt"])

    def test_skip_is_truthful_and_invariant_holds(self) -> None:
        result = aggregate_suites([{"name": "A", "total": 4, "skipped": 1,
                                    "exit_code": 0, "status": "PASS"}])
        self.assertEqual((3, 1, True), (result["pass"], result["skip"], result["count_invariant"]))

    def test_full_attempt_archive_is_incremental_and_deduplicated(self) -> None:
        with tempfile.TemporaryDirectory(prefix="retry02-attempt-archive-") as raw:
            evidence = Path(raw)
            failed = {"status": "FAIL", "total": 2, "pass": 1, "error": 1}
            passed = {"status": "PASS", "total": 2, "pass": 2, "error": 0}
            first = archive_attempt(evidence, failed)
            duplicate = archive_attempt(evidence, failed)
            second = archive_attempt(evidence, passed)
            self.assertEqual(first, duplicate)
            self.assertNotEqual(first, second)
            self.assertEqual(failed, json.loads(first.read_text(encoding="utf-8")))
            self.assertEqual(passed, json.loads(second.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
