"""Pure inputs/locking helpers for the existing binding and workflow owners.

This module cannot accept continuity, issue roles, activate bindings or write
canonical state. Each accepting owner calls its own assessment entrypoint.
"""
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from .role_authority import require, AuthorityRejected
from .validation_evidence import pin, read_ref, verify_platform

_LOCK=ContextVar('binding_continuity_writer_lock',default=None)
_HISTORY_FRAME=ContextVar('original_readonly_historical_fact_frame',default=None)
SCHEMA = 'AIPE_PRIVATE_BINDING_CONTINUITY_V1'
SCOPES = frozenset({'facts', 'publisher', 'CORRECTIVE', 'VALIDATION', 'AUDIT'})


def read(value):
    return json.loads(read_ref(value))


def inventory(root):
    root = Path(root)
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()
            and not any(n in {'__pycache__', '.pytest_cache', '.DS_Store'} for n in p.parts)
            and p.suffix not in {'.pyc', '.pyo'}}


def paths(proposal, *, _historical=False):
    require(proposal.get('schema_version') == SCHEMA, 'CONTINUITY_TYPE_INVALID')
    require(not any(k in proposal for k in ('accepted', 'qualified', 'Role', 'token', 'capability')),
            'CONTINUITY_CALLER_AUTHORITY_INVALID')
    registry = Path(proposal['registry']).resolve(strict=True)
    workspace = Path(proposal['workspace']).resolve(strict=True)
    require(os.environ.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE') == '1' and
            registry == Path(os.environ.get('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT', '')).resolve()
            and workspace.parent == registry.parent, 'CONTINUITY_PRIVATE_FIXTURE_REQUIRED')
    require(not Path(proposal['workspace']).is_symlink() and not Path(proposal['registry']).is_symlink(),
            'CONTINUITY_SYMLINK_INVALID')
    require(Path(proposal['repository_root']).resolve() == workspace / 'candidate-repository',
            'CONTINUITY_PROJECT_OR_FIXTURE_MISMATCH')
    require(set(proposal['consumer_scopes']) <= SCOPES and bool(proposal['consumer_scopes']),
            'CONTINUITY_CONSUMER_SCOPE_INVALID')
    expiry = datetime.fromisoformat(proposal['valid_until'])
    require(expiry.tzinfo is not None and (_historical or expiry > datetime.now(timezone.utc)), 'CONTINUITY_STALE')
    require(isinstance(proposal['nonce'], str) and len(proposal['nonce']) >= 24,
            'CONTINUITY_NONCE_REQUIRED')
    return workspace, registry


@contextmanager
def exclusive(proposal):
    """Same lock domain as CandidateRepository.exclusive, including source writers."""
    workspace, _ = paths(proposal)
    path = workspace / 'candidate-repository/.writer.lock'
    require(not path.is_symlink(), 'CONTINUITY_SYMLINK_INVALID')
    held=_LOCK.get()
    if held==(os.getpid(),str(path)):
        yield
        return
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        token=_LOCK.set((os.getpid(),str(path)))
        try:yield
        finally:_LOCK.reset(token)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def platform_rows(proof):
    verify_platform(proof)
    # Only records actually inside the original owner's verified prefix apply.
    raw=Path(proof['path']).read_bytes()[:proof['prefix_bytes']]
    return [json.loads(line) for line in raw.splitlines()]


def _human_request_ordinals(rows, ref, text):
    """Bind actual user text or its same-turn captured attachment read.

    A path mention alone cannot authenticate the current contents of that path.
    This is document provenance only, never runtime qualification or issuance.
    """
    import shlex
    accepted=[]
    for row in rows:
        payload=row.get('payload',{})
        if not ((row.get('type')=='response_item' and payload.get('role')=='user') or
                (row.get('type')=='event_msg' and payload.get('type')=='user_message')):
            continue
        content=payload.get('content',[])
        user_text=payload.get('message','') if isinstance(payload.get('message'),str) else ''
        if isinstance(content,list):
            user_text+=''.join(part.get('text','') for part in content if isinstance(part,dict))
        if text in user_text:
            accepted.append(row['ordinal'])
            continue
        if ref['ref'] not in user_text or "Pasted text contains the user's request." not in user_text:
            continue
        turn=payload.get('internal_chat_message_metadata_passthrough',{}).get('turn_id') or payload.get('turn_id')
        if not turn:
            continue
        captures=[]
        for completion in rows:
            event=completion.get('payload',{});item=event.get('item',{})
            command=item.get('command',[])
            if (completion['ordinal']<=row['ordinal'] or event.get('turn_id')!=turn or
                    item.get('type')!='CommandExecution' or item.get('status')!='completed' or
                    item.get('exit_code')!=0 or len(command)!=3 or command[:2]!=['/bin/zsh','-lc']):
                continue
            try:arguments=shlex.split(command[2])
            except ValueError:continue
            if arguments==['cat',ref['ref']] and item.get('aggregated_output')==text:
                captures.append(completion['ordinal'])
        if len(captures)==1:
            accepted.extend(captures)
    return accepted


def platform_file(ref,proof):
    """Read the original completed FileChange history; never trust a PASS label."""
    import re
    content=None
    for row in platform_rows(proof):
        item=row.get('payload',{}).get('item',{})
        if item.get('type')!='FileChange' or item.get('status')!='completed':
            continue
        change=item.get('changes',{}).get(ref['ref'])
        if change is None:
            continue
        if change['type']=='add':
            require(content is None,'CONTINUITY_OWNER_PROOF_INVALID')
            content=change['content']
        elif change['type']=='update' and content is not None:
            old=content.splitlines(keepends=True);new=[];cursor=0;lines=change['unified_diff'].splitlines(keepends=True)
            i=0
            while i<len(lines):
                match=re.match(r'@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@',lines[i])
                require(match is not None,'CONTINUITY_OWNER_PROOF_INVALID')
                offset=int(match.group(1))-1
                require(offset>=cursor,'CONTINUITY_OWNER_PROOF_INVALID')
                new.extend(old[cursor:offset]);cursor=offset;i+=1
                while i<len(lines) and not lines[i].startswith('@@ '):
                    line=lines[i];i+=1
                    require(line[0] in ' +-','CONTINUITY_OWNER_PROOF_INVALID')
                    if line[0] in ' -':
                        require(cursor<len(old) and old[cursor]==line[1:],'CONTINUITY_OWNER_PROOF_INVALID')
                        cursor+=1
                    if line[0] in ' +':new.append(line[1:])
            new.extend(old[cursor:]);content=''.join(new)
        else:
            require(False,'CONTINUITY_OWNER_PROOF_INVALID')
    require(content is not None and content.encode()==read_ref(ref),'CONTINUITY_OWNER_PROOF_INVALID')
    return content


