"""Typed current linkage over existing E2 artifacts; no new store or authority."""
import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.role_authority import RoleExecution, read_issued_interaction_envelope, _subject_files
from aipe_vnext_m2.production.validation_evidence import read_ref, read_record, subject
from .grammar import CanonicalRequest, definition

BUDGET_BYTES = 8192
SCHEMA = 'AIPE_INTERACTION_ARTIFACT_V2'
KINDS = (('REQUIREMENT', 'REQUIREMENT_PROVENANCE'), ('IMPLEMENTATION', 'IMPLEMENTATION_EVIDENCE'),
         ('VALIDATION', 'VALIDATION_RESULT'), ('AUDIT', 'AUDIT_JUDGEMENT'), ('CORRECTIVE', 'CORRECTIVE_EVIDENCE'))
TYPES = {'EXECUTION_PROMPT': 'PromptRef', 'GOVERNANCE_RECORD': 'GovernanceRef', 'EVIDENCE_LINK': 'EvidenceLinkRef'}


def _require(ok, code):
    if not ok:
        raise ValueError('E3_RECORD_' + code)


def artifact(kind, value):
    row = {'schema_version': SCHEMA, 'kind': kind, **value, 'execution_authorization': False}
    return {**row, 'id': canonical_hash(row)}


def relevant_generation(working):
    """Derived identity of relevant facts, not the whole workspace file inventory.

    E1's complete inspection manifest also sees this adapter's own new artifacts.
    Keep that full source identity on each emitted artifact, but do not treat
    append-only recording as a changed Decision/WorkingContext. E1 still validates
    the full assembly before this projection; E2 still admits actual execution.
    """
    section = working['convention_context']
    manifest = section['assembly_source_manifest']
    _require(canonical_hash(manifest) == section['assembly_generation_digest'], 'WORKING_GENERATION_INVALID')
    decision = working['decision_context']
    _require(canonical_hash(decision) == manifest['decision_context_hash'], 'DECISION_CONTEXT_MISMATCH')
    facts = {k: manifest[k] for k in ('project_ref', 'candidate_ref', 'binding_hash', 'gate',
        'gate_record_hash', 'learning_view_hash', 'working_snapshot_hash', 'runtime_lifecycle_hash', 'verifiable')}
    facts['decision_context'] = {k: v for k, v in decision.items() if k != 'source_view_identity'}
    facts['decision_subject'] = decision['source_view_identity']['identity']
    facts['decision_applicability'] = decision['source_view_identity']['applicability_context']
    return canonical_hash(facts)


def _working_ref(request, working, producer_role):
    section = working['convention_context']
    manifest = section['assembly_source_manifest']
    digest = section['assembly_generation_digest']
    value = request.to_dict()
    _require(manifest['candidate_ref'] == value['candidate'], 'CANDIDATE_MISMATCH')
    _require(manifest['project_ref'] == value['subject'], 'SUBJECT_MISMATCH')
    _require(canonical_hash(manifest) == digest, 'WORKING_GENERATION_INVALID')
    _require(canonical_hash(working['decision_context']) == manifest['decision_context_hash'], 'DECISION_CONTEXT_MISMATCH')
    relevant = relevant_generation(working)
    return {'artifact_type': 'WorkingContextRef', 'subject': value['subject'], 'candidate': value['candidate'],
            'operation': request.operation, 'producer_role': producer_role,
            'owner': 'WorkingContext.execution_snapshot', 'source_identity': relevant, 'generation': relevant,
            'version': 'E3_RELEVANT_E1_ASSEMBLY_V1'}


def record_binding(request, working, role, *, step_id=None):
    _require(type(role) is RoleExecution, 'ISSUED_OWNER_REQUIRED')
    d = role.descriptor()
    value = request.to_dict()
    _require(d['candidate_ref'] == value['candidate'], 'CANDIDATE_MISMATCH')
    _require(d['authority_scope']['project_ref'] == value['subject'], 'SUBJECT_MISMATCH')
    roles = definition(request.operation).roles
    _require(not roles or d['role_id'] in roles, 'ROLE_MISMATCH')
    _require(step_id is None or isinstance(step_id, str) and bool(step_id), 'STEP_ID_REQUIRED')
    return {'subject': value['subject'], 'candidate': value['candidate'], 'operation': request.operation,
            'semantic_operation_identity': request.semantic_identity, 'producer_role': d['role_id'],
            'owner': {'name': 'RoleExecution', 'scope': d['authority_scope'], 'binding_hash': d['binding_hash']},
            'validated_subject': subject(role),
            'working_context_ref': _working_ref(request, working, d['role_id']),
            'step_id': step_id or 'SINGLE:' + request.semantic_identity}


