"""Immutable advisory projection. No mutation, execution grant or decision issuer."""
from __future__ import annotations

from dataclasses import dataclass
import json

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.knowledge.learnings import (
    CONFIDENCE, PRECEDENCE, ProjectLearningStore, ProjectLearningView, require, wire,
)


@dataclass(frozen=True)
class LearningContextProjection:
    payload_json: str

    def to_dict(self):
        return json.loads(self.payload_json)

    def freshness_against(self, view):
        return ('MATCHES_SUPPLIED_VIEW' if self.to_dict()['source_view_hash'] ==
                canonical_hash(view.to_dict()) else 'STALE')


def project_learning_context(view, *, applicability=None, higher_authority=(), minimum_confidence='MEDIUM', exclude_types=()):
    require(isinstance(view, ProjectLearningView), 'PROJECT_LEARNING_VIEW_REQUIRED')
    # LOW is inspectable, but this execution-context entry cannot lower the floor.
    require(minimum_confidence in {'MEDIUM', 'HIGH'}, 'UNSAFE_CONFIDENCE_FLOOR')
    source = view.to_dict()
    applicability = applicability or {}
    selected, excluded = [], []
    diagnostics = list(source['diagnostics'])
    claims = {}
    for claim in higher_authority:
        require(claim['authority'] in PRECEDENCE[:4], 'INVALID_HIGHER_AUTHORITY')
        claims.setdefault(claim['key'], []).append(claim)
    for row in source['learnings']:
        if row['learning_type'] in exclude_types:
            continue
        reasons = []
        if row['status'] != 'ACTIVE':
            reasons.append(row['status'])
        if row['freshness'] != 'FRESH':
            reasons.append(row['freshness'])
        if CONFIDENCE[row['confidence']] < CONFIDENCE[minimum_confidence]:
            reasons.append('LOW_CONFIDENCE')
        scope = row['scope']
        if scope['scope_type'] == 'ARTIFACT' and scope['artifact_ref'] not in applicability.get('artifact_refs', []):
            reasons.append('SCOPE_NOT_APPLICABLE')
        if scope['scope_type'] == 'GATE' and (scope['gate_id'] != applicability.get('gate_id') or
                ('revision' in scope and scope['revision'] != applicability.get('revision'))):
            reasons.append('SCOPE_NOT_APPLICABLE')
        claim = row.get('claim')
        if claim:
            matches = claims.get(claim['key'], [])
            if not matches:
                reasons.append('CLAIM_TARGET_UNRESOLVED')
            for higher in matches:
                if higher['value'] != claim['value']:
                    reasons.append('HIGHER_AUTHORITY_CONFLICT')
                    diagnostics.append({'code': 'HIGHER_AUTHORITY_CONFLICT',
                        'learning_id': row['learning_id'], 'winner': higher['authority'],
                        'authority_ref': higher['ref']})
        if reasons:
            excluded.append({'learning_id': row['learning_id'], 'reasons': sorted(set(reasons))})
            continue
        if not claim:
            diagnostics.append({'code': 'PROSE_CONFLICT_NOT_SEMANTICALLY_EVALUATED',
                                'learning_id': row['learning_id']})
        selected.append({k: row[k] for k in ('learning_id', 'learning_type', 'content', 'scope',
                                           'confidence', 'freshness')} | {
            'source_refs': row['source']['refs'], 'evidence_refs': row['evidence_refs'], 'advisory': True})
    value = {'schema_version': 'AIPE_LEARNING_CONTEXT_V1', 'authority_class': 'ADVISORY_PROJECT_KNOWLEDGE',
             'advisory': True, 'execution_authorization': False, 'precedence': list(PRECEDENCE),
             'instructions': ['Learnings never override Requirements, Human Approved Specs, Durable Decisions, '
                              'Formal Runtime Authority, Gates or Evidence. Conflicts defer to the owning authority. '
                              'Convention is advisory only; no automatic enforcement or authorization.'],
             'learnings': selected if source['status'] == 'COMPLETE' else [],
             'excluded': excluded, 'diagnostics': diagnostics, 'source_view_hash': canonical_hash(source),
             'freshness': 'SNAPSHOT_ONLY_REQUIRES_FRESH_VIEW_COMPARISON'}
    return LearningContextProjection(wire(value))


def _requirement_claims(value, pointer=''):
    # Exact pointers to existing product data, never invented semantic aliases.
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _requirement_claims(item, pointer + '/' + key.replace('~', '~0').replace('/', '~1'))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _requirement_claims(item, pointer + '/' + str(index))
    elif isinstance(value, str):
        yield {'authority': 'REQUIREMENT_OR_HUMAN_APPROVED_SPEC', 'ref': 'candidate' + pointer,
               'key': 'requirement:' + pointer, 'value': value}


def learning_inputs(runtime, decision_context):
    candidate = runtime.repository.read(runtime.candidate_id)
    candidate_ref = {key: candidate[key] for key in ('candidate_id', 'candidate_version', 'candidate_hash')}
    store = ProjectLearningStore(runtime.workspace, runtime.candidate_id)
    view = store.read_view(binding_hash=runtime.production_binding.binding_hash, candidate_ref=candidate_ref)
    from aipe_vnext_m2.product.contracts import ENTITY_COLLECTIONS
    product_fields = ('intent', 'scope', *ENTITY_COLLECTIONS.keys())
    higher = list(_requirement_claims({k: candidate[k] for k in product_fields if k in candidate}))
    for decision in decision_context['applicable_active_decisions']:
        higher.append({'authority': 'DURABLE_DECISION', 'ref': decision['decision_id'],
                       'key': 'decision:' + decision['decision_id'],
                       'value': decision['decision_payload']['statement']})
    return store, view, higher, candidate_ref


def assemble_learning_context(runtime, decision_context):
    _, view, higher, _ = learning_inputs(runtime, decision_context)
    return project_learning_context(view, higher_authority=higher)
