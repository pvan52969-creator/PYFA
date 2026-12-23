"""Isolated synthetic public-path restart worker; no production registry writes."""
import json
import os
from pathlib import Path
import sys


def run(phase, descriptor):
    from tests.m2.test_progression_policy import ProgressionPolicyTests
    from tests.m2.test_human_decision_authority import SyntheticCodexTranscript
    if phase in {'create','pending-create'}:
        fixture = ProgressionPolicyTests()
        fixture.setUp()
        session, adapter = fixture.start()
        before = session.candidate
        fixture.log.user('本场景现在授权你使用 QUICK，由 AGENT 控制 Q1-Q3 后续推进。')
        session.interact()
        assert session.progression['progression_control'] == 'HUMAN'
        assert not session.working_context.load().get('control_events')
        if phase == 'create':
            fixture.log.user('确认')
            session.interact()
            assert session.progression['progression_control'] == 'AGENT'
        assert before == session.candidate
        # Keep this test-owned temporary project at its original absolute path.
        fixture.fx.fx.temp._finalizer.detach()
        data = {'root': str(fixture.fx.fx.root), 'workspace': str(session._workspace),
                'candidate_id': session.candidate['candidate_id'], 'candidate': before,
                'transcript': str(fixture.log.path), 'thread': fixture.log.thread,
                'ordinal': fixture.log.ordinal, 'create_pid': os.getpid()}
        descriptor.write_text(json.dumps(data))
    else:
        from aipe_vnext_m2.production.quick import QuickProductSession
        from aipe_vnext_m2.production.host_contract import PRODUCTION_HOST_EDGE
        from aipe_vnext_m2.production.codex_decision import CodexHumanDecisionAdapter
        from aipe_vnext_m2.governance.runtime_activation import resolve_active_production_quick_binding
        from aipe_vnext_m2.governance import initialize_production_runtime_repository_bootstrap, bind_production_runtime_repository
        from aipe_vnext_m2.product.store import CandidateRepository
        from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
        from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
        data = json.loads(descriptor.read_text())
        assert data['create_pid'] != os.getpid()
        ws = Path(data['workspace'])
        os.environ['AIPE_R7_PRIVATE_TEST_RUNTIME_STATE'] = '1'
        os.environ['AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT'] = str(Path(data['root']) / 'registry')
        os.environ.pop('AIPE_M2_PRIVATE_TEST_HUMAN_EVIDENCE', None)
        binding = resolve_active_production_quick_binding()
        repo = CandidateRepository(ws / 'candidate-repository', PathWritePolicy.create((ws,), (Path(binding.skill_root),)))
        bootstrap = initialize_production_runtime_repository_bootstrap(repo, binding)
        repository_binding = bind_production_runtime_repository(bootstrap, repo)
        runtime = FormalProductGateRuntime(ws, repo, repository_binding, binding, data['candidate_id'])
        session = QuickProductSession(candidate_id=data['candidate_id'], repository=repo, formal_runtime=runtime,
                    review_packet={}, open_gate={}, runtime_binding=binding, workspace=ws, goal={},
                    run_id='NORMAL', host_edge=PRODUCTION_HOST_EDGE)
        adapter = CodexHumanDecisionAdapter._for_test(runtime, Path(data['transcript']), data['thread'])
        adapter.activate_working()
        assert session.candidate == data['candidate']
        if phase == 'pending-reload':
            assert session.progression['progression_control'] == 'HUMAN'
            log = SyntheticCodexTranscript.__new__(SyntheticCodexTranscript)
            log.path, log.thread, log.ordinal = Path(data['transcript']), data['thread'], data['ordinal']
            log.user('确认')
            session.interact()
            assert session.progression['progression_control'] == 'HUMAN'
            assert getattr(runtime, '_pending_control_request', None) is None
        elif phase == 'takeover':
            assert session.progression['progression_control'] == 'AGENT'
            assert session.progression['mode'] == 'QUICK'
            log = SyntheticCodexTranscript.__new__(SyntheticCodexTranscript)
            log.path, log.thread, log.ordinal = Path(data['transcript']), data['thread'], data['ordinal']
            log.user('我现在接管 progression control，从 AGENT 切回 HUMAN')
            session.interact()
            assert session.progression['progression_control'] == 'HUMAN'
            data['takeover_pid'] = os.getpid()
            descriptor.write_text(json.dumps(data))
        else:
            assert data['takeover_pid'] != os.getpid()
            assert session.progression['progression_control'] == 'HUMAN'
            assert session.progression['mode'] == 'NORMAL'
        assert session.candidate == data['candidate']
    state = session.working_context.load()
    assert len(state.get('control_events', [])) == (0 if phase.startswith('pending-') else 1 if phase == 'create' else 2)
    assert not session.open_gate
    assert not list((session._workspace / 'human-decisions/receipts').glob('*.json'))
    return {'phase': phase, 'pid': os.getpid(), 'test_observation': True,
            'module_origin': __import__('aipe_vnext_m2.production.progression', fromlist=['']).__file__,
            'progression': session.progression, 'events': state.get('control_events', []),
            'candidate_unchanged': session.candidate == data['candidate'], 'status': 'PASS'}


if __name__ == '__main__':
    print(json.dumps(run(sys.argv[1], Path(sys.argv[2])), ensure_ascii=False))
