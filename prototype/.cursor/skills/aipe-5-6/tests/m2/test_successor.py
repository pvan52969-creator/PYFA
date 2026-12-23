"""ISOLATED_NONAUTHORITATIVE_TEST_FIXTURE; no real lifecycle qualification."""
from copy import deepcopy
import json
import multiprocessing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates import durable_decision as decisions
from aipe_vnext_m2.production import successor as successor
from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.kernel.protected_paths import ShadowWriter, PathWritePolicy
from tests.m2 import test_active_decisions as views, test_role_question as roles

REPO = Path(__file__).resolve().parents[6]


def real_base():
    release = REPO / 'implementation/AIPE_5_1_TARGETED_RELEASE_01'
    prep = REPO / 'implementation/AIPE_5_1_RELEASE_PREPARATION_01'
    return successor.exact_base(successor.pin(release/'release-result.json'),
        successor.pin(release/'release-receipt.json'), successor.pin(prep/'release-record-schema.json'),
        successor.pin(prep/'release-receipt-schema.json'))


def exclusive_write(root, ready, start, output, content):
    root = Path(root); writer = ShadowWriter(root, PathWritePolicy.create((root,), ()))
    ready.put(True); start.wait(20)
    try: writer.write_text(Path('immutable.json'), content, no_replace=True); output.put('OK')
    except FileExistsError: output.put('EXISTS')


def owner_publish(role, origin_runtime, definition, proposals, ready, start, output):
    ready.put(True); start.wait(20)
    try: output.put(('OK', role.publish_successor(origin_runtime, definition, proposals)))
    except (ValueError, OSError) as exc: output.put(('REJECTED', type(exc).__name__))


def crash_owner_publication(role, origin_runtime, definition, proposals, point):
    if point == 'AFTER_ASSESSMENTS':
        with patch.object(type(role), 'write_text', side_effect=lambda *args, **kwargs: os._exit(73)):
            role.publish_successor(origin_runtime, definition, proposals)
    else:
        link = os.link
        def committed(source, target):
            link(source, target); os._exit(74)
        with patch('os.link', side_effect=committed):
            role.publish_successor(origin_runtime, definition, proposals)


def crash_publication(root, point):
    root = Path(root); writer = ShadowWriter(root, PathWritePolicy.create((root,), ()))
    if point == 'BEFORE_COMMIT':
        writer.write_text(Path('generation.json'), '{"complete":true}', no_replace=True,
            before_commit=lambda: os._exit(71))
    else:
        original_link = os.link
        def committed(source, target):
            original_link(source, target); os._exit(72)
        with patch('os.link', side_effect=committed):
            writer.write_text(Path('generation.json'), '{"complete":true}', no_replace=True)


