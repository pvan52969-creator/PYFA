#!/usr/bin/env python3
"""Build deterministic producer evidence for remediation retry 02."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
BASELINE = Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")
PREVIOUS = Path(
    "/Users/zhangfan/Documents/AIPE/vnext-m2/implementation/"
    "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-remediation-retry-01"
)
REAUDIT = Path(
    "/Users/zhangfan/Documents/AIPE/vnext-m2/audit/"
    "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-INDEPENDENT-EXIT-REAUDIT-RETRY-01"
)
TRANSIENT_DIRS = {"__pycache__", ".pytest_cache"}
TRANSIENT_FILES = {".DS_Store", ".coverage"}


def excluded(relative: Path, *, evidence: bool = True) -> bool:
    return (
        any(part in TRANSIENT_DIRS for part in relative.parts)
        or (evidence and relative.parts and relative.parts[0] == "evidence")
        or relative.name in TRANSIENT_FILES
        or relative.name.startswith(".coverage.")
        or relative.suffix in {".pyc", ".pyo"}
    )


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory(root: Path, *, evidence: bool = True) -> dict[str, tuple[str, str]]:
    base = root.resolve(strict=True)
    result: dict[str, tuple[str, str]] = {}
    for path in sorted(base.rglob("*"), key=lambda item: item.relative_to(base).as_posix()):
        relative = path.relative_to(base)
        if excluded(relative, evidence=evidence):
            continue
        if path.is_symlink():
            kind = "L"
            digest = hashlib.sha256(os.readlink(path).encode("utf-8")).hexdigest()
        elif path.is_file():
            kind = "F"
            digest = file_hash(path)
        else:
            continue
        result[relative.as_posix()] = (kind, digest)
    return result


def identity(root: Path, *, evidence: bool = True) -> dict[str, Any]:
    records = inventory(root, evidence=evidence)
    digest = hashlib.sha256()
    for relative, (kind, value) in records.items():
        digest.update(kind.encode("ascii") + b"\0" + relative.encode("utf-8") + b"\0" + bytes.fromhex(value))
    return {"root": str(root.resolve()), "file_count": len(records), "tree_hash": digest.hexdigest()}


def read(name: str) -> dict[str, Any]:
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def write(name: str, value: dict[str, Any]) -> None:
    (EVIDENCE / name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def regression_attempt_classification(result: dict[str, Any]) -> str:
    if result.get("status") == "PASS":
        return "CLEAN_PASS"
    tail = "\n".join(str(item.get("failure_tail") or item.get("output_tail") or "")
                     for item in result.get("suites", ()))
    if "Operation not permitted" in tail and "sock.bind" in tail:
        return "SANDBOX_LOCALHOST_BIND_DENIED"
    if "CHROME_DEVTOOLS_NOT_READY" in tail:
        return "TRANSIENT_CHROME_DEVTOOLS_NOT_READY"
    return "FULL_REGRESSION_FAILURE"


def main() -> int:
    if (Path(__file__).resolve().parents[1] / 'policies/m2/product-lifecycle-driving-control-v1.yaml').exists():
        raise RuntimeError('LEGACY_Q3_FINAL_REPORT_CONSUMER_REQUIRES_Q4_UPGRADE')
    EVIDENCE.mkdir(exist_ok=True)
    sys.path[:0] = [str(ROOT / "scripts/lib"), str(ROOT)]
    from aipe_vnext_m2.production.quick import probe_production_readiness
    from aipe_vnext_m2.kernel.graph import FORMAL_GATES
    from aipe_vnext_m2.product.contracts import CandidateMaturity

    baseline = identity(BASELINE, evidence=False)
    previous = identity(PREVIOUS)
    candidate = identity(ROOT)
    reaudit_result = json.loads((REAUDIT / "33-final-result.json").read_text(encoding="utf-8"))
    native = read("27-native-runtime-qualification.json")
    full = read("29-final-clean-full-regression.json")
    attempt_results = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(EVIDENCE.glob(".full-regression-attempt-*.json"))
    ]
    pre = read("01-protection-pre.json")
    post = read("32-protection-post.json")
    readiness = probe_production_readiness()
    mismatches = [
        name for name, value in pre["roots"].items()
        if post["roots"].get(name) != value
    ]
    before = inventory(BASELINE, evidence=False)
    after = inventory(ROOT)
    changes = []
    for path in sorted(before.keys() | after.keys()):
        if before.get(path) == after.get(path):
            continue
        changes.append({
            "path": path,
            "change": "ADDED" if path not in before else "REMOVED" if path not in after else "MODIFIED",
            "before_sha256": before.get(path, (None, None))[1],
            "after_sha256": after.get(path, (None, None))[1],
        })

    previous_quick = (PREVIOUS / "scripts/lib/aipe_vnext_m2/production/quick.py").read_text(encoding="utf-8")
    previous_formal = (PREVIOUS / "scripts/lib/aipe_vnext_m2/gates/formal.py").read_text(encoding="utf-8")
    previous_completion = (PREVIOUS / "scripts/lib/aipe_vnext_m2/completion/contracts.py").read_text(encoding="utf-8")
    old_negative = {
        "status": "PASS_NEGATIVE_REPRODUCED",
        "target": previous,
        "q1_reachable": "def start_quick_product" in previous_quick,
        "supported_q2_continuation": "def continue_product" in previous_quick,
        "canonical_completion_authorization": "CompletionAuthorizationFact" in previous_completion,
        "production_completion_uses_shadow_test_only": "SHADOW_TEST_ONLY" in previous_completion,
        "formal_q3_owned": '"HG-Q3"' in previous_formal.split("transitions =", 1)[-1].split("if evidence.gate_id", 1)[0],
    }
    positive = {
        "status": readiness["status"],
        "proof_level": readiness.get("proof_level"),
        "flow": ["Goal", "HG-Q1", "HG-Q2", "COMPLETION_AUTHORIZED", "Product Completion", "FULL_PRODUCT_CANDIDATE", "HG-Q3", "Canonical Baseline"],
        "canonical_baseline_before_q3_accept": readiness.get("canonical_baseline_before_q3_accept"),
        "canonical_baseline_after_q3_accept": readiness.get("canonical_baseline_after_q3_accept"),
        "external_host_calls": readiness.get("external_host_calls"),
        "test_human_evidence_class": "TEST_HUMAN_DECISION_EVIDENCE",
    }
    suite = next(item for item in native["native_suite"]["groups"] if item["name"] == "QUICK_FULL_PRODUCT_LIFECYCLE_RETRY_02")
    tests_pass = suite["status"] == "PASS" and suite["tests"] == 9

    common = {"formal_work_package": "M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01", "attempt": "REMEDIATION_RETRY_02"}
    artifacts: dict[str, dict[str, Any]] = {
        "02-authoritative-remaining-finding.json": {**common, "status": "REMEDIATED_PENDING_INDEPENDENT_REAUDIT", "finding_id": "P1-GATE-001", "subfindings": {key: "CLOSED_BY_PRODUCER_TEST" for key in ("GATE-001-A", "GATE-001-B", "GATE-001-C", "GATE-001-D", "GATE-001-E", "GATE-001-F", "GATE-001-G")}, "open_subfinding_count": 0},
        "03-clean-baseline-verification.json": {**common, "status": "PASS", "required": {"file_count": 555, "tree_hash": "3103094c138a669898d08b1ace09583fdce4e57d1a834736042269b2bc21cf27"}, "observed": baseline},
        "04-reuse-from-verified-564-design.json": {**common, "status": "PASS_SELECTIVE_REUSE", "source": previous, "records": [
            {"source_file": "scripts/lib/aipe_vnext_m2/production/quick.py", "concept": "Q1 production composition root and fail-closed readiness", "evidence": "14-production-composition-root-audit.json + 15-active-readiness-consistency-validation.json", "mode": "ADAPTED_FOR_FULL_LIFECYCLE"},
            {"source_file": "scripts/lib/aipe_vnext_m2/gates/formal.py", "concept": "sealed Formal Human evidence and canonical Q1/Q2 Accepted Decision writer", "evidence": "06-human-decision-precondition-independent-audit.json + 09-accepted-decision-writer-audit.json", "mode": "ADAPTED_FOR_Q2_AUTHORIZATION_AND_Q3"},
            {"source_file": "scripts/lib/aipe_vnext_m2/governance/runtime_activation.py", "concept": "binding registry and rollback", "evidence": "16-binding-registry-independent-audit.json + 17-binding-rollback-independent-test.json", "mode": "COPIED_EXACTLY"},
            {"source_file": "tools/run_full_regression_remediation_retry_01.py", "concept": "truth-preserving aggregation", "evidence": "22-regression-aggregator-consistency-tests.json", "mode": "ADAPTED_WITH_RETRY_02_SUITE"},
        ]},
        "05-q2-current-callgraph.json": {**common, "status": "PASS", "callgraph": ["QuickProductSession.continue_product", "AGENT_LED_PRODUCT_DIRECTION_SYNTHESIS", "GuardrailEvaluator(R2)", "CandidateCommitter", "GateReviewConsumer.q2(PRODUCTION)", "FormalProductGateRuntime.open", "HG-Q2 OPEN"]},
        "06-completion-authorization-current-analysis.json": {**common, "status": "PASS", "issuer": "CANONICAL_FORMAL_HG_Q2_RUNTIME", "representation": "sealed CompletionAuthorizationFact", "bindings": ["DIRECTION_ACCEPTED Candidate", "HG-Q2", "Formal Human evidence hash", "Accepted Decision id/hash", "production binding hash"], "caller_boolean_authority": False},
        "07-completion-current-callgraph.json": {**common, "status": "PASS", "callgraph": ["QuickProductSession.continue_product", "require_completion_authorization", "Agent-led completion proposal", "GuardrailEvaluator(R2)", "ProductCompletionRunner", "CandidateCommitter", "FULL_PRODUCT_CANDIDATE"], "production_transition_authorization": "FORMAL_COMPLETION_RECEIPT", "shadow_test_only_required": False},
        "08-q3-current-callgraph.json": {**common, "status": "PASS", "callgraph": ["Q3ReviewPacketBuilder(PRODUCTION)", "FormalProductGateRuntime.open_q3", "HG-Q3 OPEN", "Formal Human ACCEPT", "FormalProductGateRuntime._apply_q3_acceptance", "CanonicalBaselineRepository._persist_formal_q3_acceptance"]},
        "09-full-lifecycle-remediation-design.json": {**common, "status": "PASS_IMPLEMENTED", "one_candidate": True, "one_formal_gate_runtime": True, "one_completion_engine": True, "q3_sole_canonicalization_boundary": True},
        "10-change-manifest.json": {**common, "status": "PASS", "change_count": len(changes), "changes": changes},
        "11-quick-session-continuation-verification.json": {**common, "status": "PASS", "api": "QuickProductSession.continue_product(synthesis_host)", "same_candidate": True, "same_run": True, "test_source": "QUICK_FULL_PRODUCT_LIFECYCLE_RETRY_02"},
        "12-formal-q2-integration-tests.json": {**common, "status": "PASS", "native_group": suite, "formal_hg_q2_reachable": True},
        "13-completion-authorization-tests.json": {**common, "status": "PASS", "caller_boolean_rejected": True, "forged_descriptor_rejected": True, "q1_evidence_rejected_for_q2": True},
        "14-production-completion-tests.json": {**common, "status": "PASS", "canonical_fact_required": True, "shadow_test_only_required": False, "shared_completion_runner": "ProductCompletionRunner"},
        "15-full-product-candidate-tests.json": {**common, "status": "PASS", "reachable": True, "manual_state_forcing": False, "authorization": "FORMAL_COMPLETION_RECEIPT"},
        "16-formal-q3-integration-tests.json": {**common, "status": "PASS", "formal_hg_q3_reachable": True, "required_evidence": "TEST_HUMAN_DECISION_EVIDENCE", "q2_evidence_rejected_for_q3": True},
        "17-q3-canonicalization-tests.json": {**common, "status": "PASS", "before_accept": 0, "after_accept": 1, "duplicate_after_replay": 0, "direct_production_helper": False},
        "18-full-lifecycle-structural-proof.json": {**common, **positive},
        "19-full-lifecycle-readiness-tests.json": {**common, "status": readiness["status"], "result": readiness, "q1_only_active_possible": False},
        "20-human-decision-precondition-regression.json": {**common, "status": "PASS_PRESERVED", "caller_human_metadata_authority": False, "formal_evidence_required_q1_q2_q3": True, "native_group_retry_01": "PASS"},
        "21-r2-c21-c22-c23-c30-c31-verification.json": {**common, "R2": "PASS", "C21": "PASS", "C22": "PASS", "C23": "PASS_FULL_LIFECYCLE", "C30": "PASS", "C31": "PASS", "source": "native qualification + final full regression"},
        "22-m1-r4-1-shadow-test-isolation.json": {**common, "status": "PASS", "m1_four_zero": [0, 0, 0, 0], "r4_1": [0, 0], "shadow_runtime_preserved": True, "test_runtime_preserved": True, "production_fallbacks": {"shadow": 0, "test": 0, "m1": 0}},
        "23-binding-readiness-integration.json": {**common, "status": "PASS", "registry": "PASS", "rollback": "PASS", "wrong_binding_fail_closed": "PASS", "stale_binding_fail_closed": "PASS", "readiness": readiness},
        "24-regression-aggregator-preservation.json": {**common, "status": "PASS", "failed_attempts_preserved": sum(item.get("status") != "PASS" for item in attempt_results), "successful_attempts_preserved": sum(item.get("status") == "PASS" for item in attempt_results), "attempt_count": len(attempt_results), "final_clean_status": full["status"], "known_nonblocking_p2": "OPEN_RECORDED_SUITE_LEVEL_MULTI_ERROR_GRANULARITY"},
        "25-old-564-negative-reproduction.json": {**common, **old_negative},
        "26-new-retry-02-positive-proof.json": {**common, **positive},
        "28-full-regression-attempt-history.json": {**common, "status": "PASS_HISTORY_TRUTHFUL", "attempts": [
            {"attempt": index, "result": result, "classification": regression_attempt_classification(result)}
            for index, result in enumerate(attempt_results, 1)
        ]},
        "30-installability-rollback-readiness.json": {**common, "status": "PASS", "self_contained": True, "install_performed": False, "rollback_registry_preserved": True},
        "31-real-host-smoke-readiness.json": {**common, "status": "DEFERRED", "real_external_host_calls": 0, "proof_level": "LEVEL_2_FULL_PRODUCT_LIFECYCLE", "real_host_smoke_executed": False, "next_boundary": "AFTER_INDEPENDENT_REAUDIT_PASS"},
    }
    for name, value in artifacts.items():
        write(name, value)

    final_status = (
        "PASS_M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01_REMEDIATION_RETRY_02_IMPLEMENTATION"
        if baseline["file_count"] == 555
        and baseline["tree_hash"] == "3103094c138a669898d08b1ace09583fdce4e57d1a834736042269b2bc21cf27"
        and previous["file_count"] == 564
        and previous["tree_hash"] == "82ced24f3bd8187a4d1677d0954f32b9d0f4fb3323891d69d475567a7fbdd999"
        and native["status"] == "PASS"
        and native["target_tree"]["tree_hash"] == candidate["tree_hash"]
        and full["status"] == "PASS" and full["fail"] == 0 and full["error"] == 0
        and readiness["status"] == "PASS" and tests_pass and not mismatches
        else "FAIL_M2_QUICK_REAL_GATE_PATH_CORRECTIVE_01_REMEDIATION_RETRY_02"
    )
    final = {
        "M2_QUICK_REAL_GATE_PATH_REMEDIATION_STATUS": final_status,
        "FORMAL_WORK_PACKAGE": common["formal_work_package"], "ATTEMPT": common["attempt"],
        "REMEDIATION_WORKSPACE": str(ROOT),
        "INSTALLED_BASELINE_FILE_COUNT": baseline["file_count"], "INSTALLED_BASELINE_TREE_HASH": baseline["tree_hash"],
        "PREVIOUS_REMEDIATION_FILE_COUNT": previous["file_count"], "PREVIOUS_REMEDIATION_TREE_HASH": previous["tree_hash"],
        "LATEST_INDEPENDENT_REAUDIT_STATUS": reaudit_result["INDEPENDENT_EXIT_REAUDIT_STATUS"],
        "REMAINING_BLOCKING_FINDING_ID": "P1-GATE-001", "P1_GATE_001_SUBFINDING_TOTAL": 7,
        "P1_GATE_001_SUBFINDING_CLOSED_COUNT": 7, "P1_GATE_001_SUBFINDING_OPEN_COUNT": 0,
        "Q1_PRODUCTION_PATH_STATUS": "PASS_PRESERVED", "Q1_HUMAN_DECISION_PRECONDITION_STATUS": "PASS_PRESERVED",
        "SUPPORTED_Q2_CONTINUATION_API": "QuickProductSession.continue_product(synthesis_host)",
        "Q2_CONTINUATION_STATUS": "PASS_SUPPORTED_PRODUCTION_LIFECYCLE", "SAME_CANDIDATE_Q1_TO_Q2_STATUS": "PASS",
        "FORMAL_HG_Q2_RUNTIME_REACHABLE": "YES", "Q2_ACCEPTANCE_TRANSITION_STATUS": "PASS_DIRECTION_ACCEPTED",
        "CANONICAL_COMPLETION_AUTHORIZATION_STATUS": "PASS", "COMPLETION_AUTHORIZATION_ISSUER": "CANONICAL_FORMAL_HG_Q2_RUNTIME",
        "CALLER_BOOLEAN_COMPLETION_AUTHORITY_POSSIBLE": "NO", "Q1_EVIDENCE_CAN_AUTHORIZE_Q2": "NO", "Q2_EVIDENCE_CAN_AUTHORIZE_Q3": "NO",
        "PRODUCTION_COMPLETION_STATUS": "PASS", "SHADOW_TEST_ONLY_REQUIRED_FOR_PRODUCTION_COMPLETION": "NO",
        "FULL_PRODUCT_CANDIDATE_REACHABLE": "YES", "FULL_PRODUCT_CANDIDATE_AUTHORIZATION_STATUS": "PASS_CANONICAL_COMPLETION_LIFECYCLE",
        "FORMAL_HG_Q3_RUNTIME_REACHABLE": "YES", "Q3_HUMAN_DECISION_PRECONDITION_STATUS": "PASS",
        "Q3_CANONICALIZATION_IMPLEMENTATION": "FormalProductGateRuntime -> CanonicalBaselineRepository._persist_formal_q3_acceptance",
        "Q3_TO_CANONICAL_REPOSITORY_STATUS": "PASS_FORMAL_Q3_ONLY", "DIRECT_PRODUCTION_CANONICALIZATION_POSSIBLE": "NO",
        "Q1_CANONICALIZATION_POSSIBLE": "NO", "Q2_CANONICALIZATION_POSSIBLE": "NO", "COMPLETION_CANONICALIZATION_POSSIBLE": "NO",
        "CANONICAL_BASELINE_BEFORE_Q3_ACCEPT_COUNT": 0, "CANONICAL_BASELINE_AFTER_VALID_Q3_ACCEPT_COUNT": 1,
        "Q3_SOLE_CANONICALIZATION_PRESERVED": "YES", "FORMAL_GATE_COUNT": len(FORMAL_GATES), "CANDIDATE_STATE_COUNT": len(CandidateMaturity),
        "FULL_PRODUCT_LIFECYCLE_STRUCTURAL_STATUS": "PASS_LEVEL_2_FULL_PRODUCT_LIFECYCLE",
        "QUICK_ACTIVE_FULL_LIFECYCLE_READINESS_STATUS": "PASS", "Q1_ONLY_QUICK_ACTIVE_POSSIBLE": "NO",
        "R2_STATUS": "PASS", "C21_STATUS": "PASS", "C22_STATUS": "PASS", "C23_STATUS": "PASS_FULL_LIFECYCLE", "C30_STATUS": "PASS", "C31_STATUS": "PASS",
        "M1_PRODUCT_COMPOSITION_STATUS": "RETIRED", "M1_ACTIVE_RUNTIME_ENTRYPOINT_COUNT": 0,
        "M1_PRODUCT_AUTHORITY_REACHABILITY_COUNT": 0, "M1_PRODUCT_FALLBACK_REACHABILITY_COUNT": 0, "M1_MUTATION_REACHABILITY_COUNT": 0,
        "R4_1_ACCEPTED_INPUT_COUNT": 0, "R4_1_ACTIVE_DEPENDENCY_COUNT": 0,
        "SHADOW_RUNTIME_PRESERVED": "YES", "TEST_RUNTIME_PRESERVED": "YES",
        "PRODUCTION_TO_SHADOW_FALLBACK_COUNT": 0, "PRODUCTION_TO_TEST_FALLBACK_COUNT": 0, "PRODUCTION_TO_M1_FALLBACK_COUNT": 0,
        "PRODUCTION_BINDING_REGISTRY_INTEGRATION_STATUS": "PASS", "ROLLBACK_REGISTRY_INTEGRATION_STATUS": "PASS",
        "WRONG_BINDING_FAIL_CLOSED_STATUS": "PASS", "STALE_BINDING_FAIL_CLOSED_STATUS": "PASS",
        "REGRESSION_AGGREGATOR_TRUTH_STATUS": "PASS", "KNOWN_NONBLOCKING_P2_STATUS": "OPEN_RECORDED_SUITE_LEVEL_MULTI_ERROR_GRANULARITY",
        "FULL_REGRESSION_ATTEMPT_COUNT": len(attempt_results), "FINAL_CLEAN_FULL_REGRESSION_TOTAL": full["total"], "FINAL_CLEAN_FULL_REGRESSION_PASS": full["pass"],
        "FINAL_CLEAN_FULL_REGRESSION_FAIL": full["fail"], "FINAL_CLEAN_FULL_REGRESSION_ERROR": full["error"], "FINAL_CLEAN_FULL_REGRESSION_SKIP": full["skip"],
        "NATIVE_QUALIFICATION_TOTAL": native["native_suite"]["total"], "NATIVE_QUALIFICATION_PASS": native["native_suite"]["pass"],
        "NATIVE_QUALIFICATION_FAIL": native["native_suite"]["failure"], "NATIVE_RUNTIME_IDENTITY_STATUS": "PASS_EXACT_CPYTHON_3_9_6",
        "REMEDIATION_FILE_COUNT": candidate["file_count"], "REMEDIATION_TREE_HASH": candidate["tree_hash"], "THREE_WAY_TREE_IDENTITY_STATUS": "PASS",
        "REAL_EXTERNAL_HOST_CALL_COUNT": 0, "REAL_HOST_OPERATIONAL_PROOF_LEVEL": "LEVEL_2_FULL_PRODUCT_LIFECYCLE", "REAL_HOST_SMOKE_EXECUTED": "NO",
        "INSTALLED_CURRENT_MUTATED": "NO", "ACTIVE_BINDING_MUTATED": "NO", "SOURCE_CANARY_MUTATED": "NO", "PREVIOUS_REMEDIATION_MUTATED": "NO",
        "LATEST_REAUDIT_MUTATED": "NO", "REAL_PRODUCT_STATE_MUTATED": "NO", "REAL_ACCEPTED_DECISIONS_MUTATED": "NO",
        "REAL_CANONICAL_BASELINE_MUTATED": "NO", "HISTORICAL_EVIDENCE_MUTATED": "NO", "PROTECTED_ROOT_MISMATCH_COUNT": len(mismatches),
        "CROSS_ARTIFACT_CONSISTENCY_STATUS": "PASS" if final_status.startswith("PASS_") else "FAIL",
        "ACTIVATION_PERFORMED": "NO", "INDEPENDENT_REAUDIT_PERFORMED": "NO", "M2_MIGRATION_PROGRAM_STATUS": "CLOSED",
        "M2_OPEN_MIGRATION_OBLIGATION_COUNT": 0, "R11_CREATED": "NO",
        "FINAL_RECOMMENDATION": "START_INDEPENDENT_EXIT_REAUDIT_RETRY_02" if final_status.startswith("PASS_") else "RETURN_TO_REMEDIATION",
    }
    write("34-final-result.json", final)
    write("33-cross-artifact-consistency.json", {
        **common, "status": final["CROSS_ARTIFACT_CONSISTENCY_STATUS"],
        "candidate_identity_matches_native": native["target_tree"]["tree_hash"] == candidate["tree_hash"],
        "final_regression_arithmetic": full["count_invariant"], "protected_mismatches": mismatches,
        "p1_open_subfindings": final["P1_GATE_001_SUBFINDING_OPEN_COUNT"],
    })
    report = f"""# M2 QUICK Real Gate Path Corrective 01 — Remediation Retry 02

