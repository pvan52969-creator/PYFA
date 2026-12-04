"""Bounded validation-operation policy; no runtime replay, cursor or scheduler."""
import json
import hmac
import os
import tempfile
import sys
from pathlib import Path
from uuid import uuid4
from contextvars import ContextVar
from contextlib import contextmanager
from copy import deepcopy
from .role_authority import require
from .validation_semantics import derived
from .validation_evidence import stable_records, read_record, read_ref, pin
from aipe_vnext_m2.gates.contracts import canonical_hash

_ACTION=ContextVar('original_validation_action_window',default=None)
_COMPLETION=ContextVar('original_validation_completion_window',default=None)
_ATTEMPT_PUBLICATION=ContextVar('original_terminal_writer_image',default=None)


def _require_no_action_scope():
    require(_ACTION.get() is None and _COMPLETION.get() is None,
            'ORIGINAL_ACTION_WINDOW_CANNOT_AUTHORIZE_OTHER_ACTION')


def _check_action_role(role):
    window=_ACTION.get() or _COMPLETION.get()
    if window is not None:
        require(window['role'] is role and window['phase']!='CALLBACK',
                'ORIGINAL_ACTION_WINDOW_CANNOT_AUTHORIZE_OTHER_ACTION')


@contextmanager
def _action_window(role,request):
    _require_no_action_scope()
    from .role_authority import RoleExecution
    require(type(role) is RoleExecution and role.descriptor()['role_id']=='VALIDATION',
            'ORIGINAL_VALIDATION_ACTION_OWNER_REQUIRED')
    role._fresh()
    window={'role':role,'request':deepcopy(request),'reservation':None,'attempt':None,'phase':'PRECHECK'}
    token=_ACTION.set(window)
    try:yield window
    finally:_ACTION.reset(token)


def _owned_reservation(proposal,ref):
    """One original durably published attempt; never caller-authorized admission."""
    window=_ACTION.get() or _COMPLETION.get()
    require(window is not None and window.get('reservation')==ref and ref is not None and window['phase']!='CALLBACK',
            'E2_RESERVED_ACTION_UNRESOLVED')
    from .role_authority import RoleExecution
    role=window['role']
    require(type(role) is RoleExecution,'ORIGINAL_VALIDATION_ACTION_OWNER_REQUIRED')
    descriptor=role.descriptor();runtime=role._working.runtime
    require(getattr(runtime,'_e2_live_roles',{}).get(descriptor['domain_roots']['production']) is role and
            descriptor['context_admission'] and descriptor['binding_continuity_ref'] and
            descriptor['role_id']=='VALIDATION' and descriptor['binding_hash']==proposal['new_binding']['binding_hash'] and
            window['request']['subject']==proposal['fixed_subject'] and
            descriptor['candidate_ref']==proposal['fixed_subject']['candidate_ref'],
            'ORIGINAL_VALIDATION_ACTION_OWNER_REQUIRED')
    value=json.loads(read_ref(ref));attempt=window['attempt']
    require(value['input_identity']==attempt['input_identity'] and
            value['generation_id']==attempt['generation_id'] and
            value['operation_identity']==attempt['operation_identity'] and
            value['subject']==window['request']['subject'], 'ORIGINAL_RESERVATION_IMAGE_CHANGED')
    return value


@contextmanager
def _completion_window(role,reservation):
    """Original U4 owner: one existing raw fact, no callback or Role recovery."""
    _require_no_action_scope()
    from .role_authority import RoleExecution,_sign,wire
    from .context_qualification import _registered_emission_fact
    from .binding_continuity import read
    import hmac
    require(type(role) is RoleExecution,'ORIGINAL_VALIDATION_COMPLETION_OWNER_REQUIRED')
    descriptor=role.descriptor();runtime=role._working.runtime
    require(descriptor['role_id']=='VALIDATION' and descriptor.get('context_admission') and
            descriptor.get('binding_continuity_ref') and
            getattr(runtime,'_e2_live_roles',{}).get(descriptor['domain_roots']['production']) is role,
            'ORIGINAL_VALIDATION_COMPLETION_OWNER_REQUIRED')
    proposal=read(descriptor['binding_continuity_ref'])['proposal']
    workspace=Path(proposal['workspace'])
    state=json.loads((workspace/'human-decisions/working.json').read_text())
    require(state.get('working_hash')==canonical_hash({k:v for k,v in state.items() if k!='working_hash'}),
            'CONTINUITY_HISTORY_CHANGED')
    matches=[]
    for entry in state.get('e2_context_delegations',{}).values():
        for fact in entry.get('emissions',{}).values():
            if fact['admission_id']!=descriptor['context_admission']['admission_id'] or fact['role_id']!='VALIDATION':continue
            row,_=_registered_emission_fact(proposal,fact['ref'])
            if row['kind']!='VALIDATION_RESULT':continue
            try:body=json.loads(row['claim'])
            except ValueError:continue
            if body.get('schema_version')!='AIPE_VALIDATION_EVIDENCE_V1':continue
            payload=body['payload']
            if payload.get('attempt',{}).get('reservation_ref')!=reservation:continue
            require(hmac.compare_digest(row['issuer_seal'],_sign(wire({k:v for k,v in row.items() if k!='issuer_seal'}))),
                    'COMPLETION_ORIGINAL_ISSUER_NOT_CURRENT')
            matches.append((fact['ref'],payload))
    require(len(matches)==1,'ORIGINAL_ACTION_RESULT_NOT_PROVEN')
    ref,payload=matches[0]
    window={'role':role,'reservation':reservation,'request':deepcopy(payload['request']),
            'attempt':deepcopy(payload['attempt']),'phase':'COMPLETING','raw_ref':ref}
    token=_COMPLETION.set(window)
    try:
        _owned_reservation(proposal,reservation)
        yield
    finally:_COMPLETION.reset(token)


