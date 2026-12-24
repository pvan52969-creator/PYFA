"""Non-authoritative completeness review through the existing support Host boundary."""
from copy import deepcopy
from aipe_vnext_m2.gates.contracts import canonical_hash

Q2_DIMENSIONS = ('features','core_capabilities','journeys','processes','role_boundaries',
    'business_rules','core_objects','state_concepts','data_concepts','integrations','exceptions')
Q3_DIMENSIONS = Q2_DIMENSIONS + ('complete_feature_list','object_relationships','key_attributes',
    'object_lifecycle','permissions','state_model','boundary_paths','product_data_requirements',
    'product_nfr','decision_assumption_trace','cross_feature_consistency','feature_object_journey_rule_state_permission',
    'page_view_list','page_purpose','target_role','entry','information_architecture','sections','components',
    'fields','actions','states','navigation','empty_states','error_states','permission_differences',
    'feature_refs','object_refs','rule_refs')


def assess_stage(runtime, host, gate_id, *, q2_effect=None):
    if gate_id not in {'HG-Q2','HG-Q3'}:
        return
    from .progression import WorkingContext
    reviewer = getattr(host, 'assess_support', None)
    if not callable(reviewer):
        raise ValueError('STAGE_COMPLETENESS_REVIEWER_REQUIRED')
    original_reviewer=reviewer
    def reviewer(actual_request):
        from .execution_admission import _stage_observation
        with _stage_observation(runtime,actual_request):
            return original_reviewer(actual_request)
    candidate = runtime.repository.read(runtime.candidate_id)
    dimensions = Q2_DIMENSIONS if gate_id == 'HG-Q2' else Q3_DIMENSIONS
    request = {'review_kind':'STAGE_COMPLETENESS', 'gate_id':gate_id,
        'candidate':candidate, 'working_context':WorkingContext(runtime).execution_snapshot(consumer='VALIDATION'),
        'required_dimensions':list(dimensions),
        'instruction':'Assess every dimension from actual committed definition. PASS requires exact definition refs; NOT_APPLICABLE requires a specific business basis. Empty lists or reference-only placeholders are not completion. Report material conflicts; do not create Product meaning.'}
    request['request_hash'] = canonical_hash(request)
    effect_ref = None
    if q2_effect is not None:
        from .q2_effect import Q2Operation, _require
        from .support import _record_path, validate_persisted_support_record
        owner, base = q2_effect
        prior = owner.observe_pipeline(base)[Q2Operation.READINESS.value]
        if prior['effect_state'] == 'COMPLETED_SUCCESS':
            original_request = owner.read_request(prior['identity'])
            _require(_request_semantics(original_request) == _request_semantics(request),
                     'Q2_READINESS_INPUT_STALE')
            request = original_request
        ref = {k: candidate[k] for k in ('candidate_id', 'candidate_version', 'candidate_hash')}
        _require(gate_id == 'HG-Q3' and candidate['maturity'] == 'FULL_PRODUCT_CANDIDATE', 'Q2_READINESS_COMMITTED_CANDIDATE_REQUIRED')
        identity = owner.downstream_identity(base, Q2Operation.READINESS, request, candidate_ref=ref, stage=gate_id)
        delta = runtime.repository.load_delta(candidate['candidate_id'], candidate['committed_delta_id'])
        digest = delta['narrative_support_ref']['sha256']
        record = runtime.repository._read_json(_record_path(runtime.repository_binding, digest))
        validate_persisted_support_record(record, digest)
        _require(record.get('q2_effect_ref') == identity['dependency'], 'Q2_READINESS_SUPPORT_COMMIT_MISMATCH')
        result, effect_ref = owner.assess(identity, reviewer, request,
            lambda value: _validate_result(request, value))
    else:
        result = reviewer(deepcopy(request))
        _validate_result(request, result)
    runtime.human_decision_port.require_no_pending_submission()
    runtime._lifecycle['definition_readiness'] = {'candidate_ref':{k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')},
        'gate_id':gate_id, 'request':request, 'result':result, 'assessment_hash':canonical_hash({'request':request,'result':result})}
    if effect_ref is not None:
        runtime._lifecycle['definition_readiness']['q2_effect_ref'] = effect_ref
    if gate_id == 'HG-Q3':
        # Reuse the accepted-stage support boundary; revision callers cannot swap it.
        runtime._prototype_meaning_host = host
    runtime._persist_formal_state()


def _request_semantics(request):
    """Ignore only derived reader fingerprints, never replace the stored input.

    Recording an effect changes Inspection's input manifest. Candidate, all
    Working/Decision facts, applicability and authority identities still match.
    """
    value = deepcopy(request)
    value.pop('request_hash')
    context = value['working_context']['decision_context']
    if context['status'] != 'COMPLETE' or context['unresolved_decisions']:
        raise ValueError('Q2_READINESS_DECISION_CONTEXT_UNRESOLVED')
    source = context['source_view_identity']
    source.pop('view_hash')
    source.pop('input_manifest_hash')
    return value


def _validate_result(request, result):
    candidate = request['candidate']
    dimensions = request['required_dimensions']
    if not isinstance(result, dict) or set(result) != {'request_hash','dimensions','material_conflicts'} or result['request_hash'] != request['request_hash'] or result['material_conflicts'] != [] or set(result['dimensions']) != set(dimensions):
        raise ValueError('STAGE_COMPLETENESS_REVIEW_INVALID')
    for row in result['dimensions'].values():
        if (row.get('status') not in {'PASS','NOT_APPLICABLE'} or not row.get('reason')
                or (row['status'] == 'PASS' and not row.get('definition_refs'))
                or (row['status'] == 'NOT_APPLICABLE' and not row.get('business_basis'))):
            raise ValueError('PRODUCT_UI_DEFINITION_INCOMPLETE')
        if row['status'] == 'PASS':
            for pointer in row['definition_refs']:
                if not isinstance(pointer, str) or not pointer.startswith('/'):
                    raise ValueError('DEFINITION_REFERENCE_MUST_RESOLVE_COMMITTED_CONTENT')
                value = candidate
                try:
                    for part in pointer[1:].split('/'):
                        key = part.replace('~1','/').replace('~0','~')
                        value = value[int(key)] if isinstance(value, list) else value[key]
                except (KeyError, IndexError, ValueError, TypeError):
                    raise ValueError('DEFINITION_REFERENCE_MISSING')
                if value is None or value == '' or value == [] or value == {}:
                    raise ValueError('EMPTY_DEFINITION_IS_NOT_COMPLETENESS')
    return deepcopy(result)


def require_stage(runtime, gate_id):
    if gate_id not in {'HG-Q2','HG-Q3'}:
        return
    value = runtime._lifecycle.get('definition_readiness')
    candidate = runtime.repository.read(runtime.candidate_id)
    if (not value or value['gate_id'] != gate_id
            or value['candidate_ref'] != {k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
            or value['assessment_hash'] != canonical_hash({'request':value['request'],'result':value['result']})):
        raise ValueError('CURRENT_PRODUCT_UI_COMPLETENESS_REVIEW_REQUIRED')
