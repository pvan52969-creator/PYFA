"""Bounded persisted-owner reads. No runtime construction or execution authority."""
import hashlib
import json
from pathlib import Path

from .gates.contracts import canonical_hash
from .inspection.runtime import _Inspection
from .product.store import CandidateRepository
from .kernel.protected_paths import PathWritePolicy
from .interaction import state

ROOTS = ('human-decisions', 'candidate-repository', 'formal-gate-runtime',
         'accepted-decisions', 'canonical-product')


def _inventory(root, extra=()):
    result = {}; size = 0
    for base in [root/n for n in ROOTS] + list(extra):
        if not base.exists(): continue
        if base.is_symlink() or not base.resolve().is_relative_to(root):
            raise ValueError('RECOVERY_SOURCE_OUTSIDE_PROJECT')
        for p in sorted(base.rglob('*')):
            if p.is_symlink(): raise ValueError('RECOVERY_SYMLINK_UNSUPPORTED')
            if len(result) >= 4096: raise ValueError('RECOVERY_BOUNDED_INPUT_REQUIRED')
            if p.is_file():
                size += p.stat().st_size
                if size > 16_000_000: raise ValueError('RECOVERY_BOUNDED_INPUT_REQUIRED')
                result[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
            elif p.is_dir(): result[str(p.relative_to(root))] = 'DIRECTORY'
    return result


def recover_project(project_root, *, scope='CONTINUE_DESIGN'):
    root = Path(project_root).resolve()
    result = {k: 'UNKNOWN' for k in ('current_objective','current_candidate','current_stage',
              'current_gate','active_decisions','completed_stage','blockers')}
    result.update(execution_authorization=False, recovery_kind='PERSISTED_READ_ONLY',
                  missing=[], suggested_human_action='恢复已知来源；缺少 AIPE 状态时确认 bootstrap 范围。')
    raw = {'scope':scope, 'freshness':'UNKNOWN', 'execution_authorization':False,
           'unknowns':[{'kind':'AUTHORITY','scope':'EXECUTION_REENTRY',
                        'reason':'READ_ONLY_RECOVERY_DOES_NOT_RESTORE_LIVE_ADMISSION'}]}
    extra=[]
    try:
        before=_inventory(root)
        audit=_Inspection(root,'',None)
        session=audit.read('human-decisions/session.json')
        cid=session['candidate_id']
        if not isinstance(cid,str) or '/' in cid or '\\' in cid or cid in {'.','..'}:
            raise ValueError('UNSAFE_CANDIDATE_LOCATOR')
        if session['workspace'] != str(root): raise ValueError('SESSION_PROJECT_MISMATCH')
        repo=CandidateRepository(root/'candidate-repository',PathWritePolicy.create((root,),()),read_only=True)
        candidate=repo.read(cid)
        observed=repo.observe_recovery(cid)
        if observed['blockers']: raise ValueError('CANDIDATE_RECOVERY_REQUIRED')
        ref={k:candidate[k] for k in ('candidate_id','candidate_version','candidate_hash')}
        result.update(current_candidate=ref,current_objective={k:candidate[k] for k in ('intent','scope')})
        from .knowledge.checkpoints import AdvisoryCheckpointStore
        try:result['continuity']=AdvisoryCheckpointStore(root,cid).read_continuity_refs()
        except (ValueError,OSError,KeyError,TypeError) as exc:
            result['continuity']={'status':'INVALID_EVIDENCE','execution_authorization':False,
                'consumed_usage':'UNKNOWN','diagnostic':str(exc)}
        raw.update(candidate=ref,freshness='CURRENT_AT_READ')
        audit.candidate_id=cid
        # Resolve an existing binding only. Missing binding never prevents the
        # independent read-only Candidate owner from returning verified facts.
        from .governance.runtime_activation import resolve_active_production_quick_binding
        audit.binding=resolve_active_production_quick_binding()
        audit.binding_identity();audit.candidate(None);audit.session()
        transactions=audit.check('transactions',audit.human_transactions)
        if transactions is not None:
            accepted=audit.check('accepted_facts',audit.accepted)
            if audit.checks.get('accepted_facts')=='COMPLETE':
                result['completed_stage']={'accepted_facts':candidate['decisions'],
                                           'scope':'VERIFIED_HISTORY_NOT_CURRENT_PERMISSION'}
            audit.check('formal',audit.formal)
        audit.check('working',audit.working)
        audit.check('progress',audit.progress)
        if audit.checks.get('progress')=='COMPLETE':
            from aipe_vnext_m1.persistence import SnapshotStore
            snapshot=SnapshotStore(root/'formal-gate-runtime').load()
            if snapshot: result['current_stage']=snapshot['current_node']
            gates=[g for g in audit.identity.get('current_gates',[]) if g['status']=='OPEN']
            if audit.checks.get('formal')=='COMPLETE':
                packets=getattr(audit,'formal_state',{}).get('packets',{})
                if all(packets.get(g['gate_id'],{}).get('candidate_ref')==ref for g in gates):
                    result['current_gate']=gates
                    raw['gate']=gates
        # Current active-decision applicability needs the complete original
        # inspection; do not turn durable history into active Human authority.
        result['missing'].append('ACTIVE_HUMAN_DECISION_APPLICABILITY_REQUIRES_COMPLETE_OWNER_INSPECTION')
        working_path=root/'human-decisions/working.json'
        if audit.checks.get('working')=='COMPLETE' and working_path.is_file():
            working=audit.read(working_path)
            bindings=working.get('e2_role_bindings',{})
            from .inspection.current_issues import current_issue_view
            from .production.role_authority import _subject_files
            from .knowledge.learnings import project_identity
            issues=[]
            for binding in bindings.values():
                if binding.get('candidate_ref') != ref:
                    result['missing'].append('STALE_ROLE_SCOPE_BINDING')
                    continue
                roots=binding['roots']; evidence=audit.path(roots['evidence']); production=audit.path(roots['production'])
                extra.extend([evidence,production])
                issue_before=_inventory(root,extra)
                subject={'project_ref':project_identity(root,cid),'candidate_ref':ref,
                         'artifact_identity':canonical_hash(_subject_files(production))}
                issues.append(current_issue_view(evidence,current_subject=subject).to_dict())
                if _inventory(root,extra)!=issue_before:
                    raise ValueError('RECOVERY_SOURCE_CHANGED_DURING_READ')
            if issues: result['blockers']=issues
        result['owner_checks']=audit.checks
        result['missing'].extend(d['code'] for d in audit.diagnostics)
        raw['stage']=result['current_stage']
        if _inventory(root)!=before: raise ValueError('RECOVERY_SOURCE_CHANGED_DURING_READ')
        result['source_identity']=canonical_hash(_inventory(root,extra))
    except Exception as exc:
        # Diagnostic boundary only; never fall back to constructing a runtime.
        result['missing'].append(type(exc).__name__+':'+str(exc))
        if 'CHANGED_DURING_READ' in str(exc):
            for key in ('current_candidate','current_objective','current_stage','current_gate','blockers'):
                result[key]='UNKNOWN'
            raw['freshness']='UNKNOWN'
    result['view']=state.project(raw)
    result['next_action']=result['view']['level1']['next_action_code']
    result['unknown_fields']=[k for k,v in result.items() if v=='UNKNOWN']
    return result
