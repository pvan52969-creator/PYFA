"""Cache identity and post-callback persistence ordering regression evidence."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.product.errors import CandidateError
import aipe_vnext_m2.product.store as store
import aipe_vnext_m2.product.contracts as contracts
import aipe_vnext_m2.gates.recovery_guard as recovery
import tests.m2.test_post_callback_revalidation as post
from tests.m2.test_validation_cache_activation import CONTENT


class CacheCorrectnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='retry15-cache-', dir='/private/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.policy = PathWritePolicy.create((self.root,), ())
        initial = CandidateRepository(self.root/'repo', self.policy)
        initial.create('CANDIDATE_AUDIT', {'created_by':'TEST'}, copy.deepcopy(CONTENT))
        self.repo = CandidateRepository(self.root/'repo', self.policy)

    def test_active_empty_miss_validate_write_hit(self):
        self.assertEqual({}, self.repo._validation_cache)
        with patch.object(store, 'validate_candidate_artifact', wraps=store.validate_candidate_artifact) as validator:
            self.repo.read('CANDIDATE_AUDIT')
            self.assertEqual(1, validator.call_count)
            self.assertEqual(1, len(self.repo._validation_cache))
            self.repo.read('CANDIDATE_AUDIT')
            self.assertEqual(1, validator.call_count)
        self.observations = {'sequence':['ACTIVE_EMPTY','MISS','VALIDATE','WRITE','HIT'],
                             'scope':'REPOSITORY_INSTANCE','persisted':False}

    def changed(self, kind):
        value = self.repo.read('CANDIDATE_AUDIT')
        self.repo._validation_cache.clear()
        with patch.object(store,'validate_candidate_artifact',wraps=store.validate_candidate_artifact) as validator:
            self.repo._validate_candidate_artifact(value)
            changed = copy.deepcopy(value)
            if kind == 'version':
                changed['candidate_version'] = 2
                changed['parent_version'] = 1
            else:
                changed['intent']['summary'] = 'changed content'
            changed['candidate_hash'] = contracts.content_hash({k:v for k,v in changed.items() if k != 'candidate_hash'})
            self.repo._validate_candidate_artifact(changed)
            self.assertEqual(2, validator.call_count)

    def test_different_version(self):
        self.changed('version')

    def test_content_change(self):
        self.changed('content')

    def test_same_content_different_artifact(self):
        value = self.repo.read('CANDIDATE_AUDIT')
        self.repo._validation_cache.clear()
        with patch.object(store,'validate_candidate_artifact',wraps=store.validate_candidate_artifact) as validator:
            for name in ('a.json','b.json'):
                path = self.root/name
                path.write_text(json.dumps(value))
                self.repo._validate_candidate_artifact(json.loads(path.read_text()))
            self.assertEqual(1,validator.call_count)

    def test_schema_change(self):
        value = self.repo.read('CANDIDATE_AUDIT')
        original = contracts._schema_contract
        def changed(name):
            schema = copy.deepcopy(original(name))
            schema['$comment'] = 'changed identity'
            return schema
        with patch.object(contracts,'_schema_contract',changed):
            with patch.object(store,'validate_candidate_artifact',wraps=store.validate_candidate_artifact) as validator:
                self.repo._validate_candidate_artifact(value)
                self.assertEqual(1,validator.call_count)

    def test_artifact_replacement(self):
        self.repo.read('CANDIDATE_AUDIT')
        path = self.root/'repo/CANDIDATE_AUDIT/versions/00000001/candidate.json'
        path.write_text('{malformed')
        with self.assertRaises(CandidateError):
            self.repo.read('CANDIDATE_AUDIT')

    def test_malformed_candidate(self):
        with self.assertRaises(CandidateError):
            self.repo._validate_candidate_artifact({'bad':True})

    def test_failed_validation_safety(self):
        before = copy.deepcopy(self.repo._validation_cache)
        for _ in range(2):
            with self.assertRaises(CandidateError):
                self.repo._validate_candidate_artifact({'candidate_hash':'0'*64})
            self.assertEqual(before,self.repo._validation_cache)

    def test_repository_instance_isolation(self):
        self.repo.read('CANDIDATE_AUDIT')
        other = CandidateRepository(self.root/'repo',self.policy)
        self.assertEqual({},other._validation_cache)
        self.assertIsNot(other._validation_cache,self.repo._validation_cache)
        with patch.object(store,'validate_candidate_artifact',wraps=store.validate_candidate_artifact) as validator:
            other.read('CANDIDATE_AUDIT')
            self.assertEqual(1,validator.call_count)

    def test_restart_clears_cache_and_never_persists_it(self):
        before = {p.relative_to(self.root).as_posix():p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.repo.read('CANDIDATE_AUDIT')
        self.assertTrue(self.repo._validation_cache)
        self.repo = CandidateRepository(self.root/'repo',self.policy)
        self.assertEqual({},self.repo._validation_cache)
        after = {p.relative_to(self.root).as_posix():p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before,after)


class RecoveryOrderingTests(unittest.TestCase):
    def test_cache_hit_does_not_bypass_post_callback_recovery(self):
        case = post.PostCallbackRevalidationTests('test_exact_p1_11_no_forward_commit')
        case.setUp()
        self.addCleanup(case.tearDown)
        session, adapter = case.at_gate('HG-Q1',mode='QUICK')
        first = case.decide(session,adapter,'ACCEPT')
        receipt = Path(first['human_decision_receipt'])
        before_candidate = session.candidate
        base = case.fx.host()
        events, writes, captured = [], [], {}
        original_guard, original_open = recovery.require_no_unresolved_formal_recovery, Path.open
        armed = False
        def guard(*args,**kwargs):
            if armed: events.append('RECOVERY_REVALIDATION')
            try:
                return original_guard(*args,**kwargs)
            except ValueError:
                if armed: events.append('RECOVERY_REJECTED')
                raise
        def opened(path,mode='r',*args,**kwargs):
            if armed and any(flag in mode for flag in ('w','a','x','+')):
                writes.append(str(path)); events.append('WRITE_ATTEMPT')
            return original_open(path,mode,*args,**kwargs)
        owner = self
        class Host:
            def __call__(self,request):
                nonlocal armed
                result = base(request)
                owner.assertTrue(session._repository._validation_cache)
                with patch.object(store,'validate_candidate_artifact',wraps=store.validate_candidate_artifact) as validator:
                    session.candidate
                    owner.assertEqual(0,validator.call_count)
                events.append('CANDIDATE_SCHEMA_CACHE_HIT')
                receipt.unlink()
                captured['manifest'] = case.snapshot()
                events.append('CALLBACK_RETURN_WITH_MISSING_RECEIPT')
                armed = True
                return result
            def assess_support(self,request):
                return base.assess_support(request)
        with patch.object(recovery,'require_no_unresolved_formal_recovery',guard), patch.object(Path,'open',opened):
            with self.assertRaisesRegex(ValueError,'RECOVERY_REQUIRED'):
                session.continue_product(Host())
        after = case.snapshot()
        self.assertEqual(captured['manifest'],after)
        self.assertEqual(before_candidate,session.candidate)
        self.assertEqual([],writes)
        self.assertEqual(['CANDIDATE_SCHEMA_CACHE_HIT','CALLBACK_RETURN_WITH_MISSING_RECEIPT',
                          'RECOVERY_REVALIDATION','RECOVERY_REJECTED'],events)
        self.observations = {'events':events,'write_attempts':writes,'change_count':0,
            'before_manifest':captured['manifest'],'after_manifest':after,
            'candidate_version_before':before_candidate['candidate_version'],
            'candidate_version_after':session.candidate['candidate_version']}
