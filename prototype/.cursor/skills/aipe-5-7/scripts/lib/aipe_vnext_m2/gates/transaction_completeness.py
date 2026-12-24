"""Discover V1 Formal transactions independently of their completion receipts."""
import json

from aipe_vnext_m1.human.responses import HumanResponseProcessor
from .contracts import canonical_hash


def discover_formal_transactions(runtime):
    """Context plus canonical response/journal determines committed vs pending.

    A COMMITTED journal is a kernel decision, not proof that Product application
    finished. The APPLIED receipt remains required and is never reconstructed.
    """
    root = runtime.human_decision_port.root
    contexts = {}
    try:
        for path in sorted((root / 'contexts').glob('*.json')):
            context = json.loads(path.read_text())
            contexts[context['context_id']] = context
        # Include response references so an incomplete saved context cannot hide
        # an already committed transaction. These are canonical stores, not receipts.
        responses = runtime.dispatcher.human_responses
        for path in sorted(responses.root.glob('*.yaml')):
            response = responses.load(path.stem)
            envelope = response.get('payload', {}).get('human_decision')
            if envelope:
                context = envelope['decision_context']
                if contexts.get(context['context_id']) != context:
                    raise ValueError('canonical response context missing or inconsistent')
        transactions = []
        for context_id, context in contexts.items():
            if canonical_hash({k:v for k,v in context.items() if k != 'context_id'}) != context_id:
                raise ValueError('context identity')
            journal = runtime.dispatcher.human_gate_commits.load(context['gate_id'], context['source_gate_revision'])
            cursor_path = root / 'context-receipts' / (context_id + '.json')
            if journal is None:
                transactions.append({'context':context, 'status':'PENDING', 'receipt_path':None})
                continue
            response = journal['response']
            envelope = response.get('payload', {}).get('human_decision')
            if not envelope:
                raise ValueError('journal context')
            if envelope['decision_context'] != context:
                # Rebinding an OPEN Gate leaves an unused context at this same
                # revision. Only the journal's exact context owns the decision.
                owner = envelope['decision_context']
                if contexts.get(owner['context_id']) != owner or cursor_path.exists():
                    raise ValueError('journal context')
                transactions.append({'context':context, 'status':'PENDING', 'receipt_path':None})
                continue
            if journal['status'] != 'COMMITTED':
                transactions.append({'context':context, 'status':'PENDING', 'receipt_path':None})
                continue
            canonical = responses.load(response['response_id'])
            fingerprint = HumanResponseProcessor._decision_fingerprint(response, journal['source_gate'])
            if (canonical != response or journal['decision_fingerprint'] != fingerprint
                    or journal['commit_id'] != fingerprint[:24]):
                raise ValueError('committed response/journal')
            observed = envelope['observed_user_turn']
            key = canonical_hash({k:observed[k] for k in ('platform_origin','thread_id','interaction_id')})
            path = root / 'receipts' / (key + '.json')
            cursor = json.loads(cursor_path.read_text())
            if cursor != {'interaction_key':key, 'envelope_hash':canonical_hash(envelope),
                          'latest_consumed_human_interaction_order':observed['ordering_identity']}:
                raise ValueError('committed context cursor')
            transactions.append({'context':context, 'status':'COMMITTED', 'response_id':response['response_id'],
                                 'commit_id':journal['commit_id'], 'receipt_path':path,
                                 'receipt_present':path.is_file()})
        return transactions
    except (KeyError, TypeError, AttributeError, OSError, ValueError) as exc:
        raise ValueError('FORMAL_RECEIPT_REFERENCE_INCONSISTENT:FORMAL_TRANSACTION_RECOVERY_REQUIRED:' + str(exc)) from exc


def _validated_formal_boundaries(runtime, resolve_boundary):
    """Missing committed receipts fail closed; present ones use Retry08 binding."""
    from .governance_decision import validate_all
    governance = validate_all(runtime)
    boundaries = []
    discovered = set(governance)
    for transaction in discover_formal_transactions(runtime):
        if transaction['status'] != 'COMMITTED':
            cursor_path = runtime.human_decision_port.root / 'context-receipts' / (transaction['context']['context_id'] + '.json')
            if cursor_path.exists():
                cursor = json.loads(cursor_path.read_text())
                path = runtime.human_decision_port.root / 'receipts' / (cursor['interaction_key'] + '.json')
                if not path.is_file():
                    raise ValueError('HUMAN_DECISION_RECOVERY_REQUIRED:MISSING_PENDING_RECEIPT')
            continue
        path = transaction['receipt_path']
        discovered.add(path)
        if not transaction['receipt_present']:
            raise ValueError('FORMAL_TRANSACTION_RECOVERY_REQUIRED:MISSING_FORMAL_RECEIPT:'
                             + transaction['context']['context_id'])
        receipt = json.loads(path.read_text())
        # PROCESSING/EVIDENCE_ISSUED are the existing writer's in-flight states.
        # They never release a boundary; the port's pending guard blocks new work.
        if receipt.get('status') == 'APPLIED':
            boundaries.append((path, resolve_boundary(runtime, path)))
    # Retain validation of orphan/present APPLIED receipts; presence cannot grant
    # completion without the canonical transaction discovered above.
    for path in sorted((runtime.human_decision_port.root / 'receipts').glob('*.json')):
        if path not in discovered and json.loads(path.read_text()).get('status') == 'APPLIED':
            resolve_boundary(runtime, path)
            raise ValueError('FORMAL_TRANSACTION_RECOVERY_REQUIRED:UNDISCOVERED_APPLIED_RECEIPT')
    return boundaries


def validated_formal_boundaries(runtime):
    """Execution path retains mandatory live platform verification."""
    from .receipt_binding import resolve_validated_formal_boundary
    return _validated_formal_boundaries(runtime, resolve_validated_formal_boundary)


def inspect_persisted_formal_boundaries(runtime):
    """Read-only persisted closure, without live platform/continuation authority."""
    from .receipt_binding import inspect_persisted_formal_boundary
    return _validated_formal_boundaries(runtime, inspect_persisted_formal_boundary)
