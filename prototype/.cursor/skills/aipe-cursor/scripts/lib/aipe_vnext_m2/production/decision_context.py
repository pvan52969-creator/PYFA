"""Detached execution context derived only from an ActiveDecisionView."""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Mapping

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.inspection.active_decisions import ActiveDecisionView


def source_view_identity(view: ActiveDecisionView) -> dict:
    if not isinstance(view, ActiveDecisionView):
        raise TypeError('ActiveDecisionView required')
    value = view.to_dict()
    if value.get('schema_version') != 'AIPE_ACTIVE_DECISION_VIEW_V1':
        raise ValueError('UNSUPPORTED_ACTIVE_DECISION_VIEW')
    return {'view_hash': canonical_hash(value), 'identity': value['identity'],
            'input_manifest_hash': value['input_manifest_hash'],
            'applicability_context': value['applicability_context']}


@dataclass(frozen=True)
class DecisionContext:
    """Immutable value, not live authority. to_dict returns a detached wire copy."""
    payload_json: str

    def to_dict(self) -> dict[str, Any]:
        return json.loads(self.payload_json)

    def freshness_against(self, fresh_view: ActiveDecisionView) -> str:
        """Caller supplies a fresh Reader view; no I/O or automatic refresh here."""
        return ('MATCHES_SUPPLIED_VIEW' if self.to_dict()['source_view_identity'] ==
                source_view_identity(fresh_view) else 'STALE')


def _lineage(row: dict) -> dict:
    lineage = row['lineage']
    return {'ancestor_decision_ids': lineage['ancestor_decision_ids'],
            'superseded_by': lineage['superseded_by'],
            'reaffirmations': [
                {'event_hash': event['event_hash'], 'status': event['status'],
                 'source_authority_ref': event['source_human_authority']}
                for event in lineage['reaffirmations']]}


def project_decision_context(view: ActiveDecisionView) -> DecisionContext:
    """Pure projection; no receipt parsing, graph adjudication or capability."""
    identity = source_view_identity(view)
    value = view.to_dict()
    result = {'schema_version': 'AIPE_DECISION_CONTEXT_V1',
              'authority_class': 'DERIVED_EXECUTION_CONTEXT',
              'status': value['status'],
              'applicable_active_decisions': [],
              'unresolved_decisions': value['unresolved_decisions'],
              'decision_lineage_refs': value['lineage'],
              'source_view_identity': identity,
              'diagnostics': value['diagnostics'],
              'inspection_diagnostics': value.get('inspection_diagnostics', []),
              'freshness': 'SNAPSHOT_ONLY_REQUIRES_FRESH_VIEW_COMPARISON',
              'limitations': value['limitations']}
    for row in value['active_decisions']:
        if row['decision_type'] in {'RISK_ACCEPTANCE','VALIDATION_RETRY_AUTHORIZATION'}:continue
        projected = {key: row[key] for key in
                     ('decision_id', 'decision_type', 'decision_payload', 'scope', 'applicability')}
        projected.update(source_authority_ref=row['source_human_authority'],
                         source_refs=row['source_refs'], lineage=_lineage(row))
        status = row['applicability']['status']
        if value['status'] == 'COMPLETE' and row['status'] == 'ACTIVE' and status == 'APPLICABLE':
            result['applicable_active_decisions'].append(projected)
        elif status != 'NOT_APPLICABLE' or value['status'] != 'COMPLETE':
            projected.update(status='UNRESOLVED', reason=row['applicability']['basis'])
            result['unresolved_decisions'].append(projected)
            result['diagnostics'].append({'code': status, 'decision_id': row['decision_id'],
                                          'reason': projected['reason'], 'status': 'UNRESOLVED'})
    return DecisionContext(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def current_decision_context(working_context: Mapping[str, Any]) -> DecisionContext:
    """Shared Requirement/Implementation/Validation accessor; never reads authority."""
    value = working_context['decision_context']
    if value.get('schema_version') != 'AIPE_DECISION_CONTEXT_V1':
        raise ValueError('UNSUPPORTED_DECISION_CONTEXT')
    return DecisionContext(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
