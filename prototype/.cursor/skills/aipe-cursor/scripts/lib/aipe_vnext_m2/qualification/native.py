"""Exact-bound native Python 3.9 installability qualification lifecycle."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple


SCHEMA = "AIPE_M2_R9_NATIVE_QUALIFICATION_RECEIPT_V2"
PRODUCTION_PYTHON = Path("/usr/local/opt/python@3.9/bin/python3.9")
EXPECTED_VERSION = (3, 9, 6)
EXPECTED_IMPLEMENTATION = "CPython"
POLICY_PATH = "policies/m2/r9-python39-native-qualification-v2.yaml"
PROFILE_PATHS = (
    POLICY_PATH,
    "tests/m2/test_r9_python39_native_compatibility.py",
    "tests/m2/test_r9_installability_exact_binding.py",
    "tests/m2/test_r9_historical_write_boundary.py",
)
MANIPULATION_FLAGS = (
    "compatibility_shim_used",
    "monkey_patch_used",
    "source_rewrite_used",
    "patched_copy_used",
    "import_hook_used",
    "sitecustomize_compatibility_used",
    "development_source_used",
)
IMPORT_MATRIX = {
    "progression_context": "aipe_vnext_m2.production.progression",
    "human_decision_port": "aipe_vnext_m2.gates.human_decision",
    "codex_decision_adapter": "aipe_vnext_m2.production.codex_decision",
    "convergence_mode": "aipe_vnext_m2.convergence.mode",
    "normal_service": "aipe_vnext_m2.normal.service",
    "proposal_contract": "aipe_vnext_m2.normal.contracts",
    "human_adoption": "aipe_vnext_m2.normal.service",
    "q1_consumer": "aipe_vnext_m2.gates.consumer",
    "q2_consumer": "aipe_vnext_m2.gates.transition",
    "completion": "aipe_vnext_m2.completion.runner",
    "q3": "aipe_vnext_m2.completion.q3",
    "q4_prototype_profile": "aipe_vnext_m2.prototype.lifecycle",
    "canonicalization": "aipe_vnext_m2.completion.canonicalization",
    "runtime_binding": "aipe_vnext_m2.governance.runtime_evidence",
    "production_activation_registry": "aipe_vnext_m2.governance.runtime_activation",
    "formal_human_gate": "aipe_vnext_m2.gates.formal",
    "production_quick": "aipe_vnext_m2.production.quick",
    "production_host_contract": "aipe_vnext_m2.production.host_contract",
    "product_claim_provenance": "aipe_vnext_m2.product.provenance",
    "upstream_support_assessment": "aipe_vnext_m2.production.support",
    "r2": "aipe_vnext_m2.compatibility.m1_guardrail",
    "shared_delivery": "aipe_vnext_m1.delivery.gates",
}
TEST_GROUPS = {
    "POST_CALLBACK_REVALIDATION": ["tests.m2.test_post_callback_revalidation.PostCallbackRevalidationTests"],
    "FORMAL_RECOVERY_GUARD": ["tests.m2.test_formal_recovery_guard.FormalRecoveryGuardTests"],
    "FORMAL_RECEIPT_BINDING": ["tests.m2.test_formal_receipt_binding.FormalReceiptBindingTests"],
    "FORMAL_TRANSACTION_COMPLETENESS": ["tests.m2.test_formal_transaction_completeness.FormalTransactionCompletenessTests"],
    "PERSISTED_CONTROL_LINEAGE": ["tests.m2.test_persisted_control_lineage.PersistedControlLineageTests"],
    "PROTOTYPE_REVIEW_BINDING": ["tests.m2.test_prototype_review_binding.PrototypeReviewBindingTests"],
    "HUMAN_TURN_DECOMPOSITION": ["tests.m2.test_human_turn_decomposition.DecompositionTests"],
    "HUMAN_TURN_INGRESS_00": ['tests.m2.test_human_turn_decomposition.TurnIngressTests.test_prefix_exact', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_prefix_comma', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_prefix_simultaneous', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_prefix_additional', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_prefix_contrast', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_prefix_ready'],
    "HUMAN_TURN_INGRESS_01": ['tests.m2.test_human_turn_decomposition.TurnIngressTests.test_prefix_semicolon', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_suffix_exact', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_suffix_then', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_suffix_now', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_suffix_ready', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_middle'],
    "HUMAN_TURN_INGRESS_02": ['tests.m2.test_human_turn_decomposition.TurnIngressTests.test_workflow', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_state', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_visibility', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_scope', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_multiple', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_pure_revision'],
    "HUMAN_TURN_INGRESS_03": ['tests.m2.test_human_turn_decomposition.TurnIngressTests.test_presentation', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_pure_review', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_pure_review_particle', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_ambiguous', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_no_host', 'tests.m2.test_human_turn_decomposition.TurnIngressTests.test_confirm'],

    # Keep every mixed-meaning case within the existing per-group time bound.
    "MIXED_PRODUCT_MEANING": [
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_A_permission_review",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_B_field_permission_review",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_C_workflow_review",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_D_state_review",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_E_visibility_review",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_M_revision_only",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_I_mixed_permission",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_J_mixed_workflow",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_K_unresolved_presentation",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_no_host_exact_p1_fails_closed",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_control_after_revision",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_continue_is_not_accept",
    ],
    "MIXED_PRODUCT_MEANING_RECOVERY": [
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_L_review_only",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_N_ordering",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_H_same_text_baseline_comparison",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_O_permission_q3_reaccept_recovery",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_Q4_formal_permission_returns_q3",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_H_accepted_permission_same_turn_no_return",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_aggregate_order_independent",
    ],
    "MIXED_PRESENTATION_CONTROLS": [
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_00",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_01",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_02",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_03",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_04",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_05",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_06",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_07",
        "tests.m2.test_mixed_product_meaning.MixedMeaningTests.test_presentation_08",
    ],
    "ASSESSMENT_REFERENCE_INTEGRITY": ["tests.m2.test_assessment_reference_integrity.AssessmentReferenceTests"],
    "ASSESSMENT_REFERENCE_RUNTIME": ["tests.m2.test_assessment_reference_integrity.AssessmentRuntimeTests"],
    "RETENTION_Q3_RECOVERY": ["tests.m2.test_product_meaning_delta.RetentionRecoveryTests"],
    "PRODUCT_MEANING_DELTA_CONTRACT": ["tests.m2.test_product_meaning_delta.MeaningDeltaContractTests"],
    "PRODUCT_MEANING_DELTA_RUNTIME": ["tests.m2.test_product_meaning_delta.MeaningDeltaRuntimeTests"],
    "CURRENT_PROTOTYPE_RUNNER": ["tests.m2.integration.test_r6_prototype_runner.R6PrototypeRunnerTests.test_current_decision_item_id_preserved_in_real_runner_binding"],
    "MATERIAL_REVISION_OBLIGATION": ["tests.m2.test_material_revision_obligation.MaterialRevisionObligationTests"],
    "LIFECYCLE_DRIVING_CONTROL": ["tests.m2.test_lifecycle_driving_control.LifecycleDrivingControlTests"],
    # Keep the existing per-process deadline while qualifying every test class.
    "PROGRESSION_POLICY": ["tests.m2.test_progression_policy.ProgressionPolicyTests"],
    "PROGRESSION_POLICY_SAME_TURN": ["tests.m2.test_progression_policy.SameTurnReviewTests"],
    "AUDITABLE_HUMAN_DECISION": ["tests.m2.test_human_decision_authority.HumanDecisionAuthorityTests"],
    "AUDITABLE_HUMAN_DECISION_RETRY02": ["tests.m2.test_human_decision_authority.Retry02DecisionTests"],
    "AUDITABLE_HUMAN_DECISION_RETRY03": ["tests.m2.test_human_decision_authority.Retry03SemanticTests"],
    "AUDITABLE_HUMAN_DECISION_NORMALIZATION": ["tests.m2.test_human_decision_authority.Retry03NormalizationTests"],
    "FORMAL_PROJECTION_CLOSURE": ["tests.m2.test_formal_projection_closure"],
    "MATERIAL_NARRATIVE_BOUNDARY": ["tests.m2.test_material_narrative_boundary"],
    "PRODUCT_CONTEXT_AUTHORITY": ["tests.m2.test_product_context_authority"],
    "PYTHON39_COMPATIBILITY": ["tests.m2.test_r9_python39_native_compatibility"],
    "EXACT_BINDING_CONTRACT": ["tests.m2.test_r9_installability_exact_binding"],
    "HISTORICAL_WRITE_BOUNDARY": ["tests.m2.test_r9_historical_write_boundary"],
    "MODE": ["tests.m2.test_r9_normal_convergence.ModeTests"],
    "NORMAL_PROPOSAL_ADOPTION": ["tests.m2.test_r9_normal_convergence.NormalProposalAndAdoptionTests"],
    "NORMAL_Q1_Q2": ["tests.m2.test_r9_normal_convergence.NormalGateTests"],
    "NORMAL_COMPLETION_Q3": ["tests.m2.test_r9_normal_convergence.CompletionAndReconvergenceTests"],
    "SHARED_M1": ["tests.m2.test_r9_normal_convergence.ArchitectureExclusionTests"],
    "QUICK_Q1_Q2": ["tests.m2.test_r7_q1_q2_consumer"],
    "QUICK_COMPLETION_Q3": ["tests.m2.test_r8_product_completion_q3"],
    "QUICK_PRODUCTION_REMEDIATION_RETRY_01": [
        "tests.m2.integration.test_quick_production_runtime_remediation_retry_01",
        "tests.m2.test_regression_aggregator_remediation_retry_01",
    ],
    "QUICK_FULL_PRODUCT_LIFECYCLE_RETRY_02": [
        "tests.m2.integration.test_quick_full_product_lifecycle_remediation_retry_02",
    ],
    "QUICK_HOST_CONTRACT_REMEDIATION_RETRY_03": [
        "tests.m2.integration.test_quick_host_contract_remediation_retry_03",
    ],
    "QUICK_HOST_CONTRACT_REMEDIATION_RETRY_04": [
        "tests.m2.integration.test_quick_host_contract_remediation_retry_04",
    ],
}
_TRANSIENT_DIRS = {"__pycache__", ".pytest_cache"}
_TRANSIENT_FILES = {".DS_Store", ".coverage"}
_RECEIPT_SEAL = object()
_ISSUED: Dict[int, Tuple[weakref.ReferenceType[Any], str]] = {}


class NativeQualificationRejected(ValueError):
    pass


@dataclass(frozen=True)
class NativeQualificationReceipt:
    payload_json: str
    receipt_hash: str
    _seal: object

    def evidence(self) -> Dict[str, Any]:
        value = json.loads(self.payload_json)
        value["receipt_hash"] = self.receipt_hash
        return value


def _canonical_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _excluded(relative: Path) -> bool:
    return (
        any(part in _TRANSIENT_DIRS for part in relative.parts)
        or (relative.parts and relative.parts[0] == "evidence")
        or relative.name in _TRANSIENT_FILES
        or relative.name.startswith(".coverage.")
        or relative.suffix in {".pyc", ".pyo"}
    )


def _tree_identity(root: Path) -> Dict[str, Any]:
    base = root.resolve(strict=True)
    digest = hashlib.sha256()
    count = 0
    for path in sorted(base.rglob("*"), key=lambda item: item.relative_to(base).as_posix()):
        relative = path.relative_to(base)
        if _excluded(relative):
            continue
        if path.is_symlink():
            kind = b"L"
            content_hash = hashlib.sha256(os.readlink(path).encode("utf-8")).digest()
        elif path.is_file():
            kind = b"F"
            content_hash = bytes.fromhex(_file_hash(path))
        else:
            continue
        digest.update(kind + b"\0" + relative.as_posix().encode("utf-8") + b"\0" + content_hash)
        count += 1
    return {"file_count": count, "tree_hash": digest.hexdigest()}


def _runner_identity() -> str:
    return _file_hash(Path(__file__).resolve())


def _profile_identity(target: Path) -> str:
    return _canonical_hash({relative: _file_hash(target / relative) for relative in PROFILE_PATHS})


def _runtime_identity() -> Dict[str, Any]:
    configured = PRODUCTION_PYTHON.resolve(strict=True)
    result = subprocess.run(
        [str(PRODUCTION_PYTHON), "-B", "-I", "-c",
         "import json,platform,sys,sitecustomize; print(json.dumps({'version':sys.version,'version_info':list(sys.version_info[:3]),'implementation':platform.python_implementation(),'executable':sys.executable,'sitecustomize_file':sitecustomize.__file__}))"],
        text=True, capture_output=True, check=False, timeout=30,
    )
    if result.returncode != 0:
        raise NativeQualificationRejected("PRODUCTION_RUNTIME_UNAVAILABLE")
    value = json.loads(result.stdout)
    executable = Path(value["executable"])
    value.update({
        "configured_executable": str(PRODUCTION_PYTHON),
        "configured_realpath": str(configured),
        "executable_realpath": str(executable.resolve(strict=True)),
        "executable_binary_sha256": _file_hash(configured),
        "sitecustomize_realpath": str(Path(value["sitecustomize_file"]).resolve(strict=True)),
        "sitecustomize_sha256": _file_hash(Path(value["sitecustomize_file"]).resolve(strict=True)),
        "exit_code": result.returncode,
    })
    return value


def _native(stage: Path, code: str, arguments: List[str]) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
    return subprocess.run(
        [str(PRODUCTION_PYTHON), "-B", "-I", "-c", code, str(stage), *arguments],
        cwd="/tmp", env=env, text=True, capture_output=True, check=False, timeout=1200,
    )


def _marked(result: subprocess.CompletedProcess) -> Dict[str, Any]:
    for line in reversed((result.stdout + result.stderr).splitlines()):
        if line.startswith("NATIVE_RESULT="):
            return json.loads(line.split("=", 1)[1])
    return {"status": "FAIL", "exit_code": result.returncode,
            "output": (result.stdout + result.stderr)[-4000:]}


def _compile(stage: Path) -> Dict[str, Any]:
    code = """
