"""Upgrade legacy lifecycle fixtures with explicit, separately reviewed sources."""
from copy import deepcopy
import hashlib
from pathlib import Path

from aipe_vnext_m2.governance.repository_binding import create_trusted_test_repository_binding
from aipe_vnext_m2.product.contracts import content_hash, create_delta
from aipe_vnext_m2.production.host_contract import build_host_request
from aipe_vnext_m2.production.support import assess_and_attach, source_reference
from tests.m2.authority_fixture import CapturedSupportHost, TREE

_REPOSITORIES = {}


def register(repo, candidate):
    bound = create_trusted_test_repository_binding(repo, test_runtime_id='AUTHORITY_LIFECYCLE_FIXTURE')
    _REPOSITORIES[candidate['candidate_id']] = bound
    return bound


def binding_for(repo):
    for binding in _REPOSITORIES.values():
        if binding.repository is repo:
            return binding
    raise AssertionError('Fixture repository must be explicitly registered')


def assumption_reference():
    record = {'ref_id':'ASM-1','ref_type':'WORKING_ASSUMPTION','statement':'合成测试中暂保留退回后再次提交选项。','premise_refs':['SRC-1'],'reasoning':'仅用于测试可逆产品补全；不授予实际权限。','scope':'ISOLATED_SYNTHETIC_LIFECYCLE','producer':'LIFECYCLE_FIXTURE','authority_class':'NON_AUTHORITATIVE_AGENT_OUTPUT','unresolved_detail':'具体退回规则待审阅','reversible':True,'review_trigger':'替换合成测试需求时复查','impact':'仅影响离线测试产品'}
    return {'ref_id':'ASM-1','ref_type':'WORKING_ASSUMPTION','sha256':content_hash(record),'record':record}


def prepare(base, delta, snapshot):
    binding = _REPOSITORIES.get(base['candidate_id'])
    if not any(delta.get(kind) for kind in ('additions','modifications','removals')):
        return binding
    if binding is None:
        raise AssertionError('Current material lifecycle fixture needs a trusted repository')
    source = TREE/'tests/fixtures/authority-lifecycle-source.txt'
    goal = {'summary':'申请和评审合成测试','scope':{'included':['申请','评审','退回']},'source':{'source_path':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest()}}
    request = build_host_request(goal=goal,candidate=base,stage='SYNTHETIC_LIFECYCLE')
    proposal = {k:deepcopy(delta[k]) for k in ('rationale_summary','trace_refs','scope','additions','modifications','removals','assumption_dependencies','capability_dependencies','affected_entities')}
    expected = {
        ('pages','APPLICATION_WORKSPACE'):({'申请工作台'},'line[1]'),
        ('workflows','APPLICATION_REVIEW'):({'申请与评审主流程','申请评审流程'},'line[2]'),
        ('exceptions','REVIEW_RETURNED'):({'评审退回处理','退回处理'},'line[3]'),
    }
    rows=[]
    from aipe_vnext_m2.product.provenance import material_operations
    from aipe_vnext_m2.product.contracts import ENTITY_COLLECTIONS
    for target,material in material_operations(base,delta).items():
        op=material['operation']; entity=op.get('entity',{})
        labels,locator=expected[(op['collection'],entity[ENTITY_COLLECTIONS[op['collection']]])]
        assert entity['human_label'] in labels and set(entity)=={ENTITY_COLLECTIONS[op['collection']],'human_label','aliases','source_refs'} and not entity['aliases'] and not entity['source_refs']
        rows.append({'target':target,'basis_type':'SOURCE_GROUNDED','material':material,'support_status':'SUPPORTED','reason':'固定来源支持该申请/评审/退回概念；没有额外身份、权限或行为。','source_locator':locator})
    host=CapturedSupportHost(proposal,rows)
    response=host(request)
    units={u['ref_id']:source_reference(u) for u in request['goal']['product_context']['source_units']}
    for claim,row in zip(response['proposal']['claim_provenance'],rows):
        claim['basis_refs']=[units[row['source_locator']]]
    value=deepcopy(delta);value.pop('delta_hash',None);value['claim_provenance']=response['proposal']['claim_provenance']
    supported=assess_and_attach(binding=binding,candidate=base,delta=create_delta(value),context=request['goal']['product_context'],proposal=response['proposal'],reviewer=host.assess_support,snapshot=snapshot)
    delta.clear();delta.update(supported)
    return binding
