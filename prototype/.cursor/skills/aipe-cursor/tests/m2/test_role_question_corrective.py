"""IR-01/02/03 closure at real owners; Human inputs remain synthetic fixtures."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from aipe_vnext_m2.production.role_authority import AuthorityRejected
from aipe_vnext_m2.production.decision_question import classify
from aipe_vnext_m2.knowledge.learnings import LearningRejected
from aipe_vnext_m2.gates.contracts import canonical_hash
from tests.m2 import test_role_question as fixture
from tests.m2 import test_project_learnings as learning_fixture


class Clock(datetime):
    instant = datetime(2030, 1, 1, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.instant if tz else cls.instant.replace(tzinfo=None)


class CorrectiveTests(unittest.TestCase):
    for _method in ('setUp', 'tearDown', 'role', 'envelope', 'implementation', 'validation'):
        locals()[_method] = getattr(fixture.RoleQuestionIntegrationTests, _method)

    def expiring(self, expiry):
        r = self.role()
        e = r.emit('REQUIREMENT_PROVENANCE', 'Bounded implementation')
        envelope = self.envelope(r)
        envelope['expires_at'] = expiry.isoformat()
        return r, e, envelope

    def test_ir01_real_clock_created_valid_write_expired(self):
        r, evidence, envelope = self.expiring(datetime.now(timezone.utc))
        # Begin the real validity window after fixture/evidence preparation.
        envelope['expires_at'] = (datetime.now(timezone.utc) + timedelta(seconds=45)).isoformat()
        i = r.handoff('IMPLEMENTATION', evidence_refs=[evidence], envelope=envelope)
        expiry = datetime.fromisoformat(envelope['expires_at'])
        time.sleep(max(0, (expiry - datetime.now(timezone.utc)).total_seconds()) + .01)
        with self.assertRaisesRegex(AuthorityRejected, 'ENVELOPE_EXPIRED'):
            i.write_text('production', 'expired.txt', 'bad', decision_need=fixture.local_need())
        self.assertFalse((self.outputs/'code/expired.txt').exists())

    def test_ir01_before_exact_and_after_expiry_refresh_and_replay(self):
        expiry = datetime(2030, 1, 2, tzinfo=timezone.utc)
        r, evidence, envelope = self.expiring(expiry)
        with patch('aipe_vnext_m1.authorization.guards.datetime', Clock):
            Clock.instant = expiry - timedelta(days=1)
            i = r.handoff('IMPLEMENTATION', evidence_refs=[evidence], envelope=envelope)
            envelope['expires_at'] = '2099-01-01T00:00:00+00:00'
            self.assertEqual(expiry.isoformat(), i.descriptor()['execution_envelope']['expires_at'])
            for delta in (-1, 0, 1):
                Clock.instant = expiry + timedelta(microseconds=delta)
                current = i.refreshed()
                if delta < 0:
                    path = current.write_text('production', 'edge.txt', 'valid', decision_need=fixture.local_need())
                    self.assertEqual('valid', path.read_text())
                else:
                    for cap in (i, current):
                        with self.assertRaisesRegex(AuthorityRejected, 'ENVELOPE_EXPIRED'):
                            cap.write_text('production', 'edge.txt', 'expired replay', decision_need=fixture.local_need())
                    self.assertEqual('valid', (self.outputs/'code/edge.txt').read_text())
            original = deepcopy(i.descriptor()['execution_envelope'])
            fresh_evidence = r.emit('REQUIREMENT_PROVENANCE', 'Replay attempt after expiration')
            with self.assertRaisesRegex(AuthorityRejected, 'ENVELOPE_EXPIRED'):
                r.handoff('IMPLEMENTATION', evidence_refs=[fresh_evidence], envelope=original)

    def test_ir01_expiry_during_write_checked_before_atomic_replace(self):
        from aipe_vnext_m2.kernel import protected_paths
        expiry = datetime(2030, 1, 2, tzinfo=timezone.utc)
        r, e, envelope = self.expiring(expiry)
        with patch('aipe_vnext_m1.authorization.guards.datetime', Clock):
            Clock.instant = expiry - timedelta(days=1)
            i = r.handoff('IMPLEMENTATION', evidence_refs=[e], envelope=envelope)
            path = i.write_text('production', 'existing.txt', 'original', decision_need=fixture.local_need())
            original_sync = protected_paths.os.fsync
            def expire_after_sync(fd):
                original_sync(fd)
                Clock.instant = expiry
            with patch.object(protected_paths.os, 'fsync', side_effect=expire_after_sync):
                with self.assertRaisesRegex(AuthorityRejected, 'ENVELOPE_EXPIRED'):
                    i.write_text('production', 'existing.txt', 'replacement', decision_need=fixture.local_need())
            self.assertEqual('original', path.read_text())
            self.assertEqual([], list(path.parent.glob('.m2-r0-*')))

    def test_ir01_corrective_handoff_expiry_preserves_finding(self):
        v = self.validation()
        finding = v.emit('VALIDATION_RESULT', 'Original finding', finding=True)
        envelope = self.envelope(v); expiry = datetime(2030, 1, 2, tzinfo=timezone.utc)
        envelope['expires_at'] = expiry.isoformat()
        with patch('aipe_vnext_m1.authorization.guards.datetime', Clock):
            Clock.instant = expiry - timedelta(days=1)
            c = v.handoff('CORRECTIVE', evidence_refs=[finding], findings=[finding['evidence_id']], envelope=envelope)
            c.write_text('production', 'app.txt', 'valid corrective', decision_need=fixture.local_need())
            Clock.instant = expiry
            with self.assertRaisesRegex(AuthorityRejected, 'ENVELOPE_EXPIRED'):
                c.write_text('production', 'app.txt', 'late corrective', decision_need=fixture.local_need())
            self.assertEqual('valid corrective', (self.outputs/'code/app.txt').read_text())
            self.assertTrue(Path(finding['ref']).exists())
            self.assertEqual([finding['evidence_id']], c.descriptor()['corrective_of'])

    def test_ir01_invalid_temporal_values_fail_closed(self):
        r = self.role();e = r.emit('REQUIREMENT_PROVENANCE', 'Draft')
        for bad in ('not-a-date', '2030-01-01T00:00:00', 123):
            envelope = self.envelope(r);envelope['expires_at'] = bad
            with self.assertRaises(AuthorityRejected):
                r.handoff('IMPLEMENTATION', evidence_refs=[e], envelope=envelope)

    def artifact_convention(self):
        store, _, _ = self.fx.knowledge(self.s, 'FACT')
        target = {'artifact_type': 'TEST_SOURCE', 'artifact_ref': store.reference('evidence/source.json')}
        value = learning_fixture.subject(store, 'CONVENTION', 'Use canonical JSON for this artifact')
        value['scope'] = {'scope_type': 'ARTIFACT', 'project_ref': store.project, **target}
        value['claim'] = {'key': 'serialization:/source', 'value': 'canonical-json'}
        ident = store.record_learning(value, promotion=learning_fixture.promotion(store, value))
        return store, target, ident, value

    def artifact_role(self, targets):
        return self.working.requirement_authority(production_root=self.outputs/'code',
            draft_root=self.outputs/'draft', evidence_root=self.outputs/'evidence',
            protected_roots=[self.protected], applicable_artifacts=targets)

    def test_ir02_exact_artifact_repeated_question_and_manifest(self):
        store, target, ident, _ = self.artifact_convention()
        r = self.artifact_role([target]);n = fixture.need(convention_key='serialization:/source')
        for role in (r, r.refreshed()):
            for _ in range(2):
                result = role.classify(n)
                self.assertEqual('KNOWN_PROJECT_CONVENTION', result['decision_class'])
                self.assertEqual([ident], result['convention_refs'])
                self.assertIsNone(result['question'])
                self.assertIn('QUESTION_SUPPRESSED_BY_EXISTING_AUTHORITY', str(result['diagnostics']))
            view = role._fresh();c = view['convention_context'];m = c['assembly_source_manifest']
            self.assertEqual(canonical_hash(m), c['assembly_generation_digest'])
            self.assertEqual(canonical_hash(view['decision_context']), m['decision_context_hash'])
            self.assertEqual(view['learning_context']['source_view_hash'], m['learning_view_hash'])
            self.assertEqual([target], c['execution_context']['applicable_artifacts'])
            self.assertEqual('ARTIFACT', c['conventions'][0]['scope']['scope_type'])

    def test_ir02_mismatch_type_ref_and_missing_context(self):
        store, target, ident, _ = self.artifact_convention()
        learning_fixture.put(store.workspace, 'evidence/other.json', {'schema_version': 'TEST_SOURCE_V1'})
        other = {'artifact_type': target['artifact_type'], 'artifact_ref': store.reference('evidence/other.json')}
        for targets in ([], [{**target, 'artifact_type': 'OTHER_TYPE'}], [other]):
            result = self.artifact_role(targets).classify(fixture.need(convention_key='serialization:/source'))
            self.assertEqual('ASK_HUMAN', result['action'])
            self.assertNotIn(ident, result['convention_refs'])

    def test_ir02_stale_hash_and_untyped_context_rejected(self):
        store, target, _, _ = self.artifact_convention()
        for bad in ({'artifact_ref': target['artifact_ref']}, {**target, 'artifact_ref': {**target['artifact_ref'], 'sha256': '0'*64}}):
            with self.assertRaises(LearningRejected):self.artifact_role([bad])
        r = self.artifact_role([target])
        (store.workspace/'evidence/source.json').write_text('{}')
        with self.assertRaises(LearningRejected):r.classify(fixture.need(convention_key='serialization:/source'))

    def test_ir02_handoff_and_corrective_keep_exact_context(self):
        _, target, ident, _ = self.artifact_convention()
        r = self.artifact_role([target]);i = self.implementation(r)
        n = fixture.need(convention_key='serialization:/source')
        i.write_text('production', 'app.txt', 'canonical', decision_need=n)
        e = i.emit('IMPLEMENTATION_EVIDENCE', 'Artifact convention applied')
        v = i.handoff('VALIDATION', evidence_refs=[e])
        f = v.emit('VALIDATION_RESULT', 'Scoped finding', finding=True)
        c = v.handoff('CORRECTIVE', evidence_refs=[f], findings=[f['evidence_id']], envelope=self.envelope(v))
        for cap in (i, v, c):
            self.assertEqual([target], cap.descriptor()['applicable_artifacts'])
            self.assertEqual([ident], cap.classify(n)['convention_refs'])
            result = cap.classify(replace(n, mandatory_gate=True))
            self.assertEqual('MUST_ASK_HUMAN', result['action']);self.assertFalse(result['gate_accept'])

    def test_ir02_caller_mutation_and_torn_artifact_context_rejected(self):
        _, target, ident, _ = self.artifact_convention();inputs = [deepcopy(target)]
        r = self.artifact_role(inputs);inputs.clear()
        self.assertEqual([ident], r.classify(fixture.need(convention_key='serialization:/source'))['convention_refs'])
        view = r._fresh();view['convention_context']['execution_context']['applicable_artifacts'] = []
        with self.assertRaisesRegex(AuthorityRejected, 'ARTIFACT_CONTEXT_MISMATCH'):
            classify(r, view, fixture.need(convention_key='serialization:/source'))

    def test_ir02_artifact_convention_superseded_and_stale(self):
        store, target, old, value = self.artifact_convention()
        r = self.artifact_role([target]);n = fixture.need(convention_key='serialization:/source')
        self.assertEqual([old], r.classify(n)['convention_refs'])
        value = deepcopy(value);value['content']['statement'] = 'Use the revised canonical JSON convention'
        new = store.supersede_learning(old, value, promotion=learning_fixture.promotion(store, value))
        self.assertEqual([new], r.classify(n)['convention_refs'])
        store.mark_stale(new, reason='Needs new evidence')
        self.assertEqual('ASK_HUMAN', r.classify(n)['action'])

    def test_ir03_unsupported_blocking_and_high_impact(self):
        q = fixture.question();q['recommendation'] = 'B'
        r = self.role()
        for blocking in (False, True):
            result = r.classify(fixture.need(question=q, blocking=blocking))
            self.assertEqual('NO_RECOMMENDATION', result['question']['recommendation'])
            self.assertEqual(['UNSUPPORTED_RECOMMENDATION'], result['question']['recommendation_diagnostics'])
            self.assertFalse(result['execution_authorization']);self.assertFalse(result['durable_decision_created'])
        self.assertEqual('B', q['recommendation'])

    def test_ir03_supported_decision_advisory_and_mandatory_gate(self):
        payload = self.fx.payload(self.s, self.a);event = self.fx.submit(self.s, self.a, payload)
        q = fixture.question();q['recommendation'] = 'A'
        q['options'][0]['label'] = payload['decision_payload']['statement']
        q['recommendation_support'] = [{'kind': 'DURABLE_DECISION', 'ref': event['decision_id']}]
        r = self.role();n = fixture.need(question=q, decision_id=event['decision_id'], mandatory_gate=True)
        result = r.classify(n)
        self.assertEqual('A', result['question']['recommendation'])
        self.assertEqual('MUST_ASK_HUMAN', result['action']);self.assertFalse(result['gate_accept'])
        self.assertEqual('RECOMMENDATION_ONLY_NOT_HUMAN_DECISION', result['question']['authority'])
        q['options'][0]['label'] = 'Unrelated proposal'
        self.assertEqual('NO_RECOMMENDATION', r.classify(n)['question']['recommendation'])

    def test_ir03_supported_convention_stale_and_fake_citation(self):
        store, target, ident, value = self.artifact_convention();r = self.artifact_role([target])
        q = fixture.question();q['recommendation'] = 'A';q['options'][0]['label'] = value['content']['statement']
        q['recommendation_support'] = [{'kind': 'CONVENTION', 'ref': ident}]
        n = fixture.need(question=q, convention_key='serialization:/source', mandatory_gate=True)
        self.assertEqual('A', r.classify(n)['question']['recommendation'])
        q['recommendation_support'][0]['ref'] = 'invented'
        self.assertEqual('NO_RECOMMENDATION', r.classify(n)['question']['recommendation'])
        q['recommendation_support'][0]['ref'] = ident
        store.mark_stale(ident, reason='Review needed')
        self.assertEqual('NO_RECOMMENDATION', r.classify(n)['question']['recommendation'])

    def test_ir03_no_recommendation_and_unstructured_support(self):
        r = self.role();q = fixture.question()
        self.assertEqual('NO_RECOMMENDATION', r.classify(fixture.need(question=q))['question']['recommendation'])
        q['recommendation'] = 'B'
        for support in ('trust me', [{'kind': [], 'ref': {}}], [{'kind': 'EVIDENCE', 'ref': '/unverified'}]):
            q['recommendation_support'] = support
            self.assertEqual('NO_RECOMMENDATION', r.classify(fixture.need(question=q))['question']['recommendation'])
