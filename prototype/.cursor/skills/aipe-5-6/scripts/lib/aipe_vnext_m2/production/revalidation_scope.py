"""Exact corrective impact and scope coverage over existing contract/evidence owners."""
import json
from pathlib import Path
from .role_authority import require, _subject_files
from .validation_evidence import read_ref, read_record, subject
from .validation_semantics import derived
from aipe_vnext_m2.gates.contracts import canonical_hash

SCOPES=('TARGETED','AFFECTED_SCOPE','FULL')


def contract(record):
    p=record['payload'];value=json.loads(read_ref(p['request']['contract_ref']))
    require(value['claim_id']==p['claim_id'] and value['subject']==record['subject'],'SCOPE_CONTRACT_BINDING')
    for ref in value['source_refs']:read_ref(ref)
    return value


def manifest_delta(before, after):
    return [{'path':p,'before':before.get(p),'after':after.get(p)} for p in sorted(set(before)|set(after))
            if before.get(p)!=after.get(p)]


def impact(finding, current_subject, after):
    before=finding.get('subject_manifest')
    require(isinstance(before,dict) and canonical_hash(before)==finding['subject']['artifact_identity'],
            'ORIGINAL_SUBJECT_MANIFEST_REQUIRED')
    require(canonical_hash(after)==current_subject['artifact_identity'],'CORRECTIVE_SUBJECT_MANIFEST_MISMATCH')
    delta=manifest_delta(before,after)
    value={'original_subject':finding['subject'],'corrected_subject':current_subject,
        'changed_paths':delta,'original_finding_ref':finding['source_ref'],
        'claim_id':finding['payload']['claim_id'],'contract_ref':finding['payload']['request']['contract_ref']}
    return {**value,'delta_identity':canonical_hash(value)}


def trusted_dependency_boundary(finding, corrective):
    """Protected workflow metadata, carried by sealed Role lineage; never a request flag."""
    refs=finding.get('ownership_contract_refs', [])
    require(refs==corrective.get('ownership_contract_refs', []),'OWNERSHIP_LINEAGE_CHANGED')
    paths=set(finding['subject_manifest'])|set(corrective['subject_manifest'])
    catalog={};dependencies={};full=set()
    for ref in refs:
        value=json.loads(read_ref(ref))
        require(value.get('schema_version')=='AIPE_VALIDATION_OWNERSHIP_V1'
            and value.get('project_ref')==finding['subject']['project_ref']
            and value.get('candidate_ref')==finding['subject']['candidate_ref'], 'OWNERSHIP_SUBJECT_MISMATCH')
        require(value.get('complete') is True,'OWNERSHIP_COMPLETENESS_UNPROVEN')
        for name,row in value['path_contracts'].items():
            require(name not in catalog or catalog[name]==row,'AMBIGUOUS_OWNERSHIP')
            catalog[name]=row
        for key,sets in value['dependency_validation_sets'].items():
            dependencies.setdefault(key,set()).update(sets)
        full.update(value['full_validation_sets'])
    return {'complete':bool(refs and paths and paths<=set(catalog) and full),
        'path_contracts':catalog,'dependency_validation_sets':dependencies,
        'full_validation_sets':sorted(full),'source_refs':refs}


def owner_floor(path):
    # Owner paths are policy, not caller-supplied flags. Unknown paths still need proof.
    if path.startswith(('contracts/schemas/','scripts/lib/aipe_vnext_m2/gates/')):
        return 'FULL'
    if path.startswith(('scripts/lib/aipe_vnext_m2/production/','scripts/lib/aipe_vnext_m2/inspection/')):
        return 'AFFECTED_SCOPE'
    return 'TARGETED'