def _check_action_emission(role,kind,claim):
    require(_COMPLETION.get() is None,'COMPLETION_WINDOW_CANNOT_EMIT_OR_EXECUTE')
    window=_ACTION.get()
    if window is None:return
    require(window['role'] is role and window['phase']=='FINALIZE' and kind=='VALIDATION_RESULT',
            'ORIGINAL_ACTION_ARBITRARY_EMISSION_DENIED')
    body=json.loads(claim)
    require(body.get('schema_version')=='AIPE_VALIDATION_EVIDENCE_V1' and
            body.get('original_producer')=='VALIDATION' and body.get('kind')=='VALIDATION_RESULT' and
            body.get('payload')==window['raw_payload'] and
            body.get('subject')==window['request']['subject'] and
            body.get('input_evidence')==[window['request']['contract_ref']],
            'ORIGINAL_ACTION_RAW_IMAGE_CHANGED')


def _owned_raw_fact(proposal,ref):
    from .context_qualification import _CONTEXT_EMISSION
    pending=_CONTEXT_EMISSION.get();window=_ACTION.get()
    require(pending is not None and window is not None and pending['role'] is window['role'] and
            pending['ref']==ref,'UNREGISTERED_CONTEXT_EMISSION')
    row=json.loads(read_ref(ref))
    require(row==pending['row'],'ORIGINAL_ACTION_RAW_IMAGE_CHANGED')
    _check_action_emission(window['role'],row['kind'],row['claim'])
    _owned_reservation(proposal,window['reservation'])
    return row


MAX_AUTOMATIC_VALIDATION_ATTEMPTS=3
MAX_META_VALIDATION_DEPTH=1
RECOVERY_BY_OUTCOME={
 'SUCCESS':'NO_RECOVERY_NEEDED','SUCCESS_WITH_CONCERNS':'HUMAN_DECISION_REQUIRED',
 'NEEDS_CORRECTIVE':'CORRECTIVE_REQUIRED','INVALID_EVIDENCE':'EVIDENCE_RECONSTRUCTION_REQUIRED',
 'INTERRUPTED':'BLOCKED_NO_AUTOMATIC_RECOVERY','NEEDS_HUMAN_DECISION':'HUMAN_DECISION_REQUIRED',
 'BLOCKED':'BLOCKED_NO_AUTOMATIC_RECOVERY'}
KINDS={'ORIGINAL','CORRECTIVE_VALIDATION','INDEPENDENT_REVIEW','FOCUSED_REVIEW','META_VALIDATION'}
CONTINUITY_PROFILE='LOCAL_POSIX_PROCESS_CRASH_V1'


def local_persistence_observation(root):
    """Concrete measured support: Darwin local APFS, process crash only.

    statfs64 layout and MNT_LOCAL are from the native sys/mount.h contract.
    No environment label can turn a remote filesystem into local support.
    """
    require(sys.platform=='darwin','CONTINUITY_FILESYSTEM_UNSUPPORTED')
    import ctypes
    class StatFS64(ctypes.Structure):
        _fields_=[('bsize',ctypes.c_uint32),('iosize',ctypes.c_int32),
            ('blocks',ctypes.c_uint64),('bfree',ctypes.c_uint64),('bavail',ctypes.c_uint64),
            ('files',ctypes.c_uint64),('ffree',ctypes.c_uint64),('fsid',ctypes.c_int32*2),
            ('owner',ctypes.c_uint32),('type',ctypes.c_uint32),('flags',ctypes.c_uint32),
            ('subtype',ctypes.c_uint32),('typename',ctypes.c_char*16),
            ('mountpoint',ctypes.c_char*1024),('mounted_from',ctypes.c_char*1024),
            ('flags_ext',ctypes.c_uint32),('reserved',ctypes.c_uint32*7)]
    path=Path(root).resolve()
    while not path.exists():path=path.parent
    native=ctypes.CDLL(None,use_errno=True)
    statfs=native.statfs64;statfs.argtypes=[ctypes.c_char_p,ctypes.POINTER(StatFS64)];statfs.restype=ctypes.c_int
    value=StatFS64()
    require(statfs(os.fsencode(path),ctypes.byref(value))==0,'CONTINUITY_FILESYSTEM_UNVERIFIED')
    typename=value.typename.decode('ascii')
    require(value.flags & 0x00001000 and typename=='apfs','CONTINUITY_FILESYSTEM_UNSUPPORTED')
    return {'platform':'Darwin','filesystem':typename,'fsid':list(value.fsid),
        'mountpoint':os.fsdecode(value.mountpoint),'local':True,
        'support':'PROCESS_CRASH_ONLY','power_loss_qualified':False,'distributed_qualified':False}


def _owned_terminal_temporary(path):
    """One original writer image; no directory-wide pending exception."""
    import stat,hashlib
    marker=_ATTEMPT_PUBLICATION.get()
    if marker is None or Path(path)!=marker['temporary']:return False
    window=_ACTION.get() or _COMPLETION.get()
    require(window is marker['window'] and window['role'] is marker['role'] and
            window['reservation']==marker['reservation'] and window['phase']=='TERMINAL',
            'ORIGINAL_TERMINAL_WINDOW_CHANGED')
    from .role_authority import RoleExecution
    role=marker['role']
    require(type(role) is RoleExecution,'ORIGINAL_TERMINAL_OWNER_CHANGED')
    descriptor=role.descriptor()
    require(getattr(role._working.runtime,'_e2_live_roles',{}).get(descriptor['domain_roots']['production']) is role and
            descriptor['role_id']=='VALIDATION','ORIGINAL_TERMINAL_OWNER_CHANGED')
    target=marker['target'];temporary=marker['temporary']
    require(target==Path(marker['reservation']['ref']).with_suffix('.terminal') and
            target.parent.parent==Path(descriptor['domain_roots']['evidence'])/'.continuity-attempts' and
            temporary.parent==target.parent and temporary.name.startswith('.pending-') and
            not any(parent.is_symlink() for parent in [temporary,*temporary.parents]) and
            stat.S_ISREG(temporary.stat().st_mode), 'ORIGINAL_TERMINAL_TEMPORARY_INVALID')
    data=temporary.read_bytes()
    require(data==marker['image'] and hashlib.sha256(data).hexdigest()==marker['sha256'] and
            json.loads(data)=={'reservation_ref':marker['reservation'],'result_ref':marker['result_ref']},
            'ORIGINAL_TERMINAL_IMAGE_CHANGED')
    return True


