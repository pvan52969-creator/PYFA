"""Mode decisions describe real owner handoffs, never issue role authority."""
from dataclasses import dataclass, asdict

from aipe_vnext_m2.production.role_authority import AuthorityRejected, RoleExecution
from aipe_vnext_m2.production.validation_evidence import (
    platform_provenance, producer_provenance, subject, verified_independence)
from .grammar import definition

ROLE_MODES = (('REQUIREMENT', 'PRODUCTION'), ('IMPLEMENTATION', 'PRODUCTION'),
              ('VALIDATION', 'VALIDATION'), ('AUDIT', 'AUDIT'), ('CORRECTIVE', 'CORRECTIVE'))
MODE_ROLES = (('PRODUCTION', ('REQUIREMENT', 'IMPLEMENTATION')),
              ('VALIDATION', ('VALIDATION',)), ('INDEPENDENT_REVIEW', ('VALIDATION', 'AUDIT')),
              ('AUDIT', ('AUDIT',)), ('CORRECTIVE', ('CORRECTIVE',)))


@dataclass(frozen=True)
class ModeTransitionRequest:
    current_mode: str
    requested_mode: str
    trigger_intent: str
    source_role: str
    target_role: str
    subject_identity: str
    candidate_identity: str
    reason: str
    provenance: str


def transition(request, role, *, evidence_refs=(), findings=(), envelope=None, provider=None):
    """Only the returned E2 RoleExecution can be used; the decision is descriptive.

    A handoff never declares final PASS. Independence additionally requires the
    existing platform/producer provenance verifier, not caller-supplied booleans.
    """
    from aipe_vnext_m2.gates.contracts import canonical_hash
    result = {'request': asdict(request), 'allowed': False, 'status': 'BLOCKED',
              'required_authority': 'E2_ROLE_HANDOFF', 'execution_authorization': False,
              'next_action': 'STOP_BLOCKED', 'reason': 'UNKNOWN_MODE_TRANSITION'}
    try:
        if type(role) is not RoleExecution:
            raise AuthorityRejected('ISSUED_ROLE_REQUIRED')
        role._fresh()
        d = role.descriptor()
        operation = definition(request.trigger_intent)
        if operation is None or operation.mode != request.requested_mode or request.trigger_intent in {'DECIDE', 'RISK_DECIDE'}:
            raise AuthorityRejected('TRANSITION_OPERATION_MISMATCH')
        if (request.current_mode != dict(ROLE_MODES).get(d['role_id'])
                or request.source_role != d['role_id']
                or request.target_role not in dict(MODE_ROLES).get(request.requested_mode, ())):
            raise AuthorityRejected('MODE_ROLE_MISMATCH_OR_UNKNOWN_TRANSITION')
        if (request.subject_identity != canonical_hash(d['authority_scope']['project_ref'])
                or request.candidate_identity != canonical_hash(d['candidate_ref'])):
            raise AuthorityRejected('MODE_SUBJECT_CHANGED')
        if not all((request.reason, request.provenance, request.trigger_intent)):
            raise AuthorityRejected('MODE_TRANSITION_PROVENANCE_REQUIRED')
        if request.requested_mode == 'INDEPENDENT_REVIEW':
            result['required_authority'] = 'FORMAL_HANDOFF_AND_VERIFIED_INDEPENDENT_CONTEXT'
            result['next_action'] = 'RUN_INDEPENDENT_REVIEW'
        if request.requested_mode == 'INDEPENDENT_REVIEW':
            if provider is None:
                raise AuthorityRejected('INDEPENDENT_CONTEXT_REQUIRED')
            ref = ({k: evidence_refs[-1][k] for k in ('ref', 'sha256')}
                   if d['role_id'] in {'IMPLEMENTATION', 'CORRECTIVE'} and evidence_refs
                   else (d['handoff'] or {}).get('subject_producer_ref'))
            identity = subject(role)
            provenance = platform_provenance(role)
            producer = producer_provenance(ref, identity)
            descriptor = provider.descriptor(provenance, producer['thread_id'], producer, ref)
            if not verified_independence(descriptor, provenance, identity, ref):
                raise AuthorityRejected('INDEPENDENT_CONTEXT_REQUIRED')
        target = role.handoff(request.target_role, evidence_refs=evidence_refs,
                              findings=findings, envelope=envelope)
        return {**result, 'allowed': True, 'status': 'OWNER_HANDOFF_COMPLETED',
                'reason': 'EXISTING_OWNER_VERIFIED', 'next_action': 'CONTINUE',
                'handoff': target.descriptor()['handoff']}, target
    except (AuthorityRejected, ValueError, KeyError, AttributeError, TypeError, OSError) as exc:
        return {**result, 'reason': str(exc)}, None


def continuity_guidance(*, boundary='BATCH'):
    separate = boundary in {'EPIC', 'INDEPENDENT_REVIEW', 'MAJOR_BASELINE', 'HUMAN_REQUEST', 'CONTAMINATED_CONTEXT'}
    return {'recommendation': 'SEPARATE_TASK' if separate else 'CONTINUE_PRODUCER_TASK',
            'reason': boundary, 'runtime_continuation': False, 'execution_authorization': False}
