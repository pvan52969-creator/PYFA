"""Projection, shared consumer and real persisted synthetic assembly checks."""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import FrozenInstanceError
import builtins
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from aipe_vnext_m2.inspection.active_decisions import derive_active_decisions, read_active_decisions
from aipe_vnext_m2.inspection.runtime import RuntimeAuthorityInspection
from aipe_vnext_m2.production.decision_context import project_decision_context, current_decision_context
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.gates.formal import FormalProductGateRuntime
from tests.m2.test_active_decisions import event, inspection, PROJECT, CANDIDATE, rehash
from tests.m2 import test_durable_decision_contract as fixtures
from tests.m2.test_runtime_authority_inspection import tree


def view(events):
    return derive_active_decisions(RuntimeAuthorityInspection(json.dumps(inspection(events))))


class DecisionContextTests(unittest.TestCase):
    def test_single_multiple_determinism_and_immutability(self):
        for events in ([event(1)], [event(1), event(2)]):
            source = view(events)
            with patch('builtins.open', side_effect=AssertionError('PROJECTION_IO')), \
                 patch('io.open', side_effect=AssertionError('PROJECTION_IO')):
                context = project_decision_context(source)
                self.assertEqual(context, project_decision_context(source))
            rows = context.to_dict()['applicable_active_decisions']
            self.assertEqual(len(events), len(rows))
            self.assertEqual(events[0]['decision_payload'], rows[0]['decision_payload'])
            self.assertIn('source_authority_ref', rows[0])
            rows.clear()
            self.assertEqual(len(events), len(context.to_dict()['applicable_active_decisions']))
            with self.assertRaises(FrozenInstanceError): context.payload_json = '{}'
            with self.assertRaises(TypeError): project_decision_context(source.to_dict())

    def test_reaffirm_and_superseded_history(self):
        a = event(1); reaffirm = event(2, a, 'REAFFIRM')
        result = project_decision_context(view([a, reaffirm])).to_dict()
        self.assertEqual(1, len(result['applicable_active_decisions']))
        self.assertEqual(reaffirm['event_hash'], result['applicable_active_decisions'][0]['lineage']['reaffirmations'][0]['event_hash'])
        b = event(3, a, 'SUPERSEDE')
        result = project_decision_context(view([a, reaffirm, b])).to_dict()
        self.assertEqual([b['decision_id']], [r['decision_id'] for r in result['applicable_active_decisions']])
        self.assertEqual([a['decision_id']], result['applicable_active_decisions'][0]['lineage']['ancestor_decision_ids'])
        self.assertEqual(3, len(result['decision_lineage_refs']))
        self.assertNotIn('decision_payload', result['decision_lineage_refs'][0])

    def test_unresolved_and_cross_scope_preserved(self):
        a = event(1); b = event(2, a, 'SUPERSEDE')
        cross = deepcopy(b)
        cross['scope'] = {'scope_type': 'ARTIFACT', 'artifact_type': 'PRODUCT_CANDIDATE',
                          'project_ref': PROJECT, 'candidate_ref': CANDIDATE}
        rehash(cross)
        for events in ([b], [a, cross]):
            source = view(events)
            result = project_decision_context(source).to_dict()
            self.assertFalse(result['applicable_active_decisions'])
            self.assertEqual(source.to_dict()['unresolved_decisions'], result['unresolved_decisions'])
            self.assertEqual(source.to_dict()['diagnostics'], result['diagnostics'])
            self.assertTrue(result['diagnostics'])

    def test_applicability_unresolved_and_shared_consumers(self):
        gate = event(2, scope={'scope_type': 'GATE', 'project_ref': PROJECT,
            'candidate_ref': CANDIDATE, 'gate_id': 'HG-Q1', 'source_gate_revision': 2})
        context = project_decision_context(view([event(1), gate]))
        working = {'decision_context': context.to_dict()}
        with patch('builtins.open', side_effect=AssertionError('CONSUMER_IO')), \
             patch('io.open', side_effect=AssertionError('CONSUMER_IO')), \
             patch('aipe_vnext_m2.inspection.active_decisions.read_active_decisions', side_effect=AssertionError('CONSUMER_READER')):
            for role in ('Requirement', 'Implementation', 'Validation'):
                with self.subTest(role=role):
                    consumer = current_decision_context(working)
                    self.assertEqual(context, consumer)
                    result = consumer.to_dict()
                    self.assertEqual(1, len(result['applicable_active_decisions']))
                    self.assertEqual(1, len(result['unresolved_decisions']))
                    self.assertEqual('ACTIVE_BUT_APPLICABILITY_UNRESOLVED', result['unresolved_decisions'][0]['applicability']['status'])
                    self.assertTrue(result['diagnostics'])
                    self.assertTrue(result['source_view_identity']['view_hash'])

    def test_not_applicable_excluded(self):
        artifact = event(1, scope={'scope_type': 'ARTIFACT', 'artifact_type': 'PRODUCT_CANDIDATE',
            'project_ref': PROJECT, 'candidate_ref': CANDIDATE})
        inspected = inspection([artifact])
        inspected['identity']['candidate'] = {**CANDIDATE, 'candidate_version': 2}
        result = project_decision_context(derive_active_decisions(
            RuntimeAuthorityInspection(json.dumps(inspected)))).to_dict()
        self.assertFalse(result['applicable_active_decisions'])
        self.assertFalse(result['unresolved_decisions'])
        self.assertEqual(1, len(result['decision_lineage_refs']))

    def test_source_identity_and_stale_detection(self):
        first = view([event(1)]); second = view([event(1), event(2)])
        context = project_decision_context(first)
        original = context.payload_json
        self.assertEqual('MATCHES_SUPPLIED_VIEW', context.freshness_against(first))
        self.assertEqual('STALE', context.freshness_against(second))
        self.assertEqual(original, context.payload_json)
        self.assertNotEqual(context.to_dict()['source_view_identity'], project_decision_context(second).to_dict()['source_view_identity'])