def _terminal_final_fence(marker):
    require(_owned_terminal_temporary(marker['temporary']),'ORIGINAL_TERMINAL_TEMPORARY_INVALID')
    role=marker['role'];window=marker['window']
    role._fresh()
    reserved=json.loads(read_ref(marker['reservation']))
    record=read_record(marker['result_ref'],context_owner=role._working)
    payload=record['payload']
    require(record['subject']==reserved['subject']==window['request']['subject'] and
            payload['attempt']['reservation_ref']==marker['reservation'] and
            payload['attempt']['generation_id']==reserved['generation_id'] and
            payload['attempt']['input_identity']==reserved['input_identity'] and
            payload['attempt']['operation_identity']==reserved['operation_identity'],
            'ATTEMPT_RESULT_BINDING_INVALID')
    from .validation_evidence import completion_view
    complete=completion_view(role,marker['result_ref'],request_value=window['request'],
                             input_identity=reserved['input_identity'])
    require(complete['conditions']['exact_subject_known'] and complete['conditions']['evidence_available'] and
            complete['conditions']['current_owner_recognizes_result'], 'TERMINAL_CURRENT_OWNER_RECOGNITION_REQUIRED')
    if _COMPLETION.get() is not None:
        require(complete['completeness']=='COMPLETE','SIX_CONDITION_COMPLETION_REQUIRED')
    # Failure evidence remains failure evidence. A terminal never grants completion.
    role._fresh();read_ref(marker['reservation']);read_ref(marker['result_ref'])
    require(_owned_terminal_temporary(marker['temporary']),'ORIGINAL_TERMINAL_TEMPORARY_INVALID')


def _publish_attempt(path, value, *, _terminal_owner=None):
    """Original attempt-owner publication; failed/pending writes never refund usage."""
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    require(_ATTEMPT_PUBLICATION.get() is None,'TERMINAL_PUBLICATION_REENTRY_DENIED')
    fd,name=tempfile.mkstemp(prefix='.pending-',dir=path.parent)
    token=None
    try:
        with os.fdopen(fd,'w') as stream:
            json.dump(value,stream,sort_keys=True,separators=(',',':'))
            stream.flush();os.fsync(stream.fileno())
        if _terminal_owner is not None:
            import hashlib
            window=_ACTION.get() or _COMPLETION.get()
            require(window is _terminal_owner and value=={'reservation_ref':window['reservation'],
                    'result_ref':window['terminal_result_ref']},'ORIGINAL_TERMINAL_WINDOW_CHANGED')
            image=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
            marker={'window':window,'role':window['role'],'reservation':window['reservation'],
                    'result_ref':window['terminal_result_ref'],'target':path,'temporary':Path(name),
                    'image':image,'sha256':hashlib.sha256(image).hexdigest()}
            token=_ATTEMPT_PUBLICATION.set(marker)
            _terminal_final_fence(marker)
        os.link(name,path)
        directory=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if token is not None:_ATTEMPT_PUBLICATION.reset(token)
        if os.path.exists(name):os.unlink(name)
    return pin(path)


def attempt_history(root, operation):
    """Bounded owner history. No context/generation is part of the operation key."""
    directory=Path(root)/'.continuity-attempts'/operation
    require(len(operation)==64 and all(c in '0123456789abcdef' for c in operation),
            'ATTEMPT_OPERATION_IDENTITY_REQUIRED')
    require(not directory.parent.is_symlink(),'ATTEMPT_HISTORY_PATH_INVALID')
    if not directory.exists():return []
    require(not directory.is_symlink(),'ATTEMPT_HISTORY_PATH_INVALID')
    paths=sorted(directory.glob('*.attempt'))
    require(len(paths)<=4096,'ATTEMPT_HISTORY_BOUNDED_INPUT_REQUIRED')
    require(all(_owned_terminal_temporary(path) for path in directory.glob('.pending-*')),
            'ATTEMPT_PUBLICATION_UNKNOWN')
    records=[]
    for ordinal,path in enumerate(paths,1):
        ref=pin(path);value=json.loads(read_ref(ref))
        require(value.get('schema_version')=='AIPE_VALIDATION_RESERVATION_V1'
            and value.get('operation_identity')==operation and value.get('ordinal')==ordinal
            and path.name==f'{ordinal:08d}.attempt', 'ATTEMPT_HISTORY_INVALID')
        body={k:v for k,v in value.items() if k!='identity'}
        require(canonical_hash(body)==value['identity'] and
            value['predecessor']==(records[-1]['ref'] if records else None), 'ATTEMPT_HISTORY_LINEAGE_INVALID')
        records.append({'ref':ref,'value':value})
    return records


def continuity_safety_identity(contract):
    # A display claim rename cannot create a new budget for identical work.
    return canonical_hash({k:contract.get(k) for k in
        ('subject','authority_kind','expected','source_refs','validation_definition_revision')})