def source_request(proposal):
    paths(proposal)
    text=read_ref(proposal['authorization_ref']).decode()
    proof=proposal['authorization_platform_ref']
    require(proof['thread_id']==proposal['publisher_context'],'CONTINUITY_UNAUTHORIZED_CONTEXT')
    require(_human_request_ordinals(platform_rows(proof),proposal['authorization_ref'],text),
            'CORRECTIVE_NOT_AUTHORIZED')
    require('AUTHORIZED_FINAL_IMPLEMENTATION_SCOPE_A_TO_E' in text and
            'PASS_FOCUSED_ARCHITECTURE_REREVIEW' in text and
            all(name in text for name in ('CONTINUITY_CONTRACT.md','IMPLEMENTATION_HANDOFF.md')),
            'CORRECTIVE_SCOPE_NOT_AUTHORIZED')
    review=read(proposal['architecture_review_evidence_ref'])
    require(review['result']=='PASS_FOCUSED_ARCHITECTURE_REREVIEW' and
            review['contract_disposition']=='ACCEPTED_AT_ARCHITECTURE_LAYER' and
            review['subject']=='same-fixture source/binding continuity relation',
            'CONTINUITY_ARCHITECTURE_NOT_ACCEPTED')
    native=proposal['architecture_platform_ref']
    require(native['thread_id']==review['reviewer']['current_context'] and
            native['thread_id']!=proposal['publisher_context'] and native['synthetic']==proof['synthetic'],
            'CONTINUITY_REVIEW_PROVENANCE_INVALID')
    appointment=review['reviewer'].get('human_request')
    require(isinstance(appointment,dict) and set(appointment)=={'path','sha256'},
            'CONTINUITY_REVIEW_APPOINTMENT_NOT_VERIFIED')
    appointment_text=read_ref({'ref':appointment['path'],'sha256':appointment['sha256']}).decode()
    require('Independent Architecture Reviewer' in appointment_text and
            'same-fixture source/binding continuity' in appointment_text and
            all(name in appointment_text for name in ('CONTINUITY_CONTRACT.md','IMPLEMENTATION_HANDOFF.md',
                                                      'FOCUSED_REREVIEW_PACKET.md')),
            'CONTINUITY_REVIEW_APPOINTMENT_SCOPE_INVALID')
    native_rows=platform_rows(native)
    appointment_ordinals=_human_request_ordinals(native_rows,
        {'ref':appointment['path'],'sha256':appointment['sha256']},appointment_text)
    report_ordinals=[]
    for row in native_rows:
        payload=row.get('payload',{})
        item=payload.get('item',{})
        if (item.get('type')=='FileChange' and item.get('status')=='completed' and
                review['report']['path'] in item.get('changes',{})):
            report_ordinals.append(row['ordinal'])
    require(appointment_ordinals and report_ordinals and
            min(appointment_ordinals)<min(report_ordinals),
            'CONTINUITY_REVIEW_APPOINTMENT_NOT_VERIFIED')
    # The full review text must be the original reviewer's actual completed write.
    report=review['report'];report_ref={'ref':report['path'],'sha256':report['sha256']}
    platform_file(report_ref,native)
    for ref in proposal['architecture_refs']:
        read_ref(ref)
        require({'path':ref['ref'],'sha256':ref['sha256']} in review['inputs'],
                'CONTINUITY_ARCHITECTURE_SUBJECT_MISMATCH')
    require({Path(ref['ref']).name for ref in proposal['architecture_refs']} == {
            'CONTEXT_RECOVERY.md','CONTINUITY_CONTRACT.md','FOCUSED_REREVIEW_PACKET.md','IMPLEMENTATION_HANDOFF.md'},
            'CONTINUITY_ARCHITECTURE_SUBJECT_MISMATCH')
    # Independent review must explicitly bind those exact files, not unrelated PASS.
    native_claims=[]
    for row in native_rows:
        item=row.get('payload',{}).get('item',{})
        change=item.get('changes',{}).get(proposal['architecture_review_evidence_ref']['ref'],{})
        if item.get('type')=='FileChange' and item.get('status')=='completed' and change.get('type')=='add':
            native_claims.append(json.loads(change['content']))
    require(len(native_claims)==1 and all(native_claims[0].get(key)==review.get(key) for key in
            ('result','subject','reviewer','inputs','contract_disposition','runtime_premise','current_protected_snapshot')),
            'CONTINUITY_ARCHITECTURE_SUBJECT_MISMATCH')
    premise=review['runtime_premise']
    require(premise['current_binding_hash']==proposal['old_binding']['binding_hash'] and
            premise['candidate_tuple']==proposal['fixed_subject']['candidate_ref'],
            'CONTINUITY_ARCHITECTURE_SUBJECT_MISMATCH')
    original=review['current_protected_snapshot']
    workspace=Path(proposal['workspace'])
    expected={str(Path(path).relative_to(workspace)):digest for path,digest in original.items()
              if Path(path).is_relative_to(workspace) and Path(path)!=workspace/'human-decisions/working.json'}
    require(expected==proposal['protected_inventory'] and
            original.get(str(workspace/'human-decisions/working.json'))==proposal['working_history_ref']['sha256'],
            'PROTECTED_STATE_CHANGED_OR_UNPROVEN')
    # Current-source qualification and legal request remain separate origins.
    require(read(proposal['qualification_ref'])['platform_ref']['synthetic']==proof['synthetic'],
            'TRUST_CLASS_OR_CONSUMER_SCOPE_MISMATCH')


