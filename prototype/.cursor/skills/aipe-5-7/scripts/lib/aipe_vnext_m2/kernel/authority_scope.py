"""Optional in-process owner scope. Legacy calls retain their existing guards."""
from contextvars import ContextVar

ACTIVE = ContextVar('aipe_role_authority', default=None)
EVIDENCE_WRITE = ContextVar('aipe_role_evidence_write', default=None)
SUBJECT_WRITE = ContextVar('aipe_role_subject_write', default=None)


def check_path_write(path):
    role = ACTIVE.get()
    if role is not None:
        role.check_path_write(path)


def require_candidate_write():
    role = ACTIVE.get()
    if role is not None:
        role.deny_canonical_mutation()


def deny_agent_human_submission():
    role = ACTIVE.get()
    if role is not None:
        role.deny_human_submission()
