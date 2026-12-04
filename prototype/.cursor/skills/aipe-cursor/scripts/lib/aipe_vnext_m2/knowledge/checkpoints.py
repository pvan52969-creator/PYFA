"""Versioned advisory recovery index. No runtime construction or execution entry."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.inspection.runtime import inspect_runtime_authority
from aipe_vnext_m2.inspection.active_decisions import derive_active_decisions
from aipe_vnext_m2.production.decision_context import project_decision_context
from aipe_vnext_m2.production.learning_context import learning_inputs
from aipe_vnext_m2.production.convention_context import project_knowledge_context
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from .learnings import project_identity, wire, _json

VERSION = 'AIPE_ADVISORY_CHECKPOINT_V1'
BOUNDARIES = ['FORMAL_Q3_FULL_CRASH_RECOVERY_UNSUPPORTED', 'EXECUTION_CURSOR_UNAVAILABLE',
              'CROSS_TASK_EXECUTION_RESUME_UNSUPPORTED', 'CROSS_SESSION_AUTOMATIC_RESUME_UNSUPPORTED']
REQUIREMENTS = ['FRESH_AUTHORITY_INSPECTION', 'FRESH_DECISION_VIEW', 'REFRESH_LEARNING_VIEW',
                'RESOLVE_CONVENTIONS', 'CURRENT_BINDING_VALIDATION', 'CURRENT_ROUTER_OR_HUMAN_FLOW']
ACTION = {'summary': 'Review fresh authority and blockers through the current Router/Human flow.',
          'advisory': True, 'execution_authorization': False}


class CheckpointRejected(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise CheckpointRejected(code)


@dataclass(frozen=True)
class AdvisoryCheckpoint:
    payload_json: str

    def to_dict(self):
        return json.loads(self.payload_json)


@dataclass(frozen=True)
class AdvisoryCheckpointView:
    payload_json: str

    def to_dict(self):
        return json.loads(self.payload_json)

    def summary(self):
        v = self.to_dict()
        lines = ['Advisory Recovery Index — no execution authorization',
                 'Freshness: ' + v['freshness'],
                 'Stale components: ' + ', '.join(v['stale_components'])]
        if v.get('recorded'):
            lines.append('Checkpoint recorded (historical): ' + wire(v['recorded']).strip())
        if v.get('current'):
            lines.append('Freshly observed advisory context: ' + wire(v['current']).strip())
        lines.extend(['Recovery requirements: ' + ', '.join(REQUIREMENTS),
                      'Unsupported recovery: ' + ', '.join(BOUNDARIES), ACTION['summary']])
        return '\n'.join(lines)


def _refs(inspection):
    return [{'ref': r['ref'], 'sha256': r['sha256'], 'source_type': r['source_type']}
            for r in inspection['sources']]


def _effect_refs(inspection, workspace):
    paths = set()
    def visit(value, key=''):
        if isinstance(value, dict):
            for name, item in value.items(): visit(item, name)
        elif isinstance(value, list):
            for item in value: visit(item, key)
        elif isinstance(value, str) and (key.endswith('_ref') or key in {'refs', 'ref'}):
            path = Path(value)
            if path.is_absolute() and path.resolve().is_relative_to(workspace):
                paths.add(path)
    for key in ('q2_recovery_boundary', 'q2_pipeline_effects', 'q2_candidate_commit_state',
                'q2_completion_evidence_state', 'q3_presentation_state'):
        visit(inspection[key])
    return [{'ref': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None,
             'source_type': 'EFFECT_REFERENCE'} for p in sorted(paths)]


def _semantic_decision(view):
    # The reader's raw inventory hash includes arbitrary files, including this
    # index. Keep its exact identity for audit, but compare only owner inputs.
    value = view.to_dict()
    value.pop('input_manifest_hash', None)
    return canonical_hash(value)


def _capture(workspace, candidate_id, binding):
    inspection = inspect_runtime_authority(workspace_root=workspace, candidate_id=candidate_id,
                                           production_binding=binding)
    i = inspection.to_dict()
    require(i['checks'].get('stable_read') == 'COMPLETE', 'UNSTABLE_AUTHORITY_READ')
    require(i['authority_data_integrity'] == 'COMPLETE', 'AUTHORITY_INSPECTION_NOT_COMPLETE')
    decision_view = derive_active_decisions(inspection)
    decision = project_decision_context(decision_view).to_dict()
    require(decision['status'] == 'COMPLETE', 'DECISION_VIEW_NOT_COMPLETE')
    repository = CandidateRepository(workspace / 'candidate-repository',
                                    PathWritePolicy.create((workspace,), ()), read_only=True)
    reader = SimpleNamespace(workspace=workspace, candidate_id=candidate_id,
                             production_binding=binding, repository=repository)
    store, learning_view, higher, candidate = learning_inputs(reader, decision)
    knowledge = learning_view.to_dict()
    require(knowledge['status'] == 'COMPLETE', 'LEARNING_VIEW_INVALID')
    gates = i['identity'].get('current_gates', [])
    opened = [g for g in gates if g['status'] == 'OPEN']
    require(len(opened) <= 1, 'MULTIPLE_OPEN_GATES')
    gate = {k: opened[0][k] for k in ('gate_id', 'revision')} if opened else None
    learning, convention = project_knowledge_context(store, learning_view, higher, candidate,
                                                    binding.binding_hash, gate)
    learning, convention = learning.to_dict(), convention.to_dict()
    refs = _refs(i)
    effect_refs = _effect_refs(i, workspace)
    decision_semantic = _semantic_decision(decision_view)
    components = {
        'project': store.project, 'candidate': candidate, 'gate': gates,
        'binding': {'binding_id': binding.binding_id, 'binding_hash': binding.binding_hash},
        'decision_view': decision_semantic,
        'decision_context': canonical_hash({k:v for k,v in decision.items() if k != 'source_view_identity'}),
        'learning_context': canonical_hash([r for r in knowledge['learnings'] if r['learning_type'] != 'CONVENTION']),
        'convention_context': canonical_hash([r for r in knowledge['learnings'] if r['learning_type'] == 'CONVENTION']),
        'authority_refs': canonical_hash(refs),
        'effects': canonical_hash({'refs': effect_refs, 'observations': {k:i[k] for k in ('q2_recovery_boundary', 'q2_pipeline_effects',
             'q2_candidate_commit_state', 'q2_completion_evidence_state', 'q3_presentation_state')}}),
    }
    diagnostics = [{'source': 'inspection', 'code': d['code']} for d in i['diagnostics']]
    for source, value in [('decision', decision), ('learning', learning), ('convention', convention)]:
        diagnostics.extend({'source': source, 'code': d['code']} for d in value['diagnostics'])
    blockers = [{'type': d['code'], 'source_ref': 'inspection:' + canonical_hash(i),
                 'affected_scope': d['check'], 'advisory_status': d['status'],
                 'required_action': 'Review through owning Runtime or Human boundary'}
                for d in i['diagnostics']]
    for name in ('q2_recovery_boundary', 'q3_presentation_state'):
        state = i[name].get('effect_state', i[name].get('state'))
        if state in {'OUTCOME_UNKNOWN', 'INVALID', 'UNVERIFIED', 'UNVERIFIED_LEGACY', 'COMPLETED_FAILURE'}:
            blockers.append({'type': state, 'source_ref': 'inspection:' + canonical_hash(i),
                'affected_scope': name, 'advisory_status': 'BLOCKED',
                'required_action': 'Owning Runtime/Human review; no replay'})
    for unresolved in decision['unresolved_decisions']:
        blockers.append({'type': 'DECISION_UNRESOLVED', 'source_ref': 'decision-view:' + decision_semantic,
            'affected_scope': unresolved.get('decision_id', 'decision'), 'advisory_status': 'UNRESOLVED',
            'required_action': 'Resolve with Active Decision Reader and Human'})
    candidate_refs = [r for r in refs if r['source_type'] == 'CANDIDATE' and
                      '/versions/' + f"{candidate['candidate_version']:08d}" + '/' in r['ref']]
    # Latest committed Candidate is a bounded, persisted milestone. Do not infer
    # later process-local completion from a cached summary or a timestamp.
    milestone = {'summary': 'Current Candidate committed', 'authority_refs': candidate_refs,
                 'candidate_ref': candidate, 'advisory': True} if candidate_refs else None
    require(milestone is not None, 'PERSISTED_CANDIDATE_MILESTONE_REQUIRED')
    summary = {'stage': i['identity']['maturity'], 'current_candidate': candidate,
        'current_gate': gate, 'gate_refs': gates,
        'active_decision_refs': [r['decision_id'] for r in decision['applicable_active_decisions']],
        'learning_refs': [r['learning_id'] for r in learning['learnings']],
        'convention_refs': [r['convention_id'] for r in convention['conventions']],
        'unresolved_blockers': blockers, 'last_known_safe_milestone': milestone, 'advisory': True}
    index = {'source_inspection_identity': canonical_hash(i),
             'source_decision_view_identity': canonical_hash(decision_view.to_dict()),
             'source_decision_context_identity': canonical_hash(decision),
             'freshness_inputs': components, 'recorded': summary,
             'authority_refs': refs, 'effect_refs': effect_refs,
             'evidence_refs': [r for r in refs if r['source_type'] in {'EVIDENCE', 'IMMUTABLE_RESULT'}],
             'diagnostics': diagnostics}
    sections = {'decision_context': decision, 'learning_context': learning, 'convention_context': convention}
    return index, sections


class AdvisoryCheckpointStore:
    """Only writer of project-local advisory artifacts; reads never create files."""
    def __init__(self, workspace, candidate_id):
        self.workspace = Path(workspace).resolve()
        self.project = project_identity(self.workspace, candidate_id)
        self.root = self.workspace / 'advisory-checkpoints'
        self.history = self.root / 'generations'

    def _safe_layout(self):
        for path in (self.root, self.history, self.root / '.writer.lock'):
            require(not path.is_symlink(), 'CHECKPOINT_SYMLINK_UNSUPPORTED')
            require(path.resolve().is_relative_to(self.workspace), 'CHECKPOINT_OUTSIDE_PROJECT')

    @contextmanager
    def _writer(self):
        self._safe_layout()
        self.history.mkdir(parents=True, exist_ok=True)
        with (self.root / '.writer.lock').open('a+b') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _read_all(self):
        self._safe_layout()
        result = []
        for number, path in enumerate(sorted(self.history.glob('*.json')), 1):
            require(not path.is_symlink(), 'CHECKPOINT_SYMLINK_UNSUPPORTED')
            value = _json(path.read_bytes())
            required = {'schema_version', 'checkpoint_id', 'project_ref', 'generation', 'previous_checkpoint_ref',
                'recorded_at', 'advisory', 'execution_authorization', 'next_recommended_action',
                'recovery_requirements', 'unsupported_recovery_boundaries', 'source_inspection_identity',
                'source_decision_view_identity', 'source_decision_context_identity', 'freshness_inputs',
                'recorded', 'authority_refs', 'effect_refs', 'evidence_refs', 'diagnostics'}
            require(isinstance(value, dict) and set(value) == required, 'INVALID_CHECKPOINT_FIELDS')
            require(value['schema_version'] == VERSION and value['project_ref'] == self.project,
                    'INVALID_CHECKPOINT_PROJECT_OR_VERSION')
            require(value['advisory'] is True and value['execution_authorization'] is False and
                    value['next_recommended_action'] == ACTION and
                    value['recovery_requirements'] == REQUIREMENTS and
                    value['unsupported_recovery_boundaries'] == BOUNDARIES, 'INVALID_ADVISORY_BOUNDARY')
            require(value['checkpoint_id'] == canonical_hash({k:v for k,v in value.items() if k != 'checkpoint_id'}),
                    'CHECKPOINT_HASH_MISMATCH')
            require(value['generation'] == number and path.name == f'{number:08d}.json' and
                    value['previous_checkpoint_ref'] == (result[-1]['checkpoint_id'] if result else None),
                    'CHECKPOINT_LINEAGE_INVALID')
            _validate_index(value)
            result.append(value)
        return result

    def latest(self):
        rows = self._read_all()
        return AdvisoryCheckpoint(wire(rows[-1])) if rows else None

    def create_advisory_checkpoint(self, *, production_binding):
        with self._writer():
            rows = self._read_all()
            index, _ = _capture(self.workspace, self.project['candidate_id'], production_binding)
            again, _ = _capture(self.workspace, self.project['candidate_id'], production_binding)
            require(index['freshness_inputs'] == again['freshness_inputs'], 'INPUT_CHANGED_DURING_CAPTURE')
            value = {**index, 'schema_version': VERSION, 'project_ref': self.project,
                'generation': len(rows) + 1, 'previous_checkpoint_ref': rows[-1]['checkpoint_id'] if rows else None,
                'recorded_at': datetime.now(timezone.utc).isoformat(), 'advisory': True,
                'execution_authorization': False, 'next_recommended_action': ACTION,
                'recovery_requirements': REQUIREMENTS, 'unsupported_recovery_boundaries': BOUNDARIES}
            value['checkpoint_id'] = canonical_hash(value)
            _validate_index(value)
            target = self.history / f"{value['generation']:08d}.json"
            fd, tmp = tempfile.mkstemp(prefix='.pending-', dir=self.history)
            try:
                with os.fdopen(fd, 'w') as stream:
                    stream.write(wire(value)); stream.flush(); os.fsync(stream.fileno())
                os.link(tmp, target)  # Atomic publication without overwrite.
                directory = os.open(self.history, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                os.unlink(tmp)
            return AdvisoryCheckpoint(wire(value))

    def refresh_advisory_checkpoint(self, *, production_binding):
        return self.create_advisory_checkpoint(production_binding=production_binding)

    def bootstrap(self, *, production_binding, checkpoint_id=None):
        """Fresh advisory sections, never restored control, Host or Working state."""
        recorded = None
        try:
            rows = self._read_all()
            require(bool(rows), 'CHECKPOINT_MISSING')
            selected = [r for r in rows if r['checkpoint_id'] == checkpoint_id] if checkpoint_id else rows[-1:]
            require(len(selected) == 1, 'CHECKPOINT_NOT_FOUND')
            old = selected[0]; recorded = old['recorded']
            index, sections = _capture(self.workspace, self.project['candidate_id'], production_binding)
            again, _ = _capture(self.workspace, self.project['candidate_id'], production_binding)
            require(index['freshness_inputs'] == again['freshness_inputs'], 'INPUT_CHANGED_DURING_VALIDATION')
            changed = sorted(k for k,v in index['freshness_inputs'].items() if old['freshness_inputs'].get(k) != v)
            status = ('FRESH' if not changed else 'PARTIALLY_STALE' if
                      set(changed) <= {'learning_context', 'convention_context'} else 'STALE')
            return AdvisoryCheckpointView(wire({'checkpoint_id': old['checkpoint_id'], 'freshness': status,
                'stale_components': changed, 'recorded': recorded, 'current': index['recorded'],
                'diagnostics': index['diagnostics'], 'advisory': True, 'execution_authorization': False,
                'working_context_sections': sections}))
        except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
            return AdvisoryCheckpointView(wire({'freshness': 'INVALID', 'stale_components': [],
                'recorded': recorded, 'current': None, 'working_context_sections': {},
                'diagnostics': [{'code': str(exc)}], 'recovery_blocked': True, 'advisory': True, 'execution_authorization': False}))

    def validate(self, *, production_binding, checkpoint_id=None):
        return self.bootstrap(production_binding=production_binding, checkpoint_id=checkpoint_id)

    def capture_continuity_refs(self, *, retry_lineage_refs=(), completed_evidence_refs=()):
        """Single additive namespace: references only, never usage or capability."""
        from aipe_vnext_m2.production.validation_evidence import read_ref
        with self._writer():
            checkpoint=self.latest()
            require(checkpoint is not None,'CHECKPOINT_MISSING')
            for ref in (*retry_lineage_refs,*completed_evidence_refs):read_ref(ref)
            value={'schema_version':'AIPE_CONTINUITY_REFS_V1','project_ref':self.project,
                'checkpoint_id':checkpoint.to_dict()['checkpoint_id'],
                'retry_lineage_refs':list(retry_lineage_refs),'completed_evidence_refs':list(completed_evidence_refs),
                'execution_authorization':False}
            identity=canonical_hash(value)
            namespace=self.root/'continuity'
            require(not namespace.is_symlink(),'CHECKPOINT_SYMLINK_UNSUPPORTED')
            namespace.mkdir(exist_ok=True)
            from aipe_vnext_m2.production.validation_recovery import _publish_attempt
            target=namespace/(identity+'.json')
            if target.exists():
                require(_json(target.read_bytes())==value,'CONTINUITY_REFS_IDENTITY_INVALID')
            else:_publish_attempt(target,value)
            return {'ref':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}

    def read_continuity_refs(self):
        from aipe_vnext_m2.production.validation_evidence import read_ref
        self._safe_layout();namespace=self.root/'continuity'
        require(not namespace.is_symlink(),'CHECKPOINT_SYMLINK_UNSUPPORTED')
        rows=[]
        paths=sorted(namespace.glob('*.json'))
        require(len(paths)<=4096,'CONTINUITY_REFS_BOUNDED_INPUT_REQUIRED')
        for path in paths:
            require(not path.is_symlink(),'CHECKPOINT_SYMLINK_UNSUPPORTED')
            value=_json(path.read_bytes())
            require(set(value)=={'schema_version','project_ref','checkpoint_id','retry_lineage_refs',
                'completed_evidence_refs','execution_authorization'} and
                value['schema_version']=='AIPE_CONTINUITY_REFS_V1' and value['project_ref']==self.project and
                value['execution_authorization'] is False and path.stem==canonical_hash(value),
                'CONTINUITY_REFS_CONTRACT_INVALID')
            for ref in (*value['retry_lineage_refs'],*value['completed_evidence_refs']):read_ref(ref)
            rows.append(value)
        return {'status':'REFERENCES_ONLY' if rows else 'UNKNOWN','records':rows,
            'consumed_usage':'UNKNOWN','execution_authorization':False}


def _validate_index(value):
    """Strict schema forbids arbitrary payload/capability containers at every depth."""
    from aipe_vnext_m1.contracts.validator import ContractValidator
    schema_dir = Path(__file__).resolve().parents[4] / 'contracts/schemas'
    result = ContractValidator(schema_dir).validate(VERSION, value)
    require(result.valid, 'INVALID_CHECKPOINT_SCHEMA:' + ';'.join(result.findings))
    require(value['freshness_inputs']['project'] == value['project_ref'], 'CHECKPOINT_PROJECT_MISMATCH')
    require(value['freshness_inputs']['candidate'] == value['recorded']['current_candidate'],
            'CHECKPOINT_CANDIDATE_MISMATCH')
    require(value['freshness_inputs']['authority_refs'] == canonical_hash(value['authority_refs']),
            'CHECKPOINT_SOURCE_DIGEST_MISMATCH')