def historical_source(ref, proposal):
    """Only exact original paths/hashes in the verified source inventory can relocate."""
    original = Path(proposal['old_source_root']).resolve()
    path = Path(ref['ref'])
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == ref['sha256']:
        return read_ref(ref)
    require(path.is_relative_to(original), 'PREVIOUS_BINDING_NOT_VERIFIED')
    relative = str(path.relative_to(original))
    require(proposal['old_source_inventory'].get(relative) == ref['sha256'],
            'PREVIOUS_BINDING_NOT_VERIFIED')
    retained = Path(proposal['retained_source_root']) / relative
    require(not retained.is_symlink(), 'CONTINUITY_SYMLINK_INVALID')
    return read_ref({'ref': str(retained), 'sha256': ref['sha256']})


def historical_delegation(proposal):
    workspace, _ = paths(proposal)
    ref = proposal['historical_delegation_ref']
    state = json.loads((workspace / 'human-decisions/working.json').read_text())
    record = state.get('e2_context_delegations', {}).get(canonical_hash(ref))
    require(record is not None and record['ref'] == ref and record['active'],
            'PREVIOUS_DELEGATION_NOT_REGISTERED')
    row = read(ref); body = json.loads(row['claim'])
    require(body['schema_version'] == 'AIPE_CONTEXT_DELEGATION_FACTS_V1' and
            body['requested_role'] == 'CORRECTIVE' and body['source_role'] == 'CORRECTIVE',
            'CONTINUITY_PUBLISHER_LINEAGE_INVALID')
    require(body['source_facts']['binding_hash'] == proposal['old_binding']['binding_hash'] and
            body['fixed_subject'] == proposal['fixed_subject'], 'CONTINUITY_SUBJECT_MISMATCH')
    require(Path(body['source_facts']['domain_roots']['production']) == workspace/'e2-owned/code' and
            Path(body['source_facts']['domain_roots']['evidence']) == workspace/'e2-owned/evidence' and
            Path(ref['ref']).resolve().is_relative_to(workspace/'e2-owned/evidence'),
            'CONTINUITY_PROJECT_OR_FIXTURE_MISMATCH')
    require(row['subject_identity'] == proposal['fixed_subject']['candidate_ref'] and
            canonical_hash({k: v for k, v in row.items() if k not in {'evidence_id', 'issuer_seal'}})
            == row['evidence_id'], 'CONTINUITY_OWNER_PROOF_INVALID')
    # Verify the real original command/receipt, not the now-dead process seal.
    from .context_qualification import _verify_publication
    _verify_publication(body, ref, historical_proposal=proposal)
    require(body['producer_context'] == proposal['publisher_context'], 'CONTINUITY_UNAUTHORIZED_CONTEXT')
    require(proposal['finding_ref'] in body['evidence_refs'], 'CONTINUITY_FINDING_MISMATCH')
    finding = read(proposal['finding_ref'])
    require(finding['finding'] and finding['issuer'] == 'VALIDATION' and
            finding['subject_identity'] == row['subject_identity'] and finding['scope'] == row['scope']
            and finding['evidence_id'] in body['source_facts']['corrective_of'],
            'CONTINUITY_FINDING_MISMATCH')
    return body, record