def _same(expected, observed):
    for field in ('subject', 'candidate', 'operation', 'producer_role', 'owner', 'working_context_ref',
                  'semantic_operation_identity', 'step_id', 'validated_subject'):
        _require(expected.get(field) == observed.get(field), field.upper() + '_MISMATCH')


def _validate_value(value):
    _require(value.get('schema_version') == SCHEMA and value.get('execution_authorization') is False,
             'CURRENT_TYPED_ARTIFACT_REQUIRED')
    _require(value.get('kind') in TYPES, 'ARTIFACT_TYPE_INVALID')
    _require(canonical_hash({k: v for k, v in value.items() if k != 'id'}) == value.get('id'), 'IDENTITY_INVALID')
    b = value['binding']
    request = CanonicalRequest.create(b['operation'], b['subject'], b['candidate'])
    _require(request.semantic_identity == b['semantic_operation_identity'], 'OPERATION_IDENTITY_INVALID')
    _validate_artifact_subject(b)
    w = b['working_context_ref']
    _require(w['artifact_type'] == 'WorkingContextRef' and w['source_identity'] == w['generation'], 'WORKING_REF_INVALID')
    for key in ('subject', 'candidate', 'operation', 'producer_role'):
        _require(w[key] == b[key], 'WORKING_' + key.upper() + '_MISMATCH')
    if value['kind'] == 'GOVERNANCE_RECORD':
        _require(value['request'] == request.to_dict(), 'REQUEST_MISMATCH')
    else:
        for key in ('subject', 'candidate', 'operation'):
            _require(value[key] == b[key], key.upper() + '_MISMATCH')
    if value['kind'] == 'EXECUTION_PROMPT':
        _require(value['grammar'] == request.to_dict()['grammar'], 'GRAMMAR_MISMATCH')
        _require(value['relevant_context_summary']['working_generation'] == w['generation'], 'WORKING_GENERATION_MISMATCH')
        _require(len(json.dumps(value, ensure_ascii=False).encode()) <= BUDGET_BYTES, 'PROMPT_BUDGET_EXCEEDED')
    if value['kind'] == 'EVIDENCE_LINK':
        _require(value['semantic_operation_identity'] == b['semantic_operation_identity'], 'OPERATION_IDENTITY_INVALID')
    return b


def _decode_reference(ref):
    """The pin remains E2-compatible; type/identity are resolved from pinned bytes.

    V1 artifacts remain readable via read_ref, but cannot enter a V2 current link.
    No caller-supplied ref metadata can override the original producer or subject.
    """
    row = read_issued_interaction_envelope(ref)
    body = json.loads(row['claim'])
    if body.get('schema_version') == SCHEMA:
        b = _validate_value(body)
        kind = TYPES[body['kind']]
        source_identity = body['id']
        _require(row['decision_context_identity'] == body['owner_context']['decision_context_identity'], 'OWNER_CONTEXT_MISMATCH')
    else:
        record = read_record(ref)
        _require(record['kind'] == 'VALIDATION_RESULT', 'VALIDATION_EVIDENCE_REQUIRED')
        association = record['payload']['request'].get('e3_interaction')
        _require(isinstance(association, dict), 'EVIDENCE_STEP_BINDING_REQUIRED')
        b = association['binding']
        _require(b['operation'] == 'VALIDATE' and b['producer_role'] == record['original_producer'] == 'VALIDATION', 'EVIDENCE_ROLE_OPERATION_MISMATCH')
        _require(record['subject']['project_ref'] == b['subject'] and record['subject']['candidate_ref'] == b['candidate'], 'EVIDENCE_SUBJECT_MISMATCH')
        kind, source_identity = 'EvidenceRef', record['evidence_id']
    _validate_artifact_subject(b)
    _require(row['artifact_identity'] == b['validated_subject']['artifact_identity'], 'ARTIFACT_IDENTITY_MISMATCH')
    _require(row['issuer'] == b['producer_role'], 'ROLE_MISMATCH')
    _require(row['subject_identity'] == b['candidate'], 'CANDIDATE_MISMATCH')
    _require(row['scope'] == b['owner']['scope'] and row['scope']['project_ref'] == b['subject'], 'OWNER_MISMATCH')
    if body.get('schema_version') == SCHEMA:
        _validate_refs(body)
    else:
        _validate_association(body)
    for source in row['ownership_contract_refs']:
        read_ref(source)
    for dependency in row['evidence_refs']:
        _dependency(dependency, b, allow_contract=True)
    return {'artifact_type': kind, 'ref': ref, 'binding': b, 'source_identity': source_identity,
            'generation': b['working_context_ref']['generation'], 'version': body['schema_version'],
            'original_owner_context_identity': row['decision_context_identity'], 'body': body}