def check_attempt_lineage(root, attempt, request, contract):
    namespace=Path(root)/'.continuity-attempts'
    require(not namespace.is_symlink(),'ATTEMPT_HISTORY_PATH_INVALID')
    if namespace.exists():
        operations=list(namespace.iterdir())
        require(len(operations)<=4096,'ATTEMPT_HISTORY_BOUNDED_INPUT_REQUIRED')
        for directory in operations:
            require(directory.is_dir() and not directory.is_symlink(),'ATTEMPT_HISTORY_PATH_INVALID')
            for row in attempt_history(root,directory.name):
                value=row['value']
                # semantic_operation has revalidated this provenance through
                # the original Role handoff and pinned workflow. Root identity
                # still binds the claim, so renaming a claim cannot use it.
                authorized_stage=(attempt.get('transition_provenance') is not None and
                    value['canonical_operation_root']==attempt['canonical_operation_root'])
                require(not (value['subject']==request['subject'] and
                    value.get('safety_contract_identity')==continuity_safety_identity(contract) and
                    value['operation_identity']!=attempt['operation_identity'] and
                    not authorized_stage), 'CLAIM_ALIAS_CANNOT_RESET_ATTEMPTS')
    legacy=[]
    for ref in attempt['prior_attempt_refs']:
        payload=read_record(ref)['payload']
        reserved=payload.get('attempt',{}).get('reservation_ref')
        if reserved:read_ref(reserved)
        else:legacy.append(payload)
    if contract.get('governance',{}).get('continuity') is True or namespace.exists():
        require_legacy_sequence(legacy)


def require_legacy_usage(payload):
    """Missing historical counters are UNKNOWN, never an initial budget."""
    prior=payload.get('attempt',{})
    require(type(payload.get('validation_started')) is bool and
        type(prior.get('attempt_number')) is int and prior['attempt_number']>0 and
        all(isinstance(prior.get(key),str) and prior[key] for key in
            ('operation_identity','generation_id','input_identity')),
        'LEGACY_ATTEMPT_USAGE_UNKNOWN')


def require_legacy_sequence(payloads):
    for ordinal,payload in enumerate(payloads,1):
        require_legacy_usage(payload)
        require(payload['attempt']['attempt_number']==ordinal,
            'LEGACY_ATTEMPT_HISTORY_INCOMPLETE_USAGE_UNKNOWN')


def reserve_attempt(root, attempt, request, *, legacy_refs, owner_limit=None):
    """Called only by the original action owner while holding .validation.lock."""
    require(os.name=='posix' and attempt['environment'].get('persistence_profile')==CONTINUITY_PROFILE,
            'CONTINUITY_PERSISTENCE_UNQUALIFIED')
    persistence=local_persistence_observation(root)
    owner_limit=2 if owner_limit is None else owner_limit
    require(type(owner_limit) is int and owner_limit>=0,'OWNER_ATTEMPT_LIMIT_INVALID')
    require_legacy_sequence([read_record(ref)['payload'] for ref in legacy_refs])
    operation=attempt['operation_identity'];rows=attempt_history(root,operation)
    if rows:
        # Any reserved action lacking owner terminal proof remains unresolved,
        # even when a rewritten environment claims the effect is now NONE.
        for row in rows:
            terminal=Path(row['ref']['ref']).with_suffix('.terminal')
            require(terminal.is_file(),'RESERVED_ACTION_UNRESOLVED')
            value=json.loads(read_ref(pin(terminal)))
            require(value.get('reservation_ref')==row['ref'] and value.get('result_ref'),
                    'ATTEMPT_TERMINAL_INVALID')
            result=read_record(value['result_ref'])
            require(result['payload']['attempt'].get('reservation_ref')==row['ref'],
                    'ATTEMPT_TERMINAL_BINDING_INVALID')
            require(result['payload'].get('action_completion',{}).get('effect')
                in {'NONE','RESOLVED'}, 'UNKNOWN_ACTION_EFFECT_STICKY')
        require(rows[0]['value']['owner_limit']==owner_limit,'OWNER_ATTEMPT_LIMIT_CHANGED')
        require(rows[0]['value']['legacy_refs']==legacy_refs[:len(rows[0]['value']['legacy_refs'])],
                'ATTEMPT_LEGACY_LINEAGE_CHANGED')
    count=len(rows)+(len(rows[0]['value']['legacy_refs']) if rows else len(legacy_refs))
    limit=owner_limit
    if attempt.get('human_extra_admitted') is True and attempt.get('retry_authorization_id') and owner_limit>0:limit+=1
    require(count<limit,'AUTOMATIC_ATTEMPT_BUDGET_EXHAUSTED')
    body={'schema_version':'AIPE_VALIDATION_RESERVATION_V1','operation_identity':operation,
        'canonical_operation_root':attempt['canonical_operation_root'],'ordinal':len(rows)+1,
        'subject':request['subject'],'contract_identity':validation_contract_identity(json.loads(read_ref(request['contract_ref']))),
        'safety_contract_identity':continuity_safety_identity(json.loads(read_ref(request['contract_ref']))),
        'input_identity':attempt['input_identity'],'generation_id':attempt['generation_id'],
        'predecessor':rows[-1]['ref'] if rows else None,'legacy_refs':legacy_refs if not rows else rows[0]['value']['legacy_refs'],
        'owner_limit':owner_limit,'used_before':count,'consumed_usage':count+1,
        'persistence_observation':persistence,
        'retry_authorization_id':attempt.get('retry_authorization_id')}
    ref=_publish_attempt(Path(root)/'.continuity-attempts'/operation/f'{len(rows)+1:08d}.attempt',
                         {**body,'identity':canonical_hash(body)})
    window=_ACTION.get()
    if window is not None:
        require(window['reservation'] is None and window['request']==request,
                'ORIGINAL_RESERVATION_DUPLICATE_OR_REQUEST_CHANGED')
        window['reservation']=ref;window['attempt']=deepcopy(attempt);window['phase']='RESERVED'
    return ref


