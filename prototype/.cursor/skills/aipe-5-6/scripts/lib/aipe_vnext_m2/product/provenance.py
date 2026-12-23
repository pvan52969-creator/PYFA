"""Material claim representation; four bases reuse canonical decision semantics.

This module performs structural checks only. Semantic support is reviewed in a
separate upstream execution, never inferred from hashes or source membership.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

BASIS_TYPES = ('SOURCE_GROUNDED', 'AGENT_INFERENCE', 'WORKING_ASSUMPTION', 'HUMAN_ACCEPTED_DECISION')
SUPPORT_TYPES = ('SUPPORTED', 'PARTIALLY_SUPPORTED', 'NOT_DIRECTLY_SUPPORTED', 'CONFLICTING')
CANONICAL_TYPES = dict(zip(BASIS_TYPES, ('SOURCE_EXPLICIT', 'INFERRED_DECISION', 'WORKING_ASSUMPTION', 'ACCEPTED_DECISION')))
EXTENSION = 'AIPE_M2_CLAIM_PROVENANCE_V1'
NON_AUTHORITATIVE = 'NON_AUTHORITATIVE_AGENT_OUTPUT'


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_claim_provenance(value: Any, *, producer: bool = False) -> list:
    _require(isinstance(value, list), 'CLAIM_PROVENANCE_LIST_REQUIRED')
    required = {'claim_id', 'operation_target', 'claim_selector', 'claim_hash', 'operation_hash', 'basis_type', 'basis_refs', 'rationale'}
    from .contracts import _HASH_PATTERN
    ids = set()
    for claim in value:
        _require(isinstance(claim, dict) and required <= set(claim) and set(claim) <= required | {'support_assessment_ref'}, 'CLAIM_PROVENANCE_FIELDS_INVALID')
        _require(_text(claim['claim_id']) and claim['claim_id'] not in ids, 'CLAIM_ID_INVALID_OR_DUPLICATE')
        ids.add(claim['claim_id'])
        _require(_text(claim['operation_target']) and _text(claim['rationale']), 'CLAIM_TARGET_OR_RATIONALE_REQUIRED')
        _require(claim['basis_type'] in BASIS_TYPES, 'AUTHORITY_BASIS_INVALID')
        selectors = claim['claim_selector']
        _require(isinstance(selectors, list) and bool(selectors) and all(_text(x) for x in selectors) and len(selectors) == len(set(selectors)), 'CLAIM_SELECTOR_INVALID')
        _require('*' not in selectors or selectors == ['*'], 'CLAIM_SELECTOR_INVALID')
        for name in ('claim_hash', 'operation_hash'):
            _require(isinstance(claim[name], str) and bool(_HASH_PATTERN.fullmatch(claim[name])), 'CLAIM_HASH_INVALID')
        refs = claim['basis_refs']
        _require(isinstance(refs, list) and bool(refs), 'BASIS_REFS_REQUIRED')
        for ref in refs:
            _require(isinstance(ref, dict) and _text(ref.get('ref_id')), 'BASIS_REFERENCE_INVALID')
            kind = ref.get('ref_type')
            if kind == 'SOURCE_LOCATOR':
                _require(set(ref) == {'ref_id', 'ref_type', 'document_sha256', 'unit_sha256'}, 'SOURCE_BINDING_FIELDS_INVALID')
                _require(all(isinstance(ref[k], str) and _HASH_PATTERN.fullmatch(ref[k]) for k in ('document_sha256', 'unit_sha256')), 'SOURCE_HASH_INVALID')
            elif kind in ('INFERRED_DECISION', 'WORKING_ASSUMPTION'):
                fields = {'ref_id', 'ref_type', 'statement', 'premise_refs', 'reasoning', 'scope', 'producer', 'authority_class'}
                if kind == 'WORKING_ASSUMPTION':
                    fields |= {'unresolved_detail', 'reversible', 'review_trigger', 'impact'}
                _require(set(ref) == fields, 'PROVISIONAL_RECORD_FIELDS_INVALID')
                _require(ref['authority_class'] == NON_AUTHORITATIVE, 'PROVISIONAL_AUTHORITY_ESCALATION')
                _require(all(_text(ref[k]) for k in fields - {'premise_refs', 'reversible'}), 'PROVISIONAL_RECORD_INCOMPLETE')
                _require(isinstance(ref['premise_refs'], list) and bool(ref['premise_refs']) and all(_text(r) for r in ref['premise_refs']), 'INFERENCE_PREMISES_REQUIRED')
                if kind == 'WORKING_ASSUMPTION':
                    _require(ref['reversible'] is True, 'ASSUMPTION_MUST_BE_REVERSIBLE')
            elif kind == 'ACCEPTED_DECISION':
                _require(set(ref) == {'ref_id', 'ref_type', 'sha256'}, 'HUMAN_INLINE_EVIDENCE_FORBIDDEN')
                _require(isinstance(ref['sha256'], str) and _HASH_PATTERN.fullmatch(ref['sha256']), 'HUMAN_REFERENCE_HASH_INVALID')
            else:
                raise ValueError('BASIS_REFERENCE_TYPE_INVALID')
        expected = {'SOURCE_GROUNDED': 'SOURCE_LOCATOR', 'AGENT_INFERENCE': 'INFERRED_DECISION', 'WORKING_ASSUMPTION': 'WORKING_ASSUMPTION', 'HUMAN_ACCEPTED_DECISION': 'ACCEPTED_DECISION'}[claim['basis_type']]
        _require(any(r['ref_type'] == expected for r in refs), 'BASIS_REFERENCE_TYPE_MISMATCH')
        _require(all(r['ref_type'] in {expected, 'SOURCE_LOCATOR'} for r in refs), 'BASIS_REFERENCE_TYPE_ESCALATION')
        if 'support_assessment_ref' in claim:
            _require(not producer, 'PRODUCER_CANNOT_CERTIFY_SUPPORT')
            ref = claim['support_assessment_ref']
            _require(isinstance(ref, dict) and set(ref) == {'ref_id', 'sha256'} and ref['ref_id'] == 'SUPPORT::' + str(ref['sha256']) and bool(_HASH_PATTERN.fullmatch(str(ref['sha256']))), 'SUPPORT_REFERENCE_INVALID')
    return deepcopy(value)


def material_operations(candidate: Mapping, delta: Mapping) -> dict:
    """Cover whole operations, including identity/aliases and before/after effects."""
    from aipe_vnext_m2.governance.coverage import _SOLUTION_FIELDS
    presentation_fields = _SOLUTION_FIELDS & {'layout', 'placement', 'ui_region', 'field_priority', 'information_density'}
    result = {}
    for kind in ('additions', 'modifications', 'removals'):
        for index, operation in enumerate(delta.get(kind, [])):
            _require('provenance_refs' not in operation.get('entity', operation.get('changes', {})), 'RUNTIME_PROVENANCE_FIELD_FORBIDDEN')
            before = None
            if kind != 'additions':
                before = candidate.get(operation['collection'], {}).get(operation['entity_id'])
                _require(before is not None, 'MATERIAL_TARGET_NOT_FOUND')
            if kind == 'modifications' and operation['changes'] and set(operation['changes']) <= presentation_fields:
                continue
            result['%s[%d]' % (kind, index)] = {'operation': deepcopy(operation), 'before': deepcopy(before)}
    # A new narrative fact reuses the exact claim representation. A faithful
    # projection instead references existing assessed claims in the review.
    if any(c.get('operation_target') == 'narrative_context' for c in delta.get('claim_provenance', [])):
        context = delta.get('narrative_context')
        _require(isinstance(context, Mapping) and bool(context), 'NARRATIVE_CONTEXT_REQUIRED')
        result['narrative_context'] = narrative_material(context)
    return result


def narrative_material(context: Mapping) -> dict:
    return {'operation': {'collection': 'narrative', 'entity': deepcopy(dict(context))}, 'before': None}


def narrative_context(proposal: Mapping) -> dict:
    return {key: deepcopy(proposal[key]) for key in ('rationale_summary', 'scope', 'human_projection', 'reconciliation') if key in proposal}


def selected_material(material: Mapping, selectors: list) -> dict:
    if selectors == ['*']:
        return deepcopy(dict(material))
    operation = material['operation']
    payload = operation.get('entity', operation.get('changes', material['before']))
    _require(isinstance(payload, Mapping) and set(selectors) <= set(payload), 'MATERIAL_SELECTOR_NOT_FOUND')
    return {'collection': operation['collection'], 'entity_id': operation.get('entity_id'), 'before': material['before'], 'selected': {key: deepcopy(payload[key]) for key in selectors}}


def validate_material_coverage(candidate: Mapping, delta: Mapping) -> None:
    from .contracts import content_hash
    materials = material_operations(candidate, delta)
    claims = validate_claim_provenance(delta.get('claim_provenance', []))
    grouped = {}
    for claim in claims:
        target = claim['operation_target']
        _require(target in materials, 'CLAIM_TARGET_NOT_FOUND')
        material = materials[target]
        _require(claim['operation_hash'] == content_hash(material), 'MATERIAL_OPERATION_HASH_MISMATCH')
        _require(claim['claim_hash'] == content_hash(selected_material(material, claim['claim_selector'])), 'MATERIAL_CLAIM_HASH_MISMATCH')
        grouped.setdefault(target, []).extend(claim['claim_selector'])
    for target, material in materials.items():
        selectors = grouped.get(target, [])
        operation = material['operation']
        payload = operation.get('entity', operation.get('changes', material['before']))
        _require(selectors == ['*'] or (len(selectors) == len(set(selectors)) and set(selectors) == set(payload)), 'MATERIAL_AUTHORITY_BASIS_COVERAGE_MISSING')


def provisional_records(delta: Mapping) -> dict:
    from .contracts import content_hash
    records = {}
    for claim in delta.get('claim_provenance', []):
        for ref in claim['basis_refs']:
            if ref['ref_type'] in ('INFERRED_DECISION', 'WORKING_ASSUMPTION'):
                if ref['ref_id'] in records:
                    _require(content_hash(records[ref['ref_id']]) == content_hash(ref), 'PROVISIONAL_ID_CONTENT_CONFLICT')
                records[ref['ref_id']] = deepcopy(ref)
    return records