def _current_ref(ref, expected_type, binding):
    value = typed_reference(ref)
    _require(value['artifact_type'] == expected_type, 'REFERENCE_TYPE_MISMATCH')
    _same(binding, value['binding'])
    return value


def _validate_refs_inner(value):
    b = value['binding']
    declared = value.get('evidence_refs', [])
    _require(isinstance(declared, list) and len(declared) <= 64, 'REFERENCE_LIST_INVALID')
    refs = list(declared)
    kind = value['kind']
    if kind in {'EXECUTION_PROMPT', 'EVIDENCE_LINK'}:
        gov = _current_ref(value['governance_ref'], 'GovernanceRef', b)
        refs.append(value['governance_ref'])
    if kind == 'EVIDENCE_LINK':
        prompt = _current_ref(value['prompt_ref'], 'PromptRef', b)
        evidence = _current_ref(value['owner_evidence_ref'], 'EvidenceRef', b)
        _require(prompt['body']['governance_ref'] == value['governance_ref'], 'PROMPT_GOVERNANCE_LINK_MISMATCH')
        association = evidence['body']['payload']['request']['e3_interaction']
        _require(association == {'binding': b, 'prompt_ref': value['prompt_ref'], 'governance_ref': value['governance_ref']},
                 'EVIDENCE_PROMPT_STEP_MISMATCH')
        refs.extend((value['prompt_ref'], value['owner_evidence_ref']))
    for ref in value.get('evidence_refs', ()):
        _dependency(ref, b, allow_contract=kind == 'EXECUTION_PROMPT' and b['operation'] == 'VALIDATE')
    return list({canonical_hash(ref): ref for ref in refs}.values())


def governance_record(request, *, human_intent, mode, authority_result, working=None, role=None,
                      step_id=None, interaction=None, decision_refs=(), evidence_refs=(),
                      bootstrap_type=None, blocked=False, reason='', next_action='CONTINUE'):
    _require(working is not None and role is not None, 'WORKING_OWNER_REQUIRED')
    if len(human_intent) > 1000 or len(reason) > 1000:
        raise ValueError('GOVERNANCE_SUMMARY_BUDGET_EXCEEDED')
    binding = record_binding(request, working, role, step_id=step_id)
    return artifact('GOVERNANCE_RECORD', {'binding': binding, 'request': request.to_dict(), 'human_intent': human_intent,
        'mode': mode, 'authority_result': authority_result, 'decision_refs': list(decision_refs),
        'evidence_refs': list(evidence_refs), 'bootstrap_type': bootstrap_type,
        'interaction': interaction, 'blocked': blocked, 'reason': reason, 'next_action': next_action})


def execution_prompt(request, working, *, objective, governance_ref, constraints=(), evidence_refs=(),
                     required_human_interaction='NONE', expected_outputs=('OWNER_RESULT',), stop_conditions=('OWNER_BLOCKED',)):
    gov = typed_reference(governance_ref)
    _require(gov['artifact_type'] == 'GovernanceRef', 'GOVERNANCE_REF_REQUIRED')
    b = gov['binding']
    _require(request.to_dict() == gov['body']['request'], 'REQUEST_MISMATCH')
    _require(_working_ref(request, working, b['producer_role']) == b['working_context_ref'], 'WORKING_GENERATION_MISMATCH')
    value = artifact('EXECUTION_PROMPT', {
        'binding': b, 'objective': objective, 'operation': request.operation, 'subject': request.to_dict()['subject'],
        'candidate': request.to_dict()['candidate'], 'grammar': request.to_dict()['grammar'],
        'relevant_context_summary': {'current_stage': working['current_stage'],
            'authority_summary': 'Consume existing owners; this prompt grants no authority.',
            'decision_refs': [r['decision_id'] for r in working['decision_context']['applicable_active_decisions']],
            'convention_refs': [r['convention_id'] for r in working['convention_context']['conventions']],
            'active_gate': working['convention_context']['assembly_source_manifest']['gate'],
            'blockers': ['UNRESOLVED_DECISION'] if working['decision_context'].get('unresolved_decisions') else [],
            'working_generation': b['working_context_ref']['generation']},
        'constraints': list(constraints), 'required_human_interaction': required_human_interaction,
        'expected_outputs': list(expected_outputs), 'stop_conditions': list(stop_conditions),
        'governance_ref': governance_ref, 'evidence_refs': list(evidence_refs)})
    if len(json.dumps(value, ensure_ascii=False).encode()) > BUDGET_BYTES:
        raise ValueError('PROMPT_BUDGET_EXCEEDED_NARROW_CURRENT_SCOPE')
    _validate_refs(value)
    return value


