#!/usr/bin/env python3
"""Truth-preserving full regression runner for remediation retry 04."""

from __future__ import annotations

import ast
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
# Extended historical-owner regression is configured by the Producer wrapper.
# Native qualification never loads this external driver.
ACCEPTED_DRIVER = Path(os.environ.get("AIPE_EXTENDED_REGRESSION_DRIVER", "extended-regression-driver-not-configured"))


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
    slow = ("test_progression_policy", "test_prototype_review_binding", "test_mixed_product_meaning",
            "test_assessment_reference_integrity.AssessmentRuntimeTests", "test_product_meaning_delta",
            "test_material_revision_obligation", "test_lifecycle_driving_control", "test_human_turn_decomposition")
    if not any(any(part in target for part in slow) for target in targets):
        return _run_chunk(targets)
    code = """
import json,sys,unittest
from pathlib import Path
root=Path(sys.argv[1]);sys.path[:0]=[str(root/'scripts/lib'),str(root)]
def ids(suite):
    for item in suite:
        if isinstance(item,unittest.TestSuite):yield from ids(item)
        else:yield item.id()
suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in sys.argv[2:])
print(json.dumps(list(ids(suite))))
"""
    discovered = subprocess.run([str(PY39), "-B", "-I", "-c", code, str(ROOT), *targets],
                                capture_output=True, text=True, check=True, timeout=30)
    methods = json.loads(discovered.stdout)
    if not methods or len(methods) != len(set(methods)):
        raise ValueError("TEST_PARTITION_DISCOVERY_INVALID")
    parts = [_run_chunk(methods[i:i+2]) for i in range(0, len(methods), 2)]
    passed = all(part["status"] == "PASS" for part in parts)
    result = {**{key:sum(part[key] for part in parts) for key in
                 ("total", "failures", "errors", "skipped")},
              "status":"PASS" if passed else "FAIL", "exit_code":0 if passed else 1,
              "coverage":"EXACT_DISCOVERY_EQUALITY_NO_DUPLICATES", "test_ids":methods, "partitions":parts}
    if result["total"] != len(methods):
        raise ValueError("TEST_PARTITION_EXECUTION_COUNT_MISMATCH")
    return result


def _run_chunk(targets: list[str]) -> dict[str, Any]:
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
    print("FULL_GROUP=" + json.dumps({"targets": targets, **counts, "exit_code": completed.returncode}), flush=True)
    return {
        **counts, "exit_code": completed.returncode,
        "status": "PASS" if completed.returncode == 0 else "FAIL",
        "output_tail": None if completed.returncode == 0 else output[-12000:],
    }


def _mixed_meaning_partitions() -> list[list[str]]:
    """Use the existing Native batches, with exact discovery coverage equality."""
    registry = ast.parse((ROOT / "scripts/lib/aipe_vnext_m2/qualification/native.py").read_text())
    groups = next(ast.literal_eval(node.value) for node in registry.body
                  if isinstance(node, ast.Assign) and any(
                      isinstance(target, ast.Name) and target.id == "TEST_GROUPS" for target in node.targets))
    partitions = [groups[name] for name in (
        "MIXED_PRODUCT_MEANING", "MIXED_PRODUCT_MEANING_RECOVERY", "MIXED_PRESENTATION_CONTROLS")]
    code = """
import json,sys,unittest
from pathlib import Path
root=Path(sys.argv[1]);sys.path[:0]=[str(root/'scripts/lib'),str(root)]
def ids(suite):
    for item in suite:
        if isinstance(item,unittest.TestSuite):yield from ids(item)
        else:yield item.id()
print(json.dumps(list(ids(unittest.defaultTestLoader.loadTestsFromName(
    'tests.m2.test_mixed_product_meaning.MixedMeaningTests')))))
"""
    discovered = subprocess.run([str(PY39), "-B", "-I", "-c", code, str(ROOT)],
                                capture_output=True, text=True, check=True, timeout=30)
    expected = json.loads(discovered.stdout)
    actual = [test for partition in partitions for test in partition]
    if len(actual) != len(set(actual)) or sorted(actual) != sorted(expected):
        raise ValueError("MIXED_MEANING_PARTITION_COVERAGE_MISMATCH")
    return partitions


def _run_mixed_meaning() -> dict[str, Any]:
    # Each original test runs once, under the unchanged per-process deadline.
    parts = [_run(targets) for targets in _mixed_meaning_partitions()]
    passed = all(part["status"] == "PASS" for part in parts)
    return {**{key:sum(part[key] for part in parts) for key in (
                "total", "failures", "errors", "skipped")},
            "status":"PASS" if passed else "FAIL", "exit_code":0 if passed else 1,
            "coverage":"EXACT_DISCOVERY_EQUALITY_NO_DUPLICATES", "partitions":parts}


