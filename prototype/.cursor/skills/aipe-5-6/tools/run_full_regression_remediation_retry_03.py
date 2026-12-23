#!/usr/bin/env python3
"""Truth-preserving full regression runner for remediation retry 03."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
PY39 = Path("/usr/local/opt/python@3.9/bin/python3.9")
ACCEPTED_DRIVER = Path(
    "/Users/zhangfan/Documents/AIPE/vnext-m2/implementation/"
    "M2-R9-NORMAL-CONVERGENCE-v0.1/tools/run_full_regression.py"
)


def archive_attempt(evidence_root: Path, payload: Mapping[str, Any]) -> Path:
    """Persist each distinct full-suite outcome before a later run can replace it."""
    evidence_root.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    attempts = sorted(evidence_root.glob(".full-regression-attempt-*.json"))
    for path in attempts:
        if path.read_text(encoding="utf-8") == serialized:
            return path
    numbers = []
    for path in attempts:
        match = re.fullmatch(r"\.full-regression-attempt-(\d+)\.json", path.name)
        if match:
            numbers.append(int(match.group(1)))
    destination = evidence_root / f".full-regression-attempt-{max(numbers, default=0) + 1:02d}.json"
    destination.write_text(serialized, encoding="utf-8")
    return destination


def aggregate_suites(suites: Iterable[Mapping[str, Any]], *, upstream_exit_code: int = 0,
                     diagnostic_retries: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    normalized = []
    for source in suites:
        item = dict(source)
        total = int(item.get("total", item.get("tests", 0)))
        failures = int(item.get("failures", 0) or 0)
        errors = int(item.get("errors", 0) or 0)
        skipped = int(item.get("skipped", 0) or 0)
        other = int(item.get("other", 0) or 0)
        exit_code = int(item.get("exit_code", 0) or 0)
        status = str(item.get("status", "PASS" if exit_code == 0 else "FAIL"))
        if (status != "PASS" or exit_code != 0) and failures + errors + other == 0:
            errors = 1
        passed = total - failures - errors - skipped - other
        if passed < 0:
            raise ValueError("REGRESSION_COUNT_INVARIANT_INVALID")
        normalized.append({
            **item, "total": total, "pass": passed, "fail": failures,
            "error": errors, "skip": skipped, "other": other,
            "status": "PASS" if exit_code == 0 and status == "PASS" and failures == 0 and errors == 0 and other == 0 else "FAIL",
        })
    totals = {
        name: sum(int(item[name]) for item in normalized)
        for name in ("total", "pass", "fail", "error", "skip", "other")
    }
    invariant = totals["total"] == sum(totals[name] for name in ("pass", "fail", "error", "skip", "other"))
    failed = (
        upstream_exit_code != 0 or not invariant
        or totals["fail"] > 0 or totals["error"] > 0 or totals["other"] > 0
        or any(item["status"] != "PASS" for item in normalized)
    )
    return {
        "status": "FAIL" if failed else "PASS",
        "upstream_exit_code": upstream_exit_code,
        **totals,
        "count_invariant": invariant,
        "suites": normalized,
        "diagnostic_retries": [dict(item) for item in diagnostic_retries],
        "diagnostic_retries_change_full_attempt": False,
    }


def _run(targets: list[str]) -> dict[str, Any]:
    code = (
        "import json,sys,unittest;from pathlib import Path;"
        "r=Path(sys.argv[1]).resolve();sys.path[:0]=[str(r/'scripts/lib'),str(r)];"
        "s=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in sys.argv[2:]);"
        "x=unittest.TextTestRunner(verbosity=1).run(s);"
        "print('RESULT='+json.dumps({'total':x.testsRun,'failures':len(x.failures),"
        "'errors':len(x.errors),'skipped':len(x.skipped)}));"
        "raise SystemExit(0 if x.wasSuccessful() else 1)"
    )
    completed = subprocess.run(
        [str(PY39), "-B", "-I", "-c", code, str(ROOT), *targets], cwd=ROOT,
        text=True, capture_output=True, check=False, timeout=1800,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    output = completed.stdout + completed.stderr
    marker = next((line for line in reversed(output.splitlines()) if line.startswith("RESULT=")), None)
    counts = json.loads(marker.split("=", 1)[1]) if marker else {
        "total": 0, "failures": 0, "errors": 1, "skipped": 0
    }
    return {
        **counts, "exit_code": completed.returncode,
        "status": "PASS" if completed.returncode == 0 else "FAIL",
        "output_tail": None if completed.returncode == 0 else output[-12000:],
    }


def _load_driver():
    spec = importlib.util.spec_from_file_location("accepted_r9_regression", ACCEPTED_DRIVER)
    if spec is None or spec.loader is None:
        raise RuntimeError("ACCEPTED_REGRESSION_DRIVER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    EVIDENCE.mkdir(exist_ok=True)
    prior = EVIDENCE / "27-final-clean-full-regression.json"
    if prior.exists():
        archive_attempt(EVIDENCE, json.loads(prior.read_text(encoding="utf-8")))
    driver = _load_driver()
    with tempfile.TemporaryDirectory(prefix="m2-remediation-full-") as raw:
        wrapper = Path(raw)
        (wrapper / "skill-tree").symlink_to(ROOT, target_is_directory=True)
        intermediate = EVIDENCE / ".accepted-regression-intermediate.json"
        driver.ROOT = wrapper
        driver.OUT = intermediate
        accepted_exit = driver.main()
    accepted = json.loads(intermediate.read_text(encoding="utf-8"))
    intermediate.unlink()
    suites = []
    for item in accepted.get("suites", []):
        suite = dict(item)
        suite["total"] = int(suite.pop("tests", 0))
        suite.setdefault("exit_code", 0 if suite.get("status") == "PASS" else 1)
        suites.append(suite)
    suites.append({"name": "REMEDIATION_RETRY_01", **_run([
        "tests.m2.test_r10_m1_retirement",
        "tests.m2.integration.test_quick_production_runtime_remediation_retry_01",
        "tests.m2.test_regression_aggregator_remediation_retry_01",
    ])})
    suites.append({"name": "REMEDIATION_RETRY_02", **_run([
        "tests.m2.integration.test_quick_full_product_lifecycle_remediation_retry_02",
    ])})
    suites.append({"name": "REMEDIATION_RETRY_03", **_run([
        "tests.m2.integration.test_quick_host_contract_remediation_retry_03",
    ])})
    result = aggregate_suites(suites, upstream_exit_code=accepted_exit)
    payload = {
        "schema_version": "AIPE_M2_REMEDIATION_RETRY_03_FULL_REGRESSION_V1",
        "attempt_type": "CLEAN_COMPLETE_FULL_REGRESSION",
        "historical_baseline_total": 997,
        "external_host_calls": 0,
        **result,
    }
    destination = EVIDENCE / "27-final-clean-full-regression.json"
    archive_attempt(EVIDENCE, payload)
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({key: payload[key] for key in (
        "status", "total", "pass", "fail", "error", "skip", "other", "count_invariant"
    )}, ensure_ascii=False, sort_keys=True))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
