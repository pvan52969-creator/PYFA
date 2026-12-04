"""Reconstruct V1 receipt references before consuming a Formal boundary."""
from pathlib import Path
import json

from aipe_vnext_m1.human.responses import HumanResponseProcessor
from .contracts import canonical_hash
from .human_decision import TRUST_MODEL, normalize_decision


def _resolve_formal_boundary(runtime, path, *, verify_platform):
    """Return canonical ordering and context; copied envelopes are only claims."""
    try:
        receipt = json.loads(path.read_text())
        evidence = receipt['canonical_human_evidence']
        response = runtime.dispatcher.human_responses.load(evidence['response_id'])
        envelope = response['payload']['human_decision']
        context = envelope['decision_context']
        root = runtime.human_decision_port.root
        saved_context = json.loads((root / 'contexts' / (context['context_id'] + '.json')).read_text())
        journal = runtime.dispatcher.human_gate_commits.load(context['gate_id'], context['source_gate_revision'])
        gate = journal['source_gate']
        ref = context['candidate_ref']
        candidate = runtime.repository.read(runtime.candidate_id, ref['candidate_version'])
        fingerprint = HumanResponseProcessor._decision_fingerprint(response, gate)
        outcome = envelope['normalization_trace']['normalized_decision']
        if (receipt['status'] != 'APPLIED'
                or receipt['envelope'] != envelope
                or receipt['envelope_hash'] != canonical_hash(envelope)
                or evidence['human_decision'] != envelope
                or envelope['schema_version'] != 'AIPE_M2_HUMAN_DECISION_ENVELOPE_V1'
                or envelope['trust_model'] != TRUST_MODEL
                or saved_context != context
                or canonical_hash({k:v for k,v in context.items() if k != 'context_id'}) != context['context_id']
                or context['product_session_id'] != runtime.human_decision_port._session()
                or not binding_consumption_matches(runtime,context['production_binding_hash'])
                or ref != {k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
                or journal['status'] != 'COMMITTED'
                or journal['response'] != response
                or journal['decision_fingerprint'] != fingerprint
                or journal['commit_id'] != fingerprint[:24]
                or journal['gate_id'] != context['gate_id']
                or journal['source_gate_revision'] != context['source_gate_revision']
                or gate['gate_id'] != context['gate_id']
                or gate['revision'] != context['source_gate_revision']
                or gate['suspended_execution_id'] != context['suspended_execution_id']
                or gate['candidate_hashes'] != {'candidate':ref['candidate_hash']}
                or response['gate_id'] != gate['gate_id']
                or response['suspended_execution_id'] != gate['suspended_execution_id']
                or response['candidate_hashes'] != gate['candidate_hashes']
                or response['response_id'] != evidence['response_id']
                or evidence['response_hash'] != canonical_hash(response)
                or evidence['commit_id'] != journal['commit_id']
                or evidence['decision_fingerprint'] != fingerprint
                or evidence['evidence_id'] != 'FORMAL_HUMAN::' + journal['commit_id']
                or evidence['gate_id'] != context['gate_id']
                or evidence['candidate_ref'] != ref
                or evidence['packet_hash'] != context['packet_hash']
                or evidence['production_binding_hash'] != context['production_binding_hash']
                or evidence['evidence_hash'] != canonical_hash({k:v for k,v in evidence.items() if k != 'evidence_hash'})
                or outcome not in {'ACCEPT','REVISE','REJECT'}
                or evidence['outcome'] != outcome
                or response['decision'] != ('RETURN_WITH_NOTES' if outcome == 'REVISE' else outcome)):
            raise ValueError('committed response/context')
        # Offline inspection validates the retained chain only, never live authority.
        if verify_platform:
            from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
            boundary = saved_context['platform_boundary']
            adapter = CodexHumanDecisionAdapter._for_retained_boundary(runtime,boundary)
            matches = [turn for turn in adapter._extract_observations(saved_context)
                       if 'USER_TURN_' + canonical_hash({'thread':turn['thread_id'], 'interaction':turn['interaction_id']}) == response['response_id']]
            if len(matches) != 1:
                raise ValueError('canonical Human turn')
            observed = matches[0]
        else:
            observed = envelope['observed_user_turn']
        trace = envelope['normalization_trace']
        key = canonical_hash({k:observed[k] for k in ('platform_origin','thread_id','interaction_id')})
        cursor = json.loads((root / 'context-receipts' / (context['context_id'] + '.json')).read_text())
        if (envelope['observed_user_turn'] != observed
                or response['response_id'] != 'USER_TURN_' + canonical_hash({'thread': observed['thread_id'], 'interaction': observed['interaction_id']})
                or path.stem != key
                or cursor != {'interaction_key':key, 'envelope_hash':receipt['envelope_hash'],
                              'latest_consumed_human_interaction_order':observed['ordering_identity']}
                or trace != normalize_decision(observed['raw_human_input'], interpretation=trace.get('agent_interpretation'))
                or trace['status'] != 'NORMALIZED'
                or response['responder'] != 'OBSERVED_PLATFORM_USER'
                or response['responded_at'] != observed['created_at']
                or (outcome == 'REVISE' and response['payload']['notes'] != observed['raw_human_input'])
                or type(observed['ordering_identity']) is not int):
            raise ValueError('Human observation/decision/order')
        from .durable_decision import validate_receipt_payload
        validate_receipt_payload(receipt, path)
        return {'context':saved_context, 'order':observed['ordering_identity'],
                'outcome':outcome, 'response_id':response['response_id'], 'commit_id':journal['commit_id']}
    except (KeyError, TypeError, AttributeError, OSError, ValueError) as exc:
        raise ValueError('resolution lineage:FORMAL_RECEIPT_REFERENCE_INCONSISTENT:' + str(exc)) from exc


def resolve_validated_formal_boundary(runtime, path):
    """Execution boundary: always revalidate the live platform observation."""
    return _resolve_formal_boundary(runtime, path, verify_platform=True)


def inspect_persisted_formal_boundary(runtime, path):
    """Diagnostic closure only; cannot substitute for execution validation.

    Does not read a transcript, bind an adapter, issue evidence or grant authority.
    """
    return _resolve_formal_boundary(runtime, path, verify_platform=False)


def matches_deferred_boundary(event, boundary):
    """Working waits for its next Gate; OPEN events bind the issued context."""
    context = boundary['context']
    proof = event['lineage']
    if (event['effective_boundary'] != 'POST_REVIEW'
            or event['current_stage'] != context['gate_id']
            or proof['product_session_id'] != context['product_session_id']
            or proof['candidate_ref']['candidate_id'] != context['candidate_ref']['candidate_id']
            or event['observed_user_turn']['thread_id'] != context['platform_boundary']['thread_id']
            or boundary['order'] < event['event_order']):
        return False
    if proof['formal']:
        return proof['observation_context'] == context
    # Working input must predate the opening of the review it waits for.
    return event['event_order'] <= context['platform_boundary']['last_ordinal']


def binding_consumption_matches(runtime, historical_hash):
    """Explicit retained-fact predicate; no window, Gate or effect authorization."""
    if historical_hash==runtime.production_binding.binding_hash:
        return True
    ref=getattr(runtime,'binding_continuity_ref',None)
    if ref is None:
        return False
    from aipe_vnext_m2.production.context_qualification import verify_binding_continuity
    relation=verify_binding_continuity(runtime.workspace,ref,'facts')
    return (relation['proposal']['old_binding']['binding_hash']==historical_hash and
            relation['proposal']['new_binding']==runtime.production_binding.descriptor())