def preserved(proposal):
    workspace, _ = paths(proposal)
    current = json.loads((workspace / 'human-decisions/working.json').read_text())
    require(current.get('working_hash') == canonical_hash({k:v for k,v in current.items() if k!='working_hash'}),
            'CONTINUITY_HISTORY_CHANGED')
    before = read(proposal['working_history_ref'])
    require(before.get('working_hash') == canonical_hash({k:v for k,v in before.items() if k!='working_hash'}),
            'CONTINUITY_HISTORY_CHANGED')
    permitted = {'working_hash','e2_binding_continuities','e2_publisher_reentries'}
    require(set(current)-permitted == set(before)-permitted, 'CONTINUITY_HISTORY_CHANGED')
    for key, value in before.items():
        if key in permitted:
            continue
        if key == 'e2_context_delegations':
            require(all(current.get(key, {}).get(k) == v for k, v in value.items()),
                    'CONTINUITY_HISTORY_CHANGED')
        else:
            require(current.get(key) == value, 'CONTINUITY_HISTORY_CHANGED')
    expected = proposal['protected_inventory']
    for relative, digest in expected.items():
        rel = Path(relative)
        require(not rel.is_absolute() and '..' not in rel.parts, 'CONTINUITY_CROSS_ROOT_INVALID')
        path = workspace / rel
        require(not any(parent.is_symlink() for parent in [path,*path.parents]) and path.is_file() and
                hashlib.sha256(path.read_bytes()).hexdigest() == digest, 'PROTECTED_STATE_CHANGED')
    # Mandatory full owner-root coverage. Only registered additive control records
    # and the writer's uncommitted temporary file may be excluded.
    actual = inventory(workspace)
    actual.pop('human-decisions/working.json',None)
    allowed={str(Path(ref['ref']).relative_to(workspace)) for ref in _validation_append_facts(proposal)}
    from .validation_recovery import _ATTEMPT_PUBLICATION,_owned_terminal_temporary
    attempt_temporary=_ATTEMPT_PUBLICATION.get()
    if attempt_temporary is not None:
        temporary_path=Path(attempt_temporary['temporary'])
        require(_owned_terminal_temporary(temporary_path),'ORIGINAL_TERMINAL_TEMPORARY_INVALID')
        allowed.add(str(temporary_path.relative_to(workspace)))
    for entry in current.get('e2_binding_continuities',{}).get('records',{}).values():
        allowed.add(str(Path(entry['ref']['ref']).relative_to(workspace)))
    for entry in current.get('e2_publisher_reentries',{}).values():
        allowed.add(str(Path(entry['assessment_ref']['ref']).relative_to(workspace)))
        if entry.get('publication_ref'):
            allowed.add(str(Path(entry['publication_ref']['ref']).relative_to(workspace)))
    for entry in current.get('e2_context_delegations',{}).values():
        if canonical_hash(entry['ref']) not in before.get('e2_context_delegations',{}):
            value=read(entry['ref']);claim=json.loads(value['claim'])
            relation_ref=claim.get('source_facts',{}).get('binding_continuity_ref')
            require(relation_ref is not None,'CONTINUITY_OWNER_PROOF_INVALID')
            index=current.get('e2_binding_continuities',{})
            enrolled=index.get('records',{}).get(canonical_hash(relation_ref))
            relation=read(relation_ref)
            require(enrolled is not None and enrolled['ref']==relation_ref and enrolled['active'] and
                    relation['schema_version']==SCHEMA and relation['proposal']==proposal and
                    relation['generation']==enrolled['generation']==index['revision'] and
                    Path(relation_ref['ref'])==workspace/'e2-owned/evidence/.binding-continuity'/(canonical_hash(relation)+'.continuity'),
                    'CONTINUITY_OWNER_PROOF_INVALID')
            require(claim['fixed_subject']==proposal['fixed_subject'] and
                    claim['source_facts']['binding_hash']==proposal['new_binding']['binding_hash'],
                    'CONTINUITY_HISTORY_CHANGED')
            allowed.add(str(Path(entry['ref']['ref']).relative_to(workspace)))
            for number,ref in enumerate(entry['assessments'],1):
                assessment=read(ref)
                assessment_path=workspace/'e2-owned/evidence/.context-assessments'/(canonical_hash(assessment)+'.assessment')
                require(Path(ref['ref'])==assessment_path and
                        assessment['schema_version']=='AIPE_CONTEXT_ASSESSMENT_FACTS_V1' and
                        assessment['delegation_ref']==entry['ref'] and
                        0<assessment['owner_revision']<=entry['revision'] and
                        assessment['assessment_sequence']==number and
                        assessment['fixed_subject']==claim['fixed_subject'] and
                        assessment['requested_role']==claim['requested_role'] and
                        assessment['context_facts']['context_id']==claim['context_id'] and
                        assessment['disposition']=='QUALIFIED' and
                        assessment['execution_authorization'] is False and
                        assessment['Human_approval'] is False,
                        'CONTINUITY_OWNER_PROOF_INVALID')
                allowed.add(str(assessment_path.relative_to(workspace)))
            for admission in entry['admissions'].values():
                require(admission['assessment_ref'] in entry['assessments'] and
                        admission['role_id']==claim['requested_role'] and
                        admission['context_id']==claim['context_id'] and
                        admission['authority_scope']==claim['source_facts']['authority_scope'],
                        'CONTINUITY_OWNER_PROOF_INVALID')
            require(set(entry['revoked_admissions']).issubset(entry['admissions']),
                    'CONTINUITY_OWNER_PROOF_INVALID')
            from .context_qualification import _registered_emission_fact
            emissions=entry.get('emissions',{})
            require(sorted(fact['ordinal'] for fact in emissions.values())==list(range(1,len(emissions)+1)),
                    'REGISTERED_EMISSION_SEQUENCE_INVALID')
            for identity,fact in emissions.items():
                require(identity==canonical_hash(fact['ref']),'REGISTERED_EMISSION_FACT_INVALID')
                _registered_emission_fact(proposal,fact['ref'])
                allowed.add(str(Path(fact['ref']['ref']).relative_to(workspace)))
    # Only the original owner writer's exact fixed assessment can be in-flight.
    from .context_qualification import _ASSESSMENT_EMISSION
    pending=_ASSESSMENT_EMISSION.get()
    if pending is not None:
        entry=current['e2_context_delegations'].get(canonical_hash(pending['delegation_ref']))
        assessment=pending['assessment'];target=Path(pending['path'])
        require(entry is not None and entry['ref']==pending['delegation_ref'] and
                target==workspace/'e2-owned/evidence/.context-assessments'/(canonical_hash(assessment)+'.assessment') and
                assessment['owner_revision']==entry['revision'] and
                assessment['assessment_sequence']==len(entry['assessments'])+1,
                'CONTINUITY_OWNER_PROOF_INVALID')
        if target.is_file() and pin(target)['sha256']==pending['sha256']:
            allowed.add(str(target.relative_to(workspace)))
    # One in-flight emission is visible only in the original signed publisher's
    # reservation window. It remains unaccepted until delegation registration.
    from .context_qualification import _PUBLISHER_EMISSION
    from .role_authority import _sign,wire
    import hmac
    from .context_qualification import _CONTEXT_EMISSION
    from .role_authority import RoleExecution
    emission=_CONTEXT_EMISSION.get()
    if emission is not None:
        role=emission['role']
        require(type(role) is RoleExecution and
                getattr(role._working.runtime,'_e2_live_roles',{}).get(role.descriptor()['domain_roots']['production']) is role,
                'ORIGINAL_EMISSION_OWNER_REQUIRED')
        descriptor=role.descriptor();image=emission['row'];ref=emission['ref']
        require(descriptor['binding_hash']==proposal['new_binding']['binding_hash'] and
                descriptor['candidate_ref']==proposal['fixed_subject']['candidate_ref'] and
                Path(ref['ref'])==workspace/'e2-owned/evidence'/descriptor['role_id']/(image['evidence_id']+'.json') and
                hmac.compare_digest(image['issuer_seal'],_sign(wire({k:v for k,v in image.items() if k!='issuer_seal'}))),
                'ORIGINAL_EMISSION_IMAGE_CHANGED')
        if Path(ref['ref']).is_file():
            require(pin(Path(ref['ref']))==ref,'ORIGINAL_EMISSION_IMAGE_CHANGED')
            allowed.add(str(Path(ref['ref']).relative_to(workspace)))
    if _PUBLISHER_EMISSION.get() is not None:
        pending=[]
        for relative in set(actual)-set(expected)-allowed:
            path=workspace/relative
            if path.parent!=workspace/'e2-owned/evidence/CORRECTIVE' or path.suffix!='.json':continue
            row=read(pin(path));raw={k:v for k,v in row.items() if k not in {'evidence_id','issuer_seal'}}
            claim=json.loads(row['claim']);assessment_ref=claim.get('publisher_assessment_ref')
            require(assessment_ref is not None and any(entry['status']=='RESERVED' and
                    entry['assessment_ref']==assessment_ref for entry in current.get('e2_publisher_reentries',{}).values()) and
                    canonical_hash(raw)==row['evidence_id']==path.stem and
                    hmac.compare_digest(row['issuer_seal'],_sign(wire({k:v for k,v in row.items() if k != 'issuer_seal'}))) and
                    claim['fixed_subject']==proposal['fixed_subject'] and
                    claim['source_facts']['binding_hash']==proposal['new_binding']['binding_hash'],
                    'CONTINUITY_OWNER_PROOF_INVALID')
            pending.append(relative)
        require(len(pending)<=1,'CONTINUITY_DUPLICATE_PUBLICATION')
        allowed.update(pending)
    from aipe_vnext_m2.kernel.protected_paths import _PREPARED_TEMPORARY
    temporary=_PREPARED_TEMPORARY.get()
    if temporary is not None and temporary.is_relative_to(workspace):
        allowed.add(str(temporary.relative_to(workspace)))
    require({k:v for k,v in actual.items() if k not in allowed} == expected,
            'PROTECTED_STATE_CHANGED_OR_UNPROVEN')
    for name in ('session_ref','formal_ref'):
        canonical={'session_ref':'session.json','formal_ref':'formal-state.json'}[name]
        require(Path(proposal[name]['ref']) == workspace/'human-decisions'/canonical,
                'CONTINUITY_OWNER_LOCATOR_INVALID')
    return current


