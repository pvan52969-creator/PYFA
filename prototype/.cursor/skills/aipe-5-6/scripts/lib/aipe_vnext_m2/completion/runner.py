"""Runtime-owned completion commit around the existing R1/R2 transaction."""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence
from pathlib import Path
import json
import sqlite3
from types import SimpleNamespace
from copy import deepcopy

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.product.committer import CandidateCommitter
from aipe_vnext_m2.product.store import CandidateRepository

from .contracts import CompletionAuthorizationFact, candidate_ref, validate_completion_entry


class ProductCompletionRunner:
    def __init__(
        self, repository: CandidateRepository, *, repository_binding: Optional[Any] = None,
        production_binding_hash: Optional[str] = None,
    ) -> None:
        self.repository = repository
        self.repository_binding = repository_binding
        self.production_binding_hash = production_binding_hash
        self.committer = CandidateCommitter(
            repository,
            repository_binding,
            allow_test_repository_binding=repository_binding is not None,
        )

    def complete(
        self,
        delta: Mapping[str, Any],
        guardrail_verdict: Mapping[str, Any],
        authority_snapshot: Mapping[str, Any],
        *,
        completion_authorized: Optional[bool] = None,
        completion_authorization: Optional[CompletionAuthorizationFact] = None,
        accepted_decisions: Sequence[Mapping[str, Any]],
        active_execution_binding: Mapping[str, Any],
        authority_evaluation_binding: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        base = self.repository.read(str(delta["base_candidate_id"]))
        base, validated_delta, binding = validate_completion_entry(
            base,
            delta,
            completion_authorized=completion_authorized,
            completion_authorization=completion_authorization,
            accepted_decisions=accepted_decisions,
            active_execution_binding=active_execution_binding,
            production_binding_hash=self.production_binding_hash,
            require_canonical_authorization=(
                self.repository_binding is not None
                and self.repository_binding.trust_domain == "PRODUCTION_RUNTIME"
            ),
        )
        receipt = self.committer.commit(
            validated_delta,
            guardrail_verdict,
            authority_snapshot,
            authority_evaluation_binding,
        )
        completed = self.repository.read(base["candidate_id"])
        if completed["maturity"] != "FULL_PRODUCT_CANDIDATE":
            raise RuntimeError("COMPLETION_TRANSACTION_DID_NOT_PROMOTE_CANDIDATE")
        value = {
            "schema_version": "AIPE_M2_COMPLETION_RUN_RECEIPT_V1",
            "authority_class": "GOVERNANCE_EXECUTION_EVIDENCE",
            "activation_state": "NOT_ACTIVE",
            "base_candidate_ref": candidate_ref(base),
            "completed_candidate_ref": candidate_ref(completed),
            "delta_id": validated_delta["delta_id"],
            "delta_hash": validated_delta["delta_hash"],
            "candidate_commit_receipt_hash": receipt["receipt_hash"],
            "guardrail_verdict_ref": guardrail_verdict["verdict_ref"],
            "active_execution_binding_id": binding["binding_id"],
            "active_execution_binding_hash": binding["binding_hash"],
            "completion_authorized": True,
            "completion_authorization_fact_hash": (
                completion_authorization.fact_hash if completion_authorization is not None else None
            ),
        }
        value["completion_receipt_hash"] = canonical_hash(value)
        return value

    def _q2_evidence_inputs(self, candidate_id, production_binding):
        """Resolve persisted authority and exact terminal inputs without issuance."""
        from aipe_vnext_m2.governance.runtime_activation import validate_production_quick_binding
        from aipe_vnext_m2.governance.repository_bootstrap import repository_identity
        from aipe_vnext_m2.production.q2_effect import Q2EffectOwner, session_scope, operation_identity
        from aipe_vnext_m2.production.host_contract import dispatch_host_response, HOST_CONTRACT_VERSION, HOST_OUTPUT_CONTRACT
        from aipe_vnext_m2.gates.transaction_completeness import inspect_persisted_formal_boundaries
        from aipe_vnext_m1.persistence import HumanResponseStore, HumanGateCommitStore
        from .contracts import execution_binding
        repo = self.repository
        require = repo._require
        binding = validate_production_quick_binding(production_binding)
        workspace = repo.root.parent
        session = repo._read_json(workspace / 'human-decisions/session.json')
        require(session['candidate_id'] == candidate_id, 'EVIDENCE_SESSION_CANDIDATE_MISMATCH')
        scope = session_scope(workspace, repo, binding, session)
        owner = Q2EffectOwner(workspace, scope)
        current = repo.read(candidate_id)
        require(current['maturity'] == 'FULL_PRODUCT_CANDIDATE', 'EVIDENCE_REQUIRES_COMMITTED_COMPLETION')
        observation = repo.observe_recovery(candidate_id)
        require(not observation['blockers'] and not observation['pending'], 'EVIDENCE_CANDIDATE_RECOVERY_REQUIRED')
        version = current['candidate_version']
        closure = repo._validate_recovery_closure(candidate_id, version, repo._version_dir(candidate_id, version))
        delta = closure['delta']
        require(delta['producer_identity'] == 'AGENT_LED_PRODUCT_COMPLETION', 'EVIDENCE_NOT_Q2_COMPLETION_COMMIT')
        base = repo.read(candidate_id, version - 1)
        require(base['maturity'] == 'DIRECTION_ACCEPTED' and delta.get('maturity_transition') == {
            'from': 'DIRECTION_ACCEPTED', 'to': 'FULL_PRODUCT_CANDIDATE', 'authorization': 'FORMAL_COMPLETION_RECEIPT'}, 'EVIDENCE_COMPLETION_TRANSITION_MISMATCH')
        view = SimpleNamespace(repository=repo, candidate_id=candidate_id, production_binding=binding,
            human_decision_port=SimpleNamespace(root=workspace / 'human-decisions', _session=lambda: session['product_session_id']),
            dispatcher=SimpleNamespace(human_responses=HumanResponseStore(workspace / 'formal-gate-runtime'),
                                       human_gate_commits=HumanGateCommitStore(workspace / 'formal-gate-runtime')))
        matches = []
        for path, boundary in inspect_persisted_formal_boundaries(view):
            if boundary['context']['gate_id'] == 'HG-Q2' and boundary['outcome'] == 'ACCEPT':
                receipt = repo._read_json(path)
                identity = operation_identity(scope, receipt, boundary)
                if identity['candidate_ref'] == candidate_ref(base):
                    matches.append((receipt, identity, str(path)))
        require(len(matches) == 1, 'EVIDENCE_Q2_AUTHORITY_MISSING_OR_AMBIGUOUS')
        q2, identity, authority_path = matches[0]
        record, _, support_identity = repo._validate_q2_support(closure)
        require(all(support_identity.get(k) == v for k, v in identity.items() if k != 'operation_type'), 'EVIDENCE_SUPPORT_Q2_MISMATCH')
        effects = owner.observe_pipeline(identity)
        synthesis = effects['Q2_SYNTHESIS']
        support = effects['Q2_SUPPORT_ASSESSMENT']
        for effect in (synthesis, support):
            require(effect['effect_state'] == 'COMPLETED_SUCCESS' and effect.get('compatibility_status') == 'COMPATIBLE', 'EVIDENCE_EFFECT_UNVERIFIED')
        require(support['result_ref'] == record['q2_effect_ref'], 'EVIDENCE_SUPPORT_EFFECT_MISMATCH')
        request = owner.read_request(synthesis['identity'])
        result = synthesis['outcome']['result']
        proposal, normalized = dispatch_host_response(result['response'], expected_contract_version=HOST_CONTRACT_VERSION, stage='PRODUCT_COMPLETION')
        require(canonical_hash((proposal, normalized)) == result['normalized_hash'], 'EVIDENCE_SYNTHESIS_NORMALIZATION_MISMATCH')
        require(record['request']['proposal'] == proposal and record['request']['product_context'] == request['goal']['product_context'], 'EVIDENCE_SYNTHESIS_SUPPORT_MISMATCH')
        run_prefix = 'PRODUCT_COMPLETION::'
        require(delta['delta_id'].startswith(run_prefix), 'EVIDENCE_RUN_ID_MISSING')
        run_id = delta['delta_id'][len(run_prefix):]
        output = {'schema_version': 'AIPE_M2_AGENT_PRODUCT_COMPLETION_OUTPUT_V1', 'run_id': run_id,
                  'candidate_ref': candidate_ref(base), 'proposal': proposal, 'host_output_contract': HOST_OUTPUT_CONTRACT,
                  'host_request_hash': request['request_hash'], 'normalization': normalized}
        output['output_hash'] = canonical_hash(output)
        require({'ref_id': 'AGENT_OUTPUT::' + output['output_hash'], 'ref_type': 'AGENT_OUTPUT'} in delta['trace_refs'], 'EVIDENCE_OUTPUT_LINEAGE_MISMATCH')
        human = q2['canonical_human_evidence']
        accepted = q2['result']['accepted_decision']
        fact = {'schema_version': 'AIPE_M2_COMPLETION_AUTHORIZATION_FACT_V1',
                'fact_id': 'COMPLETION_AUTHORIZED::' + human['evidence_id'],
                'issuer': 'CANONICAL_FORMAL_HG_Q2_RUNTIME', 'gate_id': 'HG-Q2', 'outcome': 'COMPLETION_AUTHORIZED',
                'authorized_candidate_ref': candidate_ref(base), 'q2_human_evidence_hash': human['evidence_hash'],
                'accepted_decision_id': accepted['decision_id'], 'accepted_decision_hash': accepted['decision_hash'],
                'production_binding_hash': binding.binding_hash}
        fact_hash = canonical_hash(fact)
        require({'ref_id': fact['fact_id'], 'ref_type': 'GATE_EVIDENCE'} in delta['trace_refs'], 'EVIDENCE_AUTHORITY_LINEAGE_MISMATCH')
        require(any(f.get('fact_id') == fact['fact_id'] and f.get('authority_ref') == fact_hash and
                    f.get('subject_ref') == delta['delta_id'] for f in record['request']['authority_snapshot']['facts']), 'EVIDENCE_AUTHORIZATION_HASH_MISMATCH')
        decisions = [{'decision_item_id': d['ref_id'], 'decision_semantic_hash': d['sha256']}
                     for d in base['decisions'] if d['ref_type'] == 'ACCEPTED_DECISION']
        execution = execution_binding(binding_id='PRODUCTION_QUICK::' + binding.binding_id + '::COMPLETION',
            candidate=base, decisions=decisions, repository_identity=repository_identity(repo)[2],
            lineage_identity=f"{candidate_id}@{base['candidate_version']}#{base['candidate_hash']}")
        commit = closure['receipt']
        require(commit['shadow_execution_id'] == binding.binding_id, 'EVIDENCE_EXECUTION_BINDING_MISMATCH')
        receipt = {'schema_version': 'AIPE_M2_COMPLETION_RUN_RECEIPT_V1', 'authority_class': 'GOVERNANCE_EXECUTION_EVIDENCE',
                   'activation_state': 'NOT_ACTIVE', 'base_candidate_ref': candidate_ref(base),
                   'completed_candidate_ref': candidate_ref(current), 'delta_id': delta['delta_id'], 'delta_hash': delta['delta_hash'],
                   'candidate_commit_receipt_hash': commit['receipt_hash'], 'guardrail_verdict_ref': commit['guardrail_verdict_ref'],
                   'active_execution_binding_id': execution['binding_id'], 'active_execution_binding_hash': execution['binding_hash'],
                   'completion_authorized': True, 'completion_authorization_fact_hash': fact_hash}
        receipt['completion_receipt_hash'] = canonical_hash(receipt)
        return {'output': output, 'receipt': receipt, 'authority_ref': authority_path,
                'effect_refs': [synthesis['result_ref'], support['result_ref']],
                'task_id': identity['task_id'], 'product_session_id': identity['product_session_id']}

    def observe_q2_completion_evidence(self, candidate_id, production_binding):
        result = {'state': 'BLOCKED', 'integrity': 'UNVERIFIED', 'freshness': 'OBSERVATION_ONLY',
                  'refs': [], 'diagnostics': [], 'blockers': [], 'host_invocations': 0}
        try:
            expected = self._q2_evidence_inputs(candidate_id, production_binding)
            missing = []
            for name, key in [('product-completion.json', 'output'), ('completion-receipt.json', 'receipt')]:
                path = self.repository.root.parent / 'agent-output' / name
                result['refs'].append(str(path))
                if path.exists():
                    self.repository._require(self.repository._read_json(path) == expected[key], 'EXISTING_COMPLETION_EVIDENCE_MISMATCH:' + name)
                else:
                    missing.append(name)
            result.update(state='RECONSTRUCTABLE' if missing else 'ALREADY_COMPLETE', integrity='VERIFIED',
                          missing=missing, expected=expected,
                          authoritative_refs={'q2_receipt': expected['authority_ref'], 'effects': expected['effect_refs'],
                              'candidate': expected['receipt']['completed_candidate_ref'],
                              'candidate_commit_receipt_hash': expected['receipt']['candidate_commit_receipt_hash'],
                              'completion_receipt_hash': expected['receipt']['completion_receipt_hash'],
                              'task_id': expected['task_id'], 'product_session_id': expected['product_session_id']})
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, sqlite3.Error) as exc:
            result['blockers'].append(str(exc))
            result['diagnostics'].append(str(exc))
        return result

    def reconstruct_q2_completion_evidence(self, candidate_id, production_binding):
        """Fill only missing derived artifacts under the original repository lock."""
        with self.repository.exclusive():
            observation = self.observe_q2_completion_evidence(candidate_id, production_binding)
            if observation['state'] in {'BLOCKED', 'ALREADY_COMPLETE'}:
                return observation
            expected = observation['expected']
            # Re-read every authoritative input before the first write.
            self.repository._require(self._q2_evidence_inputs(candidate_id, production_binding) == expected,
                                     'COMPLETION_INPUTS_CHANGED')
            for name, key in [('product-completion.json', 'output'), ('completion-receipt.json', 'receipt')]:
                if name in observation['missing']:
                    path = self.repository.root.parent / 'agent-output' / name
                    self.repository._require(not path.exists(), 'COMPLETION_EVIDENCE_RACE')
                    self.repository._write_json(path, expected[key])
            result = self.observe_q2_completion_evidence(candidate_id, production_binding)
            self.repository._require(result['state'] == 'ALREADY_COMPLETE', 'COMPLETION_RECONSTRUCTION_UNVERIFIED')
            result['state'] = 'RECOVERED'
            return result
