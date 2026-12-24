from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Dict, Iterable, Mapping, Sequence


ALLOWED_AUTHORITIES = {"HUMAN_CONFIRMED_IA", "PRODUCT_DERIVED_IA", "MIGRATED_LEGACY_IA"}
FORBIDDEN_AUTHORITIES = {"FEATURELIST_ONLY", "DEMO_ROUTE_ONLY", "GENERATOR_DEFAULT", "CANONICAL_FEATURELIST_ONLY"}
DEMO_MARKERS = {"DEMO", "EXAMPLE", "PLACEHOLDER", "SAMPLE", "DEFAULT_TEMPLATE"}
ACCEPTED_HASH_KEYS = {
    "representative_design_hash", "portal_navigation_hash", "admin_navigation_hash",
    "portal_route_hash", "admin_route_hash", "portal_shell_hash", "admin_shell_hash",
    "presentation_contract_hash", "breadcrumb_policy_hash",
    "aggregate_page_composition_hash",
}
ACCEPTED_HASH_KEYS_V2 = ACCEPTED_HASH_KEYS | {"special_page_experience_hash"}
ACCEPTED_HASH_KEYS_V3 = ACCEPTED_HASH_KEYS_V2 | {
    "section_experience_hash", "action_carrier_experience_hash", "experience_renderer_selection_hash",
}


def canonical_design_hash(value: Mapping[str, Any]) -> str:
    material = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, **detail}