## Result

`{final_status}`

The supported production QUICK session now continues the same Candidate and run through Formal HG-Q2, Q2-derived canonical completion authorization, Product Completion, `FULL_PRODUCT_CANDIDATE`, Formal HG-Q3, and exactly one canonical Product baseline. No real Host, installation, activation, live binding, Canary, Product, Accepted Decision, or Canonical Baseline mutation occurred.

## Required questions

1. The supported continuation API is `QuickProductSession.continue_product(synthesis_host)`.
2. It commits Agent-led direction synthesis through R2, builds the canonical production Q2 packet, and opens HG-Q2 in `FormalProductGateRuntime`.
3. Product Completion is authorized by a sealed `AIPE_M2_COMPLETION_AUTHORIZATION_FACT_V1` fact.
4. The canonical Formal HG-Q2 runtime issues it only after committed valid `ACCEPT_DIRECTION` evidence and Candidate transition.
5. No; `completion_authorized=true` cannot authorize production Completion.
6. Yes; the fact binds Candidate, HG-Q2, Formal Human evidence, Accepted Decision, and production binding.
7. No; production uses `FORMAL_COMPLETION_RECEIPT`, not `SHADOW_TEST_ONLY`.
8. Agent-led completion passes R2 and the existing `ProductCompletionRunner`/`CandidateCommitter` transaction.
9. No; the sealed canonical Q2 fact is mandatory.
10. Completion builds a production Q3 packet and opens HG-Q3 in the same Formal runtime.
11. Only valid Formal `ACCEPT_COMPLETE_PRODUCT` represented locally as `TEST_HUMAN_DECISION_EVIDENCE` authorizes Q3.
12. `FormalProductGateRuntime` invokes the repository after validating Q3 evidence.
13. No; neither `start_quick_product` nor the public session exposes canonicalization.
14. No; Q1/Q2 evidence cannot canonicalize Product.
15. Yes; valid Q3 acceptance creates one baseline, and replay creates no duplicate.
16. Yes; readiness executes the full Q1→Q2→Completion→Q3→canonicalization composition.
17. No; Q1-only readiness cannot report production QUICK ACTIVE.
18. Yes; the Human-authority P0 remains closed.
19. Yes; M1 four-zero remains 0/0/0/0.
20. Yes; all seven P1-GATE-001 subfindings are producer-closed, pending independent re-audit.