def _history_fingerprint(proposal):
    workspace,registry=paths(proposal)
    roots={workspace,registry,Path(proposal['repository_root']),
           Path(proposal['retained_source_root']),Path(proposal['old_source_root']),
           Path(proposal['new_binding']['skill_root'])}
    # Correlation records and copied test inputs also live beside the workspace.
    roots.add(workspace.parent)
    roots={root for root in roots if not any(root!=parent and root.is_relative_to(parent) for parent in roots)}
    dependencies={};pending=[];visited=set()
    def collect(value):
        if isinstance(value,dict):
            # These are the original readers' file-reference shapes. Root strings
            # and ordinary text are not silently promoted to authoritative refs.
            for name in ('ref','path'):
                item=value.get(name)
                if isinstance(item,str) and item.startswith('/'):
                    pending.append((Path(item),value.get('sha256')))
            for item in value.values():collect(item)
        elif isinstance(value,list):
            for item in value:collect(item)
        elif isinstance(value,str) and value.startswith('{'):
            try:embedded=json.loads(value)
            except ValueError:return
            collect(embedded)
    collect(proposal)
    for path in workspace.rglob('*.json'):
        require(not path.is_symlink(),'CONTINUITY_SYMLINK_INVALID')
        collect(json.loads(path.read_text()))
    while pending:
        path,declared=pending.pop();key=(str(path),declared)
        if key in visited:continue
        visited.add(key)
        require(len(visited)<=8192,'HISTORY_FRAME_DEPENDENCY_LIMIT')
        require(not path.is_symlink() and all(not parent.is_symlink() for parent in path.parents),
                'CONTINUITY_SYMLINK_INVALID')
        old_root=Path(proposal['old_source_root']).resolve()
        historical=(path.is_relative_to(old_root) and declared is not None and
                    proposal.get('old_source_inventory',{}).get(str(path.relative_to(old_root)))==declared)
        def image(target):
            require(not target.is_symlink() and all(not parent.is_symlink() for parent in target.parents),
                    'CONTINUITY_SYMLINK_INVALID')
            require(target.is_file(),'HISTORY_FRAME_REQUIRED_REF_UNAVAILABLE')
            before=target.stat();raw=target.read_bytes();after=target.stat()
            identity=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
            require(identity(before)==identity(after) and not target.is_symlink() and
                    all(not parent.is_symlink() for parent in target.parents),
                    'HISTORY_FRAME_DEPENDENCY_CHANGED')
            return raw,{'sha256':hashlib.sha256(raw).hexdigest(),'identity':identity(after)}
        if historical:
            observed={'exists':path.exists(),'type':'file' if path.is_file() else 'missing' if not path.exists() else 'other'}
            if path.is_file():_,observed_image=image(path);observed['image']=observed_image
            retained=Path(proposal['retained_source_root'])/path.relative_to(old_root)
            if not path.is_file() or observed['image']['sha256']!=declared:image(retained)
            raw=historical_source({'ref':str(path),'sha256':declared},proposal)
            selected=path if path.is_file() and observed['image']['sha256']==declared else retained
            selected_raw,selected_image=image(selected)
            require(selected_raw==raw,'HISTORY_FRAME_DEPENDENCY_CHANGED')
            entry={'locator':str(path),'declared_sha256':declared,'observed':observed,
                   'selected_locator':str(selected),'selected_image':selected_image}
        else:
            raw,current=image(path)
            entry={'locator':str(path),'declared_sha256':declared,'observed':current}
        dependencies[canonical_hash({'locator':str(path),'declared_sha256':declared})]=entry
        if path.suffix in {'.json','.assessment','.relation'}:
            require(len(raw)<=64*1024*1024,'HISTORY_FRAME_DEPENDENCY_LIMIT')
            collect(json.loads(raw))
    require(all(not path.is_symlink() for root in roots for path in root.rglob('*')),
            'CONTINUITY_SYMLINK_INVALID')
    return {'roots':{str(root):inventory(root) for root in roots},
            'dependencies':dependencies,'context':os.environ.get('CODEX_THREAD_ID')}