def commit_attempt(reservation, result_ref):
    value=json.loads(read_ref(reservation));record=read_record(result_ref)
    p=record['payload']
    require(record['subject']==value['subject'] and p['attempt'].get('reservation_ref')==reservation
        and p['attempt']['generation_id']==value['generation_id'], 'ATTEMPT_RESULT_BINDING_INVALID')
    window=_ACTION.get() or _COMPLETION.get()
    if window is not None:
        require(_ATTEMPT_PUBLICATION.get() is None and window['reservation']==reservation and
                window['phase'] in {'FINALIZE','COMPLETING'},'ORIGINAL_TERMINAL_WINDOW_CHANGED')
        phase=window['phase'];window['phase']='TERMINAL';window['terminal_result_ref']=result_ref
        try:
            return _publish_attempt(Path(reservation['ref']).with_suffix('.terminal'),
                {'reservation_ref':reservation,'result_ref':result_ref},_terminal_owner=window)
        finally:
            window['phase']=phase;window.pop('terminal_result_ref',None)
    return _publish_attempt(Path(reservation['ref']).with_suffix('.terminal'),
        {'reservation_ref':reservation,'result_ref':result_ref})


def recover_attempts(role, operation):
    """Fresh owner recognition of persisted facts; never restore a Role or cursor."""
    role._fresh();root=role.descriptor()['domain_roots']['evidence']
    rows=attempt_history(root,operation)
    return {'operation_identity':operation,'reservations':[r['ref'] for r in rows],
        'consumed_usage':rows[-1]['value']['consumed_usage'] if rows else 'UNKNOWN',
        'runtime_resume':False,'execution_authorization':False}


def complete_reserved_attempt(role, reservation):
    """U4: locate original owner evidence and commit its terminal, without callback."""
    _require_no_action_scope()
    from .binding_continuity import writer_lock
    with writer_lock(role._working.runtime):
        if role.descriptor().get('context_admission') and role.descriptor().get('binding_continuity_ref'):
            with _completion_window(role,reservation):
                from .validation_evidence import context_consumption
                with context_consumption(role):
                    return _complete_reserved_attempt_locked(role,reservation)
        return _complete_reserved_attempt_locked(role,reservation)


def _complete_reserved_attempt_locked(role,reservation):
    role._fresh();root=Path(role.descriptor()['domain_roots']['evidence']).resolve()
    require(Path(reservation['ref']).resolve().is_relative_to(root/'.continuity-attempts'),
            'RESERVATION_OUTSIDE_ORIGINAL_OWNER')
    reserved=json.loads(read_ref(reservation))
    rows=attempt_history(root,reserved['operation_identity'])
    require(any(row['ref']==reservation for row in rows),'RESERVATION_NOT_IN_OWNER_HISTORY')
    records,invalid,_=stable_records(root)
    require(not invalid,'INVALID_HISTORY_REQUIRES_RECONSTRUCTION')
    matches=[row for row in records if row['kind']=='VALIDATION_RESULT' and
        row['payload'].get('attempt',{}).get('reservation_ref')==reservation]
    require(len(matches)==1,'ORIGINAL_ACTION_RESULT_NOT_PROVEN')
    record=matches[0];p=record['payload']
    from .validation_evidence import completion_view
    complete=completion_view(role,record['source_ref'],request_value=p['request'],
        input_identity=p['attempt']['input_identity'])
    require(complete['completeness']=='COMPLETE','SIX_CONDITION_COMPLETION_REQUIRED')
    terminal=Path(reservation['ref']).with_suffix('.terminal')
    if terminal.exists():
        value=json.loads(read_ref(pin(terminal)))
        require(value=={'reservation_ref':reservation,'result_ref':record['source_ref']},
                'ATTEMPT_TERMINAL_BINDING_INVALID')
        return pin(terminal)
    role._fresh()
    return commit_attempt(reservation,record['source_ref'])


def contract_lineage(r, contract):
    # Expected-value revisions and source wrappers remain in this contract family.
    # A different family needs a different formally bound claim, not a display label.
    return {'claim_id': r['claim_id'], 'owner': 'VERSIONED_OR_APPROVED_VALIDATION_CONTRACT'}


def operation_root(r, contract):
    return canonical_hash({'subject': r['subject'], 'contract_lineage': contract_lineage(r, contract),
        'workflow_owner': 'WorkingContext.requirement_authority/validated_role_handoff',
        'recovery_boundary': 'SUBJECT_CLAIM_VALIDATION'})


def operation_identity(r, contract):
    return canonical_hash({'root': operation_root(r, contract),
        'authorized_semantic_domain': 'VALIDATION', 'stage': 'ROOT'})


