"""Four fixed B3 profile checks; no profile language or lifecycle authority."""
import json
from pathlib import Path
from .identity import identity_inventory, identity_from_inventory, PROTECTED_IDENTITY_PROFILE
from ..interaction import compatibility
from ..interaction.grammar import grammar_identity
from ..production.validation_evidence import read_ref

PROFILE='manifests/aipe-profiles.json'
NAMES=('Skill','Candidate','Docs','Fixture/Runner')


class ProfileRejected(ValueError):
    def __init__(self, profile, field, expected, actual, source, reason='NOT_APPLICABLE'):
        self.detail={'profile':profile,'field':field,'expected':expected,'actual':actual,
                     'source':str(source),'reason':reason,
                     'remedy':'恢复当前制品的完整 profile/原 owner 来源后重新核验；不得以旧 PASS 或 exploration 替代。'}
        super().__init__(json.dumps(self.detail,ensure_ascii=False,default=str))


def check(ok,profile,field,expected,actual,source,reason='NOT_APPLICABLE'):
    if not ok: raise ProfileRejected(profile,field,expected,actual,source,reason)


def content_identity(root,meta):
    """Original tree hash over shipped payload, excluding only the self manifest.

    This is not the exact Candidate hash; build eligibility separately requires
    the external exact Candidate identity to avoid a self-referential hash.
    """
    roots=set(meta['required_roots'])|{'tests'}
    files={'SKILL.md','VERSION', 'manifests/aipe-product.json','examples/journeys.json'}
    rows=[r for r in identity_inventory(root) if not PROTECTED_IDENTITY_PROFILE.excludes(Path(r.path))
          and r.path!=PROFILE and (Path(r.path).parts[0] in roots or r.path in files)
          and not any(r.path==h or r.path.startswith(h+'/') for h in meta['historical_not_shipped'])]
    return identity_from_inventory(root,rows).tree_hash