def _run_historical_read(proposal,operation,*args,**kwargs):
    """Exact original readonly owners; never a generic callback/grant scope."""
    from .role_authority import RoleExecution
    from .context_qualification import _verify_binding_continuity_owner
    bound=getattr(operation,'__self__',None)
    if type(bound) is RoleExecution and getattr(operation,'__func__',None) in (
            RoleExecution._fresh_owner,RoleExecution._verify_emission_image,
            RoleExecution._prepare_validation_record,RoleExecution._prepare_emission_row,
            RoleExecution._context_emission_facts,RoleExecution._producer_publication_facts,
            RoleExecution._prepare_enrollment_save,RoleExecution._verify_enrollment_save_image):
        descriptor=bound.descriptor()
        scope='publisher' if descriptor.get('publisher_admission') else descriptor['role_id'];actor=bound
    else:
        require(operation is _verify_binding_continuity_owner,'HISTORY_FRAME_READ_OWNER_REQUIRED')
        scope=kwargs.get('consumer_scope',args[2] if len(args)>2 else 'facts');actor=None
    key=(os.getpid(),os.environ.get('CODEX_THREAD_ID'),canonical_hash(proposal))
    held=_HISTORY_FRAME.get()
    if held is not None:
        same_actor_fresh=(actor is held.get('actor') and actor is not None and
                          held.get('operation') in (RoleExecution._verify_emission_image,
                              RoleExecution._prepare_validation_record,RoleExecution._prepare_emission_row,
                              RoleExecution._context_emission_facts,RoleExecution._producer_publication_facts,
                              RoleExecution._prepare_enrollment_save,RoleExecution._verify_enrollment_save_image) and
                          not held.get('actor_fresh_active') and
                          getattr(operation,'__func__',None) is RoleExecution._fresh_owner)
        require(held['key']==key and scope in {'facts',held['scope']} and
                (actor is None or same_actor_fresh),
                'HISTORY_FRAME_REENTRY_OR_SCOPE_INVALID')
        require(_history_fingerprint(proposal)==held['before'],'HISTORY_FRAME_INPUT_CHANGED')
        if not same_actor_fresh:return operation(*args,**kwargs)
        held['actor_fresh_active']=True
        try:return operation(*args,**kwargs)
        finally:held['actor_fresh_active']=False
    with exclusive(proposal):
        before=_history_fingerprint(proposal)
        frame={'key':key,'scope':scope,'actor':actor,'operation':getattr(operation,'__func__',None),
               'actor_fresh_active':False,'before':before,'historical_facts':None}
        token=_HISTORY_FRAME.set(frame)
        try:
            result=operation(*args,**kwargs)
            require(_history_fingerprint(proposal)==before,'HISTORY_FRAME_INPUT_CHANGED')
            # The complete byte fence precedes the final original-owner time
            # predicates. A scan crossing expiry must never return a fresh view.
            from .context_qualification import _final_historical_read_currentness
            relation_ref=(actor._working.runtime.binding_continuity_ref if actor is not None else args[1])
            _final_historical_read_currentness(proposal,relation_ref,scope,actor=actor)
            return result
        finally:_HISTORY_FRAME.reset(token)


def _fixed_emission_read_owner(owner):
    from .role_authority import RoleExecution
    frame=_HISTORY_FRAME.get()
    if frame is None:return False
    actor=frame.get('actor')
    return (type(actor) is RoleExecution and actor._working is owner and
            frame.get('operation') is RoleExecution._verify_emission_image and
            frame['key'][:2]==(os.getpid(),os.environ.get('CODEX_THREAD_ID')))


def _require_no_history_frame_effect():
    require(_HISTORY_FRAME.get() is None,'HISTORY_FRAME_CANNOT_PUBLISH_ISSUE_OR_ACT')


def historical_owner_audit(proposal):
    frame=_HISTORY_FRAME.get()
    if frame is None:return _historical_owner_audit(proposal)
    require(frame['key']==(os.getpid(),os.environ.get('CODEX_THREAD_ID'),canonical_hash(proposal)),
            'HISTORY_FRAME_REENTRY_OR_SCOPE_INVALID')
    require(_history_fingerprint(proposal)==frame['before'],'HISTORY_FRAME_INPUT_CHANGED')
    if frame['historical_facts'] is None:
        frame['historical_facts']=_historical_owner_audit(proposal)
    require(_history_fingerprint(proposal)==frame['before'],'HISTORY_FRAME_INPUT_CHANGED')
    return deepcopy(frame['historical_facts'])


def _historical_owner_audit(proposal):
    """Reuse the original persisted and live-provenance readers without old runtime reentry."""
    workspace,_=paths(proposal)
    from types import SimpleNamespace
    from aipe_vnext_m2.inspection.runtime import _Inspection,_tree
    from aipe_vnext_m2.gates.transaction_completeness import validated_formal_boundaries
    before=_tree(workspace)
    audit=_Inspection(workspace,proposal['candidate_id'],
                      SimpleNamespace(binding_hash=proposal['old_binding']['binding_hash']))
    audit.preflight(before)
    audit.candidate(proposal['fixed_subject']['candidate_ref'])
    audit.support();audit.session()
    audit.view.workspace=workspace
    audit.human_transactions();audit.accepted();audit.formal();audit.working()
    # This reads the original retained platform, including the original synthetic
    # marker in private fixtures. It does not import a window or issue Human evidence.
    live=validated_formal_boundaries(audit.view)
    require(len(live)==len(audit.boundaries),'CONTINUITY_HUMAN_PROVENANCE_INCOMPLETE')
    require(before==_tree(workspace),'CONTINUITY_CONFLICT')
    return {'transaction_refs':[pin(path) for path,_ in live],
            'accepted_decisions':audit.current['decisions'],
            'historical_platform_revalidated':True,'current_Human_authority':False}