def _transition(role, predecessor_ref, transition_id, policy_ref=None):
    d=role.descriptor();require(d['role_id']=='VALIDATION', 'VALIDATION_ROLE_REQUIRED')
    role._fresh()
    from .role_authority import _sign, wire
    raw=json.loads(read_ref(predecessor_ref))
    require(hmac.compare_digest(raw.get('issuer_seal',''),_sign(wire({k:v for k,v in raw.items() if k!='issuer_seal'})))
        and raw.get('issuer')=='VALIDATION' and raw.get('scope')==d['authority_scope'],
        'UNISSUED_TRANSITION_PREDECESSOR')
    predecessor=read_record(predecessor_ref)
    require(predecessor['kind']=='VALIDATION_RESULT', 'TRANSITION_PREDECESSOR_REQUIRED')
    p=predecessor['payload'];request=p['request']
    from .validation_evidence import subject
    require(predecessor['subject']==subject(role), 'TRANSITION_SUBJECT_MISMATCH')
    require(p['validation_started'] and p['unified_outcome']['outcome_code']=='SUCCESS'
        and p['precondition_result']['status']=='READY', 'TRANSITION_SUCCESS_REQUIRED')
    contract=json.loads(read_ref(request['contract_ref']))
    family=contract_lineage(request,contract);root=operation_root(request,contract)
    previous=p.get('attempt',{});source=previous.get('authorized_semantic_domain','VALIDATION')
    matches=[]
    for ref in d.get('validation_workflow_refs',[]):
        if policy_ref is not None and ref!=policy_ref:continue
        policy=json.loads(read_ref(ref))
        require(policy.get('schema_version')=='AIPE_VALIDATION_WORKFLOW_V1'
            and policy.get('project_ref')==request['subject']['project_ref']
            and policy.get('candidate_ref')==request['subject']['candidate_ref'], 'TRANSITION_POLICY_BINDING_INVALID')
        for edge in policy.get('transitions',[]):
            if edge.get('transition_id')==transition_id and edge.get('from_domain')==source:
                require(edge.get('contract_lineage')==family and edge.get('to_domain') in {'VALIDATION','QUALIFICATION'}
                    and edge['to_domain']!=source, 'TRANSITION_CONTRACT_INVALID')
                matches.append((ref,edge))
    require(len(matches)==1, 'TRUSTED_WORKFLOW_TRANSITION_REQUIRED')
    ref,edge=matches[0]
    # Reauthorizing the same stage from another successful retry is idempotent.
    predecessor_operation=previous.get('operation_identity') if previous.get('canonical_operation_root') else operation_identity(request,contract)
    identity=canonical_hash({'root':root,'predecessor_operation':predecessor_operation,
        'workflow_ref':ref,'transition_id':transition_id,'authorized_semantic_domain':edge['to_domain']})
    return {'canonical_operation_root':root,'operation_identity':identity,
        'authorized_semantic_domain':edge['to_domain'],'predecessor_ref':predecessor_ref,
        'workflow_ref':ref,'transition_id':transition_id,'predecessor_operation_identity':predecessor_operation,
        'validation_contract_identity':validation_contract_identity(contract)}


def validation_contract_identity(contract):
    # Bind formal definition and source refs; diagnostic wrappers are not authority.
    return canonical_hash({k:contract.get(k) for k in
        ('subject','claim_id','authority_kind','expected','source_refs','validation_definition_revision')})


def authorize_stage(role, predecessor_ref, transition_id):
    # Only an already-admitted Role can carry this provenance. Request JSON cannot.
    return _transition(role,predecessor_ref,transition_id)


def semantic_operation(role,r,contract):
    require(not any(k in r for k in ('semantic_transition','transition_provenance','authorized_semantic_domain',
                                    'canonical_operation_root')), 'REQUEST_CANNOT_ISSUE_TRANSITION_AUTHORITY')
    stage=(role.descriptor().get('handoff') or {}).get('validation_stage')
    root=operation_root(r,contract)
    if stage is None:
        return {'canonical_operation_root':root,'operation_identity':operation_identity(r,contract),
            'requested_domain':r.get('domain','VALIDATION'),'authorized_semantic_domain':'VALIDATION',
            'transition_provenance':None}
    fresh=_transition(role,stage['predecessor_ref'],stage['transition_id'],stage['workflow_ref'])
    require(fresh==stage and fresh['canonical_operation_root']==root
        and fresh['validation_contract_identity']==validation_contract_identity(contract), 'TRANSITION_LINEAGE_MISMATCH')
    return {**fresh,'requested_domain':r.get('domain','VALIDATION'),'transition_provenance':fresh}


def environment(contract):
    path=contract.get('governance',{}).get('environment_path')
    if not path:return {'status':'LEGACY_RECOVERY_UNCLASSIFIED','ref':None,'external_effect':'UNKNOWN'}
    ref=pin(path);value=json.loads(read_ref(ref))
    require(value.get('external_effect') in {'NONE','RESOLVED','UNKNOWN'},'ENVIRONMENT_EFFECT_STATE_REQUIRED')
    require(isinstance(value.get('capabilities'),list) and bool(value.get('generation')),'ENVIRONMENT_IDENTITY_REQUIRED')
    return {'status':'COMPLETE','ref':ref,**value}


