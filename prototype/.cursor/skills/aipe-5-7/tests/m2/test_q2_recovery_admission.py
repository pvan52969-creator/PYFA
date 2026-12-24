"""Existing Q2 continuation with real owners and synthetic Human/Host inputs."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from tests.m2.test_runtime_authority_inspection import RuntimeAuthorityInspectionTests, tree
from tests.m2.test_role_question import RoleQuestionIntegrationTests, local_need, need
from tests.m2.test_recovery_risk import RecoveryRiskTests, expiry
from tests.m2.test_durable_decision_contract import DurableDecisionIntegrationTests
from tests.m2.test_validation_semantics import observation
from aipe_vnext_m2.production.progression import WorkingContext
from aipe_vnext_m2.production.execution_admission import admit, _ACTIVE
from aipe_vnext_m2.production.validation_evidence import subject, read_record
from aipe_vnext_m2.inspection.current_issues import current_issue_view, record_corrective, judge_closure
from aipe_vnext_m2.production import human_risk as risk
from aipe_vnext_m2.inspection import inspect_runtime_authority


class InterruptedQ2(BaseException):
    pass


class Q2RecoveryAdmissionTests(unittest.TestCase):
    for name in ('request','provider','audit_role','switch_context','revalidation','human'):
        locals()[name] = getattr(RecoveryRiskTests, name)

    def setUp(self):
        self.lifecycle = RuntimeAuthorityInspectionTests(); self.lifecycle.setUp()
        s, a = (self.lifecycle.at_gate('HG-Q2') if self._testMethodName == 'test_q2_full_human_independent_closure_recovery' else self.lifecycle.q2())
        q = RoleQuestionIntegrationTests(); q.s = s; q.a = a; q.fx = self.lifecycle
        q.working = WorkingContext(a.runtime); q.outputs = a.runtime.workspace/'e2-owned'
        q.protected = q.outputs/'approved'; q.protected.mkdir(parents=True)
        (q.protected/'spec.md').write_text('Human approved')
        self.fx = q; self.runtime = a.runtime; self.root = q.outputs
        self.v = q.validation(); self.sequence = 0; self.producer_context = a.thread_id; self.calls = []
        self.record = {'synthetic_human':True, 'real_human_validation':False, 'policy_verdict_mocks':False}
        self.sources = {a.path}

    def tearDown(self):
        output = os.environ.get('E2_Q2_EVIDENCE_DIR')
        if output:
            dest = Path(output)/self._testMethodName; dest.mkdir(parents=True, exist_ok=True)
            self.sources.add(self.runtime._codex_decision_adapter.path)
            mappings = []
            for index, source in enumerate(sorted(self.sources)):
                target = dest/('transcript-%d.jsonl'%index); shutil.copyfile(source,target)
                mappings.append({'original':str(source),'retained':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()})
            shutil.copytree(self.runtime.workspace,dest/'workspace',dirs_exist_ok=True)
            (dest/'source-map.json').write_text(json.dumps(mappings,indent=2))
            (dest/'result.json').write_text(json.dumps(self.record,indent=2,ensure_ascii=False))
        self.lifecycle.tearDown()

    def validate(self, *, severity='P2', value=None, finding='assertion-1'):
        result = self.v.validate(self.request(severity=severity,finding=finding), self.provider(value)).to_dict()
        self.record.setdefault('validations',[]).append(result)
        self.assertTrue(result['validation_started'],result)
        return result

    def stage(self, promoted=False):
        self.record['prestage_admission'] = admit(self.runtime,'Q2_TEST_PRESTAGE')
        point = 'after_candidate_replace' if promoted else 'before_candidate_replace'
        def fault(actual):
            if actual == point: raise InterruptedQ2()
        self.runtime.repository.fault_injector = fault
        try:
            with self.assertRaises(InterruptedQ2):
                self.fx.s._complete_and_open_q3(self.lifecycle.fx.host(),open_review=False)
        finally:self.runtime.repository.fault_injector = None
        observed = self.runtime.repository.observe_recovery(self.runtime.candidate_id)
        self.assertEqual('PROMOTED_NOT_CURRENT' if promoted else 'STAGED_COMPLETE', observed['state'],observed)
        self.record['pending'] = observed
        self.target = observed['pending'][0]
        self.assertIsNone(_ACTIVE.get())
        ordinary = inspect_runtime_authority(workspace_root=self.runtime.workspace,candidate_id=self.runtime.candidate_id,
            production_binding=self.runtime.production_binding,runtime=self.runtime).to_dict()
        self.assertEqual('INCOMPLETE',ordinary['authority_data_integrity'])
        self.record['ordinary_inspection'] = ordinary

    def recover(self, allowed, *, expect_unchanged=True):
        repo = self.runtime.repository; before = deepcopy(self.fx.s.candidate); original = tree(repo.root)
        result = None; error = None; diagnostic = None
        try:result = repo.continue_q2_commit(self.runtime.candidate_id,
            artifact_identity=self.target['identity'],commit_id=self.target['receipt']['commit_id'])
        except Exception as exc:error = str(exc); diagnostic = getattr(exc,'result',None)
        row = {'before':before,'after':self.fx.s.candidate,'result':result,'error':error,'admission':diagnostic,
            'repository_unchanged':original==tree(repo.root),'session_effect_present':_ACTIVE.get() is not None}
        self.record.setdefault('recoveries',[]).append(row)
        if allowed:
            self.assertIsNone(error,row); self.assertEqual('RECOVERED',result['status'])
            self.assertEqual(before['candidate_version']+1,row['after']['candidate_version'])
            self.assertEqual('FULL_PRODUCT_CANDIDATE',row['after']['maturity'])
        else:
            self.assertTrue(error,row); self.assertIsNone(result)
            self.assertEqual(before,row['after'])
            if expect_unchanged:self.assertTrue(row['repository_unchanged'],row)
        return row

    def held_p1(self, severity='P1'):
        result = self.validate(severity=severity,value=observation(2,1),finding='late-issue')
        source = Path(result['evidence_ref']['ref']); held = self.root/'held-p1.json'; source.rename(held)
        self.validate()
        return lambda:held.rename(source)

    def reopen(self):
        gate = self.runtime.dispatcher.human_gates.load('HG-Q2')
        self.record['reopened_gate'] = self.runtime.manager.create(self.runtime._context('HG-Q2_OPEN'),gate_id='HG-Q2',
            gate_type=gate['gate_type'],reason=gate['reason'],resume_node=gate['resume_node'],card=gate['card'],
            allowed_decisions=tuple(gate['allowed_decisions']),candidate_hashes=gate['candidate_hashes'])

    def test_q2_original_open_p1(self):
        publish = self.held_p1(); self.stage(); publish()
        self.record['issues'] = current_issue_view(self.root/'evidence',current_subject=subject(self.v)).to_dict()
        self.assertEqual(1,self.record['issues']['current_open_p1_count'])
        self.assertIn('E2_NON_WAIVABLE_CURRENT_ISSUE',self.recover(False)['error'])

    def test_q2_normal_and_already_complete(self):
        self.validate(); self.stage(); self.recover(True)
        self.reopen(); repo = self.runtime.repository; before = tree(repo.root)
        result = repo.continue_q2_commit(self.runtime.candidate_id,artifact_identity=self.target['identity'],commit_id=self.target['receipt']['commit_id'])
        self.assertEqual('ALREADY_COMPLETE',result['status']); self.assertEqual(before,tree(repo.root))
        self.record['already_complete_with_open_gate'] = result

    def test_q2_promoted_normal(self):
        self.validate(); self.stage(promoted=True); self.recover(True)

    def test_q2_promoted_p1_preserves_pending(self):
        publish = self.held_p1(); self.stage(promoted=True); publish()
        self.assertIn('E2_NON_WAIVABLE_CURRENT_ISSUE',self.recover(False)['error'])

    def test_q2_late_p1_rolls_back_promotion(self):
        publish = self.held_p1(); self.stage(); seen = []
        def fault(point):
            if point == 'after_recovery_promotion': seen.append(point); publish()
        self.runtime.repository.fault_injector = fault
        try:self.assertIn('E2_NON_WAIVABLE_CURRENT_ISSUE',self.recover(False)['error'])
        finally:self.runtime.repository.fault_injector = None
        self.assertEqual(['after_recovery_promotion'],seen); self.record['timing_seam'] = seen

    def test_q2_gate_reopen(self):
        self.validate(); self.stage(); self.reopen()
        row = self.recover(False)
        self.assertEqual('OPEN',self.runtime.dispatcher.human_gates.load('HG-Q2')['status'])
        self.assertIn('E2_FINAL_ADMISSION_DENIED:',row['error'])
        self.assertTrue(any(code in row['error'] for code in ('E2_MANDATORY_GATE_OPEN','WORKING_CONTEXT_ASSEMBLY_UNSTABLE')),row)

    def test_q2_candidate_drift(self):
        self.validate(); self.stage(); repo = self.runtime.repository
        pointer = repo._candidate_dir(self.runtime.candidate_id)/'current.json'; raw = pointer.read_bytes()
        pointer.write_text(json.dumps({'candidate_id':self.runtime.candidate_id,'candidate_version':self.fx.s.candidate['candidate_version']-1}))
        try:self.recover(False)
        finally:pointer.write_bytes(raw)

    def test_q2_invalid_evidence(self):
        result = self.validate(); self.stage(); Path(result['evidence_ref']['ref']).write_text('{}')
        self.assertIn('E2_INVALID_EVIDENCE',self.recover(False)['error'])

    def test_q2_p2_without_current_acceptance_denied(self):
        publish = self.held_p1(severity='P2'); self.stage(); publish()
        self.assertIn('E2_RISK_ACCEPTANCE_REQUIRED_OR_STALE',self.recover(False)['error'])

    def test_q2_risk_human_input_requires_active_gate(self):
        from aipe_vnext_m2.gates.human_decision import HumanDecisionRejected
        result = self.validate(value=observation(2,1)); finding = result['evidence_ref']; audit = self.audit_role(finding)
        proposal = risk.propose(audit,finding_ref=finding,boundary='CONTINUE_DESIGN',expires_at=expiry()).to_dict()
        before = tree(self.runtime.workspace)
        with self.assertRaisesRegex(HumanDecisionRejected,'NO_ACTIVE_FORMAL_DECISION_CONTEXT'):
            self.human(risk.risk_request(self.runtime,proposal['proposal_ref'],'ACCEPT_RISK_AND_PROCEED'))
        self.assertEqual(before,tree(self.runtime.workspace))
        self.record['risk_positive_applicability'] = {'proposal':proposal,
            'status':'NO_CURRENT_FORMAL_GATE_FOR_NEW_HUMAN_INPUT',
            'no_fabricated_acceptance':True,
            'scope':'Existing Human adapter precondition; eligible accepted P2 positive remains covered on Session/Adapter/Port'}

    def test_q2_late_invalid_evidence_restores_pending(self):
        result = self.validate(); self.stage(); seen = []
        def fault(point):
            if point == 'after_recovery_promotion':seen.append(point);Path(result['evidence_ref']['ref']).write_text('{}')
        self.runtime.repository.fault_injector = fault
        try:self.assertIn('E2_INVALID_EVIDENCE',self.recover(False)['error'])
        finally:self.runtime.repository.fault_injector = None
        self.assertEqual(['after_recovery_promotion'],seen)

    def test_q2_invalid_transaction(self):
        self.validate(); self.stage(); path = Path(self.target['ref'])/'trace.json'; path.write_text('{}')
        self.recover(False)

    def test_q2_missing_live_runtime(self):
        self.validate(); self.stage(); repo = self.runtime.repository; owner = repo._formal_runtime
        repo._formal_runtime = lambda:None
        try:self.assertIn('E2_FINAL_LIVE_RUNTIME_REQUIRED',self.recover(False)['error'])
        finally:repo._formal_runtime = owner

    def test_q2_full_human_independent_closure_recovery(self):
        requested = need(blocking=True,exact_statement='Approved Q2 recovery product result must equal one.')
        question = self.v.classify(requested); self.assertEqual('MUST_ASK_HUMAN',question['action'])
        helper = DurableDecisionIntegrationTests(); helper.log = self.lifecycle.log; helper.fx = self.lifecycle.fx
        payload = helper.payload(self.fx.s,self.fx.a); payload['decision_payload']['statement'] = requested.exact_statement
        human = helper.submit(self.fx.s,self.fx.a,payload)
        (self.fx.protected/'validation-ownership.json').unlink()
        i = self.fx.implementation(); self.assertEqual('INHERIT_DURABLE_DECISION',i.classify(requested)['action'])
        i.write_text('production','app.txt','Human approved product',decision_need=requested)
        self.v = i.handoff('VALIDATION',evidence_refs=[i.emit('IMPLEMENTATION_EVIDENCE','Full Q2 chain')],open_questions=[question])
        failed = self.validate(severity='P1',value=observation(2,1)); finding = failed['evidence_ref']
        c = self.v.handoff('CORRECTIVE',evidence_refs=[finding],findings=[read_record(finding)['evidence_id']],envelope=self.fx.envelope(self.v))
        c.write_text('production','app.txt','Corrected Q2 product',decision_need=local_need())
        link = record_corrective(c,finding); self.v = c.handoff('VALIDATION',evidence_refs=[link])
        independent = self.switch_context(); self.sources.add(independent.path)
        passed = self.v.validate(self.revalidation(self.v,finding),self.provider(kind='SAME_MODEL_VALIDATION')).to_dict()
        self.assertEqual('SUCCESS',passed['unified_outcome']['outcome_code'])
        self.assertEqual('INDEPENDENT_CONTEXT',passed['validator_provider']['independence_level'])
        closure = judge_closure(self.audit_role(passed['evidence_ref']),finding_ref=finding,corrective_ref=link,validation_ref=passed['evidence_ref'])
        self.runtime._codex_decision_adapter = self.fx.a
        self.record['full_chain'] = {'question':question,'human':human,'failure':failed,'corrective':read_record(link),'independent_validation':passed,'closure':read_record(closure)}
        self.stage(); self.recover(True)


class E1Q2ContinuationTests(unittest.TestCase):
    def test_e1_without_e2_scope_still_recovers(self):
        fx = RuntimeAuthorityInspectionTests(); fx.setUp()
        try:
            s,a = fx.q2(); repo = a.runtime.repository
            self.assertFalse(WorkingContext(a.runtime).load().get('e2_role_bindings'))
            def fault(point):
                if point == 'before_candidate_replace':raise InterruptedQ2()
            repo.fault_injector = fault
            try:
                with self.assertRaises(InterruptedQ2):s._complete_and_open_q3(fx.fx.host(),open_review=False)
            finally:repo.fault_injector = None
            target = repo.observe_recovery(a.runtime.candidate_id)['pending'][0]
            result = repo.continue_q2_commit(a.runtime.candidate_id,artifact_identity=target['identity'],commit_id=target['receipt']['commit_id'])
            self.assertEqual('RECOVERED',result['status']);self.assertEqual('FULL_PRODUCT_CANDIDATE',s.candidate['maturity'])
        finally:fx.tearDown()
