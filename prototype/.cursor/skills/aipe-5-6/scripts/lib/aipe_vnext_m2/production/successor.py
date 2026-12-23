"""Additive Successor definitions; original owners accept, resolver only proposes."""
from copy import deepcopy
import hashlib
import hmac
import json
import os
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from .role_authority import require, wire, AuthorityRejected

VERSION = 'AIPE_SUCCESSOR_DEFINITION_V1'
FIXTURE = 'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'
DELTAS = {'ADDED', 'MODIFIED', 'REMOVED', 'DEPRECATED', 'UNCHANGED'}


def pin(path):
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def read(ref):
    if set(ref) == {'ref', 'sha256'}:
        ref = {'path': ref['ref'], 'sha256': ref['sha256']}
    require(set(ref) == {'path', 'sha256'} and Path(ref['path']).is_absolute(), 'EXACT_REF_REQUIRED')
    require(not Path(ref['path']).is_symlink(), 'SUCCESSOR_REF_SYMLINK')
    raw = Path(ref['path']).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ref['sha256'], 'SUCCESSOR_REF_DRIFT')
    return json.loads(raw)


def exact_base(record_ref, receipt_ref, record_schema_ref, receipt_schema_ref):
    """Propose schema/link observations; trusted original owner must accept them."""
    from jsonschema import Draft202012Validator, FormatChecker
    record, receipt = read(record_ref), read(receipt_ref)
    for value, schema_ref in ((record, record_schema_ref), (receipt, receipt_schema_ref)):
        Draft202012Validator(read(schema_ref), format_checker=FormatChecker()).validate(value)
    require(receipt['commit']['record_identity'] == record_ref and
        receipt['commit']['state'] == 'COMMITTED' and receipt['final']['released'] and
        record['release_result'] == 'SUCCESS', 'BASE_RELEASE_NOT_COMMITTED')
    require(receipt['authorization'] == record['human_authorization'] and
        receipt['exact_scope'] == record['exact_scope'] == receipt['authorization']['exact_scope'],
        'BASE_OWNER_RECEIPT_MISMATCH')
    scope = record['exact_scope']
    refs = [record_ref, receipt_ref, record_schema_ref, receipt_schema_ref,
        record['human_authorization']['source'], record['human_authorization']['prepared_contract'],
        record['qualification_material']]
    for ref in refs:
        require(pin(ref['path']) == ref, 'BASE_OWNER_PROOF_DRIFT')
    require(pin(scope['package_path'])['sha256'] == scope['package_sha256'], 'BASE_PACKAGE_DRIFT')
    return {'identity': record_ref, 'receipt_ref': receipt_ref, 'owner': record['owner'],
        'artifact': scope, 'proof_refs': refs, 'record_schema_ref': record_schema_ref,
        'receipt_schema_ref': receipt_schema_ref, 'qualification_authority': False}


def propose(origin_decision_ref, scope, delta_ref, dependency_ref, *, superseded_by=None):
    return {'origin_decision_ref': deepcopy(origin_decision_ref), 'scope': scope,
        'delta_ref': deepcopy(delta_ref), 'dependency_ref': deepcopy(dependency_ref),
        'superseded_by': deepcopy(superseded_by)}


def validate_definition(value):
    from aipe_vnext_m1.contracts.validator import ContractValidator
    result = ContractValidator(Path(__file__).resolve().parents[4] / 'contracts/schemas').validate(VERSION, value)
    require(result.valid, 'SUCCESSOR_SCHEMA_INVALID')
    keys = {'schema_version', 'classification', 'iteration_id', 'generation', 'previous_ref',
        'base_release', 'origin_project_ref', 'base_candidate_ref', 'target_project_ref',
        'target_candidate_ref', 'intent_decision_id', 'target_scopes', 'delta_ref'}
    require(set(value) == keys and value['schema_version'] == VERSION, 'SUCCESSOR_SCHEMA_INVALID')
    require(type(value['generation']) is int and value['generation'] > 0 and
        isinstance(value['iteration_id'], str) and bool(value['iteration_id']), 'GENERATION_INVALID')
    require(value['classification'] in {'PRODUCT_SUCCESSOR', FIXTURE}, 'CLASSIFICATION_INVALID')
    require(value['origin_project_ref']['candidate_id'] == value['base_candidate_ref']['candidate_id'] and
        value['target_project_ref']['candidate_id'] == value['target_candidate_ref']['candidate_id'] and
        value['base_candidate_ref']['candidate_id'] != value['target_candidate_ref']['candidate_id'],
        'DISTINCT_NATIVE_CANDIDATES_REQUIRED')
    require(value['origin_project_ref']['workspace_identity'] ==
        value['target_project_ref']['workspace_identity'], 'FOREIGN_GOVERNED_WORKSPACE')
    require(isinstance(value['target_scopes'], list) and bool(value['target_scopes']) and
        len(set(value['target_scopes'])) == len(value['target_scopes']), 'TARGET_SCOPE_INVALID')
    return value


