"""Exact-viewport Chrome DevTools validation without third-party browser libraries."""

from __future__ import annotations

import base64
import contextlib
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import Any, Mapping, Sequence

from .artifact import canonicalize_route_syntax, discover_artifact_interactions, discover_artifact_route_graph
from .contracts import PrototypeContractError, canonical_hash


class BrowserValidationError(RuntimeError):
    pass


DEFAULT_CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
MAX_SCENARIO_TRANSITION_DEPTH = 2
MAX_SCENARIO_STATES = 16
MAX_SCENARIO_CANDIDATES_PER_STATE = 24


@dataclass(frozen=True)
class BrowserScenarioState:
    """A bounded browser-observed presentation state, never Product authority."""

    scenario_id: str
    fingerprint: str
    depth: int
    control_path: tuple[str, ...]
    current_route: str
    classification: str = "PROTOTYPE_ONLY_PRESENTATION"
    authority_class: str = "NON_AUTHORITATIVE_BROWSER_OBSERVATION"
    prototype_role: None = None


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); return int(sock.getsockname()[1])


@contextlib.contextmanager
def _server(root: Path):
    port = _free_port(); handler = partial(_QuietHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    import threading
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        yield port
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)


def _read_exact(stream: socket.socket, count: int) -> bytes:
    result = bytearray()
    while len(result) < count:
        block = stream.recv(count - len(result))
        if not block:
            raise BrowserValidationError("CDP_WEBSOCKET_CLOSED")
        result.extend(block)
    return bytes(result)


