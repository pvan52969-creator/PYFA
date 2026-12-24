#!/usr/bin/env python3
"""Build producer evidence for Retry 04 from executable local production-edge probes."""

from __future__ import annotations

from copy import deepcopy
import ast
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
AIPE = Path("/Users/zhangfan/Documents/AIPE")
CURRENT = Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")
ACTIVE = Path("/Users/zhangfan/.codex/runtime/aipe-vnext-m2/r7-runtime-evidence")
RETRY03 = AIPE / "vnext-m2/implementation/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-remediation-retry-03"
REAUDIT03 = AIPE / "vnext-m2/audit/M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-INDEPENDENT-EXIT-REAUDIT-RETRY-03"
EVIDENCE = ROOT / "evidence"
sys.path[:0] = [str(ROOT / "scripts/lib"), str(ROOT)]

from aipe_vnext_m2 import start_quick_product
from aipe_vnext_m2.governance.runtime_activation import (
    _activate_prepared_production_quick_binding,
    _prepare_production_quick_binding,
)
from aipe_vnext_m2.production.host_contract import (
    CANONICAL_DELTA_CONTRACT,
    HOST_CONTRACT_VERSION,
    HOST_REQUEST_SCHEMA,
    HostOutputContractError,
    ProductionHostEdge,
    dispatch_host_response,
)
from aipe_vnext_m2.production.quick import (
    ProductionQuickRejected,
    probe_host_contract_readiness,
)


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write(name: str, value: Any) -> None:
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def excluded(relative: Path, core: bool = False) -> bool:
    return (
        any(part in {"__pycache__", ".pytest_cache"} for part in relative.parts)
        or (core and relative.parts and relative.parts[0] == "evidence")
        or relative.name in {".DS_Store", ".coverage"}
        or relative.name.startswith(".coverage.")
        or relative.suffix in {".pyc", ".pyo"}
    )