def persist_artifact(role, value, *, refs=()):
    """Persistence choke point: inspect embedded refs even if refs=() is omitted."""
    b = _validate_value(value)
    embedded = _validate_refs(value)
    for ref in refs:
        _same(b, typed_reference(ref)['binding'])
    request = CanonicalRequest.create(b['operation'], b['subject'], b['candidate'])
    _require(type(role) is RoleExecution, 'ISSUED_OWNER_REQUIRED')
    current = role.refreshed()
    # Re-read after reference traversal. Builder success is not a freshness token.
    working = current._fresh()
    _same(b, record_binding(request, working, current, step_id=b['step_id']))
    kind = dict(KINDS)[current.descriptor()['role_id']]
    stored = artifact(value['kind'], {**{k: v for k, v in value.items() if k not in {'id', 'schema_version', 'kind'}},
        'owner_context': {'decision_context_identity': current.descriptor()['decision_context_identity'],
                          'observed_assembly_source_identity': working['convention_context']['assembly_generation_digest']}})
    _validate_value(stored)
    row = current.emit(kind, json.dumps(stored, sort_keys=True, ensure_ascii=False), evidence_refs=embedded, interaction_commit=True)
    return {k: row[k] for k in ('ref', 'sha256')}


def evidence_link(request, *, prompt_ref, governance_ref, owner_evidence_ref):
    prompt = typed_reference(prompt_ref)
    _require(prompt['artifact_type'] == 'PromptRef', 'PROMPT_REF_REQUIRED')
    b = prompt['binding']
    _require(request.to_dict()['subject'] == b['subject'] and request.to_dict()['candidate'] == b['candidate'], 'SUBJECT_CANDIDATE_MISMATCH')
    _require(request.semantic_identity == b['semantic_operation_identity'], 'OPERATION_MISMATCH')
    value = artifact('EVIDENCE_LINK', {'binding': b, 'operation': request.operation, 'subject': b['subject'],
        'candidate': b['candidate'], 'prompt_ref': prompt_ref, 'governance_ref': governance_ref,
        'owner_evidence_ref': owner_evidence_ref, 'semantic_operation_identity': request.semantic_identity,
        'independent_final_authority': False})
    _validate_refs(value)
    return value


_GRAPH = ContextVar('e3_reference_graph', default=None)
MAX_GRAPH_NODES = 64
MAX_GRAPH_DEPTH = 16


@contextmanager
def _graph_scope():
    token = None
    if _GRAPH.get() is None:
        token = _GRAPH.set({'active': set(), 'cache': {}, 'visited': set(), 'pins': {}})
    try:
        yield _GRAPH.get()
    finally:
        if token is not None:
            _GRAPH.reset(token)


@contextmanager
def _node(ref):
    with _graph_scope() as graph:
        data = read_ref(ref)
        key = canonical_hash(ref)
        path = ref['ref']
        _require(path not in graph['active'], 'REFERENCE_CYCLE')
        graph['pins'][key] = dict(ref)
        graph['visited'].add(key)
        _require(len(graph['visited']) <= MAX_GRAPH_NODES and len(graph['active']) < MAX_GRAPH_DEPTH,
                 'REFERENCE_GRAPH_LIMIT')
        graph['active'].add(path)
        try:
            yield graph, key, data
        finally:
            graph['active'].remove(path)


def typed_reference(ref):
    with _node(ref) as (graph, key, _):
        if key not in graph['cache']:
            graph['cache'][key] = _decode_reference(ref)
        return graph['cache'][key]


def _validate_artifact_subject(binding):
    expected = binding.get('validated_subject')
    _require(isinstance(expected, dict) and set(expected) == {'project_ref', 'candidate_ref', 'artifact_identity'},
             'VALIDATED_SUBJECT_REQUIRED')
    _require(expected['project_ref'] == binding['subject'] and expected['candidate_ref'] == binding['candidate'],
             'VALIDATED_SUBJECT_MISMATCH')
    scope = binding['owner']['scope']
    root = Path(scope['production_root'])
    _require(root.is_absolute(), 'ARTIFACT_ROOT_INVALID')
    # Reuse the canonical E2 subject primitive. Ordinary workspace inventory is
    # deliberately outside this identity; every production member is inside it.
    _require(canonical_hash(_subject_files(root)) == expected['artifact_identity'], 'VALIDATED_ARTIFACT_STALE')


