#!/usr/bin/env python3
"""Offline R7 relocation qualification runner with trusted-host bootstrap."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))
sys.path.insert(0, str(SKILL_ROOT))

from aipe_vnext_m2.governance.runtime_evidence import (  # noqa: E402
    _RuntimeEvidenceSourceSpec,
    _bootstrap_shadow_runtime_evidence_source_binding,
)


OWNER_MODULES = (
    "tests.m2.test_r7_relocatable_runtime_binding_corrective_03",
    "tests.m2.test_r7_runtime_trust_domain_corrective_02",
    "tests.m2.test_r7_gate_evidence_exact_binding_corrective_01",
    "tests.m2.test_r7_q1_q2_consumer",
    "tests.m2.contract.test_r7_scope_boundaries",
    # Persistent-runtime tests own/reset process-global binding state, so keep
    # them last and restore the qualification binding after the suite.
    "tests.m2.test_r7_production_runtime_bootstrap_corrective_04",
)


def _qualification_spec(aipe_root: Path, execution_id: str) -> _RuntimeEvidenceSourceSpec:
    root = Path(aipe_root).resolve(strict=True)
    r3 = root / "vnext-m2/implementation/M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1"
    r5 = root / "vnext-m2/implementation/M2-R5-HUMAN-REVIEW-PROJECTION-v0.1"
    r6 = root / "vnext-m2/implementation/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1"
    r6_audit = root / "vnext-m2/exit-audits/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/evidence"
    projection_run = r5 / "shadow/projection-runs/PROJECTION-R5-20260830T080000Z"
    r3_run = r3 / "shadow/runs/SHADOW-R3-20260829T012500Z"
    return _RuntimeEvidenceSourceSpec(
        execution_id=execution_id,
        candidate_repository_root=r3 / "shadow/candidates",
        sources={
            "candidate": r3 / (
                "shadow/candidates/R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z/"
                "versions/00000004/candidate.json"
            ),
            "decisions": r3_run / "input/shadow-input-manifest.json",
            "r5": r5 / "shadow/bindings/PROJECTION-R5-20260830T080000Z/r5-shadow-binding.json",
            "r6": r6_audit / "evidence-composition-binding.json",
            "projection": projection_run / "human-review-projection.yaml",
            "attention": projection_run / "human-attention-items.yaml",
            "decision_content": r3_run / "context/global-context.json",
            "reconciliation": r6_audit / "semantic-reconciliation.json",
            "revalidation": r6 / "evidence/r6-generic-scenario-corrective-06-revalidation.json",
        },
    )


def _bootstrap(aipe_root: Path, execution_id: str):
    return _bootstrap_shadow_runtime_evidence_source_binding(
        _qualification_spec(aipe_root, execution_id)
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--aipe-root", type=Path, required=True)
    parser.add_argument("--execution-id", default="R7_CORRECTIVE_03_RELOCATION_QUALIFICATION")
    parser.add_argument("--discover", action="store_true")
    parser.add_argument("modules", nargs="*", default=list(OWNER_MODULES))
    args = parser.parse_args()
    _bootstrap(args.aipe_root, args.execution_id)
    suite = unittest.TestSuite()
    loader = unittest.defaultTestLoader
    if args.discover:
        suite.addTests(loader.discover(str(SKILL_ROOT / "tests")))
    else:
        for module in args.modules:
            suite.addTests(loader.loadTestsFromName(module))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    from aipe_vnext_m2.gates import GateReviewConsumer
    from tests.m2.r7_corrective_04_fixtures import candidate, write_bundle
    from tests.m2.test_r7_runtime_trust_domain_corrective_02 import real_packet

    # Q1 and Q2 qualify different lifecycle candidates.  Bind a coherent
    # FORMING candidate for Q1, then restore the exact R5/R6-backed candidate
    # before Q2.  Both bindings are process-local qualification bindings here.
    with TemporaryDirectory() as temporary:
        q1_candidate = candidate(candidate_id="R7_CORRECTIVE_04_OWNER_Q1")
        q1_spec, _ = write_bundle(Path(temporary), q1_candidate, "R7_CORRECTIVE_04_OWNER_Q1")
        _bootstrap_shadow_runtime_evidence_source_binding(q1_spec)
        q1 = GateReviewConsumer.q1(q1_candidate, mode="SHADOW")
    binding = _bootstrap(args.aipe_root, args.execution_id)
    q2 = real_packet()
    payload = {
        "status": "PASS" if result.wasSuccessful() else "FAIL",
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "runtime_binding": binding.descriptor(),
        "skill_root": str(SKILL_ROOT),
        "normal_shadow_q1": {
            "readiness": q1["readiness"],
            "activation_state": q1["activation_state"],
            "trust_domain": q1["trace_anchors"]["evidence_trust_domain"],
        },
        "normal_shadow_q2": {
            "readiness": q2["readiness"],
            "activation_state": q2["activation_state"],
            "transition_allowed": q2["transition_allowed"],
            "trust_domain": q2["trace_anchors"]["evidence_trust_domain"],
        },
        "trust_bypass_negative": "PASS" if result.wasSuccessful() else "FAIL",
    }
    print("R7_RELOCATABLE_OWNER_RESULT=" + json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
