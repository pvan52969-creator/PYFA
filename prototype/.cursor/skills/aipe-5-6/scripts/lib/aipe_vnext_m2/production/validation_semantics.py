"""Cross-domain execution semantics; never a Gate acceptance or recovery policy."""
from dataclasses import dataclass
import json
from aipe_vnext_m2.gates.contracts import canonical_hash
from .role_authority import require, wire

# outcome, issue owner, suggested next role. Classification never executes routing.
FAILURES = {
    'PRODUCT_BEHAVIOR_FAILURE': ('NEEDS_CORRECTIVE', 'PRODUCT', 'CORRECTIVE'),
    'VALIDATION_EXPECTATION_DEFECT': ('BLOCKED', 'VALIDATION', 'VALIDATION_OWNED_CORRECTIVE'),
    'HOST_OR_RUNTIME_VALIDATION_INTERRUPTION': ('INTERRUPTED', None, 'STOP_RECOVERY_POLICY_REQUIRED'),
    'EVIDENCE_INTEGRITY_FAILURE': ('INVALID_EVIDENCE', 'EVIDENCE', 'AUDIT'),
    'ENVIRONMENT_TOOL_CAPABILITY_LIMITATION': ('BLOCKED', None, 'STOP'),
    'AUTHORITY_PRECONDITION_FAILURE': ('BLOCKED', None, 'STOP'),
    'UNCLASSIFIED': ('BLOCKED', None, 'STOP'),
}
OUTCOMES = {
    'SUCCESS': (True, False, 'NORMAL_PROGRESSION'),
    'SUCCESS_WITH_CONCERNS': (True, False, 'NORMAL_PROGRESSION'),
    'NEEDS_HUMAN_DECISION': (False, True, 'HUMAN'),
    'NEEDS_CORRECTIVE': (True, True, 'CORRECTIVE'),
    'BLOCKED': (False, True, 'STOP'),
    'INVALID_EVIDENCE': (True, True, 'AUDIT'),
    'INTERRUPTED': (False, True, 'STOP_RECOVERY_POLICY_REQUIRED'),
}
AUDIT_OUTCOME_PRIORITY = ('INVALID_EVIDENCE', 'NEEDS_HUMAN_DECISION', 'BLOCKED',
    'INTERRUPTED', 'NEEDS_CORRECTIVE', 'SUCCESS_WITH_CONCERNS', 'SUCCESS')
# Deliberately domain-qualified. COMPLETE/ACCEPTED in arbitrary domains prove nothing.
LEGACY = {
    ('NODE_BUSINESS', 'PASS'): 'SUCCESS',
    ('NODE_BUSINESS', 'PASS_WITH_GAPS'): 'SUCCESS_WITH_CONCERNS',
    ('FORMAL_GATE', 'ACCEPT'): 'SUCCESS',
    ('FORMAL_GATE', 'ACCEPTED'): 'SUCCESS',
    ('FORMAL_GATE', 'REVISE'): 'NEEDS_HUMAN_DECISION',
    ('FORMAL_GATE', 'REJECT'): 'BLOCKED',
    ('NODE_CONTROL', 'HUMAN_REQUIRED'): 'NEEDS_HUMAN_DECISION',
    ('NODE_CONTROL', 'BLOCKED'): 'BLOCKED',
    ('NODE_CONTROL', 'EXTERNAL_WAIT'): 'BLOCKED',
    ('HOST', 'BLOCKED'): 'BLOCKED',
    ('HOST', 'INTERRUPTED'): 'INTERRUPTED',
}


@dataclass(frozen=True)
class DerivedResult:
    payload_json: str

    def to_dict(self):
        return json.loads(self.payload_json)


def derived(value):
    body = json.loads(wire(value))
    body['result_identity'] = canonical_hash(body)
    return DerivedResult(wire(body))


def outcome(code, *, domain, subject, evidence_refs, classification=None, issue_refs=(),
            provenance, role, provider, diagnostics=()):
    require(code in OUTCOMES, 'UNKNOWN_UNIFIED_OUTCOME')
    require(domain in {'VALIDATION', 'AUDIT', 'QUALIFICATION', 'LEGACY'}, 'OUTCOME_DOMAIN_REQUIRED')
    require(role in {'VALIDATION', 'AUDIT'}, 'OUTCOME_PRODUCER_ROLE_DENIED')
    require(classification is None or classification in FAILURES, 'UNKNOWN_FAILURE_CLASSIFICATION')
    terminal, blocking, route = OUTCOMES[code]
    if classification:
        require(code == FAILURES[classification][0], 'FAILURE_OUTCOME_MAPPING_MISMATCH')
        route = FAILURES[classification][2]
    return {'outcome_code': code, 'domain': domain, 'terminal': terminal, 'blocking': blocking,
        'subject': subject, 'evidence_refs': list(evidence_refs), 'failure_classification': classification,
        'current_issue_refs': list(issue_refs), 'provenance': provenance,
        'produced_by_role': role, 'produced_by_validator': provider,
        'diagnostics': list(diagnostics), 'next_required_role': route,
        'finality': 'SCOPED_EXECUTION_ONLY', 'independent_final_success': False,
        'execution_authorization': False, 'automatic_action': False}


def classify_observation(observation, contract):
    """Compare structured actual/fixture expectations to a pinned formal contract.

    Exception strings and an unsubstantiated FAIL cannot identify product defects.
    """
    if not isinstance(observation, dict):
        return 'UNCLASSIFIED'
    if observation.get('runner_status') == 'INTERRUPTED':
        return 'HOST_OR_RUNTIME_VALIDATION_INTERRUPTION'
    if (observation.get('runner_status') != 'COMPLETE' or
            not {'observed', 'fixture_expected', 'test_result'} <= set(observation) or
            observation['test_result'] not in {'PASS', 'FAIL'}):
        return 'UNCLASSIFIED'
    # A runner whose result contradicts its own assertion is not reliable evidence.
    actual_pass = observation['observed'] == observation['fixture_expected']
    if actual_pass != (observation['test_result'] == 'PASS'):
        return 'EVIDENCE_INTEGRITY_FAILURE'
    if observation['observed'] != contract['expected']:
        return 'PRODUCT_BEHAVIOR_FAILURE'
    if observation['fixture_expected'] != contract['expected']:
        return 'VALIDATION_EXPECTATION_DEFECT'
    return None


def map_legacy(domain, status, *, evidence_verified=False, classification=None):
    if classification in FAILURES:
        code = FAILURES[classification][0]
        reason = 'EXPLICIT_EVIDENCE_CLASSIFICATION'
    elif evidence_verified is True and (domain, status) in LEGACY:
        code = LEGACY[(domain, status)]; reason = 'DOMAIN_SCOPED_MAPPING'
    else:
        code = 'BLOCKED'; reason = 'LEGACY_UNCLASSIFIED'
    return derived({'legacy_domain': domain, 'legacy_status': status, 'outcome_code': code,
        'diagnostic': reason, 'independent_final_success': False, 'execution_authorization': False})