def _dependency(ref, binding, *, allow_contract=False, source_leaf=False):
    data = read_ref(ref)
    if _GRAPH.get() is not None:
        _GRAPH.get()['pins'][canonical_hash(ref)] = dict(ref)
        _require(len(_GRAPH.get()['pins']) <= MAX_GRAPH_NODES, 'REFERENCE_GRAPH_LIMIT')
    try:
        raw = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        _require(source_leaf, 'TYPED_EVIDENCE_REQUIRED')
        return
    if isinstance(raw, dict) and 'claim' in raw:
        _same(binding, typed_reference(ref)['binding'])
        return
    with _node(ref):
        if isinstance(raw, dict) and raw.get('authority_kind') in {'APPROVED_REQUIREMENT', 'VERSIONED_CONTRACT'}:
            _require(allow_contract and raw.get('subject') == binding['validated_subject'], 'CONTRACT_SUBJECT_MISMATCH')
            refs = raw.get('source_refs')
            _require(isinstance(refs, list) and 0 < len(refs) <= MAX_GRAPH_NODES, 'CONTRACT_SOURCES_INVALID')
            for child in refs:
                _dependency(child, binding, allow_contract=True, source_leaf=True)
            if raw.get('meta_validation_parent') is not None:
                _same(binding, typed_reference(raw['meta_validation_parent'])['binding'])
            return
        # No recursive scanning of arbitrary JSON/text. Unrecognized structured
        # authority sources must acquire a supported schema before current use.
        reserved = {'schema_version', 'claim', 'subject', 'ref', 'evidence_refs', 'source_refs',
                    'parent_validation_ref', 'meta_validation_parent', 'input_evidence', 'binding'}
        _require(source_leaf and (not isinstance(raw, dict) or not reserved.intersection(raw)),
                 'UNSUPPORTED_AUTHORITY_SOURCE_SCHEMA')


def _validate_refs(value):
    with _graph_scope():
        return _validate_refs_inner(value)


def _validate_association(body):
    association = body['payload']['request']['e3_interaction']
    _require(set(association) == {'binding', 'prompt_ref', 'governance_ref'}, 'EVIDENCE_ASSOCIATION_INVALID')
    b = association['binding']
    _validate_artifact_subject(b)
    _require(body['subject'] == body['payload']['request']['subject'] == b['validated_subject'], 'EVIDENCE_ARTIFACT_MISMATCH')
    _require(canonical_hash(body['subject_manifest']) == b['validated_subject']['artifact_identity'], 'EVIDENCE_MANIFEST_MISMATCH')
    prompt = _current_ref(association['prompt_ref'], 'PromptRef', b)
    _current_ref(association['governance_ref'], 'GovernanceRef', b)
    _require(prompt['body']['governance_ref'] == association['governance_ref'], 'EVIDENCE_PROMPT_GOVERNANCE_MISMATCH')
    for dependency in body['input_evidence']:
        _dependency(dependency, b, allow_contract=True)
    return b


def validate_owner_commit(role, body, envelope):
    """Called by the owner inside the serialized, non-reentrant atomic replace.

    No caller-provided expected token or prevalidated graph is trusted. Reparse
    the claim and consume original refs/live owners again at the commit point.
    """
    with _graph_scope():
        if body.get('schema_version') == SCHEMA:
            b = _validate_value(body)
            context = body.get('owner_context', {})
            _require(context.get('decision_context_identity') == envelope['decision_context_identity']
                and context.get('observed_assembly_source_identity') == role.descriptor()['assembly_generation_digest'],
                'OWNER_CONTEXT_MISMATCH')
            _validate_refs(body)
        else:
            b = _validate_association(body)
        for source in envelope['ownership_contract_refs']:
            read_ref(source)
        for ref in envelope['evidence_refs']:
            _dependency(ref, b, allow_contract=True)
        request = CanonicalRequest.create(b['operation'], b['subject'], b['candidate'])
        _same(b, record_binding(request, role._fresh(), role, step_id=b['step_id']))
        _require(envelope['artifact_identity'] == b['validated_subject']['artifact_identity'], 'OWNER_ARTIFACT_MISMATCH')
        _require(envelope['scope'] == b['owner']['scope'] and envelope['issuer'] == b['producer_role'], 'OWNER_COMMIT_MISMATCH')
        # Pin set recheck catches mutations during recursive decoding, including
        # cached shared ancestors. The final replacement holds the same fence.
        graph = _GRAPH.get()
        for ref in graph['pins'].values():
            read_ref(ref)
