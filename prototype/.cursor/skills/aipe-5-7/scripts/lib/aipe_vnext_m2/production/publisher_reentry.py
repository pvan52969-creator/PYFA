"""Thin private publisher controller. Inputs are facts, never authority."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def publish(input_ref):
    from aipe_vnext_m2.production.binding_continuity import read, paths
    from aipe_vnext_m2.production.validation_evidence import pin
    from aipe_vnext_m2.production.context_qualification import verify_binding_continuity, publish_fresh_publisher_delegation
    from aipe_vnext_m2.production.role_authority import fresh_publisher_entry, require
    from aipe_vnext_m2.product.store import CandidateRepository
    from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
    from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
    from aipe_vnext_m2.governance.repository_bootstrap import initialize_production_runtime_repository_bootstrap
    from aipe_vnext_m2.governance.repository_binding import bind_production_runtime_repository
    from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
    from aipe_vnext_m2.production.progression import WorkingContext
    from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
    request=read(input_ref)
    require(set(request)=={'relation_ref','envelope','expires_at'}, 'PUBLISHER_INPUT_TYPE_INVALID')
    relation=read(request['relation_ref']);proposal=relation['proposal'];workspace,_=paths(proposal)
    verify_binding_continuity(workspace,request['relation_ref'],'publisher')
    require(proposal['publisher_controller']['source_ref']==pin(Path(__file__).resolve()),
            'PUBLISHER_CONTROLLER_SCOPE_CHANGED')
    repository=CandidateRepository(Path(proposal['repository_root']),PathWritePolicy.create((workspace,),()))
    binding=resolve_active_production_quick_binding()
    rb=bind_production_runtime_repository(initialize_production_runtime_repository_bootstrap(repository,binding),repository)
    runtime=FormalProductGateRuntime(workspace,repository,rb,binding,proposal['candidate_id'],
                                   binding_continuity_ref=request['relation_ref'])
    # Real context provenance stays real; this controller never creates a Human
    # observation or changes the fixture's retained synthetic Human provenance.
    proof=proposal['authorization_platform_ref']
    runtime._codex_decision_adapter=(CodexHumanDecisionAdapter._for_test(runtime,Path(proof['path']),proof['thread_id'])
                                    if proof['synthetic'] else CodexHumanDecisionAdapter(runtime))
    role=fresh_publisher_entry(WorkingContext(runtime),request['relation_ref'],envelope=request['envelope'])
    _,receipt=publish_fresh_publisher_delegation(role,expires_at=request['expires_at'],
                                              publication_controller=proposal['publisher_controller'])
    return receipt


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['publisher-reentry'])
    parser.parse_args()
    # A pinned external packet avoids mutable extra command arguments. The
    # original owners still revalidate every fact and issue the only authority.
    value=os.environ.get('AIPE_PRIVATE_PUBLISHER_REENTRY_INPUT')
    if value is None:raise ValueError('PUBLISHER_PINNED_INPUT_REQUIRED')
    print(json.dumps(publish(json.loads(value)),sort_keys=True))


if __name__=='__main__':main()
