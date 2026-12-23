from __future__ import annotations
from tests.m2.authority_lifecycle_fixtures import binding_for

import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from aipe_vnext_m2.completion import (
    CanonicalBaselineRepository,
    Q3ReviewPacketBuilder,
    make_q3_shadow_decision,
)
from aipe_vnext_m2.convergence import (
    ConvergenceModeRejected,
    dispatch_convergence,
    issue_convergence_context,
)
from aipe_vnext_m2.gates import GateReviewConsumer, ShadowGateTransitionRepository
from aipe_vnext_m2.gates.transition import make_shadow_decision
from aipe_vnext_m2.normal import (
    NormalBoundaryRejected,
    NormalProductAuthoringService,
    build_agent_assistance_proposal,
)
from aipe_vnext_m2.product.errors import CandidateError
from tests.m2.product_fixtures import authorization_for
from tests.m2.r7_fixtures import candidate as gate_candidate, q1_context, q2_inputs
from tests.m2.r8_fixtures import (
    DECISIONS as R8_DECISIONS,
    binding as r8_binding,
    completion_authorization,
    projection,
    reconciliation,
    repository as r8_repository,
)
from tests.m2.r9_fixtures import DECISIONS, binding, delta_kwargs, proposal, repository


NOW = "2026-09-02T00:00:00+08:00"


class ModeTests(unittest.TestCase):
    def test_a1_a2_dispatches_quick_and_normal(self):
        quick = issue_convergence_context(
            context_id="R9_QUICK", mode="QUICK", assurance_profile="SAME_PROFILE",
            active_execution_binding_hash="1" * 64,
        )
        normal = issue_convergence_context(
            context_id="R9_NORMAL", mode="NORMAL", assurance_profile="SAME_PROFILE",
            active_execution_binding_hash="1" * 64,
        )
        self.assertEqual("QUICK", dispatch_convergence(quick, quick=lambda: "QUICK", normal=lambda: "NORMAL"))
        self.assertEqual("NORMAL", dispatch_convergence(normal, quick=lambda: "QUICK", normal=lambda: "NORMAL"))
        self.assertEqual(quick.assurance_profile, normal.assurance_profile)

    def test_a3_unknown_mode_rejects(self):
        with self.assertRaisesRegex(ConvergenceModeRejected, "UNKNOWN"):
            issue_convergence_context(
                context_id="BAD", mode="AUTONOMOUS", assurance_profile="SAME",
                active_execution_binding_hash="1" * 64,
            )

    def test_a4_caller_forged_context_rejects(self):
        issued = issue_convergence_context(
            context_id="R9", mode="NORMAL", assurance_profile="SAME",
            active_execution_binding_hash="1" * 64,
        )
        forged = replace(issued, assurance_profile="BYPASS")
        with self.assertRaisesRegex(ConvergenceModeRejected, "FORGED"):
            dispatch_convergence(forged, quick=lambda: None, normal=lambda: None)


class NormalProposalAndAdoptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="aipe-r9-normal-")
        self.repo, self.candidate = repository(Path(self.temp.name) / "candidate")
        self.service = NormalProductAuthoringService(self.repo, repository_binding=binding_for(self.repo))
        self.proposal = proposal(self.candidate)

    def tearDown(self):
        self.temp.cleanup()

    def adopt(self, indexes=(0,), delta_id="R9_HUMAN_ADOPTION"):
        return self.service.adopt(
            self.proposal,
            adoption_id="R9_ADOPTION_BATCH",
            selected_change_indexes=indexes,
            delta_kwargs=delta_kwargs(delta_id),
        )

    def test_b2_b3_f1_agent_suggestion_is_non_authoritative_and_zero_effect(self):
        self.assertEqual("NON_AUTHORITATIVE_AGENT_ASSISTANCE", self.proposal["authority_class"])
        self.assertEqual({
            "candidate_mutated": False,
            "accepted_decision_created": False,
            "maturity_advanced": False,
            "canonicalized": False,
        }, self.proposal["effects"])
        self.assertEqual(self.candidate, self.repo.read(self.candidate["candidate_id"]))

    def test_b4_c3_partial_batch_adoption_creates_human_owned_delta_only(self):
        adoption = self.adopt((0, 1))
        delta = adoption["human_owned_delta"]
        self.assertEqual("NORMAL_HUMAN_PRODUCT_AUTHOR", delta["producer_identity"])
        self.assertEqual([2], adoption["unadopted_change_indexes"])
        self.assertEqual(2, len(delta["additions"]))
        self.assertNotIn("OPTIONAL_VISUAL_STYLE", str(delta))

    def test_e2_stale_agent_proposal_rejects(self):
        direct_change = deepcopy(self.proposal["suggested_changes"][0])
        direct_change.pop("operation")
        direct = self.service.human_delta(
            self.candidate,
            changes={"additions": [direct_change]},
            **delta_kwargs("R9_DIRECT_HUMAN"),
        )
        verdict, snapshot = authorization_for(self.candidate, direct)
        self.service.commit(
            direct, verdict, snapshot, accepted_decisions=DECISIONS,
            active_execution_binding=binding(self.candidate),
        )
        with self.assertRaisesRegex(NormalBoundaryRejected, "STALE_AGENT_PROPOSAL"):
            self.adopt()

    def test_e4_tampered_proposal_id_or_content_rejects(self):
        self.adopt()
        changed = build_agent_assistance_proposal(
            self.candidate,
            proposal_id=self.proposal["proposal_id"],
            suggested_changes=self.proposal["suggested_changes"][:1],
            rationale="changed",
        )
        with self.assertRaisesRegex(NormalBoundaryRejected, "PROPOSAL_ID_TAMPERED"):
            self.service.adopt(
                changed, adoption_id="OTHER", selected_change_indexes=[0],
                delta_kwargs=delta_kwargs("OTHER_DELTA"),
            )

    def test_f2_agent_cannot_create_accepted_decision(self):
        with self.assertRaisesRegex(NormalBoundaryRejected, "AUTHORITY_ESCALATION"):
            build_agent_assistance_proposal(
                self.candidate,
                proposal_id="BAD_AGENT_PROPOSAL",
                suggested_changes=[{"operation": "additions", "collection": "pages", "accepted_decisions": []}],
                rationale="forbidden",
            )

    def test_d3_f3_r2_guardrail_still_blocks_human_adoption(self):
        delta = self.adopt()["human_owned_delta"]
        verdict, snapshot = authorization_for(self.candidate, delta, verdict="CONFLICT")
        with self.assertRaises(CandidateError):
            self.service.commit(
                delta, verdict, snapshot, accepted_decisions=DECISIONS,
                active_execution_binding=binding(self.candidate),
            )

    def test_e1_stale_human_delta_rejects(self):
        first = self.adopt()["human_owned_delta"]
        verdict, snapshot = authorization_for(self.candidate, first)
        self.service.commit(
            first, verdict, snapshot, accepted_decisions=DECISIONS,
            active_execution_binding=binding(self.candidate),
        )
        second = self.service.human_delta(
            self.candidate,
            changes={"additions": [], "modifications": [], "removals": []},
            **delta_kwargs("R9_STALE_HUMAN"),
        )
        verdict2, snapshot2 = authorization_for(self.candidate, second)
        with self.assertRaisesRegex(Exception, "STALE|BINDING"):
            self.service.commit(
                second, verdict2, snapshot2, accepted_decisions=DECISIONS,
                active_execution_binding=binding(self.candidate),
            )


class NormalGateTests(unittest.TestCase):
    def test_b1_b5_normal_q1_is_human_owned_and_accepts_shared_transition(self):
        subject = gate_candidate("FORMING")
        context = q1_context(subject)
        packet = GateReviewConsumer.q1(
            subject, trusted_evidence_context=context, mode="SYNTHETIC_SHADOW",
            convergence_mode="NORMAL",
            agent_assistance={"omissions": ["异常处理尚未明确"], "authority": "NON_AUTHORITATIVE"},
        )
        self.assertEqual("Human owns Product definition", packet["human_review"]["product_authorship"])
        decision = make_shadow_decision(packet, decision_id="R9_Q1", outcome="ACCEPT", decided_at=NOW)
        result = ShadowGateTransitionRepository(subject, trusted_evidence_context=context).apply(packet, decision)
        self.assertEqual("INTENT_ACCEPTED", result["candidate"]["maturity"])

    def test_c1_c5_normal_q2_partial_assistance_does_not_bulk_promote(self):
        subject = gate_candidate("INTENT_ACCEPTED")
        projection_value, projection_binding, prototype, recon, attention, context = q2_inputs(subject)
        packet = GateReviewConsumer.q2(
            subject, projection=projection_value, projection_binding=projection_binding,
            prototype_evidence=prototype, reconciliation=recon, attention_items=attention,
            trusted_evidence_context=context, mode="SYNTHETIC_SHADOW",
            convergence_mode="NORMAL",
            agent_assistance={"adopted": ["workflow"], "unadopted": ["visual_style"]},
        )
        decision = make_shadow_decision(packet, decision_id="R9_Q2", outcome="ACCEPT", decided_at=NOW)
        result = ShadowGateTransitionRepository(subject, trusted_evidence_context=context).apply(packet, decision)
        self.assertEqual("DIRECTION_ACCEPTED", result["candidate"]["maturity"])
        self.assertTrue(result["completion_authorized"])
        self.assertFalse(result["canonicalized"])
        self.assertNotIn("visual_style", result["candidate"])


