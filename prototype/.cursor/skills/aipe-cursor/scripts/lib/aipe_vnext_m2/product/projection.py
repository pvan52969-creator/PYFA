"""Deterministic formal projections of committed, assessed Product narrative."""
from copy import deepcopy
from .contracts import content_hash


def assessed_narrative(candidate):
    rows = [r for r in candidate.get('traceability_refs', []) if r.get('ref_type') == 'MATERIAL_PRODUCT_PROJECTION']
    if not rows:
        raise ValueError('ASSESSED_PRODUCT_NARRATIVE_REQUIRED')
    row = max(rows, key=lambda r: r['candidate_version'])
    if not row.get('support_assessment_ref'):
        raise ValueError('NARRATIVE_SUPPORT_ASSESSMENT_MISSING')
    return deepcopy(row)


def qualified(value, claims):
    """Conservatively label mixed-basis prose; never promote provisional text."""
    bases = {c['basis_type'] for c in claims}
    labels = []
    if 'AGENT_INFERENCE' in bases:
        labels.append('含 Agent 推断，非权威')
    if 'WORKING_ASSUMPTION' in bases:
        labels.append('含工作假设，暂定、非权威')
    prefix = '【' + '；'.join(labels) + '】' if labels else ''
    if isinstance(value, str):
        return prefix + value
    if isinstance(value, list):
        return [qualified(item, claims) for item in value]
    if isinstance(value, dict):
        return {k: qualified(v, claims) for k, v in value.items()}
    return deepcopy(value)


def trace(candidate):
    row = assessed_narrative(candidate)
    return {k: deepcopy(row[k]) for k in ('ref_id', 'delta_id', 'support_assessment_ref', 'claims')}


def q2_projection(candidate):
    row = assessed_narrative(candidate)
    projection = {
        'executive_summary': qualified(row['context']['rationale_summary'], row['claims']),
        'sections': [
            {'section_id': 'S1_PRODUCT_DIRECTION', 'title': '产品方向', 'statements': []},
            {'section_id': 'S2_ACCEPTED_BOUNDARIES', 'title': '已接受边界', 'statements': []},
        ],
        'authority_trace': trace(candidate),
    }
    projection['projection_hash'] = content_hash(projection)
    return projection


def q3_projection(candidate):
    row = assessed_narrative(candidate)
    projection = qualified(row['context'].get('human_projection', {}), row['claims'])
    projection.setdefault('key_business_behavior', [qualified(row['context']['rationale_summary'], row['claims'])])
    projection.setdefault('projection_id', row['ref_id'])
    projection.setdefault('product_goal', candidate['intent']['summary'])
    projection.setdefault('major_areas', list(candidate['scope']['included']))
    return projection


def reconciliation(candidate):
    return deepcopy(assessed_narrative(candidate)['context'].get('reconciliation', {'entries': [], 'category_counts': {}}))