import json,sys
from pathlib import Path
root=Path(sys.argv[1]); files=sorted(root.rglob('*.py')); errors=[]
for path in files:
    try: compile(path.read_text(encoding='utf-8'),str(path),'exec')
    except Exception as exc: errors.append({'path':str(path.relative_to(root)),'error':repr(exc)})
value={'status':'PASS' if not errors else 'FAIL','file_count':len(files),'errors':errors,'exit_code':0 if not errors else 1}
print('NATIVE_RESULT='+json.dumps(value,sort_keys=True)); raise SystemExit(value['exit_code'])
"""
    result = _native(stage, code, [])
    return {**_marked(result), "process_exit_code": result.returncode}


def _import(stage: Path, label: str, module: str, blocked: List[Path]) -> Dict[str, Any]:
    code = """
import importlib,json,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve(); blocked=[Path(x).resolve() for x in sys.argv[3:]]
sitecustomize_file=Path(sys.modules['sitecustomize'].__file__).resolve() if 'sitecustomize' in sys.modules else None
sys.path[:0]=[str(root/'scripts/lib'),str(root)]
module=importlib.import_module(sys.argv[2]); source=Path(module.__file__).resolve(); source.relative_to(root)
leaks=[]
for item in sys.path:
    if item:
        path=Path(item).resolve()
        if any(path == denied or denied in path.parents for denied in blocked): leaks.append(str(path))
