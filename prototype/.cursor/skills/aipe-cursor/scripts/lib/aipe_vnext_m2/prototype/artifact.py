"""Artifact-first inspection and Runtime-owned governance derivation for R6."""

from __future__ import annotations

import copy
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from .contracts import PrototypeContractError, canonical_hash, derive_route_id


SIDECAR_NAME = "prototype-semantic-map.yaml"
SIDECAR_SCHEMA = "AIPE_M2_PROTOTYPE_SEMANTIC_MAP_V1"
MINIMAL_SIDECAR_CONTRACT = {
    "surfaces": {
        "required": ["locator", "label", "semantic_refs"],
        "optional": ["review_refs", "interactions"],
        "interactions_classification": "PROTOTYPE_INTERACTION_NOTE_NON_AUTHORITATIVE",
    },
    "host_governance_metadata_forbidden": [
        "route_id", "manifest", "primary_journey_ref", "fixture_contract", "reconciliation",
    ],
}
MINIMAL_SIDECAR_CONTRACT_HASH = canonical_hash(MINIMAL_SIDECAR_CONTRACT)
ROUTE_CANONICALIZATION_PROFILE = {
    "schema_version": "AIPE_M2_R6_ROUTE_CANONICALIZATION_PROFILE_V1",
    "canonical_form": "#/segment[/segment]",
    "equivalent_fragment_forms": ["#route", "#/route", "index.html#route", "index.html#/route"],
    "matching": "SYNTACTIC_EXACT_ONLY",
    "fuzzy_matching": False,
}
ROUTE_CANONICALIZATION_PROFILE_HASH = canonical_hash(ROUTE_CANONICALIZATION_PROFILE)
_FRAGMENT_PATTERN = re.compile(r"(?<![A-Za-z0-9_-])#/?(?:[A-Za-z0-9][A-Za-z0-9/_-]*)?")
_DATA_PAGE_PATTERN = re.compile(r"\bdata-page\s*=\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)
_ROUTE_CALL_PATTERN = re.compile(r"\broute\(\s*['\"]([^'\"]+)['\"]\s*\)")
_HASH_ASSIGN_PATTERN = re.compile(r"\blocation\.hash\s*=\s*['\"]([^'\"]+)['\"]")
_ROUTE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_-]*")
_VOID_HTML_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


