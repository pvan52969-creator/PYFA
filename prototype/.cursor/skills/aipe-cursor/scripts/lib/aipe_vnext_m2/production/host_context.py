"""Bounded platform facts proposals; no role, suitability or Human authority."""
import hashlib
import json
import os
from pathlib import Path
import uuid

from .codex_decision import normalize_platform_provenance
from .role_authority import require

MAX_METADATA_BYTES=1024*1024
SUPPORTED_ORIGINS=frozenset({'user','agent_created_thread'})


def _metadata(path, context_id, *, synthetic):
    path=Path(path)
    require(path.is_absolute() and not path.is_symlink(),'PLATFORM_CONTEXT_SOURCE_INVALID')
    if synthetic:
        root=os.environ.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT')
        require(os.environ.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE')=='1' and root and
            path.resolve(strict=True).is_relative_to(Path(root).resolve().parent),
            'SYNTHETIC_PLATFORM_SOURCE_NOT_AUTHORIZED')
    else:
        sessions=(Path.home()/'.codex/sessions').resolve()
        require(path.resolve(strict=True).is_relative_to(sessions) and
            path.name.endswith(context_id+'.jsonl'),'PLATFORM_CONTEXT_SOURCE_INVALID')
    with path.open('rb') as stream:raw=stream.readline(MAX_METADATA_BYTES+1)
    require(len(raw)<=MAX_METADATA_BYTES and raw.endswith(b'\n'),'PLATFORM_METADATA_BOUNDED_INPUT_REQUIRED')
    try:row=json.loads(raw);meta=row['payload']
    except (ValueError,KeyError,TypeError) as exc:
        raise ValueError('PLATFORM_METADATA_INVALID') from exc
    require(row.get('type')=='session_meta' and isinstance(meta,dict),
        'PLATFORM_CONTEXT_NOT_VERIFIED')
    require(meta.get('id')==meta.get('session_id')==context_id and
        meta.get('thread_source') in SUPPORTED_ORIGINS and
        normalize_platform_provenance(meta.get('originator')) is not None,
        'PLATFORM_CONTEXT_NOT_VERIFIED')
    return {'schema_version':'AIPE_HOST_CONTEXT_FACTS_PROPOSAL_V1',
        'context_id':context_id,'actual_origin':meta['thread_source'],
        'platform_origin':meta['originator'],'synthetic':synthetic,
        'source':{'path':str(path.resolve()),'prefix_bytes':len(raw),
            'prefix_sha256':hashlib.sha256(raw).hexdigest()},
        'current_execution_binding':not synthetic and os.environ.get('CODEX_THREAD_ID')==context_id,
        'creation_receipt':'NOT_VERIFIED_BY_METADATA_ONLY',
        'isolation':'NOT_PROVEN','delegation':'NOT_EVALUATED',
        'role_issued':False,'qualification':'NOT_EVALUATED','execution_authorization':False,
        'Human_observation':False,'authority_layer':'READ_ONLY_PLATFORM_FACTS_PROPOSAL'}


def collect_current_context():
    """Read current identity through the same controlled source as the old adapter."""
    context=os.environ.get('CODEX_THREAD_ID','')
    try:uuid.UUID(context)
    except (ValueError,AttributeError) as exc:raise ValueError('CODEX_CURRENT_THREAD_REQUIRED') from exc
    sessions=Path.home()/'.codex/sessions'
    paths=list(sessions.glob('*/*/*/rollout-*'+context+'.jsonl'))
    require(len(paths)==1,'CODEX_CURRENT_ROLLOUT_UNAVAILABLE')
    facts=_metadata(paths[0],context,synthetic=False)
    require(facts['current_execution_binding'],'PLATFORM_CURRENT_EXECUTION_CHANGED')
    return facts


def reread_current_context(proposal):
    """Consumers re-read facts; a copied proposal is neither currentness nor permission."""
    require(isinstance(proposal,dict) and proposal.get('synthetic') is False,
        'REAL_CURRENT_PLATFORM_PROPOSAL_REQUIRED')
    fresh=collect_current_context()
    require(fresh==proposal,'PLATFORM_CONTEXT_FACTS_CHANGED')
    return fresh


def _collect_test_metadata(path,context_id):
    """Explicit existing private-registry seam, never a real Host qualification."""
    return _metadata(path,context_id,synthetic=True)


def qualification_proposal(*, context_facts, fixed_subject, requested_role,
        delegation_ref, predecessor_ref, replacement_reason, producer_context,
        evidence_refs, isolation_ref, owner_revision):
    """Typed input to the existing owner; none of these caller fields is authority."""
    from copy import deepcopy
    require(isinstance(context_facts,dict) and
        context_facts.get('schema_version')=='AIPE_HOST_CONTEXT_FACTS_PROPOSAL_V1',
        'CONTEXT_FACTS_PROPOSAL_REQUIRED')
    return deepcopy({'schema_version':'AIPE_CONTEXT_QUALIFICATION_PROPOSAL_V1',
        'context_facts':context_facts,'fixed_subject':fixed_subject,
        'requested_role':requested_role,'delegation_ref':delegation_ref,
        'predecessor_ref':predecessor_ref,'replacement_reason':replacement_reason,
        'producer_context':producer_context,'evidence_refs':list(evidence_refs),
        'isolation_ref':isolation_ref,'owner_revision':owner_revision})