class BaseAndPublicationTests(unittest.TestCase):
    def test_real_base_identity_and_missing_receipt_fail_closed(self):
        base = real_base()
        self.assertEqual('ed5296ea8ff33056ed03035ad4cedc7253be16076c67214df0645a7f5e29bbd0', base['identity']['sha256'])
        self.assertFalse(base['qualification_authority'])
        bad = {**base['receipt_ref'], 'sha256': '0'*64}
        with self.assertRaises(AuthorityRejected): successor.exact_base(base['identity'], bad,
            base['record_schema_ref'], base['receipt_schema_ref'])

    def test_cross_process_no_replace_and_fenced_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = multiprocessing.get_context('fork'); ready = ctx.Queue(); output = ctx.Queue(); start = ctx.Event()
            workers = [ctx.Process(target=exclusive_write, args=(tmp, ready, start, output, str(i))) for i in range(3)]
            for worker in workers: worker.start()
            for _ in workers: ready.get(timeout=20)
            start.set(); results = [output.get(timeout=20) for _ in workers]
            for worker in workers: worker.join(20); self.assertEqual(0, worker.exitcode)
            self.assertEqual(['EXISTS', 'EXISTS', 'OK'], sorted(results))
            root = Path(tmp); before = (root/'immutable.json').read_bytes()
            writer = ShadowWriter(root, PathWritePolicy.create((root,), ()))
            def reject(): raise AuthorityRejected('FINAL_OWNER_REVOKED')
            with self.assertRaises(AuthorityRejected): writer.write_text(Path('rejected.json'), 'partial',
                no_replace=True, before_commit=reject)
            self.assertFalse((root/'rejected.json').exists()); self.assertEqual(before, (root/'immutable.json').read_bytes())
            self.assertFalse(list(root.glob('.m2-r0-*')))

    def test_crash_before_and_after_link_has_no_partial_generation(self):
        for point, exit_code in [('BEFORE_COMMIT', 71), ('AFTER_COMMIT', 72)]:
            with tempfile.TemporaryDirectory() as tmp:
                worker = multiprocessing.get_context('fork').Process(target=crash_publication, args=(tmp, point))
                worker.start(); worker.join(20); self.assertEqual(exit_code, worker.exitcode)
                root = Path(tmp); target = root/'generation.json'
                if point == 'BEFORE_COMMIT': self.assertFalse(target.exists())
                else:
                    self.assertEqual({'complete': True}, json.loads(target.read_text()))
                    before = target.read_bytes()
                    writer = ShadowWriter(root, PathWritePolicy.create((root,), ()))
                    with self.assertRaises(FileExistsError): writer.write_text(Path('generation.json'), '{}', no_replace=True)
                    self.assertEqual(before, target.read_bytes())
                # Orphan temporaries are never canonical generation locators.
                self.assertTrue(list(root.glob('.m2-r0-*')))


class CompletionAcknowledgmentTests(unittest.TestCase):
    def test_original_q2_completion_ack_and_no_second_effect(self):
        from tests.m2.test_advisory_checkpoint import CheckpointTests
        from aipe_vnext_m2.production import execution_admission as admission
        from aipe_vnext_m2.kernel.authority_scope import ACTIVE
        fx = CheckpointTests(); fx.setUp(); calls = []
        original = admission._publish_completion_observations
        def observed(runtime, output, receipt):
            calls.append(True)
            bad = deepcopy(output); bad['output_hash'] = '0'*64
            with self.assertRaises(AuthorityRejected): original(runtime, bad, receipt)
            bad = deepcopy(receipt); bad['completed_candidate_ref']['candidate_hash'] = '0'*64
            with self.assertRaises(AuthorityRejected): original(runtime, output, bad)
            token = ACTIVE.set(object())
            try:
                with self.assertRaises(AuthorityRejected): original(runtime, output, receipt)
            finally: ACTIVE.reset(token)
            original(runtime, output, receipt)
            with self.assertRaises(AuthorityRejected): original(runtime, output, receipt)
            with self.assertRaises(AuthorityRejected): runtime.repository._mkdir(runtime.repository.root/'second-effect')
            effect = admission._ACTIVE.get()
            with self.assertRaises(AuthorityRejected): effect.host(lambda value: None)({})
            self.assertEqual(receipt, json.loads((runtime.workspace/'agent-output/completion-receipt.json').read_text()))
        try:
            with patch.object(admission, '_publish_completion_observations', side_effect=observed):
                fx.test_candidate_gate_change_new_process()
            self.assertEqual([True], calls)
        finally: fx.tearDown()

    def test_original_ack_payload_drift_after_temporary_preparation_is_not_published(self):
        from tests.m2.test_advisory_checkpoint import CheckpointTests
        from aipe_vnext_m2.production import execution_admission as admission
        fx = CheckpointTests(); fx.setUp(); calls = []
        original = admission._publish_completion_observations
        def observed(runtime, output, receipt):
            calls.append(True)
            native = runtime.repository.read(runtime.candidate_id)
            root = runtime.workspace/'agent-output'
            alias = root/'product-completion.json'; alias.symlink_to(root/'completion-receipt.json')
            try:
                with self.assertRaisesRegex(AuthorityRejected, 'PATH_ALIAS'): original(runtime, output, receipt)
            finally: alias.unlink()
            fsync = os.fsync; injected = []
            def drift(fd):
                fsync(fd)
                if not injected:
                    injected.append(True); receipt['completed_candidate_ref']['candidate_hash'] = '0'*64
            with patch('os.fsync', side_effect=drift):
                with self.assertRaisesRegex(AuthorityRejected, 'RECEIPT_MISMATCH'):
                    original(runtime, output, receipt)
            self.assertEqual([True], injected)
            self.assertFalse((root/'product-completion.json').exists())
            self.assertFalse((root/'completion-receipt.json').exists())
            self.assertFalse(list(root.glob('.m2-r0-*')))
            self.assertEqual(native, runtime.repository.read(runtime.candidate_id))
            with self.assertRaisesRegex(AuthorityRejected, 'ALREADY_CONSUMED'): original(runtime, output, receipt)
            raise AuthorityRejected('INJECTED_ACK_FAILED_WITH_COMMITTED_CANDIDATE_PRESERVED')
        try:
            with patch.object(admission, '_publish_completion_observations', side_effect=observed):
                with self.assertRaisesRegex(AuthorityRejected, 'INJECTED_ACK_FAILED'):
                    fx.test_candidate_gate_change_new_process()
            self.assertEqual([True], calls)
        finally: fx.tearDown()


