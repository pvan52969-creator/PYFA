"""One-call R6 orchestration; Agent designs, deterministic runtime validates."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from .binding import create_shadow_binding
from .artifact import complete_artifact_inspection, inspect_artifact_claims
from .browser import BrowserValidator
from .context import build_prototype_context
from .contracts import PrototypeContractError, canonical_hash, create_manifest, create_reconciliation, create_semantic_trace
from .host import GoalDirectedPrototypeHostPort


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


class GoalDirectedPrototypeRunner:
    def __init__(self, host: GoalDirectedPrototypeHostPort, browser: BrowserValidator, *, r6_tree_hash: str, prototype_contract_hash: str, reconciliation_contract_hash: str) -> None:
        self.host = host; self.browser = browser; self.r6_tree_hash = r6_tree_hash
        self.prototype_contract_hash = prototype_contract_hash; self.reconciliation_contract_hash = reconciliation_contract_hash

    def run(
        self, *, workspace_root: Path, prototype_run_id: str, candidate_value: Mapping[str, Any],
        goal: Mapping[str, Any], scope: Sequence[Any], accepted_decisions: Sequence[Mapping[str, Any]],
        authority_context: Mapping[str, Any], r4_review_context: Mapping[str, Any] | None = None,
        r5_review_context: Mapping[str, Any] | None = None, design_context: Sequence[Mapping[str, Any]] = (),
        source_paths: Sequence[str] = (), require_real_host: bool = True, q3_runtime=None,
    ) -> dict[str, Any]:
        before = {"candidate": canonical_hash(candidate_value), "decisions": canonical_hash(accepted_decisions), "authority": canonical_hash(authority_context), "r4": canonical_hash(r4_review_context or {}), "r5": canonical_hash(r5_review_context or {})}
        context = build_prototype_context(
            candidate_value=candidate_value, goal=goal, scope=scope, accepted_decisions=accepted_decisions,
            authority_context=authority_context, r4_review_context=r4_review_context, r5_review_context=r5_review_context,
            design_context=design_context, source_paths=source_paths, q3_runtime=q3_runtime,
        )
        run_root = Path(workspace_root).resolve() / "shadow" / "prototype-runs" / prototype_run_id
        allowed_parent = Path(workspace_root).resolve() / "shadow" / "prototype-runs"
        if run_root.parent != allowed_parent or run_root.exists():
            raise PrototypeContractError("PROTOTYPE_RUN_ROOT_NOT_ISOLATED")
        request = {
            "schema_version": "AIPE_M2_GOAL_DIRECTED_PROTOTYPE_HOST_REQUEST_V1", "prototype_run_id": prototype_run_id,
            "r6_tree_hash": self.r6_tree_hash,
            "mode": "QUICK_WHOLE_PRODUCT_FIRST", "context": context,
            "contracts": {"prototype_contract_hash": self.prototype_contract_hash, "reconciliation_contract_hash": self.reconciliation_contract_hash},
            "instruction": {
                "one_coherent_product_designer": True, "whole_product_skeleton_first": True,
                "write_actual_prototype_files": True, "language": "zh-CN", "responsive_widths": [375, 1440],
                "candidate_mutation_forbidden": True, "authority_invention_forbidden": True,
                "review_context_non_authoritative": True, "r4_1_excluded": True,
                "primary_output": "ACTUAL_PROTOTYPE_ARTIFACT_BUNDLE",
                "thin_semantic_sidecar": "prototype-semantic-map.yaml",
                "minimal_sidecar_fields": {
                    "required": ["locator", "label", "semantic_refs"],
                    "optional": ["interactions", "review_refs"],
                },
                "host_governance_metadata_forbidden": [
                    "schema_version", "route_id", "primary_journey_ref", "fixtures", "reconciliation",
                ],
                "runtime_derives_route_manifest_trace_and_binding_identity": True,
            },
        }
        if q3_runtime is not None:
            from aipe_vnext_m2.production.execution_admission import admit
            admit(q3_runtime,'PROTOTYPE_HOST_EFFECT')
        host_result = self.host.generate(request, run_root)
        if q3_runtime is not None:
            admit(q3_runtime,'PROTOTYPE_HOST_RESULT')
        if q3_runtime is not None:
            from .lifecycle import _files
            before_files = _files(run_root / "prototype")
        if require_real_host and not getattr(self.host, "last_evidence", None):
            raise PrototypeContractError("REAL_PROTOTYPE_HOST_EVIDENCE_MISSING")
        try:
            design_refs = [str(item["design_context_ref"]) for item in context["design_context"]]
            claims = inspect_artifact_claims(
                run_root, context["source_catalog"], design_context_refs=design_refs,
                allow_browser_only_surfaces=True,
            )
            browser_observation = self.browser.diagnose(
                prototype_root=run_root / "prototype", routes=claims["routes"], journey_coverage=[],
                evidence_root=run_root / "evidence" / "screenshots",
            )
            inspected = complete_artifact_inspection(
                claims, context["source_catalog"],
                browser_interactions=browser_observation["browser_observed_interactions"],
                browser_scenarios=browser_observation["browser_scenarios"],
                browser_verified_surface_paths=browser_observation["browser_verified_surface_paths"],
                browser_entry_path=browser_observation["entry_path"],
            )
            manifest = create_manifest(
                prototype_run_id=prototype_run_id, candidate_ref=context["candidate_ref"], routes=inspected["routes"],
                journey_coverage=inspected["journey_coverage"], fixtures=inspected["fixtures"],
                design_context_refs=inspected["design_context_refs"], artifact_refs=inspected["artifact_refs"],
            )
            trace = create_semantic_trace(prototype_run_id=prototype_run_id, entries=inspected["trace_entries"], source_catalog=context["source_catalog"])
            reconciliation = create_reconciliation(source_candidate=context["candidate_ref"], prototype_run_id=prototype_run_id, entries=inspected["reconciliation_entries"])
            if reconciliation["status"] != "PASS":
                raise PrototypeContractError("FAIL_R6_PROTOTYPE_SEMANTIC_RECONCILIATION")
            browser_result = self.browser.validate_result(
                browser_observation, routes=manifest["routes"], journey_coverage=manifest["journey_coverage"],
            )
        except Exception as error:
            marker = getattr(self.host, "record_post_processing_stage", None)
            if callable(marker):
                marker("RUNTIME_POST_PROCESSING_FAILED", error=f"{type(error).__name__}:{error}")
            raise
        if q3_runtime is not None and before_files != _files(run_root / "prototype"):
            raise PrototypeContractError("PROTOTYPE_CHANGED_DURING_BROWSER_REVIEW")
        after = {"candidate": canonical_hash(candidate_value), "decisions": canonical_hash(accepted_decisions), "authority": canonical_hash(authority_context), "r4": canonical_hash(r4_review_context or {}), "r5": canonical_hash(r5_review_context or {})}
        if before != after:
            raise PrototypeContractError("R6_MUTATED_ACCEPTED_INPUT")
        _write_json(run_root / "manifest" / "prototype-manifest.yaml", manifest)
        _write_json(run_root / "manifest" / "prototype-semantic-trace.yaml", trace)
        _write_json(run_root / "reconciliation" / "prototype-reconciliation.yaml", reconciliation)
        _write_json(run_root / "evidence" / "browser-validation.json", browser_result)
        marker = getattr(self.host, "record_post_processing_stage", None)
        if callable(marker):
            marker("SHADOW_BINDING_PENDING")
        decision_refs = [str(item.get("decision_id") or item.get("ref_id") or item.get("id") or item.get("decision_item_id")) for item in accepted_decisions]
        review_refs = ["ACCEPTED_R4_FINDING_SET_AS_REVIEW_CONTEXT", "ACCEPTED_R5_PROJECTION_AS_REVIEW_CONTEXT"]
        binding = create_shadow_binding(
            candidate_ref=context["candidate_ref"], decision_refs=decision_refs, review_context_refs=review_refs,
            prototype_run_id=prototype_run_id, manifest_hash=manifest["manifest_hash"],
            reconciliation_hash=reconciliation["reconciliation_hash"], r6_tree_hash=self.r6_tree_hash,
        )
        _write_json(Path(workspace_root) / "shadow" / "bindings" / prototype_run_id / "r6-shadow-binding.json", binding)
        if callable(marker):
            marker("R6_SHADOW_BINDING_CREATED_INACTIVE")
        return {
            "status": "PASS_R6_GOAL_DIRECTED_PROTOTYPE_IMPLEMENTATION", "request": request,
            "host_result": copy.deepcopy(dict(host_result)), "manifest": manifest, "trace": trace,
            "reconciliation": reconciliation, "browser_validation": browser_result, "shadow_binding": binding,
            "run_root": str(run_root),
        }