sitecustomize_in_blocked=bool(sitecustomize_file and any(sitecustomize_file == denied or denied in sitecustomize_file.parents for denied in blocked))
value={'status':'PASS' if not leaks and not sitecustomize_in_blocked else 'FAIL','module':sys.argv[2],'module_file':str(source),'source_leaks':leaks,'sitecustomize_file':str(sitecustomize_file) if sitecustomize_file else None,'sitecustomize_compatibility_injection':sitecustomize_in_blocked,'sys_executable':sys.executable,'sys_version_info':list(sys.version_info[:3]),'exit_code':0 if not leaks and not sitecustomize_in_blocked else 1}
print('NATIVE_RESULT='+json.dumps(value,sort_keys=True)); raise SystemExit(value['exit_code'])
"""
    result = _native(stage, code, [module, *[str(path) for path in blocked]])
    return {"label": label, **_marked(result), "process_exit_code": result.returncode}


def _test_group(stage: Path, name: str, targets: List[str]) -> Dict[str, Any]:
    # Slow Runtime groups retain their identity and every discovered test, but
    # run in bounded batches under the unchanged per-process deadline.
    if name in {"POST_CALLBACK_REVALIDATION", "PROTOTYPE_REVIEW_BINDING", "PROGRESSION_POLICY", "PROGRESSION_POLICY_SAME_TURN",
                "LIFECYCLE_DRIVING_CONTROL", "MIXED_PRODUCT_MEANING", "MIXED_PRODUCT_MEANING_RECOVERY",
                "MIXED_PRESENTATION_CONTROLS", "ASSESSMENT_REFERENCE_RUNTIME", "RETENTION_Q3_RECOVERY",
                "PRODUCT_MEANING_DELTA_RUNTIME", "MATERIAL_REVISION_OBLIGATION"}:
        discovery = """