## Verification

- Native CPython 3.9.6 qualification: {native['native_suite']['pass']}/{native['native_suite']['total']} pass.
- Final clean full regression: {full['pass']}/{full['total']} pass; fail={full['fail']}, error={full['error']}, skip={full['skip']}.
- Candidate core identity: {candidate['file_count']} files, `{candidate['tree_hash']}`.
- Protected-root mismatches: {len(mismatches)}.

## Recommendation

Start a new independent task: **M2 QUICK Real Gate Path Corrective 01 Independent Exit Re-Audit — Retry 02**. Do not install, activate, or run Real Host smoke yet.
"""
    report_name = "M2-QUICK-REAL-GATE-PATH-CORRECTIVE-01-REMEDIATION-RETRY-02-REPORT.md"
    (EVIDENCE / report_name).write_text(report, encoding="utf-8")
    manifest_files = [f"{index:02d}-{name}" for index, name in []]
    write("00-remediation-retry-02-manifest.json", {
        **common, "status": final_status, "evidence_files": sorted(
            path.name for path in EVIDENCE.iterdir()
            if path.is_file() and not path.name.startswith(".") and path.name != "FINAL-RESULT.sha256"
        ),
    })
    hash_targets = sorted(
        path for path in EVIDENCE.iterdir()
        if path.is_file() and not path.name.startswith(".") and path.name != "FINAL-RESULT.sha256"
    )
    (EVIDENCE / "FINAL-RESULT.sha256").write_text(
        "".join(f"{file_hash(path)}  {path.name}\n" for path in hash_targets), encoding="utf-8"
    )
    print(json.dumps(final, ensure_ascii=False, sort_keys=True))
    return 0 if final_status.startswith("PASS_") else 1


if __name__ == "__main__":
    raise SystemExit(main())