def recovery_disposition(previous, *, unchanged_subject, unchanged_contract, preconditions_ready,
                         material_changed, environment_changed, effect_clear, attempts, human_extra=False):
    p=previous['payload'];out=p['unified_outcome']['outcome_code'];failure=p['failure_classification']
    disposition=RECOVERY_BY_OUTCOME.get(out,'BLOCKED_NO_AUTOMATIC_RECOVERY');permitted=False
    reason='OUTCOME_POLICY'
    if failure=='PRODUCT_BEHAVIOR_FAILURE':disposition='CORRECTIVE_REQUIRED';reason='PRODUCT_REQUIRES_CORRECTIVE'
    elif failure=='VALIDATION_EXPECTATION_DEFECT':disposition='CORRECTIVE_REQUIRED';reason='VALIDATION_OWNED_CORRECTIVE_NEW_GENERATION'
    elif failure=='EVIDENCE_INTEGRITY_FAILURE':disposition='EVIDENCE_RECONSTRUCTION_REQUIRED';reason='PRESERVE_INVALID_SOURCE_NEW_GENERATION'
    elif failure=='ENVIRONMENT_TOOL_CAPABILITY_LIMITATION' and material_changed and preconditions_ready:
        disposition='REVALIDATION_REQUIRED';permitted=True;reason='CAPABILITY_OR_ENVIRONMENT_CHANGED'
    elif failure=='HOST_OR_RUNTIME_VALIDATION_INTERRUPTION':
        permitted=all((unchanged_subject,unchanged_contract,preconditions_ready,material_changed,effect_clear))
        disposition='HOST_RETRY_PERMITTED' if permitted else 'BLOCKED_NO_AUTOMATIC_RECOVERY'
        reason='NEW_VALIDATION_OPERATION_ONLY' if permitted else 'INTERRUPTION_SAFETY_OR_CHANGE_NOT_PROVEN'
    elif out=='SUCCESS':permitted=True
    if permitted and attempts>=MAX_AUTOMATIC_VALIDATION_ATTEMPTS and not human_extra:
        permitted=False;disposition='HUMAN_DECISION_REQUIRED';reason='AUTOMATIC_ATTEMPT_BUDGET_EXHAUSTED'
    return {'disposition':disposition,'retry_permitted':permitted,'reason':reason,
        'next_role':'VALIDATION_OWNED_CORRECTIVE' if failure=='VALIDATION_EXPECTATION_DEFECT' else
            'CORRECTIVE' if failure=='PRODUCT_BEHAVIOR_FAILURE' else 'HUMAN' if disposition=='HUMAN_DECISION_REQUIRED' else 'STOP',
        'original_outcome':out,'failure_classification':failure,'automatic_action':False,'runtime_resume':False}


