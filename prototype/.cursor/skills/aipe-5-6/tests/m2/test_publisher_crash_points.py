"""Original-owner C02 crash-point oracles; no fixture/authority recovery."""
import json,os,secrets,shutil,subprocess,sys,unittest
from pathlib import Path
from tests.m2.test_binding_continuity import PublisherControlBase,ROOT
from tests.m2.continuity_publisher_crash_driver import POINTS
from aipe_vnext_m2.production import context_qualification as owner
from aipe_vnext_m2.production.binding_continuity import inventory,read
from aipe_vnext_m2.production.validation_evidence import pin
from aipe_vnext_m2.gates.contracts import canonical_hash

EXPECTED={
'relation_assessment':(0,None,0,0,0,0),
'relation_temporary':(0,None,0,1,0,0),
'relation_link_before_index':(0,None,1,0,0,0),
'relation_index':(1,None,1,0,0,0),
'publisher_assessment_temporary':(1,None,1,1,0,0),
'publisher_assessment_file':(1,None,1,0,1,0),
'publisher_assessment_index':(1,'ASSESSED',1,0,1,0),
'publisher_admission_before_retain':(1,'ADMITTED',1,0,1,0),
'publisher_after_retain':(1,'ADMITTED',1,0,1,0),
'delegation_reserved':(1,'RESERVED',1,0,1,0),
'delegation_temporary':(1,'RESERVED',1,1,1,0),
'delegation_emission_file':(1,'RESERVED',1,0,1,1),
'delegation_owner_index':(1,'RESERVED',1,0,1,1),
'delegation_committed':(1,'COMMITTED',1,0,1,1),
}

