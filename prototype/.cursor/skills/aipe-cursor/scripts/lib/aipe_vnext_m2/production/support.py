"""Bounded, non-authoritative Evidence/Context Critic before R2.

The Host adapter supplies a separate assess_support execution. Runtime freezes
its actual input/output and owns issuance. A producer verdict or a caller's
self-hashed record cannot stand in for that execution.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping
import zipfile
import xml.etree.ElementTree as ET

from aipe_vnext_m2.product.contracts import content_hash, create_delta
from aipe_vnext_m2.product.provenance import (
    EXTENSION, NON_AUTHORITATIVE, SUPPORT_TYPES, _require,
    material_operations, provisional_records, validate_material_coverage,
)
from aipe_vnext_m2.governance.repository_binding import validate_trusted_repository_binding

_ISSUED = {}


def _validate_existing_dependencies(candidate: Mapping, delta: Mapping, definitions: Mapping) -> None:
    existing = {r['ref_id']: r for r in candidate.get('assumptions', []) + candidate.get('decisions', [])}
    for ref in delta.get('assumption_dependencies', []) + [r for r in delta.get('decision_dependencies', []) if r['ref_type'] == 'INFERRED_DECISION']:
        if ref['ref_id'] in definitions:
            _require(definitions[ref['ref_id']]['ref_type'] == ref['ref_type'], 'PROVISIONAL_DEPENDENCY_TYPE_MISMATCH')
        else:
            prior = existing.get(ref['ref_id'], {})
            record = prior.get('record', {})
            _require(prior.get('ref_type') == ref['ref_type'] and record.get('ref_type') == ref['ref_type'] and record.get('ref_id') == ref['ref_id'] and prior.get('sha256') == content_hash(record) and record.get('authority_class') == NON_AUTHORITATIVE, 'PROVISIONAL_DEPENDENCY_UNRESOLVED')


def freeze_product_context(goal: Mapping, candidate: Mapping) -> dict:
    """Read real source bytes, never certify caller-supplied unit/hash assertions."""
    source = goal.get('source')
    units = []
    document = None
    if source is not None:
        _require(isinstance(source, Mapping) and isinstance(source.get('source_path'), str), 'SOURCE_PATH_REQUIRED')
        path = Path(source['source_path']).expanduser().resolve(strict=True)
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        _require(source.get('source_sha256') == digest, 'SOURCE_DOCUMENT_HASH_MISMATCH')
        if path.suffix.lower() == '.docx':
            ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            with zipfile.ZipFile(path) as archive:
                xml = ET.fromstring(archive.read('word/document.xml'))
                for i, paragraph in enumerate(xml.findall('.//w:body//w:p', ns), 1):
                    text = ''.join(t.text or '' for t in paragraph.findall('.//w:t', ns))
                    if text.strip():
                        units.append({'locator': 'word/document.xml:p[%d]' % i, 'text': text})
        else:
            _require(path.suffix.lower() in {'.txt', '.md'}, 'SOURCE_FORMAT_UNSUPPORTED')
            units = [{'locator': 'line[%d]' % i, 'text': line} for i, line in enumerate(raw.decode('utf-8').splitlines(), 1) if line.strip()]
        _require('units' not in source or source['units'] == units, 'SOURCE_UNIT_CONTENT_MISMATCH')
        document = {'sha256': digest, 'source_path': str(path)}
        units = [{**u, 'ref_id': u['locator'], 'ref_type': 'SOURCE_LOCATOR', 'document_sha256': digest, 'unit_sha256': hashlib.sha256(u['text'].encode('utf-8')).hexdigest()} for u in units]
    value = {'extension': EXTENSION, 'goal': deepcopy(dict(goal)), 'candidate': deepcopy(dict(candidate)), 'document': document, 'source_units': units, 'authority_class': 'SOURCE_IDENTITY_AND_NON_AUTHORITATIVE_CONTEXT'}
    value['context_hash'] = content_hash(value)
    return value


def source_reference(unit: Mapping) -> dict:
    return {k: unit[k] for k in ('ref_id', 'ref_type', 'document_sha256', 'unit_sha256')}


def _unsealed(delta: Mapping) -> dict:
    value = deepcopy(dict(delta))
    value.pop('delta_hash', None)
    value.pop('narrative_support_ref', None)
    for claim in value.get('claim_provenance', []):
        claim.pop('support_assessment_ref', None)
    return value


def _record_path(binding: Any, digest: str) -> Path:
    from aipe_vnext_m2.product.contracts import _HASH_PATTERN
    _require(bool(_HASH_PATTERN.fullmatch(digest)), 'SUPPORT_HASH_INVALID')
    return binding.repository._validate_path(binding.repository.root / '.support' / (digest + '.json'))


def _resolve_human(binding: Any, candidate: Mapping, ref: Mapping) -> dict:
    """Resolve an already committed canonical decision and its original scope."""
    _require(any(r == ref for r in candidate.get('decisions', [])), 'CANONICAL_HUMAN_REFERENCE_MISSING')
    repository = binding.repository
    # Accepted decisions are canonical version references, never inline payloads.
    decisions = repository.root.parent / 'accepted-decisions'
    _require('/' not in ref['ref_id'] and '..' not in ref['ref_id'], 'HUMAN_REFERENCE_ID_INVALID')
    path = repository._validate_path(decisions / (ref['ref_id'] + '.json'))
    value = json.loads(path.read_text(encoding='utf-8'))
    payload = {k: v for k, v in value.items() if k != 'decision_hash'}
    _require(value.get('decision_hash') == ref['sha256'] == content_hash(payload), 'CANONICAL_HUMAN_HASH_MISMATCH')
    _require(value.get('schema_version') == 'AIPE_M2_ACCEPTED_HUMAN_DECISION_V1' and value.get('authority_class') == 'FORMAL_HUMAN_GATE_AUTHORITY' and value.get('outcome') == 'ACCEPT' and value.get('gate_id') in {'HG-Q1', 'HG-Q2', 'HG-Q3'}, 'CANONICAL_HUMAN_EVIDENCE_INVALID')
    original = repository.read(candidate['candidate_id'], value['candidate_ref']['candidate_version'])
    _require(all(original[k] == v for k, v in value['candidate_ref'].items()), 'CANONICAL_HUMAN_SCOPE_MISMATCH')
    # The repository's validated version chain must contain its Human-only addition.
    accepted = repository.read(candidate['candidate_id'], original['candidate_version'] + 1)
    delta = repository.load_delta(candidate['candidate_id'], accepted['committed_delta_id'])
    _require(ref in delta.get('decision_additions', []) and delta.get('producer_identity') == 'CANONICAL_FORMAL_GATE_RUNTIME' and delta.get('maturity_transition', {}).get('authorization') == 'FORMAL_HUMAN_GATE_RECEIPT', 'CANONICAL_HUMAN_LINEAGE_INVALID')
    from aipe_vnext_m1.persistence import HumanResponseStore, HumanGateCommitStore
    from aipe_vnext_m1.human.responses import HumanResponseProcessor
    runtime_root = repository.root.parent / 'formal-gate-runtime'
    responses = HumanResponseStore(runtime_root)
    repository._validate_path(responses.path_for(ref['ref_id']))
    response = responses.load(ref['ref_id'])
    _require(response is not None and response.get('decision') == 'ACCEPT' and response.get('gate_id') == value['gate_id'], 'CANONICAL_HUMAN_RESPONSE_MISSING')
    journals = HumanGateCommitStore(runtime_root)
    matching = []
    for path in (journals.root / value['gate_id']).glob('source-revision-*.yaml'):
        repository._validate_path(path)
        journal = journals.load(value['gate_id'], int(path.stem.rsplit('-', 1)[-1]))
        if journal and journal.get('response') == response and journal.get('status') == 'COMMITTED':
            matching.append(journal)
    _require(len(matching) == 1, 'CANONICAL_HUMAN_COMMIT_MISSING_OR_AMBIGUOUS')
    journal = matching[0]
    _require(HumanResponseProcessor._decision_fingerprint(response, journal['source_gate']) == journal['decision_fingerprint'] and response.get('candidate_hashes', {}).get('candidate') == original['candidate_hash'], 'CANONICAL_HUMAN_REVISION_OR_SCOPE_INVALID')
    _require({'ref_id': 'FORMAL_HUMAN::' + journal['commit_id'], 'ref_type': 'GATE_EVIDENCE'} in delta['trace_refs'], 'CANONICAL_HUMAN_COMMIT_LINEAGE_MISMATCH')
    return {'decision': value, 'accepted_scope_candidate': original, 'human_response': response, 'human_commit': journal}


def assess_and_attach(*, binding: Any, candidate: Mapping, delta: Mapping,
                      context: Mapping, proposal: Mapping, reviewer: Any,
                      snapshot: Mapping, q2_effect=None) -> dict:
    binding = validate_trusted_repository_binding(binding)
    validate_material_coverage(candidate, delta)
    if delta.get('producer_identity') in {'AGENT_LED_PRE_Q1_SYNTHESIS', 'AGENT_LED_PRODUCT_DIRECTION_SYNTHESIS', 'AGENT_LED_PRODUCT_COMPLETION'}:
        _require('narrative_context' in delta, 'NARRATIVE_CONTEXT_REQUIRED')
    if 'narrative_context' in delta:
        from aipe_vnext_m2.product.provenance import narrative_context
        _require(delta['narrative_context'] == narrative_context(proposal), 'NARRATIVE_PROPOSAL_CONTEXT_MISMATCH')
    claims = delta.get('claim_provenance', [])
    if not claims and 'narrative_context' not in delta:
        _validate_existing_dependencies(candidate, delta, {})
        return dict(delta)
    _require(callable(reviewer), 'UPSTREAM_SUPPORT_REVIEWER_REQUIRED')
    _require(context['candidate'] == candidate and content_hash({k: v for k, v in context.items() if k != 'context_hash'}) == context['context_hash'], 'PRODUCT_CONTEXT_BINDING_INVALID')
    human = {}
    for claim in claims:
        for ref in claim['basis_refs']:
            if ref['ref_type'] == 'ACCEPTED_DECISION':
                human[ref['ref_id']] = _resolve_human(binding, candidate, ref)
    request = {'schema_version': 'AIPE_M2_SUPPORT_ASSESSMENT_REQUEST_V1', 'extension': EXTENSION,
               'authority_class': NON_AUTHORITATIVE, 'stage': 'PRE_COMMIT_SUPPORT_REVIEW',
               'product_context': deepcopy(dict(context)), 'authority_snapshot': deepcopy(dict(snapshot)),
               'proposal': deepcopy(dict(proposal)), 'delta': _unsealed(delta), 'canonical_human_evidence': human,
               'instructions': [
                   'Review the complete claims, before/after operations, identity, aliases, full sources, goal, Candidate and hard constraints.',
                   'Check reasoning and reversible assumptions as well as SOURCE_GROUNDED claims. Do not trust producer support declarations.',
                   'Review scope, rationale and human_projection for unsupported factual assertions or hidden material clauses.',
                   'Return exactly assessments [{claim_id,status,basis_valid,reason}], context_consistent and context_reason.',
                   'Use SUPPORTED, PARTIALLY_SUPPORTED, NOT_DIRECTLY_SUPPORTED or CONFLICTING. Partial support is not SOURCE_GROUNDED.',
                   'A legitimate inference or reversible assumption may be basis_valid without direct support; never allow hard-constraint conflict.',
                   'You cannot create Human authority, established capability facts, maturity or commit authorization.',
               ]}
    if 'narrative_context' in delta:
        request['instructions'] += [
            'Mandatory narrative assessment even when entity operations and claims are empty.',
            'Return narrative {materiality, claim_ids, reason}. PRESENTATION_ONLY must add no Product factual meaning and has empty claim_ids.',
            'MATERIAL narrative must be a faithful condensation of the referenced assessed claims; every factual clause must be covered. New meaning requires its own narrative_context claim.',
            'Check all rationale, scope, human_projection and reconciliation together. Reject fabricated source facts or Human authority. Preserve explicit inference/assumption qualifications.',
        ]
    request_hash = content_hash(request)
    if q2_effect is not None:
        owner, base = q2_effect
        from .q2_effect import Q2Operation
        identity = owner.downstream_identity(base, Q2Operation.SUPPORT, request, stage="PRE_COMMIT_SUPPORT_REVIEW")
        output, effect_ref = owner.assess(identity, reviewer, request, lambda value: _validate_output(delta, value))
    else:
        output = reviewer(deepcopy(request))
        _validate_output(delta, output)
        effect_ref = None
    record = {'extension': EXTENSION, 'authority_class': NON_AUTHORITATIVE,
              'repository_identity': binding.repository_identity, 'runtime_context_id': binding.runtime_context_id,
              'request': request, 'request_hash': request_hash, 'output': deepcopy(output), 'output_hash': content_hash(output),
              'producer_identity': delta['producer_identity'], 'review_execution': 'BOUND_HOST_ADAPTER_SEPARATE_SUPPORT_STAGE'}
    if effect_ref is not None:
        record["q2_effect_ref"] = effect_ref
    digest = content_hash(record)
    path = _record_path(binding, digest)
    binding.repository._mkdir(path.parent, parents=True, exist_ok=True)
    if path.exists():
        _require(binding.repository._read_json(path) == record, 'SUPPORT_RECORD_COLLISION')
    else:
        binding.repository._write_json(path, record)
    _ISSUED[(binding.repository_identity, digest)] = (binding.runtime_context_id, request_hash)
    value = _unsealed(delta)
    if 'narrative_context' in value:
        value['narrative_support_ref'] = {'ref_id': 'SUPPORT::' + digest, 'sha256': digest}
    for claim in value.get('claim_provenance', []):
        claim['support_assessment_ref'] = {'ref_id': 'SUPPORT::' + digest, 'sha256': digest}
    return create_delta(value)


def _validate_output(delta, output):
    claims = delta.get("claim_provenance", [])
    expected_fields = {'assessments', 'context_consistent', 'context_reason'} | ({'narrative'} if 'narrative_context' in delta else set())
    _require(isinstance(output, dict) and set(output) == expected_fields, 'SUPPORT_OUTPUT_FIELDS_INVALID')
    _require(isinstance(output['context_consistent'], bool) and isinstance(output['context_reason'], str) and bool(output['context_reason'].strip()), 'SUPPORT_CONTEXT_RESULT_INVALID')
    _require(isinstance(output['assessments'], list), 'SUPPORT_RESULTS_INVALID')
    by_id = {}
    for result in output['assessments']:
        _require(isinstance(result, dict) and set(result) == {'claim_id', 'status', 'basis_valid', 'reason'}, 'SUPPORT_RESULT_FIELDS_INVALID')
        _require(result['claim_id'] not in by_id and result['status'] in SUPPORT_TYPES and isinstance(result['basis_valid'], bool) and isinstance(result['reason'], str) and bool(result['reason'].strip()), 'SUPPORT_RESULT_INVALID')
        by_id[result['claim_id']] = result
    _require(set(by_id) == {c['claim_id'] for c in claims}, 'SUPPORT_COVERAGE_INCOMPLETE')
    if 'narrative_context' in delta:
        validate_narrative_assessment(delta, output)
    return deepcopy(output)


def validate_persisted_support_record(record: Mapping, digest: str) -> None:
    """Stored content closure only; does not reconstruct the live issuer registry."""
    _require(content_hash(record) == digest, 'SUPPORT_RECORD_HASH_MISMATCH')
    _require(content_hash(record['request']) == record['request_hash'] and
             content_hash(record['output']) == record['output_hash'], 'SUPPORT_EXECUTION_HASH_MISMATCH')
    _require(record['authority_class'] == NON_AUTHORITATIVE, 'SUPPORT_AUTHORITY_ESCALATION')
    _require(record['output']['context_consistent'] is True, 'SUPPORT_CONTEXT_CONFLICT_OR_UNSUPPORTED_FACT')


def validate_support_integrity(candidate: Mapping, delta: Mapping, snapshot: Mapping, binding: Any) -> None:
    """R2 and commit share this deterministic resolver. No semantic calls here."""
    validate_material_coverage(candidate, delta)
    if delta.get('producer_identity') in {'AGENT_LED_PRE_Q1_SYNTHESIS', 'AGENT_LED_PRODUCT_DIRECTION_SYNTHESIS', 'AGENT_LED_PRODUCT_COMPLETION'}:
        _require('narrative_context' in delta, 'NARRATIVE_CONTEXT_REQUIRED')
    claims = delta.get('claim_provenance', [])
    if not claims and 'narrative_context' not in delta:
        _validate_existing_dependencies(candidate, delta, {})
        return
    binding = validate_trusted_repository_binding(binding)
    records = {}
    materials = material_operations(candidate, delta)
    entries = list(claims)
    if 'narrative_context' in delta:
        entries.insert(0, {'support_assessment_ref': delta.get('narrative_support_ref')})
    for claim in entries:
        reference = claim.get('support_assessment_ref')
        _require(reference is not None, 'SUPPORT_ASSESSMENT_MISSING')
        digest = reference['sha256']
        if digest not in records:
            record = binding.repository._read_json(_record_path(binding, digest))
            validate_persisted_support_record(record, digest)
            issued = _ISSUED.get((binding.repository_identity, digest))
            _require(issued == (binding.runtime_context_id, record['request_hash']), 'SUPPORT_EXECUTION_NOT_ISSUED')
            request = record['request']
            _require(record['repository_identity'] == binding.repository_identity and record['runtime_context_id'] == binding.runtime_context_id, 'SUPPORT_REPOSITORY_MISMATCH')
            _require(request['delta'] == _unsealed(delta) and request['product_context']['candidate'] == candidate and request['authority_snapshot'] == snapshot, 'SUPPORT_STALE_OR_CONTEXT_MISMATCH')
            records[digest] = record
        record = records[digest]
        if 'narrative_context' in delta:
            _require(reference == delta.get('narrative_support_ref'), 'NARRATIVE_SUPPORT_REFERENCE_MISMATCH')
            validate_narrative_assessment(delta, record['output'])
        if 'claim_id' not in claim:
            continue
        context = record['request']['product_context']
        units = {u['ref_id']: source_reference(u) for u in context['source_units']}
        result = next(r for r in record['output']['assessments'] if r['claim_id'] == claim['claim_id'])
        _require(result['status'] != 'CONFLICTING', 'SUPPORT_CONFLICTING')
        _require(result['basis_valid'] is True, 'SUPPORT_BASIS_NOT_VALID')
        if claim['basis_type'] == 'SOURCE_GROUNDED':
            _require(result['status'] == 'SUPPORTED', 'SOURCE_CLAIM_NOT_SUPPORTED')
        source_refs = [r for r in claim['basis_refs'] if r['ref_type'] == 'SOURCE_LOCATOR']
        for ref in source_refs:
            _require(units.get(ref['ref_id']) == ref, 'SOURCE_REFERENCE_NOT_RESOLVABLE')
        material = materials[claim['operation_target']]
        operation = material['operation']
        payload = operation.get('entity', operation.get('changes', material['before']))
        for ref in payload.get('source_refs', []):
            _require(isinstance(ref, Mapping) and ref.get('ref_type') == 'SOURCE_LOCATOR' and ref.get('ref_id') in units and any(r['ref_id'] == ref['ref_id'] for r in source_refs), 'ENTITY_SOURCE_PROVENANCE_MISSING')
        premises = {'GOAL::' + content_hash(context['goal']), candidate['candidate_id'], *units}
        for ref in claim['basis_refs']:
            if ref['ref_type'] in {'INFERRED_DECISION', 'WORKING_ASSUMPTION'}:
                _require(set(ref['premise_refs']) <= premises, 'PROVISIONAL_PREMISE_NOT_RESOLVABLE')
            if ref['ref_type'] == 'ACCEPTED_DECISION':
                _require(_resolve_human(binding, candidate, ref) == record['request']['canonical_human_evidence'][ref['ref_id']], 'CANONICAL_HUMAN_EVIDENCE_CHANGED')
    definitions = provisional_records(delta)
    _validate_existing_dependencies(candidate, delta, definitions)


def validate_narrative_assessment(delta: Mapping, output: Mapping) -> None:
    """Integrity/coverage only; semantic materiality is decided upstream."""
    _require(output.get('context_consistent') is True, 'SUPPORT_CONTEXT_CONFLICT_OR_UNSUPPORTED_FACT')
    narrative = output.get('narrative')
    _require(isinstance(narrative, dict) and set(narrative) == {'materiality', 'claim_ids', 'reason'}, 'NARRATIVE_ASSESSMENT_REQUIRED')
    _require(isinstance(narrative['reason'], str) and bool(narrative['reason'].strip()), 'NARRATIVE_REASON_REQUIRED')
    ids = narrative['claim_ids']
    _require(isinstance(ids, list) and all(isinstance(x, str) for x in ids) and len(ids) == len(set(ids)), 'NARRATIVE_CLAIM_REFERENCES_INVALID')
    claims = {c['claim_id']: c for c in delta.get('claim_provenance', [])}
    if narrative['materiality'] == 'PRESENTATION_ONLY':
        _require(not ids and not any(c['operation_target'] == 'narrative_context' for c in claims.values()), 'MATERIAL_NARRATIVE_CANNOT_BE_PRESENTATION')
    else:
        _require(narrative['materiality'] == 'MATERIAL' and bool(ids) and set(ids) <= set(claims), 'MATERIAL_NARRATIVE_AUTHORITY_COVERAGE_MISSING')
        assessments = {a['claim_id']: a for a in output['assessments']}
        _require(all(assessments[i]['basis_valid'] is True and assessments[i]['status'] != 'CONFLICTING' for i in ids), 'NARRATIVE_REFERENCES_UNSUPPORTED_CLAIM')


def source_facts(context: Mapping) -> list:
    return [{'fact_id': 'SOURCE::' + content_hash(source_reference(unit)), 'responsibility': 'SOURCE', 'subject_ref': unit['ref_id'], 'authority_ref': unit['document_sha256'], 'status': 'ACTIVE', 'effect': 'ALLOW', 'entity_type': 'SOURCE_LOCATOR'} for unit in context['source_units']]