class OriginalOwnerTests(unittest.TestCase):
    def test_current_dual_owner_matrix_generation_and_drift(self):
        fx = roles.RoleQuestionIntegrationTests(); fx.setUp()
        try:
            role = fx.role(); runtime = role._working.runtime; descriptor = role.descriptor()
            target = descriptor['candidate_ref']; project2 = descriptor['authority_scope']['project_ref']
            from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
            actual = read_active_decisions(workspace_root=runtime.workspace, candidate_id=runtime.candidate_id,
                production_binding=runtime.production_binding, runtime=runtime).to_dict()
            target_project = decisions.project_ref(actual['identity'])
            base = real_base(); origin_project = {**target_project, 'candidate_id': 'FIXTURE_ORIGIN_DISTINCT'}
            origin_candidate = {'candidate_id': origin_project['candidate_id'], 'candidate_version': 1,
                'candidate_hash': base['artifact']['candidate_identity']}
            origin_runtime = object()
            draft = Path(descriptor['domain_roots']['requirement_draft']); draft.mkdir(parents=True, exist_ok=True)
            def put(name, value):
                p = draft/name; p.write_text(json.dumps(value)); return successor.pin(p)
            def event(project, candidate, number, statement):
                with patch.object(views, 'PROJECT', project), patch.object(views, 'CANDIDATE', candidate):
                    value = views.event(number)
                value['decision_payload']['statement'] = json.dumps(statement); views.rehash(value); return value
            meaning = {'decomposition': 'EXPLICIT_SEPARABLE_CLAUSES', 'nodes': {
                'A': {'statement': 'Original A', 'dependencies': ['a']},
                'B': {'statement': 'Original B', 'dependencies': ['b']}}}
            old = event(origin_project, origin_candidate, 1, meaning)
            origin_receipt = put('origin-receipt.json', {'result': {'durable_decision': old}})
            old_ref = {'decision_id': old['decision_id'], 'decision_hash': old['decision_hash'], 'receipt_ref': origin_receipt}
            definition = {'schema_version': successor.VERSION, 'classification': successor.FIXTURE,
                'iteration_id': 'D_FIXTURE_ITERATION', 'generation': 1, 'previous_ref': None,
                'base_release': base, 'origin_project_ref': origin_project, 'base_candidate_ref': origin_candidate,
                'target_project_ref': target_project, 'target_candidate_ref': target,
                'intent_decision_id': 'PENDING', 'target_scopes': ['A', 'B'], 'delta_ref': {}}
            intent_value = {'operation': 'SUCCESSOR_INTENT', 'base_release_ref': base['identity'],
                'origin_project_ref': origin_project, 'target_project_ref': target_project,
                'base_candidate_ref': origin_candidate, 'target_candidate_ref': target,
                'iteration_id': definition['iteration_id'], 'target_scopes': definition['target_scopes']}
            intent = event(target_project, target, 2, intent_value); definition['intent_decision_id'] = intent['decision_id']
            contract = {'schema_version': 'AIPE_SUCCESSOR_OWNERSHIP_V1', 'classification': successor.FIXTURE, 'base_release_identity': base['identity'],
                'release_owner': base['owner'], 'record_schema_ref': base['record_schema_ref'],
                'receipt_schema_ref': base['receipt_schema_ref'], 'origin_project_ref': origin_project,
                'base_candidate_ref': origin_candidate, 'target_project_ref': target_project,
                'target_candidate_ref': target, 'target_scopes': definition['target_scopes'],
                'iteration_id': definition['iteration_id']}
            (fx.protected/'successor-ownership.json').write_text(json.dumps(contract))
            role = fx.role()
            handed = fx.implementation(role)
            self.assertEqual(role.descriptor()['successor_contract_refs'], handed.descriptor()['successor_contract_refs'])
            delta = {'iteration_id': definition['iteration_id'], 'target_candidate_ref': target,
                'changes': {'a': 'UNCHANGED', 'b': 'MODIFIED', 'c': 'ADDED', 'd': 'REMOVED', 'e': 'DEPRECATED'},
                'known_dependency_refs': ['a', 'b', 'c', 'd', 'e']}
            definition['delta_ref'] = put('delta.json', delta)
            dependencies = {'decision_id': old['decision_id'], 'origin_event_hash': old['event_hash'], 'nodes': {
                scope: {'coverage': 'COMPLETE', 'dependencies': node['dependencies'], 'semantic_node_hash': canonical_hash(node)}
                for scope, node in meaning['nodes'].items()}}
            dep_ref = put('dependencies.json', dependencies)
            proposals = [successor.propose(old_ref, scope, definition['delta_ref'], dep_ref) for scope in ['A', 'B']]
            def owner_view(project, candidate, events):
                with patch.object(views, 'PROJECT', project), patch.object(views, 'CANDIDATE', candidate):
                    value = views.derive(views.inspection(events))
                self.assertEqual('COMPLETE', value['status']); return value
            origin_view = owner_view(origin_project, origin_candidate, [old])
            target_view = owner_view(target_project, target, [intent])
            def port(owner): return deepcopy(origin_view if owner is origin_runtime else target_view)
            # Fixed synthetic original inspection test port; original graph
            # validation runs above. This is not a platform/origin authority override.
            def native_bytes():
                return {str(p.relative_to(runtime.workspace)): successor.pin(p)['sha256']
                    for p in runtime.workspace.rglob('*') if p.is_file() and not p.is_symlink()
                    and not fx.outputs in p.parents and 'successor-metadata' not in p.parts}
            canonical_before = native_bytes()
            candidate_before = runtime.repository.read(runtime.candidate_id)
            with patch.object(decisions, '_successor_owner_view', side_effect=port):
                observations = [successor.assess_pair(role, origin_runtime, definition, p) for p in proposals]
                self.assertEqual(['APPLICABLE', 'REOPENED'], [o['Requirement']['disposition'] for o in observations])
                for change in ['ADDED', 'MODIFIED', 'REMOVED', 'DEPRECATED', 'UNCHANGED']:
                    changed = deepcopy(delta); changed['changes']['a'] = change
                    changed['changes']['A'] = 'UNCHANGED'; changed['known_dependency_refs'].append('A')
                    delta_pin = put('delta-'+change+'.json', changed)
                    alternate = {**definition, 'delta_ref': delta_pin}
                    observed = successor.assess_pair(role, origin_runtime, alternate,
                        successor.propose(old_ref, 'A', delta_pin, dep_ref))['Requirement']['disposition']
                    self.assertEqual('APPLICABLE' if change == 'UNCHANGED' else 'REOPENED', observed)
                # Current original owner assessments also reject a superseded
                # source, current-intent substitution and unsafe partial inference.
                origin_view['active_decisions'][0]['status'] = 'SUPERSEDED'
                with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, definition, proposals[0])
                origin_view['active_decisions'][0]['status'] = 'ACTIVE'
                target_view['active_decisions'][0]['status'] = 'SUPERSEDED'
                with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, definition, proposals[0])
                target_view = owner_view(target_project, target, [intent])
                conflicting = event(target_project, target, 4, {**intent_value,
                    'origin_project_ref': {**origin_project, 'candidate_id': 'OTHER_ORIGIN'}})
                target_view = owner_view(target_project, target, [intent, conflicting])
                with self.assertRaisesRegex(ValueError, 'AMBIGUOUS_SUCCESSOR_LINEAGE'):
                    successor.assess_pair(role, origin_runtime, definition, proposals[0])
                target_view = owner_view(target_project, target, [intent])
                bad = deepcopy(definition); bad['base_candidate_ref'] = deepcopy(target)
                bad['origin_project_ref'] = deepcopy(target_project)
                with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, bad, proposals[0])
                unknown = successor.propose(old_ref, 'A', definition['delta_ref'],
                    put('unknown-dependencies.json', {**dependencies, 'nodes': {}}))
                self.assertEqual('UNKNOWN', successor.assess_pair(role, origin_runtime, definition, unknown)['Requirement']['disposition'])
                reversal = {'operation': 'TARGET_SUPERSEDE', 'origin_decision_ref': old_ref,
                    'iteration_id': definition['iteration_id'], 'target_scope': 'B', 'target_candidate_ref': target}
                replacement = event(target_project, target, 3, reversal)
                replacement_ref = {'decision_id': replacement['decision_id'], 'decision_hash': replacement['decision_hash'],
                    'receipt_ref': put('replacement.json', {'result': {'durable_decision': replacement}})}
                target_view = owner_view(target_project, target, [intent, replacement])
                replacing = successor.propose(old_ref, 'B', definition['delta_ref'], dep_ref, superseded_by=replacement_ref)
                self.assertEqual('SUPERSEDED', successor.assess_pair(role, origin_runtime, definition, replacing)['Requirement']['disposition'])
                unsafe_meaning = {'nodes': deepcopy(meaning['nodes'])}
                unsafe_old = event(origin_project, origin_candidate, 5, unsafe_meaning)
                unsafe_ref = {'decision_id': unsafe_old['decision_id'], 'decision_hash': unsafe_old['decision_hash'],
                    'receipt_ref': put('unsafe-origin.json', {'result': {'durable_decision': unsafe_old}})}
                unsafe_dependencies = {**dependencies, 'decision_id': unsafe_old['decision_id'],
                    'origin_event_hash': unsafe_old['event_hash']}
                unsafe_dep = put('unsafe-dependencies.json', unsafe_dependencies)
                origin_view = owner_view(origin_project, origin_candidate, [unsafe_old])
                unsafe_proposal = successor.propose(unsafe_ref, 'B', definition['delta_ref'], unsafe_dep)
                self.assertEqual('UNKNOWN', successor.assess_pair(role, origin_runtime, definition,
                    unsafe_proposal)['Requirement']['disposition'])
                unsafe_reversal = event(target_project, target, 6, {**reversal, 'origin_decision_ref': unsafe_ref})
                unsafe_replacement = {'decision_id': unsafe_reversal['decision_id'],
                    'decision_hash': unsafe_reversal['decision_hash'], 'receipt_ref': put('unsafe-reversal.json',
                        {'result': {'durable_decision': unsafe_reversal}})}
                target_view = owner_view(target_project, target, [intent, unsafe_reversal])
                with self.assertRaisesRegex(ValueError, 'UNSAFE_PARTIAL_SUPERSESSION'):
                    successor.assess_pair(role, origin_runtime, definition, successor.propose(unsafe_ref, 'B',
                        definition['delta_ref'], unsafe_dep, superseded_by=unsafe_replacement))
                origin_view = owner_view(origin_project, origin_candidate, [old])
                target_view = owner_view(target_project, target, [intent, replacement])
                next(row for row in target_view['active_decisions'] if row['decision_id'] == replacement['decision_id'])['status'] = 'SUPERSEDED'
                with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, definition, replacing)
                target_view = owner_view(target_project, target, [intent])
                bad_class = {**definition, 'classification': 'PRODUCT_SUCCESSOR'}
                with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, bad_class, proposals[0])
                empty = deepcopy(dependencies); empty['nodes']['A']['dependencies'] = []
                bad_dependencies = successor.propose(old_ref, 'A', definition['delta_ref'], put('empty.json', empty))
                with self.assertRaises((ValueError, AuthorityRejected)):
                    successor.assess_pair(role, origin_runtime, definition, bad_dependencies)
                from dataclasses import replace
                forged_descriptor = role.descriptor(); forged_descriptor['successor_contract_refs'] = []
                # No owner contract cannot be repaired by caller-supplied accepted flags.
                with patch.object(type(role), 'descriptor', return_value=forged_descriptor):
                    with self.assertRaises((ValueError, AuthorityRejected)):
                        successor.assess_pair(role, origin_runtime, definition, proposals[0])
                original_contract = (fx.protected/'successor-ownership.json').read_bytes()
                (fx.protected/'successor-ownership.json').write_bytes(original_contract+b' ')
                with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, definition, proposals[0])
                (fx.protected/'successor-ownership.json').write_bytes(original_contract)
                # The complete original writer/owner path races the same generation.
                before = origin_receipt.copy()
                ctx = multiprocessing.get_context('fork'); ready = ctx.Queue(); output = ctx.Queue(); start = ctx.Event()
                workers = [ctx.Process(target=owner_publish, args=(role, origin_runtime, definition, proposals,
                    ready, start, output)) for _ in range(2)]
                for worker in workers: worker.start()
                for _ in workers: ready.get(timeout=40)
                start.set(); results = [output.get(timeout=180) for _ in workers]
                for worker in workers: worker.join(40); self.assertEqual(0, worker.exitcode)
                accepted = [result[1] for result in results if result[0] == 'OK']
                self.assertEqual(1, len(accepted), results); ref = accepted[0]
                self.assertEqual('CURRENT', role.consume_successor(origin_runtime, ref)['status'])
                artifact_path = Path(ref['path']); immutable_bytes = artifact_path.read_bytes()
                for fault in ['accepted_flag', 'assessment', 'owner_ref', 'index', 'coverage']:
                    changed_artifact = json.loads(immutable_bytes)
                    if fault == 'accepted_flag': changed_artifact['accepted'] = True
                    elif fault == 'assessment': changed_artifact['assessments'][1]['Requirement']['disposition'] = 'APPLICABLE'
                    elif fault == 'owner_ref': changed_artifact['owner_assessment_refs'][0] = origin_receipt
                    elif fault == 'index': changed_artifact['inherited_refs'].append(old_ref)
                    else: changed_artifact['proposals'].pop()
                    artifact_path.write_text(json.dumps(changed_artifact))
                    self.assertEqual('STALE', role.consume_successor(origin_runtime,
                        successor.pin(artifact_path))['status'], fault)
                    artifact_path.write_bytes(immutable_bytes)
                self.assertEqual(ref, successor.pin(artifact_path))
                self.assertEqual('CURRENT', role.consume_successor(origin_runtime, ref)['status'])
                self.assertEqual(before, successor.pin(before['path']))
                with self.assertRaises(AuthorityRejected): role.publish_successor(origin_runtime, definition, proposals)
                for key in ['target_candidate_ref', 'origin_project_ref']:
                    bad = deepcopy(definition)
                    if key == 'target_candidate_ref': bad[key]['candidate_hash'] = '0'*64
                    else: bad[key]['workspace_identity'] = '0'*64
                    with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, bad, proposals[0])
                bad = {**proposals[0], 'accepted': True}
                with self.assertRaises((ValueError, AuthorityRejected)): successor.assess_pair(role, origin_runtime, definition, bad)
                target_view['active_decisions'] = []
                self.assertEqual('STALE', role.consume_successor(origin_runtime, ref)['status'])
                target_view = owner_view(target_project, target, [intent])
                dep_path = Path(dep_ref['path']); original = dep_path.read_bytes(); dep_path.write_bytes(original+b' ')
                self.assertEqual('STALE', role.consume_successor(origin_runtime, ref)['status']); dep_path.write_bytes(original)
                next_definition = {**definition, 'generation': 2, 'previous_ref': ref}
                # Drift after assessment but before the original writer's final fence.
                original_write = role.write_text
                def drift_write(instance, *args, **kwargs):
                    dep_path.write_bytes(original+b' ')
                    return original_write(*args, **kwargs)
                with patch.object(type(role), 'write_text', new=drift_write):
                    with self.assertRaises((ValueError, AuthorityRejected)): role.publish_successor(origin_runtime, next_definition, proposals)
                self.assertFalse(successor._generation_path(role, next_definition).exists())
                dep_path.write_bytes(original)
                self.assertEqual('CURRENT', role.consume_successor(origin_runtime, ref)['status'])
                for point, code in [('AFTER_ASSESSMENTS', 73), ('AFTER_FINAL_FENCE_LINK', 74)]:
                    worker = ctx.Process(target=crash_owner_publication,
                        args=(role, origin_runtime, next_definition, proposals, point))
                    worker.start(); worker.join(180); self.assertEqual(code, worker.exitcode)
                    generation_path = successor._generation_path(role, next_definition)
                    if point == 'AFTER_ASSESSMENTS':
                        self.assertFalse(generation_path.exists())
                        self.assertEqual('CURRENT', role.consume_successor(origin_runtime, ref)['status'])
                    else:
                        next_ref = successor.pin(generation_path)
                        self.assertEqual('CURRENT', role.consume_successor(origin_runtime, next_ref)['status'])
                        with self.assertRaises(AuthorityRejected):
                            role.publish_successor(origin_runtime, next_definition, proposals)
                self.assertEqual('STALE', role.consume_successor(origin_runtime, ref)['status'])
                current = role.consume_successor(origin_runtime, next_ref)
                self.assertEqual('CURRENT', current['status']); self.assertFalse(current['gate_authority'])
                self.assertFalse(current['execution_authority']); self.assertFalse(current['evidence_reused'])
                self.assertFalse(current['real_lifecycle_qualified'])
                from aipe_vnext_m2.production.decision_question import DecisionNeed
                def route(scope, current_dependency=True, **flags):
                    need = DecisionNeed(issue='Target scoped impact', requested_action='Use requirement', scope=scope,
                        question=roles.question(), **flags)
                    return successor.route(role, origin_runtime, next_ref, old['decision_id'], scope,
                        dependency_current=current_dependency, need=need)
                self.assertEqual('INHERIT_TARGET_SCOPED_DECISION', route('A')['action'])
                self.assertEqual('MUST_ASK_HUMAN', route('B')['action'])
                self.assertEqual('DEFERRED_NO_CURRENT_DEPENDENCY', route('B', False)['action'])
                self.assertEqual('MUST_ASK_HUMAN', route('A', mandatory_gate=True)['action'])
                with self.assertRaises((ValueError, AuthorityRejected)):
                    role.publish_successor(origin_runtime, {**next_definition, 'generation': 3,
                        'previous_ref': next_ref}, proposals[:1])
                print(json.dumps({'classification': successor.FIXTURE,
                    'isolation_root': str(runtime.workspace), 'iteration_id': definition['iteration_id'],
                    'origin_candidate': origin_candidate, 'target_candidate': target,
                    'contract_ref': successor.pin(fx.protected/'successor-ownership.json'),
                    'generations': [ref, next_ref], 'expected_observed': ['APPLICABLE', 'REOPENED', 'SUPERSEDED',
                        'UNKNOWN', 'AMBIGUOUS_LINEAGE_REJECTED', 'FINAL_FENCE_DRIFT_REJECTED', 'NO_OVERWRITE'],
                    'fixture_proof_is_runtime_authority': False, 'real_lifecycle_qualified': False}))
                after = read_active_decisions(workspace_root=runtime.workspace, candidate_id=runtime.candidate_id,
                    production_binding=runtime.production_binding, runtime=runtime).to_dict()
                self.assertEqual(actual['active_decisions'], after['active_decisions'])
                self.assertEqual(candidate_before, runtime.repository.read(runtime.candidate_id))
                self.assertEqual(canonical_before, native_bytes())
                unknown_root = runtime.workspace/'successor-metadata'; unknown_root.mkdir()
                (unknown_root/'unknown.json').write_text('{"unknown_version":99}')
                legacy = read_active_decisions(workspace_root=runtime.workspace, candidate_id=runtime.candidate_id,
                    production_binding=runtime.production_binding, runtime=runtime).to_dict()
                self.assertEqual('COMPLETE', legacy['status'])
                self.assertEqual(actual['active_decisions'], legacy['active_decisions'])
                self.assertEqual(canonical_before, native_bytes())
                self.assertEqual('STALE', role.consume_successor(origin_runtime,
                    {'path': str(draft/'missing-generation.json'), 'sha256': '0'*64})['status'])
                self.assertEqual(actual['identity']['candidate'], after['identity']['candidate'])
                self.assertEqual('CURRENT', role._working.successor_context(role, origin_runtime, next_ref)['status'])
                choice = role.classify(roles.need(mandatory_gate=True))
                self.assertEqual('MUST_ASK_HUMAN', choice['action']); self.assertFalse(choice['gate_accept'])
        finally: fx.tearDown()