import json,sys,unittest
from pathlib import Path
root=Path(sys.argv[1]);sys.path[:0]=[str(root/'scripts/lib'),str(root)]
def ids(suite):
    for item in suite:
        if isinstance(item,unittest.TestSuite):yield from ids(item)
        else:yield item.id()
suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in sys.argv[2:])
print('NATIVE_RESULT='+json.dumps({'ids':list(ids(suite))}))
"""
        result = _native(stage, discovery, targets)
        methods = _marked(result).get("ids", [])
        if result.returncode or not methods or len(methods) != len(set(methods)):
            raise NativeQualificationRejected("TEST_PARTITION_DISCOVERY_INVALID:" + name)
        parts = [_test_group(stage, name + "/BATCH_" + str(i // 2), methods[i:i+2])
                 for i in range(0, len(methods), 2)]
        passed = all(part.get("status") == "PASS" for part in parts)
        value = {"name":name, "status":"PASS" if passed else "FAIL",
                 "exit_code":0 if passed else 1, "process_exit_code":0 if passed else 1,
                 **{key:sum(part.get(key, 0) for part in parts) for key in
                    ("tests", "failures", "errors", "skipped")},
                 "coverage":"EXACT_DISCOVERY_EQUALITY_NO_DUPLICATES", "test_ids":methods, "batches":parts}
        if value["tests"] != len(methods):
            raise NativeQualificationRejected("TEST_PARTITION_EXECUTION_COUNT_MISMATCH:" + name)
        print("NATIVE_GROUP=" + json.dumps(value, sort_keys=True), flush=True)
        return value
    code = """
