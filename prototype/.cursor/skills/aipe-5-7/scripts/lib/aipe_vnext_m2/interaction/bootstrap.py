"""Bounded, read-only intake and adapters to the existing project owner."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.production.quick import start_normal_product
from aipe_vnext_m2.production.validation_evidence import pin, read_ref

TYPES = ('NEW_PROJECT_BOOTSTRAP', 'AIPE_PROJECT_ITERATION_BOOTSTRAP', 'LEGACY_PROJECT_BOOTSTRAP')
OWNERS = ('candidate-repository', 'human-decisions', 'formal-gate-runtime', 'canonical-product', 'accepted-decisions')
SKIP = {'.git', '__pycache__', 'node_modules', '.venv', '.DS_Store'}
TEXT = {'.md', '.txt', '.py', '.js', '.ts', '.tsx', '.json', '.yaml', '.yml'}


def _inventory(root):
    files, diagnostics, markers = [], [], []
    total = 0
    for current, dirs, names in os.walk(root, followlinks=False):
        if '.git' in dirs and not files:
            markers.append('.git')
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for name in sorted([*dirs, *names]):
            path = Path(current)/name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                diagnostics.append('SYMLINK_NOT_INGESTED:' + relative)
                if name in dirs:
                    dirs.remove(name)
                continue
            if relative.split('/')[0] in OWNERS or name == '.aipe':
                markers.append(relative)
        for name in sorted(names):
            path = Path(current)/name
            if name.startswith('.env'):
                diagnostics.append('NON_INGESTED_PRIVATE_MATERIAL_PRESENT')
                continue
            if name in SKIP or path.is_symlink():
                continue
            if not path.is_file():
                diagnostics.append('SPECIAL_FILE_NOT_INGESTED')
                continue
            size = path.stat().st_size
            if len(files) >= 2048 or size > 2_000_000 or total + size > 16_000_000:
                diagnostics.append('INVENTORY_LIMIT_REQUIRES_SCOPED_INPUT')
                return files, sorted(set(markers)), sorted(set(diagnostics))
            total += size
            ref = pin(path)
            files.append({'path': path.relative_to(root).as_posix(), 'source_ref': ref,
                          'classification': 'HISTORICAL_ARTIFACT', 'authority': 'UNVERIFIED'})
    return files, sorted(set(markers)), sorted(set(diagnostics))


def detect_bootstrap(root, *, human_declaration=None):
    root = Path(root).resolve()
    if not root.is_dir():
        return {'status': 'ASK_HUMAN', 'bootstrap_type': None, 'reason': 'PROJECT_DIRECTORY_REQUIRED',
                'next_action': 'ASK_HUMAN', 'execution_authorization': False}
    inventory, markers, diagnostics = _inventory(root)
    session = root/'human-decisions/session.json'
    # A marker is not authority. Full persisted authority is read at completion.
    existing = session.is_file() and (root/'candidate-repository').is_dir()
    authority_markers = [m for m in markers if m != '.git']
    proposed = (TYPES[1] if existing else None if authority_markers else TYPES[2] if inventory else None if markers else TYPES[0])
    conflict = human_declaration is not None and human_declaration != proposed
    resolved = proposed is not None and not diagnostics and not conflict
    identity = {'root': str(root), 'inventory': inventory, 'markers': markers}
    return {'status': 'DETECTED' if resolved else 'ASK_HUMAN', 'bootstrap_type': proposed if resolved else None,
            'root': str(root), 'inventory': inventory, 'markers': markers,
            'source_identity': canonical_hash(identity), 'confidence': 'HIGH' if resolved else 'UNRESOLVED',
            'reason': 'MULTIPLE_PROJECT_FACTS' if resolved else 'MIXED_OR_INCOMPLETE_PROJECT_FACTS',
            'human_declaration': human_declaration, 'diagnostics': diagnostics,
            'read_targets': ['ProjectState', 'ActiveDecisionReader', 'Learning/Convention', 'candidate/baseline', 'previous closure', 'current issue', 'version'] if existing else [r['path'] for r in inventory],
            'next_action': 'CONTINUE' if resolved else 'ASK_HUMAN', 'execution_authorization': False}


def _fresh(detection):
    current = detect_bootstrap(detection['root'], human_declaration=detection.get('human_declaration'))
    if current.get('source_identity') != detection.get('source_identity') or current['status'] != 'DETECTED':
        raise ValueError('BOOTSTRAP_SOURCES_CHANGED_REDETECT')
    return current


def _historical_facts(detection, assertions=()):
    """Only explicit supplied/extracted assertions; no generic code understanding."""
    facts = []
    refs = {json.dumps(row['source_ref'], sort_keys=True): row for row in detection['inventory']}
    for assertion in assertions:
        ref = assertion['source_ref']
        if json.dumps(ref, sort_keys=True) not in refs or assertion['excerpt'] not in read_ref(ref).decode('utf-8', errors='replace'):
            raise ValueError('LEGACY_ASSERTION_SOURCE_REQUIRED')
        if not all(isinstance(assertion.get(k), str) and assertion[k].strip() for k in ('key', 'value', 'excerpt')):
            raise ValueError('LEGACY_ASSERTION_INVALID')
        facts.append({k: assertion[k] for k in ('key', 'value', 'excerpt', 'source_ref')})
    for row in detection['inventory']:
        if Path(row['path']).suffix not in TEXT:
            continue
        text = read_ref(row['source_ref']).decode('utf-8', errors='replace')
        # A bounded fixture/document annotation. Unstructured semantics are left
        # for a Human question, never silently assigned a winning interpretation.
        for match in re.finditer(r'(?m)^\s*(?:#\s*)?requirement\[([^\]\n]+)\]\s*=\s*([^\n]+)', text):
            facts.append({'key': match[1], 'value': match[2].strip(), 'excerpt': match[0], 'source_ref': row['source_ref']})
        for token in ('已确认', 'PASS', '最终方案', '我们一直这样做'):
            if token in text:
                facts.append({'key': 'historical_claim', 'value': token, 'excerpt': token, 'source_ref': row['source_ref']})
    return [{**row, 'authority': 'UNVERIFIED_HISTORICAL_FACT', 'independent_final_authority': False} for row in facts]


def _result(detection, *, intent, assertions=()):
    facts = _historical_facts(detection, assertions) if detection['bootstrap_type'] == TYPES[2] else []
    keys = {row['key'] for row in facts} - {'historical_claim'}
    conflicts = sorted(k for k in keys if len({r['value'] for r in facts if r['key'] == k}) > 1)
    legacy = detection['bootstrap_type'] == TYPES[2]
    return {'bootstrap_type': detection['bootstrap_type'], 'project_identity': {'workspace_identity': canonical_hash(detection['root'])},
            'intent': intent, 'evidence_sources': detection['inventory'], 'reconstructed_facts': facts,
            'authority_gaps': ['UNVERIFIED_HISTORICAL_AUTHORITY'] if legacy else ['INITIAL_HUMAN_DIRECTION_REQUIRED'],
            'current_candidate': None, 'baseline': None, 'current_stage': 'REQUIREMENT_GAP' if legacy else 'DISCOVERY',
            'mode': 'PRODUCTION', 'unresolved_human_decisions': ['RESOLVE_CONFLICT'] if conflicts else ['CONFIRM_REQUIREMENT_SCOPE'],
            'current_blockers': ['LEGACY_CONFLICT:' + k for k in conflicts],
            'status': 'CONFLICT' if conflicts else 'INTAKE_READY', 'next_action': 'ASK_HUMAN',
            'provenance': {'source_identity': detection['source_identity'], 'trust': 'SOURCE_BYTES_VERIFIED_NOT_AUTHORITY'},
            'execution_authorization': False, 'working_context_ready': False}


def complete_bootstrap(detection, *, intent, runtime=None, iteration_id=None, assertions=(), closure_refs=()):
    """Read-only completion for existing runtime; otherwise return explicit intake."""
    _fresh(detection)
    result = _result(detection, intent=intent, assertions=assertions)
    if detection['bootstrap_type'] != TYPES[1]:
        return result
    if runtime is None or str(runtime.workspace.resolve()) != detection['root']:
        return {**result, 'status': 'BLOCKED', 'current_blockers': ['EXISTING_RUNTIME_OWNER_REQUIRED'],
                'authority_gaps': ['LIVE_AUTHORITY_NOT_RESTORED_BY_BOOTSTRAP']}
    if not isinstance(iteration_id, str) or not iteration_id.strip():
        raise ValueError('ITERATION_IDENTITY_REQUIRED')
    from aipe_vnext_m2.inspection.runtime import inspect_runtime_authority
    from aipe_vnext_m2.inspection.current_issues import current_issue_view
    from aipe_vnext_m2.production.validation_evidence import subject
    working = WorkingContext(runtime).execution_snapshot()
    inspection = inspect_runtime_authority(workspace_root=runtime.workspace, candidate_id=runtime.candidate_id,
        production_binding=runtime.production_binding, runtime=runtime).to_dict()
    manifest = working['convention_context']['assembly_source_manifest']
    # Consume existing E2 current issue/gate/risk projection; missing role bindings
    # remain explicit unknowns rather than zero open issues.
    bindings = WorkingContext(runtime).load().get('e2_role_bindings', {})
    facts = []
    for root, binding in sorted(bindings.items()):
        role = getattr(runtime, '_e2_live_roles', {}).get(root)
        if role is None:
            facts.append({'status': 'UNKNOWN', 'reason': 'E2_ROLE_BINDING_REQUIRES_TRUSTED_REENTRY'})
        else:
            facts.append(current_issue_view(binding['roots']['evidence'], current_subject=subject(role.refreshed())).to_dict())
    closures = []
    for ref in closure_refs:
        read_ref(ref)
        closures.append({'ref': ref, 'authority': 'REFERENCED_HISTORY_ONLY'})
    _fresh(detection)
    blockers = [] if inspection['authority_data_integrity'] == 'COMPLETE' else ['PERSISTED_AUTHORITY_INCOMPLETE']
    return {**result, 'project_identity': manifest['project_ref'],
            'iteration_identity': {'project_ref': manifest['project_ref'], 'iteration_id': iteration_id},
            'current_candidate': manifest['candidate_ref'], 'current_version': manifest['candidate_ref']['candidate_version'],
            'baseline': inspection['identity'].get('canonical_baselines', []),
            'previous_closure': closures, 'current_issues': facts or [{'status': 'NOT_BOUND', 'open_count': None}],
            'authority_gaps': [] if not blockers else blockers, 'current_blockers': blockers,
            'current_stage': working['current_stage'], 'working_context': working,
            'mode': 'PRODUCTION', 'status': 'BLOCKED' if blockers else 'COMPLETE',
            'working_context_ready': not blockers, 'next_action': 'STOP_BLOCKED' if blockers else 'ASK_HUMAN',
            'unresolved_human_decisions': ['CONFIRM_ITERATION_SCOPE'],
            'provenance': {**result['provenance'], 'working_generation': working['convention_context']['assembly_generation_digest']}}


@contextmanager
def _initialization_lock(root):
    # A temporary OS lock coordinates B1 callers. It is not project state and
    # cannot restore authority. Existing owners still enforce their own writes.
    name = 'aipe-bootstrap-' + hashlib.sha256(root.encode()).hexdigest() + '.lock'
    with open(Path(tempfile.gettempdir())/name, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def initialize_bootstrap(detection, *, goal, synthesis_host, run_id, assertions=()):
    """Explicit host integration, never called by NL routing or status.

    start_normal_product owns the only initialization. Missing live binding and
    Host contracts fail there. Legacy source refs are passed as intake, not as
    approvals, decisions, conventions, or validation evidence.
    """
    with _initialization_lock(detection['root']):
        _fresh(detection)
        if detection['bootstrap_type'] not in {TYPES[0], TYPES[2]}:
            raise ValueError('EXISTING_PROJECT_MUST_NOT_REINITIALIZE')
        intake = _result(detection, intent=goal['summary'], assertions=assertions)
        if intake['current_blockers']:
            raise ValueError('LEGACY_CONFLICT_REQUIRES_HUMAN')
        materials = {'source_refs': [r['source_ref'] for r in detection['inventory']],
                     'facts': intake['reconstructed_facts'], 'authority_gaps': intake['authority_gaps'],
                     'authority': 'UNVERIFIED_INTAKE_NOT_APPROVAL'}
        if len(json.dumps(materials).encode()) > 8192:
            raise ValueError('BOOTSTRAP_INTAKE_BUDGET_REQUIRES_SCOPED_MATERIALS')
        _fresh(detection)
        session = start_normal_product(goal={**goal, 'bootstrap_intake': materials}, workspace_root=Path(detection['root']),
                                       synthesis_host=synthesis_host, run_id=run_id)
        runtime = session._formal_runtime
        working = WorkingContext(runtime).execution_snapshot()
        manifest = working['convention_context']['assembly_source_manifest']
        result = {**intake, 'status': 'COMPLETE', 'working_context_ready': True,
                  'project_identity': manifest['project_ref'], 'current_candidate': manifest['candidate_ref'],
                  'current_stage': 'REQUIREMENT_GAP' if detection['bootstrap_type'] == TYPES[2] else 'DISCOVERY',
                  'working_context': working, 'next_action': 'ASK_HUMAN',
                  'unresolved_human_decisions': ['CONFIRM_REQUIREMENT_SCOPE']}
        return result, session