def admission(role,r,pre,provider,contract):
    require(r['validation_kind'] in KINDS,'VALIDATION_KIND_REQUIRED')
    try:env=environment(contract) if contract else {'status':'LEGACY_RECOVERY_UNCLASSIFIED','ref':None,'external_effect':'UNKNOWN'}
    except (OSError,ValueError,KeyError,TypeError) as exc:env={'status':'INVALID','ref':None,'external_effect':'UNKNOWN','diagnostic':str(exc)}
    records,invalid,generation=stable_records(role.descriptor()['domain_roots']['evidence'])
    from aipe_vnext_m2.inspection.current_issues import current_issue_view
    issues=current_issue_view(role.descriptor()['domain_roots']['evidence'],current_subject=r['subject']).to_dict()
    semantic=semantic_operation(role,r,contract)
    operation=semantic['operation_identity']
    # Read legacy evidence conservatively by subject/claim, never trust its old domain hash.
    history=[v for v in records if v['kind']=='VALIDATION_RESULT' and v['subject']==r['subject']
        and v['payload']['request']['claim_id']==r['claim_id']]
    prior=[v for v in history if (v['payload'].get('attempt',{}).get('operation_identity')==operation
        if v['payload'].get('attempt',{}).get('canonical_operation_root') else
        semantic['transition_provenance'] is None)]
    history.sort(key=lambda v:(v['created_at'],v['ordering_id']))
    prior.sort(key=lambda v:(v['created_at'],v['ordering_id']))
    context=pre['provenance'].get('thread_id')
    same=[v for v in prior if v['provenance']['thread_id']==context]
    inputs={'environment':env.get('ref'),'capabilities':sorted(provider.capabilities),
        'preconditions':[(c['check'],c['status']) for c in pre['checks']]}
    binding={'operation_identity':operation,'prior_refs':[v['source_ref'] for v in prior],
        'next_attempt':len(prior)+1,'subject':r['subject'],'input_identity':canonical_hash(inputs)}
    extra=False
    if r.get('retry_authorization_id'):
        from .human_risk import explicit_retry_authorization
        extra=explicit_retry_authorization(role._working.runtime,r['retry_authorization_id'],binding)
        require(extra,'RETRY_HUMAN_AUTHORIZATION_INVALID')
    from .validation_evidence import resolve_validation_ancestry
    ancestry=resolve_validation_ancestry(contract,r)
    depth=ancestry['depth']
    parent=read_record(r['parent_validation_ref']) if r.get('parent_validation_ref') else None
    disposition={'disposition':'NO_RECOVERY_NEEDED','retry_permitted':True,'reason':'INITIAL_VALIDATION','automatic_action':False,'runtime_resume':False}
    if r['validation_kind']=='CORRECTIVE_VALIDATION' and r.get('parent_validation_ref') and parent['payload']['failure_classification']=='VALIDATION_EXPECTATION_DEFECT':
        require(parent['subject']==r['subject'] and contract.get('validation_definition_revision',1)>
                json.loads(read_ref(parent['payload']['request']['contract_ref'])).get('validation_definition_revision',1),
                'VALIDATION_DEFINITION_CHANGE_REQUIRED')
        latest=next((v for v in reversed(prior) if v['payload']['validation_started']),None)
        require(latest is not None and latest['source_ref']==parent['source_ref'],
                'FIXTURE_PARENT_NOT_LATEST_OPERATION_FAILURE')
        disposition.update(disposition='REVALIDATION_REQUIRED',reason='VALIDATION_OWNED_DEFINITION_CORRECTED_NEW_GENERATION')
    fixture_corrective=(r['validation_kind']=='CORRECTIVE_VALIDATION' and parent is not None
        and parent['payload']['failure_classification']=='VALIDATION_EXPECTATION_DEFECT')
    if same and not fixture_corrective:
        old=next((v for v in reversed(same) if v['payload']['validation_started']),same[-1]);attempts=sum(v['payload']['validation_started'] for v in same)
        disposition=recovery_disposition(old,unchanged_subject=old['subject']==r['subject'],unchanged_contract=True,
            preconditions_ready=pre['status']=='READY',material_changed=old['payload']['attempt']['input_identity']!=canonical_hash(inputs),
            environment_changed=old['payload']['attempt'].get('environment',{}).get('ref')!=env.get('ref'),
            effect_clear=env.get('external_effect') in {'NONE','RESOLVED'},attempts=attempts,human_extra=extra)
    if r['validation_kind'] in {'INDEPENDENT_REVIEW','FOCUSED_REVIEW'}:
        from .validation_evidence import producer_provenance
        origin=producer_provenance(r['producer_provenance_ref'],r['subject'])
        require(context!=origin['thread_id'],'INDEPENDENT_REVIEW_CONTEXT_REQUIRED')
    if invalid:
        disposition={'disposition':'EVIDENCE_RECONSTRUCTION_REQUIRED','retry_permitted':False,
            'reason':'INVALID_HISTORY_REQUIRES_PINNED_RECONSTRUCTION','automatic_action':False,'runtime_resume':False}
    replacements=r.get('replaces_invalid_refs',[])
    replacement_snapshots=[]
    if replacements:
        require(bool(invalid),'INVALID_SOURCE_NOT_OBSERVED')
        require({x['ref']['ref'] for x in invalid}=={x['ref'] for x in replacements},'RECONSTRUCTION_SOURCE_SET_MISMATCH')
        require(not same or old['payload']['failure_classification'] not in
            {'PRODUCT_BEHAVIOR_FAILURE','VALIDATION_EXPECTATION_DEFECT','AUTHORITY_PRECONDITION_FAILURE',
             'HOST_OR_RUNTIME_VALIDATION_INTERRUPTION'},'RECONSTRUCTION_CANNOT_BYPASS_RECOVERY_OWNER')
        # Preserve exact invalid bytes and the originally expected digest; never overwrite.
        for ref in replacements:
            current=pin(ref['ref']);require(current['sha256']!=ref['sha256'],'SOURCE_NOT_INVALID')
            replacement_snapshots.append({'original_invalid_ref':ref,'observed_invalid_ref':current})
        require(all(any(x['ref']['ref']==r0['ref'] for r0 in replacements) for x in invalid),'UNACCOUNTED_INVALID_HISTORY')
        disposition={'disposition':'EVIDENCE_RECONSTRUCTION_REQUIRED','retry_permitted':True,
            'reason':'EXPLICIT_NEW_GENERATION_ORIGINAL_INVALID_BYTES_RETAINED','automatic_action':False,'runtime_resume':False}
    if issues['status']!='COMPLETE' and not replacements:
        disposition.update(disposition='EVIDENCE_RECONSTRUCTION_REQUIRED',retry_permitted=False,reason='CURRENT_ISSUE_VIEW_NOT_COMPLETE')
    if depth>MAX_META_VALIDATION_DEPTH:
        disposition={'disposition':'HUMAN_DECISION_REQUIRED','retry_permitted':False,'reason':'META_VALIDATION_DEPTH_EXCEEDED','automatic_action':False,'runtime_resume':False}
    if env['status']=='INVALID':disposition.update(disposition='BLOCKED_NO_AUTOMATIC_RECOVERY',retry_permitted=False,reason='INVALID_ENVIRONMENT_SOURCE')
    if semantic['transition_provenance'] is not None:
        predecessor_operation=semantic['predecessor_operation_identity']
        executed=[v for v in history if v['payload']['validation_started'] and (
            v['payload'].get('attempt',{}).get('operation_identity')==predecessor_operation or
            not v['payload'].get('attempt',{}).get('canonical_operation_root'))]
        if executed and executed[-1]['payload']['unified_outcome']['outcome_code']!='SUCCESS':
            disposition.update(disposition='BLOCKED_NO_AUTOMATIC_RECOVERY',retry_permitted=False,
                reason='PREDECESSOR_SUCCESS_SUPERSEDED_BY_FAILURE')
    if len(prior)>=MAX_AUTOMATIC_VALIDATION_ATTEMPTS and not extra:
        disposition.update(disposition='HUMAN_DECISION_REQUIRED',retry_permitted=False,reason='AUTOMATIC_ATTEMPT_BUDGET_EXHAUSTED')
    # Unknown effects are sticky across labels, contexts and environment rewrites.
    if env.get('external_effect')=='UNKNOWN' and history or any(
        v['payload'].get('attempt',{}).get('environment',{}).get('external_effect')=='UNKNOWN' or
        v['payload'].get('action_completion',{}).get('effect')=='UNKNOWN' or
        (v['payload'].get('observation') or {}).get('action_result',{}).get('effect')=='UNKNOWN' for v in history):
        disposition.update(disposition='BLOCKED_NO_AUTOMATIC_RECOVERY',retry_permitted=False,reason='UNKNOWN_EXTERNAL_EFFECT_STICKY')
    if extra and any(v['payload'].get('attempt',{}).get('retry_authorization_id')==r['retry_authorization_id'] for v in prior):
        require(False,'RETRY_HUMAN_AUTHORIZATION_INVALID')
    return {**semantic,'generation_id':uuid4().hex,'operation_identity':operation,'attempt_number':len(prior)+1,
        'predecessor_safety_refs':[v['source_ref'] for v in history if v not in prior],
        'prior_attempt_refs':[v['source_ref'] for v in prior],'validation_kind':r['validation_kind'],
        'parent_validation_ref':r.get('parent_validation_ref'),'validation_depth':depth,'canonical_ancestry':ancestry,
        'current_issue_view':issues,'risk_profile':(contract or {}).get('governance',{}).get('risk'),
        'environment':env,'input_identity':canonical_hash(inputs),'source_generation':generation,
        'retry_authorization_id':r.get('retry_authorization_id'),'retry_binding':binding,
        'human_extra_admitted':extra,
        'invalid_source_replacements':replacement_snapshots,'recovery_disposition':disposition}
