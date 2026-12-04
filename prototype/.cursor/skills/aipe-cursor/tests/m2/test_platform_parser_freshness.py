"""Pure parsing controls; no qualification or authority cache is exercised."""
import json
from pathlib import Path
import tempfile
import unittest
import sys
import os

SOURCE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SOURCE), str(SOURCE / 'scripts/lib')]

from aipe_vnext_m2.production.codex_decision import _records, _parsed_records
from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected
from aipe_vnext_m2.production.binding_continuity import _human_request_ordinals
from copy import deepcopy
import shlex


class PlatformParserFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'records.jsonl'
        self.meta = json.dumps({'ordinal': 1, 'type': 'session_meta', 'payload': {'id': 'test'}}) + '\n'
        self.path.write_text(self.meta)
        _parsed_records.cache_clear()

    def test_completed_append_is_reread(self):
        _records(self.path)
        self.path.write_text(self.meta + json.dumps({'ordinal': 2, 'type': 'event_msg'}) + '\n')
        self.assertEqual(2, len(_records(self.path)[1]))

    def test_unfinished_append_stays_ineligible_then_completes(self):
        pending = json.dumps({'ordinal': 2, 'type': 'event_msg'})
        self.path.write_text(self.meta + pending)
        self.assertEqual(self.meta.encode(), _records(self.path)[0])
        self.path.write_text(self.meta + pending + '\n')
        self.assertEqual(2, len(_records(self.path)[1]))

    def test_same_path_rewrite_is_not_old_content(self):
        _records(self.path)
        changed = self.meta.replace('test', 'changed')
        self.path.write_text(changed)
        self.assertEqual('changed', _records(self.path)[1][0]['payload']['id'])

    def test_returned_object_cannot_mutate_next_read(self):
        _, rows = _records(self.path)
        rows[0]['payload']['id'] = 'caller mutation'
        self.assertEqual('test', _records(self.path)[1][0]['payload']['id'])

    def test_malformed_append_does_not_fall_back(self):
        _records(self.path)
        self.path.write_text(self.meta + '{malformed}\n')
        with self.assertRaises(HumanDecisionRejected):
            _records(self.path)

    def test_nonmonotonic_append_does_not_fall_back(self):
        _records(self.path)
        self.path.write_text(self.meta + json.dumps({'ordinal': 1, 'type': 'event_msg'}) + '\n')
        with self.assertRaises(HumanDecisionRejected):
            _records(self.path)

    @unittest.skipUnless(hasattr(os, 'fork'), 'POSIX process isolation')
    def test_fork_does_not_inherit_parser_entries(self):
        _records(self.path)
        self.assertEqual(1, _parsed_records.cache_info().currsize)

        reader, writer = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(reader)
            os.write(writer, str(_parsed_records.cache_info().currsize).encode())
            os.close(writer)
            os._exit(0)
        os.close(writer)
        child_size = os.read(reader, 32)
        os.close(reader)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(0, status)
        self.assertEqual(b'0', child_size)
        self.assertEqual(1, _parsed_records.cache_info().currsize)


class HumanAttachmentBindingTests(unittest.TestCase):
    def setUp(self):
        self.ref={'ref':'/fixed/appointment.txt','sha256':'0'*64}
        self.text='Independent Architecture Reviewer\nexact bounded appointment'
        self.user={'ordinal':2,'type':'response_item','payload':{'role':'user',
            'internal_chat_message_metadata_passthrough':{'turn_id':'exact-turn'},
            'content':[{'type':'input_text','text':self.ref['ref']+"\nPasted text contains the user's request."}]}}
        self.read={'ordinal':3,'type':'event_msg','payload':{'turn_id':'exact-turn','item':{
            'type':'CommandExecution','status':'completed','exit_code':0,
            'command':['/bin/zsh','-lc','cat '+shlex.quote(self.ref['ref'])],
            'aggregated_output':self.text}}}

    def test_native_attachment_exact_same_turn_capture(self):
        self.assertEqual([3],_human_request_ordinals([self.user,self.read],self.ref,self.text))

    def test_path_only_is_not_appointment(self):
        self.assertEqual([],_human_request_ordinals([self.user],self.ref,self.text))

    def test_other_turn_and_mutated_content_deny(self):
        for field,value in [('turn_id','foreign-turn'),('content','different captured request')]:
            changed=deepcopy(self.read)
            if field=='turn_id':changed['payload'][field]=value
            else:changed['payload']['item']['aggregated_output']=value
            self.assertEqual([],_human_request_ordinals([self.user,changed],self.ref,self.text))

    def test_unrelated_command_and_duplicate_capture_deny(self):
        changed=deepcopy(self.read);changed['payload']['item']['command'][2]='printf arbitrary'
        self.assertEqual([],_human_request_ordinals([self.user,changed],self.ref,self.text))
        duplicate=deepcopy(self.read);duplicate['ordinal']=4
        self.assertEqual([],_human_request_ordinals([self.user,self.read,duplicate],self.ref,self.text))


