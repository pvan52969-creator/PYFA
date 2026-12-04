from __future__ import annotations
from tests.m2.authority_lifecycle_fixtures import binding_for

import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import jsonschema
import yaml

from aipe_vnext_m2.completion import (
    CanonicalBaselineRepository,
    CanonicalizationRejected,
    CompletionRejected,
    ProductCompletionRunner,
    Q3ReviewPacketBuilder,
    make_q3_shadow_decision,
)
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.product.errors import CandidateError
from tests.m2.r8_fixtures import (
    DECISIONS,
    binding,
    completion_authorization,
    delta,
    projection,
    reconciliation,
    repository,
)


NOW = "2026-09-02T00:00:00+08:00"
ROOT = Path(__file__).resolve().parents[2]


class R8Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo, self.direction = repository(self.root / "candidate")
        self.proposed = delta(self.direction, "R8_COMPLETE_PRODUCT", target="FULL_PRODUCT_CANDIDATE")
        self.verdict, self.snapshot = completion_authorization(self.direction, self.proposed)
        self.entry_binding = binding(self.direction, "ENTRY")

    def tearDown(self):
        self.tmp.cleanup()

    def complete(self):
        receipt = ProductCompletionRunner(self.repo, repository_binding=binding_for(self.repo)).complete(
            self.proposed,
            self.verdict,
            self.snapshot,
            completion_authorized=True,
            accepted_decisions=DECISIONS,
            active_execution_binding=self.entry_binding,
        )
        return self.repo.read(self.direction["candidate_id"]), receipt

    def packet(self, **overrides):
        completed, receipt = self.complete()
        values = {
            "accepted_decisions": DECISIONS,
            "completion_receipt": receipt,
            "active_execution_binding": binding(completed, "Q3"),
            "human_projection": projection(),
            "reconciliation": reconciliation(),
        }
        values.update(overrides)
        return completed, receipt, Q3ReviewPacketBuilder.build(completed, **values), values["active_execution_binding"]


