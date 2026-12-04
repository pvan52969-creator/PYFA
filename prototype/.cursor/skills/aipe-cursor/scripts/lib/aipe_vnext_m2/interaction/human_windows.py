"""Refs-only Human effort observations; original Port remains approval authority."""
import json
from pathlib import Path
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.role_authority import require
from aipe_vnext_m2.production.validation_evidence import read_ref

REASONS={'DECISION','INTENT','MISSING_INFORMATION','HOST_AUTHORIZATION'}


def observe(runtime, *, context_ref, interaction_id, prepared_refs, scope, reason,human_source_ref=None):
    """Read an existing prepared context and actual original platform observation.

    No context/window/Gate is opened to acquire a sample. Sources are retained
    references; the observation is not a Human ACCEPT or a progression receipt.
    """
    require(reason in REASONS and isinstance(scope,str) and bool(scope), 'WINDOW_SCOPE_REASON_REQUIRED')
    context=json.loads(read_ref(context_ref))
    context=context.get('decision_context',context)
    for ref in prepared_refs:read_ref(ref)
    require(bool(prepared_refs) or reason=='INTENT','PREPARED_WINDOW_REQUIRED')
    from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
    reader=CodexHumanDecisionAdapter._for_retained_boundary(runtime,context['platform_boundary'])
    items=[v for v in reader._extract_observations(context) if v['interaction_id']==interaction_id]
    require(len(items)==1,'ACTUAL_HUMAN_WINDOW_INPUT_REQUIRED')
    item=items[0]
    published=False
    ident=context.get('context_id')
    owned=runtime.human_decision_port.root/'contexts'/((ident if isinstance(ident,str) else 'UNKNOWN')+'.json')
    if (isinstance(ident,str) and ident and canonical_hash({k:v for k,v in context.items() if k!='context_id'})==ident
            and Path(context_ref['ref']).resolve()==owned.resolve() and scope==context.get('gate_id')
            and prepared_refs==[context_ref]):
        try:
            if human_source_ref is not None:
                from .state import _human_submission
                source=_human_submission(runtime,human_source_ref)['raw']
                envelope=source.get('envelope',source.get('human_input'))
                published=(envelope['decision_context']==context and
                    envelope['observed_user_turn']==item)
            else:
                port=runtime.human_decision_port
                binding=port._binding(context['gate_id'])
                published=(port.active_context()==context and all(context[k]==v for k,v in binding.items()))
        except (ValueError,OSError,KeyError,TypeError):published=False
    # Normalize only to identify a return for re-preparation. This NEVER applies
    # the decision, merges scope approvals or bypasses the original Port.
    from aipe_vnext_m2.gates.human_decision import normalize_decision
    decision=normalize_decision(item['raw_human_input'])['normalized_decision']
    return {'input_identity':{'thread_id':item['thread_id'],'interaction_id':item['interaction_id'],
        'turn_id':item['turn_id']},'prepared_refs':list(prepared_refs),'context_ref':context_ref,
        'scope':scope,'reason':reason,'decision':decision,
        'synthetic':item['test_observation'],'created_at':item['created_at'],
        'ordering_identity':item['ordering_identity'],'provenance_reference':item['provenance_reference'],
        'prepared_window_verified':published,'human_source_ref':human_source_ref,
        'source_kind':'ORIGINAL_PLATFORM_HUMAN_OBSERVATION','execution_authorization':False}


def project(observations):
    """Deterministic display over owner-observed inputs or synthetic fixtures.

    Public real reads use measure(). This pure projector cannot authenticate
    caller dictionaries and its counts cannot qualify a real Normal journey.
    """
    windows=[];seen=set();current=None;real_inputs=0;synthetic_inputs=0;order={}
    for item in observations:
        identity=canonical_hash(item['input_identity'])
        require(identity not in seen,'DUPLICATE_HUMAN_WINDOW_INPUT');seen.add(identity)
        thread=item['input_identity']['thread_id'];ordinal=item['ordering_identity']
        require(type(ordinal) is int and ordinal>order.get(thread,-1),'HUMAN_WINDOW_ORDER_INVALID')
        order[thread]=ordinal
        require(type(item['synthetic']) is bool and item['reason'] in REASONS,'TYPED_WINDOW_OBSERVATION_REQUIRED')
        group=canonical_hash({'prepared_refs':item['prepared_refs'],'scope':item['scope'],
            'context_ref':item['context_ref']})
        if current is None or current['group_identity']!=group or current['ended_for_reprepare']:
            current={'window_id':len(windows)+1,'group_identity':group,'scope':item['scope'],
                'prepared_refs':item['prepared_refs'],'input_refs':[],'reasons':[],
                'ended_for_reprepare':False,'synthetic':item['synthetic']};windows.append(current)
        require(current['synthetic']==item['synthetic'],'SYNTHETIC_REAL_WINDOW_MIXED')
        current['input_refs'].append(item['input_identity']);current['reasons'].append(item['reason'])
        current['ended_for_reprepare']=item.get('decision') in {'REJECT','REVISE','DEFER'}
        if item['synthetic']:synthetic_inputs+=1
        else:real_inputs+=1
    bound=all(item.get('prepared_window_verified') is True for item in observations)
    return {'windows':windows,'observed_window_count':len(windows) if bound else None,'real_Human_input_count':real_inputs,
        'synthetic_input_count':synthetic_inputs,'normal_target_evaluation':'UNKNOWN',
        'normal_journey_qualification':'E_SIDE_NOT_EVALUATED',
        'real_Human_window_count':sum(not w['synthetic'] for w in windows) if real_inputs and bound else None,
        'prepared_window_metric':'OWNER_BOUND' if bound and observations else 'UNKNOWN',
        'unverified_group_observation_count':0 if bound else len(windows),
        'synthetic_window_count':sum(w['synthetic'] for w in windows),
        'coverage':'ONLY_SUPPLIED_OWNER_OBSERVED_INPUTS_NOT_ALL_HUMAN_EFFORT',
        'six_mandatory_gates_merged':False,'scope_approvals_merged':False,
        'approval_authority':False,'execution_authorization':False,'savings_rate':None}


def measure(runtime, requests):
    observed=[observe(runtime,**request) for request in requests]
    return project(observed)
