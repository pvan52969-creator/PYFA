"""Trusted persistent activation lifecycle for runtime evidence bindings.

This module is owned by the install/runtime layer. Gate and Product APIs do not
export its preparation, activation, rollback, or state-root capabilities.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import hashlib
import sys
from dataclasses import dataclass, field
from typing import Any, Mapping
import weakref

from aipe_vnext_m1.persistence.atomic import atomic_write

from .runtime_evidence import (
    RuntimeEvidenceSourceBinding,
    _RuntimeEvidenceSourceSpec,
    _canonical_hash,
    _issue_runtime_evidence_source_binding,
    _select_active_runtime_evidence_source_binding,
)


_REGISTRY_SCHEMA = "AIPE_M2_R7_RUNTIME_EVIDENCE_BINDING_REGISTRY_V1"
_RECORD_SCHEMA = "AIPE_M2_R7_RUNTIME_EVIDENCE_BINDING_RECORD_V1"
_POINTER_SCHEMA = "AIPE_M2_R7_ACTIVE_RUNTIME_EVIDENCE_POINTER_V1"
_PRIVATE_TEST_MODE = "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE"
_PRIVATE_TEST_ROOT = "AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT"
_BINDING_ID = re.compile(r"^RUNTIME_EVIDENCE::[A-Za-z0-9_.:-]+::[0-9a-f]{16}$")
_PRODUCTION_BINDING_ID = re.compile(r"^QUICK_PRODUCTION::[0-9a-f]{16}$")
_PRODUCTION_RECORD_SCHEMA = "AIPE_M2_QUICK_PRODUCTION_BINDING_RECORD_V1"
_PRODUCTION_POINTER_SCHEMA = "AIPE_M2_QUICK_PRODUCTION_ACTIVE_POINTER_V1"
_PRODUCTION_SEAL = object()
_ISSUED_PRODUCTION_BINDINGS: dict[int, tuple[weakref.ReferenceType[Any], str]] = {}


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root)
        if (
            any(part in {"__pycache__", ".pytest_cache"} for part in relative.parts)
            or (relative.parts and relative.parts[0] == "evidence")
            or relative.name in {".DS_Store", ".coverage"}
            or relative.name.startswith(".coverage.")
            or relative.suffix in {".pyc", ".pyo"}
        ):
            continue
        if path.is_symlink():
            kind = b"L"
            raw = hashlib.sha256(os.readlink(path).encode()).digest()
        elif path.is_file():
            kind = b"F"
            raw = hashlib.sha256(path.read_bytes()).digest()
        else:
            continue
        digest.update(kind + b"\0" + relative.as_posix().encode() + b"\0" + raw)
    return digest.hexdigest()


@dataclass(frozen=True)
class ProductionQuickBinding:
    binding_id: str
    binding_hash: str
    trust_domain: str
    lifecycle: str
    skill_root: str
    skill_tree_hash: str
    runtime_module_sha256: str
    python_executable: str
    python_version: str
    supported_entrypoint: str
    qualification_hash: str
    _seal: object = field(repr=False, compare=False)

    def descriptor(self) -> dict[str, str]:
        return {
            name: getattr(self, name)
            for name in (
                "binding_id", "binding_hash", "trust_domain", "lifecycle", "skill_root",
                "skill_tree_hash", "runtime_module_sha256", "python_executable",
                "python_version", "supported_entrypoint", "qualification_hash",
            )
        }


def _production_payload(*, skill_root: Path, skill_tree_hash: str,
                        qualification_hash: str) -> dict[str, str]:
    module = skill_root / "scripts/lib/aipe_vnext_m2/production/quick.py"
    if not module.is_file():
        raise ValueError("PRODUCTION_QUICK_RUNTIME_MODULE_UNAVAILABLE")
    return {
        "binding_id": f"QUICK_PRODUCTION::{skill_tree_hash[:16]}",
        "trust_domain": "PRODUCTION_RUNTIME",
        "lifecycle": "QUALIFIED",
        "skill_root": str(skill_root),
        "skill_tree_hash": skill_tree_hash,
        "runtime_module_sha256": hashlib.sha256(module.read_bytes()).hexdigest(),
        "python_executable": str(Path(sys.executable).resolve()),
        "python_version": ".".join(str(item) for item in sys.version_info[:3]),
        "supported_entrypoint": "aipe_vnext_m2.start_quick_product",
        "qualification_hash": qualification_hash,
    }


def _issue_production_quick_binding(*, skill_root: Path,
                                    qualification_hash: str) -> ProductionQuickBinding:
    root = Path(skill_root).resolve(strict=True)
    if not root.is_dir() or not re.fullmatch(r"[0-9a-f]{64}", qualification_hash):
        raise ValueError("PRODUCTION_QUICK_QUALIFICATION_INVALID")
    payload = _production_payload(
        skill_root=root, skill_tree_hash=_tree_hash(root), qualification_hash=qualification_hash
    )
    binding_hash = _canonical_hash(payload)
    binding = ProductionQuickBinding(**payload, binding_hash=binding_hash, _seal=_PRODUCTION_SEAL)
    _ISSUED_PRODUCTION_BINDINGS[id(binding)] = (weakref.ref(binding), binding_hash)
    return binding


def validate_production_quick_binding(value: Any) -> ProductionQuickBinding:
    if type(value) is not ProductionQuickBinding or value._seal is not _PRODUCTION_SEAL:
        raise ValueError("UNTRUSTED_PRODUCTION_QUICK_BINDING")
    issued = _ISSUED_PRODUCTION_BINDINGS.get(id(value))
    if issued is None or issued[0]() is not value or issued[1] != value.binding_hash:
        raise ValueError("UNISSUED_PRODUCTION_QUICK_BINDING")
    root = Path(value.skill_root).resolve(strict=True)
    payload = _production_payload(
        skill_root=root, skill_tree_hash=_tree_hash(root), qualification_hash=value.qualification_hash
    )
    if value.descriptor() != {**payload, "binding_hash": _canonical_hash(payload)}:
        raise ValueError("STALE_OR_INVALID_PRODUCTION_QUICK_BINDING")
    if value.python_executable != str(Path(sys.executable).resolve()):
        raise ValueError("PRODUCTION_QUICK_RUNTIME_IDENTITY_MISMATCH")
    return value



def current_source_qualification_scope(skill_root):
    """Original owner fixes the bounded source qualification invocation and oracles.

    This scope is source validation only. It neither accepts a continuity relation
    nor replaces the independent full handoff review or real Host qualification.
    """
    root = Path(skill_root).resolve(strict=True)
    controller = root / 'tests/m2/test_binding_continuity.py'
    if controller.is_symlink() or not controller.is_file():
        raise ValueError('QUALIFICATION_CONTROLLER_INVALID')
    return {
        'schema_version': 'AIPE_OWNER_SOURCE_QUALIFICATION_SCOPE_V1',
        'owner': 'governance.runtime_activation',
        'subject': 'bounded same-fixture publisher reentry source validation',
        'controller_ref': {'ref': str(controller),
                           'sha256': hashlib.sha256(controller.read_bytes()).hexdigest()},
        'argv': [sys.executable, '-B', '-m', 'unittest', '-v',
                 'tests.m2.test_binding_continuity', 'tests.m2.test_platform_parser_freshness', 'tests.m2.test_history_read_frame', 'tests.m2.test_emission_read_composition', 'tests.m2.test_preparation_frames', 'tests.m2.test_enrollment_save', 'tests.m2.test_publisher_crash_points'],
        'required_tests': ['test_00_positive_owner_preflight', 'test_01_expired_delegation_replay', 'test_02_old_role_replay', 'test_03_wrong_finding', 'test_04_finding_drift', 'test_05_Candidate_drift', 'test_06_binding_drift', 'test_07_project_drift', 'test_08_retry_mismatch', 'test_09_usage_mismatch', 'test_10_protected_artifact_drift', 'test_11_stale_assessment', 'test_12_unauthorized_context', 'test_13_foreign_relation', 'test_14_type_confusion', 'test_15_old_source_drift', 'test_16_unqualified_source', 'test_17_legacy_without_relation_denies', 'test_18_partial_protection', 'test_19_cross_root_protection', 'test_20_noncanonical_Human_ref', 'test_21_unrelated_Architecture_reviewer', 'test_22_Candidate_owner_exact_tuple', 'test_23_wrong_qualification_command', 'test_24_source_drift_at_relation_commit_fence', 'test_25_controller_entrypoint_missing_input_denies', 'test_80_concurrent_registration_single_winner', 'test_81_duplicate_registration', 'test_82_current_inspection_and_canonical_bytes', 'test_83_fresh_publisher_and_single_publication', 'test_actual_tempfile_expiry_retains_unresolved_reservation', 'test_two_real_publishers_single_winner', 'test_actual_controller_process_and_original_reader', 'test_26_qualification_scope_cannot_be_weakened', 'test_27_qualification_controller_cannot_be_substituted', 'test_original_receiver_assessment_admission_and_write_denial', 'test_28_missing_native_reviewer_appointment_denies', 'test_completed_append_is_reread', 'test_unfinished_append_stays_ineligible_then_completes', 'test_same_path_rewrite_is_not_old_content', 'test_returned_object_cannot_mutate_next_read', 'test_malformed_append_does_not_fall_back', 'test_nonmonotonic_append_does_not_fall_back', 'test_fork_does_not_inherit_parser_entries', 'test_native_attachment_exact_same_turn_capture', 'test_path_only_is_not_appointment', 'test_other_turn_and_mutated_content_deny', 'test_unrelated_command_and_duplicate_capture_deny', 'test_historical_scope_rejects_current_authority_entries', 'test_historical_scope_cannot_issue_or_bind_workflow', 'test_callback_cannot_borrow_original_action_window', 'test_finalization_refuses_other_role_or_changed_payload', 'test_completion_window_cannot_issue_execute_or_emit', 'test_new_source_receiver_action_raw_and_original_U4', 'test_positive_current_source_validation_audit_scoped_closure', 'test_original_owner_revoke_at_terminal_fence', 'test_actual_process_crash_before_terminal_link', 'test_actual_process_crash_after_terminal_link', 'test_external_required_refs_are_all_fingerprinted', 'test_second_level_and_embedded_claim_refs', 'test_missing_required_ref_rejected', 'test_required_ref_directory_rejected', 'test_external_symlink_rejected', 'test_external_ancestor_symlink_rejected', 'test_cycle_and_duplicate_are_bounded', 'test_final_scan_crosses_relation_expiry', 'test_final_revision_rejected', 'test_final_inactive_rejected', 'test_history_deepcopy_and_effect_denial', 'test_exception_cleans_frame', 'test_arbitrary_callback_rejected', 'test_missing_original_exact_retained_is_supported', 'test_changed_original_exact_retained_is_supported_and_fenced', 'test_missing_retained_is_rejected', 'test_changed_retained_is_rejected', 'test_unlisted_missing_original_is_rejected', 'test_retained_symlink_is_rejected', 'test_same_locator_two_digests_remain_distinct', 'test_missing_original_reappearance_changes_fingerprint', 'test_retained_ancestor_symlink_rejected', 'test_old_json_recurses_selected_old_bytes_only', 'test_general_relation_rechecks_after_prefix', 'test_exact_fenced_relation_single_assessment', 'test_general_post_prefix_revocation_rejected', 'test_general_post_prefix_admission_changed_rejected', 'test_exact_fenced_scope_and_subject_still_checked', 'test_public_relation_api_remains_original_value', 'test_original_general_reader_prefix_owner_revoke_denies', 'test_original_general_reader_prefix_owner_revision_denies', 'test_original_general_reader_prefix_source_drift_denies', 'test_original_emission_frame_prefix_revocation_denies', 'test_original_emission_frame_prefix_revision_denies', 'test_original_emission_frame_prefix_source_denies', 'test_fixed_image_single_historical_audit_per_composition', 'test_fixed_image_nested_same_actor_fresh_and_cleanup', 'test_fixed_image_wrong_actor_and_nested_image_reject', 'test_fixed_image_fresh_recursion_rejects', 'test_fixed_image_wrong_context_and_fork_key_reject', 'test_fixed_image_exception_and_nested_fresh_cleanup', 'test_fixed_image_effect_guard_and_wrong_owner', 'test_fixed_image_predicate_flags_cannot_be_weakened', 'test_fixed_image_legacy_unqualified_return_preserved', 'test_fixed_image_changed_serialized_row_rejects', 'test_original_short_claim_expiry_after_last_scan_denies', 'test_every_preparation_memoizes_only_historical_facts', 'test_preparation_never_enables_fixed_image_assessment_reuse', 'test_same_actor_fresh_reexecutes_per_call', 'test_other_actor_and_nested_preparation_denied', 'test_nested_fresh_recursion_denied', 'test_effect_guard_and_active_context_restoration', 'test_input_drift_rejects_and_cleans_frame', 'test_exception_restores_original_active_scope', 'test_legacy_preparation_has_no_frame', 'test_arbitrary_callback_remains_denied', 'test_public_producer_entry_holds_original_lock_through_save', 'test_preimage_drift_during_preparation_never_calls_save', 'test_delta_mismatch_rejected_before_source_reader', 'test_preimage_revision_and_revocation_drift_rejected', 'test_recomputed_original_delta_must_be_exact', 'test_wrong_current_actor_and_owner_rejected', 'test_guarded_writer_rechecks_actual_temporary_before_replace', 'test_final_expiry_rejection_preserves_preimage', 'test_nested_save_during_final_check_fails_closed', 'test_save_exception_restores_active_scope', 'test_noncontinuity_producer_preserves_original_owner_save_branch', 'test_actual_temporary_tamper_rejected_by_exact_owner_image', 'test_wrong_temporary_parent_rejected', 'test_recomputed_save_image_must_equal_fixed_serialization', 'test_original_publisher_crash_relation_assessment', 'test_original_publisher_crash_relation_temporary', 'test_original_publisher_crash_relation_link_before_index', 'test_original_publisher_crash_relation_index', 'test_original_publisher_crash_publisher_assessment_temporary', 'test_original_publisher_crash_publisher_assessment_file', 'test_original_publisher_crash_publisher_assessment_index', 'test_original_publisher_crash_publisher_admission_before_retain', 'test_original_publisher_crash_publisher_after_retain', 'test_original_publisher_crash_delegation_reserved', 'test_original_publisher_crash_delegation_temporary', 'test_original_publisher_crash_delegation_emission_file', 'test_original_publisher_crash_delegation_owner_index', 'test_original_publisher_crash_delegation_committed'],
        'independent_handoff_acceptance': False,
        'real_Host_qualification': False,
    }


def assess_source_binding_continuity(proposal):
    """Original runtime owner verifies history and independently current qualification.

    This entry never prepares/activates a binding and does not issue authority.
    """
    from aipe_vnext_m2.production.binding_continuity import paths, read, inventory, source_request
    from aipe_vnext_m2.production.role_authority import require
    workspace, registry = paths(proposal)
    source_request(proposal)
    old = read(proposal['old_binding_record_ref'])
    require(Path(proposal['old_binding_record_ref']['ref']) == _production_record_path(proposal['old_binding']['binding_id']) and
            old['binding_descriptor'] == proposal['old_binding'] and
            _canonical_hash({k:v for k,v in old.items() if k != 'record_hash'}) == old['record_hash'],
            'PREVIOUS_BINDING_NOT_VERIFIED')
    require(_tree_hash(Path(proposal['retained_source_root'])) == proposal['old_binding']['skill_tree_hash']
            and inventory(proposal['retained_source_root']) == proposal['old_source_inventory'],
            'PREVIOUS_BINDING_NOT_VERIFIED')
    current = resolve_active_production_quick_binding()
    require(current.descriptor() == proposal['new_binding'] and
            current.binding_hash != proposal['old_binding']['binding_hash'], 'CURRENT_BINDING_NOT_QUALIFIED')
    pointer = read(proposal['current_pointer_ref'])
    require(Path(proposal['current_pointer_ref']['ref']) == _production_pointer_path() and
            pointer['active_binding_hash'] == current.binding_hash and
            pointer['previous_binding_id'] == proposal['old_binding']['binding_id'],
            'CONTINUITY_STALE_PREVIOUS_BINDING')
    from aipe_vnext_m2.production.binding_continuity import qualified_source
    qualified=qualified_source(proposal)
    require(current.qualification_hash==proposal['qualification_ref']['sha256'],
            'CURRENT_BINDING_NOT_QUALIFIED')
    current_inventory=inventory(current.skill_root)
    changes = {name: {'old':proposal['old_source_inventory'].get(name),'new':digest}
               for name,digest in current_inventory.items()
               if proposal['old_source_inventory'].get(name) != digest}
    changes.update({name:{'old':digest,'new':None}
                    for name,digest in proposal['old_source_inventory'].items()
                    if name not in current_inventory})
    require(changes == proposal['corrective_diff'] and bool(changes) and
            all(name.startswith(('scripts/lib/', 'tests/')) for name in changes),
            'CONTINUITY_AFFECTED_SCOPE_INVALID')
    return {'owner':'governance.runtime_activation','old':proposal['old_binding'],
            'current':current.descriptor(),'pointer':pointer,'source_diff':changes}


def _production_record_path(binding_id: str) -> Path:
    if not _PRODUCTION_BINDING_ID.fullmatch(binding_id):
        raise ValueError("PRODUCTION_QUICK_BINDING_ID_INVALID")
    return _production_runtime_state_root() / "production-bindings" / f"{binding_id.split('::')[-1]}.json"


def _production_pointer_path() -> Path:
    return _production_runtime_state_root() / "production-active.json"


def _prepare_production_quick_binding(*, skill_root: Path,
                                      qualification_hash: str) -> ProductionQuickBinding:
    binding = _issue_production_quick_binding(
        skill_root=skill_root, qualification_hash=qualification_hash
    )
    payload = {
        "schema_version": _PRODUCTION_RECORD_SCHEMA,
        "runtime_state_identity": _runtime_state_identity(),
        "binding_descriptor": binding.descriptor(),
    }
    record = {**payload, "record_hash": _canonical_hash(payload)}
    path = _production_record_path(binding.binding_id)
    if path.exists() and _read_json(path) != record:
        raise ValueError("PRODUCTION_QUICK_BINDING_RECORD_COLLISION")
    if not path.exists():
        _atomic_write_json(path, record)
    return binding


def _load_production_quick_binding(binding_id: str) -> ProductionQuickBinding:
    record = _read_json(_production_record_path(binding_id))
    payload = dict(record)
    record_hash = payload.pop("record_hash", None)
    if (
        payload.get("schema_version") != _PRODUCTION_RECORD_SCHEMA
        or payload.get("runtime_state_identity") != _runtime_state_identity()
        or record_hash != _canonical_hash(payload)
    ):
        raise ValueError("PRODUCTION_QUICK_BINDING_RECORD_INVALID")
    descriptor = payload.get("binding_descriptor", {})
    binding = _issue_production_quick_binding(
        skill_root=Path(str(descriptor.get("skill_root", ""))),
        qualification_hash=str(descriptor.get("qualification_hash", "")),
    )
    if binding.descriptor() != descriptor:
        raise ValueError("PRODUCTION_QUICK_BINDING_RECORD_STALE")
    return binding


def _activate_prepared_production_quick_binding(binding_id: str) -> ProductionQuickBinding:
    binding = _load_production_quick_binding(binding_id)
    try:
        current = _read_json(_production_pointer_path())
    except ValueError as exc:
        if str(exc) != "RUNTIME_EVIDENCE_SOURCE_BINDING_UNAVAILABLE":
            raise
        current = None
    sequence = int(current.get("activation_sequence", 0)) + 1 if current else 1
    payload = {
        "schema_version": _PRODUCTION_POINTER_SCHEMA,
        "runtime_state_identity": _runtime_state_identity(),
        "active_binding_id": binding.binding_id,
        "active_binding_hash": binding.binding_hash,
        "activation_sequence": sequence,
        "previous_binding_id": current.get("active_binding_id") if current else None,
        "operation": "ACTIVATE",
    }
    _atomic_write_json(_production_pointer_path(), {**payload, "pointer_hash": _canonical_hash(payload)})
    return binding


def _rollback_active_production_quick_binding() -> ProductionQuickBinding:
    current = _read_json(_production_pointer_path())
    previous = current.get("previous_binding_id")
    if not isinstance(previous, str) or not previous:
        raise ValueError("PRODUCTION_QUICK_ROLLBACK_TARGET_UNAVAILABLE")
    binding = _load_production_quick_binding(previous)
    payload = {
        "schema_version": _PRODUCTION_POINTER_SCHEMA,
        "runtime_state_identity": _runtime_state_identity(),
        "active_binding_id": binding.binding_id,
        "active_binding_hash": binding.binding_hash,
        "activation_sequence": int(current.get("activation_sequence", 0)) + 1,
        "previous_binding_id": current.get("active_binding_id"),
        "operation": "ROLLBACK",
    }
    _atomic_write_json(_production_pointer_path(), {**payload, "pointer_hash": _canonical_hash(payload)})
    return binding


def resolve_active_production_quick_binding() -> ProductionQuickBinding:
    pointer = _read_json(_production_pointer_path())
    payload = dict(pointer)
    pointer_hash = payload.pop("pointer_hash", None)
    if (
        payload.get("schema_version") != _PRODUCTION_POINTER_SCHEMA
        or payload.get("runtime_state_identity") != _runtime_state_identity()
        or payload.get("operation") not in {"ACTIVATE", "ROLLBACK"}
        or pointer_hash != _canonical_hash(payload)
    ):
        raise ValueError("PRODUCTION_QUICK_ACTIVE_POINTER_INVALID")
    binding = _load_production_quick_binding(str(payload.get("active_binding_id", "")))
    if binding.binding_hash != payload.get("active_binding_hash"):
        raise ValueError("PRODUCTION_QUICK_ACTIVE_POINTER_STALE")
    return validate_production_quick_binding(binding)


def _production_runtime_state_root() -> Path:
    """Return the executable-independent Codex runtime state root."""
    if os.environ.get(_PRIVATE_TEST_MODE) == "1":
        raw = os.environ.get(_PRIVATE_TEST_ROOT, "")
        if not raw:
            raise ValueError("PRIVATE_TEST_RUNTIME_STATE_ROOT_REQUIRED")
        root = Path(raw)
        if not root.is_absolute():
            raise ValueError("PRIVATE_TEST_RUNTIME_STATE_ROOT_MUST_BE_ABSOLUTE")
        return root.resolve()
    return (Path.home() / ".codex/runtime/aipe-vnext-m2/r7-runtime-evidence").resolve()


def _runtime_state_identity() -> str:
    return _canonical_hash({
        "registry_schema": _REGISTRY_SCHEMA,
        "runtime_state_root": str(_production_runtime_state_root()),
    })


def _record_path(binding_id: str) -> Path:
    if not isinstance(binding_id, str) or not _BINDING_ID.fullmatch(binding_id):
        raise ValueError("Runtime evidence binding id invalid")
    name = _canonical_hash({"binding_id": binding_id})
    return _production_runtime_state_root() / "bindings" / f"{name}.json"


def _pointer_path() -> Path:
    return _production_runtime_state_root() / "active.json"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError("RUNTIME_EVIDENCE_SOURCE_BINDING_UNAVAILABLE") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("RUNTIME_EVIDENCE_ACTIVATION_STATE_INVALID") from exc
    if not isinstance(value, dict):
        raise ValueError("RUNTIME_EVIDENCE_ACTIVATION_STATE_INVALID")
    return value


def _atomic_write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8") + b"\n"
    atomic_write(path, data)


def _binding_record_payload(binding: RuntimeEvidenceSourceBinding) -> dict[str, Any]:
    return {
        "schema_version": _RECORD_SCHEMA,
        "runtime_state_identity": _runtime_state_identity(),
        "binding_descriptor": binding.descriptor(),
        "candidate_repository_root": str(binding._candidate_repository_root_value),
        "source_paths": {
            name: str(source._path) for name, source in sorted(binding._sources.items())
        },
    }


def _binding_record(binding: RuntimeEvidenceSourceBinding) -> dict[str, Any]:
    payload = _binding_record_payload(binding)
    return {**payload, "record_hash": _canonical_hash(payload)}


def _validate_record(value: Mapping[str, Any]) -> dict[str, Any]:
    payload = dict(value)
    record_hash = payload.pop("record_hash", None)
    if (
        payload.get("schema_version") != _RECORD_SCHEMA
        or payload.get("runtime_state_identity") != _runtime_state_identity()
        or record_hash != _canonical_hash(payload)
        or not isinstance(payload.get("binding_descriptor"), Mapping)
        or not isinstance(payload.get("source_paths"), Mapping)
    ):
        raise ValueError("RUNTIME_EVIDENCE_BINDING_RECORD_INVALID")
    return dict(value)


def _binding_from_record(value: Mapping[str, Any]) -> RuntimeEvidenceSourceBinding:
    record = _validate_record(value)
    descriptor = record["binding_descriptor"]
    spec = _RuntimeEvidenceSourceSpec(
        execution_id=str(descriptor.get("execution_id", "")),
        lifecycle=str(descriptor.get("lifecycle", "")),
        candidate_repository_root=Path(str(record["candidate_repository_root"])),
        sources={name: Path(str(path)) for name, path in record["source_paths"].items()},
    )
    binding = _issue_runtime_evidence_source_binding(spec)
    if binding.descriptor() != descriptor:
        raise ValueError("RUNTIME_EVIDENCE_BINDING_RECORD_STALE")
    return binding


def _read_binding_record(binding_id: str) -> dict[str, Any]:
    value = _validate_record(_read_json(_record_path(binding_id)))
    if value["binding_descriptor"].get("binding_id") != binding_id:
        raise ValueError("RUNTIME_EVIDENCE_BINDING_RECORD_ID_MISMATCH")
    return value


def _pointer_payload(
    binding: RuntimeEvidenceSourceBinding,
    *,
    sequence: int,
    previous_binding_id: str | None,
    operation: str,
) -> dict[str, Any]:
    return {
        "schema_version": _POINTER_SCHEMA,
        "runtime_state_identity": _runtime_state_identity(),
        "active_binding_id": binding.binding_id,
        "active_binding_hash": binding.binding_hash,
        "activation_sequence": sequence,
        "previous_binding_id": previous_binding_id,
        "operation": operation,
    }


def _active_pointer(
    binding: RuntimeEvidenceSourceBinding,
    *,
    sequence: int,
    previous_binding_id: str | None,
    operation: str,
) -> dict[str, Any]:
    payload = _pointer_payload(
        binding,
        sequence=sequence,
        previous_binding_id=previous_binding_id,
        operation=operation,
    )
    return {**payload, "pointer_hash": _canonical_hash(payload)}


def _validate_pointer(value: Mapping[str, Any]) -> dict[str, Any]:
    payload = dict(value)
    pointer_hash = payload.pop("pointer_hash", None)
    if (
        payload.get("schema_version") != _POINTER_SCHEMA
        or payload.get("runtime_state_identity") != _runtime_state_identity()
        or pointer_hash != _canonical_hash(payload)
        or not isinstance(payload.get("activation_sequence"), int)
        or payload.get("activation_sequence", 0) < 1
        or payload.get("operation") not in {"ACTIVATE", "ROLLBACK"}
    ):
        raise ValueError("RUNTIME_EVIDENCE_ACTIVE_POINTER_INVALID")
    _record_path(str(payload.get("active_binding_id", "")))
    return dict(value)


def _read_active_pointer() -> dict[str, Any]:
    return _validate_pointer(_read_json(_pointer_path()))


def _prepare_runtime_evidence_binding(
    spec: _RuntimeEvidenceSourceSpec,
) -> RuntimeEvidenceSourceBinding:
    """Trusted installer step: validate and atomically publish an immutable record."""
    binding = _issue_runtime_evidence_source_binding(spec)
    path = _record_path(binding.binding_id)
    record = _binding_record(binding)
    if path.exists():
        if _read_json(path) != record:
            raise ValueError("RUNTIME_EVIDENCE_BINDING_RECORD_COLLISION")
    else:
        _atomic_write_json(path, record)
    return binding


def _activate_prepared_runtime_evidence_binding(
    binding_id: str,
) -> RuntimeEvidenceSourceBinding:
    """Trusted installer step: atomically select one prepared binding."""
    binding = _binding_from_record(_read_binding_record(binding_id))
    try:
        current = _read_active_pointer()
    except ValueError as exc:
        if str(exc) != "RUNTIME_EVIDENCE_SOURCE_BINDING_UNAVAILABLE":
            raise
        current = None
    sequence = int(current["activation_sequence"]) + 1 if current else 1
    previous = str(current["active_binding_id"]) if current else None
    _atomic_write_json(
        _pointer_path(),
        _active_pointer(
            binding,
            sequence=sequence,
            previous_binding_id=previous,
            operation="ACTIVATE",
        ),
    )
    return _select_active_runtime_evidence_source_binding(binding, persisted=True)


def _activate_runtime_evidence_binding(
    spec: _RuntimeEvidenceSourceSpec,
) -> RuntimeEvidenceSourceBinding:
    prepared = _prepare_runtime_evidence_binding(spec)
    return _activate_prepared_runtime_evidence_binding(prepared.binding_id)


def _rollback_active_runtime_evidence_binding() -> RuntimeEvidenceSourceBinding:
    """Trusted rollback step: explicitly restore the active pointer's predecessor."""
    current = _read_active_pointer()
    previous_id = current.get("previous_binding_id")
    if not isinstance(previous_id, str) or not previous_id:
        raise ValueError("RUNTIME_EVIDENCE_ROLLBACK_TARGET_UNAVAILABLE")
    previous = _binding_from_record(_read_binding_record(previous_id))
    _atomic_write_json(
        _pointer_path(),
        _active_pointer(
            previous,
            sequence=int(current["activation_sequence"]) + 1,
            previous_binding_id=str(current["active_binding_id"]),
            operation="ROLLBACK",
        ),
    )
    return _select_active_runtime_evidence_source_binding(previous, persisted=True)