class CompletionEntryAndAuthorityTests(R8Fixture):
    def test_a1_direction_and_authorized_allows_completion(self):
        completed, receipt = self.complete()
        self.assertEqual("FULL_PRODUCT_CANDIDATE", completed["maturity"])
        self.assertTrue(receipt["completion_authorized"])

    def test_a2_not_authorized_rejects(self):
        with self.assertRaisesRegex(CompletionRejected, "COMPLETION_NOT_AUTHORIZED"):
            ProductCompletionRunner(self.repo, repository_binding=binding_for(self.repo)).complete(
                self.proposed, self.verdict, self.snapshot, completion_authorized=False,
                accepted_decisions=DECISIONS, active_execution_binding=self.entry_binding,
            )

    def test_a3_a4_wrong_maturity_rejects(self):
        for maturity in ("FORMING", "INTENT_ACCEPTED"):
            candidate = deepcopy(self.direction)
            candidate["maturity"] = maturity
            candidate.pop("candidate_hash")
            candidate["candidate_hash"] = canonical_hash(candidate)
            with self.subTest(maturity=maturity), self.assertRaisesRegex(CompletionRejected, "COMPLETION_REQUIRES_DIRECTION_ACCEPTED"):
                from aipe_vnext_m2.completion.contracts import validate_completion_entry
                validate_completion_entry(
                    candidate, self.proposed, completion_authorized=True,
                    accepted_decisions=DECISIONS, active_execution_binding=binding(candidate, maturity),
                )

    def test_b2_accepted_decision_conflict_blocks(self):
        conflict = deepcopy(self.snapshot)
        for fact in conflict["facts"]:
            if fact["responsibility"] == "DECISION":
                fact["effect"] = "FORBID"
        conflict.pop("authority_snapshot_hash")
        conflict["authority_snapshot_hash"] = canonical_hash(conflict)
        from aipe_vnext_m2.governance import GuardrailEvaluator
        verdict = GuardrailEvaluator().evaluate(self.direction, self.proposed, conflict).to_dict()
        self.assertEqual("BLOCK", verdict["verdict"])
        with self.assertRaises(CandidateError):
            ProductCompletionRunner(self.repo, repository_binding=binding_for(self.repo)).complete(
                self.proposed, verdict, conflict, completion_authorized=True,
                accepted_decisions=DECISIONS, active_execution_binding=self.entry_binding,
            )
        self.assertEqual("DIRECTION_ACCEPTED", self.repo.read(self.direction["candidate_id"])["maturity"])

    def test_b3_b4_permission_and_data_scope_conflict_block(self):
        from aipe_vnext_m2.governance import GuardrailEvaluator, create_authority_snapshot
        for responsibility in ("PERMISSION", "DATA_SCOPE"):
            proposed = delta(self.direction, f"R8_{responsibility}_BLOCK", target="FULL_PRODUCT_CANDIDATE", claims=[
                {"responsibility": responsibility, "subject_ref": f"R8::{responsibility}", "value": "REQUESTED"}
            ])
            _, base_snapshot = completion_authorization(self.direction, proposed)
            facts = list(base_snapshot["facts"]) + [{
                "fact_id": f"FACT::R8::{responsibility}", "responsibility": responsibility,
                "subject_ref": f"R8::{responsibility}", "authority_ref": f"AUTH::R8::{responsibility}",
                "status": "ACTIVE", "effect": "ALLOW", "allowed_values": ["OTHER"],
            }]
            snapshot = create_authority_snapshot({
                "snapshot_id": f"R8_AUTH::{responsibility}", "snapshot_version": "1",
                "candidate_id": self.direction["candidate_id"], "candidate_version": self.direction["candidate_version"],
                "facts": facts,
            })
            verdict = GuardrailEvaluator().evaluate(self.direction, proposed, snapshot).to_dict()
            self.assertEqual("BLOCK", verdict["verdict"])

    def test_b5_prototype_variation_is_not_conflict(self):
        completed, receipt = self.complete()
        packet = Q3ReviewPacketBuilder.build(
            completed, accepted_decisions=DECISIONS, completion_receipt=receipt,
            active_execution_binding=binding(completed, "Q3"), human_projection=projection(),
            reconciliation=reconciliation(),
        )
        self.assertEqual("READY_FOR_REVIEW", packet["readiness"])

    def test_d1_d2_d3_review_inputs_are_not_product_authority(self):
        completed, receipt = self.complete()
        original_hash = completed["candidate_hash"]
        packet = Q3ReviewPacketBuilder.build(
            completed, accepted_decisions=DECISIONS, completion_receipt=receipt,
            active_execution_binding=binding(completed, "Q3"), human_projection=projection(),
            reconciliation=reconciliation(), unresolved_items=[{
                "item_id": "R5::ATTENTION", "classification": "WORKING_ASSUMPTION", "source": "R4_R5_R6"
            }],
        )
        self.assertEqual("DERIVED_NON_AUTHORITATIVE_VIEW", packet["authority_class"])
        self.assertEqual(original_hash, self.repo.read(completed["candidate_id"])["candidate_hash"])

    def test_d4_agent_cannot_invent_accepted_decision(self):
        bad = deepcopy(self.proposed)
        bad.pop("delta_hash")
        bad["decision_dependencies"].append({"ref_id": "INVENTED", "ref_type": "ACCEPTED_DECISION"})
        from aipe_vnext_m2.product.contracts import create_delta
        bad = create_delta(bad)
        with self.assertRaisesRegex(CompletionRejected, "ACCEPTED_DECISION_DEPENDENCIES_NOT_EXACT"):
            ProductCompletionRunner(self.repo, repository_binding=binding_for(self.repo)).complete(
                bad, self.verdict, self.snapshot, completion_authorized=True,
                accepted_decisions=DECISIONS, active_execution_binding=self.entry_binding,
            )

    def test_j1_to_j5_m1_generators_are_excluded(self):
        for token in ("expected_page_set", "expected_action_set", "placement_generator", "m1_prototype"):
            bad = deepcopy(self.proposed)
            bad.pop("delta_hash")
            bad["scope"][token] = ["X"]
            from aipe_vnext_m2.product.contracts import create_delta
            bad = create_delta(bad)
            with self.subTest(token=token), self.assertRaisesRegex(CompletionRejected, "M1_DETERMINISTIC"):
                ProductCompletionRunner(self.repo, repository_binding=binding_for(self.repo)).complete(
                    bad, self.verdict, self.snapshot, completion_authorized=True,
                    accepted_decisions=DECISIONS, active_execution_binding=self.entry_binding,
                )

    def test_c3_partial_transaction_failure_does_not_promote(self):
        def fail(point):
            if point == "after_candidate_replace":
                raise RuntimeError("synthetic transaction failure")
        isolated, direction = repository(self.root / "faulted")
        isolated.fault_injector = fail
        proposed = delta(direction, "R8_ATOMIC_FAILURE", target="FULL_PRODUCT_CANDIDATE")
        verdict, snapshot = completion_authorization(direction, proposed)
        with self.assertRaises(CandidateError):
            ProductCompletionRunner(isolated).complete(
                proposed, verdict, snapshot, completion_authorized=True,
                accepted_decisions=DECISIONS, active_execution_binding=binding(direction, "FAULT"),
            )
        self.assertEqual("DIRECTION_ACCEPTED", isolated.read(direction["candidate_id"])["maturity"])

    def test_r4_1_experimental_input_is_rejected(self):
        bad = deepcopy(self.proposed)
        bad.pop("delta_hash")
        bad["trace_refs"].append({"ref_id": "R4.1::FAILED_REVISION", "ref_type": "EXPERIMENTAL"})
        from aipe_vnext_m2.product.contracts import create_delta
        bad = create_delta(bad)
        with self.assertRaisesRegex(CompletionRejected, "R4_1_EXPERIMENTAL_INPUT_FORBIDDEN"):
            ProductCompletionRunner(self.repo, repository_binding=binding_for(self.repo)).complete(
                bad, self.verdict, self.snapshot, completion_authorized=True,
                accepted_decisions=DECISIONS, active_execution_binding=self.entry_binding,
            )


