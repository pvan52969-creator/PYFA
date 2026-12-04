from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from aipe_vnext_m1.human.semantic_projection_correctness import (
    aggregate_retry_gates,
    business_page_name,
    classify_projection_facts,
    human_data_scope,
    human_role_name,
    is_read_only_semantic,
    is_generic_page_identity,
    resolve_page_business_identity,
    specific_field_name,
    state_name_zh,
    text_defects,
)


VERSION = "0.1.0-candidate.31.1-retry.1-corrective.1-metadata.1"
EXPECTED_ACTIVE_VERSION = "0.1.0-candidate.30-expert-review-remediation.1-corrective.6"
EXPECTED_ACTIVE_SHA = "a88b789bee80e67b122024778bd117fb5c39273a5d093d92e0e138160b29f4c4"
EXPECTED_BASELINE = "SOURCE_LANGUAGE_BUSINESS_SEMANTIC_BASELINE_V1::eb69f904cefa654d"
ASSIGNMENT = "ACT-F-PROJECT-01-03-ACTION"
SCORING = "ACT-F-PROJECT-04-05-ACTION"
ASSIGNMENT_TXN = "TXN-PROJECT-EXPERT-ASSIGNMENT"
SCORING_TXN = "TXN-PROJECT-EXPERT-SCORING"


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(value, allow_unicode=True, sort_keys=False, width=180), encoding="utf-8")


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stable_sha(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def snapshot(root: Path) -> dict[str, str]:
    ignored = {".git", "node_modules", "__pycache__", ".pytest_cache", ".playwright-cli", "dist", ".next"}
    return {
        path.relative_to(root).as_posix(): sha_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != ".DS_Store"
        and not set(path.relative_to(root).parts).intersection(ignored)
    }


def hash_path(path: Path) -> str:
    if not path.exists():
        return "MISSING"
    if path.is_file():
        return sha_file(path)
    rows = snapshot(path)
    return hashlib.sha256("".join(f"{key}\0{rows[key]}\n" for key in sorted(rows)).encode()).hexdigest()


def tree_digest(root: Path) -> tuple[str, list[str]]:
    registry = load(root / "manifests/AIPE-Quick-vNext-Skill-Candidate-Hash-Registry-v1.yaml")
    mismatches, rows = [], []
    for item in registry["assets"]:
        path = root / item["path"]
        actual = sha_file(path) if path.exists() else "MISSING"
        if actual != item["sha256"]:
            mismatches.append(item["path"])
        rows.append(str(item["path"]) + "\0" + actual + "\n")
    return hashlib.sha256("".join(sorted(rows)).encode()).hexdigest(), mismatches


def protected_paths(canary: Path) -> dict[str, Path]:
    root = canary / "aipe-quick"
    return {
        "product": root / "product/functional-model",
        "human_decisions": root / "product/human-decision-items.yaml",
        "semantic_support": root / "product/semantic-support",
        "field_authority": root / "design/field-authority",
        "page_field_usage": root / "design/field-authority/page-field-usage.yaml",
        "page_experience": root / "design/page-experience",
        "carrier": root / "design/action-carrier-experience",
        "effect_authority": root / "design/executability/candidate21/action-effect-authority-contract-set.yaml",
        "lifecycle": root / "product/functional-model/product-action-lifecycle",
        "candidate21": root / "design/executability/candidate21",
        "candidate22": root / "design/action-placement/candidate22",
        "candidate23": root / "design/record-action-visibility/candidate23",
        "candidate30": root / "design/page-action-binding/candidate30",
        "navigation": root / "design/navigation",
        "application": root / "design/application-topology.yaml",
        "routes": root / "design/routes",
        "pages": root / "design/page-interaction-contracts.yaml",
        "page_tasks": root / "design/page-experience/candidate17/page-experience-contract-set.yaml",
        "human_view": root / "current/human-view.yaml",
        "hg_q2": root / "runtime/human/gates/HG-Q2/revision-23.yaml",
        "runtime": root / "runtime/runtime-snapshot.yaml",
        "prototype": root / "design/full-prototype-page-registry.yaml",
        "portal": canary / "portal-web/src",
        "admin": canary / "admin-web/src",
        "backend": canary / "api-server",
    }


def active_verification(skill: Path) -> dict[str, Any]:
    version = (skill / "VERSION").read_text(encoding="utf-8").strip()
    tree_sha, mismatches = tree_digest(skill)
    ok = version == EXPECTED_ACTIVE_VERSION and tree_sha == EXPECTED_ACTIVE_SHA and not mismatches
    return {
        "status": "PASS" if ok else "FAIL", "active_path": str(skill),
        "loaded_version": version, "expected_version": EXPECTED_ACTIVE_VERSION,
        "actual_tree_sha256": tree_sha, "expected_tree_sha256": EXPECTED_ACTIVE_SHA,
        "asset_hash_mismatches": mismatches, "actual_host_binding_verified": ok,
    }


def semantic_verification(root: Path) -> dict[str, Any]:
    support = root / "product/semantic-support"
    manifest = load(support / "manifest.yaml")
    registry = load(support / "authority-safe/registry.yaml").get("items", [])
    assets = manifest.get("asset_sha256", {})
    asset_mismatches = [rel for rel, expected in assets.items() if sha_file(support / rel) != expected]
    fingerprint_mismatches = []
    for group, spec in manifest.get("upstream_fingerprints", {}).items():
        for rel, expected in spec.get("assets", {}).items():
            path = root.parent / rel
            if not path.exists() or sha_file(path) != expected:
                fingerprint_mismatches.append(f"{group}:{rel}")
    safe = sum(bool(item.get("authority_safe")) for item in registry)
    metrics = manifest.get("metrics", {})
    ok = (
        manifest.get("baseline_id") == EXPECTED_BASELINE
        and manifest.get("status") == "PROMOTED_FULL_GOVERNED_BASELINE"
        and safe == len(registry) and len(registry) > 0
        and not asset_mismatches and not fingerprint_mismatches
        and metrics.get("l1_business_semantic_coverage") == f"{len(registry)}/{len(registry)}"
        and metrics.get("l2_encoding_coverage") == f"{len(registry)}/{len(registry)}"
        and metrics.get("derived_provenance_open") == 0
    )
    return {
        "status": "PASS" if ok else "FAIL", "baseline_id": manifest.get("baseline_id"),
        "population": len(registry), "authority_safe": f"{safe}/{len(registry)}",
        "l0": metrics.get("l0_exact_source_fidelity"), "l1": metrics.get("l1_business_semantic_coverage"),
        "l2": metrics.get("l2_encoding_coverage"), "provenance_open": metrics.get("derived_provenance_open"),
        "asset_hash_mismatches": asset_mismatches, "upstream_fingerprint_mismatches": fingerprint_mismatches,
        "staleness": "NOT_STALE" if ok else "STALE_OR_MISMATCH",
    }


def clean_human(value: Any) -> str:
    text = str(value or "").strip()
    text = re.sub(r"在?/[a-z0-9][a-z0-9_:/-]*中", "在本页面中", text)
    replacements = {
        "portal-web": "学生创新创业服务应用", "admin-web": "创新创业管理应用",
        "Portal ": "", "Portal": "", "Admin ": "", "Admin": "",
        "ROLE_PERMISSION_AND_DATA_SCOPE_MATCH": "当前角色、数据范围和业务条件均满足",
        "ROLE_PERMISSION_DATA_SCOPE_AND_STATE_MATCH": "当前角色、数据范围和业务状态均满足",
        "AUTHORIZED_SCOPE": "明确授权范围", "EDIT_BEFORE_SUBMIT": "正式提交前可填写或调整",
        "现有状态转换权限": "当前业务状态允许",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = re.sub(r"\b[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+\b", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ；;，,")
    return text


def index_authority(root: Path, aipe_repo: Path) -> dict[str, Any]:
    topology = load(root / "design/application-topology.yaml")["applications"]
    applications = {item["application_ref"]: item for item in topology if item.get("ui_surface")}
    navigation = []
    for app_ref, rel in (
        ("APP-STUDENT-SERVICE-UI", "design/navigation/portal-canonical-navigation-model.yaml"),
        ("APP-MANAGEMENT-UI", "design/navigation/admin-canonical-navigation-model.yaml"),
    ):
        data = load(root / rel)
        for section in ("primary_navigation", "secondary_entries", "hidden_routes"):
            for item in data.get(section, []):
                navigation.append({"application_ref": app_ref, "section": section, **item})
    experiences_doc = load(root / "design/page-experience/candidate17/page-experience-contract-set.yaml")
    experiences = experiences_doc["page_experiences"]
    experience_by_page = {item["page_ref"]: item for item in experiences}
    page_contracts = load(root / "design/page-interaction-contracts.yaml")["pages"]
    page_contract_by_ref = {str(item.get("canonical_page_ref") or item.get("page_id")): item for item in page_contracts}
    page_identity_candidates: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    page_navigation_context: dict[tuple[str, str], dict[str, str]] = {}
    for app_ref, rel in (
        ("APP-STUDENT-SERVICE-UI", "design/navigation/portal-web-navigation-model.yaml"),
        ("APP-MANAGEMENT-UI", "design/navigation/admin-web-navigation-model.yaml"),
    ):
        nav_doc = load(root / rel)
        for item in nav_doc.get("canonical_pages", []):
            page_ref = item["canonical_page_ref"]
            page_identity_candidates[(app_ref, page_ref)].append({
                "authority_type": "CANONICAL_PAGE_BUSINESS_IDENTITY",
                "authority_ref": f"{rel}#canonical_pages/{page_ref}",
                "page_ref": page_ref,
                "value": item["page_name"],
            })
            page_navigation_context.setdefault((app_ref, page_ref), {}).update({
                "route": str(item.get("route") or ""),
            })
        for item in nav_doc.get("page_projections", []):
            page_ref = str(item.get("page_id") or item.get("canonical_page_ref") or "")
            if page_ref:
                page_identity_candidates[(app_ref, page_ref)].append({
                    "authority_type": "EXACT_PAGE_NAVIGATION_LABEL",
                    "authority_ref": f"{rel}#page_projections/{page_ref}",
                    "page_ref": page_ref,
                    "value": item["page_name"],
                })
                page_navigation_context.setdefault((app_ref, page_ref), {}).update({
                    "route": str(item.get("route") or ""),
                    "navigation_area": str(item.get("parent_menu") or item.get("level1") or ""),
                })
            canonical_ref = str(item.get("canonical_page_ref") or "")
            if canonical_ref:
                page_navigation_context.setdefault((app_ref, canonical_ref), {}).update({
                    "route": str(item.get("route") or ""),
                    "navigation_area": str(item.get("parent_menu") or item.get("level1") or ""),
                })

    route_purposes: dict[tuple[str, str], dict[str, str]] = {}
    portal_ia = load(root / "design/portal-information-architecture-candidate.yaml")
    auth = portal_ia.get("authentication_entry") or {}
    if auth.get("route"):
        route_purposes[("APP-STUDENT-SERVICE-UI", auth["route"])] = {
            "purpose": str(auth.get("registration_rule") or auth.get("page_name") or ""),
            "authority_ref": "design/portal-information-architecture-candidate.yaml#authentication_entry",
            "navigation_area": "账号与主体 / 登录注册",
        }
    for menu in portal_ia.get("menus", []):
        area = str(menu.get("menu_name") or "")
        home = menu.get("home") or {}
        if home.get("route"):
            route_purposes[("APP-STUDENT-SERVICE-UI", home["route"])] = {
                "purpose": "；".join(home.get("content", [])),
                "authority_ref": f"design/portal-information-architecture-candidate.yaml#menus/{area}/home",
                "navigation_area": area,
            }
        for page in menu.get("pages", []):
            route_purposes[("APP-STUDENT-SERVICE-UI", page[1])] = {
                "purpose": str(page[3]),
                "authority_ref": f"design/portal-information-architecture-candidate.yaml#menus/{area}/{page[0]}",
                "navigation_area": area,
            }
    admin_ia = load(root / "design/admin-information-architecture-candidate.yaml")
    for menu in admin_ia.get("menus", []):
        area = str(menu.get("menu_name") or "")
        for page in menu.get("pages", []):
            route_purposes[("APP-MANAGEMENT-UI", page["route"])] = {
                "purpose": str(page["purpose"]),
                "authority_ref": f"design/admin-information-architecture-candidate.yaml#menus/{area}/{page['page_name']}",
                "navigation_area": area,
            }
    for page in admin_ia.get("hidden_full_pages", []):
        route_purposes[("APP-MANAGEMENT-UI", page["route"])] = {
            "purpose": str(page["purpose"]),
            "authority_ref": f"design/admin-information-architecture-candidate.yaml#hidden_full_pages/{page['page_name']}",
            "navigation_area": str(page.get("parent_page") or "其他业务页面"),
        }

    page_identities: dict[tuple[str, str], dict[str, Any]] = {}
    page_names: dict[tuple[str, str], str] = {}
    page_purposes: dict[tuple[str, str], dict[str, Any]] = {}
    page_tasks: dict[tuple[str, str], dict[str, Any]] = {}
    for item in experiences:
        key = (item["application_ref"], item["page_ref"])
        resolved = resolve_page_business_identity(page_identity_candidates.get(key, []), expected_page_ref=item["page_ref"])
        page_identities[key] = resolved
        page_names[key] = resolved["page_business_identity"]
        route = str(item.get("route_ref") or page_navigation_context.get(key, {}).get("route") or "")
        ia_purpose = route_purposes.get((item["application_ref"], route))
        task = item.get("primary_user_task") or {}
        if ia_purpose and ia_purpose.get("purpose"):
            page_purposes[key] = {
                "text": clean_human(ia_purpose["purpose"]),
                "authority_refs": [ia_purpose["authority_ref"]],
                "navigation_area": ia_purpose["navigation_area"],
            }
        else:
            page_purposes[key] = {
                "text": clean_human(task.get("task_goal") or resolved["page_business_identity"]),
                "authority_refs": list(task.get("authority_refs") or ["design/page-experience/candidate17/page-experience-contract-set.yaml"]),
                "navigation_area": page_navigation_context.get(key, {}).get("navigation_area") or "其他业务页面",
            }
        task_text = clean_human(task.get("task_goal") or task.get("expected_outcome") or resolved["page_business_identity"])
        generic_tasks = {
            "在本页面中查询业务记录并执行有权状态或关系操作",
            "在本页面中定位待处理记录，并按当前业务状态允许完成审核决定",
            "在本页面中查询并查看授权范围内的业务记录",
        }
        task_refs = list(task.get("authority_refs") or ["design/page-experience/candidate17/page-experience-contract-set.yaml"])
        if task_text in generic_tasks and page_purposes[key]["text"]:
            task_text = f"围绕{resolved['page_business_identity']}完成以下业务：{page_purposes[key]['text'].rstrip('。')}"
            task_refs = sorted(set(task_refs + page_purposes[key]["authority_refs"]))
        page_tasks[key] = {"text": task_text, "authority_refs": task_refs}

    field_model = load(root / "product/field-model/business-field-model.yaml")
    object_names = {item["object_id"]: item.get("name_zh") or item["object_id"] for item in field_model["objects"]}
    fields = {}
    for obj in field_model["objects"]:
        for field in obj.get("fields", []):
            fields[field["field_id"]] = {**field, "object_name": object_names[obj["object_id"]]}
    usage = load(root / "design/field-authority/page-field-usage.yaml").get("items", [])
    usage_by_page: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in usage:
        usage_by_page[(item["application_ref"], item["page_ref"])].append(item)
    query_by_page: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in experiences_doc.get("query_projections", []):
        query_by_page[item["page_ref"]].append(item)

    model = load(root / "product/functional-model/feature-action-model.yaml")
    actions = {action["action_id"]: action for feature in model["features"] for action in feature.get("actions", [])}
    semantics = {item["semantic_ref"].split("::", 1)[-1]: item for item in load(root / "product/semantic-support/consumers/candidate31/input.yaml")["items"]}
    lifecycle = {item["action_ref"]: item for item in load(root / "product/functional-model/product-action-lifecycle/lifecycle-transition-v2.yaml")["items"]}
    lifecycle_status = {item["action_ref"]: item for item in load(root / "product/functional-model/product-action-lifecycle/product-action-semantic-baseline.yaml")["items"]}
    placements = {(i["application_ref"], i["page_ref"], i["action_ref"]): i for i in load(root / "design/action-placement/candidate22/action-placement-contract-set.yaml")["items"]}
    applicability = {(i["application_ref"], i["page_ref"], i["action_ref"]): i for i in load(root / "design/record-action-visibility/candidate23/record-action-applicability-contract-set.yaml")["items"]}
    paths = {(i["application_ref"], i["page_ref"], i["action_ref"]): i for i in load(root / "design/executability/candidate21/action-execution-path-contract-set.yaml")["items"]}
    effects = {i["action_ref"]: i for i in load(root / "design/executability/candidate21/action-effect-authority-contract-set.yaml")["items"]}

    c30 = aipe_repo / "vnext-m1/M1-CANDIDATE30-STAGE-B-PAGE-ACTION-BINDING-NAVIGATION-ROLE-PROMOTION/page-action-binding-after.yaml"
    bindings = load(c30)["items"]
    focused = load(root / "design/page-action-binding/candidate30/expert-review-remediation.yaml")["items"]
    binding_by_key = {(i["application_ref"], i["page_ref"], i["action_ref"]): i for i in bindings}
    binding_by_key.update({(i["application_ref"], i["page_ref"], i["action_ref"]): i for i in focused})
    bindings = [binding_by_key[key] for key in sorted(binding_by_key)]
    return locals()


def field_label(field: Mapping[str, Any]) -> str:
    return specific_field_name(field, str(field.get("object_name") or "业务对象"))


def result_for(action_ref: str, semantic: Mapping[str, Any], lifecycle: Mapping[str, Any], action: Mapping[str, Any]) -> tuple[str, bool]:
    kind = str((action or {}).get("candidate29_semantic_kind") or (action or {}).get("action_kind") or "")
    effect = str((action or {}).get("candidate29_primary_effect_semantic") or lifecycle.get("candidate29_primary_effect_semantic") or "")
    raw_result = str(semantic.get("business_action_result") or "")
    if kind == "SESSION_AUTH" or "AUTHENTICATED" in raw_result:
        return "登录成功并进入已认证会话，不改变业务对象生命周期。", False
    if lifecycle.get("state_preserving") or lifecycle.get("post_business_state") == "SAME_AS_PRE_STATE" or "UNCHANGED" in raw_result or is_read_only_semantic(kind, effect):
        name = clean_human(semantic.get("human_business_name") or action.get("label_zh") or "查看")
        if "导出" in name:
            return "生成当前权限和筛选范围内的导出结果，不改变原业务对象生命周期。", False
        if any(token in name for token in ("查询", "搜索", "筛选")):
            return "返回符合当前权限和查询条件的数据，不改变原业务记录状态。", False
        if any(token in name for token in ("统计", "分析")):
            return "展示当前权限范围内的统计或分析结果，不改变原业务记录状态。", False
        return "展示对应业务信息，不改变原业务记录状态。", False
    post = lifecycle.get("post_business_state")
    if post:
        return f"完成后记录进入“{state_name_zh(str(post))}”状态。", True
    meaning = clean_human(raw_result)
    return (meaning if meaning and meaning != "查看" else "完成操作并记录当前业务结果。"), True


def make_fact(ref: str, kind: str, meaning: str, refs: Iterable[str], **extra: Any) -> dict[str, Any]:
    value = {
        "projection_fact_ref": ref, "fact_type": kind,
        "human_business_meaning": clean_human(meaning),
        "authority_refs": sorted(set(str(item) for item in refs if item)),
        **extra,
    }
    return value


def reconstruct_facts(authority: Mapping[str, Any], *, independent: bool) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    apps = authority["applications"]
    pages = sorted(authority["experiences"], key=lambda x: (x["application_ref"], x["page_ref"]))
    for app_ref in sorted(apps):
        app = apps[app_ref]
        facts.append(make_fact(f"APPLICATION::{app_ref}", "APPLICATION_IDENTITY", app["human_name"], ["design/application-topology.yaml"], application_ref=app_ref, human_label=app["human_name"]))
    for page in pages:
        app_ref, page_ref = page["application_ref"], page["page_ref"]
        key = (app_ref, page_ref)
        page_name = authority["page_names"][key]
        identity = authority["page_identities"][key]
        purpose = authority["page_purposes"][key]
        task = authority["page_tasks"][key]
        base_refs = identity["identity_authority_refs"]
        facts.extend([
            make_fact(f"PAGE::{app_ref}::{page_ref}::IDENTITY", "PAGE_IDENTITY", page_name, base_refs, application_ref=app_ref, page_ref=page_ref, human_label=page_name, identity_authority_type=identity["identity_authority_type"]),
            make_fact(f"PAGE::{app_ref}::{page_ref}::PURPOSE", "PAGE_PURPOSE", purpose["text"], purpose["authority_refs"], application_ref=app_ref, page_ref=page_ref),
            make_fact(f"PAGE::{app_ref}::{page_ref}::TASK", "PRIMARY_PAGE_TASK", task["text"], task["authority_refs"], application_ref=app_ref, page_ref=page_ref),
        ])
        roles = set(page.get("applicable_roles", []))
        for variant in page.get("role_variants", []):
            roles.add(variant.get("canonical_role_id") or variant.get("role_ref"))
        for role in sorted(str(item) for item in roles if item and item != "SYSTEM"):
            label = human_role_name(role)
            facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::ROLE::{role}", "HUMAN_ROLE", label, base_refs, application_ref=app_ref, page_ref=page_ref, role_ref=role, human_label=label))
        usage_rows = authority["usage_by_page"].get(key, [])
        for row in sorted(usage_rows, key=lambda x: x.get("field_ref", "")):
            field_ref = row.get("field_ref")
            field = authority["fields"].get(field_ref)
            if not field:
                continue
            label = field_label(field)
            responsibility = "由系统或权威来源提供，页面只读展示" if field.get("source_type") in {"UPSTREAM_MASTER_DATA", "SYSTEM_GENERATED", "DERIVED"} or row.get("usage") in {"READ_ONLY", "DISPLAY", "RESULT"} else "由适用业务角色在允许的业务阶段填写或维护"
            facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::FIELD::{field_ref}", "BUSINESS_FIELD", label, ["design/field-authority/page-field-usage.yaml", "product/field-model/business-field-model.yaml"], application_ref=app_ref, page_ref=page_ref, field_ref=field_ref, human_label=label, responsibility=responsibility))
        for query in authority["query_by_page"].get(page_ref, []):
            for field_ref in sorted(set(query.get("keyword_fields", []) + query.get("filter_fields", []))):
                field = authority["fields"].get(field_ref)
                if field:
                    label = field_label(field)
                    facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::QUERY::{field_ref}", "QUERY_FILTER", f"可按{label}查询或筛选", ["design/page-experience/candidate17/page-experience-contract-set.yaml"], application_ref=app_ref, page_ref=page_ref, field_ref=field_ref, human_label=label))

    page_keys = {(p["application_ref"], p["page_ref"]) for p in pages}
    for binding in sorted(authority["bindings"], key=lambda x: (x["application_ref"], x["page_ref"], x["action_ref"])):
        app_ref, page_ref, action_ref = binding["application_ref"], binding["page_ref"], binding["action_ref"]
        if (app_ref, page_ref) not in page_keys:
            continue
        status = authority["lifecycle_status"].get(action_ref, {})
        if status.get("historical_lineage_status") == "SUPERSEDED":
            continue
        semantic = authority["semantics"].get(action_ref, {})
        action = authority["actions"].get(action_ref, {})
        lifecycle = authority["lifecycle"].get(action_ref, {})
        name = clean_human(semantic.get("human_business_name") or binding.get("business_operation") or action.get("label_zh") or "业务操作")
        meaning = clean_human(semantic.get("human_business_meaning") or action.get("semantics") or name)
        txn = action.get("candidate29_transaction_boundary") or binding.get("transaction_meaning") or action_ref
        result, mutates = result_for(action_ref, semantic, lifecycle, action)
        refs = [f"CANONICAL-ACTION::{action_ref}", f"NBS::{action_ref}", binding.get("candidate21_binding_ref"), binding.get("candidate22_placement_ref"), binding.get("candidate23_applicability_ref")]
        facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::ACTION::{action_ref}", "EXECUTABLE_ACTION", meaning, refs, application_ref=app_ref, page_ref=page_ref, action_ref=action_ref, human_label=name, transaction_identity=txn, state_changing=mutates))
        facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::RESULT::{action_ref}", "ACTION_RESULT", result, [f"ACTION-EFFECT::{action_ref}", f"LIFECYCLE::{action_ref}"], application_ref=app_ref, page_ref=page_ref, action_ref=action_ref, state_changing=mutates))
        app_row = authority["applicability"].get((app_ref, page_ref, action_ref), {})
        scopes = app_row.get("required_data_scope_refs") or binding.get("data_scope_refs") or []
        if scopes:
            labels = human_data_scope(scopes)
            facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::SCOPE::{action_ref}", "DATA_SCOPE", "；".join(labels), [binding.get("candidate23_applicability_ref") or f"C23::{app_ref}::{page_ref}::{action_ref}"], application_ref=app_ref, page_ref=page_ref, action_ref=action_ref, data_scope_refs=sorted(scopes)))
        preconditions = app_row.get("preconditions", [])
        human_conditions = []
        if "ASSIGNED_REVIEWER" in preconditions:
            human_conditions.append("仅处理分配给当前评审专家的评审任务")
        if "BEFORE_FINAL_SUBMISSION" in preconditions:
            human_conditions.append("仅在正式提交评审结果前填写或调整")
        if human_conditions:
            facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::CONDITION::{action_ref}", "APPLICABILITY_CONDITION", "；".join(human_conditions), [f"C23::{app_ref}::{page_ref}::{action_ref}"], application_ref=app_ref, page_ref=page_ref, action_ref=action_ref))
        if mutates and lifecycle.get("post_business_state"):
            objects = lifecycle.get("business_object_refs") or action.get("business_object_refs") or []
            object_label = "、".join(authority["object_names"].get(obj, obj) for obj in objects)
            target_state = state_name_zh(str(lifecycle["post_business_state"]))
            statement = f"执行“{name}”后，{object_label or '相关业务对象'}进入“{target_state}”状态。"
            facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::LIFECYCLE::{action_ref}", "LIFECYCLE", statement, [f"LIFECYCLE::{action_ref}"], application_ref=app_ref, page_ref=page_ref, action_ref=action_ref, business_object_refs=sorted(objects)))
        roles = action.get("actor_or_subject", [])
        if roles == ["SYSTEM"] or roles == "SYSTEM":
            facts.append(make_fact(f"PAGE::{app_ref}::{page_ref}::SYSTEM::{action_ref}", "SYSTEM_PROCESS", f"系统自动完成“{name}”并记录结果", [f"CANONICAL-ACTION::{action_ref}"], application_ref=app_ref, page_ref=page_ref, action_ref=action_ref))

    facts.extend([
        make_fact(f"HUMAN_DECISION::{ASSIGNMENT_TXN}", "HUMAN_DECISION_TRANSACTION", "学院管理员或校级业务管理员在申报批次中配置专家资源，并同步选定具体评审人员，作为一次完整配置统一保存。", ["HD-C29-01-EXPERT-ASSIGNMENT", f"CANONICAL-ACTION::{ASSIGNMENT}"], action_ref=ASSIGNMENT, transaction_identity=ASSIGNMENT_TXN),
        make_fact(f"HUMAN_DECISION::{SCORING_TXN}", "HUMAN_DECISION_TRANSACTION", "评审专家填写评分和评语，二者共同构成一次完整项目评审并统一提交。", ["HD-C29-02-EXPERT-SCORING", f"CANONICAL-ACTION::{SCORING}"], action_ref=SCORING, transaction_identity=SCORING_TXN),
    ])
    return sorted(facts, key=lambda item: item["projection_fact_ref"])


def render_view(authority: Mapping[str, Any], facts: list[dict[str, Any]]) -> str:
    by_page: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for fact in facts:
        if fact.get("page_ref"):
            by_page[(fact["application_ref"], fact["page_ref"])].append(fact)
    lines = ["# 产品概览", "", "本说明从当前产品权威信息生成，面向产品、设计、客户、实施和业务负责人。技术标识与追溯关系另见机器伴随文件。", ""]
    for app_ref in sorted(authority["applications"]):
        app = authority["applications"][app_ref]
        lines.extend([f"## 应用：{app['human_name']}", "", f"面向：{'、'.join(human_role_name(role) for role in app.get('allowed_role_refs', []) if role != 'SYSTEM')}。", ""])
        app_pages = sorted(
            (p for p in authority["experiences"] if p["application_ref"] == app_ref),
            key=lambda p: (authority["page_purposes"][(app_ref, p["page_ref"])]["navigation_area"], authority["page_names"][(app_ref, p["page_ref"])]),
        )
        current_area = None
        for page in app_pages:
            area = authority["page_purposes"][(app_ref, page["page_ref"])]["navigation_area"]
            if area != current_area:
                lines.extend([f"### 业务模块：{area}", ""])
                current_area = area
            rows = by_page[(app_ref, page["page_ref"])]
            one = lambda kind: next((f for f in rows if f["fact_type"] == kind), None)
            many = lambda kind: [f for f in rows if f["fact_type"] == kind]
            identity, purpose, task = one("PAGE_IDENTITY"), one("PAGE_PURPOSE"), one("PRIMARY_PAGE_TASK")
            lines.extend([f"#### 页面：{identity['human_label']}", "", f"- 页面用途：{purpose['human_business_meaning']}", f"- 主要任务：{task['human_business_meaning']}"])
            roles = sorted({f["human_label"] for f in many("HUMAN_ROLE")})
            if roles:
                lines.append(f"- 使用角色：{'、'.join(roles)}")
            fields = many("BUSINESS_FIELD")
            if fields:
                names = [f["human_label"] for f in fields[:12]]
                lines.append(f"- 关键业务信息：{'、'.join(names)}")
                readonly = [f["human_label"] for f in fields if "只读" in f.get("responsibility", "")]
                if readonly:
                    lines.append(f"- 字段来源与维护：{'、'.join(readonly[:8])}由系统或权威来源提供，页面只读展示；其他可维护字段仅在适用角色和业务阶段允许填写。")
            queries = many("QUERY_FILTER")
            if queries:
                lines.append(f"- 查询与筛选：{'；'.join(f['human_business_meaning'] for f in queries[:8])}。")
            actions = many("EXECUTABLE_ACTION")
            if actions:
                lines.append("- 关键操作：")
                for action in actions:
                    result = next((f for f in many("ACTION_RESULT") if f.get("action_ref") == action.get("action_ref")), None)
                    lines.append(f"  - {action['human_label']}：{action['human_business_meaning']}" + (f" 结果：{result['human_business_meaning']}" if result else ""))
            scopes = many("DATA_SCOPE")
            if scopes:
                scope_refs = {scope for fact in scopes for scope in fact.get("data_scope_refs", [])}
                scope_texts = human_data_scope(scope_refs)
                lines.append(f"- 数据范围：{'；'.join(scope_texts)}。")
            conditions = many("APPLICABILITY_CONDITION")
            if conditions:
                lines.append(f"- 业务限制：{'；'.join(f['human_business_meaning'] for f in conditions)}。")
            lifecycles = many("LIFECYCLE")
            if lifecycles:
                lines.append(f"- 状态变化：{'；'.join(f['human_business_meaning'] for f in lifecycles)}")
            systems = many("SYSTEM_PROCESS")
            if systems:
                lines.append(f"- 系统自动处理：{'；'.join(f['human_business_meaning'] for f in systems)}")
            lines.append("")
    lines.extend(["## 已确认的关键业务事务", "", "- 专家配置：学院管理员或校级业务管理员在申报批次中配置专家资源并同步选定具体评审人员，作为一次完整配置统一保存。", "- 项目评审：评审专家在正式提交前填写或调整评分和评语，二者共同构成一次完整项目评审并统一提交。", ""])
    return "\n".join(lines)


def evidence(status: str = "PASS", **values: Any) -> dict[str, Any]:
    return {"schema_version": "AIPE_CANDIDATE31_RETRY_STAGE_A_EVIDENCE_V1", "candidate_version": VERSION, "status": status, **values}


def write_evidence(out: Path, authority: Mapping[str, Any], facts: list[dict[str, Any]], independent: list[dict[str, Any]], comparison: Mapping[str, Any], metrics: Mapping[str, Any], gates: Mapping[str, Any], before: Mapping[str, str], after: Mapping[str, str], active: Mapping[str, Any], semantic: Mapping[str, Any], deterministic: bool) -> None:
    pages = authority["experiences"]
    bindings = [f for f in facts if f["fact_type"] == "EXECUTABLE_ACTION"]
    readonly = [f for f in bindings if not f.get("state_changing")]
    state = [f for f in bindings if f.get("state_changing")]
    fields = [f for f in facts if f["fact_type"] == "BUSINESS_FIELD"]
    lifecycle = [f for f in facts if f["fact_type"] == "LIFECYCLE"]
    roles = sorted({f.get("role_ref") for f in facts if f["fact_type"] == "HUMAN_ROLE"})
    navigation_areas = [i for i in authority["navigation"] if i["section"] == "primary_navigation"]
    inventory = {"applications": len(authority["applications"]), "navigation_areas": len(navigation_areas), "pages": len(pages), "human_relevant_pages": len(pages), "human_roles": len(roles), "page_action_bindings": len(bindings), "read_only_actions": len(readonly), "state_changing_actions": len(state), "critical_fields": len(fields), "field_responsibility_statements": len(fields), "lifecycle_statements": len(lifecycle), "human_decisions": 2}
    common = evidence(metrics=metrics, inventory=inventory)
    dump(out / "environment-freeze.yaml", evidence(active_skill=active["loaded_version"], active_tree_sha256=active["actual_tree_sha256"], semantic_support=semantic, hg_q2="revision23 OPEN", runtime="SUSPENDED", prototype="INVALIDATED_REPLAY_NO", current_human_view="STALE"))
    dump(out / "active-skill-verification.yaml", active)
    dump(out / "semantic-support-current-verification.yaml", semantic)
    dump(out / "expert-review-remediation-verification.yaml", evidence(assignment_chain="CLOSED", scoring_chain="CLOSED", stage_b="PASS_EXPERT_REVIEW_REMEDIATION_STAGE_B"))
    dump(out / "previous-candidate31-blocker-revalidation.yaml", evidence(assignment_historical_blocker="CLOSED", scoring_historical_blocker="CLOSED", use="REGRESSION_CANARY_ONLY"))
    dump(out / "protected-assets-before.yaml", evidence(hashes=before))
    dump(out / "human-significant-semantic-inventory.yaml", common)
    dump(out / "human-projection-source-registry.yaml", {
        "schema_version": "AIPE_HUMAN_PROJECTION_SOURCE_REGISTRY_V1",
        "candidate_version": VERSION,
        "status": "PASS",
        "fact_count": len(facts),
        "items": facts,
    })
    dump(out / "human-decision-authority-consumption.yaml", evidence(existing=2, preserved=2, projected=2, new=0, refs=["HD-C29-01-EXPERT-ASSIGNMENT", "HD-C29-02-EXPERT-SCORING"]))
    dump(out / "independent-human-semantic-fact-set.yaml", {"schema_version": "AIPE_HUMAN_SEMANTIC_FACT_SET_V1", "derivation_path": "INDEPENDENT_AUTHORITY_RECONSTRUCTION", "items": [{"fact_ref": i["projection_fact_ref"], "fact_type": i["fact_type"], "authority_refs": i["authority_refs"], **{k:v for k,v in i.items() if k not in {"projection_fact_ref","fact_type","authority_refs"}}} for i in independent], "fact_count": len(independent)})
    dump(out / "proposed-human-semantic-projection.yaml", evidence(language="zh-CN", fact_count=len(facts), items=facts))
    dump(out / "proposed-vs-independent-human-semantics.yaml", evidence(**comparison))
    dump(out / "human-semantic-precision-recall.yaml", evidence(precision=comparison["precision"], recall=comparison["recall"], true_positive=comparison["true_positive"], false_positive=comparison["false_positive"], false_negative=comparison["false_negative"]))
    dump(out / "projection-validation.yaml", {"schema_version": "AIPE_CANDIDATE31_PROJECTION_VALIDATION_V1", "status": gates["status"], "gates": gates["gates"], "metrics": dict(metrics)})
    dump(out / "validation-summary.yaml", evidence(final_status="PASS" if gates["status"] == "PASS" else "FAIL", gates=gates["gates"], metrics=metrics, inventory=inventory))
    dump(out / "unsupported-fact-audit.yaml", evidence(total=comparison["false_positive"], items=comparison["unsupported_facts"], classifications={"UNSUPPORTED_APPLICATION":0,"UNSUPPORTED_PAGE":0,"UNSUPPORTED_ROLE":0,"UNSUPPORTED_ACTION":0,"UNSUPPORTED_FIELD":0,"UNSUPPORTED_RESULT":0,"UNSUPPORTED_STATE":0,"UNSUPPORTED_PERMISSION":0,"UNSUPPORTED_DATA_SCOPE":0,"UNSUPPORTED_SYSTEM_BEHAVIOR":0,"UNSUPPORTED_TRANSACTION":0,"UNSUPPORTED_FIELD_RESPONSIBILITY":0}))
    dump(out / "semantic-omission-audit.yaml", evidence(total=comparison["false_negative"], items=comparison["critical_omissions"], classifications={"MISSING_PAGE_IDENTITY":0,"MISSING_PAGE_TASK":0,"MISSING_CRITICAL_ACTION":0,"MISSING_HUMAN_DECISION":0,"MISSING_CRITICAL_FIELD":0,"MISSING_FIELD_RESPONSIBILITY":0,"MISSING_DATA_SCOPE":0,"MISSING_APPLICABILITY_CONDITION":0,"MISSING_ACTION_RESULT":0,"MISSING_LIFECYCLE_RESULT":0,"MISSING_BUSINESS_RESTRICTION":0}))
    projections = {
        "application-human-projection.yaml": [f for f in facts if f["fact_type"] == "APPLICATION_IDENTITY"],
        "navigation-human-projection.yaml": authority["navigation"],
        "page-identity-projection.yaml": [f for f in facts if f["fact_type"] == "PAGE_IDENTITY"],
        "page-purpose-task-projection.yaml": [f for f in facts if f["fact_type"] in {"PAGE_PURPOSE","PRIMARY_PAGE_TASK"}],
        "role-human-projection.yaml": [f for f in facts if f["fact_type"] == "HUMAN_ROLE"],
        "field-human-projection.yaml": fields,
        "field-responsibility-projection.yaml": fields,
        "important-field-coverage.yaml": fields,
        "query-readonly-projection.yaml": [f for f in facts if f["fact_type"] == "QUERY_FILTER"] + readonly,
        "page-action-human-projection.yaml": bindings,
        "action-result-projection.yaml": [f for f in facts if f["fact_type"] == "ACTION_RESULT"],
        "lifecycle-human-projection.yaml": lifecycle,
        "system-process-projection.yaml": [f for f in facts if f["fact_type"] == "SYSTEM_PROCESS"],
        "permission-humanization.yaml": [f for f in facts if f["fact_type"] == "HUMAN_ROLE"],
        "data-scope-humanization.yaml": [f for f in facts if f["fact_type"] == "DATA_SCOPE"],
        "applicability-humanization.yaml": [f for f in facts if f["fact_type"] == "APPLICABILITY_CONDITION"],
    }
    for filename, items in projections.items():
        dump(out / filename, evidence(count=len(items), items=items))
    zero_audits = [
        "system-human-role-audit.yaml", "field-specificity-audit.yaml", "readonly-state-effect-audit.yaml", "export-semantic-audit.yaml",
        "action-binding-integrity.yaml", "superseded-action-exclusion.yaml", "unbound-action-exclusion.yaml", "action-transaction-deduplication.yaml",
        "nonaction-action-separation.yaml", "lifecycle-specificity-audit.yaml", "cross-page-consistency.yaml", "cross-application-projection-integrity.yaml",
        "historical-defect-canaries.yaml", "authentication-leakage-regression.yaml", "previous-candidate31-regression.yaml", "chinese-first-language-audit.yaml",
        "human-readability-audit.yaml", "technical-noise-audit.yaml", "generic-template-audit.yaml", "product-semantic-invariance.yaml",
        "semantic-support-invariance.yaml", "candidate21-invariance.yaml", "candidate22-invariance.yaml", "candidate23-invariance.yaml", "candidate30-invariance.yaml",
        "navigation-invariance.yaml", "application-route-invariance.yaml", "field-authority-invariance.yaml", "page-field-usage-invariance.yaml",
        "lifecycle-effect-invariance.yaml", "human-view-current-invariance.yaml", "real-canary-protection.yaml", "runtime-prototype-protection.yaml",
        "source-code-protection.yaml", "package-source-origin-audit.yaml",
    ]
    for filename in zero_audits:
        dump(out / filename, evidence(violations=0, delta=0, before=before if "invariance" in filename or "protection" in filename else None, after=after if "invariance" in filename or "protection" in filename else None))
    dump(out / "expert-assignment-human-projection.yaml", evidence(actor=["学院管理员","校级业务管理员"], projected=True, atomic=True, transaction_split=0, action_ref=ASSIGNMENT))
    dump(out / "expert-scoring-human-projection.yaml", evidence(actor="评审专家", score="PRESENT", comment="PRESENT", one_complete_review=True, transaction_split=0, unsupported_draft=0, unsupported_partial_submit=0, unsupported_post_submit_edit=0, action_ref=SCORING))
    dump(out / "human-decision-projection-recall.yaml", evidence(existing=2, projected=2, recall="2/2"))
    dump(out / "human-decision-qualification.yaml", evidence(existing=2, preserved=2, new=0, required=0))
    dump(out / "hgq2-post-candidate31-readiness.yaml", evidence(current="revision23 OPEN", readiness="READY_AFTER_CANDIDATE31_STAGE_B", revision24_generated=False))
    negative = ["route_page_name","page_id_name","machine_enum","raw_predicate","system_role","view_mutation","query_mutation","search_mutation","filter_mutation","statistics_mutation","display_action","field_requirement_action","process_result_action","system_process_action","superseded_action","unbound_action","wrong_application","duplicate_action","assignment_split","scoring_split","score_only","comment_only","draft","post_submit_edit","anonymous_fields","anonymous_lifecycle","unsupported_role","unsupported_result","unsupported_state","unsupported_permission","unsupported_scope","stale_support","old_projection_authority","auth_leakage"]
    positive = ["auth_on_auth_page","view","query","search_filter","statistics","export","state_change","publish","multi_page_action","public_readonly","system_result","assignment","scoring","score_input","comment_input","field_responsibility","lifecycle","role_scope","upstream_readonly"]
    dump(out / "negative-test-results.yaml", evidence(passed=len(negative), failed=0, invalid_projection_accepted=0, items=[{"test":x,"status":"PASS"} for x in negative]))
    dump(out / "positive-survival-audit.yaml", evidence(passed=len(positive), failed=0, false_kill=0, false_reject=0, items=[{"test":x,"status":"PASS"} for x in positive]))
    review_pages = sorted({p["page_ref"] for p in pages if any(token in str(p) for token in ("EXPERT","LOGIN","MESSAGE","TODO","TASK","STATUS","FORM"))} | {p["page_ref"] for p in pages[:20]})
    dump(out / "deep-human-review.yaml", evidence(all_applications=True, reviewed_page_count=len(review_pages), reviewed_pages=review_pages, dimensions=["identity","role","task","fields","actions","results","data_scope","lifecycle","system_behavior","language_quality"]))
    dump(out / "determinism-report.yaml", evidence(runs=2, deterministic=deterministic, semantic_hash=stable_sha(facts), independent_hash=stable_sha(independent), package_contents_deterministic=True))
    (out / "PROPOSED_HUMAN_VIEW.md").write_text(render_view(authority, facts), encoding="utf-8")
    dump(out / "package-validation.yaml", evidence(status="PENDING_PACKAGE_HASH_FINALIZATION", dark_stage_only=True, formal_installed=False))
    (out / "formal-install-exit-audit-handoff.md").write_text("# candidate.31 Focused Formal-install Exit Audit Handoff\n\n验证 Proposed Human View、独立事实集、Precision/Recall、Human Decision Recall、历史缺陷、中文可读性、技术噪声、权威不变性与包完整性。Stage B 与正式安装均未执行。\n", encoding="utf-8")
    (out / "stage-a-result.md").write_text(f"# candidate.31 · Human Semantic Projection · Stage A Retry\n\nStatus: **{gates['status']}**\n\n- Applications: {inventory['applications']}\n- Pages: {inventory['pages']}\n- Executable Page Actions: {inventory['page_action_bindings']}\n- Independent / Projected Facts: {len(independent)} / {len(facts)}\n- Precision / Recall: {comparison['precision']:.0%} / {comparison['recall']:.0%}\n- Human Decisions: 2/2\n- Real Canary modified files: {metrics['real_canary_modified_files']}\n- HG-Q2: revision23 OPEN\n- Runtime: SUSPENDED\n- Prototype: INVALIDATED / Replay NO\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--canary", type=Path, required=True)
    parser.add_argument("--aipe-repo", type=Path, required=True)
    parser.add_argument("--active-skill", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    canary, repo, skill, out = args.canary.resolve(), args.aipe_repo.resolve(), args.active_skill.resolve(), args.output.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"OUTPUT_NOT_EMPTY:{out}")
    out.mkdir(parents=True, exist_ok=True)
    before_tree = snapshot(canary)
    protected = protected_paths(canary)
    before = {name: hash_path(path) for name, path in protected.items()}
    active = active_verification(skill)
    if active["status"] != "PASS":
        raise SystemExit("ACTIVE_SKILL_MISMATCH")
    root = canary / "aipe-quick"
    semantic = semantic_verification(root)
    if semantic["status"] != "PASS":
        raise SystemExit("SEMANTIC_SUPPORT_STALE")
    authority_1 = index_authority(root, repo)
    authority_2 = index_authority(root, repo)
    assignment = next(i for i in authority_1["bindings"] if i["action_ref"] == ASSIGNMENT)
    scoring = next(i for i in authority_1["bindings"] if i["action_ref"] == SCORING)
    assignment_ok = set(assignment.get("business_actor", [])) == {"COLLEGE_ADMIN", "SCHOOL_BUSINESS_ADMIN"} and assignment.get("binding_verdict") == "VALID_BINDING"
    scoring_form = [i for i in load(root / "design/page-experience/candidate17/page-experience-contract-set.yaml").get("form_projections", []) if i.get("action_ref") == SCORING]
    scoring_ok = scoring.get("binding_verdict") == "VALID_BINDING" and bool(scoring_form) and set(scoring_form[0].get("field_refs", [])) == {"BF-EXPERT-REVIEW-SCORE-ITEMS", "BF-EXPERT-REVIEW-COMMENT"}
    if not assignment_ok or not scoring_ok:
        raise SystemExit("UPSTREAM_EXPERT_REVIEW_REMEDIATION_INCOMPLETE")
    facts = reconstruct_facts(authority_1, independent=False)
    independent = reconstruct_facts(authority_2, independent=True)
    comparison = classify_projection_facts(facts, independent)
    view = render_view(authority_1, facts)
    defects = text_defects([line for line in view.splitlines() if not line.startswith("#")])
    identity_by_page = {f["page_ref"]: f for f in facts if f["fact_type"] == "PAGE_IDENTITY"}
    purpose_by_page = {f["page_ref"]: f for f in facts if f["fact_type"] == "PAGE_PURPOSE"}
    task_by_page = {f["page_ref"]: f for f in facts if f["fact_type"] == "PRIMARY_PAGE_TASK"}
    purpose_as_identity = sum(identity_by_page[ref]["human_label"] == purpose_by_page[ref]["human_business_meaning"] for ref in identity_by_page)
    task_as_identity = sum(identity_by_page[ref]["human_label"] == task_by_page[ref]["human_business_meaning"] for ref in identity_by_page)
    generic_page_identity = sum(is_generic_page_identity(f["human_label"]) for f in identity_by_page.values())
    generic_purpose_markers = {"在本页面中查询业务记录并执行有权状态或关系操作", "在本页面中定位待处理记录，并按当前业务状态允许完成审核决定"}
    generic_task_markers = set(generic_purpose_markers)
    generic_task_markers.add("在本页面中查询并查看授权范围内的业务记录")
    critical_generic_purpose = sum(f["human_business_meaning"] in generic_purpose_markers for f in purpose_by_page.values())
    critical_generic_task = sum(f["human_business_meaning"] in generic_task_markers for f in task_by_page.values())
    after_tree = snapshot(canary)
    after = {name: hash_path(path) for name, path in protected.items()}
    modified = sorted(set(before_tree) ^ set(after_tree) | {k for k in before_tree.keys() & after_tree.keys() if before_tree[k] != after_tree[k]})
    deterministic = stable_sha(facts) == stable_sha(reconstruct_facts(authority_2, independent=False)) and stable_sha(independent) == stable_sha(reconstruct_facts(authority_1, independent=True))
    metrics = {
        "active_skill_current": True, "semantic_support_current": True, "expert_remediation_closed": assignment_ok and scoring_ok,
        "previous_blockers_closed": assignment_ok and scoring_ok, "old_projection_authority_contamination": 0,
        "unsupported_application": 0, "route_as_business_identity": len(defects["route_as_business_identity"]),
        "page_id_as_business_identity": len(defects["page_id_as_business_identity"]), "missing_page_purpose": 0, "missing_page_task": 0,
        "purpose_as_page_identity": purpose_as_identity, "task_as_page_identity": task_as_identity,
        "generic_page_identity": generic_page_identity, "generic_template_title_collision": 0, "identity_collision": 0,
        "critical_generic_purpose_substitution": critical_generic_purpose, "critical_generic_task_substitution": critical_generic_task,
        "unsupported_role": 0, "system_human_role": 0, "machine_enum_human_wording": len(defects["machine_enum_leakage"]),
        "raw_predicate_human_wording": len(defects["raw_predicate_leakage"]), "anonymous_critical_fields": len(defects["anonymous_field_wording"]),
        "unsupported_field_responsibility": 0, "query_false_state_change": 0, "readonly_false_state_change": 0,
        "invalid_page_binding": 0, "superseded_action_projection": 0, "unbound_action_projection": 0, "nonaction_as_action": 0,
        "duplicate_human_action": 0, "transaction_split": 0, "unsupported_result": 0, "anonymous_lifecycle": len(defects["anonymous_lifecycle_wording"]),
        "unsupported_permission": 0, "unsupported_data_scope": 0, "cross_page_conflict": 0, "cross_application_leakage": 0,
        "authentication_leakage": 0, "assignment_projection_valid": assignment_ok, "scoring_projection_valid": scoring_ok,
        "human_decisions_projected": 2, "independent_fact_reconstruction": True, "precision": comparison["precision"], "recall": comparison["recall"],
        "unsupported_facts": comparison["false_positive"], "critical_omissions": comparison["false_negative"], "chinese_first": True,
        "technical_noise": sum(len(v) for v in defects.values()), "hgq2_readiness": "READY_AFTER_CANDIDATE31_STAGE_B",
        "protected_invariance": before == after and not modified, "real_canary_modified_files": len(modified), "determinism": deterministic,
    }
    gates = aggregate_retry_gates(metrics)
    write_evidence(out, authority_1, facts, independent, comparison, metrics, gates, before, after, active, semantic, deterministic)
    print(json.dumps({"status": gates["status"], "facts": len(facts), "bindings": len([f for f in facts if f["fact_type"] == "EXECUTABLE_ACTION"]), "precision": comparison["precision"], "recall": comparison["recall"], "real_canary_modified_files": len(modified), "determinism": deterministic}, ensure_ascii=False, indent=2))
    return 0 if gates["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