def validate_navigation_model(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    authority = value.get("authority", {}).get("authority_type")
    if authority not in ALLOWED_AUTHORITIES:
        findings.append(_finding("NAVIGATION_AUTHORITY_UNDEFINED", authority=authority))
    if authority in FORBIDDEN_AUTHORITIES:
        findings.append(_finding("FORBIDDEN_NAVIGATION_AUTHORITY", authority=authority))
    primary = list(value.get("primary_navigation", ()))
    secondary = list(value.get("secondary_entries", ()))
    navs = primary + secondary
    nav_ids = [item.get("nav_id") for item in navs]
    if len(nav_ids) != len(set(nav_ids)):
        findings.append(_finding("DUPLICATE_NAV_ID"))
    primary_ids = {item.get("nav_id") for item in primary}
    for item in primary:
        if item.get("entry_type") != "PRIMARY":
            findings.append(_finding("PRIMARY_NAV_WRONG_LEVEL", nav_id=item.get("nav_id")))
    for item in secondary:
        if item.get("entry_type") != "SECONDARY" or item.get("parent_nav_ref") not in primary_ids:
            findings.append(_finding("SECONDARY_NAV_WRONG_PARENT", nav_id=item.get("nav_id")))
    hidden_paths = {item.get("route") for item in value.get("hidden_routes", ())}
    for item in navs:
        if item.get("route") in hidden_paths:
            findings.append(_finding("HIDDEN_ROUTE_EXPOSED_IN_NAVIGATION", nav_id=item.get("nav_id")))
        evidence = " ".join(str(item.get(key, "")) for key in ("nav_id", "label_zh", "route", "page_ref")).upper()
        if any(marker in evidence for marker in DEMO_MARKERS):
            findings.append(_finding("DEMO_IA_LEAKAGE", nav_id=item.get("nav_id")))
    rules = value.get("navigation_rules", {})
    mode = rules.get("mode")
    if mode == "TOP_PRIMARY_ONLY":
        if any(item.get("navigation_visibility") == "VISIBLE" for item in secondary):
            findings.append(_finding("SECONDARY_TOP_NAV_FORBIDDEN_BY_EXPLICIT_POLICY"))
    elif mode == "SIDER_TWO_LEVEL":
        if int(rules.get("max_depth", 0)) != 2:
            findings.append(_finding("NAVIGATION_DEPTH_INVALID"))
    elif mode not in {"NONE", "SINGLE_PAGE"}:
        findings.append(_finding("NAVIGATION_MODE_UNSUPPORTED", mode=mode))
    return findings


def validate_route_model(value: Mapping[str, Any], navigation: Mapping[str, Any] | None = None) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    routes = list(value.get("routes", ()))
    ids = [item.get("route_id") for item in routes]
    paths = [item.get("path") for item in routes]
    if len(ids) != len(set(ids)) or len(paths) != len(set(paths)):
        findings.append(_finding("DUPLICATE_ROUTE"))
    route_ids = set(ids)
    nav_ids = set()
    if navigation:
        nav_ids = {item.get("nav_id") for item in (*navigation.get("primary_navigation", ()), *navigation.get("secondary_entries", ()))}
    for route in routes:
        parent = route.get("parent_route_ref")
        if parent and parent not in route_ids:
            findings.append(_finding("ORPHAN_ROUTE", route_id=route.get("route_id")))
        nav_ref = route.get("navigation_ref")
        route_type = route.get("route_type")
        if nav_ref and navigation and nav_ref not in nav_ids:
            findings.append(_finding("ROUTE_NAVIGATION_REF_UNKNOWN", route_id=route.get("route_id")))
        if route_type in {"DETAIL_PAGE", "INTERNAL_VIEW", "FORM_PAGE", "HIDDEN_PAGE"} and nav_ref:
            findings.append(_finding("NON_NAVIGATION_ROUTE_HAS_NAVIGATION_REF", route_id=route.get("route_id")))
        if route_type == "HIDDEN_PAGE" and route.get("visibility") != "HIDDEN":
            findings.append(_finding("HIDDEN_ROUTE_VISIBILITY_INVALID", route_id=route.get("route_id")))
    return findings


def validate_shell_contract(value: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    shell_type = value.get("shell_type")
    navigation = value.get("navigation", {})
    breadcrumb = value.get("breadcrumb", {})
    rules = value.get("layout_rules", {})
    mode = navigation.get("mode")
    if mode == "TOP_PRIMARY_ONLY":
        if navigation.get("secondary_top_navigation") is True:
            findings.append(_finding("SECONDARY_TOP_NAV_FORBIDDEN_BY_EXPLICIT_POLICY"))
        if not rules.get("default_home"):
            findings.append(_finding("SHELL_DEFAULT_HOME_MISSING"))
    elif mode == "SIDER_TWO_LEVEL":
        if int(navigation.get("max_depth", 0)) != 2:
            findings.append(_finding("SHELL_NAVIGATION_DEPTH_INVALID"))
        if breadcrumb.get("placement") == "HEADER" or rules.get("vertical_order") != ["HEADER", "BREADCRUMB", "CONTENT"]:
            findings.append(_finding("SHELL_BREADCRUMB_PLACEMENT_INVALID"))
        if navigation.get("page_tab_internal_overlay_as_level3") is not False:
            findings.append(_finding("SHELL_LEVEL3_NAVIGATION_FORBIDDEN"))
    elif mode not in {"NONE", "SINGLE_PAGE"}:
        findings.append(_finding("SHELL_NAVIGATION_MODE_UNSUPPORTED", shell_type=shell_type, mode=mode))
    return findings


def promote_human_confirmed_ia(source: Mapping[str, Any], navigation: Mapping[str, Any], *,
                               source_ref: str, promoted_navigation_ref: str,
                               human_decision_ref: str, gate_context: str = "HG-Q2") -> Dict[str, Any]:
    if source.get("status") != "HUMAN_CONFIRMED":
        raise ValueError("UNCONFIRMED_IA_REJECTED")
    if source.get("superseded_by") or source.get("status") == "SUPERSEDED":
        raise ValueError("SUPERSEDED_IA_REJECTED")
    if source.get("freshness") in {"STALE", "SUPERSEDED"}:
        raise ValueError("STALE_IA_REJECTED")
    if navigation.get("authority", {}).get("authority_type") != "HUMAN_CONFIRMED_IA":
        raise ValueError("PROMOTION_AUTHORITY_MISMATCH")
    findings = validate_navigation_model(navigation)
    if findings:
        raise ValueError("INVALID_PROMOTED_NAVIGATION:" + ",".join(item["code"] for item in findings))
    return {
        "schema_version": "AIPE_HUMAN_CONFIRMED_IA_PROMOTION_V1",
        "source_ia_ref": source_ref,
        "source_hash": canonical_design_hash(source),
        "source_version": str(source.get("version", source.get("candidate_id", "UNKNOWN"))),
        "human_decision_ref": human_decision_ref,
        "gate_context": gate_context,
        "promoted_navigation_ref": promoted_navigation_ref,
        "promoted_hash": canonical_design_hash(navigation),
        "supersedes": source.get("supersedes"),
    }


def reconcile_navigation(expected: Mapping[str, Any], actual: Mapping[str, Any],
                         *, stale_source: Iterable[str] = (), demo_inherited: Iterable[str] = (),
                         shell_mismatch: Iterable[str] = ()) -> Dict[str, Any]:
    expected_primary = {item["nav_id"]: item for item in expected.get("primary_navigation", ())}
    actual_primary = {item["nav_id"]: item for item in actual.get("primary_navigation", ())}
    expected_all = {item["nav_id"]: item for item in (*expected.get("primary_navigation", ()), *expected.get("secondary_entries", ()))}
    actual_all = {item["nav_id"]: item for item in (*actual.get("primary_navigation", ()), *actual.get("secondary_entries", ()))}
    missing = sorted(set(expected_all) - set(actual_all))
    extra = sorted(set(actual_all) - set(expected_all))
    renamed = sorted(nav_id for nav_id in set(expected_all) & set(actual_all) if expected_all[nav_id].get("label_zh") != actual_all[nav_id].get("label_zh"))
    wrong_parent = sorted(nav_id for nav_id in set(expected_all) & set(actual_all) if expected_all[nav_id].get("parent_nav_ref") != actual_all[nav_id].get("parent_nav_ref"))
    wrong_level = sorted(nav_id for nav_id in set(expected_all) & set(actual_all) if expected_all[nav_id].get("entry_type") != actual_all[nav_id].get("entry_type"))
    route_remap = sorted(nav_id for nav_id in set(expected_all) & set(actual_all) if expected_all[nav_id].get("route") != actual_all[nav_id].get("route"))
    result = {
        "schema_version": "AIPE_NAVIGATION_RECONCILIATION_V1",
        "expected_primary_menu": list(expected_primary), "actual_primary_menu": list(actual_primary),
        "expected_routes": sorted(item.get("route") for item in expected_all.values()),
        "actual_routes": sorted(item.get("route") for item in actual_all.values()),
        "missing": missing, "extra": extra, "renamed": renamed, "wrong_parent": wrong_parent,
        "wrong_level": wrong_level, "route_remap": route_remap,
        "stale_source": list(stale_source), "demo_inherited": list(demo_inherited),
        "shell_mismatch": list(shell_mismatch),
    }
    result["status"] = "FAIL" if any(result[key] for key in ("missing", "extra", "renamed", "wrong_parent", "wrong_level", "route_remap", "stale_source", "demo_inherited", "shell_mismatch")) else "PASS"
    return result


class CanonicalDesignAssetFreshnessGate:
    gate_id = "MG-CANONICAL-DESIGN-ASSET-FRESHNESS"

    def evaluate(self, assets: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        for asset in assets:
            if asset.get("status") == "SUPERSEDED" or asset.get("superseded_by"):
                findings.append(_finding("SUPERSEDED_DESIGN_ASSET", asset_ref=asset.get("asset_ref")))
            if asset.get("hash") != asset.get("accepted_hash") or asset.get("version") != asset.get("accepted_revision"):
                findings.append(_finding("STALE_DESIGN_ASSET", asset_ref=asset.get("asset_ref")))
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "findings": findings,
                "stale_design_asset": len(findings)}


class DemoIALeakageGate:
    gate_id = "MG-DEMO-IA-LEAKAGE"

    def evaluate(self, navigation_models: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [finding for model in navigation_models for finding in validate_navigation_model(model)
                    if finding["code"] in {"DEMO_IA_LEAKAGE", "FORBIDDEN_NAVIGATION_AUTHORITY"}]
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "findings": findings,
                "demo_ia_leakage": len(findings)}


class ApplicationShellIntegrityGate:
    gate_id = "MG-APPLICATION-SHELL-INTEGRITY"

    def evaluate(self, *shells: Mapping[str, Any],
                 presentation_contract: Mapping[str, Any] | None = None,
                 breadcrumb_contracts: Sequence[Mapping[str, Any]] = (),
                 require_presentation: bool = False) -> Dict[str, Any]:
        findings = [finding for shell in shells for finding in validate_shell_contract(shell)]
        if require_presentation and not presentation_contract:
            findings.append(_finding("SHELL_PRESENTATION_CONTRACT_MISSING"))
        if presentation_contract:
            from .presentation import validate_breadcrumb_contract, validate_presentation_contract
            findings.extend(validate_presentation_contract(presentation_contract))
            findings.extend(finding for item in breadcrumb_contracts for finding in validate_breadcrumb_contract(item))
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "findings": findings}


class HGQ2CanonicalDesignBaselineIntegrityGate:
    gate_id = "MG-HG-Q2-CANONICAL-DESIGN-BASELINE-INTEGRITY"

    def evaluate(self, artifacts: Mapping[str, Any]) -> Dict[str, Any]:
        findings: list[Dict[str, Any]] = []
        representative = artifacts.get("representative_design")
        navigation = artifacts.get("navigation_models", {})
        routes = artifacts.get("route_models", {})
        shells = artifacts.get("shell_contracts", {})
        presentation = artifacts.get("prototype_presentation_contract")
        breadcrumb_policy = artifacts.get("breadcrumb_policy")
        promotions = artifacts.get("promotion_records", {})
        compositions = artifacts.get("aggregate_page_compositions", {})
        composition_pages = artifacts.get("aggregate_pages", ())
        composition_promotions = artifacts.get("composition_promotion_page_refs", ())
        special_experiences = artifacts.get("special_page_experiences", {})
        special_pages = artifacts.get("special_pages", ())
        section_experiences = artifacts.get("section_experiences", {})
        aggregate_sections = artifacts.get("aggregate_sections", ())
        action_carrier_experiences = artifacts.get("action_carrier_experiences", ())
        if not representative:
            findings.append(_finding("REPRESENTATIVE_DESIGN_MISSING"))
        application_refs = set(artifacts.get("applicable_application_refs", ())) or (set(navigation) | set(routes) | set(shells))
        for application_ref in sorted(application_refs):
            nav = navigation.get(application_ref)
            route = routes.get(application_ref)
            shell = shells.get(application_ref)
            if not nav:
                findings.append(_finding("CANONICAL_NAVIGATION_MISSING", application_ref=application_ref))
            else:
                findings.extend(validate_navigation_model(nav))
                if nav.get("authority", {}).get("authority_type") == "HUMAN_CONFIRMED_IA" and not promotions.get(application_ref):
                    findings.append(_finding("UNBOUND_HUMAN_IA", application_ref=application_ref))
            if not route:
                findings.append(_finding("CANONICAL_ROUTE_MODEL_MISSING", application_ref=application_ref))
            elif nav:
                findings.extend(validate_route_model(route, nav))
            if not shell:
                findings.append(_finding("APPLICATION_SHELL_CONTRACT_MISSING", application_ref=application_ref))
            else:
                findings.extend(validate_shell_contract(shell))
        if not presentation:
            findings.append(_finding("PROTOTYPE_PRESENTATION_CONTRACT_MISSING"))
        else:
            from .presentation import validate_presentation_contract
            findings.extend(validate_presentation_contract(presentation))
        if not breadcrumb_policy:
            findings.append(_finding("BREADCRUMB_POLICY_MISSING"))
        else:
            from .presentation import validate_breadcrumb_contract
            findings.extend(validate_breadcrumb_contract(breadcrumb_policy))
        findings.extend(artifacts.get("authority_conflicts", ()))
        freshness = CanonicalDesignAssetFreshnessGate().evaluate(list(artifacts.get("freshness_assets", ())))
        demo = DemoIALeakageGate().evaluate([item for item in navigation.values() if item])
        findings.extend(freshness["findings"])
        findings.extend(demo["findings"])
        from .composition import HGQ2PageCompositionCompletenessGate
        composition_gate = HGQ2PageCompositionCompletenessGate().evaluate(
            composition_pages, compositions,
            human_ia_home_refs=artifacts.get("human_ia_home_page_refs", ()),
            promotion_page_refs=composition_promotions,
            stale_source_refs=artifacts.get("stale_composition_source_refs", ()),
        )
        findings.extend(composition_gate["findings"])
        from .special_experience import HGQ2SpecialPageExperienceCompletenessGate
        special_gate = HGQ2SpecialPageExperienceCompletenessGate().evaluate(
            special_pages, special_experiences,
            human_intent_page_refs=artifacts.get("human_special_page_intent_refs", ()),
            promotion_page_refs=artifacts.get("special_experience_promotion_page_refs", ()),
        )
        findings.extend(special_gate["findings"])
        section_gate = {"counts": {}, "findings": []}
        carrier_gate = {"counts": {}, "findings": []}
        if artifacts.get("experience_projection_required"):
            from .experience_projection import (
                HGQ2ActionCarrierExperienceCompletenessGate, HGQ2SectionExperienceCompletenessGate,
            )
            section_gate = HGQ2SectionExperienceCompletenessGate().evaluate(aggregate_sections, section_experiences)
            carrier_gate = HGQ2ActionCarrierExperienceCompletenessGate().evaluate(action_carrier_experiences)
            findings.extend(section_gate["findings"])
            findings.extend(carrier_gate["findings"])
        reconciliation = artifacts.get("navigation_route_reconciliation", {})
        shell_reconciliation = artifacts.get("shell_contract_reconciliation", {})
        if reconciliation.get("status") != "PASS":
            findings.append(_finding("NAVIGATION_ROUTE_RECONCILIATION_FAILED"))
        if shell_reconciliation.get("status") != "PASS":
            findings.append(_finding("SHELL_CONTRACT_RECONCILIATION_FAILED"))
        counts = {
            "stale_design_asset": sum(item["code"] in {"STALE_DESIGN_ASSET", "SUPERSEDED_DESIGN_ASSET"} for item in findings),
            "demo_ia_leakage": sum(item["code"] == "DEMO_IA_LEAKAGE" for item in findings),
            "authority_conflict": sum(item["code"] == "CANONICAL_AUTHORITY_CONFLICT" for item in findings),
            "unbound_human_ia": sum(item["code"] == "UNBOUND_HUMAN_IA" for item in findings),
            **composition_gate["counts"],
            **special_gate["counts"],
            **section_gate["counts"],
            **carrier_gate["counts"],
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "findings": findings, "counts": counts}


class FullPrototypeNavigationIntegrityGate:
    gate_id = "MG-FULL-PROTOTYPE-NAVIGATION-INTEGRITY"

    def evaluate(self, expected: Mapping[str, Any], actual: Mapping[str, Any], route_model: Mapping[str, Any]) -> Dict[str, Any]:
        reconciliation = reconcile_navigation(expected, actual)
        route_findings = validate_route_model(route_model, expected)
        counts = {"primary_menu_missing": len(reconciliation["missing"]), "primary_menu_extra": len(reconciliation["extra"]),
                  "wrong_parent": len(reconciliation["wrong_parent"]), "wrong_level": len(reconciliation["wrong_level"]),
                  "route_missing": sum(item["code"] == "ROUTE_NAVIGATION_REF_UNKNOWN" for item in route_findings),
                  "route_orphan": sum(item["code"] == "ORPHAN_ROUTE" for item in route_findings),
                  "unsupported_navigation_item": len(reconciliation["renamed"]) + len(reconciliation["route_remap"]),
                  "demo_ia_leakage": sum(item["code"] == "DEMO_IA_LEAKAGE" for item in validate_navigation_model(actual)),
                  "stale_authority": int(actual.get("status") == "SUPERSEDED")}
        return {"gate_id": self.gate_id, "status": "FAIL" if any(counts.values()) else "PASS",
                "counts": counts, "reconciliation": reconciliation, "findings": route_findings}


def validate_hgq2_accept_hash_binding(binding: Mapping[str, Any], *, require_special_experience: bool = False,
                                      require_experience_projection: bool = False) -> None:
    required = ACCEPTED_HASH_KEYS_V3 if require_experience_projection else (ACCEPTED_HASH_KEYS_V2 if require_special_experience else ACCEPTED_HASH_KEYS)
    missing = sorted(required - set(binding))
    invalid = sorted(key for key in required & set(binding)
                     if not isinstance(binding[key], str) or len(binding[key]) != 64)
    if missing or invalid:
        raise ValueError("HG_Q2_ACCEPT_HASH_BINDING_INCOMPLETE:" + ",".join(missing + invalid))


class FullPrototypeInputLoader:
    """Full Prototype may consume only the accepted canonical design baseline."""

    def load(self, baseline: Mapping[str, Any] | None, *, featurelist: Any = None,
             demo_routes: Any = None, existing_menu: Any = None) -> Dict[str, Any]:
        if not baseline or baseline.get("schema_version") not in {"AIPE_CANONICAL_DESIGN_BASELINE_V1", "AIPE_CANONICAL_DESIGN_BASELINE_V2", "AIPE_CANONICAL_DESIGN_BASELINE_V3", "AIPE_CANONICAL_DESIGN_BASELINE_V4"} or baseline.get("status") != "ACCEPTED":
            raise ValueError("ACCEPTED_HG_Q2_DESIGN_BASELINE_REQUIRED")
        if baseline.get("schema_version") == "AIPE_CANONICAL_DESIGN_BASELINE_V4":
            if not baseline.get("topology_hash") or not baseline.get("application_design_bindings"):
                raise ValueError("FULL_PROTOTYPE_APPLICATION_BINDINGS_INCOMPLETE")
        else:
            binding_sets = [set(baseline.get(key, {})) for key in ("navigation_refs", "route_refs", "shell_refs")]
            if not binding_sets[0] or any(items != binding_sets[0] for items in binding_sets[1:]):
                raise ValueError("FULL_PROTOTYPE_CANONICAL_DESIGN_INPUT_INCOMPLETE:application_bindings")
        for key in ("presentation_contract_ref", "breadcrumb_policy_ref"):
            if not baseline.get(key):
                raise ValueError("FULL_PROTOTYPE_CANONICAL_DESIGN_INPUT_INCOMPLETE:" + key)
        if baseline.get("schema_version") != "AIPE_CANONICAL_DESIGN_BASELINE_V4" and not baseline.get("aggregate_page_composition_refs"):
            raise ValueError("FULL_PROTOTYPE_CANONICAL_DESIGN_INPUT_INCOMPLETE:aggregate_page_composition_refs")
        if baseline.get("schema_version") == "AIPE_CANONICAL_DESIGN_BASELINE_V2" and not baseline.get("special_page_experience_refs"):
            raise ValueError("FULL_PROTOTYPE_CANONICAL_DESIGN_INPUT_INCOMPLETE:special_page_experience_refs")
        if baseline.get("schema_version") == "AIPE_CANONICAL_DESIGN_BASELINE_V3":
            for key in ("special_page_experience_refs", "section_experience_refs", "action_carrier_experience_refs", "renderer_selection_refs"):
                if not baseline.get(key):
                    raise ValueError("FULL_PROTOTYPE_CANONICAL_DESIGN_INPUT_INCOMPLETE:" + key)
        if any(item is not None for item in (featurelist, demo_routes, existing_menu)):
            raise ValueError("FULL_PROTOTYPE_NAVIGATION_FALLBACK_FORBIDDEN")
        return {"accepted_design_baseline": copy.deepcopy(dict(baseline)),
                "presentation_mode": "PRODUCT_PROTOTYPE_VIEW",
                "derivation_order": ["NAVIGATION", "ROUTE", "SHELL", "PRESENTATION", "BREADCRUMB", "PAGE_REGISTRY", "PAGE_INTERACTION", "PAGE_COMPOSITION", "SECTION_EXPERIENCE", "SPECIAL_PAGE_EXPERIENCE", "ACTION_CARRIER_EXPERIENCE", "RENDERER_SELECTION"]}


def hgq3_design_baseline_guard(baseline: Mapping[str, Any] | None, prototype: Mapping[str, Any]) -> Dict[str, Any]:
    version = baseline.get("schema_version") if baseline else None
    required_hashes = ACCEPTED_HASH_KEYS_V3 if version == "AIPE_CANONICAL_DESIGN_BASELINE_V3" else (ACCEPTED_HASH_KEYS_V2 if version == "AIPE_CANONICAL_DESIGN_BASELINE_V2" else ACCEPTED_HASH_KEYS)
    if not baseline or set(baseline.get("accepted_hashes", {})) != required_hashes:
        return {"status": "FAIL", "classification": "DESIGN_BASELINE_INCOMPLETE",
                "finding": "HG_Q2_ACCEPTANCE_BASELINE_INCOMPLETE", "return_to": "HG-Q2_REVISION"}
    if prototype.get("design_baseline_revision") != baseline.get("revision"):
        return {"status": "FAIL", "classification": "INVALIDATED_BY_DESIGN_BASELINE_REVISION",
                "return_to": "FULL_PROTOTYPE"}
    presentation = prototype.get("presentation_integrity", {})
    if presentation.get("status") != "PASS" or any(presentation.get("counts", {}).values()):
        return {"status": "FAIL", "classification": "FULL_PROTOTYPE_PRESENTATION_INTEGRITY_FAILED",
                "return_to": "FULL_PROTOTYPE"}
    composition = prototype.get("composition_integrity", {})
    if composition.get("status") != "PASS" or any(composition.get("counts", {}).values()):
        return {"status": "FAIL", "classification": "FULL_PROTOTYPE_COMPOSITION_INTEGRITY_FAILED",
                "return_to": "FULL_PROTOTYPE"}
    special = prototype.get("special_page_integrity", {})
    if special.get("status") != "PASS" or any(special.get("counts", {}).values()):
        return {"status": "FAIL", "classification": "FULL_PROTOTYPE_SPECIAL_PAGE_INTEGRITY_FAILED",
                "return_to": "FULL_PROTOTYPE"}
    renderer = prototype.get("renderer_selection_integrity", {})
    if renderer.get("status") != "PASS" or any(renderer.get("counts", {}).values()):
        return {"status": "FAIL", "classification": "PAGE_RENDERER_SELECTION_INTEGRITY_FAILED",
                "return_to": "FULL_PROTOTYPE"}
    if version == "AIPE_CANONICAL_DESIGN_BASELINE_V3":
        for key, classification in (("section_experience_integrity", "FULL_PROTOTYPE_SECTION_EXPERIENCE_INTEGRITY_FAILED"),
                                    ("action_carrier_integrity", "FULL_PROTOTYPE_ACTION_CARRIER_INTEGRITY_FAILED"),
                                    ("experience_projection_integrity", "FULL_PROTOTYPE_EXPERIENCE_PROJECTION_INTEGRITY_FAILED")):
            result = prototype.get(key, {})
            if result.get("status") != "PASS" or any(result.get("counts", {}).values()):
                return {"status": "FAIL", "classification": classification, "return_to": "FULL_PROTOTYPE"}
    return {"status": "PASS", "relationships": ["PRODUCT_PROTOTYPE", "NAVIGATION_ROUTE", "ROUTE_PAGE", "SHELL_PAGE", "JOURNEY_PAGE", "CROSS_APPLICATION"]}


def assess_legacy_design_baseline(*, candidate_version: str, hgq2_status: str,
                                  canonical_navigation_present: bool,
                                  canonical_route_present: bool,
                                  canonical_shell_present: bool,
                                  accepted_hash_binding_complete: bool,
                                  human_confirmed_ia_candidates: int) -> Dict[str, Any]:
    """READ OLD / MIGRATE SAFELY / fail closed when IA authority is ambiguous."""
    if candidate_version not in {"0.1.0-candidate.9", "0.1.0-candidate.10", "0.1.0-candidate.11"}:
        return {"status": "FAIL", "classification": "UNSUPPORTED_SOURCE_VERSION"}
    if human_confirmed_ia_candidates != 1:
        return {"status": "FAIL", "classification": "IA_AUTHORITY_AMBIGUOUS", "silent_design_change": False}
    complete = all((canonical_navigation_present, canonical_route_present, canonical_shell_present,
                    accepted_hash_binding_complete))
    if hgq2_status == "ACCEPTED" and not complete:
        return {"status": "MIGRATION_REQUIRED", "classification": "HG_Q2_ACCEPTANCE_BASELINE_INCOMPLETE",
                "reopen": "HG-Q2_REVISION", "reopen_hg_q1": False, "silent_design_change": False,
                "invalidate_full_prototype": True}
    if not complete:
        return {"status": "MIGRATION_REQUIRED", "classification": "CANONICAL_DESIGN_BASELINE_MISSING",
                "target": "HG-Q2", "silent_design_change": False}
    return {"status": "PASS", "classification": "CANONICAL_DESIGN_BASELINE_COMPLETE"}
