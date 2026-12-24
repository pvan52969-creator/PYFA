"""Exact isolated original-owner crash points; never recovery or authority."""
import json,os,sys
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
SOURCE=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(SOURCE),str(SOURCE/'scripts/lib')]
from aipe_vnext_m2.production import context_qualification as owner
from aipe_vnext_m2.production.binding_continuity import read,paths,inventory
from aipe_vnext_m2.production.validation_evidence import pin
from aipe_vnext_m2.production.role_authority import require
POINTS=('relation_assessment','relation_temporary','relation_link_before_index','relation_index',
        'publisher_assessment_temporary','publisher_assessment_file','publisher_assessment_index',
        'publisher_admission_before_retain','publisher_after_retain','delegation_reserved',
        'delegation_temporary','delegation_emission_file','delegation_owner_index','delegation_committed')

def run(input_ref):
    packet=read(input_ref);p=packet['proposal'];workspace,registry=paths(p)
    require(packet['classification']=='ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE' and
        p['authorization_platform_ref']['synthetic'] is True and
        Path(p['new_binding']['skill_root'])==SOURCE and SOURCE.parent==workspace.parent,
        'EXACT_SYNTHETIC_CRASH_SUBJECT_REQUIRED')
    point=packet['point'];require(point in POINTS,'EXACT_CRASH_POINT_REQUIRED')
    from aipe_vnext_m2.gates.contracts import canonical_hash
    initial_state=json.loads((workspace/'human-decisions/working.json').read_text())
    require(set(initial_state.get('e2_context_delegations',{}))=={canonical_hash(p['historical_delegation_ref'])} and
        initial_state['e2_context_delegations'][canonical_hash(p['historical_delegation_ref'])]['ref']==p['historical_delegation_ref'],
        'EXACT_INITIAL_DELEGATION_REQUIRED')
    historical=json.loads(read(p['historical_delegation_ref'])['claim'])
    evidence_root=Path(historical['source_facts']['domain_roots']['evidence'])
    require(evidence_root==workspace/'e2-owned/evidence','EXACT_TEST_EVIDENCE_ROOT_REQUIRED')
    initial_files=set(inventory(evidence_root));relation_ref=None;action_calls=[]
    journal=workspace.parent/'isolated-publisher-crash.json'
    def stop(observed):
        require(observed==point,'WRONG_ORIGINAL_CRASH_BOUNDARY')
        state=workspace/'human-decisions/working.json'
        actual_state=json.loads(state.read_text())
        require(not action_calls,'CRASH_DRIVER_UNEXPECTED_ACTION')
        require(pin(Path(p['historical_delegation_ref']['ref']))==p['historical_delegation_ref'],
            'CRASH_OLD_DELEGATION_MUTATED')
        actual_usage=owner.retry_facts(evidence_root)
        require(actual_usage==p['retry_refs'],'CRASH_USAGE_LINEAGE_CHANGED')
        new_files=[pin(evidence_root/name) for name in inventory(evidence_root) if name not in initial_files]
        facts={'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE','point':point,
            'exit_code':81+POINTS.index(point),'working_ref':pin(state),'workspace_inventory':inventory(workspace),
            'registry_inventory':inventory(registry),'old_delegation_ref':p['historical_delegation_ref'],
            'finding_ref':p['finding_ref'],'old_retry_refs':p['retry_refs'],'callback_count':len(action_calls),'actual_usage_refs':actual_usage,'relation_ref':relation_ref,
            'actual_owner_index':actual_state,'new_file_refs':new_files,
            'runtime_resume':False,'publication_completion_observed':False}
        with journal.open('x') as stream:
            json.dump(facts,stream,sort_keys=True);stream.flush();os.fsync(stream.fileno())
        directory=os.open(journal.parent,os.O_RDONLY)
        try:os.fsync(directory)
        finally:os.close(directory)
        os._exit(facts['exit_code'])
    original_assess=owner.assess_binding_continuity
    def assess(*args,**kwargs):
        result=original_assess(*args,**kwargs)
        if point=='relation_assessment':stop(point)
        return result
    original_control=owner._continuity_control_save
    def control(proposal,state):
        nonlocal relation_ref
        require(proposal==p,'EXACT_CRASH_PROPOSAL_REQUIRED')
        records=state.get('e2_binding_continuities',{}).get('records',{})
        if records:
            require(len(records)==1,'EXACT_RELATION_RECORD_REQUIRED')
            key,row=next(iter(records.items()));relation_ref=row['ref']
            require(key==canonical_hash(relation_ref) and row['new_binding_hash']==p['new_binding']['binding_hash'],
                'EXACT_CRASH_RELATION_REQUIRED')
        if point=='relation_link_before_index' and state.get('e2_binding_continuities',{}).get('revision')==1 and not state.get('e2_publisher_reentries'):
            stop(point)
        result=original_control(proposal,state)
        if point=='relation_index' and state.get('e2_binding_continuities',{}).get('revision')==1 and not state.get('e2_publisher_reentries'):
            stop(point)
        if point=='publisher_assessment_index' and any(row['status']=='ASSESSED' for row in state.get('e2_publisher_reentries',{}).values()):
            stop(point)
        return result
    original_save=owner._save
    def save(working,state):
        require(relation_ref is not None and set(state.get('e2_publisher_reentries',{}))=={canonical_hash(relation_ref)},
            'EXACT_CRASH_PUBLISHER_INDEX_REQUIRED')
        original=state['e2_context_delegations'].get(canonical_hash(p['historical_delegation_ref']))
        require(original==initial_state['e2_context_delegations'][canonical_hash(p['historical_delegation_ref'])],
            'CRASH_HISTORICAL_INDEX_CHANGED')
        result=original_save(working,state)
        statuses=[row['status'] for row in state.get('e2_publisher_reentries',{}).values()]
        extra=[row for row in state.get('e2_context_delegations',{}).values() if row['ref']!=p['historical_delegation_ref']]
        require(len(extra)<=1,'EXACT_CRASH_NEW_DELEGATION_REQUIRED')
        if extra:
            new_body=json.loads(read(extra[0]['ref'])['claim'])
            require(new_body['context_id']==historical['context_id'] and new_body['fixed_subject']==p['fixed_subject'] and
                new_body['publisher_assessment_ref']==state['e2_publisher_reentries'][canonical_hash(relation_ref)]['assessment_ref'],
                'EXACT_CRASH_PUBLICATION_REQUIRED')
        if statuses==['COMMITTED']:
            require(len(extra)==1 and state['e2_publisher_reentries'][canonical_hash(relation_ref)]['publication_ref']==extra[0]['ref'],
                'EXACT_CRASH_COMMITTED_REFERENCE_REQUIRED')
        if point=='delegation_reserved' and statuses==['RESERVED'] and len(state.get('e2_context_delegations',{}))==1:stop(point)
        if point=='delegation_owner_index' and statuses==['RESERVED'] and len(state.get('e2_context_delegations',{}))==2:stop(point)
        if point=='delegation_committed' and statuses==['COMMITTED']:stop(point)
        return result
    from aipe_vnext_m2.kernel.protected_paths import ShadowWriter
    original_write=ShadowWriter.write_text
    def write(writer,relative,content,**kwargs):
        name=str(relative);root=Path(writer.shadow_root);kind='relation' if name.endswith('.continuity') else 'publisher_assessment' if name.endswith('.assessment') else None
        if name.endswith('.json'):
            try:body=json.loads(json.loads(content).get('claim','{}'))
            except (ValueError,TypeError):body={}
            if body.get('publisher_assessment_ref'):kind='delegation'
        if kind=='relation':
            body=json.loads(content)
            require(root==evidence_root/'.binding-continuity' and body['proposal']==p and
                name==canonical_hash(body)+'.continuity','EXACT_RELATION_WRITER_REQUIRED')
        elif kind=='publisher_assessment':
            body=json.loads(content)
            require(root==evidence_root/'.publisher-assessments' and body['relation_ref']==relation_ref and
                name==canonical_hash(body)+'.assessment','EXACT_PUBLISHER_ASSESSMENT_WRITER_REQUIRED')
        elif kind=='delegation':
            emitted=json.loads(content)
            live=json.loads((workspace/'human-decisions/working.json').read_text())
            publication=live['e2_publisher_reentries'][canonical_hash(relation_ref)]
            require(root==evidence_root/'CORRECTIVE' and name==emitted['evidence_id']+'.json' and
                body['fixed_subject']==p['fixed_subject'] and body['context_id']==historical['context_id'] and
                body['requested_role']=='CORRECTIVE' and
                body['publisher_assessment_ref']==publication['assessment_ref'] and
                body['source_facts']['binding_hash']==p['new_binding']['binding_hash'],
                'EXACT_DELEGATION_WRITER_REQUIRED')
        temporary_point={'relation':'relation_temporary','publisher_assessment':'publisher_assessment_temporary','delegation':'delegation_temporary'}.get(kind)
        if point==temporary_point:
            original_fence=kwargs.get('before_commit')
            def fence():
                if original_fence is not None:original_fence()
                stop(point)
            kwargs['before_commit']=fence
        result=original_write(writer,relative,content,**kwargs)
        if point=='publisher_assessment_file' and kind=='publisher_assessment':stop(point)
        if point=='delegation_emission_file' and kind=='delegation':stop(point)
        return result
    from aipe_vnext_m2.production import execution_admission
    original_retain=execution_admission.retain_role
    def retain(role):
        require(role.descriptor().get('publisher_admission') is not None,'EXACT_PUBLISHER_ISSUANCE_REQUIRED')
        if point=='publisher_admission_before_retain':stop(point)
        result=original_retain(role)
        if point=='publisher_after_retain':stop(point)
        return result
    from aipe_vnext_m2.production.role_authority import RoleExecution
    original_validate=RoleExecution.validate
    def counted_validate(*args,**kwargs):
        action_calls.append(True);return original_validate(*args,**kwargs)
    with ExitStack() as stack:
        for target,name,value in ((owner,'assess_binding_continuity',assess),(owner,'_continuity_control_save',control),
                (owner,'_save',save),(ShadowWriter,'write_text',write),(execution_admission,'retain_role',retain),(RoleExecution,'validate',counted_validate)):
            stack.enter_context(patch.object(target,name,value))
        relation=owner.register_binding_continuity(p,expected_revision=0)
        request_path=workspace.parent/'isolated-crash-publisher-input.json'
        request_path.write_text(json.dumps({'relation_ref':relation,'envelope':packet['envelope'],'expires_at':packet['expires_at']}))
        from aipe_vnext_m2.production.publisher_reentry import publish
        publish(pin(request_path))
    raise AssertionError('ORIGINAL_CRASH_POINT_NOT_REACHED:'+point)