class HistoricalAuthorityBoundaryTests(unittest.TestCase):
    def test_historical_scope_rejects_current_authority_entries(self):
        from aipe_vnext_m2.production import validation_evidence as evidence
        from aipe_vnext_m2.production import context_qualification as owner
        from aipe_vnext_m2.production.role_authority import AuthorityRejected, RoleExecution
        for status in ('expired','revoked'):
            with self.subTest(status=status), evidence._historical_fact_reads({'test_status':status}):
                proof={'source':owner.RELATION,'admission_id':status}
                operations=(
                    lambda:evidence.verify_execution_provenance(proof,context_owner=object()),
                    lambda:evidence.producer_provenance({}, {},context_owner=object()),
                    lambda:evidence.read_record({},context_owner=object()),
                    lambda:owner.accept_proposal(object(),{}),
                    lambda:owner.verify_assessment(object(),{},current=True),
                    lambda:owner.verify_relation(proof,object()),
                    lambda:owner.assess_publisher_reentry(object(),{},envelope={}),
                    lambda:owner.register_binding_continuity({},expected_revision=0),
                    lambda:RoleExecution._fresh(object()))
                for operation in operations:
                    with self.assertRaisesRegex(AuthorityRejected,'HISTORICAL_FACT_SCOPE_CANNOT_AUTHORIZE'):
                        operation()
            self.assertIsNone(evidence._HISTORICAL_FACTS.get())


    def test_historical_scope_cannot_issue_or_bind_workflow(self):
        from unittest.mock import Mock, patch
        from types import SimpleNamespace
        from aipe_vnext_m2.production import role_authority as issuer
        from aipe_vnext_m2.production import validation_evidence as evidence
        live={'old-role':object()}
        working=SimpleNamespace(runtime=SimpleNamespace(_e2_live_roles=dict(live)),retain_role=Mock())
        with patch('aipe_vnext_m2.production.execution_admission.bind_workflow') as bind:
            with evidence._historical_fact_reads({}):
                with self.assertRaisesRegex(issuer.AuthorityRejected,'HISTORICAL_FACT_SCOPE_CANNOT_AUTHORIZE'):
                    issuer.requirement_entry(working,production_root='/unused',draft_root='/unused',
                                             evidence_root='/unused',protected_roots=())
                with self.assertRaisesRegex(issuer.AuthorityRejected,'HISTORICAL_FACT_SCOPE_CANNOT_AUTHORIZE'):
                    issuer._issue(working,{},'REQUIREMENT',{},[],None,[])
            bind.assert_not_called()
        working.retain_role.assert_not_called()
        self.assertEqual(live,working.runtime._e2_live_roles)


class OriginalActionBoundaryTests(unittest.TestCase):
    def test_callback_cannot_borrow_original_action_window(self):
        from types import SimpleNamespace
        from aipe_vnext_m2.production import validation_recovery as recovery
        from aipe_vnext_m2.production import role_authority as issuer
        from aipe_vnext_m2.production import context_qualification as owner
        role=object();window={'role':role,'phase':'CALLBACK'}
        token=recovery._ACTION.set(window)
        try:
            for call in (lambda:recovery._check_action_role(role),
                         lambda:recovery._check_action_emission(role,'VALIDATION_RESULT','{}'),
                         lambda:issuer._issue(object(),{},'VALIDATION',{},[],None,[]),
                         lambda:issuer.requirement_entry(object(),production_root='x',draft_root='y',evidence_root='z',protected_roots=()),
                         lambda:owner.accept_proposal(object(),{}),
                         lambda:owner.assess_publisher_reentry(object(),{},envelope={}),
                         lambda:issuer.RoleExecution.handoff(role,'AUDIT',evidence_refs=[])):
                with self.assertRaises(issuer.AuthorityRejected):call()
        finally:recovery._ACTION.reset(token)
        self.assertIsNone(recovery._ACTION.get())

    def test_finalization_refuses_other_role_or_changed_payload(self):
        from aipe_vnext_m2.production import validation_recovery as recovery
        from aipe_vnext_m2.production.role_authority import AuthorityRejected
        role=object();subject={'fixed':'subject'};ref={'ref':'contract','sha256':'hash'}
        window={'role':role,'phase':'FINALIZE','raw_payload':{'observed':0},
                'request':{'subject':subject,'contract_ref':ref}}
        body={'schema_version':'AIPE_VALIDATION_EVIDENCE_V1','original_producer':'VALIDATION',
              'kind':'VALIDATION_RESULT','subject':subject,'payload':{'observed':0},'input_evidence':[ref]}
        token=recovery._ACTION.set(window)
        try:
            recovery._check_action_emission(role,'VALIDATION_RESULT',json.dumps(body))
            with self.assertRaises(AuthorityRejected):
                recovery._check_action_emission(object(),'VALIDATION_RESULT',json.dumps(body))
            body['payload']['observed']=1
            with self.assertRaises(AuthorityRejected):
                recovery._check_action_emission(role,'VALIDATION_RESULT',json.dumps(body))
            with self.assertRaises(AuthorityRejected):
                recovery._owned_reservation({}, {'ref':'caller','sha256':'caller'})
        finally:recovery._ACTION.reset(token)


    def test_completion_window_cannot_issue_execute_or_emit(self):
        from aipe_vnext_m2.production import validation_recovery as recovery
        from aipe_vnext_m2.production import role_authority as issuer
        from aipe_vnext_m2.production import validation
        role=object();token=recovery._COMPLETION.set({'role':role,'phase':'COMPLETING'})
        try:
            recovery._check_action_role(role)
            for call in (lambda:recovery._check_action_role(object()),
                         lambda:recovery._check_action_emission(role,'VALIDATION_RESULT','{}'),
                         lambda:issuer._issue(object(),{},'VALIDATION',{},[],None,[]),
                         lambda:validation.execute(role,None,None),
                         lambda:issuer.RoleExecution.handoff(role,'AUDIT',evidence_refs=[])):
                with self.assertRaises(issuer.AuthorityRejected):call()
        finally:recovery._COMPLETION.reset(token)
        self.assertIsNone(recovery._COMPLETION.get())