def _fixture_floor(role, value):
    if value['classification'] != FIXTURE: return
    from aipe_vnext_m2.governance.runtime_activation import _PRIVATE_TEST_MODE, _PRIVATE_TEST_ROOT, _production_runtime_state_root
    root = Path(os.environ.get(_PRIVATE_TEST_ROOT, '/NONEXISTENT')).resolve()
    require(os.environ.get(_PRIVATE_TEST_MODE) == '1' and root.is_dir() and
        root == _production_runtime_state_root().resolve(),
        'FIXTURE_CANNOT_AUTHORIZE_REAL_SUCCESSOR')


def assess_pair(role, origin_runtime, definition, proposal):
    from aipe_vnext_m2.gates.durable_decision import assess_successor
    decision = assess_successor(origin_runtime, role._working.runtime, definition, proposal)
    requirement = role._working.assess_successor(role, definition, proposal, decision)
    return {'Decision': decision, 'Requirement': requirement}


def _generation_path(role, value):
    root = Path(role.descriptor()['domain_roots']['requirement_draft'])
    return root / 'successor' / canonical_hash(value['iteration_id']) / ('%08d.json' % value['generation'])


def _generation_floor(role, value):
    folder = _generation_path(role, value).parent
    existing = sorted(folder.glob('[0-9]' * 8 + '.json')) if folder.exists() else []
    if value['generation'] == 1:
        require(value['previous_ref'] is None and not existing, 'GENERATION_ALREADY_PUBLISHED')
    else:
        previous = read(value['previous_ref'])
        require(existing and pin(existing[-1]) == value['previous_ref'] and
            previous['definition']['iteration_id'] == value['iteration_id'] and
            previous['definition']['generation'] + 1 == value['generation'], 'GENERATION_PREDECESSOR_STALE')


def _relations_floor(value, proposals):
    require(proposals and len({(p['origin_decision_ref']['decision_id'], p['scope']) for p in proposals}) ==
        len(proposals), 'RELATION_DUPLICATE_OR_EMPTY')
    require({p['scope'] for p in proposals} == set(value['target_scopes']), 'TARGET_SCOPE_COVERAGE_INCOMPLETE')


def route(role, origin_runtime, ref, decision_id, scope, *, dependency_current, need):
    """Explicit target-scoped consumer; original classifier retains Human/Gate control."""
    from dataclasses import replace
    from .decision_question import DecisionNeed
    require(type(dependency_current) is bool and isinstance(need, DecisionNeed), 'SUCCESSOR_ROUTE_INPUT_INVALID')
    require(need.scope == scope, 'SUCCESSOR_ROUTE_SCOPE_MISMATCH')
    current = consume(role, origin_runtime, ref)
    if current['status'] != 'CURRENT': return {**current, 'action': 'BLOCKED_MISSING_PROOF'}
    artifact = read(ref)
    pairs = [(p, a) for p, a in zip(artifact['proposals'], current['relations'])
        if p['origin_decision_ref']['decision_id'] == decision_id and p['scope'] == scope]
    require(len(pairs) == 1, 'SUCCESSOR_ROUTE_RELATION_REQUIRED')
    proposal, assessment = pairs[0]; disposition = assessment['Requirement']['disposition']
    if disposition == 'UNKNOWN': return {**current, 'action': 'BLOCKED_MISSING_PROOF'}
    # An inheritance relation never suppresses an independently requested authority change.
    if any((need.mandatory_gate, need.authority_escalation, need.scope_change, need.requirement_change,
            need.decision_change, need.reconsider, need.risk_acceptance, need.requirement_decision_conflict)):
        result = role.classify(need)
    elif not dependency_current:
        result = {'action': 'DEFERRED_NO_CURRENT_DEPENDENCY', 'question': None, 'gate_accept': False}
    elif disposition == 'REOPENED':
        result = role.classify(replace(need, decision_id=decision_id, reconsider=True, blocking=True))
    else:
        result = {'action': 'INHERIT_TARGET_SCOPED_DECISION', 'question': None,
            'decision_ref': proposal['superseded_by'] if disposition == 'SUPERSEDED' else proposal['origin_decision_ref'],
            'gate_accept': False}
    require(consume(role, origin_runtime, ref)['status'] == 'CURRENT', 'SUCCESSOR_ROUTE_CHANGED')
    return {**result, 'disposition': disposition, 'definition_ref': ref, 'execution_authorization': False,
        'durable_decision_created': False, 'real_lifecycle_qualified': False}


