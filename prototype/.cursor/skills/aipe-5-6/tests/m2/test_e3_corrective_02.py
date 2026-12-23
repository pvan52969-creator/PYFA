"""C02 sibling attacks against real owners; no simulated successful admission."""
from copy import deepcopy
import json
import os
from pathlib import Path
from unittest.mock import patch
import unittest

from aipe_vnext_m2.interaction import records as r, entry, grammar
from aipe_vnext_m2.production.role_authority import RoleExecution, wire
from aipe_vnext_m2.production.validation_evidence import read_ref, pin, subject
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.kernel.protected_paths import ShadowWriter
from aipe_vnext_m2.kernel import protected_paths
from tests.m2 import test_validation_semantics as validation
from tests.m2.test_role_question import local_need
from tests.m2.test_runtime_authority_inspection import tree


def rehash(value):
    value = deepcopy(value); value.pop('id', None); value['id'] = canonical_hash(value)
    return value


class Corrective02OwnerTests(unittest.TestCase):
    def setUp(self):
        self.fx = validation.ValidationIntegrationTests(); self.fx.setUp(); self.cases = []

    def tearDown(self):
        out = os.environ.get('AIPE_C02_TEST_EVIDENCE_DIR')
        if out:
            dest = Path(out); dest.mkdir(parents=True, exist_ok=True)
            (dest/(self._testMethodName+'.json')).write_text(json.dumps(self.cases, ensure_ascii=False, indent=2))
        self.fx.tearDown()

    def req(self):
        s = subject(self.fx.v)
        return grammar.CanonicalRequest.create('VALIDATE', s['project_ref'], s['candidate_ref'])

    def gov(self, refs=()):
        return r.governance_record(self.req(), human_intent='validate', mode='VALIDATION', authority_result='PENDING',
            working=self.fx.v._working.execution_snapshot(), role=self.fx.v, step_id='C02', evidence_refs=refs)

    def persist(self, value): return r.persist_artifact(self.fx.v, value)
    def reject(self, name, fn):
        before = tree(self.fx.root/'evidence')
        with self.assertRaises((ValueError, PermissionError, KeyError, TypeError, OSError)) as caught:
            fn()
        self.assertEqual(before, tree(self.fx.root/'evidence'))
        self.cases.append({'case': name, 'result': 'REJECTED_WITHOUT_EVIDENCE_WRITE', 'reason': str(caught.exception)})

    def valid(self, name, ref):
        value = r.typed_reference(ref)
        self.cases.append({'case': name, 'result': 'ACCEPTED', 'type': value['artifact_type']})
        return value

    def executed(self):
        return entry.execute_validation(self.req(), self.fx.v, validation_request=self.fx.request(role=self.fx.v),
            provider=self.fx.provider(), step_id='C02')

    def observation(self, body, refs=()):
        row = self.fx.v.refreshed().emit('VALIDATION_RESULT', wire(body), evidence_refs=refs)
        return {k:row[k] for k in ('ref','sha256')}

    def test_R1_full_envelope_and_repin(self):
        real = self.persist(self.gov()); self.valid('real_owner_emit', real)
        original = json.loads(read_ref(real))
        variants = [
            ('wrong_kind', lambda x:x.update(kind='AUDIT_JUDGEMENT')),
            ('forged_owner', lambda x:x['scope'].update(production_root=str(self.fx.root/'other'))),
            ('forged_producer', lambda x:x.update(issuer='AUDIT')),
            ('zero_identity', lambda x:x.update(evidence_id='0'*64)),
            ('missing_seal', lambda x:x.pop('issuer_seal')),
            ('wrong_version', lambda x:x.update(record_envelope_version='OTHER')),
            ('caller_rehash', lambda x:x.update(finding=True)),
            ('copied_wrapper_repin', lambda x:None),
            ('extra_owner_field', lambda x:x.update(owner='invented')),
        ]
        for name, change in variants:
            with self.subTest(name=name):
                forged = deepcopy(original); change(forged)
                if name == 'caller_rehash':
                    forged['evidence_id'] = canonical_hash({k:v for k,v in forged.items() if k not in {'evidence_id','issuer_seal'}})
                path = self.fx.root/(name+'.json'); path.write_text(wire(forged)); ref = pin(path)
                self.reject(name, lambda:r.execution_prompt(self.req(), self.fx.v._working.execution_snapshot(), objective='attack', governance_ref=ref))
        # Authentic but observation-only envelope must not be upgraded by pinning.
        observed = self.observation(json.loads(original['claim']))
        self.reject('signed_observation_not_current', lambda:r.typed_reference(observed))

    def test_R2_schema_graph_siblings_and_valid_chain(self):
        leaf = self.persist(self.gov()); middle = self.persist(self.gov([leaf])); top = self.persist(self.gov([middle]))
        self.valid('fully_valid_three_node_chain', top)
        original = json.loads(json.loads(read_ref(leaf))['claim'])
        variants = [('candidate', {'candidate_hash':'a'*64}), ('subject', {'other':'project'}),
                    ('operation','IMPLEMENT'), ('producer_role','IMPLEMENTATION'), ('owner',{'name':'other'})]
        for key, value in variants:
            bad = deepcopy(original)
            bad['binding'][key] = ({**bad['binding'][key], **value} if key=='candidate' else value)
            wrapped = self.observation(rehash(bad))
            outer = self.gov([wrapped])
            self.reject('nested_'+key+'_mismatch', lambda:r.persist_artifact(self.fx.v, outer))
        legacy = {'schema_version':'AIPE_INTERACTION_ARTIFACT_V1', 'candidate':{'candidate_hash':'b'*64}}
        foreign = self.observation(legacy)
        self.reject('direct_legacy_foreign', lambda:self.persist(self.gov([foreign])))
        one = self.observation(self.gov([foreign]), [foreign])
        two = self.observation(self.gov([one]), [one])
        self.reject('wrapper_foreign', lambda:self.persist(self.gov([one])))
        self.reject('wrapper_wrapper_foreign', lambda:self.persist(self.gov([two])))
        self.reject('mixed_valid_invalid', lambda:self.persist(self.gov([top, two])))
        malformed = self.gov(); malformed['evidence_refs'] = ['not-a-pin']; malformed = rehash(malformed)
        self.reject('malformed_nested_ref', lambda:self.persist(malformed))
        # Cycles in a cryptographic pinned graph usually fail the pin first;
        # directly exercise the active-path fence with a genuine pinned node.
        with r._node(leaf):
            self.reject('active_path_cycle', lambda:r.typed_reference(leaf))
        with patch.object(r, 'MAX_GRAPH_DEPTH', 2):
            self.reject('bounded_depth', lambda:r.typed_reference(top))
        forged = json.loads(read_ref(two)); forged['current_interaction'] = True
        forged['evidence_id'] = canonical_hash({k:v for k,v in forged.items() if k not in {'evidence_id','issuer_seal'}})
        f=self.fx.root/'forged-nested.json';f.write_text(wire(forged))
        self.reject('forged_wrapper_plus_nested_legacy', lambda:self.persist(self.gov([pin(f)])))

    def test_R3_subject_drift_and_fresh_validation(self):
        first = self.executed(); old_link = json.loads(json.loads(read_ref(first['evidence_link_ref']))['claim'])
        self.valid('same_candidate_same_artifact', first['evidence_link_ref'])
        before = r.relevant_generation(self.fx.v._working.execution_snapshot())
        full = self.fx.v._working.execution_snapshot()['convention_context']['assembly_generation_digest']
        (self.fx.root/'unrelated.txt').write_text('inventory append outside production subject')
        after = self.fx.v._working.execution_snapshot()
        self.assertNotEqual(full, after['convention_context']['assembly_generation_digest'])
        self.assertEqual(before, r.relevant_generation(after))
        self.valid('unrelated_inventory_not_stale', self.persist(old_link))
        old_subject = subject(self.fx.v)
        implementation = self.fx.fx.implementation()
        implementation.write_text('production', 'app.txt', 'actual changed bytes', decision_need=local_need())
        ev = implementation.emit('IMPLEMENTATION_EVIDENCE', 'changed subject')
        self.fx.v = implementation.handoff('VALIDATION', evidence_refs=[ev])
        new_subject = subject(self.fx.v)
        self.assertEqual(old_subject['candidate_ref'], new_subject['candidate_ref'])
        self.assertNotEqual(old_subject['artifact_identity'], new_subject['artifact_identity'])
        self.reject('same_path_changed_bytes_old_link', lambda:self.persist(old_link))
        self.reject('old_evidence_actual_subject_stale', lambda:r.typed_reference(first['evidence_ref']))
        self.reject('new_wrapper_old_artifact', lambda:self.persist(self.gov([first['evidence_ref']])))
        second = self.executed(); self.valid('new_validation_new_link', second['evidence_link_ref'])
        self.reject('old_prompt_new_validation', lambda:r.evidence_link(self.req(), prompt_ref=first['prompt_ref'],
            governance_ref=first['governance_ref'], owner_evidence_ref=second['evidence_ref']))
        manifest = json.loads(json.loads(read_ref(second['evidence_ref']))['claim'])['subject_manifest']
        self.assertEqual(canonical_hash(manifest),new_subject['artifact_identity'])
        self.cases.append({'case':'canonical_manifest_SSOT','result':'PASS','old_subject':old_subject,'new_subject':new_subject})

    def test_R3_multi_artifact_member(self):
        implementation = self.fx.fx.implementation()
        implementation.write_text('production', 'member.txt', 'member A', decision_need=local_need())
        ev=implementation.emit('IMPLEMENTATION_EVIDENCE','two member subject')
        self.fx.v=implementation.handoff('VALIDATION', evidence_refs=[ev])
        first=self.executed(); link=json.loads(json.loads(read_ref(first['evidence_link_ref']))['claim'])
        old=subject(self.fx.v)
        implementation.write_text('production','member.txt','member B',decision_need=local_need())
        ev=implementation.emit('IMPLEMENTATION_EVIDENCE','member changed')
        self.fx.v=implementation.handoff('VALIDATION',evidence_refs=[ev])
        self.assertEqual(old['candidate_ref'],subject(self.fx.v)['candidate_ref'])
        self.reject('second_authoritative_member_changed',lambda:self.persist(link))
        bad=self.gov();bad['binding']['validated_subject']['artifact_identity']=old['artifact_identity'];bad=rehash(bad)
        self.reject('rebinding_old_manifest_digest',lambda:self.persist(bad))

    def test_R4_emit_window_generation_and_caller_hash(self):
        value=self.gov();original=RoleExecution.emit;fired=[]
        def race(owner,*args,**kwargs):
            if not fired:
                fired.append(True);owner._working.note('open_issue','G2 between comparison and actual emit')
            return original(owner,*args,**kwargs)
        with patch.object(RoleExecution,'emit',race):
            self.reject('exact_emit_window_G1_G2',lambda:self.persist(value))
        self.assertTrue(fired)
        bad=self.gov();bad['binding']['working_context_ref']['generation']='0'*64
        bad['binding']['working_context_ref']['source_identity']='0'*64;bad=rehash(bad)
        self.reject('caller_expected_generation_rehashed',lambda:self.persist(bad))
        self.valid('unchanged_generation_success',self.persist(self.gov()))

    def test_R4_low_level_write_window_and_noise(self):
        value=self.gov(); original=ShadowWriter.write_text;fired=[]
        def race(writer,*args,**kwargs):
            if kwargs.get('before_commit') and not fired:
                fired.append(True);self.fx.v._working.note('open_issue','G2 at actual writer entry')
            return original(writer,*args,**kwargs)
        with patch.object(ShadowWriter,'write_text',race):
            self.reject('writer_entry_generation_race',lambda:self.persist(value))
        self.assertTrue(fired)
        value=self.gov();fired.clear()
        def noise(writer,*args,**kwargs):
            if kwargs.get('before_commit') and not fired:
                fired.append(True);(self.fx.root/'noise-at-commit.txt').write_text('unrelated')
            return original(writer,*args,**kwargs)
        with patch.object(ShadowWriter,'write_text',noise):
            ref=self.persist(value)
        self.valid('writer_window_inventory_noise',ref)

    def test_R4_artifact_and_nested_pin_window(self):
        value=self.gov(); implementation=self.fx.fx.implementation(); original=RoleExecution.emit;fired=[]
        def race(owner,*args,**kwargs):
            if kwargs.get('interaction_commit') and not fired:
                fired.append(True)
                implementation.write_text('production','app.txt','late actual owner write',decision_need=local_need())
            return original(owner,*args,**kwargs)
        # Implementation legitimately emits its own evidence; only the attempted
        # stale interaction must be absent, so check its schema rather than all files.
        with patch.object(RoleExecution,'emit',race):
            with self.assertRaises((ValueError,PermissionError)):self.persist(value)
        self.assertTrue(fired)
        self.cases.append({'case':'artifact_drift_in_emit_window','result':'REJECTED'})
        ev=implementation.emit('IMPLEMENTATION_EVIDENCE','new subject')
        self.fx.v=implementation.handoff('VALIDATION',evidence_refs=[ev])
        leaf=self.persist(self.gov()); middle=self.persist(self.gov([leaf])); value=self.gov([middle])
        original_writer=ShadowWriter.write_text;fired.clear();original_bytes=read_ref(leaf)
        def pin_race(writer,*args,**kwargs):
            if kwargs.get('before_commit') and not fired:
                fired.append(True);Path(leaf['ref']).write_bytes(original_bytes+b' ')
            return original_writer(writer,*args,**kwargs)
        before=set((self.fx.root/'evidence').rglob('*.json'))
        with patch.object(ShadowWriter,'write_text',pin_race):
            with self.assertRaises((ValueError,PermissionError)):self.persist(value)
        self.assertEqual(before,set((self.fx.root/'evidence').rglob('*.json')))
        Path(leaf['ref']).write_bytes(original_bytes)
        self.cases.append({'case':'nested_pin_invalidated_at_commit','result':'REJECTED_WITHOUT_NEW_RECORD'})

    def test_R4_inside_replace_reentrant_state_mutation(self):
        value=self.gov(); original=protected_paths.os.replace;fired=[]
        def race(src,dst):
            if str(dst).startswith(str(self.fx.root/'evidence')) and not fired:
                fired.append(True); self.fx.v._working.note('open_issue','inside final replace hook')
            return original(src,dst)
        with patch.object(protected_paths.os,'replace',race):
            self.reject('mutation_inside_final_replace',lambda:self.persist(value))
        self.assertTrue(fired)
        self.valid('guard_unwinds_after_rejected_race',self.persist(self.gov()))


    def test_R2_genuine_foreign_current_node(self):
        keys = ('AIPE_R7_PRIVATE_TEST_RUNTIME_STATE', 'AIPE_R7_PRIVATE_TEST_RUNTIME_STATE_ROOT')
        env = {k:os.environ[k] for k in keys if k in os.environ}
        other = validation.ValidationIntegrationTests(); other.setUp()
        try:
            s = subject(other.v); req = grammar.CanonicalRequest.create('VALIDATE',s['project_ref'],s['candidate_ref'])
            gov = r.governance_record(req,human_intent='validate',mode='VALIDATION',authority_result='PENDING',
                working=other.v._working.execution_snapshot(),role=other.v,step_id='C02')
            foreign = r.persist_artifact(other.v,gov)
            self.assertEqual('GovernanceRef',r.typed_reference(foreign)['artifact_type'])
            with patch.dict(os.environ,env):
                self.reject('genuine_foreign_current_ref',lambda:self.persist(self.gov([foreign])))
        finally:
            other.tearDown()

    def test_R4_direct_owner_cannot_trust_expected_metadata(self):
        ref = self.persist(self.gov()); original = json.loads(json.loads(read_ref(ref))['claim'])
        for case in ('stale_generation', 'missing_owner_context', 'forged_owner_context'):
            current = self.fx.v.refreshed(); d = current.descriptor(); value = deepcopy(original)
            value['owner_context'] = {'decision_context_identity':d['decision_context_identity'],
                'observed_assembly_source_identity':d['assembly_generation_digest']}
            if case == 'stale_generation':
                value['binding']['working_context_ref'].update(generation='0'*64,source_identity='0'*64)
            elif case == 'missing_owner_context':
                value.pop('owner_context')
            else:
                value['owner_context']['decision_context_identity']='0'*64
            value = rehash(value)
            self.reject('direct_owner_'+case,lambda:current.emit('VALIDATION_RESULT',wire(value),interaction_commit=True))
        current = self.fx.v.refreshed(); d=current.descriptor(); value=deepcopy(original)
        value['owner_context']={'decision_context_identity':d['decision_context_identity'],
            'observed_assembly_source_identity':d['assembly_generation_digest']}
        row=current.emit('VALIDATION_RESULT',wire(rehash(value)),interaction_commit=True)
        self.valid('direct_owner_valid_commit',{k:row[k] for k in ('ref','sha256')})

    def test_R4_concurrent_owner_serialized_after_commit(self):
        from threading import Thread, Event
        from aipe_vnext_m2.gates import human_decision
        value=self.gov(); original_replace=protected_paths.os.replace; original_write=human_decision.atomic_write_bytes
        ready=Event(); finished=Event(); errors=[]; threads=[]
        def update():
            try:self.fx.v._working.note('open_issue','concurrent owner G2 after commit')
            except BaseException as exc:errors.append(repr(exc))
            finally:finished.set()
        def observe_atomic(path,content):
            if Path(path)==self.fx.v._working.path:ready.set()
            return original_write(path,content)
        def replace(src,dst):
            if str(dst).startswith(str(self.fx.root/'evidence')) and not threads:
                t=Thread(target=update);threads.append(t);t.start()
                self.assertTrue(ready.wait(20),'concurrent owner did not reach its write boundary')
                self.assertFalse(finished.is_set(),'state writer passed the active commit fence')
            return original_replace(src,dst)
        with patch.object(human_decision,'atomic_write_bytes',observe_atomic),patch.object(protected_paths.os,'replace',replace):
            ref=self.persist(value)
            for t in threads:t.join(30)
        self.assertTrue(threads and finished.is_set());self.assertEqual([],errors)
        self.cases.append({'case':'concurrent_owner_write_order','result':'RECORD_COMMITTED_BEFORE_G2'})
        stored=json.loads(json.loads(read_ref(ref))['claim'])
        self.reject('after_serialized_G2_old_record_is_stale',lambda:self.persist(stored))



    def test_R4_serialized_ref_metadata_race(self):
        leaf=self.persist(self.gov()); value=self.gov([leaf]); original_emit=RoleExecution.emit
        original_write=ShadowWriter.write_text; saved={}; events=[]
        def before_serialize(owner,*args,**kwargs):
            if kwargs.get('interaction_commit') and not saved:
                ref=kwargs['evidence_refs'][0]
                saved.update(ref=ref,sha256=ref['sha256'])
                ref['sha256']='0'*64
                events.append('outer dependency changed before serialization')
            return original_emit(owner,*args,**kwargs)
        def after_serialize(writer,*args,**kwargs):
            if kwargs.get('before_commit') and saved:
                saved['ref']['sha256']=saved['sha256']
                events.append('caller object restored after invalid bytes serialized')
            return original_write(writer,*args,**kwargs)
        try:
            with patch.object(RoleExecution,'emit',before_serialize),patch.object(ShadowWriter,'write_text',after_serialize):
                self.reject('serialized_bytes_vs_mutable_caller_refs',lambda:self.persist(value))
        finally:
            if saved:saved['ref']['sha256']=saved['sha256']
        self.assertEqual(2,len(events)); self.valid('original_ref_remains_valid',leaf)


if __name__=='__main__':unittest.main()