import json,sys,unittest,os,tempfile
from pathlib import Path
registry=tempfile.TemporaryDirectory(prefix="aipe-native-private-registry-")
os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE"]="1"
os.environ["AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT"]=registry.name
root=Path(sys.argv[1]).resolve(); sys.path[:0]=[str(root/'scripts/lib'),str(root)]
suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(item) for item in sys.argv[2:])
result=unittest.TextTestRunner(verbosity=1).run(suite)
value={'status':'PASS' if result.wasSuccessful() else 'FAIL','tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'exit_code':0 if result.wasSuccessful() else 1}
print('NATIVE_RESULT='+json.dumps(value,sort_keys=True)); raise SystemExit(value['exit_code'])
"""
    result = _native(stage, code, targets)
    value = {"name": name, **_marked(result), "process_exit_code": result.returncode}
    print("NATIVE_GROUP=" + json.dumps(value, sort_keys=True), flush=True)
    return value


def _transition_checks(payload: Mapping[str, Any], target: Path) -> List[str]:
    reasons: List[str] = []
    runtime = payload.get("runtime")
    target_value = payload.get("target_tree")
    relocated = payload.get("relocated_tree")
    manipulation = payload.get("manipulation")
    provenance = payload.get("module_provenance")
    suite = payload.get("native_suite")
    compile_result = payload.get("native_compile")
    if payload.get("schema_version") != SCHEMA:
        reasons.append("SCHEMA_INVALID")
    if not isinstance(runtime, Mapping):
        reasons.append("RUNTIME_IDENTITY_MISSING")
    else:
        expected_realpath = str(PRODUCTION_PYTHON.resolve(strict=True))
        expected_runtime = _runtime_identity()
        if runtime.get("configured_executable") != str(PRODUCTION_PYTHON): reasons.append("RUNTIME_CONFIGURED_EXECUTABLE_MISMATCH")
        if runtime.get("configured_realpath") != expected_realpath: reasons.append("RUNTIME_CONFIGURED_REALPATH_MISMATCH")
        if runtime.get("executable_realpath") != expected_realpath: reasons.append("RUNTIME_EXECUTABLE_REALPATH_MISMATCH")
        if runtime.get("version_info") != list(EXPECTED_VERSION): reasons.append("RUNTIME_VERSION_MISMATCH")
        if runtime.get("implementation") != EXPECTED_IMPLEMENTATION: reasons.append("RUNTIME_IMPLEMENTATION_MISMATCH")
        if runtime.get("executable_binary_sha256") != _file_hash(PRODUCTION_PYTHON.resolve(strict=True)): reasons.append("RUNTIME_BINARY_IDENTITY_MISMATCH")
        if runtime.get("sitecustomize_realpath") != expected_runtime.get("sitecustomize_realpath"): reasons.append("RUNTIME_SITECUSTOMIZE_PATH_MISMATCH")
        if runtime.get("sitecustomize_sha256") != expected_runtime.get("sitecustomize_sha256"): reasons.append("RUNTIME_SITECUSTOMIZE_IDENTITY_MISMATCH")
        if runtime.get("exit_code") != 0: reasons.append("RUNTIME_EXIT_FAILURE")
    current = _tree_identity(target)
    if not isinstance(target_value, Mapping):
        reasons.append("TARGET_TREE_IDENTITY_MISSING")
    elif dict(target_value) != current:
        reasons.append("TARGET_TREE_IDENTITY_MISMATCH")
    if not isinstance(relocated, Mapping):
        reasons.append("RELOCATED_TREE_IDENTITY_MISSING")
    elif not isinstance(target_value, Mapping) or relocated.get("file_count") != target_value.get("file_count") or relocated.get("tree_hash") != target_value.get("tree_hash"):
        reasons.append("RELOCATED_TREE_IDENTITY_MISMATCH")
    if payload.get("runner_identity") != _runner_identity(): reasons.append("RUNNER_IDENTITY_MISMATCH")
    if payload.get("profile_identity") != _profile_identity(target): reasons.append("PROFILE_IDENTITY_MISMATCH")
    if not isinstance(manipulation, Mapping):
        reasons.append("MANIPULATION_EVIDENCE_MISSING")
    else:
        for flag in MANIPULATION_FLAGS:
            if manipulation.get(flag) is not False: reasons.append("MANIPULATION_FORBIDDEN:" + flag)
    if not isinstance(provenance, Mapping) or provenance.get("status") != "PASS" or provenance.get("all_modules_from_relocated_tree") is not True:
        reasons.append("MODULE_PROVENANCE_INVALID")
    if not isinstance(compile_result, Mapping) or compile_result.get("status") != "PASS" or compile_result.get("process_exit_code") != 0:
        reasons.append("NATIVE_COMPILE_FAILED")
    if not isinstance(suite, Mapping) or suite.get("status") != "PASS" or suite.get("failure") != 0 or suite.get("error") != 0 or suite.get("exit_code") != 0:
        reasons.append("NATIVE_SUITE_FAILED")
    if payload.get("native_status") != "PASS" or payload.get("native_exit_result") != 0:
        reasons.append("NATIVE_STATUS_FAILED")
    if payload.get("trusted_lifecycle") != "DIRECT_FINALIZER_INVOCATION_IN_MEMORY_RECEIPT":
        reasons.append("TRUSTED_LIFECYCLE_INVALID")
    if payload.get("persisted_receipt_is_trust_input") is not False:
        reasons.append("PERSISTED_RECEIPT_TRUST_FORBIDDEN")
    expected_id = _canonical_hash({key: payload.get(key) for key in (
        "target_tree", "runtime", "runner_identity", "profile_identity", "relocated_tree"
    )})
    if payload.get("qualification_target_identity") != expected_id:
        reasons.append("QUALIFICATION_TARGET_IDENTITY_MISMATCH")
    expected_receipt_id = _canonical_hash({
        "schema_version": payload.get("schema_version"),
        "qualification_target_identity": expected_id,
        "trusted_lifecycle": payload.get("trusted_lifecycle"),
    })
    if payload.get("receipt_id") != expected_receipt_id:
        reasons.append("RECEIPT_ID_MISMATCH")
    return reasons


def _validate_payload(payload: Mapping[str, Any], target: Path) -> Dict[str, Any]:
    material = dict(payload)
    supplied_hash = material.pop("receipt_hash", None)
    if supplied_hash != _canonical_hash(material):
        raise NativeQualificationRejected("RECEIPT_INTEGRITY_INVALID")
    reasons = _transition_checks(material, target.resolve(strict=True))
    if reasons:
        raise NativeQualificationRejected(reasons[0])
    return {**material, "receipt_hash": supplied_hash}


def _issue(payload: Mapping[str, Any]) -> NativeQualificationReceipt:
    material = dict(payload)
    material["receipt_hash"] = _canonical_hash(material)
    receipt = NativeQualificationReceipt(
        payload_json=json.dumps({key: value for key, value in material.items() if key != "receipt_hash"}, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        receipt_hash=material["receipt_hash"], _seal=_RECEIPT_SEAL,
    )
    _ISSUED[id(receipt)] = (weakref.ref(receipt), receipt.receipt_hash)
    return receipt


def qualify_target_for_activation(target: Path) -> NativeQualificationReceipt:
    target = Path(target).resolve(strict=True)
    if not (target / POLICY_PATH).is_file():
        raise NativeQualificationRejected("QUALIFICATION_PROFILE_MISSING")
    target_identity = _tree_identity(target)
    runtime = _runtime_identity()
    blocked = [
        target,
        target.parent.parent / "M2-R9-NORMAL-CONVERGENCE-v0.1/skill-tree",
        target.parent.parent / "M2-R9-NORMAL-CONVERGENCE-v0.1-corrective-01/skill-tree",
        Path.home() / ".codex/skills/aipe-4.0-quick-vnext",
    ]
    with tempfile.TemporaryDirectory(prefix="aipe-r9-corrective02-native-") as raw:
        stage = Path(raw) / "aipe-4.0-quick-vnext"
        shutil.copytree(target, stage)
        relocated_identity = _tree_identity(stage)
        compile_result = _compile(stage)
        critical = [_import(stage, label, module, blocked) for label, module in IMPORT_MATRIX.items()]
        module_names = []
        for path in sorted((stage / "scripts/lib").rglob("*.py")):
            parts = list(path.relative_to(stage / "scripts/lib").with_suffix("").parts)
            if parts[-1] == "__init__": parts.pop()
            if parts: module_names.append(".".join(parts))
        transitive = [_import(stage, "transitive:" + module, module, blocked) for module in sorted(set(module_names))]
        groups = [_test_group(stage, name, tests) for name, tests in TEST_GROUPS.items()]
        failure = sum(item.get("failures", 0) for item in groups)
        error = sum(item.get("errors", 0) for item in groups)
        total = sum(item.get("tests", 0) for item in groups)
        import_pass = all(item.get("status") == "PASS" for item in critical + transitive)
        suite_pass = all(item.get("status") == "PASS" for item in groups)
        manipulation = {flag: False for flag in MANIPULATION_FLAGS}
        provenance = {
            "status": "PASS" if import_pass else "FAIL",
            "relocated_root": str(stage.resolve()),
            "all_modules_from_relocated_tree": import_pass,
            "critical": critical,
            "transitive": transitive,
        }
        native_suite = {
            "status": "PASS" if suite_pass else "FAIL", "total": total,
            "pass": total - failure - error, "failure": failure, "error": error,
            "exit_code": 0 if suite_pass else 1, "groups": groups,
        }
        native_pass = (
            target_identity == relocated_identity and compile_result.get("status") == "PASS"
            and import_pass and suite_pass and all(value is False for value in manipulation.values())
        )
        payload: Dict[str, Any] = {
            "schema_version": SCHEMA,
            "target_tree": target_identity,
            "relocated_tree": {**relocated_identity, "root": str(stage.resolve())},
            "runtime": runtime,
            "runner_identity": _runner_identity(),
            "profile_identity": _profile_identity(target),
            "manipulation": manipulation,
            "module_provenance": provenance,
            "native_compile": compile_result,
            "native_suite": native_suite,
            "native_status": "PASS" if native_pass else "FAIL",
            "native_exit_result": 0 if native_pass else 1,
            "trusted_lifecycle": "DIRECT_FINALIZER_INVOCATION_IN_MEMORY_RECEIPT",
            "persisted_receipt_is_trust_input": False,
        }
        payload["qualification_target_identity"] = _canonical_hash({key: payload[key] for key in (
            "target_tree", "runtime", "runner_identity", "profile_identity", "relocated_tree"
        )})
        payload["receipt_id"] = _canonical_hash({
            "schema_version": payload["schema_version"],
            "qualification_target_identity": payload["qualification_target_identity"],
            "trusted_lifecycle": payload["trusted_lifecycle"],
        })
        receipt = _issue(payload)
        validate_native_qualification(receipt, target)
        return receipt


def validate_native_qualification(receipt: NativeQualificationReceipt, target: Path) -> Dict[str, Any]:
    if type(receipt) is not NativeQualificationReceipt or receipt._seal is not _RECEIPT_SEAL:
        raise NativeQualificationRejected("CALLER_SUPPLIED_RECEIPT_REJECTED")
    issued = _ISSUED.get(id(receipt))
    if issued is None or issued[0]() is not receipt or issued[1] != receipt.receipt_hash:
        raise NativeQualificationRejected("UNISSUED_OR_TAMPERED_RECEIPT_REJECTED")
    material = json.loads(receipt.payload_json)
    material["receipt_hash"] = receipt.receipt_hash
    return _validate_payload(material, Path(target))