class _WebSocket:
    def __init__(self, url: str, timeout: int) -> None:
        parsed = urllib.parse.urlparse(url); self.stream = socket.create_connection((parsed.hostname, parsed.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {parsed.path or '/'} HTTP/1.1\r\nHost: {parsed.hostname}:{parsed.port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.stream.sendall(request.encode("ascii")); response = bytearray()
        while b"\r\n\r\n" not in response:
            response.extend(self.stream.recv(4096))
        if not response.startswith(b"HTTP/1.1 101"):
            raise BrowserValidationError("CDP_WEBSOCKET_HANDSHAKE_FAILED")

    def send_json(self, value: Mapping[str, Any]) -> None:
        payload = json.dumps(value, separators=(",", ":")).encode("utf-8"); mask = os.urandom(4); length = len(payload)
        if length < 126:
            header = bytes([0x81, 0x80 | length])
        elif length < 65536:
            header = bytes([0x81, 0x80 | 126]) + struct.pack("!H", length)
        else:
            header = bytes([0x81, 0x80 | 127]) + struct.pack("!Q", length)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.stream.sendall(header + mask + masked)

    def receive_json(self) -> dict[str, Any]:
        first, second = _read_exact(self.stream, 2); opcode = first & 0x0F; length = second & 0x7F
        if length == 126:
            length = struct.unpack("!H", _read_exact(self.stream, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _read_exact(self.stream, 8))[0]
        mask = _read_exact(self.stream, 4) if second & 0x80 else b""; payload = _read_exact(self.stream, length)
        if mask:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        if opcode == 0x9:
            return self.receive_json()
        if opcode == 0x8:
            raise BrowserValidationError("CDP_WEBSOCKET_CLOSED")
        return json.loads(payload.decode("utf-8"))

    def close(self) -> None:
        self.stream.close()


class _CdpPage:
    def __init__(self, websocket_url: str, timeout: int) -> None:
        self.websocket = _WebSocket(websocket_url, timeout); self.sequence = 0; self.events: list[dict[str, Any]] = []

    def call(self, method: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
        self.sequence += 1; message_id = self.sequence
        self.websocket.send_json({"id": message_id, "method": method, "params": dict(params or {})})
        while True:
            message = self.websocket.receive_json()
            if message.get("id") == message_id:
                if "error" in message:
                    raise BrowserValidationError(f"CDP_CALL_FAILED:{method}:{message['error']}")
                return dict(message.get("result", {}))
            self.events.append(message)

    def wait_event(self, method: str, timeout_seconds: int) -> None:
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            for index, event in enumerate(self.events):
                if event.get("method") == method:
                    self.events.pop(index); return
            event = self.websocket.receive_json()
            if event.get("method") == method:
                return
            self.events.append(event)
        raise BrowserValidationError(f"CDP_EVENT_TIMEOUT:{method}")

    def close(self) -> None:
        self.websocket.close()


@contextlib.contextmanager
def _cdp_page(chrome_path: Path, timeout_seconds: int):
    with tempfile.TemporaryDirectory(prefix="aipe-r6-chrome-") as directory:
        profile = Path(directory); command = [
            str(chrome_path), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--disable-background-networking",
            "--disable-component-update", "--no-first-run", "--remote-debugging-port=0", f"--user-data-dir={profile}", "about:blank",
        ]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
        active = profile / "DevToolsActivePort"; deadline = time.time() + timeout_seconds
        while time.time() < deadline and not active.is_file() and process.poll() is None:
            time.sleep(0.05)
        if not active.is_file():
            process.terminate(); raise BrowserValidationError("CHROME_DEVTOOLS_NOT_READY")
        port = int(active.read_text(encoding="utf-8").splitlines()[0])
        request = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{urllib.parse.quote('about:blank', safe='')}", method="PUT")
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            target = json.load(response)
        page = _CdpPage(target["webSocketDebuggerUrl"], timeout_seconds)
        try:
            page.call("Page.enable"); page.call("Runtime.enable"); page.call("Log.enable"); yield page
        finally:
            page.close(); process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)


_MEASURE = r"""(()=>{const visible=e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();return s.display!=='none'&&s.visibility!=='hidden'&&s.pointerEvents!=='none'&&r.width>0&&r.height>0};
const inside=e=>{const r=e.getBoundingClientRect();return visible(e)&&r.left>=0&&r.right<=innerWidth&&r.top<innerHeight&&r.bottom>0};
const locator=e=>{if(e.id)return '#'+e.id;for(const k of ['href','data-route','data-task-route','data-service-route','data-modal-route'])if(e.getAttribute(k))return `[${k}="${e.getAttribute(k)}"]`;return e.tagName.toLowerCase()};
const nav=[...document.querySelectorAll('nav a')].filter(visible);const actions=[...document.querySelectorAll('a[href],button,[data-route],[data-task-route],[data-service-route],[data-modal-route]')].filter(visible);
const links=actions.map(e=>({locator:locator(e),destination:e.getAttribute('href')||e.dataset.route||e.dataset.taskRoute||e.dataset.serviceRoute||e.dataset.modalRoute||null})).filter(x=>x.destination);
const main=document.querySelector('main')||document.querySelector('#app')||document.body;const text=(main.innerText||'').replace(/\s+/g,' ').trim();
return {innerWidth,scrollWidth:document.documentElement.scrollWidth,overflow:document.documentElement.scrollWidth>innerWidth,
navCount:nav.length,navUsable:nav.length>0&&nav.every(inside),primaryActionReachable:actions.some(inside),
materialContentPresent:text.length>=12,contentText:text.slice(0,4000),titleText:(main.querySelector('h1,h2')?.innerText||'').trim(),links};})()"""

_OBSERVE_SCENARIO = r"""(()=>{const visible=e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();return s.display!=='none'&&s.visibility!=='hidden'&&s.pointerEvents!=='none'&&r.width>0&&r.height>0};
const esc=s=>CSS.escape(String(s));const path=e=>{if(e.id)return '#'+esc(e.id);const parts=[];for(let n=e;n&&n!==document.body;n=n.parentElement){let p=n.tagName.toLowerCase();const siblings=n.parentElement?[...n.parentElement.children].filter(x=>x.tagName===n.tagName):[];if(siblings.length>1)p+=`:nth-of-type(${siblings.indexOf(n)+1})`;parts.unshift(p)}return 'body>'+parts.join('>')};
const routeValues=e=>[...e.attributes].map(a=>a.value).filter(v=>v&&(/^(#\/|\/)/.test(v)));const controls=[...document.querySelectorAll('button,[role="button"],[role="tab"],[role="menuitem"],[role="option"],summary,[tabindex]')].filter(e=>visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&!e.closest('form')&&!(e.tagName==='A'&&e.getAttribute('href'))).slice(0,24).map(e=>({locator:path(e),label:(e.getAttribute('aria-label')||e.innerText||e.title||'').replace(/\s+/g,' ').trim().slice(0,160)}));
const nav=[...document.querySelectorAll('a[href],nav button,[role="link"]')].filter(visible).flatMap(e=>routeValues(e).map(destination=>({locator:path(e),destination}))).slice(0,64);
const selected=[...document.querySelectorAll('[aria-selected="true"],[aria-current],[aria-pressed="true"],input:checked,.active,.current,.selected')].filter(visible).slice(0,16).map(e=>path(e));
const surfaces=[...document.querySelectorAll('main,[role="main"],dialog,[role="dialog"],[aria-modal="true"]')].filter(visible).slice(0,8).map(e=>({locator:path(e),heading:(e.querySelector('h1,h2,h3')?.innerText||'').replace(/\s+/g,' ').trim().slice(0,240)}));
return {currentRoute:location.hash||'#/',navigationTargets:nav,selectedControls:selected,visibleSurfaces:surfaces,candidates:controls};})()"""

_CLICK_SCENARIO_CONTROL = """new Promise(resolve=>{const e=document.querySelector(%s);if(!e){resolve(false);return}e.click();setTimeout(()=>resolve(true),80)})"""


class BrowserValidator:
    def __init__(self, chrome_path: Path | None = None, *, timeout_seconds: int = 30) -> None:
        candidate = chrome_path or DEFAULT_CHROME; resolved = Path(candidate) if Path(candidate).is_file() else Path(shutil.which("google-chrome") or "")
        if not resolved.is_file():
            raise BrowserValidationError("REAL_BROWSER_NOT_AVAILABLE")
        self.chrome_path = resolved; self.timeout_seconds = timeout_seconds

    @property
    def profile(self) -> dict[str, Any]:
        return {"browser": "CHROME_CDP_HEADLESS", "widths": [375, 1440], "height": 900, "scenario_discovery": {"mode": "GENERIC_BROWSER_BEHAVIOR", "max_transition_depth": MAX_SCENARIO_TRANSITION_DEPTH, "max_states": MAX_SCENARIO_STATES, "max_candidates_per_state": MAX_SCENARIO_CANDIDATES_PER_STATE}, "checks": ["EXACT_DEVICE_METRICS", "DOM_SCROLL_WIDTH", "SCENARIO_APPLICABLE_NAVIGATION_BOUNDS", "MATERIAL_CONTENT", "DISTINGUISHABLE_ROUTE", "BEHAVIORAL_REACHABILITY", "RUNTIME_EXCEPTION"]}

    @staticmethod
    def _evaluate(page: _CdpPage, expression: str) -> Any:
        return page.call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})["result"].get("value")

    @classmethod
    def _scenario_fingerprint(cls, observation: Mapping[str, Any]) -> str:
        route = cls._canonical_destination(observation.get("currentRoute")) or str(observation.get("currentRoute") or "")
        return canonical_hash({
            "current_route": route,
            "navigation_targets": sorted({str(item.get("destination")) for item in observation.get("navigationTargets", []) if item.get("destination")}),
            "selected_controls": sorted(str(item) for item in observation.get("selectedControls", [])),
            "visible_surface_identity": sorted((str(item.get("locator", "")), str(item.get("heading", ""))) for item in observation.get("visibleSurfaces", [])),
        })

    @classmethod
    def _click_scenario_control(cls, page: _CdpPage, locator: str) -> bool:
        return bool(cls._evaluate(page, _CLICK_SCENARIO_CONTROL % json.dumps(locator)))

    @classmethod
    def _restore_scenario(cls, page: _CdpPage, url: str, control_path: Sequence[str], timeout_seconds: int) -> bool:
        document_url, marker, fragment = url.partition("#")
        separator = "&" if "?" in document_url else "?"
        reconstruction_url = f"{document_url}{separator}aipe-reconstruct={time.time_ns()}"
        if marker:
            reconstruction_url += "#" + fragment
        page.events.clear(); page.call("Page.navigate", {"url": reconstruction_url}); page.wait_event("Page.loadEventFired", timeout_seconds)
        return all(cls._click_scenario_control(page, locator) for locator in control_path)

    @classmethod
    def _discover_browser_scenarios(
        cls, page: _CdpPage, *, base_url: str, entry_locator: str, entry_path: str,
        route_paths: set[str], timeout_seconds: int,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, set[str]]]:
        start_url = f"{base_url}?aipe-scenario-discovery=1{entry_locator}"
        if not cls._restore_scenario(page, start_url, (), timeout_seconds):
            raise BrowserValidationError("SCENARIO_ROOT_NOT_RECONSTRUCTIBLE")
        initial = cls._evaluate(page, _OBSERVE_SCENARIO)
        initial_fingerprint = cls._scenario_fingerprint(initial)
        initial_route = cls._canonical_destination(initial.get("currentRoute")) or entry_path
        root = BrowserScenarioState("scenario-" + initial_fingerprint[:16], initial_fingerprint, 0, (), initial_route)
        states = [root]; observations = {root.scenario_id: initial}; seen = {initial_fingerprint}; queue = [root]
        scenario_edges: list[dict[str, Any]] = []; product_edges: list[dict[str, Any]] = []
        destinations: dict[str, set[str]] = {root.scenario_id: set()}
        while queue and len(states) < MAX_SCENARIO_STATES:
            state = queue.pop(0)
            if state.depth >= MAX_SCENARIO_TRANSITION_DEPTH:
                continue
            state_observation = observations[state.scenario_id]
            for candidate in state_observation.get("candidates", [])[:MAX_SCENARIO_CANDIDATES_PER_STATE]:
                locator = str(candidate.get("locator") or "")
                if not locator or not cls._restore_scenario(page, start_url, state.control_path, timeout_seconds):
                    continue
                before = cls._evaluate(page, _OBSERVE_SCENARIO)
                if not cls._click_scenario_control(page, locator):
                    continue
                after = cls._evaluate(page, _OBSERVE_SCENARIO); fingerprint = cls._scenario_fingerprint(after)
                if fingerprint == cls._scenario_fingerprint(before):
                    continue
                target_id = "scenario-" + fingerprint[:16]
                scenario_edges.append({"transition_type": "SCENARIO_TRANSITION", "source_scenario_id": state.scenario_id, "destination_scenario_id": target_id, "control_locator": locator, "depth": state.depth + 1, "browser_observed": True})
                source_route = cls._canonical_destination(before.get("currentRoute")) or state.current_route
                target_route = cls._canonical_destination(after.get("currentRoute")) or source_route
                if source_route in route_paths and target_route in route_paths and target_route != source_route:
                    record = {"source_surface": source_route, "element_locator": locator, "effect": "NAVIGATE", "transition_type": "PRODUCT_NAVIGATION_TRANSITION", "destination_surface": target_route, "discovery": "BROWSER_SCENARIO_BEHAVIOR", "artifact_ref": f"browser:{target_id}", "scenario_id": target_id}
                    key = canonical_hash(record); product_edges.append({"interaction_id": f"interaction-{key[:16]}", **record}); destinations.setdefault(target_id, set()).add(target_route)
                if fingerprint in seen or len(states) >= MAX_SCENARIO_STATES:
                    continue
                seen.add(fingerprint)
                new_state = BrowserScenarioState(target_id, fingerprint, state.depth + 1, state.control_path + (locator,), target_route)
                states.append(new_state); observations[target_id] = after; destinations.setdefault(target_id, set()); queue.append(new_state)
        scenarios = [{**asdict(state), "control_path": list(state.control_path), "label": f"Browser-observed state {index + 1}"} for index, state in enumerate(states)]
        for state in states:
            observed = observations[state.scenario_id]
            source_route = cls._canonical_destination(observed.get("currentRoute")) or state.current_route
            for link in observed.get("navigationTargets", []):
                target = cls._canonical_destination(link.get("destination"))
                if source_route not in route_paths or target not in route_paths:
                    continue
                destinations[state.scenario_id].add(target)
                record = {"source_surface": source_route, "element_locator": link.get("locator"), "effect": "NAVIGATE", "transition_type": "PRODUCT_NAVIGATION_TRANSITION", "destination_surface": target, "discovery": "BROWSER_RENDERED_CONTROL", "artifact_ref": f"browser:{state.scenario_id}", "scenario_id": state.scenario_id}
                key = canonical_hash(record); product_edges.append({"interaction_id": f"interaction-{key[:16]}", **record})
        return scenarios, scenario_edges, product_edges, destinations

    @classmethod
    def _set_hash(cls, page: _CdpPage, path: str) -> None:
        encoded = json.dumps(path)
        cls._evaluate(page, f"new Promise(resolve=>{{location.hash={encoded};setTimeout(resolve,60)}})")

    @staticmethod
    def _canonical_destination(value: Any) -> str | None:
        if not isinstance(value, str) or not value or value.startswith(("javascript:", "mailto:", "tel:")):
            return None
        try:
            return canonicalize_route_syntax(value, allow_bare=True)
        except PrototypeContractError:
            return None

    @staticmethod
    def _fatal(events: Sequence[Mapping[str, Any]]) -> bool:
        return any(
            event.get("method") == "Runtime.exceptionThrown"
            or event.get("method") == "Log.entryAdded" and str(event.get("params", {}).get("entry", {}).get("level", "")).lower() == "error"
            for event in events
        )

    @staticmethod
    def _reachable(entry: str, paths: set[str], interactions: Sequence[Mapping[str, Any]]) -> set[str]:
        reachable = {entry}; changed = True
        while changed:
            before = len(reachable)
            reachable.update(
                str(item["destination_surface"]) for item in interactions
                if item.get("source_surface") in reachable and item.get("destination_surface") in paths
            )
            changed = len(reachable) != before
        return reachable

    def diagnose(self, *, prototype_root: Path, routes: Sequence[Mapping[str, Any]], journey_coverage: Sequence[Mapping[str, Any]], evidence_root: Path) -> dict[str, Any]:
        root = Path(prototype_root).resolve(); evidence = Path(evidence_root).resolve(); evidence.mkdir(parents=True, exist_ok=True)
        if not (root / "index.html").is_file():
            raise BrowserValidationError("PROTOTYPE_ENTRYPOINT_MISSING")
        try:
            static_graph = discover_artifact_route_graph(root)
            static_interactions = discover_artifact_interactions(root, static_graph)
        except (PrototypeContractError, OSError):
            static_graph = {"entry_path": str(routes[0]["path"]), "canonical_paths": []}; static_interactions = []
        route_paths = {str(route["path"]) for route in routes}; entry_path = str(routes[0]["path"])
        navigation = {
            str(item["canonical_path"]): str(item["navigation_locator"])
            for item in static_graph.get("routes", []) if item.get("canonical_path") and item.get("navigation_locator")
        }
        screenshots: list[dict[str, Any]] = []; measurements: list[dict[str, Any]] = []; failures: list[dict[str, Any]] = []
        browser_interactions: dict[str, dict[str, Any]] = {}; scenarios: list[dict[str, Any]] = []
        scenario_destinations: dict[str, set[str]] = {}; route_scenarios: dict[str, str] = {}; verified_paths: set[str] = set()
        with _server(root) as port, _cdp_page(self.chrome_path, self.timeout_seconds) as page:
            base_url = f"http://127.0.0.1:{port}/index.html"
            page.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            page.events.clear(); page.call("Page.navigate", {"url": base_url}); page.wait_event("Page.loadEventFired", self.timeout_seconds)
            observed_entry = self._evaluate(page, "location.hash||'#/'")
            canonical_entry = self._canonical_destination(observed_entry)
            if canonical_entry in route_paths:
                entry_path = str(canonical_entry)
            else:
                bare = self._evaluate(page, _MEASURE)
                bare_fingerprint = canonical_hash({"title": bare["titleText"], "text": bare["contentText"]})
                for route in routes:
                    candidate = str(route["path"]); self._set_hash(page, navigation.get(candidate, candidate)); rendered = self._evaluate(page, _MEASURE)
                    candidate_fingerprint = canonical_hash({"title": rendered["titleText"], "text": rendered["contentText"]})
                    if candidate_fingerprint == bare_fingerprint:
                        entry_path = candidate; break
                self._set_hash(page, navigation.get(entry_path, entry_path))
            scenarios, scenario_transitions, discovered_product_edges, scenario_destinations = self._discover_browser_scenarios(
                page, base_url=base_url, entry_locator=navigation.get(entry_path, entry_path), entry_path=entry_path,
                route_paths=route_paths, timeout_seconds=self.timeout_seconds,
            )
            for record in discovered_product_edges:
                browser_interactions[str(record["interaction_id"])] = record
            for route in routes:
                path = str(route["path"])
                scenario = next((item for item in scenarios if path in scenario_destinations.get(str(item["scenario_id"]), set())), scenarios[0])
                route_scenarios[path] = str(scenario["scenario_id"])
            for width in (375, 1440):
                page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": False})
                for route in routes:
                    query = urllib.parse.quote(f"{width}-{route['route_id']}", safe="")
                    path = str(route["path"]); scenario = next(item for item in scenarios if item["scenario_id"] == route_scenarios[path])
                    validation_url = f"{base_url}?aipe-validation={query}{navigation.get(entry_path, entry_path)}"
                    if not self._restore_scenario(page, validation_url, scenario["control_path"], self.timeout_seconds):
                        failures.append({"route_id": route["route_id"], "width": width, "scenario_id": scenario["scenario_id"], "reason": "SCENARIO_STATE_NOT_RECONSTRUCTIBLE"}); continue
                    self._set_hash(page, "#/__aipe_missing_surface__")
                    sentinel = self._evaluate(page, _MEASURE); sentinel_hash = canonical_hash({"title": sentinel["titleText"], "text": sentinel["contentText"]})
                    actual_locator = navigation.get(path, path)
                    page.events.clear(); self._set_hash(page, actual_locator); measured = self._evaluate(page, _MEASURE)
                    fingerprint = canonical_hash({"title": measured["titleText"], "text": measured["contentText"]})
                    distinguishable = path == entry_path or fingerprint != sentinel_hash
                    fatal = self._fatal(page.events)
                    failure = measured["innerWidth"] != width or measured["overflow"] or not measured["navUsable"] or not measured["primaryActionReachable"] or not measured["materialContentPresent"] or not distinguishable or fatal
                    measurements.append({"route_id": route["route_id"], "path": path, "width": width, "actual_locator": actual_locator, "scenario_id": scenario["scenario_id"], "distinguishable_from_missing_route": distinguishable, **{key: value for key, value in measured.items() if key != "contentText" and key != "links"}})
                    if failure:
                        failures.append({"route_id": route["route_id"], "width": width, "scenario_id": scenario["scenario_id"], "measurement": {key: value for key, value in measured.items() if key not in {"contentText", "links"}}, "distinguishable_from_missing_route": distinguishable, "fatal": fatal}); continue
                    verified_paths.add(path)
                    for link in measured["links"]:
                        destination = self._canonical_destination(link["destination"])
                        if destination not in route_paths:
                            continue
                        record = {"source_surface": path, "element_locator": link["locator"], "effect": "NAVIGATE", "transition_type": "PRODUCT_NAVIGATION_TRANSITION", "destination_surface": destination, "discovery": "BROWSER_RENDERED_CONTROL", "artifact_ref": f"browser:{scenario['scenario_id']}", "scenario_id": scenario["scenario_id"]}
                        key = canonical_hash(record); browser_interactions[key] = {"interaction_id": f"interaction-{key[:16]}", **record}
                    capture = page.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
                    safe_id = "".join(character if character.isalnum() else "-" for character in str(route["route_id"]))
                    screenshot = evidence / f"{safe_id}-{width}.png"; screenshot.write_bytes(base64.b64decode(capture["data"]))
                    screenshots.append({"route_id": route["route_id"], "width": width, "artifact": screenshot.name})
        css = "\n".join(path.read_text(encoding="utf-8") for path in root.rglob("*.css"))
        responsive_policy_explicit = "@media" in css
        observed_interactions = sorted(browser_interactions.values(), key=lambda item: item["interaction_id"])
        reachable = self._reachable(entry_path, route_paths, observed_interactions)
        cross_page_valid = reachable == route_paths
        responsive_375 = not any(item["width"] == 375 for item in failures)
        responsive_1440 = not any(item["width"] == 1440 for item in failures)
        status = "PASS" if not failures and responsive_policy_explicit and cross_page_valid else "FAIL"
        return {
            "schema_version": "AIPE_M2_R6_BROWSER_VALIDATION_V1", "status": status, "browser": "CHROME_CDP_HEADLESS",
            "routes_loaded": len(routes), "screenshots": screenshots, "measurements": measurements,
            "failures": failures, "responsive_policy_explicit": responsive_policy_explicit,
            "responsive_375_valid": responsive_375, "responsive_1440_valid": responsive_1440,
            "critical_horizontal_overflow_present": any(item.get("measurement", {}).get("overflow", False) for item in failures),
            "browser_fatal_error_present": any(item.get("fatal", False) for item in failures),
            "cross_page_navigation_valid": cross_page_valid, "primary_journey_reachable": cross_page_valid,
            "artifact_interaction_count": len(static_interactions), "browser_observed_interaction_count": len(observed_interactions),
            "browser_observed_interactions": observed_interactions, "browser_scenarios": scenarios,
            "browser_scenario_transitions": scenario_transitions,
            "browser_navigation_graph": {"scenario_transitions": scenario_transitions, "product_navigation_transitions": observed_interactions},
            "scenario_state_count": len(scenarios), "scenario_discovery_max_depth": MAX_SCENARIO_TRANSITION_DEPTH,
            "scenario_discovery_max_states": MAX_SCENARIO_STATES, "scenario_candidate_bound": MAX_SCENARIO_CANDIDATES_PER_STATE,
            "scenario_state_is_product_actor": False, "scenario_state_can_create_permission": False,
            "browser_behavior_is_final_route_truth": True,
            "route_scenarios": route_scenarios, "browser_verified_surface_paths": sorted(verified_paths),
            "browser_verified_surface_supported": verified_paths == route_paths,
            "dynamic_browser_route_can_pass_without_static_edge": any(
                path not in {str(item.get("destination_surface")) for item in static_interactions if item.get("destination_surface")}
                for path in verified_paths if path != entry_path
            ),
            "nav_usable_is_scenario_aware": True, "all_role_nav_must_be_visible_simultaneously": False,
            "behaviorally_reachable_paths": sorted(reachable), "direct_route_existence_alone_satisfies_journey": False,
            "entry_path": entry_path,
            "dom_measurement": "EXACT_CDP_DEVICE_METRICS_SCENARIO_APPLICABLE_NAV_MATERIAL_CONTENT_AND_ROUTE_FINGERPRINT",
        }

    def validate_result(self, result: Mapping[str, Any], *, routes: Sequence[Mapping[str, Any]], journey_coverage: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        route_ids = {str(route["route_id"]) for route in routes}
        if any(str(route_id) not in route_ids for journey in journey_coverage for route_id in journey["route_ids"]):
            raise BrowserValidationError("JOURNEY_ROUTE_NOT_REACHABLE")
        if result["failures"]:
            raise BrowserValidationError(f"BROWSER_VALIDATION_FAILED:{result['failures'][0]}")
        if not result["responsive_policy_explicit"]:
            raise BrowserValidationError("RESPONSIVE_POLICY_NOT_EXPLICIT")
        if not result["cross_page_navigation_valid"]:
            raise BrowserValidationError("CROSS_PAGE_NAVIGATION_NOT_REACHABLE")
        if not result["browser_verified_surface_supported"]:
            raise BrowserValidationError("BROWSER_SURFACE_NOT_VERIFIED")
        return dict(result)

    def validate(self, *, prototype_root: Path, routes: Sequence[Mapping[str, Any]], journey_coverage: Sequence[Mapping[str, Any]], evidence_root: Path) -> dict[str, Any]:
        result = self.diagnose(
            prototype_root=prototype_root, routes=routes, journey_coverage=journey_coverage,
            evidence_root=evidence_root,
        )
        return self.validate_result(result, routes=routes, journey_coverage=journey_coverage)