def _load_driver():
    spec = importlib.util.spec_from_file_location("accepted_r9_regression", ACCEPTED_DRIVER)
    if spec is None or spec.loader is None:
        raise RuntimeError("ACCEPTED_REGRESSION_DRIVER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    EVIDENCE.mkdir(exist_ok=True)
    prior = EVIDENCE / "34-final-clean-full-regression.json"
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
        if suite.get("status") != "PASS":
            tail = str(suite.get("failure_tail", ""))
            match = re.search(r"FAILED \(([^)]+)\)", tail)
            if match:
                for label, number in re.findall(r"(failures|errors|skipped)=(\d+)", match.group(1)):
                    suite[label] = int(number)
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
    suites.append({"name": "REMEDIATION_RETRY_04", **_run([
        "tests.m2.integration.test_quick_host_contract_remediation_retry_04",
    ])})
    suites.append({"name": "PRODUCT_CONTEXT_AUTHORITY", **_run(["tests.m2.test_product_context_authority"])})
    suites.append({"name": "MATERIAL_NARRATIVE_BOUNDARY", **_run(["tests.m2.test_material_narrative_boundary"])})
    suites.append({"name": "FORMAL_PROJECTION_CLOSURE", **_run(["tests.m2.test_formal_projection_closure"])})
    suites.append({"name": "AUDITABLE_HUMAN_DECISION", **_run(["tests.m2.test_human_decision_authority"])})
    suites.append({"name": "PROGRESSION_POLICY", **_run(["tests.m2.test_progression_policy"])})
    suites.append({"name": "FORMAL_RECEIPT_BINDING", **_run(["tests.m2.test_formal_receipt_binding.FormalReceiptBindingTests"])})
    suites.append({"name": "FORMAL_RECOVERY_GUARD", **_run(["tests.m2.test_formal_recovery_guard.FormalRecoveryGuardTests"])})
    suites.append({"name": "FORMAL_TRANSACTION_COMPLETENESS", **_run(["tests.m2.test_formal_transaction_completeness.FormalTransactionCompletenessTests"])})
    suites.append({"name": "PERSISTED_CONTROL_LINEAGE", **_run(["tests.m2.test_persisted_control_lineage.PersistedControlLineageTests"])})
    suites.append({"name": "PROTOTYPE_REVIEW_BINDING", **_run(["tests.m2.test_prototype_review_binding.PrototypeReviewBindingTests"])})
    suites.append({"name": "HUMAN_TURN_DECOMPOSITION", **_run(["tests.m2.test_human_turn_decomposition"])})
    suites.append({"name": "MIXED_PRODUCT_MEANING", **_run_mixed_meaning()})
    suites.append({"name": "ASSESSMENT_REFERENCE_INTEGRITY", **_run(["tests.m2.test_assessment_reference_integrity.AssessmentReferenceTests"])})
    suites.append({"name": "ASSESSMENT_REFERENCE_RUNTIME", **_run(["tests.m2.test_assessment_reference_integrity.AssessmentRuntimeTests"])})
    suites.append({"name": "PRODUCT_MEANING_DELTA_CONTRACT", **_run(["tests.m2.test_product_meaning_delta.MeaningDeltaContractTests"])})
    suites.append({"name": "PRODUCT_MEANING_DELTA_RUNTIME", **_run(["tests.m2.test_product_meaning_delta.MeaningDeltaRuntimeTests"])})
    suites.append({"name": "RETENTION_Q3_RECOVERY", **_run(["tests.m2.test_product_meaning_delta.RetentionRecoveryTests"])})
    suites.append({"name": "MATERIAL_REVISION_OBLIGATION", **_run(["tests.m2.test_material_revision_obligation.MaterialRevisionObligationTests"])})
    suites.append({"name": "LIFECYCLE_DRIVING_CONTROL", **_run(["tests.m2.test_lifecycle_driving_control.LifecycleDrivingControlTests"])})
    suites.append({"name": "CURRENT_PROTOTYPE_RUNNER", **_run(["tests.m2.integration.test_r6_prototype_runner.R6PrototypeRunnerTests.test_current_decision_item_id_preserved_in_real_runner_binding"])})
    result = aggregate_suites(suites, upstream_exit_code=accepted_exit)
    payload = {
        "schema_version": "AIPE_M2_REMEDIATION_RETRY_04_FULL_REGRESSION_V1",
        "attempt_type": "CLEAN_COMPLETE_FULL_REGRESSION",
        "external_host_calls": 0,
        **result,
    }
    destination = EVIDENCE / "34-final-clean-full-regression.json"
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