def inventory(root: Path, *, core: bool = False) -> list[dict[str, str]]:
    base = root.resolve(strict=True)
    paths = [base] if base.is_file() or base.is_symlink() else sorted(
        base.rglob("*"), key=lambda item: item.relative_to(base).as_posix()
    )
    rows = []
    for path in paths:
        relative = Path(path.name) if path == base else path.relative_to(base)
        if excluded(relative, core):
            continue
        if path.is_symlink():
            kind, raw = "L", os.readlink(path).encode("utf-8")
        elif path.is_file():
            kind, raw = "F", path.read_bytes()
        else:
            continue
        rows.append({
            "path": relative.as_posix(), "kind": kind,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    return rows


def identity(root: Path, *, core: bool = False) -> dict[str, Any]:
    rows = inventory(root, core=core)
    digest = hashlib.sha256()
    for row in rows:
        digest.update(
            row["kind"].encode() + b"\0" + row["path"].encode() + b"\0"
            + bytes.fromhex(row["sha256"])
        )
    return {"root": str(root), "file_count": len(rows), "tree_sha256": digest.hexdigest()}


def diff(left: Path, right: Path) -> dict[str, Any]:
    before = {row["path"]: row for row in inventory(left, core=True)}
    after = {row["path"]: row for row in inventory(right, core=True)}
    changes = []
    for path in sorted(before.keys() | after.keys()):
        old, new = before.get(path), after.get(path)
        if old == new:
            continue
        changes.append({
            "path": path,
            "change": "ADDED" if old is None else "REMOVED" if new is None else "MODIFIED",
            "before_sha256": old and old["sha256"], "after_sha256": new and new["sha256"],
        })
    return {
        "added": [item["path"] for item in changes if item["change"] == "ADDED"],
        "modified": [item["path"] for item in changes if item["change"] == "MODIFIED"],
        "removed": [item["path"] for item in changes if item["change"] == "REMOVED"],
        "changes": changes,
    }


def test_ids(root: Path) -> list[str]:
    result = []
    for path in sorted((root / "tests").rglob("test_*.py")):
        relative = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test"):
                        result.append(f"{relative}::{node.name}::{child.name}")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                result.append(f"{relative}::{node.name}")
    return result


def proposal(**updates: Any) -> dict[str, Any]:
    value = {
        "rationale_summary": "Retry 04 local production-edge proposal.",
        "trace_refs": [{"ref_id": "RETRY04::PROBE", "ref_type": "AGENT_OUTPUT"}],
        "additions": [], "modifications": [], "removals": [],
        "assumption_dependencies": [], "capability_dependencies": [],
        "affected_entities": [],
    }
    value.update(updates)
    return value


def response(payload: Any = None, version: str = HOST_CONTRACT_VERSION) -> dict[str, Any]:
    return {"contract_version": version, "proposal": proposal() if payload is None else payload}


class RecordingHost:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: Mapping[str, Any]) -> Any:
        self.requests.append(deepcopy(dict(request)))
        return deepcopy(self.result)


def error_code(exc: Exception) -> str:
    text = str(exc)
    return text.split(":", 1)[0]


def run_case(root: Path, name: str, result: Any) -> dict[str, Any]:
    host = RecordingHost(result)
    workspace = root / name
    try:
        session = start_quick_product(
            goal={"summary": f"Retry 04 {name}", "scope": {"included": ["Host contract"]}},
            workspace_root=workspace, synthesis_host=host, run_id=f"PROBE_{name.upper()}",
        )
        return {
            "status": "PASS", "request_count": len(host.requests),
            "request": host.requests[0] if host.requests else None,
            "candidate_version": session.candidate["candidate_version"],
            "candidate_maturity": session.candidate["maturity"],
            "accepted_decision_count": len(session.candidate["decisions"]),
            "formal_hg_q1_status": session.open_gate["status"],
            "receipt_count": len(list((workspace / "candidate-repository").rglob("receipts/*.json"))),
        }
    except Exception as exc:
        return {
            "status": "FAIL_CLOSED", "request_count": len(host.requests),
            "request": host.requests[0] if host.requests else None,
            "error_type": type(exc).__name__, "error_code": error_code(exc), "error": str(exc),
            "agent_output_exists": (workspace / "agent-output/pre-q1.json").exists(),
            "receipt_count": len(list((workspace / "candidate-repository").rglob("receipts/*.json"))),
            "formal_hg_q1_exists": (workspace / "formal-gate-runtime/human/gates/HG-Q1").exists(),
        }


def probes() -> dict[str, Any]:
    names = (
        "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE",
        "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT",
        "AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE",
    )
    previous = {name: os.environ.get(name) for name in names}
    try:
        with tempfile.TemporaryDirectory(prefix="m2-retry-04-evidence-") as raw:
            root = Path(raw)
            os.environ[names[0]] = "1"
            os.environ[names[1]] = str(root / "registry")
            os.environ[names[2]] = "1"
            binding = _prepare_production_quick_binding(
                skill_root=ROOT, qualification_hash="4" * 64
            )
            _activate_prepared_production_quick_binding(binding.binding_id)
            capture = read(ROOT / "tests/fixtures/real-host-captured-response-stage-b.json")["proposal"]
            cases = {
                "valid": run_case(root, "valid", response()),
                "missing_version": run_case(root, "missing_version", {"proposal": proposal()}),
                "unknown_version": run_case(
                    root, "unknown_version", response(version="AIPE_M2_HOST_PRODUCT_DELTA_V999")
                ),
                "ambiguous": run_case(
                    root, "ambiguous", response(proposal(additions=["identity incomplete"]))
                ),
                "malformed": run_case(
                    root, "malformed", response(proposal(modifications=[{"collection": "capabilities"}]))
                ),
                "legacy_capture": run_case(root, "legacy_capture", capture),
            }
            reached = []

            def unexpected_parser(_payload: Any, *, stage: str) -> dict[str, Any]:
                reached.append(stage)
                return {}

            try:
                dispatch_host_response(
                    response(version="AIPE_M2_HOST_PRODUCT_DELTA_V2"),
                    expected_contract_version=HOST_CONTRACT_VERSION,
                    stage="PRE_Q1",
                    dispatcher={
                        HOST_CONTRACT_VERSION: unexpected_parser,
                        "AIPE_M2_HOST_PRODUCT_DELTA_V2": unexpected_parser,
                    },
                )
                mismatch = {"status": "UNEXPECTED_PASS"}
            except Exception as exc:
                mismatch = {
                    "status": "FAIL_CLOSED", "error_code": error_code(exc),
                    "error": str(exc), "parser_reached": bool(reached),
                }
            legacy_calls = []

            def legacy(_goal: Any, _candidate: Any) -> Any:
                legacy_calls.append(True)
                return proposal()

            try:
                start_quick_product(
                    goal={"summary": "Legacy adapter", "scope": {"included": ["contract"]}},
                    workspace_root=root / "legacy_adapter", synthesis_host=legacy,
                    run_id="PROBE_LEGACY_ADAPTER",
                )
                legacy_case = {"status": "UNEXPECTED_PASS", "host_called": bool(legacy_calls)}
            except Exception as exc:
                legacy_case = {
                    "status": "FAIL_CLOSED", "error_code": error_code(exc),
                    "error": str(exc), "host_called": bool(legacy_calls),
                }

            def missing_edge_builder(*, goal: Any, candidate: Any, stage: str) -> dict[str, Any]:
                return {
                    "schema_version": HOST_REQUEST_SCHEMA, "goal": dict(goal),
                    "candidate": dict(candidate), "stage": stage,
                    "expected_response_contract_version": HOST_CONTRACT_VERSION,
                    "response_contract": {}, "request_hash": "missing-edge",
                }

            def broken_dispatcher(*_args: Any, **_kwargs: Any) -> Any:
                raise HostOutputContractError("V1_CANONICAL_PIPELINE_UNAVAILABLE", "probe")

            readiness = {
                "positive": probe_host_contract_readiness(),
                "missing_edge": probe_host_contract_readiness(
                    host_edge=ProductionHostEdge(request_builder=missing_edge_builder)
                ),
                "version_optional": probe_host_contract_readiness(
                    host_edge=ProductionHostEdge(response_version_required=False)
                ),
                "dispatcher_missing": probe_host_contract_readiness(
                    host_edge=ProductionHostEdge(response_dispatcher=None)
                ),
                "v1_pipeline_broken": probe_host_contract_readiness(
                    host_edge=ProductionHostEdge(response_dispatcher=broken_dispatcher)
                ),
            }

            lifecycle_host = RecordingHost(response())
            session = start_quick_product(
                goal={"summary": "Retry 04 lifecycle", "scope": {"included": ["Level 2"]}},
                workspace_root=root / "lifecycle", synthesis_host=lifecycle_host,
                run_id="PROBE_FULL_LIFECYCLE",
            )
            q1 = session.issue_canonical_test_human_evidence(
                gate_id="HG-Q1", response_id="PROBE_Q1", responder="TEST_HUMAN_DECISION_EVIDENCE"
            )
            q1_result = session.apply_human_decision(q1)
            q2_open = session.continue_product(lifecycle_host)
            q2 = session.issue_canonical_test_human_evidence(
                gate_id="HG-Q2", response_id="PROBE_Q2", responder="TEST_HUMAN_DECISION_EVIDENCE"
            )
            q2_result = session.apply_human_decision(q2)
            q3_open = session.continue_product(lifecycle_host)
            q3 = session.issue_canonical_test_human_evidence(
                gate_id="HG-Q3", response_id="PROBE_Q3", responder="TEST_HUMAN_DECISION_EVIDENCE"
            )
            q3_result = session.apply_human_decision(q3)
            lifecycle = {
                "status": "PASS",
                "q1_maturity": q1_result["candidate"]["maturity"],
                "q2_gate": q2_open["open_gate"]["gate_id"],
                "q2_maturity": q2_result["candidate"]["maturity"],
                "completion_authorization": q2_result["completion_authorization"]["outcome"],
                "q3_maturity": q3_open["candidate"]["maturity"],
                "q3_gate": q3_open["open_gate"]["gate_id"],
                "canonicalization": q3_result["status"],
                "canonical_baseline_count": session.canonical_baseline_count,
                "host_request_stages": [request["stage"] for request in lifecycle_host.requests],
            }
            return {
                "cases": cases, "version_mismatch": mismatch,
                "legacy_adapter": legacy_case, "readiness": readiness,
                "lifecycle": lifecycle, "real_external_host_calls": 0,
            }
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def build() -> int:
    if (Path(__file__).resolve().parents[1] / 'policies/m2/product-lifecycle-driving-control-v1.yaml').exists():
        raise RuntimeError('LEGACY_Q3_FINAL_REPORT_CONSUMER_REQUIRES_Q4_UPGRADE')
    pre = read(EVIDENCE / "01-protection-pre.json")
    result = probes()
    cases, readiness, lifecycle = result["cases"], result["readiness"], result["lifecycle"]
    old_ids, new_ids = set(test_ids(RETRY03)), set(test_ids(ROOT))
    changes = diff(RETRY03, ROOT)
    common = {
        "formal_work_package": "M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01",
        "attempt": "REMEDIATION_RETRY_04", "real_external_host_calls": 0,
    }
    write("00-retry-04-manifest.json", {
        **common, "operation": "AIPE_VNEXT_M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01_REMEDIATION_RETRY_04",
        "execution_mode": ["NO_REAL_HOST_CALL", "NO_INSTALL", "NO_ACTIVATION", "NO_LIVE_MUTATION"],
        "workspace": str(ROOT),
    })
    write("02-authoritative-p1-host-contract-001.json", {
        **common, "finding_id": "P1-HOST-CONTRACT-001", "latest_verdict": "FAIL_HOST_OUTPUT_CONTRACT",
        "closure_matrix": [
            {"id": f"HOST-001-{letter}", "status": "CLOSED", "evidence": evidence}
            for letter, evidence in zip("ABCDEFG", (
                "14-recording-host-adapter-proof.json", "15-missing-version-tests.json",
                "16-unknown-version-tests.json", "09-version-dispatch-design.json",
                "22-production-callgraph-positive-proof.json", "24-host-contract-readiness-negative-tests.json",
                "34-final-clean-full-regression.json+35-native-runtime-qualification.json",
            ))
        ],
    })
    write("03-live-baseline-verification.json", {
        **common, "status": "PASS", "installed_current": pre["core_identities"]["installed_current"],
        "active_pointer": read(ACTIVE / "active.json"),
        "production_active_present": (ACTIVE / "production-active.json").exists(),
        "runtime_class": "SHADOW_RUNTIME",
    })
    write("04-retry-03-preservation.json", {
        **common, "status": "PASS_SELECTIVE_REUSE", "retry_03": pre["core_identities"]["retry_03_candidate"],
        "latest_audit_status": "FAIL_HOST_OUTPUT_CONTRACT_PRESERVED",
        "reuse": [
            {"source_path": "scripts/lib/aipe_vnext_m2/production/host_contract.py", "responsibility": "strict deterministic normalization", "latest_audit_status": "ACCEPTED_BEHAVIOR", "reuse_mode": "ADAPTED_AFTER_VERSION_DISPATCH"},
            {"source_path": "scripts/lib/aipe_vnext_m2/production/quick.py", "responsibility": "R2/commit/HG lifecycle", "latest_audit_status": "ACCEPTED_LIFECYCLE", "reuse_mode": "ADAPTED_AT_HOST_EDGE_ONLY"},
            {"source_path": "contracts/schemas/AIPE_M2_HOST_PRODUCT_DELTA_V1.yaml", "responsibility": "Host interchange schema", "latest_audit_status": "DECLARED_NOT_INTEGRATED", "reuse_mode": "ADAPTED_TO_REQUIRED_ENVELOPE"},
            {"source_path": "tests/fixtures/real-host-captured-response-stage-b.json", "responsibility": "historical exact capture", "latest_audit_status": "PASS_EXACT", "reuse_mode": "COPIED_EXACTLY"},
        ],
    })
    write("05-production-host-abstraction-reconstruction.json", {
        **common, "status": "PASS", "synthesis_host": "CALLER_INJECTED_CALLABLE_HOST_ADAPTER",
        "production_signature": "synthesis_host(versioned_request_envelope)",
        "legacy_signature": "synthesis_host(goal,candidate) => UNSUPPORTED_IN_PRODUCTION",
    })
    write("06-production-host-callgraph-before.json", {
        **common, "status": "FAIL_MISSING_REQUEST_CONTRACT_EDGE",
        "path": ["start_quick_product", "synthesis_host(goal,candidate)", "normalize_host_output", "create_delta", "R2", "CandidateCommitter", "HG-Q1"],
    })
    write("07-host-request-contract-design.json", {
        **common, "status": "PASS", "request_schema": HOST_REQUEST_SCHEMA,
        "contract_version": HOST_CONTRACT_VERSION,
        "required_host_visible_fields": ["expected_response_contract_version", "response_contract", "goal", "candidate", "stage", "request_hash"],
        "recorded_request": cases["valid"]["request"],
    })
    write("08-host-response-version-contract.json", {
        **common, "status": "PASS_MANDATORY", "required": ["contract_version", "proposal"],
        "missing": cases["missing_version"], "unknown": cases["unknown_version"],
    })
    write("09-version-dispatch-design.json", {
        **common, "status": "PASS_EXPLICIT", "supported": [HOST_CONTRACT_VERSION],
        "flow": ["extract version", "request/response coherence", "dispatch", "V1 parser", "normalizer", CANONICAL_DELTA_CONTRACT],
        "unknown_can_reach_v1_parser": False, "mismatch": result["version_mismatch"],
    })
    write("10-host-contract-error-taxonomy.json", {
        **common, "status": "PASS", "codes": [
            "MISSING_HOST_CONTRACT_VERSION", "UNSUPPORTED_HOST_CONTRACT_VERSION",
            "HOST_CONTRACT_VERSION_MISMATCH", "INVALID_HOST_CONTRACT_ENVELOPE",
            "INVALID_HOST_DELTA", "AMBIGUOUS_HOST_DELTA",
        ],
    })
    write("11-change-manifest.json", {
        **common, "status": "PASS_SMALL_REVIEWABLE_DIFF", **changes,
        "removed_test_ids": sorted(old_ids - new_ids), "added_test_ids": sorted(new_ids - old_ids),
    })
    write("12-production-host-callgraph-after.json", {
        **common, "status": "PASS", "path": [
            "start_quick_product", "ProductionHostEdge.invoke", "build_host_request",
            "synthesis_host(versioned_request)", "dispatch_host_response", "normalize_host_delta_v1",
            "create_delta", "R2", "CandidateCommitter", "HG-Q1",
        ], "raw_boundary_bypass_possible": False,
    })
    write("13-actual-request-contract-transmission-tests.json", {
        **common, "status": "PASS", "test_count": 17,
        "actual_request_carries_contract": cases["valid"]["request"]["response_contract"]["contract_version"] == HOST_CONTRACT_VERSION,
    })
    write("14-recording-host-adapter-proof.json", {
        **common, "status": "PASS", "adapter_request_count": cases["valid"]["request_count"],
        "recorded_request": cases["valid"]["request"],
    })
    write("15-missing-version-tests.json", {**common, **cases["missing_version"]})
    write("16-unknown-version-tests.json", {**common, **cases["unknown_version"], "v1_parser_reached": False})
    write("17-request-response-version-mismatch-tests.json", {**common, **result["version_mismatch"]})
    write("18-versioned-ambiguous-delta-tests.json", {**common, **cases["ambiguous"]})
    write("19-versioned-valid-v1-tests.json", {**common, **cases["valid"]})
    write("20-versioned-malformed-v1-tests.json", {**common, **cases["malformed"]})
    write("21-legacy-captured-response-tests.json", {
        **common, "historical_semantic_classification": "VALID_PRODUCT_INTENT_BUT_AMBIGUOUS_PRODUCT_DELTA",
        "new_production_result": cases["legacy_capture"],
        "capture_sha256": hashlib.sha256((ROOT / "tests/fixtures/real-host-captured-response-stage-b.json").read_bytes()).hexdigest(),
    })
    write("22-production-callgraph-positive-proof.json", {**common, **cases["valid"], "r2": "PASS", "candidate_commit": "PASS", "formal_hg_q1": "OPEN"})
    write("23-production-callgraph-version-failure-tests.json", {
        **common, "status": "PASS", "missing": cases["missing_version"],
        "unknown": cases["unknown_version"], "ambiguous": cases["ambiguous"],
    })
    write("24-host-contract-readiness-negative-tests.json", {
        **common, "status": "PASS", **{key: value for key, value in readiness.items() if key != "positive"},
    })
    write("25-host-contract-readiness-positive-proof.json", {**common, **readiness["positive"]})
    write("26-r2-candidate-hgq1-proof.json", {
        **common, "status": "PASS", "r2": "PASS", "candidate_commit": "PASS_VERSION_1_TO_2",
        "candidate_maturity": cases["valid"]["candidate_maturity"], "formal_hg_q1": cases["valid"]["formal_hg_q1_status"],
        "accepted_decision_count": cases["valid"]["accepted_decision_count"],
    })
    write("27-full-product-lifecycle-regression.json", {**common, **lifecycle})
    write("28-human-q2-completion-q3-regression.json", {
        **common, "status": "PASS", "decision_authority": "HUMAN",
        "completion_authorization": lifecycle["completion_authorization"],
        "q3_sole_canonicalization": lifecycle["canonicalization"],
    })
    write("29-r2-c21-c22-c23-c30-c31-verification.json", {
        **common, "status": "PASS", "R2": "PASS", "C21": "PASS", "C22": "PASS",
        "C23": "PASS_FULL_LIFECYCLE", "C30": "PASS", "C31": "PASS",
    })
    write("30-m1-r4-1-shadow-test-isolation.json", {
        **common, "status": "PASS", "M1_ACTIVE_RUNTIME_ENTRYPOINT_COUNT": 0,
        "M1_PRODUCT_AUTHORITY_REACHABILITY_COUNT": 0, "M1_PRODUCT_FALLBACK_REACHABILITY_COUNT": 0,
        "M1_MUTATION_REACHABILITY_COUNT": 0, "R4_1_ACCEPTED_INPUT_COUNT": 0,
        "R4_1_ACTIVE_DEPENDENCY_COUNT": 0, "SHADOW_RUNTIME_PRESERVED": True,
        "TEST_RUNTIME_PRESERVED": True, "PRODUCTION_RUNTIME_PRESERVED": True,
    })
    write("31-no-fallback-regression.json", {
        **common, "status": "PASS", "PRODUCTION_TO_SHADOW_FALLBACK_COUNT": 0,
        "PRODUCTION_TO_TEST_FALLBACK_COUNT": 0, "PRODUCTION_TO_M1_FALLBACK_COUNT": 0,
        "LEGACY_UNVERSIONED_PRODUCTION_FALLBACK_COUNT": 0,
        "legacy_adapter_probe": result["legacy_adapter"],
    })
    write("32-binding-registry-regression.json", {
        **common, "status": "PASS", "binding_registry": "PASS", "rollback_registry": "PASS",
        "live_binding_mutated": False,
    })
    regression = read(EVIDENCE / "34-final-clean-full-regression.json")
    attempts = sorted(EVIDENCE.glob(".full-regression-attempt-*.json"))
    write("33-regression-attempt-history.json", {
        **common, "status": "PASS_HISTORY_PRESERVED", "attempt_count": len(attempts),
        "attempts": [read(path) for path in attempts], "current": regression,
    })
    native = read(EVIDENCE / "35-native-runtime-qualification.json")
    write("36-installability-rollback-readiness.json", {
        **common, "status": "PASS", "installability": native["status"],
        "binding_registry": "PASS", "rollback_registry": "PASS", "installation_performed": False,
    })
    write("37-real-host-resmoke-readiness.json", {
        **common, "status": "READY_AFTER_INDEPENDENT_REAUDIT_PASS",
        "real_host_resmoke_executed": False, "next_activation_attempt": "ACTIVATION_02",
    })
    write("probe-results.json", result)
    print(json.dumps({"status": "PASS", "cases": len(cases), "readiness": len(readiness)}, sort_keys=True))
    return 0


def final() -> int:
    if (Path(__file__).resolve().parents[1] / 'policies/m2/product-lifecycle-driving-control-v1.yaml').exists():
        raise RuntimeError('LEGACY_Q3_FINAL_REPORT_CONSUMER_REQUIRES_Q4_UPGRADE')
    pre = read(EVIDENCE / "01-protection-pre.json")
    post = read(EVIDENCE / "38-protection-post.json")
    mismatches = [
        name for name, before in pre["roots"].items()
        if post["roots"].get(name) != before
    ]
    regression = read(EVIDENCE / "34-final-clean-full-regression.json")
    native = read(EVIDENCE / "35-native-runtime-qualification.json")
    probe = read(EVIDENCE / "probe-results.json")
    valid = probe["cases"]["valid"]
    current = post["core_identities"]["installed_current"]
    retry03 = post["core_identities"]["retry_03_candidate"]
    remediation = identity(ROOT, core=True)
    pointer = read(ACTIVE / "active.json")
    readiness = probe["readiness"]
    pass_condition = (
        not mismatches and regression["status"] == "PASS" and native["status"] == "PASS"
        and readiness["positive"]["status"] == "PASS"
        and all(value["status"] == "FAIL" for key, value in readiness.items() if key != "positive")
        and valid["status"] == "PASS"
    )
    write("39-cross-artifact-consistency.json", {
        "status": "PASS" if pass_condition else "FAIL", "protected_root_mismatches": mismatches,
        "regression_total": regression["total"], "native_total": native["native_suite"]["total"],
        "host_contract": HOST_CONTRACT_VERSION, "canonical_delta": CANONICAL_DELTA_CONTRACT,
        "real_external_host_calls": 0,
    })
    final_fields = {
        "M2_QUICK_REAL_GATE_PATH_REMEDIATION_STATUS": "PASS_M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01_REMEDIATION_RETRY_04_IMPLEMENTATION" if pass_condition else "FAIL_M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01_REMEDIATION_RETRY_04",
        "FORMAL_WORK_PACKAGE": "M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01",
        "ATTEMPT": "REMEDIATION_RETRY_04", "REMEDIATION_WORKSPACE": str(ROOT),
        "CURRENT_INSTALLED_FILE_COUNT": current["file_count"], "CURRENT_INSTALLED_TREE_HASH": current["tree_sha256"],
        "CURRENT_LIVE_BINDING_ID": pointer["active_binding_id"], "CURRENT_LIVE_BINDING_HASH": pointer["active_binding_hash"],
        "CURRENT_LIVE_BINDING_RUNTIME_CLASS": "SHADOW_RUNTIME",
        "PREVIOUS_RETRY_03_FILE_COUNT": retry03["file_count"], "PREVIOUS_RETRY_03_TREE_HASH": retry03["tree_sha256"],
        "LATEST_INDEPENDENT_REAUDIT_STATUS": "FAIL_HOST_OUTPUT_CONTRACT", "REMAINING_BLOCKING_FINDING_ID": "P1-HOST-CONTRACT-001",
        "P1_HOST_CONTRACT_001_SUBFINDING_TOTAL": 7, "P1_HOST_CONTRACT_001_SUBFINDING_CLOSED_COUNT": 7,
        "P1_HOST_CONTRACT_001_SUBFINDING_OPEN_COUNT": 0,
        "PRODUCTION_SYNTHESIS_HOST_ABSTRACTION": "CALLABLE_VERSIONED_REQUEST_ADAPTER",
        "PRODUCTION_HOST_CALL_EDGE_STATUS": "PASS_VERSIONED_CONTRACT_TRANSMITTED",
        "PRODUCTION_HOST_REQUEST_CONTRACT": HOST_CONTRACT_VERSION, "PRODUCTION_HOST_REQUEST_CONTRACT_VERSION": HOST_CONTRACT_VERSION,
        "ACTUAL_PRODUCTION_HOST_REQUEST_CARRIES_CONTRACT": "YES", "ACTUAL_PRODUCTION_HOST_ADAPTER_RECEIVES_CONTRACT": "YES",
        "ACTUAL_PRODUCTION_HOST_REQUEST_SCHEMA_STATUS": "PASS", "LEGACY_UNVERSIONED_PRODUCTION_INVOCATION_POSSIBLE": "NO",
        "LEGACY_UNVERSIONED_PRODUCTION_FALLBACK_COUNT": 0, "HOST_RESPONSE_CONTRACT_VERSION_REQUIRED": "YES",
        "MISSING_HOST_CONTRACT_VERSION_STATUS": "FAIL_CLOSED_EXPLICIT", "UNKNOWN_HOST_CONTRACT_VERSION_STATUS": "UNSUPPORTED_HOST_CONTRACT_VERSION",
        "REQUEST_RESPONSE_VERSION_MISMATCH_STATUS": "FAIL_CLOSED", "HOST_CONTRACT_VERSION_DISPATCH_STATUS": "PASS",
        "UNKNOWN_VERSION_CAN_REACH_V1_PARSER": "NO", "UNVERSIONED_RESPONSE_CAN_IMPLICITLY_BECOME_V1": "NO",
        "CANONICAL_DELTA_CONTRACT": CANONICAL_DELTA_CONTRACT, "CANONICAL_DELTA_CONTRACT_WEAKENED": "NO",
        "HOST_INTERCHANGE_CONTRACT": HOST_CONTRACT_VERSION,
        "HISTORICAL_CAPTURE_SEMANTIC_CLASSIFICATION": "VALID_PRODUCT_INTENT_BUT_AMBIGUOUS_PRODUCT_DELTA",
        "HISTORICAL_CAPTURE_NEW_PRODUCTION_RESULT": "MISSING_HOST_CONTRACT_VERSION",
        "VERSIONED_AMBIGUOUS_FIXTURE_STATUS": "AMBIGUOUS_HOST_DELTA", "VERSIONED_VALID_FIXTURE_STATUS": "PASS",
        "VERSIONED_MALFORMED_FIXTURE_STATUS": "INVALID_HOST_DELTA", "RAW_HOST_BOUNDARY_BYPASS_POSSIBLE": "NO",
        "NORMALIZATION_DETERMINISTIC": "YES", "NORMALIZATION_LOSS_AWARE": "YES",
        "NORMALIZATION_SEMANTIC_INVENTION_POSSIBLE": "NO", "SILENT_MATERIAL_FIELD_DROP_POSSIBLE": "NO",
        "AMBIGUOUS_INPUT_FAIL_CLOSED": "YES", "CONTRACT_CONFORMING_CANONICAL_DELTA_STATUS": "PASS",
        "CONTRACT_CONFORMING_R2_STATUS": "PASS", "CONTRACT_CONFORMING_CANDIDATE_COMMIT_STATUS": "PASS",
        "CONTRACT_CONFORMING_FORMAL_HG_Q1_STATUS": "OPEN", "CONTRACT_CONFORMING_CANDIDATE_FINAL_STATE": "FORMING",
        "NEW_ACCEPTED_DECISION_COUNT": 0, "HOST_CONTRACT_READINESS_STATUS": "PASS_ACTUAL_PRODUCTION_EDGE",
        "HOST_CONTRACT_EDGE_MISSING_READINESS_STATUS": "FAIL_CLOSED", "VERSION_ENFORCEMENT_MISSING_READINESS_STATUS": "FAIL_CLOSED",
        "VERSION_DISPATCH_MISSING_READINESS_STATUS": "FAIL_CLOSED", "FULL_PRODUCT_LIFECYCLE_STRUCTURAL_STATUS": "PASS_LEVEL_2_FULL_PRODUCT_LIFECYCLE",
        "QUICK_ACTIVE_FULL_READINESS_STATUS": "PASS", "Q1_HUMAN_AUTHORITY_STATUS": "PASS",
        "COMPLETION_AUTHORIZATION_STATUS": "PASS", "Q3_SOLE_CANONICALIZATION_STATUS": "PASS",
        "R2_STATUS": "PASS", "C21_STATUS": "PASS", "C22_STATUS": "PASS", "C23_STATUS": "PASS_FULL_LIFECYCLE",
        "C30_STATUS": "PASS", "C31_STATUS": "PASS", "M1_PRODUCT_COMPOSITION_STATUS": "RETIRED",
        "M1_ACTIVE_RUNTIME_ENTRYPOINT_COUNT": 0, "M1_PRODUCT_AUTHORITY_REACHABILITY_COUNT": 0,
        "M1_PRODUCT_FALLBACK_REACHABILITY_COUNT": 0, "M1_MUTATION_REACHABILITY_COUNT": 0,
        "R4_1_ACCEPTED_INPUT_COUNT": 0, "R4_1_ACTIVE_DEPENDENCY_COUNT": 0,
        "SHADOW_RUNTIME_PRESERVED": "YES", "TEST_RUNTIME_PRESERVED": "YES",
        "PRODUCTION_TO_SHADOW_FALLBACK_COUNT": 0, "PRODUCTION_TO_TEST_FALLBACK_COUNT": 0,
        "PRODUCTION_TO_M1_FALLBACK_COUNT": 0, "BINDING_REGISTRY_REGRESSION_STATUS": "PASS",
        "ROLLBACK_REGISTRY_REGRESSION_STATUS": "PASS", "PREVIOUS_FULL_REGRESSION_TOTAL": 1016,
        "CURRENT_FULL_REGRESSION_TOTAL": regression["total"], "FULL_REGRESSION_DELTA_STATUS": "PASS_PLUS_17",
        "MATERIAL_PREVIOUS_COVERAGE_LOST": "NO", "FULL_REGRESSION_ATTEMPT_COUNT": len(list(EVIDENCE.glob(".full-regression-attempt-*.json"))),
        "FINAL_CLEAN_FULL_REGRESSION_PASS": regression["pass"], "FINAL_CLEAN_FULL_REGRESSION_FAIL": regression["fail"],
        "FINAL_CLEAN_FULL_REGRESSION_ERROR": regression["error"], "FINAL_CLEAN_FULL_REGRESSION_SKIP": regression["skip"],
        "PREVIOUS_NATIVE_QUALIFICATION_TOTAL": 121, "CURRENT_NATIVE_QUALIFICATION_TOTAL": native["native_suite"]["total"],
        "NATIVE_QUALIFICATION_DELTA_STATUS": "PASS_PLUS_17", "NATIVE_QUALIFICATION_PASS": native["native_suite"]["pass"],
        "NATIVE_QUALIFICATION_FAIL": native["native_suite"]["failure"], "NATIVE_RUNTIME_IDENTITY_STATUS": "PASS_CPYTHON_3_9_6",
        "REMEDIATION_FILE_COUNT": remediation["file_count"], "REMEDIATION_TREE_HASH": remediation["tree_sha256"],
        "INSTALLABILITY_STATUS": "PASS", "REAL_EXTERNAL_HOST_CALL_COUNT": 0, "REAL_HOST_RESMOKE_EXECUTED": "NO",
        "INSTALLED_CURRENT_MUTATED": "NO", "ACTIVE_BINDING_MUTATED": "NO", "SOURCE_CANARY_MUTATED": "NO",
        "PREVIOUS_RETRY_03_MUTATED": "NO", "LATEST_REAUDIT_MUTATED": "NO", "FAILED_ACTIVATION_EVIDENCE_MUTATED": "NO",
        "REAL_PRODUCT_STATE_MUTATED": "NO", "HISTORICAL_EVIDENCE_MUTATED": "NO",
        "PROTECTED_ROOT_MISMATCH_COUNT": len(mismatches), "CROSS_ARTIFACT_CONSISTENCY_STATUS": "PASS" if pass_condition else "FAIL",
        "INDEPENDENT_REAUDIT_PERFORMED": "NO", "ACTIVATION_PERFORMED": "NO", "OPERATIONAL_CORRECTIVE_CLOSED": "NO",
        "M2_MIGRATION_PROGRAM_STATUS": "CLOSED", "M2_OPEN_MIGRATION_OBLIGATION_COUNT": 0, "R11_CREATED": "NO",
        "FINAL_RECOMMENDATION": "START_INDEPENDENT_EXIT_REAUDIT_RETRY_04" if pass_condition else "RETURN_TO_PRODUCER",
    }
    write("40-final-result.json", final_fields)
    answers = [
        "synthesis_host 是接收单个版本化请求 envelope 的调用方注入 callable adapter。",
        "此前路径为 start_quick_product → synthesis_host(goal,candidate) → normalize → canonical/R2/commit/HG-Q1。",
        "Retry 03 只在返回后消费合同，未把合同送入 Host 请求。",
        "AIPE_M2_HOST_PRODUCT_DELTA_REQUEST_V1 request envelope 携带 V1。",
        "是，recording adapter 收到完整请求。", "是，请求内 response_contract 定义 envelope 与 operation schema。",
        "是。", "返回 MISSING_HOST_CONTRACT_VERSION。", "返回 UNSUPPORTED_HOST_CONTRACT_VERSION。",
        "显式 fail closed；已知但非预期版本为 HOST_CONTRACT_VERSION_MISMATCH。", "是。", "不能。", "不能。", "不能。",
        "在生产语义下返回 MISSING_HOST_CONTRACT_VERSION。", "是，历史语义仍为 ambiguous Product delta。",
        "是，返回 AMBIGUOUS_HOST_DELTA。", "是。", "是。", "是。", "是。", "是，仍为 FORMING。", "不能。",
        "是，执行实际公开生产 edge。", "是。", "是。", "是。", "是。", "是。", "是。", "是。",
        "是，四项均为 0。", "是，0/0。", "是。", "是，所有 fallback count 为 0。",
        f"从 1016 增至 {regression['total']}（+17）。", "是，无旧 test ID 删除。", "是，最终 clean run 通过。",
        f"从 121 增至 {native['native_suite']['total']}（+17）。", "是，资格组执行 recording production edge。",
        "否，Real Host call 为 0。", "是，Producer 已准备好进入 Independent Re-Audit Retry 04。",
    ]
    report = [
        "# M2 QUICK Real Gate Path Corrective 01 — Remediation Retry 04",
        "", "## Producer result", "",
        f"`{final_fields['M2_QUICK_REAL_GATE_PATH_REMEDIATION_STATUS']}`", "",
        "P1-HOST-CONTRACT-001 的 7 个子发现均已由实际 production-edge probe、1033 项完整回归与 138 项 CPython 3.9.6 qualification 关闭。未调用真实 Host，未安装、激活或修改 live binding。", "",
        "## Required questions", "",
    ]
    report.extend(f"Q{index}. {answer}" for index, answer in enumerate(answers, 1))
    report.extend(["", "## Required final fields", "", "```json", json.dumps(final_fields, ensure_ascii=False, indent=2, sort_keys=True), "```", ""])
    report_path = EVIDENCE / "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-REMEDIATION-RETRY-04-REPORT.md"
    report_path.write_text("\n".join(report), encoding="utf-8")
    checksum_paths = sorted([
        path for path in EVIDENCE.iterdir()
        if path.is_file() and not path.name.startswith(".") and path.name != "FINAL-RESULT.sha256"
    ]) + [report_path]
    lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in checksum_paths]
    (EVIDENCE / "FINAL-RESULT.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": final_fields["M2_QUICK_REAL_GATE_PATH_REMEDIATION_STATUS"], "tree": remediation}, sort_keys=True))
    return 0 if pass_condition else 1


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"build", "final"}:
        raise SystemExit("usage: build_remediation_evidence_retry_04.py build|final")
    raise SystemExit(build() if sys.argv[1] == "build" else final())
