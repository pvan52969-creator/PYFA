"""Isolated original-owner terminal stop controls; no authority recovery."""
def terminal_stop_control(role,reservation,raw_ref,packet,callback_count):
    import json,os
    from pathlib import Path
    from unittest.mock import patch
    from aipe_vnext_m2.production import validation_recovery as recovery
    from aipe_vnext_m2.production import context_qualification as owner
    from aipe_vnext_m2.production.binding_continuity import read,paths
    from aipe_vnext_m2.production.validation_evidence import pin
    from aipe_vnext_m2.production.role_authority import require,AuthorityRejected
    relation=read(packet['relation_ref']);p=relation['proposal'];workspace,_=paths(p)
    require(packet['classification']=='ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE' and
        p['authorization_platform_ref']['synthetic'] is True,'ISOLATED_TEST_ONLY')
    mode=packet['terminal_stop_mode']
    require(mode in {'revoke','crash_before_link','crash_after_link'},'EXACT_STOP_MODE_REQUIRED')
    target=Path(reservation['ref']).with_suffix('.terminal')
    original_fence=recovery._terminal_final_fence;original_link=recovery.os.link
    report_path=workspace.parent/'isolated-terminal-stop.json'
    before_raw=pin(Path(raw_ref['ref']));before_reservation=pin(Path(reservation['ref']))
    usage_before=owner.retry_facts(role.descriptor()['domain_roots']['evidence'])
    callbacks=callback_count();hits=[]
    require(callbacks==1 and before_raw==raw_ref and before_reservation==reservation,
        'EXACT_SINGLE_ACTION_AND_CURRENT_REFS_REQUIRED')
    history_before={str(path):pin(path) for path in Path(role.descriptor()['domain_roots']['evidence']).rglob('*.json')}
    def report(marker,diagnostic):
        require(marker['role'] is role and marker['reservation']==reservation and
            marker['result_ref']==raw_ref and marker['target']==target,'EXACT_ORIGINAL_STOP_WINDOW_REQUIRED')
        data={'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE','mode':mode,
            'diagnostic':diagnostic,'raw_ref':raw_ref,'reservation_ref':reservation,
            'admission':role.descriptor()['context_admission'],'callback_count':callback_count(),
            'retry_refs':usage_before,'temporary_ref':pin(marker['temporary']),
            'target_path':str(target),'terminal_exists':target.exists()}
        with report_path.open('x') as stream:
            json.dump(data,stream,sort_keys=True);stream.flush();os.fsync(stream.fileno())
        directory=os.open(report_path.parent,os.O_RDONLY)
        try:os.fsync(directory)
        finally:os.close(directory)
        return data
    def revoke(marker):
        require(marker['role'] is role,'EXACT_REVOKED_OWNER_REQUIRED');hits.append(mode)
        owner.revoke_admission(role)
        state=role._working.load()
        revoked=[entry for entry in state['e2_context_delegations'].values()
            if role.descriptor()['context_admission']['admission_id'] in entry['revoked_admissions']]
        require(len(revoked)==1,'ORIGINAL_REVOCATION_NOT_PERSISTED')
        report(marker,'ORIGINAL_ADMISSION_REVOKED')
        original_fence(marker)
    def crash_link(source_path,target_path):
        if Path(target_path)!=target:return original_link(source_path,target_path)
        marker=recovery._ATTEMPT_PUBLICATION.get()
        require(marker is not None,'ORIGINAL_CRASH_MARKER_REQUIRED');hits.append(mode)
        if mode=='crash_after_link':original_link(source_path,target_path)
        report(marker,'PROCESS_EXIT_AT_ORIGINAL_LINK')
        os._exit(71 if mode=='crash_before_link' else 72)
    with patch.object(recovery,'_terminal_final_fence',revoke if mode=='revoke' else original_fence),\
         patch.object(recovery.os,'link',crash_link if mode!='revoke' else original_link):
        try:recovery.complete_reserved_attempt(role,reservation)
        except AuthorityRejected as exc:
            require(mode=='revoke' and str(exc)=='QUALIFICATION_BLOCKED:ROLE_REVOKED_OR_SUBSTITUTED',
                'WRONG_REVOCATION_BOUNDARY:'+str(exc))
            diagnostic=str(exc)
        else:raise AssertionError('TERMINAL_STOP_ACCEPTED')
    require(hits==[mode] and not target.exists() and callback_count()==callbacks,
        'TERMINAL_REVOKE_EFFECT_OR_CALLBACK')
    require(pin(Path(raw_ref['ref']))==before_raw and pin(Path(reservation['ref']))==before_reservation,
        'REVOKE_HISTORY_MUTATION')
    require(owner.retry_facts(role.descriptor()['domain_roots']['evidence'])==usage_before and
        history_before=={str(path):pin(path) for path in Path(role.descriptor()['domain_roots']['evidence']).rglob('*.json')},
        'REVOKE_RETRY_USAGE_OR_HISTORY_CHANGED')
    require(recovery._ACTION.get() is None and recovery._COMPLETION.get() is None and
        recovery._ATTEMPT_PUBLICATION.get() is None,'REVOKE_WINDOW_LEAKED')
    require(not list(target.parent.glob('.pending-*')),'REVOKE_PENDING_LEAKED')
    return {'mode':mode,'diagnostic':diagnostic,'original_owner_revocation':True,
        'raw_unchanged':True,'reservation_unchanged':True,'terminal_created':False,
        'callback_count':callbacks,'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'}
