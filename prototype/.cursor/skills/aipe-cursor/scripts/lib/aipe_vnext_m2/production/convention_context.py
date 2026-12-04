"""Read-only Convention inheritance from one Learning view at assembly time."""
from dataclasses import dataclass
import json

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.knowledge.learnings import (
    CONFIDENCE, PRECEDENCE, ProjectLearningView, require, wire,
)
from .learning_context import LearningContextProjection, learning_inputs, project_learning_context

CONSUMERS = {'REQUIREMENT', 'IMPLEMENTATION', 'VALIDATION'}


@dataclass(frozen=True)
class ConventionContextProjection:
    payload_json: str

    def to_dict(self):
        return json.loads(self.payload_json)


def resolve_conventions(view, *, execution_context, higher_authority=(), minimum_confidence='MEDIUM'):
    """Inputs belong to the runtime assembler, never transcript or model guesses.

    Reserved authority targets must resolve. Other explicit structured keys are
    advisory targets, permitting exact conflict checks without a policy DSL.
    """
    require(isinstance(view, ProjectLearningView), 'PROJECT_LEARNING_VIEW_REQUIRED')
    require(minimum_confidence in {'MEDIUM', 'HIGH'}, 'UNSAFE_CONFIDENCE_FLOOR')
    context = json.loads(wire(execution_context))
    require(context['consumer'] in CONSUMERS, 'UNKNOWN_CONVENTION_CONSUMER')
    source = view.to_dict()
    diagnostics, excluded, eligible = list(source['diagnostics']), [], []
    claims = {}
    for claim in higher_authority:
        require(claim['authority'] in PRECEDENCE[:3], 'INVALID_HIGHER_AUTHORITY')
        claims.setdefault(claim['key'], []).append(claim)
    for row in source['learnings']:
        if row['learning_type'] != 'CONVENTION':
            continue
        reasons = []
        if row['status'] != 'ACTIVE':
            reasons.append(row['status'])
        if row['freshness'] != 'FRESH':
            reasons.append(row['freshness'])
        if CONFIDENCE[row['confidence']] < CONFIDENCE[minimum_confidence]:
            reasons.append('LOW_CONFIDENCE')
        scope = row['scope']
        if scope['project_ref'] != context['project_ref'] or source['project_ref'] != context['project_ref']:
            reasons.append('PROJECT_NOT_APPLICABLE')
        target = {'project_ref': context['project_ref']}
        if scope['scope_type'] == 'ARTIFACT':
            target = {k: scope[k] for k in ('artifact_type', 'artifact_ref') if k in scope}
            if 'artifact_type' not in scope:
                reasons.append('ARTIFACT_TYPE_REQUIRED_FOR_INHERITANCE')
            elif target not in context.get('applicable_artifacts', []):
                reasons.append('ARTIFACT_NOT_APPLICABLE')
        elif scope['scope_type'] == 'GATE':
            gate = context.get('gate') or {}
            target = gate
            if (scope['gate_id'] != gate.get('gate_id') or
                    ('revision' in scope and scope['revision'] != gate.get('revision'))):
                reasons.append('GATE_NOT_APPLICABLE')
        tags = row.get('convention', {}).get('applies_to', ['ALL'])
        if 'ALL' not in tags and context['consumer'] not in tags:
            reasons.append('CONSUMER_NOT_APPLICABLE')
        claim = row.get('claim')
        if claim:
            matches = claims.get(claim['key'], [])
            if not matches and claim['key'].split(':', 1)[0] in {'requirement', 'decision', 'runtime'}:
                reasons.append('CLAIM_TARGET_UNRESOLVED')
            conflicts = [c for c in matches if c['value'] != claim['value']]
            if conflicts:
                winner = min(conflicts, key=lambda c: (PRECEDENCE.index(c['authority']), c['ref']))
                reasons.append('HIGHER_AUTHORITY_CONFLICT')
                diagnostics.append({'code': 'HIGHER_AUTHORITY_CONFLICT', 'convention_id': row['learning_id'],
                    'winner': winner['authority'], 'authority_ref': winner['ref'], 'target': claim['key']})
        if reasons:
            excluded.append({'convention_id': row['learning_id'], 'reasons': sorted(set(reasons))})
        else:
            eligible.append((row, target, tags))
    groups = {}
    for row, _, _ in eligible:
        if row.get('claim'):
            groups.setdefault(row['claim']['key'], []).append(row)
    conflicts = {key for key, rows in groups.items() if len({r['claim']['value'] for r in rows}) > 1}
    selected = []
    for row, target, tags in eligible:
        ident, claim = row['learning_id'], row.get('claim')
        if claim and claim['key'] in conflicts:
            excluded.append({'convention_id': ident, 'reasons': ['CONVENTION_CONFLICT']})
            diagnostics.append({'code': 'CONVENTION_CONFLICT', 'convention_id': ident, 'target': claim['key'],
                                'conflicting_ids': sorted(r['learning_id'] for r in groups[claim['key']])})
            continue
        if not claim:
            diagnostics.append({'code': 'PROSE_CONFLICT_NOT_SEMANTICALLY_EVALUATED', 'convention_id': ident})
        selected.append({k: row[k] for k in ('content', 'scope', 'confidence', 'freshness')} | {
            'convention_id': ident, 'applicable_target': target, 'applies_to': tags,
            'source_refs': row['source']['refs'], 'claim': claim, 'advisory': True,
            'execution_authorization': False, 'signal': 'KNOWN_PROJECT_CONVENTION'})
    return ConventionContextProjection(wire({
        'schema_version': 'AIPE_CONVENTION_CONTEXT_V1', 'authority_class': 'ADVISORY_PROJECT_KNOWLEDGE',
        'advisory': True, 'execution_authorization': False, 'precedence': list(PRECEDENCE),
        'consumer': context['consumer'], 'execution_context': context,
        'conventions': selected if source['status'] == 'COMPLETE' else [],
        'excluded': excluded, 'diagnostics': diagnostics, 'source_view_hash': canonical_hash(source),
        'instructions': [
            'KNOWN_PROJECT_CONVENTION is an applicable project reference: do not repeat the same Human '
            'question unless stale, conflicting, authority/scope changed, or Human explicitly reopens it.',
            'Convention never changes or accepts Requirements, grants execution authority, fails Validation, '
            'creates Corrective actions, or becomes a Durable Decision. Formal requirements/contracts/test '
            'evidence remain the basis of Validation failure.',
            'Prose conflicts are not semantically evaluated; defer to higher authority. Reassemble before execution.'],
    }))