def scope_decision(finding, corrective):
    require(corrective['payload']['finding_ref']==finding['source_ref'],'SCOPE_FINDING_LINEAGE_MISMATCH')
    expected=impact(finding,corrective['subject'],corrective['subject_manifest'])
    require(corrective['payload']['impact']==expected,'CORRECTIVE_DELTA_MISMATCH')
    formal=contract(finding);policy=formal.get('governance',{});catalog=policy.get('path_contracts',{})
    trusted=trusted_dependency_boundary(finding,corrective)
    declared=policy.get('changed_paths')
    require(declared is None or declared==[r['path'] for r in expected['changed_paths']], 'DECLARED_DELTA_MISMATCH')
    changed=[r['path'] for r in expected['changed_paths']];unknown=[p for p in changed if p not in catalog]
    owners=set();sets={finding['payload']['claim_id']};dependencies=set();factors=[];shared=False;material=False
    for p in changed:
        row=catalog.get(p)
        if not isinstance(row,dict):continue
        for key in ('owners','validation_sets','dependencies','shared','authority','schema','evidence','cross_cutting','material'):
            require(key in row,'INCOMPLETE_PATH_CONTRACT:'+p)
        require(all(type(row[k]) is bool for k in ('shared','authority','schema','evidence','cross_cutting','material')),
                'TYPED_IMPACT_FLAGS_REQUIRED')
        owners.update(row['owners']);sets.update(row['validation_sets']);dependencies.update(row['dependencies'])
        shared=shared or any(row[k] for k in ('shared','authority','schema','evidence','cross_cutting'))
        material=material or row['material']
        factors.extend(p+':'+k for k in ('shared','authority','schema','evidence','cross_cutting','material') if row[k])
    dependency_map=policy.get('dependency_validation_sets',{})
    unresolved=[d for d in dependencies if d not in dependency_map]
    for d in dependencies:sets.update(dependency_map.get(d,[]))
    full=policy.get('full_validation_sets',[])
    selected='FULL' if unknown or unresolved or material or not changed or not policy else 'AFFECTED_SCOPE' if shared else 'TARGETED'
    risk=policy.get('risk',{})
    if risk.get('blast_radius')=='GLOBAL' or risk.get('reversibility')=='IRREVERSIBLE':selected='FULL'
    elif risk.get('blast_radius')=='SHARED' and selected=='TARGETED':selected='AFFECTED_SCOPE'
    minimum=policy.get('minimum_scope','TARGETED');require(minimum in SCOPES,'UNKNOWN_MINIMUM_SCOPE')
    selected=SCOPES[max(SCOPES.index(selected),SCOPES.index(minimum))]
    if selected=='FULL':sets.update(full)
    # Declared metadata can increase scope; only protected ownership proves completeness.
    trusted_sets=set();trusted_shared=False;trusted_material=False
    for path in changed:
        row=trusted['path_contracts'].get(path,{})
        owners.update(row.get('owners',[]));dependencies.update(row.get('dependencies',[]))
        trusted_sets.update(row.get('validation_sets',[]))
        for dep in row.get('dependencies',[]):
            if dep not in trusted['dependency_validation_sets']:trusted['complete']=False
            trusted_sets.update(trusted['dependency_validation_sets'].get(dep,[]))
        trusted_shared=trusted_shared or any(row.get(k) for k in ('shared','authority','schema','evidence','cross_cutting'))
        trusted_material=trusted_material or bool(row.get('material'))
        floor=owner_floor(path)
        selected=SCOPES[max(SCOPES.index(selected),SCOPES.index(floor))]
    if trusted_material:selected='FULL'
    elif trusted_shared and selected=='TARGETED':selected='AFFECTED_SCOPE'
    if not trusted['complete']:selected='FULL'
    # Referenced declarations never prove completeness, but conflicting consumers widen it.
    for ref in formal['source_refs']:
        value=json.loads(read_ref(ref))
        if isinstance(value,dict) and (value.get('owner') in changed or value.get('path') in changed):
            trusted_sets.update(value.get('validation_sets',value.get('required_validation_sets',[])))
            if value.get('shared') or value.get('authority') or len(value.get('consumers',[]))>1:
                if selected=='TARGETED':selected='AFFECTED_SCOPE'
    sets.update(trusted_sets)
    if selected=='FULL':sets.update(full)
    if risk.get('blast_radius') not in {'LOCAL','SHARED','GLOBAL'} or risk.get('reversibility') not in {'REVERSIBLE','IRREVERSIBLE'}:
        selected='FULL'
    if selected=='FULL':
        sets.update(full);sets.update(trusted['full_validation_sets'])
    sufficient_definition=bool(trusted['complete'] and policy and full and not unknown and not unresolved
        and risk.get('blast_radius') in {'LOCAL','SHARED','GLOBAL'}
        and risk.get('reversibility') in {'REVERSIBLE','IRREVERSIBLE'})
    return derived({'schema_version':'AIPE_REVALIDATION_SCOPE_V1','selected_scope':selected,
        'reason':'MATERIAL_OR_UNBOUNDED' if selected=='FULL' else 'SHARED_OWNER_IMPACT' if selected=='AFFECTED_SCOPE' else 'EXACT_LOCAL_CONTRACT',
        'affected_subjects':[expected['corrected_subject']],'finding_refs':[finding['source_ref']],
        'corrective_refs':[corrective['source_ref']],'dependency_refs':sorted(dependencies),
        'risk_factors':factors,'shared_owners':sorted(owners),'required_validation_sets':sorted(sets),
        'escalation_reason':{'unknown_paths':unknown,'unresolved_dependencies':unresolved,'material':material},
        'definition_complete':sufficient_definition,'impact':expected,'corrective_generation':corrective['ordering_id'],
        'provenance':{'formal_contract_ref':expected['contract_ref'],'policy_identity':canonical_hash(policy)},
        'dependency_authority':{'status':'TRUSTED_COMPLETE' if trusted['complete'] else 'UNKNOWN',
            'source_refs':trusted['source_refs'],'caller_metadata':'ADVISORY_ESCALATION_ONLY'},
        'execution_authorization':False})


def scope_for_role(role):
    """Only an admitted Corrective handoff can supply the corrective generation."""
    handoff=role.descriptor()['handoff'] or {}
    if handoff.get('source_role')!='CORRECTIVE':return None
    ref=handoff.get('subject_producer_ref');corrective=read_record(ref)
    require(corrective['kind']=='CORRECTIVE_LINK','CORRECTIVE_LINK_REQUIRED_FOR_REVALIDATION')
    finding=read_record(corrective['payload']['finding_ref'])
    decision=scope_decision(finding,corrective).to_dict()
    require(decision['impact']['corrected_subject']==subject(role),'REVALIDATION_DELTA_STALE')
    return decision


def verify_coverage(finding, corrective, validation):
    required=scope_decision(finding,corrective).to_dict()
    actual=validation['payload'].get('revalidation_scope')
    require(required['definition_complete'] and actual==required,'REVALIDATION_SCOPE_INSUFFICIENT')
    observations=validation['payload']['observation'].get('validation_sets',{})
    require(isinstance(observations,dict) and all(observations.get(s)=='PASS' for s in required['required_validation_sets']),
            'REVALIDATION_DEPENDENCY_COVERAGE_INSUFFICIENT')
    require(validation['subject']==required['impact']['corrected_subject'],'REVALIDATION_WRONG_CORRECTIVE_GENERATION')
    return {'revalidation_scope_sufficient':True,'selected_scope':required['selected_scope'],
        'actual_executed_validations':observations,'delta_identity':required['impact']['delta_identity'],
        'corrective_generation':required['corrective_generation']}
