"""Current/historical issue state derived from existing role evidence, never a store."""
import json
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.production.role_authority import require, AuthorityRejected
from aipe_vnext_m2.production.validation_evidence import (emit_record, read_record, stable_records,
    subject, platform_provenance, read_ref, verified_independence)
from aipe_vnext_m2.production.validation_semantics import derived


def record_corrective(role, finding_ref):
    from aipe_vnext_m2.production.validation_evidence import context_consumption
    with context_consumption(role):return _record_corrective(role,finding_ref)


def _record_corrective(role, finding_ref):
    require(role.descriptor()['role_id']=='CORRECTIVE','CORRECTIVE_ROLE_REQUIRED')
    finding=read_record(finding_ref)
    require(finding['kind']=='VALIDATION_RESULT' and finding['payload']['issue_owner'], 'OPEN_FINDING_REQUIRED')
    require(finding['evidence_id'] in role.descriptor()['corrective_of'], 'CORRECTIVE_ORIGINAL_FINDING_REQUIRED')
    from aipe_vnext_m2.production.revalidation_scope import impact
    from aipe_vnext_m2.production.role_authority import _subject_files
    delta=impact(finding,subject(role),_subject_files(role.descriptor()['domain_roots']['production']))
    return emit_record(role,'CORRECTIVE_LINK',{'impact':delta,'finding_ref':finding_ref,
        'finding_id':finding['payload']['finding_id'],'action_status':'CORRECTIVE_ACTION_COMPLETED',
        'target_subject':subject(role),'independent_final_success':False},inputs=[finding_ref])


def contract_lineage(record):
    contract=json.loads(read_ref(record['payload']['request']['contract_ref']))
    require(contract['subject']==record['subject'] and contract['claim_id']==record['payload']['claim_id']
        and bool(contract['source_refs']), 'CLOSURE_CONTRACT_BINDING_INVALID')
    for ref in contract['source_refs']:read_ref(ref)
    # Only the execution subject wrapper may advance after corrective. Formal content,
    # source identities and claim must remain exact; semantic equivalence is unsupported.
    return canonical_hash({k:v for k,v in contract.items() if k!='subject'})


def _closure_support(finding, corrective, validation, judgement):
    require(finding['kind']=='VALIDATION_RESULT' and finding['original_producer']=='VALIDATION'
        and finding['payload']['issue_owner'], 'CLOSURE_FINDING_INVALID')
    require(finding['subject']['project_ref']==corrective['subject']['project_ref']
        and corrective['subject']==corrective['payload']['target_subject'], 'CLOSURE_PROJECT_BINDING_INVALID')
    ident=finding['payload']['finding_id']
    require(corrective['kind']=='CORRECTIVE_LINK' and corrective['original_producer']=='CORRECTIVE'
        and corrective['payload']['finding_ref']==finding['source_ref']
        and corrective['payload']['finding_id']==ident
        and finding['evidence_id'] in corrective['corrective_of'], 'CLOSURE_CORRECTIVE_LINEAGE_INVALID')
    require(validation['kind']=='VALIDATION_RESULT' and validation['original_producer']=='VALIDATION'
        and validation['payload']['finding_id']==ident
        and validation['payload']['unified_outcome']['outcome_code']=='SUCCESS'
        and validation['payload']['validator_provider']['independence_level']=='INDEPENDENT_CONTEXT'
        and validation['subject']==corrective['payload']['target_subject'], 'INDEPENDENT_REVALIDATION_REQUIRED')
    require(judgement['kind']=='AUDIT_JUDGEMENT' and judgement['original_producer']=='AUDIT'
        and judgement['payload'].get('claim_supported') is True
        and judgement['subject']==validation['subject']
        and validation['source_ref'] in judgement['input_evidence'], 'FORMAL_AUDIT_JUDGEMENT_REQUIRED')
    require(finding['payload']['claim_id']==validation['payload']['claim_id'], 'CLOSURE_CLAIM_MISMATCH')
    require(finding['subject']['candidate_ref']==validation['subject']['candidate_ref']
        and contract_lineage(finding)==contract_lineage(validation), 'CLOSURE_REQUIREMENT_LINEAGE_MISMATCH')
    require(verified_independence(validation['payload']['validator_provider'],validation['provenance'],
        validation['subject'],validation['payload']['request']['producer_provenance_ref']), 'INDEPENDENT_REVALIDATION_REQUIRED')
    bundle=judgement['payload']['evidence_bundle']
    require(bundle['status']=='ALL_CONSISTENT' and any(r['source_ref']==validation['source_ref']
        and r['payload']['claim_id']==finding['payload']['claim_id'] for r in bundle['provider_evidence']),
        'AUDIT_CLAIM_CHAIN_MISMATCH')
    from aipe_vnext_m2.production.revalidation_scope import verify_coverage
    verify_coverage(finding,corrective,validation)
    contexts={validation['provenance']['thread_id'],judgement['provenance']['thread_id']}
    require(corrective['provenance']['thread_id'] not in contexts, 'CORRECTIVE_CANNOT_SELF_CLOSE')
    require(finding['created_at']<=corrective['created_at']<=validation['created_at']<=judgement['created_at'], 'CLOSURE_ORDER_INVALID')
    require(len({r['provenance']['synthetic'] for r in (finding,corrective,validation,judgement)})==1,
            'SYNTHETIC_REAL_EVIDENCE_MIXED')


def judge_closure(role, *, finding_ref, corrective_ref, validation_ref):
    from aipe_vnext_m2.production.validation_evidence import context_consumption
    with context_consumption(role):
        return _judge_closure(role,finding_ref=finding_ref,corrective_ref=corrective_ref,validation_ref=validation_ref)


