"""Single append-only owner for advisory project knowledge on a local filesystem."""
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
import unicodedata

from aipe_vnext_m2.gates.contracts import canonical_hash

TYPES = {'FACT', 'CONVENTION', 'PITFALL', 'OPERATIONAL', 'PREFERENCE'}
SOURCES = {'HUMAN_EXPLICIT', 'RUNTIME_OBSERVED', 'IMPLEMENTATION_EVIDENCE', 'VALIDATION_EVIDENCE'}
CONFIDENCE = {'LOW': 0, 'MEDIUM': 1, 'HIGH': 2}
VERSION = 'AIPE_PROJECT_LEARNING_V1'
PRECEDENCE = ('REQUIREMENT_OR_HUMAN_APPROVED_SPEC', 'DURABLE_DECISION',
              'FORMAL_RUNTIME_AUTHORITY', 'PROJECT_CONVENTION', 'PROJECT_LEARNING', 'CHAT_CONTEXT')


class LearningRejected(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise LearningRejected(code)


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n'


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _keys(value, required, optional=()):
    require(isinstance(value, dict) and set(required) <= value.keys()
            and value.keys() <= set(required) | set(optional), 'INVALID_FIELDS')


def _digest(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'DUPLICATE_JSON_KEY')
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=pairs,
                      parse_constant=lambda _: require(False, 'NON_FINITE_JSON'))


def project_identity(workspace, candidate_id):
    require(_text(candidate_id), 'INVALID_PROJECT')
    # Existing workspace/candidate identity; product session is provenance, not
    # a new project each time a Task or runtime process changes.
    return {'workspace_identity': canonical_hash(str(Path(workspace).resolve())),
            'candidate_id': candidate_id}


@dataclass(frozen=True)
class ProjectLearningView:
    payload_json: str

    def to_dict(self):
        return json.loads(self.payload_json)

    def select(self, *, learning_type=None, scope=None, freshness=None, confidence=None):
        return tuple(r for r in self.to_dict()['learnings']
                     if (learning_type is None or r['learning_type'] == learning_type)
                     and (scope is None or r['scope'] == scope)
                     and (freshness is None or r['freshness'] == freshness)
                     and (confidence is None or r['confidence'] == confidence))