def _historical_validation_record(proposal,ref):
    from .validation_evidence import _historical_fact_reads,read_record
    with _historical_fact_reads(proposal):return read_record(ref)


def _validation_append_facts(proposal):
    """Native continuous consumption, exact registered results, no counter reset."""
    body,_=historical_delegation(proposal)
    from .context_qualification import retry_facts,_registered_emission_fact
    from .validation_recovery import (attempt_history,_owned_reservation,_owned_raw_fact,
        MAX_AUTOMATIC_VALIDATION_ATTEMPTS,require_legacy_sequence)
    roots=body['source_facts']['domain_roots'];root=Path(roots['evidence'])
    baseline_retry=proposal['retry_refs']
    require(baseline_retry==body['retry_refs'],'CONTINUITY_RETRY_MISMATCH')
    current_retry=retry_facts(root)
    for ref in baseline_retry:
        require(ref in current_retry,'CONTINUITY_RETRY_MISMATCH');read_ref(ref)
    baseline_usage=proposal['usage_refs']
    for ref in baseline_usage:read_ref(ref)
    usage=[];records={}
    for path in sorted(root.glob('VALIDATION/*.json')):
        row=json.loads(path.read_text())
        if 'AIPE_VALIDATION_EVIDENCE_V1' not in row.get('claim',''):continue
        ref=pin(path)
        try:record=_historical_validation_record(proposal,ref)
        except AuthorityRejected as exc:
            if str(exc)!='UNREGISTERED_CONTEXT_EMISSION':raise
            pending=_owned_raw_fact(proposal,ref)
            record=json.loads(pending['claim'])
        payload=record['payload']
        require(payload.get('attempt',{}).get('environment',{}).get('external_effect')!='UNKNOWN' and
                payload.get('action_completion',{}).get('effect')!='UNKNOWN' and
                (payload.get('observation') or {}).get('action_result',{}).get('effect')!='UNKNOWN',
                'E2_UNKNOWN_EXTERNAL_EFFECT')
        usage.append(ref);records[canonical_hash(ref)]=record
    require(all(ref in usage for ref in baseline_usage) and bool(baseline_usage),
            'CONTINUITY_USAGE_UNPROVEN')
    additional=[ref for ref in usage if ref not in baseline_usage]
    appended=[];accounted=[]
    namespace=root/'.continuity-attempts'
    for directory in sorted(namespace.iterdir()) if namespace.exists() else []:
        rows=attempt_history(root,directory.name)
        for entry in rows:
            ref=entry['ref'];value=entry['value'];terminal=Path(ref['ref']).with_suffix('.terminal')
            if ref not in baseline_retry:
                legacy=value['legacy_refs']
                require(all(old in baseline_usage for old in legacy),'CONTINUITY_USAGE_MISMATCH')
                require_legacy_sequence([records[canonical_hash(old)]['payload'] for old in legacy])
                count=len(legacy)+value['ordinal']-1
                require(value['subject']==proposal['fixed_subject'] and
                        value['owner_limit']==MAX_AUTOMATIC_VALIDATION_ATTEMPTS and
                        value['used_before']==count and value['consumed_usage']==count+1 and
                        count<value['owner_limit'] and not value.get('retry_authorization_id'),
                        'CONTINUITY_NATIVE_USAGE_INVALID')
                appended.append(ref)
            if not terminal.is_file():
                _owned_reservation(proposal,ref)
                continue
            terminal_ref=pin(terminal);finished=json.loads(read_ref(terminal_ref))
            require(set(finished)=={'reservation_ref','result_ref'} and finished['reservation_ref']==ref,
                    'ATTEMPT_TERMINAL_BINDING_INVALID')
            result_ref=finished['result_ref'];result=records.get(canonical_hash(result_ref))
            require(result is not None and result['subject']==value['subject'] and
                    result['payload']['attempt'].get('reservation_ref')==ref and
                    result['payload']['attempt']['generation_id']==value['generation_id'] and
                    result['payload']['attempt']['input_identity']==value['input_identity'] and
                    result['payload'].get('action_completion',{}).get('effect') in {'NONE','RESOLVED'},
                    'ATTEMPT_TERMINAL_BINDING_INVALID')
            if ref not in baseline_retry:
                _registered_emission_fact(proposal,result_ref)
                require(result_ref in additional,'CONTINUITY_USAGE_MISMATCH')
                appended.append(terminal_ref);accounted.append(result_ref)
            elif terminal_ref not in baseline_retry:
                require(False,'CONTINUITY_RETRY_MISMATCH')
    # During original emission, a result can precede its terminal. It is not reusable.
    remaining=[ref for ref in additional if ref not in accounted]
    for ref in remaining:
        try:_registered_emission_fact(proposal,ref)
        except AuthorityRejected as exc:
            if str(exc)!='UNREGISTERED_CONTEXT_EMISSION':raise
            _owned_raw_fact(proposal,ref)
        reservation=records[canonical_hash(ref)]['payload']['attempt'].get('reservation_ref')
        require(reservation in appended,'CONTINUITY_USAGE_MISMATCH')
        _owned_reservation(proposal,reservation)
        accounted.append(ref)
    require(len(accounted)==len(additional) and len(set(map(canonical_hash,accounted)))==len(accounted),
            'CONTINUITY_USAGE_MISMATCH')
    require(current_retry==[ref for ref in current_retry if ref in baseline_retry or ref in appended],
            'CONTINUITY_RETRY_MISMATCH')
    return [*appended,*additional]


def lineage(proposal):
    _validation_append_facts(proposal)
    return historical_delegation(proposal)[0]