def _text(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PrototypeContractError(code)
    return value.strip()


def _string_list(value: Any, code: str, *, required: bool = False) -> list[str]:
    if value is None and not required:
        return []
    if not isinstance(value, list) or (required and not value):
        raise PrototypeContractError(code)
    return sorted({_text(item, code) for item in value})


def _interaction_notes(value: Any) -> list[str]:
    """Normalize optional, non-authoritative note representation only."""
    if value is None:
        return []
    if isinstance(value, str):
        return [_text(value, "PROTOTYPE_INTERACTION_NOTE_INVALID")]
    if not isinstance(value, list):
        raise PrototypeContractError("PROTOTYPE_INTERACTION_NOTE_INVALID")
    return [_text(item, "PROTOTYPE_INTERACTION_NOTE_INVALID") for item in value]


def canonicalize_route_syntax(value: Any, *, allow_bare: bool = False) -> str:
    """Canonicalize supported fragment syntax without semantic or fuzzy matching."""
    raw = _text(value, "PROTOTYPE_ROUTE_SYNTAX_INVALID")
    if "#" in raw:
        prefix, fragment = raw.split("#", 1)
        if prefix and not prefix.rstrip("/").endswith(".html"):
            raise PrototypeContractError(f"PROTOTYPE_ROUTE_PREFIX_INVALID:{raw}")
        token = fragment
    elif raw.startswith("/"):
        token = raw
    elif allow_bare:
        token = raw
    else:
        raise PrototypeContractError(f"PROTOTYPE_ROUTE_SYNTAX_INVALID:{raw}")
    token = token.split("?", 1)[0]
    token = token[1:] if token.startswith("/") else token
    if not token:
        return "#/"
    if not _ROUTE_TOKEN.fullmatch(token) or "//" in token or any(part in {".", ".."} for part in token.split("/")):
        raise PrototypeContractError(f"PROTOTYPE_ROUTE_SYNTAX_INVALID:{raw}")
    return f"#/{token}"


def _artifact_sources(prototype_root: Path) -> list[tuple[Path, str]]:
    root = Path(prototype_root).resolve()
    if not (root / "index.html").is_file():
        raise PrototypeContractError("PROTOTYPE_ENTRYPOINT_MISSING")
    return [
        (path, path.read_text(encoding="utf-8"))
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix.lower() in {".html", ".js", ".jsx", ".ts", ".tsx"}
    ]


def discover_artifact_route_graph(prototype_root: Path) -> dict[str, Any]:
    """Discover actual surfaces first, then collapse equivalent fragment spellings."""
    sources = _artifact_sources(prototype_root)
    html_source = "\n".join(source for path, source in sources if path.suffix.lower() == ".html")
    combined_source = "\n".join(source for _, source in sources)
    html_ids = set(re.findall(r"\bid\s*=\s*['\"]([^'\"]+)['\"]", combined_source, re.IGNORECASE))
    declared_raw: list[str] = []
    for match in _DATA_PAGE_PATTERN.finditer(html_source):
        if match.group(1) not in declared_raw:
            declared_raw.append(match.group(1))
    declared: dict[str, str] = {}
    for raw in declared_raw:
        canonical = canonicalize_route_syntax(raw, allow_bare=True)
        if canonical in declared and declared[canonical] != raw:
            raise PrototypeContractError(f"PROTOTYPE_ARTIFACT_ROUTE_CANONICAL_COLLISION:{canonical}")
        declared[canonical] = raw

    explicit_plain_fragments = set(re.findall(r"\bhref\s*=\s*['\"](#[A-Za-z0-9][A-Za-z0-9/_-]*)['\"]", html_source, re.IGNORECASE))
    for path, source in sources:
        if path.suffix.lower() in {".js", ".jsx", ".ts", ".tsx"}:
            explicit_plain_fragments.update(
                "#" + match.group(1).lstrip("#/") for pattern in (_ROUTE_CALL_PATTERN, _HASH_ASSIGN_PATTERN)
                for match in pattern.finditer(source)
            )

    observed: dict[str, set[str]] = {}
    for _, source in sources:
        for raw in _FRAGMENT_PATTERN.findall(source):
            canonical = canonicalize_route_syntax(raw)
            if declared and canonical not in declared:
                continue
            if not declared and not raw.startswith("#/"):
                if raw not in explicit_plain_fragments or canonical[2:] in html_ids:
                    continue
            if not declared and raw.startswith("#/"):
                quoted = len(re.findall(rf"['\"]{re.escape(raw)}['\"]", combined_source))
                prefixes = len(re.findall(rf"\.startsWith\(\s*['\"]{re.escape(raw)}['\"]\s*\)", combined_source))
                if quoted <= prefixes:
                    continue
            observed.setdefault(canonical, set()).add(raw)
    if declared:
        for canonical, raw in declared.items():
            observed.setdefault(canonical, set()).add("#" + raw.lstrip("/"))
    if not observed:
        raise PrototypeContractError("PROTOTYPE_ARTIFACT_ROUTES_MISSING")

    order = list(declared) if declared else sorted(observed, key=lambda item: (item != "#/", item))
    routes = []
    for canonical in order:
        raw_locators = sorted(observed[canonical], key=lambda item: (len(item), item))
        preferred = next((item for item in raw_locators if not item.startswith("#/")), raw_locators[0])
        routes.append({
            "canonical_path": canonical,
            "raw_locators": raw_locators,
            "navigation_locator": preferred,
            "declared_surface": declared.get(canonical),
        })
    return {
        "schema_version": "AIPE_M2_R6_CANONICAL_ROUTE_GRAPH_V1",
        "routes": routes,
        "canonical_paths": [item["canonical_path"] for item in routes],
        "entry_path": "#/" if "#/" in observed else routes[0]["canonical_path"],
        "profile_hash": ROUTE_CANONICALIZATION_PROFILE_HASH,
    }


def discover_artifact_routes(prototype_root: Path) -> list[str]:
    return list(discover_artifact_route_graph(prototype_root)["canonical_paths"])


class _InteractionParser(HTMLParser):
    def __init__(self, actual_routes: set[str]) -> None:
        super().__init__(convert_charrefs=True)
        self.actual_routes = actual_routes
        self.surface: str | None = None
        self.stack: list[str | None] = []
        self.records: list[dict[str, Any]] = []
        self.ordinal = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        previous = self.surface
        if values.get("data-page"):
            self.surface = canonicalize_route_syntax(values["data-page"], allow_bare=True)
        if tag not in _VOID_HTML_TAGS:
            self.stack.append(previous)
        if tag not in {"a", "button", "form"}:
            return
        self.ordinal += 1
        destination = None
        raw_destination = next((values[key] for key in ("href", "data-route", "data-modal-route") if values.get(key)), None)
        if raw_destination:
            try:
                candidate = canonicalize_route_syntax(raw_destination, allow_bare=True)
                destination = candidate if candidate in self.actual_routes else None
            except PrototypeContractError:
                destination = None
        effect = "NAVIGATE" if destination else "FORM_SUBMIT" if tag == "form" or values.get("type") == "submit" else "ACTIVATE"
        locator = (
            f"#{values['id']}" if values.get("id") else
            f"[{next(key for key in ('href', 'data-route', 'data-modal-route') if values.get(key))}=\"{raw_destination}\"]" if raw_destination else
            f"{tag}:nth-interaction({self.ordinal})"
        )
        self.records.append({
            "source_surface": self.surface or "GLOBAL_DOCUMENT", "element_locator": locator,
            "effect": effect, "destination_surface": destination, "discovery": "HTML_DOM",
        })

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_HTML_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag not in _VOID_HTML_TAGS and self.stack:
            self.surface = self.stack.pop()


def discover_artifact_interactions(prototype_root: Path, route_graph: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    root = Path(prototype_root).resolve()
    graph = dict(route_graph or discover_artifact_route_graph(root))
    actual = set(graph["canonical_paths"])
    records: list[dict[str, Any]] = []
    for path, source in _artifact_sources(root):
        if path.suffix.lower() in {".html", ".js", ".jsx", ".ts", ".tsx"}:
            parser = _InteractionParser(actual); parser.feed(source)
            records.extend({**record, "artifact_ref": path.relative_to(root.parent).as_posix()} for record in parser.records)
        if path.suffix.lower() in {".js", ".jsx", ".ts", ".tsx"}:
            for pattern, mechanism in ((_ROUTE_CALL_PATTERN, "ROUTE_CALL"), (_HASH_ASSIGN_PATTERN, "HASH_ASSIGNMENT")):
                for match in pattern.finditer(source):
                    try:
                        destination = canonicalize_route_syntax(match.group(1), allow_bare=True)
                    except PrototypeContractError:
                        continue
                    if destination in actual:
                        records.append({
                            "source_surface": "RUNTIME_UNSCOPED", "element_locator": f"{path.name}:{mechanism}:{match.start()}",
                            "effect": "NAVIGATE", "destination_surface": destination,
                            "discovery": mechanism, "artifact_ref": path.relative_to(root.parent).as_posix(),
                        })
    unique: dict[str, dict[str, Any]] = {}
    for record in records:
        key = canonical_hash(record)
        unique[key] = {"interaction_id": f"interaction-{key[:16]}", **record}
    result = sorted(unique.values(), key=lambda item: item["interaction_id"])
    if not result:
        raise PrototypeContractError("PROTOTYPE_ARTIFACT_INTERACTIONS_MISSING")
    return result


def _reachable_routes(route_graph: Mapping[str, Any], interactions: Sequence[Mapping[str, Any]]) -> list[str]:
    routes = list(route_graph["canonical_paths"])
    reachable = {str(route_graph["entry_path"])}
    reachable.update(
        str(item["destination_surface"]) for item in interactions
        if item.get("destination_surface") and item.get("source_surface") in {"GLOBAL_DOCUMENT", "RUNTIME_UNSCOPED"}
    )
    changed = True
    while changed:
        before = len(reachable)
        reachable.update(
            str(item["destination_surface"]) for item in interactions
            if item.get("destination_surface") and item.get("source_surface") in reachable
        )
        changed = len(reachable) != before
    missing = set(routes) - reachable
    if missing:
        raise PrototypeContractError(f"PROTOTYPE_JOURNEY_ROUTE_NOT_REACHABLE:{sorted(missing)[0]}")
    return [route for route in routes if route in reachable]


def inspect_artifact_structure(run_root: Path) -> dict[str, Any]:
    root = Path(run_root).resolve(); prototype_root = root / "prototype"
    artifacts = sorted(path.relative_to(root).as_posix() for path in prototype_root.rglob("*") if path.is_file())
    if not artifacts:
        raise PrototypeContractError("PROTOTYPE_ARTIFACT_BUNDLE_EMPTY")
    graph = discover_artifact_route_graph(prototype_root)
    interactions = discover_artifact_interactions(prototype_root, graph)
    locators = list(graph["canonical_paths"])
    return {
        "prototype_root": prototype_root, "artifact_refs": artifacts, "route_locators": locators,
        "route_graph": graph, "interactions": interactions,
        "routes": [
            {"route_id": derive_route_id(locator), "path": locator, "surface_label": locator, "semantic_refs": []}
            for locator in locators
        ],
    }


def normalize_surface_locator(locator: Any, actual_locators: Sequence[str]) -> str:
    """Resolve a syntactic alias to exactly one actual canonical surface."""
    raw = _text(locator, "PROTOTYPE_SURFACE_LOCATOR_MISSING")
    try:
        canonical = canonicalize_route_syntax(raw)
    except PrototypeContractError as error:
        raise PrototypeContractError(f"PROTOTYPE_SIDECAR_LOCATOR_NOT_FOUND:{raw}") from error
    candidates = [item for item in actual_locators if canonicalize_route_syntax(item) == canonical]
    if not candidates:
        raise PrototypeContractError(f"PROTOTYPE_SIDECAR_LOCATOR_NOT_FOUND:{raw}")
    if len(candidates) != 1:
        raise PrototypeContractError(f"PROTOTYPE_SIDECAR_LOCATOR_AMBIGUOUS:{raw}")
    return canonical


def _validate_ref(ref: str, source_catalog: Mapping[str, Any], *, review_only: bool = False) -> str:
    lowered = ref.lower()
    if "r4.1" in lowered or "r4_1" in lowered or "critic-guided-revision" in lowered:
        raise PrototypeContractError(f"R4_1_EXPERIMENTAL_REF_FORBIDDEN:{ref}")
    if ref not in source_catalog:
        raise PrototypeContractError(f"PROTOTYPE_SEMANTIC_REF_UNKNOWN:{ref}")
    authority = source_catalog[ref].get("authority_class") if isinstance(source_catalog[ref], Mapping) else None
    is_review = authority == "NON_AUTHORITATIVE_REVIEW_CONTEXT"
    if review_only and not is_review:
        raise PrototypeContractError(f"PROTOTYPE_REVIEW_REF_NOT_REVIEW_CONTEXT:{ref}")
    if not review_only and is_review:
        raise PrototypeContractError(f"PROTOTYPE_REVIEW_REF_CANNOT_BE_PRODUCT_SEMANTIC:{ref}")
    return ref


def _legacy_or_minimal_surface(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "locator": raw.get("locator", raw.get("route_or_surface_locator")),
        "label": raw.get("label", raw.get("human_label")), "semantic_refs": raw.get("semantic_refs"),
        "review_refs": raw.get("review_refs", raw.get("review_exploration_refs")),
        "interactions": raw.get("interactions", raw.get("interaction_refs")),
    }


def _catalog_refs(source_catalog: Mapping[str, Any], prefix: str) -> list[str]:
    return sorted(ref for ref in source_catalog if ref.startswith(prefix))


def _derive_journeys(
    routes: Sequence[Mapping[str, Any]], source_catalog: Mapping[str, Any], route_graph: Mapping[str, Any],
    interactions: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    journey_refs = _catalog_refs(source_catalog, "CANDIDATE::journeys::")
    if not journey_refs:
        raise PrototypeContractError("PROTOTYPE_ACCEPTED_JOURNEY_MISSING")
    reachable = _reachable_routes(route_graph, interactions)
    ids = {str(route["path"]): str(route["route_id"]) for route in routes}
    route_ids = [ids[path] for path in reachable]
    return [{"journey_ref": ref, "route_ids": route_ids, "primary": index == 0} for index, ref in enumerate(journey_refs)]


def _derive_trace(
    routes: Sequence[Mapping[str, Any]], journeys: Sequence[Mapping[str, Any]], source_catalog: Mapping[str, Any],
    interactions: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for route in routes:
        entries.append({"kind": "ROUTE", "prototype_ref": f"route:{route['route_id']}", "semantic_refs": list(route["semantic_refs"])})
    for journey in journeys:
        entries.append({"kind": "JOURNEY", "prototype_ref": "journey:" + str(journey["journey_ref"]), "semantic_refs": [str(journey["journey_ref"])]})
    for interaction in interactions:
        interaction_id = str(interaction["interaction_id"])
        entries.append({
            "kind": "INTERACTION", "prototype_ref": f"interaction:{interaction_id}",
            "semantic_refs": [f"PROTOTYPE_SOLUTION::INTERACTION::{interaction_id}"],
        })
    accepted_workflows = _catalog_refs(source_catalog, "CANDIDATE::workflows::")
    for route in routes:
        workflow_refs = [ref for ref in route["semantic_refs"] if ref.startswith("CANDIDATE::workflows::")]
        entries.append({
            "kind": "WORKFLOW_STATE", "prototype_ref": f"route:{route['route_id']}:state",
            "semantic_refs": workflow_refs or accepted_workflows or ["PROTOTYPE_SOLUTION::SURFACE_STATE"],
        })
    return entries


def _derive_fixtures(artifact_refs: Sequence[str]) -> list[dict[str, Any]]:
    return [{
        "fixture_id": "fixture-prototype-bundle", "authority_class": "PROTOTYPE_FIXTURE_ONLY",
        "description": "Runtime-default classification for all sample data in the prototype artifact bundle.",
        "artifact_refs": list(artifact_refs),
    }]


def _derive_reconciliation(
    routes: Sequence[Mapping[str, Any]], artifact_refs: Sequence[str], source_catalog: Mapping[str, Any],
    browser_scenarios: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    mapped = {ref for route in routes for ref in route["semantic_refs"]}
    product_refs = {
        ref for ref, value in source_catalog.items()
        if isinstance(value, Mapping) and value.get("authority_class") != "NON_AUTHORITATIVE_REVIEW_CONTEXT"
    }
    entries: list[dict[str, Any]] = []
    for route in routes:
        entries.append({
            "category": "SOLUTION_VARIATION", "prototype_refs": [f"route:{route['route_id']}"],
            "candidate_or_decision_refs": list(route["semantic_refs"]),
            "reason": "Runtime observed a concrete artifact surface mapped to accepted semantics.",
            "semantic_impact": "NON_MATERIAL", "requires_human_attention": False, "authority_invention": False,
        })
    missing = sorted(product_refs - mapped)
    if missing:
        entries.append({
            "category": "SPEC_ONLY", "prototype_refs": ["coverage:accepted-semantics-not-directly-mapped"],
            "candidate_or_decision_refs": missing,
            "reason": "Runtime found accepted semantic references without a direct surface mapping.",
            "semantic_impact": "NON_MATERIAL", "requires_human_attention": False, "authority_invention": False,
        })
    for artifact_ref in artifact_refs:
        entries.append({
            "category": "IMPLEMENTATION_DETAIL_ONLY", "prototype_refs": [artifact_ref],
            "candidate_or_decision_refs": [], "reason": "Runtime classified an artifact file as implementation detail.",
            "semantic_impact": "NONE", "requires_human_attention": False, "authority_invention": False,
        })
    for scenario in browser_scenarios:
        entries.append({
            "category": "PROTOTYPE_ONLY", "prototype_refs": [f"browser-scenario:{scenario['scenario_id']}"],
            "candidate_or_decision_refs": [],
            "reason": "Runtime observed a Prototype control-defined browser scenario; it is not Product role authority.",
            "semantic_impact": "NON_MATERIAL", "requires_human_attention": False, "authority_invention": False,
        })
    return entries


def inspect_artifact_claims(
    run_root: Path, source_catalog: Mapping[str, Any], *, design_context_refs: Sequence[str] = (),
    allow_browser_only_surfaces: bool = False,
) -> dict[str, Any]:
    structure = inspect_artifact_structure(run_root); root = Path(run_root).resolve(); sidecar_path = root / SIDECAR_NAME
    if not sidecar_path.is_file():
        raise PrototypeContractError("PROTOTYPE_SEMANTIC_SIDECAR_MISSING")
    sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
    if not isinstance(sidecar, Mapping):
        raise PrototypeContractError("PROTOTYPE_SEMANTIC_SIDECAR_INVALID")
    supplied_schema = sidecar.get("schema_version")
    if supplied_schema is not None and supplied_schema != SIDECAR_SCHEMA:
        raise PrototypeContractError("PROTOTYPE_SEMANTIC_SIDECAR_INVALID")
    raw_surfaces = sidecar.get("surfaces")
    if not isinstance(raw_surfaces, list) or not raw_surfaces:
        raise PrototypeContractError("PROTOTYPE_SEMANTIC_SURFACES_MISSING")

    actual_locators = structure["route_locators"]; mapped_locators: set[str] = set(); routes = []
    review_mappings = []; interaction_notes = []
    for raw_value in raw_surfaces:
        if not isinstance(raw_value, Mapping):
            raise PrototypeContractError("PROTOTYPE_SEMANTIC_SURFACE_INVALID")
        raw = _legacy_or_minimal_surface(raw_value)
        locator = (
            canonicalize_route_syntax(raw["locator"])
            if allow_browser_only_surfaces else normalize_surface_locator(raw["locator"], actual_locators)
        )
        if locator in mapped_locators:
            raise PrototypeContractError("PROTOTYPE_ROUTE_NOT_UNIQUE")
        mapped_locators.add(locator); route_id = derive_route_id(locator)
        semantic_refs = [_validate_ref(ref, source_catalog) for ref in _string_list(raw["semantic_refs"], "PROTOTYPE_ROUTE_TRACE_MISSING", required=True)]
        review_refs = [_validate_ref(ref, source_catalog, review_only=True) for ref in _string_list(raw["review_refs"], "PROTOTYPE_REVIEW_REF_INVALID")]
        notes = _interaction_notes(raw["interactions"])
        routes.append({
            "route_id": route_id, "path": locator, "surface_label": _text(raw["label"], "PROTOTYPE_SURFACE_LABEL_MISSING"),
            "semantic_refs": semantic_refs,
        })
        interaction_notes.extend({
            "route_id": route_id, "note": note, "classification": "PROTOTYPE_INTERACTION_NOTE",
            "authority": "NON_AUTHORITATIVE",
        } for note in notes)
        if review_refs:
            review_mappings.append({"route_id": route_id, "review_refs": review_refs})
    missing = set(actual_locators) - mapped_locators
    if missing:
        raise PrototypeContractError(f"PROTOTYPE_MATERIAL_SURFACE_ORPHAN:{sorted(missing)[0]}")
    fixtures = _derive_fixtures(structure["artifact_refs"])
    route_graph = copy.deepcopy(structure["route_graph"])
    route_graph["canonical_paths"] = [str(route["path"]) for route in routes]
    return {
        "sidecar": copy.deepcopy(dict(sidecar)), "sidecar_path": sidecar_path,
        "sidecar_contract_hash": MINIMAL_SIDECAR_CONTRACT_HASH,
        "artifact_refs": structure["artifact_refs"], "routes": routes,
        "route_graph": route_graph, "artifact_interactions": structure["interactions"],
        "interaction_notes": interaction_notes, "fixtures": fixtures,
        "design_context_refs": sorted(set(design_context_refs)),
        "review_mappings": review_mappings,
        "runtime_derivation": {
            "route_ids": True, "route_graph": True, "artifact_interactions": True, "browser_verified_surfaces": False,
            "journey_coverage": False, "primary_journey": False, "fixtures": True,
            "reconciliation": False, "host_reconciliation_ignored": "reconciliation" in sidecar,
            "interaction_notes_authoritative": False,
        },
    }


def complete_artifact_inspection(
    claims: Mapping[str, Any], source_catalog: Mapping[str, Any], *,
    browser_interactions: Sequence[Mapping[str, Any]] = (),
    browser_scenarios: Sequence[Mapping[str, Any]] = (),
    browser_verified_surface_paths: Sequence[str] = (),
    browser_entry_path: str | None = None,
) -> dict[str, Any]:
    result = copy.deepcopy(dict(claims))
    if browser_entry_path is not None:
        result["route_graph"]["entry_path"] = browser_entry_path
    combined = list(result["artifact_interactions"]) + [copy.deepcopy(dict(item)) for item in browser_interactions]
    interactions = list({str(item["interaction_id"]): item for item in combined}.values())
    journey_interactions = list(browser_interactions) if browser_interactions else interactions
    journeys = _derive_journeys(result["routes"], source_catalog, result["route_graph"], journey_interactions)
    result.update({
        "artifact_interactions": interactions,
        "browser_observed_interactions": [copy.deepcopy(dict(item)) for item in browser_interactions],
        "browser_scenarios": [copy.deepcopy(dict(item)) for item in browser_scenarios],
        "browser_verified_surface_paths": sorted(set(browser_verified_surface_paths)),
        "journey_coverage": journeys,
        "trace_entries": _derive_trace(result["routes"], journeys, source_catalog, interactions),
        "reconciliation_entries": _derive_reconciliation(
            result["routes"], result["artifact_refs"], source_catalog, browser_scenarios,
        ),
    })
    result["runtime_derivation"].update({
        "browser_verified_surfaces": set(browser_verified_surface_paths) == {
            str(route["path"]) for route in result["routes"]
        },
        "journey_coverage": True, "primary_journey": True, "reconciliation": True,
    })
    return result


def inspect_artifact_bundle(
    run_root: Path, source_catalog: Mapping[str, Any], *, design_context_refs: Sequence[str] = (),
    browser_interactions: Sequence[Mapping[str, Any]] = (),
    browser_scenarios: Sequence[Mapping[str, Any]] = (),
    browser_verified_surface_paths: Sequence[str] = (),
    browser_entry_path: str | None = None,
) -> dict[str, Any]:
    claims = inspect_artifact_claims(
        run_root, source_catalog, design_context_refs=design_context_refs,
        allow_browser_only_surfaces=bool(browser_interactions),
    )
    return complete_artifact_inspection(
        claims, source_catalog, browser_interactions=browser_interactions, browser_scenarios=browser_scenarios,
        browser_verified_surface_paths=browser_verified_surface_paths,
        browser_entry_path=browser_entry_path,
    )