class DecisionContextIntegrationTests(unittest.TestCase):
    for _name in ('setUp', 'tearDown', 'start', 'request', 'decide', 'at_gate', 'prototype',
                  'prototype_stage', 'inspect', 'payload', 'submit', 'related'):
        locals()[_name] = getattr(fixtures.DurableDecisionIntegrationTests, _name)

    def assemble(self, runtime, *, section_only=False):
        before = tree(self.fx.fx.root)
        def read_only(original):
            def checked(file, mode='r', *args, **kwargs):
                if any(flag in mode for flag in ('w', 'a', 'x', '+')):
                    raise AssertionError('ASSEMBLY_WRITE')
                return original(file, mode, *args, **kwargs)
            return checked
        with ExitStack() as stack:
            stack.enter_context(patch('builtins.open', read_only(builtins.open)))
            stack.enter_context(patch('io.open', read_only(io.open)))
            stack.enter_context(patch.object(FormalProductGateRuntime, '__init__', side_effect=AssertionError('HOST_RECONSTRUCTION')))
            for action in ('mkdir', 'remove', 'unlink', 'rename', 'replace', 'rmdir'):
                stack.enter_context(patch.object(os, action, side_effect=AssertionError('ASSEMBLY_MUTATION')))
            working = ({'decision_context': WorkingContext(runtime).decision_context().to_dict()}
                       if section_only else WorkingContext(runtime).execution_snapshot())
        self.assertEqual(before, tree(self.fx.fx.root))
        return working

    def test_persisted_freshness_legacy_and_host_wiring(self):
        s, a = self.at_gate('HG-Q1')
        self.decide(s, a)
        legacy = current_decision_context(self.assemble(a.runtime))
        self.assertFalse(legacy.to_dict()['applicable_active_decisions'])
        self.request(s, a)
        d1 = self.submit(s, a, self.payload(s, a))
        working = self.assemble(a.runtime)
        context = current_decision_context(working)
        self.assertEqual(d1['decision_id'], context.to_dict()['applicable_active_decisions'][0]['decision_id'])
        fresh = read_active_decisions(workspace_root=s._workspace, candidate_id=s._candidate_id,
                                     production_binding=s._runtime_binding, runtime=a.runtime)
        self.assertEqual('STALE', legacy.freshness_against(fresh))
        self.assertEqual('MATCHES_SUPPLIED_VIEW', context.freshness_against(fresh))
        # Real assembly path feeds the existing Host edge; the stand-in only
        # captures its request, without executing a Product mutation.
        def capture(host, *, goal, candidate, stage, q2_effect=None):
            self.assertIsNotNone(q2_effect)
            self.assertEqual(context, current_decision_context(goal['working_context']))
            return {}, {}, {'goal': goal}
        with patch.object(s._host_edge, 'invoke', side_effect=capture):
            s._invoke_host(lambda request: {}, stage='PRODUCT_COMPLETION')
        self.request(s, a)
        self.decide(s, a)
        # Historical legacy reconfirmation still creates no additional decision.
        rebuilt = current_decision_context(self.assemble(a.runtime))
        self.assertEqual([d1['decision_id']], [r['decision_id'] for r in rebuilt.to_dict()['applicable_active_decisions']], rebuilt.to_dict())

    def test_q2_restart_rebuild_no_capability_and_unresolved(self):
        s, a = self.at_gate('HG-Q1')
        project_decision = self.submit(s, a, self.payload(s, a))
        self.request(s, a)
        decision = self.submit(s, a, self.payload(s, a, 'GATE'))
        r = a.runtime
        fresh = FormalProductGateRuntime(r.workspace, r.repository, r.repository_binding,
                                         r.production_binding, r.candidate_id)
        self.log.path.unlink()
        working = self.assemble(fresh, section_only=True)
        context = current_decision_context(working).to_dict()
        self.assertEqual(project_decision['decision_id'], context['applicable_active_decisions'][0]['decision_id'])
        self.assertEqual(decision['decision_id'], context['unresolved_decisions'][0]['decision_id'])
        self.assertTrue(context['diagnostics'])
        for role in ('Requirement', 'Implementation', 'Validation'):
            self.assertEqual(context, current_decision_context(working).to_dict(), role)
        result = self.inspect(s, runtime=fresh)
        self.assertEqual('ABSENT', result['runtime_capabilities']['completion_authorization'])
        self.assertEqual('RUNTIME_RECONSTRUCTION_REQUIRED', result['execution_continuability'])
        self.assertIsNone(fresh._completion_authorization)
        self.assertIsNone(fresh._codex_decision_adapter)
        # Full Working control reconstruction remains outside this batch.

    def test_v1_to_v2_and_actual_validation_request(self):
        s, a = self.at_gate('HG-Q1')
        first = self.submit(s, a, self.payload(s, a))
        old = current_decision_context(self.assemble(a.runtime))
        original = old.payload_json
        host = self.fx.host(human_projection={'product_goal': '学生信息管理', 'major_areas': ['学生资料']})
        assess = host.assess_support
        captured = []
        def capture(request):
            if request.get('review_kind') == 'STAGE_COMPLETENESS':
                context = current_decision_context(request['working_context']).to_dict()
                self.assertEqual(first['decision_id'], context['applicable_active_decisions'][0]['decision_id'])
                captured.append(context)
            return assess(request)
        with patch.object(host, 'assess_support', side_effect=capture):
            self.request(s, a, host=host)
        self.assertTrue(captured)
        payload = self.payload(s, a)
        payload['decision_payload']['statement'] = '所有资料修改必须保留审计记录。'
        second = self.submit(s, a, payload)
        fresh_view = read_active_decisions(workspace_root=s._workspace, candidate_id=s._candidate_id,
                                           production_binding=s._runtime_binding, runtime=a.runtime)
        self.assertEqual('STALE', old.freshness_against(fresh_view))
        self.assertEqual(original, old.payload_json)
        rebuilt = current_decision_context(self.assemble(a.runtime))
        self.assertEqual({first['decision_id'], second['decision_id']},
                         {r['decision_id'] for r in rebuilt.to_dict()['applicable_active_decisions']})
        self.assertNotEqual(old.to_dict()['source_view_identity']['input_manifest_hash'],
                            rebuilt.to_dict()['source_view_identity']['input_manifest_hash'])