def qualify(root,meta,*,context=None,exact_candidate=None):
    root=Path(root);source=root/PROFILE
    try: profiles=json.loads(source.read_text())
    except (ValueError,OSError) as exc: raise ProfileRejected('ALL','manifest','JSON object',str(exc),source,'MALFORMED')
    check(isinstance(profiles,dict),'ALL','manifest','object',profiles,source,'MALFORMED')
    for name in NAMES:
        p=profiles.get(name)
        check(isinstance(p,dict) and bool(p),name,'profile','nonempty object',p,source,'MISSING_PROFILE')
        for field in ('required_identity','source','owner','version_semantics','freshness_compatibility','positive','negative','applicability','binding'):
            value=p.get(field)
            valid=(isinstance(value,dict) and bool(value)) if field=='binding' else (
                isinstance(value,list) and bool(value) and all(isinstance(x,str) and x for x in value)) if field=='required_identity' else isinstance(value,str) and bool(value.strip())
            check(valid,name,field,'nonempty typed field',value,source,'MISSING_REQUIRED_FIELD')
    payload=content_identity(root,meta)
    skill=profiles['Skill']['binding'];candidate=profiles['Candidate']['binding'];docs=profiles['Docs']['binding'];fixture=profiles['Fixture/Runner']['binding']
    expected_skill={'skill_id':meta['skill_id'],'version':meta['version'],'main_entry':meta['main_entry'],
                    'required_references':meta['required_references'],'capabilities':meta['capabilities'],
                    'payload_tree_identity':payload}
    for field,expected in expected_skill.items():
        check(skill.get(field)==expected,'Skill',field,expected,skill.get(field),source,'INVALID_IDENTITY')
    expected_docs={'version':meta['docs_version'],'role':'CURRENT','linked_skill_id':meta['skill_id'],
                   'linked_skill_version':meta['version'],'required_docs':meta['current_docs'],
                   'payload_tree_identity':payload}
    for field,expected in expected_docs.items():
        check(docs.get(field)==expected,'Docs',field,expected,docs.get(field),source,'NOT_APPLICABLE')
    for field,expected in {'payload_tree_identity':payload,'exact_identity_source':'EXTERNAL_CURRENT_CANDIDATE',
                           'status':'PRODUCER_CANDIDATE_NOT_INDEPENDENT_PASS'}.items():
        check(candidate.get(field)==expected,'Candidate',field,expected,candidate.get(field),source,'STALE_CANDIDATE')
    lineage=candidate.get('source_lineage')
    check(isinstance(lineage,str) and len(lineage)==64,'Candidate','source_lineage','baseline identity',lineage,source,'MISSING_REQUIRED_FIELD')
    grammar={k:v for k,v in grammar_identity().items() if k!='ref'}
    check(fixture.get('grammar')==grammar,'Fixture/Runner','grammar',grammar,fixture.get('grammar'),source,'INVALID_IDENTITY')
    check(isinstance(fixture.get('expected_contract_identity'),dict) and bool(fixture['expected_contract_identity']),
          'Fixture/Runner','expected_contract_identity','explicit contract identity',fixture.get('expected_contract_identity'),source,'MISSING_REQUIRED_FIELD')
    for field in ('fixture_sha256','fixture_version','runner_path','runner_version','runner_sha256','expected_contract_version'):
        check(isinstance(fixture.get(field),str) and bool(fixture[field]),'Fixture/Runner',field,'nonempty string',fixture.get(field),source,'MISSING_REQUIRED_FIELD')
    runner=root/fixture['runner_path']
    from hashlib import sha256
    check(runner.resolve().is_relative_to(root.resolve()) and runner.is_file(),'Fixture/Runner','runner_path','shipped file',str(runner),source)
    check(sha256(runner.read_bytes()).hexdigest()==fixture['runner_sha256'],'Fixture/Runner','runner_sha256',fixture['runner_sha256'],sha256(runner.read_bytes()).hexdigest(),runner,'INVALID_IDENTITY')
    if context is None:
        return {'status':'STRUCTURALLY_VALID','formal_package_eligible':False,
                'missing':'EXACT_CANDIDATE_AND_B2_OWNER_QUALIFICATION_REQUIRED'}
    check(context.get('candidate_identity')==exact_candidate,'Candidate','candidate_identity',exact_candidate,context.get('candidate_identity'),'external qualification','STALE_CANDIDATE')
    check(context.get('source_lineage')==lineage,'Candidate','source_lineage',lineage,context.get('source_lineage'),'external qualification')
    review=context.get('baseline_review_ref')
    try: review_bytes=read_ref(review)
    except Exception as exc: raise ProfileRejected('Candidate','baseline_review_ref','valid pinned review source',str(exc),review,'INVALID_IDENTITY')
    check(lineage in review_bytes.decode(),'Candidate','review linkage',lineage,review,review)
    validation=context.get('validation_linkage',{})
    check(validation=={'candidate_identity':exact_candidate,'status':'NOT_EVALUATED_FOR_RELEASE'},'Candidate','validation_linkage',{'candidate_identity':exact_candidate,'status':'NOT_EVALUATED_FOR_RELEASE'},validation,'external qualification')
    b2=context.get('fixture_runner',{})
    result=compatibility.preflight(b2.get('request'),b2.get('provider'),b2.get('declaration'))
    check(result['status']=='COMPATIBLE','Fixture/Runner','compatibility','COMPATIBLE',result,'B2 preflight','COMPATIBILITY_REJECTED')
    actual=result['actual'];declaration=b2['declaration']
    expected_contract={k:actual['expected_contract'][k] for k in ('version','sha256')}
    check(fixture['expected_contract_identity']==expected_contract,'Fixture/Runner','expected_contract_identity',
          expected_contract,fixture['expected_contract_identity'],source,'NOT_APPLICABLE')
    for field,expected in {'fixture_sha256':declaration['fixture_ref']['sha256'],
                            'fixture_version':actual['fixture']['version'],'runner_version':actual['runner']['version'],
                            'runner_sha256':actual['runner']['module_sha256'],
                            'expected_contract_version':actual['expected_contract']['version']}.items():
        check(fixture[field]==expected,'Fixture/Runner',field,expected,fixture[field],source,'NOT_APPLICABLE')
    check(Path(actual['runner']['module_path']).resolve()==runner.resolve(),'Fixture/Runner','loaded_runner',str(runner),actual['runner']['module_path'],source)
    return {'status':'ELIGIBLE','formal_package_eligible':True,'candidate_identity':exact_candidate,
            'payload_tree_identity':payload,'baseline_review_ref':review,'validation_linkage':validation,
            'compatibility':result,'execution_authorization':False,'release_status':'NOT_EVALUATED'}
