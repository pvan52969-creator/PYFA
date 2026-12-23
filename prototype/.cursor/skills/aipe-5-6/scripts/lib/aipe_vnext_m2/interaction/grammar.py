"""One immutable semantic definition consumed by both route adapters."""
from dataclasses import dataclass, asdict
import json

from aipe_vnext_m2.gates.contracts import canonical_hash

VERSION = 'AIPE_INTERACTION_GRAMMAR_V1'


@dataclass(frozen=True)
class Definition:
    operation: str
    mode: str
    roles: tuple[str, ...]
    owner: str
    input_semantics: str
    output_semantics: str


DEFINITIONS = (
    Definition('PROJECT_BOOTSTRAP', 'BOOTSTRAP', ('REQUIREMENT',), 'bootstrap', 'inventory and declared intent', 'WorkingContext or explicit missing authority'),
    Definition('PROJECT_CONTINUE', 'PRODUCTION', ('REQUIREMENT', 'IMPLEMENTATION', 'VALIDATION', 'AUDIT', 'CORRECTIVE'), 'WorkingContext', 'current project identity', 'fresh current facts; no runtime restoration'),
    Definition('REQUIREMENT_WORK', 'PRODUCTION', ('REQUIREMENT',), 'RoleExecution.write_text', 'classified scoped requirement draft', 'draft; never approval'),
    Definition('IMPLEMENT', 'PRODUCTION', ('IMPLEMENTATION',), 'RoleExecution.write_text', 'classified action and execution envelope', 'scoped implementation evidence'),
    Definition('VALIDATE', 'VALIDATION', ('VALIDATION',), 'RoleExecution.validate', 'pinned expected contract and provider', 'E2 validation outcome and evidence; never independent final authority'),
    Definition('INDEPENDENT_REVIEW', 'INDEPENDENT_REVIEW', ('VALIDATION', 'AUDIT'), 'E2 verified_independence', 'formal handoff and distinct verified context', 'independent observations; final admission still required'),
    Definition('AUDIT', 'AUDIT', ('AUDIT',), 'RoleExecution.audit_evidence', 'typed exact-subject evidence refs', 'E2 audit result'),
    Definition('CORRECT', 'CORRECTIVE', ('CORRECTIVE',), 'RoleExecution.write_text', 'finding lineage and execution envelope', 'correction evidence; never self PASS'),
    Definition('DECIDE', 'PRODUCTION', (), 'HumanDecisionPort', 'explicit contextual Human interaction', 'existing product decision transaction only'),
    Definition('RISK_DECIDE', 'AUDIT', ('AUDIT',), 'human_risk', 'exact risk question and scoped Human decision', 'existing risk decision; never product ACCEPT'),
    Definition('STATUS', 'DERIVED', (), 'WorkingContext', 'current facts', 'read-only presentation'),
    Definition('NEXT_ACTION', 'DERIVED', (), 'WorkingContext', 'current obligations', 'recommendation without execution authority'),
    Definition('STOP', 'DERIVED', (), 'interaction', 'stop request', 'stop this dispatch; no lifecycle mutation'),
)
# These meanings are included in the identity, not duplicated by consumers.
SEMANTICS = (
    ('subject', 'nonempty project subject identity; exact match at owner entry'),
    ('candidate', 'candidate_id + positive candidate_version + candidate_hash; null only before bootstrap'),
    ('RESOLVED', 'intent understood; does not authorize execution'),
    ('BLOCKED', 'no execution; preserve diagnostic and required owner action'),
    ('ASK_HUMAN', 'clarify or use explicit existing Human port; never infer ACCEPT'),
    ('next_action', 'derived recommendation; re-read current authority before execution'),
)


def definition(operation):
    return next((d for d in DEFINITIONS if d.operation == operation), None)


def grammar_identity():
    value = {'version': VERSION, 'definitions': [asdict(d) for d in DEFINITIONS],
             'semantics': SEMANTICS}
    return {'version': VERSION, 'sha256': canonical_hash(value),
            'ref': 'aipe_vnext_m2.interaction.grammar'}


@dataclass(frozen=True)
class CanonicalRequest:
    operation: str
    subject_json: str
    candidate_json: str
    version: str = VERSION

    def __post_init__(self):
        subject, candidate = json.loads(self.subject_json), json.loads(self.candidate_json)
        if not definition(self.operation) or self.version != VERSION:
            raise ValueError('UNRESOLVED_INTENT')
        if not isinstance(subject, dict) or not subject:
            raise ValueError('SUBJECT_IDENTITY_REQUIRED')
        if candidate is None:
            if self.operation != 'PROJECT_BOOTSTRAP':
                raise ValueError('CANDIDATE_IDENTITY_REQUIRED')
        elif (not isinstance(candidate, dict) or set(candidate) != {'candidate_id', 'candidate_version', 'candidate_hash'}
              or not isinstance(candidate['candidate_id'], str) or not candidate['candidate_id']
              or type(candidate['candidate_version']) is not int or candidate['candidate_version'] < 1
              or not isinstance(candidate['candidate_hash'], str) or len(candidate['candidate_hash']) != 64
              or any(c not in '0123456789abcdef' for c in candidate['candidate_hash'])):
            raise ValueError('CANDIDATE_IDENTITY_INVALID')

    @classmethod
    def create(cls, operation, subject, candidate):
        return cls(operation, json.dumps(subject, sort_keys=True), json.dumps(candidate, sort_keys=True))

    def to_dict(self):
        return {'operation': self.operation, 'subject': json.loads(self.subject_json),
                'candidate': json.loads(self.candidate_json), 'grammar': grammar_identity()}

    @property
    def semantic_identity(self):
        return canonical_hash(self.to_dict())


def _route(value, surface):
    if not isinstance(value, CanonicalRequest):
        return {'status': 'UNRESOLVED_INTENT', 'next_action': 'ASK_HUMAN', 'execution_authorization': False}
    return {'status': 'RESOLVED', 'surface': surface, 'request': value.to_dict(),
            'definition': asdict(definition(value.operation)),
            'semantic_operation_identity': value.semantic_identity,
            'execution_authorization': False}


def production_route(value):
    return _route(value, 'PRODUCTION')


def validation_route(value):
    return _route(value, 'VALIDATION')
