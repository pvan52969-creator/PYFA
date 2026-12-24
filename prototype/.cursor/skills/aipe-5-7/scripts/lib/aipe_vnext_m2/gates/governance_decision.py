"""Governance-only transaction subtype of the existing HumanDecisionPort.

Uses its receipts, context receipts, observed-turn admission and serialization.
It never creates a Formal Gate response, applies a candidate delta or resumes execution.
"""
import json
from pathlib import Path
from .contracts import canonical_hash
from .durable_decision import materialize, validate_receipt_payload, require

KIND='GOVERNANCE_ONLY'


def evidence(envelope):
    observed=envelope['observed_user_turn'];context=envelope['decision_context']
    value={'outcome':'GOVERNANCE','response_id':'USER_TURN_'+canonical_hash({'thread':observed['thread_id'],'interaction':observed['interaction_id']}),
        'response_hash':canonical_hash(observed),'commit_id':canonical_hash(envelope)[:24],
        'candidate_ref':context['candidate_ref'],'gate_id':context['gate_id'],'packet_hash':context['packet_hash'],
        'production_binding_hash':context['production_binding_hash'],'human_decision':envelope,
        'evidence_class':'HUMAN_GOVERNANCE_DECISION','gate_accept':False,'execution_authorization':False}
    return {**value,'evidence_hash':canonical_hash(value)}


def commit(port,envelope,request,project,path,key):
    from .human_decision import _save
    require(port._issuing is envelope,'HUMAN_DECISION_PORT_REQUIRED')
    port._adapter._verify_observed(envelope['decision_context'],envelope['observed_user_turn'])
    canonical=evidence(envelope)
    pending={'transaction_kind':KIND,'status':'PROCESSING','envelope':envelope,'envelope_hash':canonical_hash(envelope),
        'canonical_human_evidence':canonical,'recovery_policy':'FAIL_CLOSED_NO_AUTOMATIC_REISSUE'}
    _save(path,pending)
    journal={'transaction_kind':KIND,'interaction_key':key,'envelope':envelope,
        'envelope_hash':canonical_hash(envelope),'human_evidence_hash':canonical['evidence_hash']}
    _save(port.root/'context-receipts'/('governance-'+key+'.json'),journal)
    event=materialize(request,envelope,canonical,str(path.relative_to(port.runtime.workspace)),project)
    result={'outcome':'GOVERNANCE','accepted_decision':None,'continuation_allowed':False,
        'gate_accept':False,'execution_authorization':False,'durable_decision':event}
    _save(path,{**pending,'status':'APPLIED','result':result})
    return {**result,'human_decision_evidence':canonical,'human_decision_receipt':str(path)}


def validate(runtime,path):
    from .human_decision import normalize_decision, TRUST_MODEL
    root=runtime.human_decision_port.root;receipt=json.loads(path.read_text())
    require(receipt['transaction_kind']==KIND and receipt['status']=='APPLIED','GOVERNANCE_TRANSACTION_INCOMPLETE')
    envelope=receipt['envelope'];context=envelope['decision_context'];observed=envelope['observed_user_turn']
    key=canonical_hash({k:observed[k] for k in ('platform_origin','thread_id','interaction_id')})
    require(path.name==key+'.json' and envelope['trust_model']==TRUST_MODEL
        and receipt['envelope_hash']==canonical_hash(envelope),'GOVERNANCE_ENVELOPE_MISMATCH')
    require(json.loads((root/'contexts'/(context['context_id']+'.json')).read_text())==context
        and context['context_id']==canonical_hash({k:v for k,v in context.items() if k!='context_id'}), 'GOVERNANCE_CONTEXT_MISMATCH')
    from .receipt_binding import binding_consumption_matches
    ref=context['candidate_ref'];candidate=runtime.repository.read(runtime.candidate_id,ref['candidate_version'])
    require(ref=={k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
        and binding_consumption_matches(runtime,context['production_binding_hash'])
        and context['product_session_id']==runtime.human_decision_port._session(),'GOVERNANCE_SUBJECT_MISMATCH')
    require(envelope['schema_version']=='AIPE_M2_HUMAN_DECISION_ENVELOPE_V1'
        and observed['thread_id']==context['platform_boundary']['thread_id']
        and type(observed['ordering_identity']) is int
        and observed['ordering_identity']>context['platform_boundary']['last_ordinal']
        and envelope['normalization_trace']['status']=='NORMALIZED','GOVERNANCE_OBSERVATION_INVALID')
    require(envelope['normalization_trace']==normalize_decision(observed['raw_human_input'],
        interpretation=envelope['normalization_trace'].get('agent_interpretation'))
        and envelope['normalization_trace']['normalized_decision']=='GOVERNANCE', 'GOVERNANCE_HUMAN_INPUT_MISMATCH')
    canonical=evidence(envelope)
    require(receipt['canonical_human_evidence']==canonical,'GOVERNANCE_HUMAN_EVIDENCE_MISMATCH')
    journal=json.loads((root/'context-receipts'/('governance-'+key+'.json')).read_text())
    require(journal=={'transaction_kind':KIND,'interaction_key':key,'envelope':envelope,
        'envelope_hash':canonical_hash(envelope),'human_evidence_hash':canonical['evidence_hash']},'GOVERNANCE_COMMIT_MISMATCH')
    require(receipt['result'].get('accepted_decision') is None and receipt['result']['gate_accept'] is False
        and receipt['result']['execution_authorization'] is False and receipt['result']['continuation_allowed'] is False,
        'GOVERNANCE_CANNOT_ACCEPT_GATE')
    validate_receipt_payload(receipt,path)
    return receipt


def validate_all(runtime):
    root=runtime.human_decision_port.root;found={}
    for journal in (root/'context-receipts').glob('governance-*.json'):
        key=journal.stem[len('governance-'):];path=root/'receipts'/(key+'.json')
        require(path.is_file(),'GOVERNANCE_RECEIPT_MISSING')
        found[path]=validate(runtime,path)
    for path in (root/'receipts').glob('*.json'):
        if json.loads(path.read_text()).get('transaction_kind')==KIND:
            require(path in found,'GOVERNANCE_COMMIT_MISSING')
    return found
