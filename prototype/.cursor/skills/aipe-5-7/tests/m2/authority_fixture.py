"""Offline captured assessment fixtures. Never imported by production modules."""
from copy import deepcopy
import json
from pathlib import Path

from aipe_vnext_m2.product.contracts import content_hash
from aipe_vnext_m2.product.provenance import NON_AUTHORITATIVE, material_operations, selected_material
from aipe_vnext_m2.production.host_contract import HOST_CONTRACT_VERSION
from aipe_vnext_m2.production.support import source_reference

TREE = Path(__file__).resolve().parents[2]


def real_fixture():
    value = json.loads((TREE / 'tests/fixtures/native-authority-context.json').read_text())
    value['goal']['source']['source_path'] = str(TREE / 'tests/fixtures' / value['goal']['source']['source_path'])
    return value


class CapturedSupportHost:
    """A fixed reviewed operation corpus, not an automatic semantic classifier.

    The oracle sees exact complete material, sources and the proposal metadata.
    Unknown or mutated content returns non-support; tests do not tell R2 what
    verdict to produce. New semantic work requires a real upstream review.
    """
    def __init__(self, proposal, rows, *, mutate=None, review_mutate=None):
        self.proposal = deepcopy(proposal)
        self.rows = deepcopy(rows)
        self.mutate = mutate
        self.review_mutate = review_mutate
        self.requests = []
        self.reviews = []
        self.response = None

    def __call__(self, request):
        self.requests.append(deepcopy(request))
        context = request['goal']['product_context']
        units = {u['ref_id']: source_reference(u) for u in context['source_units']}
        proposal = deepcopy(self.proposal)
        from aipe_vnext_m2.product.provenance import narrative_context
        materials = material_operations(request['candidate'], {**proposal, 'narrative_context': narrative_context(proposal), 'claim_provenance': [{'operation_target': r['target']} for r in self.rows]})
        claims = []
        for i, row in enumerate(self.rows):
            material = materials[row['target']]
            operation = material['operation']
            payload = operation.get('entity', operation.get('changes', material['before']))
            sources = [deepcopy(units[r['ref_id']]) for r in row.get('source_refs', payload.get('source_refs', [])) if r['ref_id'] in units]
            refs = list(sources)
            if row['basis_type'] in {'AGENT_INFERENCE', 'WORKING_ASSUMPTION'}:
                kind = 'INFERRED_DECISION' if row['basis_type'] == 'AGENT_INFERENCE' else 'WORKING_ASSUMPTION'
                record = {'ref_id': row.get('record_id', 'INFERENCE::CLAIM_%d' % i), 'ref_type': kind,
                          'statement': row.get('statement', payload.get('human_label', row['reason'])),
                          'premise_refs': [r['ref_id'] for r in sources] or ['GOAL::' + content_hash(context['goal'])],
                          'reasoning': row['reason'], 'scope': 'Provisional Product concept only; no actual authorization or shared identity established.',
                          'producer': 'CAPTURED_PRODUCT_REASONING_FIXTURE', 'authority_class': NON_AUTHORITATIVE}
                if kind == 'WORKING_ASSUMPTION':
                    record.update(unresolved_detail=row['reason'], reversible=True, review_trigger='Replace on source clarification or canonical Product decision.', impact='Revisit the concept before detailed implementation or access authorization.')
                refs.append(record)
            if row['basis_type'] == 'HUMAN_ACCEPTED_DECISION':
                refs.append(deepcopy(row['human_ref']))
            selectors = row.get('selectors', ['*'])
            claims.append({'claim_id': 'CLAIM::%d' % i, 'operation_target': row['target'],
                           'claim_selector': selectors, 'claim_hash': content_hash(selected_material(material, selectors)),
                           'operation_hash': content_hash(material), 'basis_type': row['basis_type'],
                           'basis_refs': refs, 'rationale': row['reason']})
        proposal['claim_provenance'] = claims
        if self.mutate:
            self.mutate(proposal)
        self.response = {'contract_version': HOST_CONTRACT_VERSION, 'proposal': proposal}
        return deepcopy(self.response)

    def assess_support(self, request):
        if request.get('review_kind') == 'PRODUCT_MEANING_DELTA':
            from aipe_vnext_m2.production.meaning_delta import presentation_only
            # Recorded presentation-only resume turn from the Q4 rejection fixture.
            expression = (presentation_only(request['raw_revision_input'])
                          or request['raw_revision_input'] == '重新设计原型的布局。')
            return {'request_hash': request['request_hash'], 'raw_revision_input': request['raw_revision_input'],
                'effects': [{'dimension':'PRESENTATION','target':'fixture_display','baseline_refs':{},
                    'before':None,'after':'fixture_display_revision','reason':'Synthetic recorded presentation control'}] if expression else [],
                'unresolved': [] if expression else ['Outside recorded fixture corpus']}
        if request.get('review_kind') == 'STAGE_COMPLETENESS':
            return {'request_hash':request['request_hash'], 'material_conflicts':[],
                'dimensions':{k:{'status':'PASS','definition_refs':['/intent/summary'],
                    'reason':'Captured synthetic completeness assessment; does not claim real product validation.'} for k in request['required_dimensions']}}
        self.reviews.append(deepcopy(request))
        reviewed = {row.get('material_hash', content_hash(row['material'])): row for row in self.rows}
        assessments = []
        for claim in request['delta']['claim_provenance']:
            row = reviewed.get(claim['operation_hash'])
            valid = row is not None and row['basis_type'] == claim['basis_type']
            assessments.append({'claim_id': claim['claim_id'],
                                'status': row['support_status'] if row is not None else 'NOT_DIRECTLY_SUPPORTED',
                                'basis_valid': valid, 'reason': row['reason'] if row else 'Exact material is outside the captured reviewed corpus; no support established.'})
        metadata = lambda p: {k: v for k, v in p.items() if k not in {'claim_provenance', 'additions', 'modifications', 'removals'}}
        output = {'assessments': assessments, 'context_consistent': metadata(request['proposal']) == metadata(self.proposal),
                  'context_reason': 'Compared full proposal metadata against captured reviewed context; unknown factual changes require new review.'}
        if 'narrative_context' in request['delta']:
            output['narrative'] = {'materiality': 'MATERIAL' if self.rows else 'PRESENTATION_ONLY', 'claim_ids': [c['claim_id'] for c in request['delta'].get('claim_provenance', [])], 'reason': 'Fixed reviewed metadata faithfully projects the captured assessed claims; unknown metadata is rejected.'}
        if self.review_mutate:
            self.review_mutate(output)
        return output