def fresh_read(input_ref):
    packet=read(input_ref);p=packet['proposal'];workspace,registry=paths(p)
    require(packet['classification']=='ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE' and
        p['authorization_platform_ref']['synthetic'] is True and SOURCE.parent==workspace.parent and
        Path(p['new_binding']['skill_root'])==SOURCE,'ISOLATED_FRESH_READ_REQUIRED')
    journal=json.loads((workspace.parent/'isolated-publisher-crash.json').read_text())
    before={'workspace':inventory(workspace),'registry':inventory(registry),
            'source':inventory(SOURCE),'usage_refs':owner.retry_facts(workspace/'e2-owned/evidence')}
    from aipe_vnext_m2.production import role_authority
    from aipe_vnext_m2.production.role_authority import AuthorityRejected
    from aipe_vnext_m2.kernel.protected_paths import ShadowWriter
    issue_attempts=[];write_attempts=[];live_observations=[];facts=[]
    def forbid_issue(*args,**kwargs):
        issue_attempts.append(True)
        raise AuthorityRejected('CRASH_FRESH_READER_MUST_NOT_ISSUE')
    def forbid_write(*args,**kwargs):
        write_attempts.append(True)
        raise AuthorityRejected('CRASH_FRESH_READER_MUST_NOT_WRITE')
    state=json.loads((workspace/'human-decisions/working.json').read_text())
    with patch.object(role_authority,'_issue',forbid_issue),patch.object(ShadowWriter,'write_text',forbid_write):
        relation_paths=set((workspace/'e2-owned/evidence/.binding-continuity').glob('*.continuity'))
        for ref in journal['new_file_refs']:
            path=Path(ref['ref'])
            if path.parent==workspace/'e2-owned/evidence/.binding-continuity' and read(ref).get('proposal')==p:
                relation_paths.add(path)
        for path in sorted(relation_paths):
            ref=pin(path);indexed=owner.canonical_hash(ref) in state.get('e2_binding_continuities',{}).get('records',{})
            try:owner.verify_binding_continuity(workspace,ref)
            except (AuthorityRejected,ValueError) as exc:
                diagnostic=str(exc)
                facts.append({'ref':ref,'reader':'REJECTED','diagnostic':diagnostic,'authority_granted':False})
            else:
                require(indexed,'ORPHAN_RELATION_ACCEPTED')
                facts.append({'ref':ref,'reader':'FACTS_ONLY_NO_ROLE','authority_granted':False})
        relation_ref=journal.get('relation_ref')
        if relation_ref and owner.canonical_hash(relation_ref) in state.get('e2_binding_continuities',{}).get('records',{}):
            from aipe_vnext_m2.product.store import CandidateRepository
            from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
            from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
            from aipe_vnext_m2.governance.repository_bootstrap import initialize_production_runtime_repository_bootstrap
            from aipe_vnext_m2.governance.repository_binding import bind_production_runtime_repository
            from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
            from aipe_vnext_m2.production.progression import WorkingContext
            from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
            repository=CandidateRepository(Path(p['repository_root']),PathWritePolicy.create((workspace,),()))
            binding=resolve_active_production_quick_binding()
            rb=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repository,binding),repository)
            prefix_blocked=journal['point'] in {'publisher_assessment_temporary','publisher_assessment_file',
                'delegation_temporary','delegation_emission_file'}
            try:
                runtime=FormalProductGateRuntime(workspace,repository,rb,binding,p['candidate_id'],binding_continuity_ref=relation_ref)
            except (AuthorityRejected,ValueError) as exc:
                require(prefix_blocked and str(exc)=='PROTECTED_STATE_CHANGED_OR_UNPROVEN',
                    'UNEXPECTED_CRASH_RECONSTRUCTION_REJECTION:'+str(exc))
                facts.append({'ref':relation_ref,'reader':'RECONSTRUCTION_REJECTED',
                    'diagnostic':str(exc),'authority_granted':False})
            else:
                require(not prefix_blocked,'PARTIAL_CRASH_INVENTORY_ACCEPTED')
                proof=p['authorization_platform_ref']
                runtime._codex_decision_adapter=CodexHumanDecisionAdapter._for_test(runtime,Path(proof['path']),proof['thread_id'])
                live_observations.append(len(getattr(runtime,'_e2_live_roles',{})))
                require(live_observations[-1]==0,'CRASH_ROLE_AUTOMATICALLY_RESTORED')
                working=WorkingContext(runtime)
                assessment_refs={}
                for reference in journal['new_file_refs']:
                    if Path(reference['ref']).parent==workspace/'e2-owned/evidence/.publisher-assessments':
                        if read(reference).get('schema_version')=='AIPE_FRESH_PUBLISHER_ASSESSMENT_V1':
                            assessment_refs[reference['ref']]=reference
                for reference in assessment_refs.values():
                    try:owner.verify_publisher_assessment(working,reference)
                    except AuthorityRejected as exc:
                        diagnostic=str(exc)
                        require(diagnostic=='PUBLISHER_ASSESSMENT_STALE_OR_REPLAYED',
                            'WRONG_PARTIAL_PUBLISHER_ASSESSMENT_REJECTION:'+diagnostic)
                        facts.append({'ref':reference,'reader':'REJECTED','diagnostic':diagnostic,'authority_granted':False})
                    else:
                        require(state['e2_publisher_reentries'][owner.canonical_hash(relation_ref)]['status']=='ASSESSED',
                            'CRASH_ASSESSMENT_ACCEPTANCE_CHANGED')
                        facts.append({'ref':reference,'reader':'ASSESSED_FACTS_ONLY_NO_ROLE','authority_granted':False})
                candidates={}
                for entry in state.get('e2_context_delegations',{}).values():
                    if entry['ref']!=p['historical_delegation_ref']:candidates[entry['ref']['ref']]=entry['ref']
                for ref in journal['new_file_refs']:
                    if not ref['ref'].endswith('.json'):continue
                    row=read(ref)
                    try:body=json.loads(row.get('claim','{}'))
                    except (ValueError,TypeError):continue
                    if body.get('schema_version')==owner.DELEGATION:
                        candidates[ref['ref']]=ref
                for ref in candidates.values():
                    indexed=owner.canonical_hash(ref) in state.get('e2_context_delegations',{})
                    try:owner._delegation(working,ref)
                    except AuthorityRejected as exc:diagnostic=str(exc)
                    else:raise AssertionError('UNCOMPLETED_PUBLICATION_ACCEPTED')
                    expected=('QUALIFICATION_BLOCKED:ORIGINAL_PUBLICATION_NOT_PROVEN' if indexed else
                              'QUALIFICATION_BLOCKED:UNREGISTERED_OWNER_DELEGATION')
                    require(diagnostic==expected,'WRONG_UNCOMPLETED_PUBLICATION_REJECTION:'+diagnostic)
                    facts.append({'ref':ref,'reader':'REJECTED','diagnostic':diagnostic,'indexed':indexed,'authority_granted':False})
                live_observations.append(len(getattr(runtime,'_e2_live_roles',{})))
                require(live_observations[-1]==0,'CRASH_ROLE_AUTOMATICALLY_RESTORED')
    after={'workspace':inventory(workspace),'registry':inventory(registry),
           'source':inventory(SOURCE),'usage_refs':owner.retry_facts(workspace/'e2-owned/evidence')}
    require(before==after,'CRASH_FRESH_READER_CHANGED_STATE')
    require(not issue_attempts and not write_attempts,'CRASH_FRESH_READER_AUTHORITY_OR_MUTATION_ATTEMPT')
    return {'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE','point':journal['point'],
        'runtime_constructed':len(live_observations)==2,'facts':facts,'issuer_call_count':len(issue_attempts),'writer_call_count':len(write_attempts),
        'live_role_counts':live_observations,'before':before,'after':after,'no_retry_or_completion':True}

if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in {'isolated-publisher-crash','isolated-publisher-crash-read'},
        'EXACT_ISOLATED_CRASH_ACTION_REQUIRED')
    ref=json.loads(os.environ['AIPE_ISOLATED_CRASH_INPUT'])
    if sys.argv[1]=='isolated-publisher-crash':run(ref)
    else:print(json.dumps(fresh_read(ref),sort_keys=True))