def publish(role, origin_runtime, definition, proposals):
    """One immutable generation under original Requirement writer and final fence."""
    from .role_authority import RoleExecution
    from .decision_question import DecisionNeed
    require(type(role) is RoleExecution, 'ISSUED_REQUIREMENT_ROLE_REQUIRED')
    role.require_operation('write_requirement'); role._fresh()
    value = validate_definition(deepcopy(definition)); _fixture_floor(role, value)
    proposals = deepcopy(list(proposals))
    _relations_floor(value, proposals)
    assessments = [assess_pair(role, origin_runtime, value, p) for p in proposals]
    refs = []
    for assessment in assessments:
        emitted = role.emit('REQUIREMENT_PROVENANCE', wire({'schema_version': 'AIPE_SUCCESSOR_OWNER_ASSESSMENT_V1',
            'definition_hash': canonical_hash(value), 'assessment': assessment}))
        refs.append(pin(emitted['ref']))
    artifact = {'definition': value, 'proposals': proposals, 'owner_assessment_refs': refs,
        'assessments': assessments, 'inherited_refs': [p['origin_decision_ref'] for p,a in zip(proposals, assessments)
            if a['Requirement']['disposition'] == 'APPLICABLE'],
        'reopened_refs': [p['origin_decision_ref'] for p,a in zip(proposals, assessments)
            if a['Requirement']['disposition'] == 'REOPENED'],
        'impacted_validation_refs': [p['dependency_ref'] for p,a in zip(proposals, assessments)
            if a['Requirement']['disposition'] == 'REOPENED']}
    payload = wire(artifact)
    def final_check():
        role._fresh(); _fixture_floor(role, value); _generation_floor(role, value)
        require([assess_pair(role, origin_runtime, value, p) for p in proposals] == assessments,
            'DUAL_OWNER_ASSESSMENT_CHANGED')
        require(wire(artifact) == payload, 'SERIALIZED_GENERATION_CHANGED')
    need = DecisionNeed(issue='Publish target-scoped Successor relation',
        requested_action='append immutable requirement definition', scope='requirement draft successor',
        impact='LOW', local=True, reversible=True, choice='Record original owner observations',
        rationale='No original Decision rewrite or lifecycle authority')
    path = _generation_path(role, value)
    role.write_text('requirement_draft', str(path.relative_to(Path(role.descriptor()['domain_roots']['requirement_draft']))),
        payload, decision_need=need, before_commit=final_check, no_replace=True)
    return pin(path)


def consume(role, origin_runtime, ref):
    """Reassess both owners; stored observations are not permissions."""
    try:
        artifact = read(ref)
        require(set(artifact) == {'definition', 'proposals', 'owner_assessment_refs', 'assessments',
            'inherited_refs', 'reopened_refs', 'impacted_validation_refs'}, 'GENERATION_FIELDS_INVALID')
        value = validate_definition(artifact['definition']); _fixture_floor(role, value)
        _relations_floor(value, artifact['proposals'])
        require(ref == pin(_generation_path(role, value)), 'GENERATION_LOCATOR_INVALID')
        newer = _generation_path(role, {**value, 'generation': value['generation'] + 1})
        require(not newer.exists(), 'GENERATION_SUPERSEDED')
        fresh = [assess_pair(role, origin_runtime, value, p) for p in artifact['proposals']]
        require(fresh == artifact['assessments'] and len(fresh) == len(artifact['owner_assessment_refs']),
            'DUAL_OWNER_ASSESSMENT_CHANGED')
        for key, disposition, field in [('inherited_refs', 'APPLICABLE', 'origin_decision_ref'),
                ('reopened_refs', 'REOPENED', 'origin_decision_ref'),
                ('impacted_validation_refs', 'REOPENED', 'dependency_ref')]:
            require(artifact[key] == [p[field] for p,a in zip(artifact['proposals'], fresh)
                if a['Requirement']['disposition'] == disposition], 'DERIVED_RELATION_INDEX_MISMATCH')
        from .role_authority import _sign
        for assessment, evidence_ref in zip(fresh, artifact['owner_assessment_refs']):
            evidence = read(evidence_ref)
            descriptor = role.descriptor()
            expected_path = Path(descriptor['domain_roots']['evidence']) / 'REQUIREMENT' / (evidence['evidence_id'] + '.json')
            require(Path(evidence_ref['path']) == expected_path and evidence['subject_identity'] ==
                descriptor['candidate_ref'] and evidence['scope'] == descriptor['authority_scope'] and
                canonical_hash({k:v for k,v in evidence.items() if k not in {'evidence_id','issuer_seal'}}) ==
                evidence['evidence_id'], 'OWNER_OBSERVATION_SCOPE_OR_ID_INVALID')
            require(hmac.compare_digest(evidence.get('issuer_seal', ''),
                _sign(wire({k:v for k,v in evidence.items() if k != 'issuer_seal'}))), 'OWNER_OBSERVATION_FORGED')
            require(evidence['issuer'] == 'REQUIREMENT' and json.loads(evidence['claim']) ==
                {'schema_version': 'AIPE_SUCCESSOR_OWNER_ASSESSMENT_V1', 'definition_hash': canonical_hash(value),
                 'assessment': assessment}, 'OWNER_OBSERVATION_MISMATCH')
        return {'status': 'CURRENT', 'relations': fresh, 'definition_ref': ref,
            'gate_authority': False, 'execution_authority': False, 'evidence_reused': False,
            'retry_authority': False, 'real_lifecycle_qualified': False}
    except (AuthorityRejected, ValueError, KeyError, TypeError, OSError) as exc:
        return {'status': 'STALE', 'relations': [], 'reason': str(exc),
            'gate_authority': False, 'execution_authority': False, 'real_lifecycle_qualified': False}
