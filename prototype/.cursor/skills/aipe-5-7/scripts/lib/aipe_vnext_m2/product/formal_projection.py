"""Formal projections derived from repository-owned, already assessed Product state.

Digests identify the derivation; they do not issue authority. The final consumer
reconstructs this model from its current repository Candidate, never packet prose.
Presentation choices select renderings of that model and cannot supply new text.
"""
from copy import deepcopy
from typing import Any, Mapping

from .contracts import content_hash, validate_candidate_artifact
from .projection import assessed_narrative, qualified, q2_projection, q3_projection, reconciliation, trace

MATURITY = {'HG-Q1': 'FORMING', 'HG-Q2': 'INTENT_ACCEPTED', 'HG-Q3': 'FULL_PRODUCT_CANDIDATE', 'HG-Q4': 'FULL_PRODUCT_CANDIDATE'}
HEADINGS = {
    'HG-Q1': ('业务需求确认', '业务需求、目标与范围是否可以确认？', '业务需求确认', '请确认业务需求。'),
    'HG-Q2': ('产品需求确认', '产品需求结构与核心规则是否已经闭合？', '产品需求确认', '请确认产品需求。'),
    'HG-Q3': ('界面方案确认', '完整产品与界面定义是否具备进入原型交互设计的条件？', '界面方案确认', '请确认界面方案。'),
    'HG-Q4': ('原型交互确认', '实际原型是否准确表达已接受定义，核心旅程是否可走通？', '原型交互确认', '请确认原型交互。'),
}


