#!/usr/bin/env python3
"""AIPE M2 helper after shadow retirement of legacy M1 Product composition."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
LIB_ROOT = SKILL_ROOT / "scripts" / "lib"
sys.path.insert(0, str(LIB_ROOT))

REQUIRED_ASSETS = (
    "SKILL.md",
    "VERSION",
    "graphs/AIPE_M2_CONVERGENCE_GRAPH_V1.yaml",
    "graphs/AIPE_QUICK_CONVERGENCE_GRAPH_V1.yaml",
    "graphs/AIPE_SHARED_DELIVERY_GRAPH_V1.yaml",
    "policies/m2/r2-guardrail-registry-v1.yaml",
    "policies/m2/r7-q1-q2-consumer-cutover-policy-v1.yaml",
    "policies/m2/r8-product-completion-policy-v1.yaml",
    "policies/m2/r9-normal-convergence-policy-v1.yaml",
    "policies/m2/r10-m1-retirement-policy-v1.yaml",
    "contracts/schemas/AIPE_M2_PRODUCT_CANDIDATE_V1.yaml",
    "contracts/schemas/AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1.yaml",
)

ACTIVE_MODULES = (
    "aipe_vnext_m2.convergence.mode",
    "aipe_vnext_m2.synthesis.runner",
    "aipe_vnext_m2.normal.service",
    "aipe_vnext_m2.gates.consumer",
    "aipe_vnext_m2.gates.transition",
    "aipe_vnext_m2.completion.runner",
    "aipe_vnext_m2.completion.q3",
    "aipe_vnext_m2.completion.canonicalization",
    "aipe_vnext_m2.production.quick",
    "aipe_vnext_m2.gates.formal",
    "aipe_vnext_m2.compatibility.m1_guardrail",
    "aipe_vnext_m1.delivery.gates",
)

RETIRED_MODULES = (
    "aipe_vnext_m1.profiles.quick.aggregation",
    "aipe_vnext_m1.profiles.quick.product_model",
    "aipe_vnext_m1.regression.e2e",
)


def emit(command: str, status: str, **details: object) -> int:
    print(json.dumps({"command": command, "status": status, **details}, ensure_ascii=False,
                     indent=2, sort_keys=True))
    return 0 if status == "PASS" else 1


def load_yaml(path: Path):
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def preflight() -> int:
    missing_assets = [item for item in REQUIRED_ASSETS if not (SKILL_ROOT / item).is_file()]
    dependencies = {}
    missing_dependencies = []
    for name in ("PyYAML", "jsonschema"):
        try:
            dependencies[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            missing_dependencies.append(name)
    status = "PASS" if sys.version_info >= (3, 9) and not missing_assets and not missing_dependencies else "FAIL"
    return emit(
        "preflight", status, python=sys.version.split()[0], skill_root=str(SKILL_ROOT),
        missing_assets=missing_assets, installed_dependencies=dependencies,
        missing_dependencies=missing_dependencies, convergence_modes=["QUICK", "NORMAL"],
        default_convergence_mode="QUICK", legacy_product_composition="SHADOW_RETIRED_IN_R10_TREE",
    )


def validate() -> int:
    from aipe_vnext_m2.convergence.mode import ConvergenceMode
    from aipe_vnext_m2.kernel.graph import FORMAL_GATES
    from aipe_vnext_m2.retirement import retirement_status

    findings = []
    policy = load_yaml(SKILL_ROOT / "policies/m2/r10-m1-retirement-policy-v1.yaml")
    r9_policy = load_yaml(SKILL_ROOT / "policies/m2/r9-normal-convergence-policy-v1.yaml")
    modes = [item.value for item in ConvergenceMode]
    if modes != ["QUICK", "NORMAL"]:
        findings.append("CONVERGENCE_MODE_TOPOLOGY_CHANGED")
    if r9_policy.get("convergence_modes") != modes:
        findings.append("R9_MODE_POLICY_DRIFT")
    if list(FORMAL_GATES) != ["HG-Q1", "HG-Q2", "HG-Q3", "HG-D1", "HG-D2"]:
        findings.append("FORMAL_GATE_TOPOLOGY_CHANGED")
    for name in ACTIVE_MODULES:
        try:
            importlib.import_module(name)
        except Exception as exc:
            findings.append("ACTIVE_MODULE_IMPORT_FAILED:%s:%s" % (name, type(exc).__name__))
    loaded_retired = sorted(set(RETIRED_MODULES) & set(sys.modules))
    if loaded_retired:
        findings.append("RETIRED_MODULE_LOADED:" + ",".join(loaded_retired))
    for name in RETIRED_MODULES:
        try:
            spec = importlib.util.find_spec(name)
        except ModuleNotFoundError:
            spec = None
        if spec is not None:
            findings.append("RETIRED_MODULE_DISCOVERABLE:" + name)
    status_record = retirement_status()
    if status_record["authority_as_guardrail_not_generator"] is not True:
        findings.append("AUTHORITY_BOUNDARY_INVALID")
    if policy.get("status") != "SHADOW_RETIRED_IN_R10_TREE":
        findings.append("RETIREMENT_STATUS_INVALID")
    try:
        from aipe_vnext_m2.production.quick import probe_production_readiness
        production_readiness = probe_production_readiness()
    except Exception as exc:
        production_readiness = {"status": "FAIL", "reason": f"{type(exc).__name__}:{exc}"}
    if production_readiness.get("status") != "PASS":
        findings.append("PRODUCTION_QUICK_COMPOSITION_NOT_READY:" + str(production_readiness.get("reason")))
    elif (
        production_readiness.get("reason") != "PRODUCT_LIFECYCLE_READY"
        or production_readiness.get("proof_level") != "LEVEL_2_FULL_PRODUCT_LIFECYCLE"
    ):
        findings.append("PRODUCTION_QUICK_FULL_PRODUCT_LIFECYCLE_NOT_READY")
    return emit(
        "validate", "PASS" if not findings else "FAIL", findings=findings,
        convergence_modes=modes, default_convergence_mode="QUICK",
        formal_gates=list(FORMAL_GATES), active_product_candidate_models=["AIPE_PRODUCT_CANDIDATE_V1"],
        active_canonical_baselines=["AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1"],
        retired_modules=list(RETIRED_MODULES), loaded_retired_modules=loaded_retired,
        retirement=status_record, production_quick_readiness=production_readiness,
    )


def smoke() -> int:
    from aipe_vnext_m2.convergence.mode import dispatch_convergence, issue_convergence_context
    from aipe_vnext_m2.retirement import LegacyProductCompositionRetired, request_legacy_product_composition

    binding = "a" * 64
    quick = issue_convergence_context(context_id="r10-quick", mode="QUICK",
                                      assurance_profile="R10_SHADOW", active_execution_binding_hash=binding)
    normal = issue_convergence_context(context_id="r10-normal", mode="NORMAL",
                                       assurance_profile="R10_SHADOW", active_execution_binding_hash=binding)
    results = {
        "quick": dispatch_convergence(quick, quick=lambda: "AGENT_LED_HUMAN_STEERED", normal=lambda: "WRONG"),
        "normal": dispatch_convergence(normal, quick=lambda: "WRONG", normal=lambda: "HUMAN_LED_AGENT_ASSISTED"),
    }
    legacy_rejected = False
    try:
        request_legacy_product_composition("SUPPORTED_API_SMOKE")
    except LegacyProductCompositionRetired:
        legacy_rejected = True
    passed = results == {"quick": "AGENT_LED_HUMAN_STEERED", "normal": "HUMAN_LED_AGENT_ASSISTED"} and legacy_rejected
    return emit("smoke", "PASS" if passed else "FAIL", convergence=results,
                legacy_product_composition_rejected=legacy_rejected, external_side_effects=False)


def self_audit() -> int:
    return validate()


def main() -> int:
    parser = argparse.ArgumentParser(description="AIPE M2 Skill-local helper")
    parser.add_argument("command", choices=("preflight", "validate", "smoke", "self-audit"))
    args = parser.parse_args()
    return {"preflight": preflight, "validate": validate, "smoke": smoke,
            "self-audit": self_audit}[args.command]()


if __name__ == "__main__":
    raise SystemExit(main())