class OriginalHumanPortTests(unittest.TestCase):
    def test_actual_port_superseded_source_is_not_current_successor_basis(self):
        from tests.m2.test_durable_decision_contract import DurableDecisionIntegrationTests
        from aipe_vnext_m2.inspection.active_decisions import read_active_decisions
        fx = DurableDecisionIntegrationTests(); fx.setUp()
        try:
            session, adapter = fx.at_gate('HG-Q1')
            payload = fx.payload(session, adapter)
            payload['decision_payload']['statement'] = json.dumps({'nodes': {
                'A': {'statement': 'Original scope', 'dependencies': ['a']}}})
            old = fx.submit(session, adapter, payload)
            fx.request(session, adapter)
            new_payload = fx.related(payload, old, 'SUPERSEDE')
            new_payload['decision_payload']['statement'] = 'Explicit replacement through original synthetic Human Port'
            fx.submit(session, adapter, new_payload)
            runtime = adapter.runtime
            actual = read_active_decisions(workspace_root=runtime.workspace, candidate_id=runtime.candidate_id,
                production_binding=runtime.production_binding, runtime=runtime).to_dict()
            old_row = next(row for row in actual['historical_decisions'] if row['decision_id'] == old['decision_id'])
            self.assertEqual('SUPERSEDED', old_row['status'])
            project = decisions.project_ref(actual['identity']); target_project = {**project, 'candidate_id': 'FIXTURE_NEW_TARGET'}
            target = {'candidate_id': target_project['candidate_id'], 'candidate_version': 1, 'candidate_hash': '3'*64}
            base = real_base(); old_ref = {'decision_id': old['decision_id'], 'decision_hash': old['decision_hash'],
                'receipt_ref': successor.pin(runtime.workspace/old['source_human_authority']['receipt_ref'])}
            definition = {'schema_version': successor.VERSION, 'classification': successor.FIXTURE,
                'iteration_id': 'PORT_NEGATIVE', 'generation': 1, 'previous_ref': None, 'base_release': base,
                'origin_project_ref': project, 'base_candidate_ref': actual['identity']['candidate'],
                'target_project_ref': target_project, 'target_candidate_ref': target,
                'intent_decision_id': 'NOT_CONSUMED_OLD_SOURCE_FAILS_FIRST', 'target_scopes': ['A'],
                'delta_ref': old_ref['receipt_ref']}
            original_reader = decisions._successor_owner_view
            target_runtime = object()
            def port(owner):
                if owner is runtime: return original_reader(owner)
                return {'status': 'COMPLETE', 'identity': {**target_project, 'candidate': target}, 'active_decisions': []}
            with patch.object(decisions, '_successor_owner_view', side_effect=port):
                with self.assertRaisesRegex(ValueError, 'ORIGIN_DECISION_NOT_CURRENT'):
                    decisions.assess_successor(runtime, target_runtime, definition,
                        successor.propose(old_ref, 'A', old_ref['receipt_ref'], old_ref['receipt_ref']))
        finally: fx.tearDown()