def state_path(proposal):
    workspace, _ = paths(proposal)
    return workspace / 'human-decisions/working.json'


def digest(proposal):
    preserved(proposal); lineage(proposal)
    return canonical_hash({'proposal': proposal, 'working': json.loads(state_path(proposal).read_text()),
                           'source': inventory(proposal['new_binding']['skill_root']),
                           'pointer': read(proposal['current_pointer_ref'])})


def _host_cwd_matches(value: object, expected: str) -> bool:
    """Compare verified Host cwd without rewriting evidence or resolving paths."""
    if not isinstance(value, str) or not isinstance(expected, str) or not expected.startswith('/'):
        return False
    if value.startswith('/'):
        return value==expected and not any(ord(c)<32 or 127<=ord(c)<=159 for c in value)
    if not value.startswith('file:'):
        return False
    path=value[5:]
    if path.startswith('//'):
        authority, separator, tail=path[2:].partition('/')
        if authority not in {'', 'localhost'} or not separator:
            return False
        path='/'+tail
    if not path.startswith('/'):
        return False
    # Parse only ASCII URI path characters; no parser may strip delimiters/controls.
    allowed="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~!$&'()*+,;=:@/"
    raw=bytearray();offset=0
    while offset<len(path):
        character=path[offset]
        if character=='%':
            pair=path[offset+1:offset+3]
            if len(pair)!=2 or any(c not in '0123456789abcdefABCDEF' for c in pair):
                return False
            byte=int(pair,16)
            if byte in {0x2f, 0x5c, 0x25}:
                return False
            raw.append(byte);offset+=3
        elif character in allowed:
            raw.append(ord(character));offset+=1
        else:
            return False
    try:
        derived=raw.decode('utf-8',errors='strict')
    except UnicodeDecodeError:
        return False
    if (any(ord(c)<32 or 127<=ord(c)<=159 for c in derived) or
            '//' in derived or (derived!='/' and derived.endswith('/')) or
            any(segment in {'.','..'} for segment in derived.split('/'))):
        return False
    return derived==expected


def qualified_source(proposal):
    qualified=read(proposal['qualification_ref'])
    require(qualified['schema_version']=='AIPE_CURRENT_SOURCE_QUALIFICATION_V1',
            'CURRENT_BINDING_NOT_QUALIFIED')
    from aipe_vnext_m2.governance.runtime_activation import current_source_qualification_scope
    scope=current_source_qualification_scope(proposal['new_binding']['skill_root'])
    require(qualified.get('owner_scope')==scope and
            qualified['controller_ref']==scope['controller_ref'] and
            qualified['argv']==scope['argv'] and qualified['required_tests']==scope['required_tests'],
            'QUALIFICATION_OWNER_SCOPE_MISMATCH')
    result=read(qualified['result_ref'])
    current_inventory=inventory(proposal['new_binding']['skill_root'])
    require(result.get('owner_scope')==scope and result['schema_version']=='AIPE_SOURCE_QUALIFICATION_RESULT_V1' and
            result['run_id']==qualified['run_id'] and result['cwd']==proposal['new_binding']['skill_root'] and
            result['source_before']==result['source_after']==current_inventory and
            result['exit_code']==0 and result['failures']==result['errors']==0 and result['tests']>=len(scope['required_tests']),
            'QUALIFICATION_RESULT_INVALID')
    log=read_ref(result['log_ref']).decode()
    require('OK' in log and 'Ran '+str(result['tests'])+' test' in log and
            all(case in log for case in qualified['required_tests']), 'QUALIFICATION_RESULT_INVALID')
    require(result['argv']==qualified['argv'] and qualified['required_tests'] and
            len(qualified['required_tests'])==len(set(qualified['required_tests'])),
            'QUALIFICATION_RESULT_INVALID')
    controller=qualified['controller_ref']
    read_ref(controller)
    require(Path(controller['ref']).resolve().is_relative_to(Path(proposal['new_binding']['skill_root'])) and
            current_inventory.get(str(Path(controller['ref']).relative_to(result['cwd'])))==controller['sha256'],
            'QUALIFICATION_CONTROLLER_INVALID')
    require(result['controller_ref']==controller,'QUALIFICATION_CONTROLLER_INVALID')
    import shlex,sys
    expected=['/bin/zsh','-lc',shlex.join([sys.executable,'-B',controller['ref'],
              'current-source-qualification','--run-id',qualified['run_id'],
              '--evidence-root',str(Path(qualified['result_ref']['ref']).parent)])]
    require(qualified['command']==expected,'QUALIFICATION_CONTROLLER_INVALID')
    receipt={'schema_version':'AIPE_SOURCE_QUALIFICATION_RECEIPT_V1','run_id':qualified['run_id'],
             'result_ref':qualified['result_ref'],'controller_ref':controller,'cwd':result['cwd'],
             'argv':result['argv'],'log_ref':result['log_ref']}
    matches=[]
    for row in platform_rows(qualified['platform_ref']):
        item=row.get('payload',{}).get('item',{})
        if (item.get('type')=='CommandExecution' and item.get('status')=='completed' and
                item.get('exit_code')==0 and item.get('command')==qualified['command'] and
                _host_cwd_matches(item.get('cwd'),result['cwd']) and sum(line.strip()==json.dumps(receipt,sort_keys=True) for line in item.get('aggregated_output','').splitlines())==1):
            matches.append(item)
    require(len(matches)==1,'QUALIFICATION_EXECUTION_NOT_PROVEN')
    expiry=datetime.fromisoformat(qualified['valid_until'])
    require(expiry.tzinfo is not None and expiry>datetime.now(timezone.utc) and
            datetime.fromisoformat(proposal['valid_until'])<=expiry,'CONTINUITY_STALE')
    return qualified


def writer_lock(runtime):
    ref=getattr(runtime,'binding_continuity_ref',None)
    return exclusive(read(ref)['proposal']) if ref is not None else nullcontext()