def _require(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def _labels(records: Mapping) -> list:
    return [qualified(str(v.get('human_label', k)), v.get('provenance_refs', [])) for k, v in records.items()]


def material_view(candidate: Mapping, gate_id: str) -> dict:
    """No Host fields or caller-supplied summaries enter this projection model."""
    _require(gate_id in MATURITY, 'FORMAL_PROJECTION_GATE_INVALID')
    row = assessed_narrative(candidate)
    assumptions = [deepcopy(r.get('record', r)) for r in candidate.get('assumptions', [])]
    if gate_id == 'HG-Q1':
        return {
            'goal': candidate['intent']['summary'], 'scope': list(candidate['scope']['included']),
            'core_actors': _labels(candidate.get('roles', {})), 'core_tasks': _labels(candidate.get('actions', {})),
            'major_constraints': deepcopy(candidate.get('constraints', [])), 'working_assumptions': assumptions,
            'major_intent': deepcopy(candidate.get('major_intent', [])),
            'human_decision_gaps': [deepcopy(x) for x in candidate.get('human_attention', []) if not x.get('machine_resolvable', False)],
            'product_authorship': 'Agent proposes; Human steers', 'agent_assistance': {},
            'product_narrative': q2_projection(candidate)['executive_summary'],
        }
    if gate_id == 'HG-Q2':
        p = q2_projection(candidate)
        counts = reconciliation(candidate).get('category_counts', {})
        return {
            'direction_summary': p['executive_summary'],
            'accepted_product_semantics': [{'title': x['title'], 'statements': deepcopy(x['statements'])} for x in p['sections']],
            # R6 execution metadata stays in trace anchors, not Product fact prose.
            'prototype_evidence': {'role': '帮助理解方向的支持证据，不是规格或产品权威'},
            'prototype_variation': {
                'solution_variation_count': qualified(counts.get('SOLUTION_VARIATION', 0), row['claims']),
                'prototype_only_count': qualified(counts.get('PROTOTYPE_ONLY', 0), row['claims']),
                'implementation_detail_count': qualified(counts.get('IMPLEMENTATION_DETAIL_ONLY', 0), row['claims']),
                'notice': '这些选择不会随 Q2 接受而成为 Product Authority。',
            },
            'working_assumptions': assumptions, 'review_topics': [],
            'product_authorship': 'Agent proposes; Human steers', 'agent_assistance': {},
        }
    p = q3_projection(candidate)
    result = {key: deepcopy(p.get(key, [])) for key in (
        'users_and_responsibilities', 'major_areas', 'main_journeys', 'key_business_behavior',
        'states_and_exceptions', 'permissions_and_data_scope', 'major_unresolved_concerns')}
    result.update(product_goal=p['product_goal'], working_assumptions=assumptions,
                  remaining_human_decisions=[], prototype_variations=qualified(reconciliation(candidate).get('category_counts', {}), row['claims']))
    return result


def projection_authority(candidate: Mapping, gate_id: str) -> dict:
    candidate = validate_candidate_artifact(candidate)
    _require((candidate['maturity'] == MATURITY.get(gate_id) or (gate_id in {'HG-Q1','HG-Q2'} and candidate['maturity'] in {'INTENT_ACCEPTED','DIRECTION_ACCEPTED','FULL_PRODUCT_CANDIDATE'})), 'FORMAL_PROJECTION_MATURITY_MISMATCH')
    rows = [r for r in candidate['traceability_refs'] if r.get('ref_type') == 'MATERIAL_PRODUCT_PROJECTION']
    claims = [{
        'candidate_id': candidate['candidate_id'], 'candidate_version': r['candidate_version'],
        'delta_id': r['delta_id'], 'claim_id': c['claim_id'], 'claim_hash': c['claim_hash'],
        'basis_type': c['basis_type'], 'basis_refs_hash': content_hash(c['basis_refs']),
        'support_assessment_ref': deepcopy(c['support_assessment_ref']),
    } for r in rows for c in r['claims']]
    result = {
        'candidate_ref': {k: candidate[k] for k in ('candidate_id', 'candidate_version', 'candidate_hash')},
        'gate_id': gate_id, 'assessed_state_hash': content_hash(rows),
        'material_claim_refs': claims, 'material_model_hash': content_hash(material_view(candidate, gate_id)),
    }
    result['projection_id'] = 'ASSESSED_PROJECTION::' + content_hash(result)
    result['closure_hash'] = content_hash(result)
    return result


def render_view(model: Mapping, gate_id: str, presentation: Mapping) -> dict:
    _require(isinstance(presentation, Mapping) and set(presentation) == {'style', 'section_order'}, 'FORMAL_PRESENTATION_FIELDS_INVALID')
    style, order = presentation['style'], presentation['section_order']
    _require(style in {'standard', 'compact'}, 'FORMAL_PRESENTATION_STYLE_INVALID')
    _require(isinstance(order, list) and len(order) == len(set(order)) and set(order) == set(model), 'FORMAL_PRESENTATION_ORDER_INVALID')
    heading = HEADINGS[gate_id]
    view = {'title': heading[0 if style == 'standard' else 2], 'decision_question': heading[1 if style == 'standard' else 3]}
    # Compact formatting changes bytes, but retains every source-owned value and
    # inference/assumption qualification. No free-form heading or summary input.
    def formatted(value: Any) -> Any:
        if isinstance(value, str) and style == 'compact':
            return value.replace('；', '；\n')
        if isinstance(value, list): return [formatted(x) for x in value]
        if isinstance(value, dict): return {k: formatted(v) for k, v in value.items()}
        return deepcopy(value)
    view.update((key, formatted(model[key])) for key in order)
    return view


def _packet_model(packet, candidate):
    model = material_view(candidate, packet['gate_id'])
    if packet['gate_id'] == 'HG-Q4':
        prototype = packet.get('trace_anchors', {}).get('prototype_review', {})
        model['prototype_expression'] = {key: deepcopy(prototype.get(key)) for key in
            ('artifact_id', 'content_hash', 'preview_ref', 'q3_decision_hash', 'assessment_hash',
             'known_assumptions', 'material_deviations')}
    return model


def bind_formal_projection(packet: Mapping, candidate: Mapping, *, style: str = 'standard', section_order: list = None) -> dict:
    from aipe_vnext_m2.gates.contracts import bind_packet
    result = deepcopy(dict(packet))
    gate_id = result['gate_id']; model = _packet_model(result, candidate)
    presentation = {'style': style, 'section_order': list(model) if section_order is None else section_order}
    result['product_projection'] = projection_authority(candidate, gate_id)
    result['presentation'] = deepcopy(presentation)
    result['human_review'] = render_view(model, gate_id, presentation)
    return bind_packet(result)


def validate_formal_projection(packet: Mapping, candidate: Mapping) -> None:
    allowed = {'schema_version', 'packet_id', 'gate_id', 'review_purpose', 'mode', 'lifecycle', 'activation_state',
               'real_human_acceptance', 'authority_class', 'candidate_ref', 'candidate_maturity', 'review_artifact_refs',
               'prototype_refs', 'decision_refs', 'attention_refs', 'readiness', 'transition_allowed', 'blocking_reasons',
               'trace_anchors', 'human_review', 'effects', 'packet_hash', 'product_projection', 'presentation'}
    _require(set(packet) <= allowed, 'FORMAL_PROJECTION_UNKNOWN_PACKET_FIELD')
    _require(packet.get('product_projection') == projection_authority(candidate, packet.get('gate_id')), 'FORMAL_PRODUCT_AUTHORITY_CLOSURE_MISMATCH')
    _require(packet.get('trace_anchors', {}).get('material_product_projection') == trace(candidate), 'FORMAL_MATERIAL_TRACE_MISMATCH')
    model = _packet_model(packet, candidate)
    _require(packet.get('human_review') == render_view(model, packet['gate_id'], packet.get('presentation')), 'UNASSESSED_FORMAL_PRODUCT_PROJECTION')


def render_formal_packet(packet: Mapping, candidate: Mapping, *, style: str = 'compact', section_order: list = None) -> dict:
    """Re-render an existing valid projection without issuing new Product meaning."""
    from aipe_vnext_m2.gates.contracts import validate_packet_integrity
    _require(validate_packet_integrity(packet), 'FORMAL_PACKET_INTEGRITY_INVALID')
    validate_formal_projection(packet, candidate)
    return bind_formal_projection(packet, candidate, style=style, section_order=section_order)


def verify_committed_projection_source(repository: Any, candidate: Mapping) -> None:
    """Resolve committed support records; do not replay R2 or semantic assessment."""
    for row in candidate['traceability_refs']:
        if row.get('ref_type') != 'MATERIAL_PRODUCT_PROJECTION': continue
        version = repository.read(candidate['candidate_id'], row['candidate_version'])
        delta = repository.load_delta(candidate['candidate_id'], row['delta_id'])
        _require(version['committed_delta_id'] == row['delta_id'] and delta['narrative_context'] == row['context']
                 and delta.get('claim_provenance', []) == row['claims'],
                 'FORMAL_PROJECTION_COMMITTED_SOURCE_MISMATCH')
        ref = row['support_assessment_ref']
        _require(ref == delta['narrative_support_ref'], 'FORMAL_PROJECTION_SUPPORT_REFERENCE_MISMATCH')
        record = repository._read_json(repository.root / '.support' / (ref['sha256'] + '.json'))
        _require(content_hash(record) == ref['sha256'] and record['authority_class'] == 'NON_AUTHORITATIVE_AGENT_OUTPUT', 'FORMAL_PROJECTION_SUPPORT_INTEGRITY_INVALID')
