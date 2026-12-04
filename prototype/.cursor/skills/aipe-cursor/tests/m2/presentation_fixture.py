"""Fixed presentation-only statements used by legacy contract/lifecycle tests."""
_TEXT = {
    'Versioned non-authoritative Host proposal.',
    'Controlled Agent synthesis for full lifecycle proof.',
    'Controlled Agent Host produced trace-bound pre-Q1 synthesis.',
    'Contract-conforming non-authoritative proposal.',
}


def presentation_support(request):
    if request.get('review_kind') == 'STAGE_COMPLETENESS':
        return {'request_hash':request['request_hash'], 'material_conflicts':[],
            'dimensions':{k:{'status':'NOT_APPLICABLE','reason':'Synthetic contract plumbing fixture.',
                'business_basis':'No real product effectiveness is asserted by this contract fixture.'} for k in request['required_dimensions']}}
    context = request['delta']['narrative_context']
    valid = context.get('rationale_summary') in _TEXT and not any(context.get(k) for k in ('scope', 'human_projection', 'reconciliation'))
    return {'assessments': [], 'context_consistent': valid,
            'context_reason': 'Exact fixed test statement describes the output only; no Product fact is asserted.',
            'narrative': {'materiality': 'PRESENTATION_ONLY', 'claim_ids': [],
                          'reason': 'Known presentation wording with no factual Product meaning.'}}


def presentation_host(function):
    function.assess_support = presentation_support
    return function