class ProjectLearningStore:
    """Owns only learning events. Constructor and read_view never write files.

    Source receipts are supplied by trusted local Human/evidence producers. Hashes
    verify their exact bytes and binding, not the truth of arbitrary prose.
    """
    def __init__(self, workspace, candidate_id):
        self.workspace = Path(workspace).resolve()
        self.project = project_identity(self.workspace, candidate_id)
        self.root = self.workspace / 'project-learnings'
        self.events = self.root / 'events'

    def _project(self):
        path = self.workspace / 'human-decisions/session.json'
        session = _json(path.read_bytes())
        require(session.get('candidate_id') == self.project['candidate_id'] and
                session.get('workspace') == str(self.workspace), 'PROJECT_OWNER_MISMATCH')
        return session

    def _path(self, ref):
        require(_text(ref) and not Path(ref).is_absolute() and '..' not in Path(ref).parts,
                'INVALID_SOURCE_PATH')
        path = self.workspace / ref
        require(path.resolve().is_relative_to(self.workspace) and
                not path.resolve().is_relative_to(self.root.resolve()), 'SOURCE_OUTSIDE_PROJECT')
        return path

    def reference(self, ref, *, contract_version=None):
        """Pin a project-local source. Does not create or import any evidence."""
        self._project()
        path = self._path(ref)
        value = {'project_ref': self.project, 'ref': ref,
                 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        if contract_version is not None:
            value['contract_version'] = contract_version
        self._ref(value)
        return value

    def _ref(self, ref):
        _keys(ref, ('project_ref', 'ref', 'sha256'), ('contract_version',))
        require(ref['project_ref'] == self.project, 'CROSS_PROJECT_SOURCE')
        require(_digest(ref['sha256']), 'INVALID_SOURCE_IDENTITY')
        self._path(ref['ref'])
        if 'contract_version' in ref:
            require(_text(ref['contract_version']), 'INVALID_SOURCE_CONTRACT')

    def _ref_status(self, ref):
        self._ref(ref)
        try:
            data = self._path(ref['ref']).read_bytes()
        except FileNotFoundError:
            return 'SOURCE_REF_MISSING'
        try:
            embedded = _json(data)
        except (ValueError, UnicodeError):
            embedded = None
        if isinstance(embedded, dict) and 'project_ref' in embedded:
            project = embedded['project_ref']
            if not isinstance(project, dict) or any(project.get(k) != v for k, v in self.project.items()):
                return 'CROSS_PROJECT_SOURCE'
        if 'contract_version' in ref:
            try:
                if _json(data).get('schema_version') != ref['contract_version']:
                    return 'SOURCE_CONTRACT_VERSION_MISMATCH'
            except (ValueError, AttributeError):
                return 'SOURCE_CONTRACT_VERSION_MISMATCH'
        return None if hashlib.sha256(data).hexdigest() == ref['sha256'] else 'ARTIFACT_IDENTITY_CHANGED'

    def _scope(self, scope):
        _keys(scope, ('scope_type', 'project_ref'), ('artifact_ref', 'artifact_type', 'gate_id', 'revision'))
        require(scope['project_ref'] == self.project, 'CROSS_PROJECT_SCOPE')
        kind = scope['scope_type']
        if kind == 'PROJECT':
            require(set(scope) == {'scope_type', 'project_ref'}, 'INVALID_SCOPE')
        elif kind == 'ARTIFACT':
            require(set(scope) in ({'scope_type', 'project_ref', 'artifact_ref'},
                                  {'scope_type', 'project_ref', 'artifact_ref', 'artifact_type'}), 'INVALID_SCOPE')
            if 'artifact_type' in scope:
                require(_text(scope['artifact_type']), 'INVALID_ARTIFACT_TYPE')
            self._ref(scope['artifact_ref'])
        elif kind == 'GATE':
            require(set(scope) in ({'scope_type', 'project_ref', 'gate_id'},
                                  {'scope_type', 'project_ref', 'gate_id', 'revision'}), 'INVALID_SCOPE')
            require(scope['gate_id'] in {'HG-Q1', 'HG-Q2', 'HG-Q3', 'HG-Q4', 'HG-D1', 'HG-D2'}
                    and ('revision' not in scope or
                         (type(scope['revision']) is int and scope['revision'] > 0)), 'INVALID_SCOPE')
        else:
            raise LearningRejected('INVALID_SCOPE')

    def _subject(self, value):
        _keys(value, ('learning_type', 'content', 'scope', 'source', 'evidence_refs',
                      'confidence', 'provenance'), ('dependencies', 'notes', 'claim', 'convention'))
        require(value['learning_type'] in TYPES, 'INVALID_LEARNING_TYPE')
        if 'convention' in value:
            require(value['learning_type'] == 'CONVENTION', 'CONVENTION_METADATA_ONLY')
            _keys(value['convention'], ('applies_to',))
            tags = value['convention']['applies_to']
            require(isinstance(tags, list) and bool(tags) and all(isinstance(t, str) for t in tags)
                    and len(set(tags)) == len(tags) and set(tags) <=
                    {'ALL', 'REQUIREMENT', 'IMPLEMENTATION', 'VALIDATION'}
                    and ('ALL' not in tags or tags == ['ALL']), 'INVALID_CONVENTION_CONSUMERS')
        content = value['content']
        require(isinstance(content, dict) and content and all(_text(k) and _text(v) for k, v in content.items()),
                'INVALID_CONTENT')
        if value['learning_type'] == 'PITFALL':
            require({'what_happened', 'trigger', 'consequence', 'mitigation'} <= content.keys(), 'PITFALL_INCOMPLETE')
        self._scope(value['scope'])
        source = value['source']
        _keys(source, ('kind', 'identity', 'refs'))
        require(source['kind'] in SOURCES and _text(source['identity']), 'INVALID_SOURCE')
        require(value['confidence'] in CONFIDENCE, 'INVALID_CONFIDENCE')
        provenance = value['provenance']
        _keys(provenance, ('producer', 'method'), ('task_ref',))
        require(all(_text(v) for v in provenance.values()), 'INVALID_PROVENANCE')
        for refs in (source['refs'], value['evidence_refs']):
            require(isinstance(refs, list), 'INVALID_REFS')
            for ref in refs:
                self._ref(ref)
        require(bool(source['refs']), 'SOURCE_REQUIRED')
        deps = value.get('dependencies', {})
        _keys(deps, (), ('binding_hash', 'candidate_ref'))
        if 'binding_hash' in deps:
            require(_text(deps['binding_hash']), 'INVALID_BINDING_DEPENDENCY')
        if 'candidate_ref' in deps:
            _keys(deps['candidate_ref'], ('candidate_id', 'candidate_version', 'candidate_hash'))
            require(deps['candidate_ref']['candidate_id'] == self.project['candidate_id'] and
                    type(deps['candidate_ref']['candidate_version']) is int and
                    deps['candidate_ref']['candidate_version'] > 0 and
                    _digest(deps['candidate_ref']['candidate_hash']), 'INVALID_CANDIDATE_DEPENDENCY')
        if 'claim' in value:
            _keys(value['claim'], ('key', 'value'))
            require(all(_text(v) for v in value['claim'].values()), 'INVALID_CLAIM')
        if 'notes' in value:
            require(isinstance(value['notes'], str), 'INVALID_NOTES')
        return value

    def learning_id(self, subject):
        subject = self._subject(_json(wire(subject)))
        normalized = {k: unicodedata.normalize('NFC', v).strip().replace('\r\n', '\n')
                      for k, v in subject['content'].items()}
        return 'LEARNING::' + canonical_hash({'project_ref': self.project,
            'learning_type': subject['learning_type'], 'scope': subject['scope'],
            'content': normalized, 'source_identity': subject['source']['identity']})

    def _references(self, subject):
        refs = subject['source']['refs'] + subject['evidence_refs']
        if subject['scope']['scope_type'] == 'ARTIFACT':
            refs = refs + [subject['scope']['artifact_ref']]
        return refs

    def _fresh_write(self, subject):
        session = self._project()
        for ref in self._references(subject):
            problem = self._ref_status(ref)
            require(problem is None, problem)
        binding = subject.get('dependencies', {}).get('binding_hash')
        require(binding is None or binding == session['production_binding_hash'], 'BINDING_CHANGED')

    def _promotion(self, subject, promotion, *, fresh=True):
        _keys(promotion, ('policy', 'refs'))
        refs = promotion['refs']
        require(isinstance(refs, list) and refs, 'PROMOTION_EVIDENCE_REQUIRED')
        receipts = []
        for ref in refs:
            self._ref(ref)
            if not fresh:
                continue
            problem = self._ref_status(ref)
            require(problem is None, problem)
            receipt = _json(self._path(ref['ref']).read_bytes())
            require(receipt.get('schema_version') == 'AIPE_LEARNING_SUPPORT_V1' and
                    receipt.get('project_ref') == self.project and
                    receipt.get('subject_hash') == canonical_hash(subject) and
                    _text(receipt.get('event_id')), 'PROMOTION_SUBJECT_MISMATCH')
            receipts.append(receipt)
        policy = promotion['policy']
        require(policy in {'HUMAN_EXPLICIT_V1', 'REPEATED_DETERMINISTIC_EVIDENCE_V1'}, 'UNKNOWN_PROMOTION_POLICY')
        if not fresh:
            return
        if policy == 'HUMAN_EXPLICIT_V1':
            require(len(receipts) == 1 and receipts[0].get('actor') == 'HUMAN' and
                    receipts[0].get('action') == 'CONFIRM_PROJECT_LEARNING' and
                    receipts[0].get('persistence') == 'PROJECT' and
                    _text(receipts[0].get('human_source_ref')), 'EXPLICIT_PROJECT_CONFIRMATION_REQUIRED')
            # The confirmation must cite a pinned, independently inspectable Human
            # source artifact; one-off task directions are not project preferences.
            require(receipts[0]['human_source_ref'] in {r['ref'] for r in subject['source']['refs']},
                    'HUMAN_SOURCE_NOT_PINNED')
            human = _json(self._path(receipts[0]['human_source_ref']).read_bytes())
            require(human.get('actor') == 'HUMAN' and _text(human.get('raw_human_input'))
                    and human.get('persistence') == 'PROJECT', 'HUMAN_PROJECT_SOURCE_REQUIRED')
        else:
            require(subject['source']['kind'] in {'IMPLEMENTATION_EVIDENCE', 'VALIDATION_EVIDENCE'}
                    and subject['learning_type'] != 'PREFERENCE', 'AUTOMATIC_PROMOTION_NOT_ALLOWED')
            require(len({r['event_id'] for r in receipts}) >= 2 and
                    len({r['sha256'] for r in refs}) >= 2 and
                    len({r['ref'] for r in refs}) >= 2 and
                    all(r.get('actor') == 'DETERMINISTIC_VALIDATOR' and r.get('outcome') == 'PASS'
                        and _text(r.get('validator')) for r in receipts), 'REPEATED_EVIDENCE_REQUIRED')

    @contextmanager
    def _lock(self):
        self._project()
        self.events.mkdir(parents=True, exist_ok=True)
        with (self.root / '.writer.lock').open('a+b') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield

    def _append(self, event):
        event = {**event, 'schema_version': VERSION, 'project_ref': self.project,
                 'recorded_at': datetime.now(timezone.utc).isoformat()}
        event['event_hash'] = canonical_hash(event)
        path = self.events / (event['event_hash'] + '.json')
        fd, name = tempfile.mkstemp(prefix='.pending-', dir=self.events)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                stream.write(wire(event)); stream.flush(); os.fsync(stream.fileno())
            os.replace(name, path)
            directory = os.open(self.events, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        return event

    def _history(self):
        records, promotions, stale, successors = {}, {}, {}, {}
        for path in sorted(self.events.glob('*.json')):
            event = _json(path.read_bytes())
            require(event.get('schema_version') == VERSION and event.get('project_ref') == self.project,
                    'INVALID_EVENT_PROJECT_OR_VERSION')
            digest = canonical_hash({k: v for k, v in event.items() if k != 'event_hash'})
            require(digest == event.get('event_hash') and path.name == digest + '.json' and
                    path.read_text() == wire(event), 'NON_CANONICAL_OR_CORRUPT_EVENT')
            ident, operation = event['learning_id'], event['operation']
            fields = {'RECORD': ('subject', 'promotion', 'supersedes'),
                      'PROMOTE': ('promotion',), 'MARK_STALE': ('reason',)}
            require(operation in fields, 'INVALID_OPERATION')
            _keys(event, ('schema_version', 'project_ref', 'event_hash', 'recorded_at',
                          'learning_id', 'operation') + fields[operation])
            require(_text(event.get('recorded_at')), 'INVALID_TIMESTAMP')
            if operation == 'RECORD':
                subject = self._subject(event['subject'])
                require(ident == self.learning_id(subject) and ident not in records, 'DUPLICATE_OR_INVALID_IDENTITY')
                records[ident] = event
            elif operation == 'PROMOTE':
                require(ident not in promotions, 'DUPLICATE_PROMOTION')
                promotions[ident] = event
            elif operation == 'MARK_STALE':
                require(ident not in stale and _text(event.get('reason')), 'INVALID_STALE_EVENT')
                stale[ident] = event
            else:
                raise LearningRejected('INVALID_OPERATION')
        for ident, event in records.items():
            predecessor = event.get('supersedes')
            if predecessor:
                require(predecessor in records and predecessor != ident, 'INVALID_SUPERSEDE_TARGET')
                old = records[predecessor]
                require(predecessor not in successors, 'COMPETING_SUCCESSOR')
                require(old['subject']['scope'] == event['subject']['scope'] and
                        old['subject']['learning_type'] == event['subject']['learning_type'], 'INCOMPATIBLE_SUPERSEDE_SCOPE')
                successors[predecessor] = ident
            if event.get('promotion') is not None:
                self._promotion(event['subject'], event['promotion'], fresh=False)
            require(not predecessor or event.get('promotion') is not None, 'CANDIDATE_CANNOT_SUPERSEDE')
        for start in successors:
            seen, node = set(), start
            while node in successors:
                require(node not in seen, 'SUPERSESSION_CYCLE')
                seen.add(node); node = successors[node]
        for ident, event in promotions.items():
            require(ident in records and records[ident].get('promotion') is None, 'INVALID_PROMOTION_TARGET')
            self._promotion(records[ident]['subject'], event['promotion'], fresh=False)
        require(stale.keys() <= records.keys(), 'INVALID_STALE_TARGET')
        return records, promotions, stale, successors

    def record_learning(self, subject, *, promotion=None):
        return self._record(subject, promotion=promotion, supersedes=None)

    def supersede_learning(self, learning_id, subject, *, promotion):
        return self._record(subject, promotion=promotion, supersedes=learning_id)

    def _record(self, subject, *, promotion, supersedes):
        subject = self._subject(_json(wire(subject)))
        ident = self.learning_id(subject)
        with self._lock():
            records, _, _, successors = self._history()
            if ident in records:
                old = records[ident]
                require(old['subject'] == subject and old.get('supersedes') == supersedes and
                        old.get('promotion') == promotion, 'LOGICAL_IDENTITY_CONFLICT')
                return ident
            self._fresh_write(subject)
            if promotion is not None:
                self._promotion(subject, promotion)
            if supersedes is not None:
                require(supersedes in records and supersedes != ident, 'INVALID_SUPERSEDE_TARGET')
                require(supersedes not in successors, 'COMPETING_SUCCESSOR')
                old = records[supersedes]['subject']
                require(old['scope'] == subject['scope'] and old['learning_type'] == subject['learning_type'],
                        'INCOMPATIBLE_SUPERSEDE_SCOPE')
                require(promotion is not None, 'CANDIDATE_CANNOT_SUPERSEDE')
            self._append({'operation': 'RECORD', 'learning_id': ident, 'subject': subject,
                          'promotion': promotion, 'supersedes': supersedes})
        return ident

    def promote_learning(self, learning_id, *, promotion):
        with self._lock():
            records, promotions, stale, successors = self._history()
            require(learning_id in records, 'UNKNOWN_LEARNING')
            require(learning_id not in stale and learning_id not in successors, 'INACTIVE_PROMOTION_TARGET')
            record = records[learning_id]
            self._fresh_write(record['subject'])
            self._promotion(record['subject'], promotion)
            existing = promotions.get(learning_id, record).get('promotion')
            if existing is not None:
                require(existing == promotion, 'PROMOTION_CONFLICT')
                return
            self._append({'operation': 'PROMOTE', 'learning_id': learning_id, 'promotion': promotion})

    def mark_stale(self, learning_id, *, reason):
        require(_text(reason), 'STALE_REASON_REQUIRED')
        with self._lock():
            records, _, stale, _ = self._history()
            require(learning_id in records, 'UNKNOWN_LEARNING')
            if learning_id not in stale:
                self._append({'operation': 'MARK_STALE', 'learning_id': learning_id, 'reason': reason})

    def read_view(self, *, binding_hash=None, candidate_ref=None):
        """Pure read; each event is one atomic publication, including supersession."""
        diagnostics, rows = [], []
        try:
            self._project()
            records, promotions, stale, successors = self._history()
            for ident, event in sorted(records.items()):
                subject = event['subject']
                reasons = []
                promotion = promotions.get(ident, event).get('promotion')
                refs = self._references(subject) + (promotion['refs'] if promotion else [])
                for ref in refs:
                    problem = self._ref_status(ref)
                    if problem:
                        reasons.append(problem + ':' + ref['ref'])
                if promotion and not reasons:
                    self._promotion(subject, promotion)
                deps, unknown = subject.get('dependencies', {}), False
                for key, current in (('binding_hash', binding_hash), ('candidate_ref', candidate_ref)):
                    if key in deps:
                        if current is None:
                            unknown = True
                        elif current != deps[key]:
                            reasons.append('BINDING_CHANGED' if key == 'binding_hash' else 'CANDIDATE_IDENTITY_CHANGED')
                if ident in stale:
                    reasons.append('EXPLICIT_STALE:' + stale[ident]['reason'])
                if ident in successors:
                    reasons.append('EXPLICIT_SUPERSEDE')
                freshness = 'STALE' if reasons else 'UNKNOWN' if unknown else 'FRESH'
                status = 'SUPERSEDED' if ident in successors else 'ACTIVE' if promotion else 'CANDIDATE'
                rows.append({**subject, 'learning_id': ident, 'status': status,
                             'freshness': freshness, 'supersedes': event.get('supersedes'),
                             'superseded_by': successors.get(ident), 'created_at': event['recorded_at'],
                             'promotion': promotion, 'diagnostics': reasons})
                diagnostics.extend({'learning_id': ident, 'code': r} for r in reasons)
            status = 'COMPLETE'
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            rows, status = [], 'INVALID'
            diagnostics.append({'code': 'LEARNING_STORE_INVALID', 'detail': str(exc)})
        result = {'schema_version': 'AIPE_PROJECT_LEARNING_VIEW_V1', 'project_ref': self.project,
                  'status': status, 'learnings': rows, 'diagnostics': diagnostics}
        for name, predicate in (
                ('active_learnings', lambda r: r['status'] == 'ACTIVE'),
                ('candidate_learnings', lambda r: r['status'] == 'CANDIDATE'),
                ('stale_learnings', lambda r: r['freshness'] == 'STALE'),
                ('superseded_learnings', lambda r: r['status'] == 'SUPERSEDED')):
            result[name] = [r['learning_id'] for r in rows if predicate(r)]
        return ProjectLearningView(wire(result))