def _load_active_runtime_evidence_source_binding() -> RuntimeEvidenceSourceBinding:
    pointer = _read_active_pointer()
    binding = _binding_from_record(_read_binding_record(str(pointer["active_binding_id"])))
    if binding.binding_hash != pointer.get("active_binding_hash"):
        raise ValueError("RUNTIME_EVIDENCE_ACTIVE_POINTER_STALE")
    return _select_active_runtime_evidence_source_binding(binding, persisted=True)


def _refresh_active_runtime_evidence_source_binding(
    current: RuntimeEvidenceSourceBinding,
) -> RuntimeEvidenceSourceBinding:
    pointer = _read_active_pointer()
    if (
        pointer.get("active_binding_id") == current.binding_id
        and pointer.get("active_binding_hash") == current.binding_hash
    ):
        return current
    return _load_active_runtime_evidence_source_binding()


def _assert_persisted_binding_is_active(binding: RuntimeEvidenceSourceBinding) -> None:
    pointer = _read_active_pointer()
    if (
        pointer.get("active_binding_id") != binding.binding_id
        or pointer.get("active_binding_hash") != binding.binding_hash
    ):
        raise ValueError("Runtime evidence source binding is inactive or replayed")


def _runtime_activation_descriptor() -> dict[str, Any]:
    """Trusted diagnostic used by installer evidence, never by Gate selection."""
    pointer = _read_active_pointer()
    record = _read_binding_record(str(pointer["active_binding_id"]))
    return {
        "runtime_state_identity": _runtime_state_identity(),
        "active_pointer": pointer,
        "active_binding_record_hash": record["record_hash"],
    }