def run_crash_oracle(test,point):
    p=test.proposal;workspace=test.workspace;registry=Path(p['registry'])
    packet=workspace.parent/'isolated-crash-input.json'
    packet.write_text(json.dumps({'classification':'ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE',
        'proposal':p,'point':point,'envelope':test.envelope,'expires_at':p['valid_until']},sort_keys=True))
    driver=Path(p['new_binding']['skill_root'])/'tests/m2/continuity_publisher_crash_driver.py'
    env=dict(os.environ,AIPE_ISOLATED_CRASH_INPUT=json.dumps(pin(packet)))
    registry_before=inventory(registry);protected={name:pin(workspace/name)['sha256'] for name in p['protected_inventory']}
    actual=subprocess.run([sys.executable,'-B',str(driver),'isolated-publisher-crash'],
        cwd=str(driver.parent),env=env,capture_output=True,text=True)
    expected_exit=81+POINTS.index(point)
    report=workspace.parent/'isolated-publisher-process.json'
    report.write_text(json.dumps({'argv':actual.args,'cwd':str(driver.parent),'returncode':actual.returncode,
        'stdout':actual.stdout,'stderr':actual.stderr},sort_keys=True))
    test.assertEqual(expected_exit,actual.returncode,actual.stderr+actual.stdout)
    journal=workspace.parent/'isolated-publisher-crash.json';facts_ref=pin(journal);facts=json.loads(journal.read_text())
    test.assertEqual(point,facts['point']);test.assertEqual(expected_exit,facts['exit_code'])
    test.assertEqual(0,facts['callback_count']);test.assertFalse(facts['publication_completion_observed'])
    test.assertEqual(facts['working_ref'],pin(workspace/'human-decisions/working.json'))
    test.assertEqual(facts['workspace_inventory'],inventory(workspace))
    test.assertEqual(facts['registry_inventory'],inventory(registry));test.assertEqual(registry_before,inventory(registry))
    test.assertEqual(test.old_ref,pin(Path(test.old_ref['ref'])))
    test.assertEqual(test.finding,pin(Path(test.finding['ref'])))
    test.assertEqual(p['retry_refs'],owner.retry_facts(test.fx.outputs/'evidence'))
    for ref in facts['new_file_refs']:test.assertEqual(ref,pin(Path(ref['ref'])))
    state=json.loads((workspace/'human-decisions/working.json').read_text())
    test.assertEqual(facts['actual_owner_index'],state)
    generation,status,relations,temporaries,assessments,delegations=EXPECTED[point]
    index=state.get('e2_binding_continuities',{'revision':0,'records':{}})
    test.assertEqual(generation,index['revision']);test.assertEqual(generation,len(index['records']))
    publishers=state.get('e2_publisher_reentries',{})
    test.assertEqual(0 if status is None else 1,len(publishers))
    if status is not None:
        test.assertEqual({canonical_hash(facts['relation_ref'])},set(publishers))
        test.assertEqual(status,next(iter(publishers.values()))['status'])
    expected_count=2 if point in {'delegation_owner_index','delegation_committed'} else 1
    test.assertEqual(expected_count,len(state['e2_context_delegations']))
    evidence=workspace/'e2-owned/evidence'
    relation_files=list((evidence/'.binding-continuity').glob('*.continuity'))
    assessment_files=list((evidence/'.publisher-assessments').glob('*.assessment'))
    temporary_files=list(evidence.rglob('.m2-*'))
    new_delegations=[]
    for ref in facts['new_file_refs']:
        if not ref['ref'].endswith('.json'):continue
        row=read(ref)
        try:body=json.loads(row.get('claim','{}'))
        except (ValueError,TypeError):continue
        if body.get('schema_version')==owner.DELEGATION:new_delegations.append(ref)
    test.assertEqual(relations,len(relation_files));test.assertEqual(assessments,len(assessment_files))
    test.assertEqual(temporaries,len(temporary_files));test.assertEqual(delegations,len(new_delegations))
    if point=='delegation_committed':test.assertEqual(new_delegations[0],next(iter(publishers.values()))['publication_ref'])
    for name,digest in protected.items():
        if name=='human-decisions/working.json':continue
        test.assertEqual(digest,pin(workspace/name)['sha256'])
    before={'workspace':inventory(workspace),'registry':inventory(registry),'source':inventory(p['new_binding']['skill_root'])}
    reread=subprocess.run([sys.executable,'-B',str(driver),'isolated-publisher-crash-read'],
        cwd=str(driver.parent),env=env,capture_output=True,text=True)
    fresh_report=workspace.parent/'isolated-publisher-read-process.json'
    fresh_report.write_text(json.dumps({'argv':reread.args,'cwd':str(driver.parent),'returncode':reread.returncode,
        'stdout':reread.stdout,'stderr':reread.stderr},sort_keys=True))
    test.assertEqual(0,reread.returncode,reread.stderr+reread.stdout)
    result=json.loads(reread.stdout)
    test.assertEqual(0,result['issuer_call_count']);test.assertEqual(0,result['writer_call_count'])
    test.assertEqual(point,result['point'])
    test.assertEqual('ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE',result['classification'])
    prefix_blocked=point in {'publisher_assessment_temporary','publisher_assessment_file',
        'delegation_temporary','delegation_emission_file'}
    test.assertEqual(bool(generation) and not prefix_blocked,result['runtime_constructed'])
    test.assertEqual([0,0] if generation and not prefix_blocked else [],result['live_role_counts'])
    test.assertEqual(result['before'],result['after'])
    expected_reads=[]
    relation_refs={str(path):pin(path) for path in relation_files}
    for reference in facts['new_file_refs']:
        if Path(reference['ref']).parent==evidence/'.binding-continuity' and read(reference).get('proposal')==p:
            relation_refs[reference['ref']]=reference
    test.assertEqual(0 if point=='relation_assessment' else 1,len(relation_refs))
    for reference in relation_refs.values():
        rejected=not generation or prefix_blocked
        expected_reads.append({'ref':reference,'reader':'REJECTED' if rejected else 'FACTS_ONLY_NO_ROLE',
            **({'diagnostic':'PROTECTED_STATE_CHANGED_OR_UNPROVEN' if prefix_blocked else 'CONTINUITY_STALE'} if rejected else {}),
            'authority_granted':False})
    if prefix_blocked:
        expected_reads.append({'ref':facts['relation_ref'],'reader':'RECONSTRUCTION_REJECTED',
            'diagnostic':'PROTECTED_STATE_CHANGED_OR_UNPROVEN','authority_granted':False})
    else:
        assessment_refs={}
        for reference in facts['new_file_refs']:
            if Path(reference['ref']).parent==evidence/'.publisher-assessments' and read(reference).get('schema_version')=='AIPE_FRESH_PUBLISHER_ASSESSMENT_V1':
                assessment_refs[reference['ref']]=reference
        test.assertEqual(1 if point in POINTS[4:] else 0,len(assessment_refs))
        for reference in assessment_refs.values():
            expected_reads.append({'ref':reference,
                'reader':'ASSESSED_FACTS_ONLY_NO_ROLE' if status=='ASSESSED' else 'REJECTED',
                **({} if status=='ASSESSED' else {'diagnostic':'PUBLISHER_ASSESSMENT_STALE_OR_REPLAYED'}),
                'authority_granted':False})
        for reference in new_delegations:
            indexed=canonical_hash(reference) in state.get('e2_context_delegations',{})
            expected_reads.append({'ref':reference,'reader':'REJECTED','indexed':indexed,
                'diagnostic':'QUALIFICATION_BLOCKED:ORIGINAL_PUBLICATION_NOT_PROVEN' if indexed else
                             'QUALIFICATION_BLOCKED:UNREGISTERED_OWNER_DELEGATION',
                'authority_granted':False})
    # Exact ref/disposition equality rejects missing readers and arbitrary preblocks.
    ordered=lambda values:sorted(values,key=lambda item:json.dumps(item,sort_keys=True))
    test.assertEqual(ordered(expected_reads),ordered(result['facts']))
    after={'workspace':inventory(workspace),'registry':inventory(registry),'source':inventory(p['new_binding']['skill_root'])}
    test.assertEqual(before,after)
    test.assertEqual(test.old_ref,pin(Path(test.old_ref['ref'])))
    test.assertEqual(test.finding,pin(Path(test.finding['ref'])))
    test.assertEqual(p['retry_refs'],owner.retry_facts(test.fx.outputs/'evidence'))
    test.assertEqual(facts_ref,pin(journal))
    capture=ROOT/'evidence/BATCH_E_PUBLISHER_REENTRY_CORRECTIVE_01'/('PUBLISHER_CRASH_'+point+'_'+secrets.token_hex(12))
    shutil.copytree(workspace.parent,capture,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    classification=capture/'CAPTURE_CLASSIFICATION.json'
    classification.write_text(json.dumps({'classification':'READ_ONLY_NONAUTHORITATIVE_SNAPSHOT',
        'point':point,'original_root':str(workspace.parent),'authority_reuse':False,
        'journal_ref':facts_ref,'process_ref':pin(report),'fresh_read_ref':pin(fresh_report),
        'actual_exit_code':actual.returncode,'inventory':inventory(capture)},sort_keys=True))
    print('PUBLISHER_CRASH_NATIVE_CAPTURE '+json.dumps({'point':point,'capture':str(capture),
        'capture_ref':pin(classification),'exit_code':actual.returncode,'fresh_read_exit':reread.returncode}),flush=True)

for point in POINTS:
    def native_oracle(self,_point=point):run_crash_oracle(self,_point)
    native_oracle.__name__='test_original_publisher_crash_'+point
    name='PublisherCrash'+''.join(part.title() for part in point.split('_'))+'Tests'
    globals()[name]=type(name,(PublisherControlBase,),{'__module__':__name__,native_oracle.__name__:native_oracle})
