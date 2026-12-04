"""Draft only: isolated original-owner tests, not executed or source acceptance."""
def terminal_negative_controls(role, reservation, raw_ref, packet, callback_count):
    import json
    from datetime import datetime, timezone, timedelta
    from pathlib import Path
    from unittest.mock import patch
    from aipe_vnext_m2.production import validation_recovery as recovery
    from aipe_vnext_m2.production import context_qualification as owner
    from aipe_vnext_m2.production.validation_evidence import pin, read_ref
    from aipe_vnext_m2.production.role_authority import AuthorityRejected, require

    from aipe_vnext_m2.production.binding_continuity import read, paths, inventory
    relation=read(packet['relation_ref']);proposal=relation['proposal'];workspace,_=paths(proposal)
    copied=Path(proposal['new_binding']['skill_root']).resolve(strict=True)
    require(packet['classification']=='ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE' and
            proposal['authorization_platform_ref']['synthetic'] is True and
            copied.parent==workspace.parent and
            copied!=Path(proposal['old_source_root']).resolve(strict=True) and
            copied!=Path(proposal['retained_source_root']).resolve(strict=True) and
            copied==Path(role._working.runtime.production_binding.descriptor()['skill_root']).resolve(strict=True),
            'EXACT_COPIED_SYNTHETIC_SOURCE_REQUIRED')
    source_inventory_before=inventory(copied)
    evidence_root=Path(role.descriptor()['domain_roots']['evidence'])
    usage_before=owner.retry_facts(evidence_root)
    callbacks_before=callback_count()
    expected={'temporary_image':'ORIGINAL_TERMINAL_IMAGE_CHANGED',
              'extra_pending':'ATTEMPT_PUBLICATION_UNKNOWN',
              'publication_reentry':'TERMINAL_PUBLICATION_REENTRY_DENIED',
              'marker_role_tamper':'ORIGINAL_TERMINAL_WINDOW_CHANGED',
              'source_drift':'PRODUCTION_QUICK_BINDING_RECORD_STALE',
              'expiry':'QUALIFICATION_BLOCKED:STALE',
              'link_failure':'ISOLATED_TERMINAL_LINK_FAILURE'}
    target=Path(reservation['ref']).with_suffix('.terminal')
    raw_before=pin(Path(raw_ref['ref']))
    history_before={str(p):pin(p) for p in target.parent.glob('*.attempt')}
    original_fence=recovery._terminal_final_fence
    original_link=recovery.os.link
    results=[]
    for case in ('temporary_image','extra_pending','publication_reentry','marker_role_tamper',
                 'source_drift','expiry','link_failure'):
        hit=[];aux=None;source=None;source_before=None
        def injected(marker):
            nonlocal aux,source,source_before
            require(marker['role'] is role and marker['reservation']==reservation and
                    marker['result_ref']==raw_ref and marker['target']==target,
                    'EXACT_ORIGINAL_TERMINAL_MARKER_REQUIRED')
            hit.append(case)
            if case=='temporary_image':
                marker['temporary'].write_text('{}')
            elif case=='extra_pending':
                aux=target.parent/'.pending-unowned-negative-control';aux.write_text('{}')
            elif case=='publication_reentry':
                recovery._publish_attempt(target.with_name('unowned.terminal'),{})
            elif case=='marker_role_tamper':
                marker['role']=object()
            elif case=='source_drift':
                source=copied/'scripts/lib/aipe_vnext_m2/production/quick.py'
                source_before=source.read_bytes();source.write_bytes(source_before+b'\n# ISOLATED drift control\n')
            elif case=='expiry':
                assessment=json.loads(read_ref(role.descriptor()['context_admission']['assessment_ref']))
                delegation=json.loads(json.loads(read_ref(assessment['delegation_ref']))['claim'])
                expiry=datetime.fromisoformat(delegation['expires_at'])
                class Expired(datetime):
                    @classmethod
                    def now(cls,tz=None):return (expiry+timedelta(seconds=1)).astimezone(tz or timezone.utc)
                with patch.object(owner,'datetime',Expired):return original_fence(marker)
            return original_fence(marker)
        def fail_link(source_path,target_path):
            if Path(target_path)==target:
                hit.append(case);raise OSError('ISOLATED_TERMINAL_LINK_FAILURE')
            return original_link(source_path,target_path)
        try:
            with patch.object(recovery,'_terminal_final_fence',injected if case!='link_failure' else original_fence),\
                 patch.object(recovery.os,'link',fail_link if case=='link_failure' else original_link):
                try:recovery.complete_reserved_attempt(role,reservation)
                except (AuthorityRejected,ValueError,OSError) as exc:
                    diagnostic=str(exc)
                    require(diagnostic==expected[case],'WRONG_TERMINAL_REJECTION:'+case+':'+diagnostic)
                    if case=='link_failure':require(type(exc) is OSError,'EXACT_INJECTED_LINK_FAILURE_REQUIRED')
                else:raise AssertionError('TERMINAL_NEGATIVE_ACCEPTED:'+case)
        finally:
            if aux is not None:aux.unlink()
            if source is not None:source.write_bytes(source_before)
        require(hit==[case] and not target.exists(),'EXACT_TERMINAL_NEGATIVE_HOOK_REQUIRED:'+case)
        require(recovery._ACTION.get() is None and recovery._COMPLETION.get() is None and
                recovery._ATTEMPT_PUBLICATION.get() is None,'TERMINAL_WINDOW_LEAKED')
        require(not list(target.parent.glob('.pending-*')),'TERMINAL_PENDING_LEAKED')
        require(raw_before==pin(Path(raw_ref['ref'])) and
                history_before=={str(p):pin(p) for p in target.parent.glob('*.attempt')},
                'TERMINAL_NEGATIVE_HISTORY_CHANGED')
        require(callback_count()==callbacks_before and owner.retry_facts(evidence_root)==usage_before and
                inventory(copied)==source_inventory_before,'TERMINAL_NEGATIVE_LINEAGE_OR_SOURCE_CHANGED')
        results.append({'callback_count_before':callbacks_before,'callback_count_after':callback_count(),
                        'retry_refs':usage_before,'source_restored_exact':True,'case':case,'hook_hit':True,'diagnostic':diagnostic,
                        'terminal_created':False,'raw_unchanged':True,'reservation_unchanged':True,
                        'windows_cleared':True,'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE'})
    return results
