"""Supported entry parity through actual owners; Human and Host are synthetic."""
from copy import deepcopy
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from tests.m2.test_final_exit_integration import FinalExitTests
from tests.m2.test_recovery_risk import RecoveryRiskTests, expiry
from tests.m2.test_validation_semantics import observation
from tests.m2.test_role_question import local_need, need
from aipe_vnext_m2.production import human_risk as risk
from aipe_vnext_m2.production.validation import ValidatorProvider
from aipe_vnext_m2.production.validation_evidence import read_record, subject
from aipe_vnext_m2.inspection.current_issues import record_corrective, judge_closure, current_issue_view
from aipe_vnext_m2.product.committer import CandidateCommitter
from aipe_vnext_m2.production.role_authority import AuthorityRejected


def diagnostic_json(value):
    from aipe_vnext_m2.production.q3_presentation import PendingQ3Presentation
    if type(value) is PendingQ3Presentation:
        return {'diagnostic_type':'PendingQ3Presentation',**asdict(value)}
    raise TypeError('Unsupported evidence diagnostic type: '+type(value).__name__)


class UniversalAdmissionTests(unittest.TestCase):
    for name in ('request','provider','env','human','audit_role','revalidation','configured','accepted','view','corrective'):
        locals()[name]=getattr(RecoveryRiskTests,name)
    for name in ('advance','working_candidate'):
        locals()[name]=getattr(FinalExitTests,name)

    def setUp(self):
        RecoveryRiskTests.setUp(self)
        self.retained_transcripts={self.fx.a.path}
        self.record={'synthetic_human':True,'real_human_validation':False,'production_policy_mocks':False}

    def switch_context(self):
        RecoveryRiskTests.switch_context(self)
        self.retained_transcripts.add(self.runtime._codex_decision_adapter.path)

    def tearDown(self):
        destination=os.environ.get('E2_ENTRY_EVIDENCE_DIR')
        if destination:
            p=Path(destination)/self._testMethodName;p.mkdir(parents=True,exist_ok=True)
            self.record['candidate_at_end']=self.fx.s.candidate
            self.record['receipts']=[json.loads(f.read_text()) for f in self.runtime.human_decision_port.root.joinpath('receipts').glob('*.json')]
            (p/'result.json').write_text(json.dumps(self.record,indent=2,default=diagnostic_json)+'\n')
            shutil.copytree(self.root,p/'e2-owned',dirs_exist_ok=True)
            shutil.copytree(self.fx.protected,p/'protected-authority',dirs_exist_ok=True)
            shutil.copytree(self.runtime.human_decision_port.root,p/'human-decisions',dirs_exist_ok=True)
            import hashlib
            mapping=[]
            for index,source in enumerate(sorted(self.retained_transcripts)):
                target=p/('transcript-'+str(index)+'.jsonl');shutil.copyfile(source,target)
                mapping.append({'original':str(source),'retained':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()})
            (p/'source-map.json').write_text(json.dumps(mapping,indent=2)+'\n')
        RecoveryRiskTests.tearDown(self)

    def submit(self,entry):
        context=json.loads((self.fx.a.port.root/'active.json').read_text())
        turn=self.fx.fx.log.user('ACCEPT')
        before=deepcopy(self.fx.s.candidate);result=None;error=None;admission=None
        try:
            kwargs={'context_id':context['context_id'],'interaction_id':turn}
            if entry=='SESSION':result=self.fx.s.submit_codex_decision(**kwargs)
            elif entry=='ADAPTER':result=self.fx.a.submit(**kwargs)
            elif entry=='PORT':result=self.fx.a.port.submit(self.fx.a.envelope(**kwargs))
            else:raise AssertionError(entry)
        except Exception as exc:
            error=str(exc);admission=getattr(exc,'result',None)
        row={'entry':entry,'before':before,'after':self.fx.s.candidate,'error':error,'result':result,'admission':admission}
        self.record.setdefault('submissions',[]).append(row)
        return row

    def assert_submission(self,row,allowed):
        if allowed:
            self.assertIsNone(row['error'],row)
            self.assertEqual(row['before']['candidate_version']+1,row['after']['candidate_version'])
            receipt=Path(row['result']['human_decision_receipt'])
            self.assertEqual('APPLIED',json.loads(receipt.read_text())['status'])
        else:
            self.assertTrue(row['error'],row)
            self.assertEqual(row['before'],row['after'])
            self.assertFalse(any(r.get('status')=='APPLIED' and r.get('canonical_human_evidence',{}).get('candidate_ref')=={
                k:row['before'][k] for k in ('candidate_id','candidate_version','candidate_hash')}
                and r.get('canonical_human_evidence',{}).get('outcome')=='ACCEPT'
                for r in [json.loads(p.read_text()) for p in self.runtime.human_decision_port.root.joinpath('receipts').glob('*.json')]))

    def failure(self,severity='P1',fixture=False):
        value=self.v.validate(self.request(severity=severity),self.provider(observation(1,2) if fixture else observation(2,1))).to_dict()
        self.record.setdefault('validations',[]).append(value)
        return value

    def pass_validation(self):
        value=self.v.validate(self.request(),self.provider()).to_dict()
        self.assertEqual('SUCCESS',value['unified_outcome']['outcome_code'],value)
        self.record.setdefault('validations',[]).append(value)
        return value

    def close_p1(self,*,incomplete=False):
        def edit(contract):
            if incomplete:
                contract['governance']['path_contracts']['app.txt'].update(shared=True,validation_sets=['A','B'])
                contract['governance']['full_validation_sets']=['A','B']
        failed=self.v.validate(self.configured(severity='P1',edit=edit),self.provider(observation(2,1))).to_dict()
        f=failed['evidence_ref'];original=read_record(f)
        c=self.v.handoff('CORRECTIVE',evidence_refs=[f],findings=[original['evidence_id']],envelope=self.fx.envelope(self.v))
        c.write_text('production','app.txt','corrected product',decision_need=local_need())
        link=record_corrective(c,f);self.v=c.handoff('VALIDATION',evidence_refs=[link]);self.switch_context()
        provider=(ValidatorProvider('partial-A','SAME_MODEL_VALIDATION',lambda _: {**observation(),'validation_sets':{'A':'PASS'}})
            if incomplete else self.provider(kind='SAME_MODEL_VALIDATION'))
        if incomplete:
            from aipe_vnext_m2.production.revalidation_scope import scope_for_role
            scope=scope_for_role(self.v);self.assertTrue({'A','B'}<=set(scope['required_validation_sets']))
            self.record['required_scope']=scope
        result=self.v.validate(self.revalidation(self.v,f),provider).to_dict()
        a=self.audit_role(result['evidence_ref'],self.v)
        if incomplete:
            with self.assertRaises(AuthorityRejected):judge_closure(a,finding_ref=f,corrective_ref=link,validation_ref=result['evidence_ref'])
        else:
            closure=judge_closure(a,finding_ref=f,corrective_ref=link,validation_ref=result['evidence_ref'])
            self.record['closure']=read_record(closure)
            issues=current_issue_view(self.root/'evidence',current_subject=subject(a)).to_dict()
            self.assertEqual(0,issues['current_open_p1_count']);self.assertTrue(issues['current_closed'])
        self.record.update(finding=failed,revalidation=result,corrective=read_record(link))
        self.runtime._codex_decision_adapter=self.fx.a

    def accept_risk(self,fixture=False):
        failed=self.failure('P2',fixture)
        a=self.audit_role(failed['evidence_ref']);proposal=risk.propose(a,finding_ref=failed['evidence_ref'],
            boundary='CONTINUE_DESIGN',expires_at=expiry()).to_dict()
        event=self.human(risk.risk_request(self.runtime,proposal['proposal_ref'],'ACCEPT_RISK_AND_PROCEED'))
        ident=event['durable_decision']['decision_id']
        view=risk.acceptance_view(a,ident,boundary='CONTINUE_DESIGN',finding_ref=failed['evidence_ref']).to_dict()
        self.assertEqual(not fixture,view['progression_permitted'],view)
        self.record.update(risk_proposal=proposal,risk_event=event,risk_view=view)
        return a,failed['evidence_ref'],proposal,ident

    def parity(self,entry,scenario):
        allowed=scenario in {'clear','closed','unrelated','risk'}
        self.record.update(scenario=scenario,entry=entry)
        if scenario=='p1':self.failure()
        elif scenario=='clear':self.pass_validation()
        elif scenario=='closed':self.close_p1()
        elif scenario=='unrelated':
            self.failure();i=self.fx.implementation()
            i.write_text('production','app.txt','separate current artifact',decision_need=local_need())
            produced=i.emit('IMPLEMENTATION_EVIDENCE','New exact subject')
            self.v=i.handoff('VALIDATION',evidence_refs=[produced]);self.pass_validation()
        elif scenario in {'risk','fixture','stale'}:
            self.accept_risk(scenario=='fixture')
            if scenario=='stale':
                self.assert_submission(self.submit('ADAPTER'),True)
                # Replaying the previous Formal context after V3 -> V4 is stale.
                self.record["stale_acceptance_candidate"]=self.fx.s.candidate
        elif scenario=='invalid':
            result=self.pass_validation();Path(result['evidence_ref']['ref']).write_text('{}')
        elif scenario=='scope':self.close_p1(incomplete=True)
        elif scenario=='unknown':
            request=self.request();self.v.validate(request,self.provider({'runner_status':'INTERRUPTED'}));self.env(2,'UNKNOWN')
            result=self.v.validate(request,self.provider()).to_dict();self.assertFalse(result['validation_started'])
            self.record['unknown']=result
        else:raise AssertionError(scenario)
        self.assert_submission(self.submit(entry),allowed)
        if scenario=='risk':
            finding=read_record(self.record['validations'][0]['evidence_ref'])
            issues=current_issue_view(self.root/'evidence',current_subject=finding['subject']).to_dict()
            self.assertTrue(issues['current_open']);self.assertFalse(issues['current_closed'])
            self.assertEqual('NEEDS_CORRECTIVE',finding['payload']['unified_outcome']['outcome_code'])
            self.record['risk_did_not_close_finding']=issues

    def test_u_formal_owner_rechecks_late_p1(self):
        publish=self.delayed_p1();original=self.runtime.apply_human_decision
        def arriving(evidence):
            publish();return original(evidence)
        with patch.object(self.runtime,'apply_human_decision',side_effect=arriving):
            row=self.submit('ADAPTER')
        self.assert_submission(row,False)
        self.assertIn('E2_',row['error'])
        receipts=[json.loads(p.read_text()) for p in self.runtime.human_decision_port.root.joinpath('receipts').glob('*.json')]
        self.assertTrue(any(r.get('status')=='EVIDENCE_ISSUED' and r.get('progression',{}).get('committed') is False for r in receipts))

    def test_u_committer_no_session_reads_late_p1(self):
        publish=self.delayed_p1();original=CandidateCommitter.commit;calls=[]
        def commit(owner,*args,**kwargs):
            from aipe_vnext_m2.production.execution_admission import _ACTIVE
            self.assertIsNone(_ACTIVE.get())
            calls.append('CandidateCommitter.commit')
            publish()
            return original(owner,*args,**kwargs)
        with patch.object(CandidateCommitter,'commit',commit):row=self.submit('ADAPTER')
        self.assertTrue(calls);self.record['final_owner_calls']=calls
        self.assert_submission(row,False)
        self.assertIn('NON_WAIVABLE',row['error'])

    def commit_race(self,change):
        original=CandidateCommitter.commit;calls=[]
        def commit(owner,*args,**kwargs):
            calls.append('commit');change(owner);return original(owner,*args,**kwargs)
        with patch.object(CandidateCommitter,'commit',commit):row=self.submit('ADAPTER')
        self.assertEqual(['commit'],calls);return row

    def test_u_commit_gate_reopened(self):
        self.pass_validation()
        def reopen(owner):
            gate=self.runtime.dispatcher.human_gates.load('HG-Q1')
            self.assertEqual('CLOSED',gate['status'])
            changed=self.runtime.manager.create(self.runtime._context('HG-Q1_OPEN'),gate_id='HG-Q1',
                gate_type=gate['gate_type'],reason=gate['reason'],resume_node=gate['resume_node'],
                card=gate['card'],allowed_decisions=tuple(gate['allowed_decisions']),candidate_hashes=gate['candidate_hashes'])
            self.record['reopened_gate']=changed;self.assertEqual('OPEN',changed['status'])
        row=self.commit_race(reopen);self.assert_submission(row,False)
        self.assertIn('E2_FORMAL_GATE_TRANSITION_STALE',row['error'])

    def test_u_commit_acceptance_expired(self):
        from datetime import datetime,timedelta
        self.accept_risk();original=CandidateCommitter.commit
        # Advance only the clock used by the existing acceptance expiry owner.
        class Future(datetime):
            @classmethod
            def now(cls,tz=None):return datetime.now(tz)+timedelta(days=2)
        def commit(owner,*args,**kwargs):
            with patch.object(risk,'datetime',Future):return original(owner,*args,**kwargs)
        with patch.object(CandidateCommitter,'commit',commit):row=self.submit('ADAPTER')
        self.assert_submission(row,False);self.assertIn('RISK_ACCEPTANCE_REQUIRED_OR_STALE',row['error'])
        self.record['race']='Actual expiry computation after fresh upstream permission; clock advanced at commit'

    def test_u_commit_invalidated_evidence(self):
        passed=self.pass_validation()
        row=self.commit_race(lambda owner:Path(passed['evidence_ref']['ref']).write_text('{}'))
        self.assert_submission(row,False);self.assertIn('E2_INVALID_EVIDENCE',row['error'])

    def test_u_commit_candidate_drift(self):
        self.pass_validation();repository=self.runtime.repository
        current=self.fx.s.candidate
        pointer=repository._candidate_dir(current['candidate_id'])/'current.json'
        original=pointer.read_bytes();commit=CandidateCommitter.commit;denial=[]
        def changed(owner,*args,**kwargs):
            # Concurrent storage fault: point to a genuine earlier committed version.
            # No forged candidate, guardrail verdict, issue count or policy result.
            pointer.write_text(json.dumps({'candidate_id':current['candidate_id'],'candidate_version':current['candidate_version']-1}))
            try:return commit(owner,*args,**kwargs)
            except Exception as exc:denial.append(str(exc));raise
            finally:pointer.write_bytes(original)
        with patch.object(CandidateCommitter,'commit',changed):row=self.submit('ADAPTER')
        self.assert_submission(row,False);self.assertTrue(denial)
        self.record['candidate_drift_denial']=denial
        self.assertFalse(repository._version_dir(current['candidate_id'],current['candidate_version']+1).exists())

    def test_u_full_normal_chain_then_formal_and_session(self):
        def checkpoint(phase):
            self.record.setdefault('phases',[]).append(phase)
            destination=os.environ.get('E2_ENTRY_EVIDENCE_DIR')
            if destination:
                folder=Path(destination)/self._testMethodName;folder.mkdir(parents=True,exist_ok=True)
                (folder/'progress.json').write_text(json.dumps({'phases':self.record['phases']})+'\n')
        checkpoint('HUMAN_CORRECTIVE_INDEPENDENT_AUDIT_CHAIN_STARTED')
        FinalExitTests.test_02_human_resolution_independent_closure_final_session(self)
        self.record['initial_integrated_chain']=self.integration_evidence
        checkpoint('INITIAL_CHAIN_AND_SESSION_PASS')
        # Re-enter at the current candidate via the existing Requirement owner.
        # Preserve corrected product bytes and historical closure evidence.
        def validate_current():
            previous=self.fx.protected
            self.fx.protected=self.root/('approved-v'+str(self.fx.s.candidate['candidate_version']))
            self.fx.protected.mkdir()
            shutil.copyfile(previous/'spec.md',self.fx.protected/'spec.md')
            i=self.fx.implementation();ref=i.emit('IMPLEMENTATION_EVIDENCE','Current candidate same corrected implementation')
            self.v=i.handoff('VALIDATION',evidence_refs=[ref]);self.pass_validation()
        validate_current()
        row=self.submit('ADAPTER');self.assert_submission(row,True)
        checkpoint('LATER_FORMAL_ACCEPT_AND_CANDIDATE_COMMIT_PASS')
        validate_current()
        checkpoint('FINAL_SESSION_PROGRESSION_STARTED')
        progress=self.advance();self.assertIsNone(progress['error'],progress);self.assertTrue(progress['calls'])
        self.record['final_session']=progress
        checkpoint('FINAL_SESSION_PROGRESSION_PASS')
        self.assertFalse(risk.governance_decisions(self.runtime))

    def test_u_committer_missing_live_runtime_fails_closed(self):
        self.pass_validation()
        def detach(owner):
            self.assertIs(owner.repository,self.runtime.repository)
            del owner.repository._formal_runtime
        row=self.commit_race(detach)
        self.assert_submission(row,False);self.assertIn('E2_FINAL_LIVE_RUNTIME_REQUIRED',row['error'])

    def test_u_restrictive_revision_kept_when_host_admission_denied(self):
        self.failure();calls=[]
        class Host:
            def assess_support(self,request):calls.append(request);raise AssertionError('BLOCKED_HOST_MUST_NOT_RUN')
        self.runtime._prototype_meaning_host=Host()
        record=self.runtime._record_prototype_revision('Change the approved product rule.',source='SYNTHETIC_RESTRICTIVE_PROBE')
        self.assertFalse(calls);self.assertIn(record,self.runtime._lifecycle['prototype_revisions'])
        self.assertEqual('HG-Q3',record['semantic_assessment']['required_gate'])
        self.assertFalse(self.runtime._lifecycle.get('meaning_assessments'))
        self.record['restrictive_revision']=record

    def delayed_p1(self):
        # Delay visibility of real, sealed owner evidence; do not invent a P1 count
        # or replace any admission owner. This is a publication-race injection.
        result=self.v.validate(self.request(severity='P1',finding='late-p1'),self.provider(observation(2,1))).to_dict()
        path=Path(result['evidence_ref']['ref']);staged=self.root/'delayed-p1.json'
        path.rename(staged);self.pass_validation()
        self.record['late_publication']=result
        return lambda:staged.rename(path)


for _entry in ('SESSION','ADAPTER','PORT'):
    for _scenario in ('p1','clear','closed','unrelated','risk','fixture','stale','invalid','scope','unknown'):
        def _test(self,entry=_entry,scenario=_scenario):self.parity(entry,scenario)
        setattr(UniversalAdmissionTests,'test_u_'+_entry.lower()+'_'+_scenario,_test)
