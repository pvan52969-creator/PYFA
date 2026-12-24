"""Q4 profile over existing prototype inspection and Formal Product Gate kernel."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from aipe_vnext_m2.gates.contracts import bind_packet, canonical_hash
from aipe_vnext_m2.product.formal_projection import bind_formal_projection
from .contracts import PrototypeContractError
from .context import _CANDIDATE_COLLECTIONS


def _files(root):
    if not root.is_dir():
        raise PrototypeContractError("PROTOTYPE_ARTIFACT_MISSING")
    result = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise PrototypeContractError("PROTOTYPE_SYMLINK_FORBIDDEN")
        if path.is_file():
            result[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    if not result or not any(name.endswith('.html') for name in result):
        raise PrototypeContractError("INTERACTIVE_PROTOTYPE_REQUIRED")
    return result


_REQUIRED_CHECKS = ('core_journeys', 'page_completeness', 'feature_mapping', 'object_state',
                    'role_permission', 'empty_error_boundary', 'navigation', 'interaction_closure',
                    'definition_consistency', 'no_unauthorized_meaning')


def _text_files(root, files):
    return {name: (root / name).read_text(errors='replace') for name in files
            if Path(name).suffix in {'.html', '.js', '.css', '.json', '.yaml'}}


def _valid_consistency(request, result):
    return (isinstance(result, dict) and result.get('request_hash') == request['request_hash']
            and result.get('material_deviations') == [] and result.get('status') == 'PASS'
            and isinstance(result.get('checks'), dict)
            and set(result['checks']) == set(_REQUIRED_CHECKS)
            and all(isinstance(v, dict) and v.get('status') == 'PASS' and v.get('evidence')
                    for v in result['checks'].values()))


def _validate_review_references(runtime, review, fact, files):
    """Reconstruct content lineage; recomputable hashes are not identity authority."""
    try:
        request = review['assessment']['consistency_request']
        result = review['assessment']['consistency_result']
        root = Path(review['artifact_root'])
        if (request['prototype_files'] != _text_files(root, files)
                or request['prototype_file_digests'] != files
                or request['request_hash'] != canonical_hash({k:v for k,v in request.items() if k != 'request_hash'})
                or request['required_checks'] != list(_REQUIRED_CHECKS)
                or not _valid_consistency(request, result)):
            raise ValueError('content/request/result')
        if (request['q3_acceptance'] != fact['decision']
                or request['candidate'] != runtime.repository.read(runtime.candidate_id)):
            raise ValueError('accepted definition')
        if any(request[k] != review[k] for k in ('manifest', 'trace', 'browser')):
            raise ValueError('assessment evidence')
        manifest, trace, assessment = (review[k] for k in ('manifest', 'trace', 'assessment'))
        run = manifest['prototype_run_id']
        if (review['artifact_id'] != run or review['preview_ref'] != str(root / 'index.html')
                or review['known_assumptions'] != manifest['fixture_declarations']
                or review['browser']['status'] != 'PASS'):
            raise ValueError('artifact reference')
        # Older R6 records have explicit run/source references; minimal profile
        # fixtures omit them. When present they must agree, never override Q3.
        for obj, key in ((trace, 'prototype_run_id'), (assessment, 'prototype_run')):
            if key in obj and obj[key] != run:
                raise ValueError('run reference')
        for obj, key in ((manifest, 'source_candidate_ref'), (assessment, 'source_candidate')):
            if key in obj:
                expected = dict(review['candidate_ref'])
                if 'candidate_identity' in obj[key]:
                    expected['candidate_identity'] = f"{expected['candidate_id']}@{expected['candidate_version']}"
                if obj[key] != expected:
                    raise ValueError('candidate reference')
        if 'source_candidate_hash' in manifest and manifest['source_candidate_hash'] != review['candidate_ref']['candidate_hash']:
            raise ValueError('candidate hash')
        for ref in manifest.get('prototype_artifact_refs', []):
            if not ref.startswith('prototype/') or ref[len('prototype/'):] not in files:
                raise ValueError('manifest artifact')
        for obj, field in ((manifest, 'manifest_hash'), (trace, 'trace_hash')):
            if field in obj and obj[field] != canonical_hash({k:v for k,v in obj.items() if k != field}):
                raise ValueError('evidence integrity')
        if 'reconciliation_hash' in assessment:
            original = {k:v for k,v in assessment.items()
                        if k not in {'reconciliation_hash', 'consistency_request', 'consistency_result'}}
            if assessment['reconciliation_hash'] != canonical_hash(original):
                raise ValueError('reconciliation integrity')
        if _files(root) != files:
            raise ValueError('content changed during validation')
    except (KeyError, TypeError, AttributeError, OSError, ValueError) as exc:
        raise PrototypeContractError('PROTOTYPE_REVIEW_REFERENCE_INCONSISTENT') from exc


def generate_prototype(session, runner, *, consistency_reviewer, **values):
    from .runner import GoalDirectedPrototypeRunner
    runtime = session._formal_runtime
    runtime.human_decision_port.require_no_pending_submission()
    if session.open_gate:
        raise PrototypeContractError("PROTOTYPE_CHANGE_REQUIRES_FORMAL_REVISE")
    from aipe_vnext_m2.production.progression import ingest_working, require_rejection_resumed
    ingest_working(runtime)
    require_rejection_resumed(runtime)
    fact = runtime.require_q3_acceptance()
    if type(runner) is not GoalDirectedPrototypeRunner:
        raise PrototypeContractError("EXISTING_PROTOTYPE_RUNNER_REQUIRED")
    reserved = {'workspace_root', 'candidate_value', 'accepted_decisions', 'authority_context', 'q3_runtime', 'goal', 'scope'}
    if reserved.intersection(values):
        raise PrototypeContractError("CALLER_CANNOT_OVERRIDE_ACCEPTED_DEFINITION")
    result = runner.run(workspace_root=session._workspace, candidate_value=session.candidate,
        accepted_decisions=runtime._q3_context['accepted_decisions'], authority_context={'q3_acceptance': fact['decision']},
        q3_runtime=runtime, goal={"summary":session.candidate["intent"]["summary"]}, scope=session.candidate["scope"]["included"], **values)
    if runtime.require_q3_acceptance() != fact:
        raise PrototypeContractError("Q3_DEFINITION_CHANGED_DURING_PROTOTYPE")
    manifest, trace, assessment, browser = (result[k] for k in ('manifest', 'trace', 'reconciliation', 'browser_validation'))
    if assessment['status'] != 'PASS' or browser.get('status') != 'PASS':
        raise PrototypeContractError("PROTOTYPE_REVIEW_ASSESSMENT_FAILED")
    # Every declared product reference resolves to accepted Candidate content.
    known = {f'CANDIDATE::{collection}::{key}' for collection in _CANDIDATE_COLLECTIONS for key in session.candidate.get(collection, {})}
    known |= {'GOAL::ACCEPTED', 'SCOPE::ACCEPTED', 'INTENT::ACCEPTED', 'AUTHORITY::CONTEXT'}
    known |= {'DECISION::' + str(x.get('decision_id') or x.get('ref_id') or x.get('id') or x.get('decision_item_id')) for x in runtime._q3_context['accepted_decisions']}
    for row in trace['entries']:
        if any(ref not in known and not ref.startswith('PROTOTYPE_SOLUTION::') for ref in row['semantic_refs']):
            raise PrototypeContractError("PROTOTYPE_UNAUTHORIZED_PRODUCT_MEANING")
    artifact_root = Path(result['run_root']) / 'prototype'
    if not callable(consistency_reviewer):
        raise PrototypeContractError("PROTOTYPE_CONSISTENCY_REVIEWER_REQUIRED")
    if not (artifact_root / "index.html").is_file():
        raise PrototypeContractError("INTERACTIVE_PROTOTYPE_PREVIEW_MISSING")
    before_review_files = _files(artifact_root)
    request = {'candidate': session.candidate, 'q3_acceptance': fact['decision'],
               'prototype_files': _text_files(artifact_root, before_review_files),
               'prototype_file_digests': deepcopy(before_review_files),
               'manifest': manifest, 'trace': trace, 'browser': browser,
               'required_checks': list(_REQUIRED_CHECKS)}
    request['request_hash'] = canonical_hash(request)
    from aipe_vnext_m2.production.execution_admission import admit
    admit(runtime,'PROTOTYPE_CONSISTENCY_EFFECT')
    consistency = consistency_reviewer(deepcopy(request))
    admit(runtime,'PROTOTYPE_CONSISTENCY_RESULT')
    if not _valid_consistency(request, consistency):
        raise PrototypeContractError("PROTOTYPE_UNAUTHORIZED_PRODUCT_MEANING_OR_INCOMPLETE_REVIEW")
    assessment = {**assessment, 'consistency_request': request, 'consistency_result': deepcopy(consistency)}
    files = _files(artifact_root)
    if files != before_review_files:
        raise PrototypeContractError("PROTOTYPE_CHANGED_DURING_CONSISTENCY_REVIEW")
    review = {'artifact_id': manifest['prototype_run_id'], 'artifact_root': str(artifact_root),
        'content_hash': canonical_hash(files), 'files': files,
        'q3_decision_hash': fact['decision']['decision_hash'], 'candidate_ref': fact['decision']['candidate_ref'],
        'assessment_hash': canonical_hash({'manifest':manifest, 'trace':trace, 'assessment':assessment, 'browser':browser}),
        'preview_ref': str(artifact_root / 'index.html'),
        'known_assumptions': deepcopy(manifest['fixture_declarations']),
        'material_deviations': [], 'manifest': manifest, 'trace': trace, 'assessment': assessment, 'browser': browser}
    if runtime.require_q3_acceptance() != fact:
        raise PrototypeContractError("Q3_DEFINITION_CHANGED_DURING_PROTOTYPE")
    admit(runtime,'PROTOTYPE_REVIEW_COMMIT')
    runtime._lifecycle['prototype'] = review
    runtime._persist_formal_state()
    validate_prototype_review(runtime)
    return {'status': 'PROTOTYPE_READY_HUMAN_REVIEW_REQUIRED', 'prototype': deepcopy(review), 'open_gate': {}}


def validate_prototype_review(runtime):
    fact = runtime.require_q3_acceptance()
    review = runtime._lifecycle.get('prototype')
    if not review:
        raise PrototypeContractError("Q4_REQUIRES_INTERACTIVE_PROTOTYPE")
    if review['q3_decision_hash'] != fact['decision']['decision_hash'] or review['candidate_ref'] != fact['decision']['candidate_ref']:
        raise PrototypeContractError("PROTOTYPE_Q3_DEFINITION_STALE")
    files = _files(Path(review['artifact_root']))
    if files != review['files'] or canonical_hash(files) != review['content_hash']:
        raise PrototypeContractError("PROTOTYPE_CONTENT_STALE")
    evidence = {k:review[k] for k in ('manifest','trace','assessment','browser')}
    if canonical_hash(evidence) != review['assessment_hash'] or review['assessment']['status'] != 'PASS' or review['material_deviations']:
        raise PrototypeContractError("PROTOTYPE_AUTHORITY_CONSISTENCY_FAILED")
    _validate_review_references(runtime, review, fact, files)
    return deepcopy(review)


def q4_packet(runtime):
    review = validate_prototype_review(runtime)
    candidate = runtime.repository.read(runtime.candidate_id)
    packet = deepcopy(runtime._packets['HG-Q3'])
    packet.update(gate_id='HG-Q4', packet_id='HG_Q4::' + canonical_hash(review),
                  review_purpose='PROTOTYPE_INTERACTION_ACCEPTANCE', prototype_refs=[review['artifact_id'], review['preview_ref']])
    packet['trace_anchors']['prototype_review'] = review
    packet['review_artifact_refs'] = list(packet['review_artifact_refs']) + [review['content_hash'],review['assessment_hash']]
    return bind_formal_projection(packet, candidate)
