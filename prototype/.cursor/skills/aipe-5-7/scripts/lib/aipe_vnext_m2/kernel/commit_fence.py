"""Process-local commit serialization for the existing process-local role owner.

No persistent lock/store or authority token. A guarded commit cannot reenter a
state-writing owner from its final check or replacement hook.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from threading import RLock

_LOCK = RLock()
_FINAL = ContextVar('aipe_final_owner_commit', default=False)


@contextmanager
def mutation():
    with _LOCK:
        if _FINAL.get():
            raise PermissionError('REENTRANT_STATE_MUTATION_DURING_COMMIT')
        yield


@contextmanager
def checked_commit(check):
    with _LOCK:
        if _FINAL.get():
            raise PermissionError('NESTED_GUARDED_COMMIT')
        token = _FINAL.set(True)
        try:
            check()
            yield
        finally:
            _FINAL.reset(token)