class CompletionAndReconvergenceTests(unittest.TestCase):
    def test_d1_d2_d5_g1_g2_h1_normal_completion_uses_shared_q3_and_baseline(self):
        with tempfile.TemporaryDirectory(prefix="aipe-r9-completion-") as raw:
            repo, direction = r8_repository(Path(raw) / "candidate")
            service = NormalProductAuthoringService(repo, repository_binding=binding_for(repo))
            completion_proposal = build_agent_assistance_proposal(
                direction,
                proposal_id="R9_COMPLETION_PROPOSAL",
                suggested_changes=[
                    {"operation": "additions", "collection": "pages", "entity": {"page_id": "APPLICATION_WORKSPACE", "human_label": "申请工作台", "aliases": [], "source_refs": []}},
                    {"operation": "additions", "collection": "workflows", "entity": {"workflow_id": "APPLICATION_REVIEW", "human_label": "申请评审流程", "aliases": [], "source_refs": []}},
                    {"operation": "additions", "collection": "exceptions", "entity": {"exception_id": "REVIEW_RETURNED", "human_label": "退回处理", "aliases": [], "source_refs": []}},
                ],
                omission_analysis=["缺少完整异常行为"], rationale="whole-product assistance only",
            )
            self.assertEqual(direction, repo.read(direction["candidate_id"]))
            adoption = service.adopt(
                completion_proposal, adoption_id="R9_COMPLETION_ADOPTION",
                selected_change_indexes=[0, 1, 2],
                delta_kwargs=delta_kwargs("R9_HUMAN_COMPLETION", completion=True),
            )
            delta = adoption["human_owned_delta"]
            verdict, snapshot = completion_authorization(direction, delta)
            receipt = service.commit(
                delta, verdict, snapshot, completion_authorized=True,
                accepted_decisions=R8_DECISIONS,
                active_execution_binding=r8_binding(direction, "R9_NORMAL_COMPLETION"),
            )
            completed = repo.read(direction["candidate_id"])
            self.assertEqual("FULL_PRODUCT_CANDIDATE", completed["maturity"])
            self.assertEqual("NORMAL_HUMAN_PRODUCT_AUTHOR", delta["producer_identity"])
            q3_binding = r8_binding(completed, "R9_SHARED_Q3")
            packet = Q3ReviewPacketBuilder.build(
                completed, accepted_decisions=R8_DECISIONS, completion_receipt=receipt,
                active_execution_binding=q3_binding, human_projection=projection(),
                reconciliation=reconciliation(), packet_id="R9_SHARED_Q3_PACKET",
            )
            decision = make_q3_shadow_decision(
                packet, decision_id="R9_SYNTHETIC_Q3_ACCEPT", outcome="ACCEPT", decided_at=NOW,
            )
            result = CanonicalBaselineRepository(Path(raw) / "canonical").canonicalize(
                completed, packet, decision, accepted_decisions=R8_DECISIONS,
                active_execution_binding=q3_binding, completion_receipt=receipt, created_at=NOW,
            )
            baseline = result["baseline"]
            self.assertEqual("AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1", baseline["schema_version"])
            self.assertNotIn("convergence_mode", baseline)
            self.assertFalse(result["hg_d1_executed"])

    def test_d1_agent_completion_proposal_cannot_commit_directly(self):
        with tempfile.TemporaryDirectory(prefix="aipe-r9-no-auto-") as raw:
            repo, direction = r8_repository(Path(raw) / "candidate")
            service = NormalProductAuthoringService(repo, repository_binding=binding_for(repo))
            agent_delta = deepcopy(__import__("tests.m2.r8_fixtures", fromlist=["delta"]).delta(
                direction, "R9_AGENT_AUTO_COMMIT", target="FULL_PRODUCT_CANDIDATE"
            ))
            verdict, snapshot = completion_authorization(direction, agent_delta)
            with self.assertRaisesRegex(NormalBoundaryRejected, "HUMAN_OWNED"):
                service.commit(
                    agent_delta, verdict, snapshot, completion_authorized=True,
                    accepted_decisions=R8_DECISIONS,
                    active_execution_binding=r8_binding(direction),
                )


class ArchitectureExclusionTests(unittest.TestCase):
    def test_g3_h2_h3_no_normal_q3_baseline_or_delivery_fork(self):
        root = Path(__file__).resolve().parents[2]
        names = [path.name for path in (root / "contracts/schemas").iterdir()]
        self.assertFalse(any("NORMAL_Q3" in name or "NORMAL_CANONICAL" in name for name in names))
        graphs = [path.name for path in (root / "graphs").iterdir()]
        self.assertNotIn("AIPE_NORMAL_DELIVERY_GRAPH_V1.yaml", graphs)

    def test_i_quick_defaults_and_m1_exclusion(self):
        root = Path(__file__).resolve().parents[2]
        policy = (root / "policies/m2/r9-normal-convergence-policy-v1.yaml").read_text(encoding="utf-8")
        for forbidden in ("M1_EXPECTED_PAGE_SET", "M1_EXPECTED_ACTION_SET", "M1_PLACEMENT", "M1_PROTOTYPE_AUTHORITY"):
            self.assertIn(forbidden, policy)
        subject = gate_candidate("FORMING")
        packet = GateReviewConsumer.q1(
            subject, trusted_evidence_context=q1_context(subject), mode="SYNTHETIC_SHADOW"
        )
        self.assertEqual("QUICK", packet["trace_anchors"]["convergence_mode"])


if __name__ == "__main__":
    unittest.main()
