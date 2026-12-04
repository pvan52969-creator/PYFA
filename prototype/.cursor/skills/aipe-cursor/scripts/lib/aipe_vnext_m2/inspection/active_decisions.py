"""Durable Decision V1 derived snapshot; never a writer or execution capability."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from .runtime import RuntimeAuthorityInspection, inspect_runtime_authority
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.durable_decision import (
    EVENT_VERSION, DecisionContractRejected, _validate_schema, project_ref,
    require, validate_relations,
)


@dataclass(frozen=True)
class ActiveDecisionView:
    """Immutable, detached JSON projection. It conveys no execution permission."""
    payload_json: str

    def to_dict(self) -> dict[str, Any]:
        return json.loads(self.payload_json)


def _applicability(scope: dict, candidate: dict, context: dict | None) -> dict:
    kind = scope['scope_type']
    if kind == 'PROJECT':
        return {'status': 'APPLICABLE', 'basis': 'EXACT_PROJECT_IDENTITY'}
    if kind == 'ARTIFACT':
        return {'status': 'APPLICABLE' if scope['candidate_ref'] == candidate else 'NOT_APPLICABLE',
                'basis': 'EXACT_PRODUCT_CANDIDATE_ID_VERSION_HASH'}
    if context is None:
        return {'status': 'ACTIVE_BUT_APPLICABILITY_UNRESOLVED',
                'basis': 'EXPLICIT_VERIFIED_REVIEW_CONTEXT_REQUIRED'}
    return {'status': 'APPLICABLE' if all(scope[k] == context[k] for k in
            ('gate_id', 'source_gate_revision', 'candidate_ref')) else 'NOT_APPLICABLE',
            'basis': 'EXPLICIT_RETAINED_REVIEW_CONTEXT', 'context_id': context['context_id']}


def derive_active_decisions(inspection: RuntimeAuthorityInspection, *,
                            review_context_id: str | None = None) -> ActiveDecisionView:
    """Project an inspection snapshot, not caller JSON as fresh authority.

    An explicit context selects a verified retained review, never a generic
    current Gate. Without it, ARTIFACT uses the inspected current Candidate and
    GATE applicability stays unresolved. Cached snapshots are historical views.
    """
    if not isinstance(inspection, RuntimeAuthorityInspection):
        raise TypeError('RuntimeAuthorityInspection required')
    inspected = inspection.to_dict()
    result = {'schema_version': 'AIPE_ACTIVE_DECISION_VIEW_V1',
              'authority_class': 'DERIVED_READ_ONLY_VIEW', 'status': 'UNRESOLVED',
              'identity': inspected.get('identity', {}),
              'input_manifest_hash': inspected.get('input_manifest_hash'),
              'active_decisions': [], 'historical_decisions': [], 'unresolved_decisions': [],
              'lineage': [], 'diagnostics': [], 'authority_refs': [],
              'applicability_context': {'review_context_id': review_context_id},
              'execution_continuability': inspected.get('execution_continuability', 'UNKNOWN'),
              'runtime_capabilities': inspected.get('runtime_capabilities', {}),
              'limitations': ['NOT_EXECUTION_AUTHORIZATION', 'NO_GENERIC_GATE_CURRENT_VIEW',
                             'NO_CROSS_SCOPE_PARTIAL_SUPERSESSION',
                             'NO_NATURAL_LANGUAGE_CONFLICT_INFERENCE']}
    facts = inspected.get('durable_decision_facts', [])
    events = []
    try:
        require(inspected.get('schema_version') == 'AIPE_RUNTIME_AUTHORITY_INSPECTION_V1',
                'UNSUPPORTED_INSPECTION')
        require(inspected.get('authority_data_integrity') == 'COMPLETE' and
                inspected.get('transaction_completeness') == 'COMPLETE',
                'AUTHORITY_INSPECTION_NOT_COMPLETE')
        require('durable_decision_facts' in inspected and 'retained_review_contexts' in inspected,
                'INSPECTION_DECISION_SNAPSHOT_REQUIRED')
        project = project_ref(inspected['identity'])
        sources = {s['ref']: s for s in inspected['sources']}
        transactions = {t['ref']: t for t in inspected['transactions']}
        contexts = inspected['retained_review_contexts']
        require(len(contexts) == len(transactions) and
                {c['receipt_ref'] for c in contexts} == set(transactions),
                'INSPECTION_CONTEXT_COVERAGE_MISMATCH')
        selected = [c['context'] for c in contexts if c['context']['context_id'] == review_context_id]
        require(review_context_id is None or (bool(selected) and all(c == selected[0] for c in selected)), 'REVIEW_CONTEXT_NOT_VERIFIED')
        context = selected[0] if review_context_id is not None else None
        candidate = context['candidate_ref'] if context else inspected['identity']['candidate']
        result['applicability_context'].update(candidate_ref=candidate,
            basis='EXPLICIT_RETAINED_REVIEW' if context else 'INSPECTED_CURRENT_CANDIDATE')
        seen_refs = set()
        for fact in sorted(facts, key=lambda f: f['receipt_ref']):
            ref, event = fact['receipt_ref'], fact['event']
            require(ref not in seen_refs, 'DUPLICATE_RECEIPT_FACT')
            seen_refs.add(ref)
            require(transactions[ref]['status'] == 'COMPLETE' and
                    transactions[ref]['persisted_status'] == 'APPLIED' and
                    sources[ref]['source_type'] == 'HUMAN_DECISION' and
                    sources[ref]['validation_status'] == 'COMPLETE', 'UNCLOSED_DECISION_AUTHORITY')
            _validate_schema(EVENT_VERSION, event)
            require(event['scope']['project_ref'] == event['source_human_authority']['project_ref'] == project,
                    'CROSS_PROJECT_DECISION')
            require(event['source_human_authority']['candidate_ref']['candidate_id'] == project['candidate_id'],
                    'INCONSISTENT_CANDIDATE_IDENTITY')
            require('candidate_ref' not in event['scope'] or
                    event['scope']['candidate_ref']['candidate_id'] == project['candidate_id'],
                    'INCONSISTENT_SCOPE_CANDIDATE_IDENTITY')
            require(str(Path(inspected['identity']['workspace']) /
                        event['source_human_authority']['receipt_ref']) == ref,
                    'INSPECTION_RECEIPT_REF_MISMATCH')
            require(event['event_hash'] == canonical_hash({k:v for k,v in event.items() if k != 'event_hash'}),
                    'EVENT_HASH_MISMATCH')
            require(event['decision_hash'] == canonical_hash({k:event[k] for k in
                    ('decision_id', 'decision_type', 'decision_payload', 'scope')}), 'DECISION_HASH_MISMATCH')
            events.append(event)
            result['authority_refs'].append(sources[ref])
        validate_relations(events)
        nodes = {e['decision_id']: e for e in events if e['relation']['operation'] != 'REAFFIRM'}
        successors = {e['relation']['supersedes_decision_id']: e['decision_id'] for e in events
                      if e['relation']['operation'] == 'SUPERSEDE'}
        reaffirmations = {}
        for event in events:
            if event['relation']['operation'] == 'REAFFIRM':
                ident = event['decision_id']
                if ident in successors:
                    # Candidate versions and same-Gate revisions are existing
                    # structural order evidence, never timestamps or filenames.
                    old = event['source_human_authority']
                    new = nodes[successors[ident]]['source_human_authority']
                    before = old['candidate_ref']['candidate_version'] < new['candidate_ref']['candidate_version']
                    before = before or (old['candidate_ref'] == new['candidate_ref'] and
                        old['gate_id'] == new['gate_id'] and old['source_gate_revision'] < new['source_gate_revision'])
                    require(before, 'REAFFIRM_SUPERSEDED_OR_ORDER_UNRESOLVED')
                reaffirmations.setdefault(ident, []).append(event)
        for ident, event in sorted(nodes.items()):
            evidence = sorted(reaffirmations.get(ident, []), key=lambda e: e['event_hash'])
            ancestors = []
            current = event
            while current['relation']['operation'] == 'SUPERSEDE':
                predecessor = current['relation']['supersedes_decision_id']
                ancestors.append(predecessor)
                current = nodes[predecessor]
            row = {**event, 'status': 'SUPERSEDED' if ident in successors else 'ACTIVE',
                   'history_status': 'HISTORICAL' if ident in successors else None,
                   'lineage': {'ancestor_decision_ids': list(reversed(ancestors)),
                               'superseded_by': successors.get(ident),
                               'reaffirmations': [{'status': 'REAFFIRMED', **e} for e in evidence]},
                   'source_refs': [event['source_human_authority']['receipt_ref']] +
                                  [e['source_human_authority']['receipt_ref'] for e in evidence],
                   'applicability': (_applicability(event['scope'], candidate, context) if ident not in successors
                                     else {'status': 'NOT_APPLICABLE', 'basis': 'SUPERSEDED'})}
            if event['decision_type'] in {'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'}:
                result.setdefault('historical_governance_decisions' if ident in successors else 'governance_decisions',[]).append(row)
            else:
                result['historical_decisions' if ident in successors else 'active_decisions'].append(row)
        result['lineage'] = sorted([{'decision_id': e['decision_id'], 'event_hash': e['event_hash'],
                                    'relation': e['relation'], 'source_human_authority': e['source_human_authority']}
                                   for e in events], key=lambda e: e['event_hash'])
        result['status'] = 'COMPLETE'
    except (DecisionContractRejected, KeyError, TypeError, ValueError) as exc:
        # Conservative whole-snapshot failure: no disconnected decision is
        # promoted while authority completeness or graph validity is uncertain.
        result['active_decisions'] = []
        result['historical_decisions'] = []
        result['diagnostics'] = [{'code': str(exc), 'status': 'UNRESOLVED'}]
        result['unresolved_decisions'] = sorted([
            {'decision_id': f.get('event', {}).get('decision_id'), 'receipt_ref': f.get('receipt_ref'),
             'status': 'UNRESOLVED', 'reason': str(exc)} for f in facts],
            key=lambda f: (str(f['decision_id']), str(f['receipt_ref'])))
        result['inspection_diagnostics'] = inspected.get('diagnostics', [])
    return ActiveDecisionView(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def read_active_decisions(*, workspace_root: Path, candidate_id: str,
                          production_binding: Any, review_context_id: str | None = None,
                          runtime: Any = None) -> ActiveDecisionView:
    """Fresh read-only production entry; all authority location belongs to inspection."""
    inspection = inspect_runtime_authority(workspace_root=workspace_root, candidate_id=candidate_id,
        production_binding=production_binding, runtime=runtime)
    return derive_active_decisions(inspection, review_context_id=review_context_id)