class Q3PacketTests(R8Fixture):
    def test_e1_ready_shared_packet_schema_and_chinese_review(self):
        _, _, packet, _ = self.packet()
        self.assertEqual("HG-Q3", packet["gate_id"])
        self.assertEqual("COMPLETE_PRODUCT_ACCEPTANCE", packet["review_purpose"])
        self.assertEqual("READY_FOR_REVIEW", packet["readiness"])
        schema = yaml.safe_load((ROOT / "contracts/schemas/AIPE_M2_GATE_REVIEW_PACKET_V1.yaml").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(packet)
        self.assertIn("完整产品", packet["human_review"]["decision_question"])

    def test_e2_direction_candidate_not_ready(self):
        fake_receipt = {"completed_candidate_ref": {k: self.direction[k] for k in ("candidate_id", "candidate_version", "candidate_hash")}, "completion_authorized": True, "completion_receipt_hash": "a" * 64}
        packet = Q3ReviewPacketBuilder.build(
            self.direction, accepted_decisions=DECISIONS, completion_receipt=fake_receipt,
            active_execution_binding=self.entry_binding, human_projection=projection(), reconciliation=reconciliation(),
        )
        self.assertIn("Q3_REQUIRES_FULL_PRODUCT_CANDIDATE", packet["blocking_reasons"])

    def test_e3_material_conflict_not_ready(self):
        _, _, packet, _ = self.packet(reconciliation=reconciliation(True))
        self.assertIn("MATERIAL_SEMANTIC_CONFLICT", packet["blocking_reasons"])

    def test_e4_material_requires_decision_not_ready(self):
        _, _, packet, _ = self.packet(unresolved_items=[{
            "item_id": "DECIDE::MAJOR", "classification": "REQUIRES_DECISION", "materiality": "MATERIAL"
        }])
        self.assertIn("UNRESOLVED_MATERIAL_REQUIRES_DECISION", packet["blocking_reasons"])

    def test_only_four_candidate_maturity_states_exist(self):
        schema = yaml.safe_load((ROOT / "contracts/schemas/AIPE_M2_PRODUCT_CANDIDATE_V1.yaml").read_text(encoding="utf-8"))
        self.assertEqual(
            ["FORMING", "INTENT_ACCEPTED", "DIRECTION_ACCEPTED", "FULL_PRODUCT_CANDIDATE"],
            schema["properties"]["maturity"]["enum"],
        )


class CanonicalizationTests(R8Fixture):
    def canonicalize(self):
        completed, receipt, packet, q3_binding = self.packet()
        decision = make_q3_shadow_decision(packet, decision_id="R8_Q3_ACCEPT", outcome="ACCEPT", decided_at=NOW)
        repo = CanonicalBaselineRepository(self.root / "canonical")
        result = repo.canonicalize(
            completed, packet, decision, accepted_decisions=DECISIONS,
            active_execution_binding=q3_binding, completion_receipt=receipt, created_at=NOW,
        )
        return completed, receipt, packet, q3_binding, decision, repo, result

    def test_f1_to_f5_valid_accept_creates_exact_baseline(self):
        completed, _, packet, q3_binding, decision, _, result = self.canonicalize()
        baseline = result["baseline"]
        self.assertEqual("CANONICALIZED", result["status"])
        self.assertEqual(completed["candidate_hash"], baseline["source_candidate_ref"]["candidate_hash"])
        self.assertEqual(packet["packet_hash"], baseline["hg_q3_review_packet_hash"])
        self.assertEqual(decision["decision_hash"], baseline["hg_q3_gate_decision_hash"])
        self.assertEqual(q3_binding["binding_hash"], baseline["active_execution_binding_hash"])
        self.assertFalse(result["hg_d1_executed"])

    def test_g_reject_does_not_canonicalize(self):
        completed, receipt, packet, q3_binding = self.packet()
        decision = make_q3_shadow_decision(packet, decision_id="R8_Q3_REJECT", outcome="REJECT", decided_at=NOW)
        repo = CanonicalBaselineRepository(self.root / "reject")
        with self.assertRaisesRegex(CanonicalizationRejected, "Q3_OUTCOME_DOES_NOT_CANONICALIZE"):
            repo.canonicalize(completed, packet, decision, accepted_decisions=DECISIONS, active_execution_binding=q3_binding, completion_receipt=receipt, created_at=NOW)
        self.assertEqual([], list(repo.baselines.iterdir()))

    def test_h1_duplicate_exact_accept_is_idempotent(self):
        completed, receipt, packet, q3_binding, decision, repo, _ = self.canonicalize()
        replay = repo.canonicalize(completed, packet, decision, accepted_decisions=DECISIONS, active_execution_binding=q3_binding, completion_receipt=receipt, created_at=NOW)
        self.assertEqual("DUPLICATE_NO_OP", replay["status"])
        self.assertEqual(1, len(list(repo.baselines.iterdir())))

    def test_h2_h3_tampered_decision_id_rejects(self):
        completed, receipt, packet, q3_binding, decision, repo, _ = self.canonicalize()
        for field, value in (("candidate_ref", {**decision["candidate_ref"], "candidate_hash": "0" * 64}), ("packet_hash", "0" * 64)):
            tampered = deepcopy(decision)
            tampered[field] = value
            tampered["decision_hash"] = canonical_hash({k: v for k, v in tampered.items() if k != "decision_hash"})
            with self.subTest(field=field), self.assertRaisesRegex(CanonicalizationRejected, "TAMPERED_REPLAY"):
                repo.canonicalize(completed, packet, tampered, accepted_decisions=DECISIONS, active_execution_binding=q3_binding, completion_receipt=receipt, created_at=NOW)

    def test_h4_old_packet_after_candidate_update_rejects(self):
        completed, receipt, packet, q3_binding = self.packet()
        changed = deepcopy(completed)
        changed["candidate_version"] += 1
        changed["parent_version"] = completed["candidate_version"]
        changed.pop("candidate_hash")
        changed["candidate_hash"] = canonical_hash(changed)
        decision = make_q3_shadow_decision(packet, decision_id="R8_Q3_STALE", outcome="ACCEPT", decided_at=NOW)
        with self.assertRaisesRegex(CompletionRejected, "ACTIVE_EXECUTION_CANDIDATE_STALE"):
            CanonicalBaselineRepository(self.root / "stale").canonicalize(changed, packet, decision, accepted_decisions=DECISIONS, active_execution_binding=q3_binding, completion_receipt=receipt, created_at=NOW)

    def test_h5_old_packet_after_binding_switch_rejects(self):
        completed, receipt, packet, q3_binding = self.packet()
        switched = deepcopy(q3_binding)
        switched["binding_id"] = "R8_ACTIVE_EXECUTION::SWITCHED"
        switched.pop("binding_hash")
        switched["binding_hash"] = canonical_hash(switched)
        decision = make_q3_shadow_decision(packet, decision_id="R8_Q3_BINDING_STALE", outcome="ACCEPT", decided_at=NOW)
        with self.assertRaisesRegex(CanonicalizationRejected, "Q3_ACTIVE_EXECUTION_BINDING_STALE"):
            CanonicalBaselineRepository(self.root / "binding-stale").canonicalize(completed, packet, decision, accepted_decisions=DECISIONS, active_execution_binding=switched, completion_receipt=receipt, created_at=NOW)

    def test_i1_to_i5_baseline_is_immutable_and_candidate_unchanged(self):
        completed, _, _, _, _, repo, result = self.canonicalize()
        before = self.repo.read(completed["candidate_id"])
        path = repo.baselines / f"{result['baseline']['canonical_baseline_id']}.json"
        stored = json.loads(path.read_text(encoding="utf-8"))
        stored["lifecycle"] = "MUTABLE"
        with self.assertRaisesRegex(CanonicalizationRejected, "INTEGRITY_INVALID"):
            repo.validate_baseline(stored)
        self.assertEqual(before, self.repo.read(completed["candidate_id"]))
        self.assertFalse(result["hg_d1_executed"])


if __name__ == "__main__":
    unittest.main()