def assemble_knowledge_context(runtime, decision_context, *, consumer='REQUIREMENT',
                               applicable_artifacts=(), minimum_confidence='MEDIUM'):
    """One read supplies both projections; consumers do not scan any Store."""
    store, view, higher, candidate_ref = learning_inputs(runtime, decision_context)
    # Only a currently OPEN, owner-validated formal binding supplies a Gate/revision.
    # A next-review label, last accepted Gate or old snapshot is not a current Gate.
    from .progression import active_gate
    gate_record = active_gate(runtime)
    gate = ({'gate_id': gate_record['gate_id'], 'revision': gate_record['revision']}
            if gate_record else None)
    binding_hash = runtime.production_binding.binding_hash
    learning, convention = project_knowledge_context(store, view, higher, candidate_ref,
        binding_hash, gate, consumer=consumer,
        applicable_artifacts=applicable_artifacts, minimum_confidence=minimum_confidence)
    # Bind conflict filtering to the exact Decision Context supplied above. These
    # are read-only provenance digests, never execution/control authority.
    inputs = {'project_ref': store.project, 'candidate_ref': candidate_ref,
              'binding_hash': binding_hash, 'gate': gate,
              'decision_context_hash': canonical_hash(decision_context)}
    return (LearningContextProjection(wire({**learning.to_dict(), 'assembly_inputs': inputs})),
            ConventionContextProjection(wire({**convention.to_dict(), 'assembly_inputs': inputs})))


def project_knowledge_context(store, view, higher, candidate_ref, binding_hash, gate, *,
                              consumer='REQUIREMENT', applicable_artifacts=(),
                              minimum_confidence='MEDIUM'):
    """Shared projection for live assembly and freshly inspected advisory bootstrap."""
    higher = list(higher)
    artifacts = []
    for artifact in applicable_artifacts:
        require(isinstance(artifact, dict) and set(artifact) == {'artifact_type', 'artifact_ref'}
                and isinstance(artifact['artifact_type'], str) and bool(artifact['artifact_type'].strip()),
                'INVALID_EXECUTION_ARTIFACT')
        store._ref(artifact['artifact_ref'])
        require(store._ref_status(artifact['artifact_ref']) is None, 'EXECUTION_ARTIFACT_NOT_CURRENT')
        artifacts.append(artifact)
    context = {'project_ref': store.project, 'candidate_ref': candidate_ref,
               'binding_hash': binding_hash, 'gate': gate,
               'applicable_artifacts': sorted(artifacts, key=wire), 'consumer': consumer}
    runtime_values = {'binding_hash': context['binding_hash'], **candidate_ref}
    if gate:
        runtime_values.update(gate)
    higher.extend({'authority': 'FORMAL_RUNTIME_AUTHORITY', 'key': 'runtime:/' + key,
                   'value': str(value), 'ref': 'runtime:' + canonical_hash(context) + '/' + key}
                  for key, value in runtime_values.items())
    convention = resolve_conventions(view, execution_context=context, higher_authority=higher,
                                    minimum_confidence=minimum_confidence)
    inherited = convention.to_dict()['conventions']
    higher.extend({'authority': 'PROJECT_CONVENTION', 'ref': row['convention_id'], **row['claim']}
                  for row in inherited if row['claim'])
    learning = project_learning_context(view, higher_authority=higher,
        minimum_confidence=minimum_confidence, exclude_types={'CONVENTION'})
    return learning, convention