def _judge_closure(role, *, finding_ref, corrective_ref, validation_ref):
    """Audit produces scoped evidence of closure support; it does not rewrite a finding."""
    require(role.descriptor()['role_id']=='AUDIT','AUDIT_ROLE_REQUIRED')
    finding,corrective,validation=map(read_record,(finding_ref,corrective_ref,validation_ref))
    judgement=role.audit_evidence([validation_ref],require_independent=True).to_dict()
    require(judgement['claim_supported'] and judgement['evidence_ref'],'CLOSURE_AUDIT_NOT_SUPPORTED')
    audit_record=read_record(judgement['evidence_ref'])
    _closure_support(finding,corrective,validation,audit_record)
    return emit_record(role,'AUDIT_JUDGEMENT',{'closure_for':finding['payload']['finding_id'],
        'finding_ref':finding_ref,'corrective_ref':corrective_ref,'validation_ref':validation_ref,
        'judgement_ref':judgement['evidence_ref'],'closed_subject':subject(role),
        'formal_closure_result':'SUPPORTED_SCOPED_ISSUE_CLOSURE','independent_final_success':False},
        inputs=[finding_ref,corrective_ref,validation_ref,judgement['evidence_ref']])


def current_issue_view(evidence_root, *, current_subject, required_refs=(), context_owner=None):
    if context_owner is not None:
        from aipe_vnext_m2.production.validation_evidence import owner_context_read
        with owner_context_read(context_owner):
            return _current_issue_view(evidence_root,current_subject=current_subject,required_refs=required_refs)
    return _current_issue_view(evidence_root,current_subject=current_subject,required_refs=required_refs)


def _current_issue_view(evidence_root, *, current_subject, required_refs=()):
    records,invalid,generation=stable_records(evidence_root)
    findings={};closures={};diagnostics=list(invalid)
    available={r['evidence_id'] for r in records}
    for ref in required_refs:
        try:require(read_record(ref)['evidence_id'] in available,'REQUIRED_HISTORY_NOT_IN_VIEW')
        except (AuthorityRejected,OSError,ValueError,KeyError,TypeError) as exc:
            diagnostics.append({'ref':ref,'diagnostic':str(exc)})
    for row in records:
        if row['subject']['project_ref']!=current_subject['project_ref']:continue
        p=row['payload']
        if row['kind']=='VALIDATION_RESULT' and p.get('issue_owner'):
            findings.setdefault((canonical_hash(row['subject']),p['finding_id']),[]).append(row)
        if row['kind']=='AUDIT_JUDGEMENT' and p.get('closure_for'):
            try:
                require(row['original_producer']=='AUDIT','CLOSURE_PRODUCER_INVALID')
                inputs=[read_record(p[k]) for k in ('finding_ref','corrective_ref','validation_ref','judgement_ref')]
                _closure_support(*inputs)
                require(p['closure_for']==inputs[0]['payload']['finding_id'] and p['closed_subject']==inputs[2]['subject']
                    and row['subject']==p['closed_subject'] and row['created_at']>=inputs[3]['created_at'], 'CLOSURE_BINDING_INVALID')
                require(row['provenance']['thread_id']!=inputs[1]['provenance']['thread_id'],'CORRECTIVE_CANNOT_SELF_CLOSE')
                closures.setdefault(p['closure_for'],[]).append(row)
            except (AuthorityRejected,OSError,ValueError,KeyError,TypeError) as exc:
                diagnostics.append({'ref':row['source_ref'],'diagnostic':str(exc)})
    opened=[];closed=[];history=[]
    for (_,ident),rows in sorted(findings.items()):
        rows.sort(key=lambda r:(r['created_at'],r['ordering_id']))
        latest=rows[-1];p=latest['payload'];valid=closures.get(ident,[])
        # A closure only covers the exact finding occurrence; later failures reopen it.
        covered=[c for c in valid if c['payload']['finding_ref']==latest['source_ref']]
        item={'finding_id':ident,'severity':p['severity'],'owner':p['issue_owner'],
            'source_refs':[r['source_ref'] for r in rows],
            'corrective_refs':[c['payload']['corrective_ref'] for c in valid],
            'closure_refs':[c['source_ref'] for c in valid], 'source_subject':latest['subject']}
        history.extend({**item,'state':'HISTORICAL_FOUND','source_ref':r['source_ref']} for r in rows)
        if covered:
            closed.append({**item,'state':'CURRENT_CLOSED'})
            history.append({**item,'state':'HISTORICAL_CLOSED'})
        else:opened.append({**item,'state':'CURRENT_OPEN'})
    # A generation is part of every view: concurrent old/new views are detectably different.
    complete=not diagnostics
    counts={s:sum(r['severity']==s for r in opened) if complete else None for s in ('P1','P2','P3')}
    return derived({'schema_version':'AIPE_CURRENT_ISSUE_VIEW_V1','subject':current_subject,
        'status':'COMPLETE' if complete else 'INVALID_EVIDENCE','generation':generation,
        'current_open':opened,'current_closed':closed,'historical_issues':history,
        'historical_closed':[r for r in history if r['state']=='HISTORICAL_CLOSED'],
        'severity_counts':counts,'current_open_p1_count':counts['P1'],'current_open_p2_count':counts['P2'],
        'diagnostics':diagnostics,'blocking':not complete or bool(counts['P1'] or counts['P2']),
        'source_refs':[r['source_ref'] for r in records],'execution_authorization':False})
