from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from aipe_vnext_m2.governance import create_authority_snapshot
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.packaging.identity import tree_identity
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.synthesis import (
    ContextItem,
    QuickShadowSynthesisRunner,
    RecordedStructuredHost,
    RunAuthorityFreeze,
    SynthesisContractError,
)
from tests.m2.r3_test_support import (
    assembler,
    candidate_content,
    responses,
    snapshot_factory,
    trusted_binding,
)


class RunWideExactAuthorityFreezeTests(unittest.TestCase):
    def run_fixture(self, response_set=None, jit=None):
        directory = tempfile.TemporaryDirectory()
        root = Path(directory.name)
        calls = []

        def counting_snapshot(base, info):
            calls.append(copy.deepcopy(dict(info)))
            return snapshot_factory(base, info)

        host = RecordedStructuredHost(
            response_set or responses(), model_identity="TEST", evidence_ref="STATIC",
        )
        repository = CandidateRepository(root / "candidate", PathWritePolicy.create([root], []))
        runner = QuickShadowSynthesisRunner(
            repository_binding=trusted_binding(repository),
            context_assembler=assembler(), host=host, snapshot_factory=counting_snapshot,
        )
        result = runner.run(
            shadow_execution_id="SHADOW::CORRECTIVE::02", candidate_id="CORRECTIVE_02",
            metadata={"fixture": True}, accepted_input_content=candidate_content(),
            jit_by_task=jit or {}, input_manifest_hash="a" * 64,
        )
        return directory, result, host, calls

    def test_one_execution_creates_one_run_freeze_for_all_phases(self):
        directory, result, host, calls = self.run_fixture()
        self.addCleanup(directory.cleanup)
        self.assertEqual("PASS", result.status)
        self.assertEqual(1, len(result.authority_freezes))
        self.assertEqual(1, len(calls))
        self.assertEqual("RUN_AUTHORITY_FREEZE", calls[0]["task_type"])
        freeze = result.authority_freezes[0]
        self.assertEqual(
            {freeze["run_authority_freeze_id"]},
            {item["receipt"]["run_authority_freeze_id"] for item in host.executions},
        )
        self.assertEqual(
            {freeze["freeze_hash"]},
            {item["receipt"]["run_authority_freeze_hash"] for item in host.executions},
        )
        self.assertEqual(
            {freeze["authority_snapshot_id"]},
            {item["authority_snapshot_ref"] for item in result.tasks},
        )

    def test_all_repair_rounds_share_the_exact_run_freeze(self):
        directory, result, host, _ = self.run_fixture(responses(bad_first=True))
        self.addCleanup(directory.cleanup)
        self.assertEqual("PASS", result.status)
        self.assertEqual(1, result.repair_rounds)
        self.assertEqual(3, len(host.executions))
        self.assertEqual(1, len({item["receipt"]["run_authority_freeze_id"] for item in host.executions}))
        self.assertEqual(1, len({item["receipt"]["run_authority_freeze_hash"] for item in host.executions}))

    def test_different_jit_views_are_valid_under_one_source_snapshot(self):
        jit = {
            "WHOLE_PRODUCT_SKELETON": (
                ContextItem("VIEW::A", "DOMAIN_SCOPE", "SOURCE::A", "PRODUCT_CONTEXT", "view A", {"a": 1}),
            ),
            "DIRECTION_SLICE_ELABORATION": (
                ContextItem("VIEW::B", "RELEVANT_JOURNEY", "SOURCE::B", "PRODUCT_CONTEXT", "view B", {"b": 2}),
            ),
        }
        directory, result, host, _ = self.run_fixture(jit=jit)
        self.addCleanup(directory.cleanup)
        self.assertEqual("PASS", result.status)
        self.assertNotEqual(result.contexts[0]["context_hash"], result.contexts[1]["context_hash"])
        self.assertEqual(1, len({item["receipt"]["run_authority_freeze_hash"] for item in host.executions}))

    def test_r2_views_are_non_authoritative_projections_of_one_snapshot(self):
        base = {"candidate_id": "CANDIDATE", "candidate_version": 2, **candidate_content()}
        snapshot = snapshot_factory(base, {
            "task_type": "RUN_AUTHORITY_FREEZE", "delta_ids": (),
            "shadow_execution_id": "SHADOW::VIEW",
        })
        next_base = copy.deepcopy(base)
        next_base["candidate_version"] = 3
        view_a = QuickShadowSynthesisRunner._authority_view(
            snapshot, base, "SHADOW::VIEW", "ACCEPTED_INPUT_BINDING"
        )
        view_b = QuickShadowSynthesisRunner._authority_view(
            snapshot, next_base, "SHADOW::VIEW", "ELABORATION"
        )
        self.assertNotEqual(view_a["view_hash"], view_b["view_hash"])
        self.assertEqual("NON_AUTHORITATIVE_PROJECTION", view_a["authority_class"])
        self.assertEqual(snapshot["snapshot_id"], view_a["source_snapshot_id"])
        self.assertEqual(snapshot["authority_snapshot_hash"], view_b["source_snapshot_hash"])
        self.assertNotIn("authority_snapshot_hash", view_a)

    def test_snapshot_identity_or_hash_drift_is_rejected_before_host(self):
        base = {"candidate_id": "CANDIDATE", "candidate_version": 2, **candidate_content()}
        snapshot = snapshot_factory(base, {"task_type": "RUN_AUTHORITY_FREEZE", "delta_ids": ()})
        freeze = RunAuthorityFreeze.create(
            shadow_execution_id="SHADOW::A", snapshot=snapshot, candidate=base,
            source_intent_refs=("SOURCE",), design_system_refs=("DESIGN",),
        )
        different_id = copy.deepcopy(snapshot)
        different_id["snapshot_id"] = "SNAPSHOT::B"
        same_id_different_hash = copy.deepcopy(snapshot)
        same_id_different_hash["authority_snapshot_hash"] = "0" * 64
        for changed in (different_id, same_id_different_hash):
            with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT"):
                freeze.validate_exact_snapshot(changed)

    def test_policy_decision_and_capability_drift_are_rejected(self):
        base = {"candidate_id": "CANDIDATE", "candidate_version": 2, **candidate_content()}
        snapshot = snapshot_factory(base, {"task_type": "RUN_AUTHORITY_FREEZE", "delta_ids": ()})
        freeze = RunAuthorityFreeze.create(
            shadow_execution_id="SHADOW::A", snapshot=snapshot, candidate=base,
            source_intent_refs=("SOURCE",), design_system_refs=("DESIGN",),
        )
        policy = copy.deepcopy(snapshot)
        policy["policy_hash"] = "0" * 64
        decisions = copy.deepcopy(base)
        decisions["decisions"].append({"ref_id": "DECISION::NEW", "ref_type": "ACCEPTED_DECISION"})
        capability_payload = {key: copy.deepcopy(value) for key, value in snapshot.items() if key != "authority_snapshot_hash"}
        capability_payload["facts"].append({
            "fact_id": "FACT::CAP::NEW", "responsibility": "CAPABILITY", "subject_ref": "CAP::NEW",
            "authority_ref": "AUTH::NEW", "status": "ACTIVE", "effect": "ALLOW",
            "capability_status": "ESTABLISHED",
        })
        capability = create_authority_snapshot(capability_payload)
        cases = ((policy, base), (snapshot, decisions), (capability, base))
        for changed_snapshot, changed_candidate in cases:
            with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT"):
                freeze.validate_authority_core(
                    snapshot=changed_snapshot, candidate=changed_candidate,
                    source_intent_refs=("SOURCE",), design_system_refs=("DESIGN",),
                )

    def test_new_authority_requires_a_new_execution_identity(self):
        base = {"candidate_id": "CANDIDATE", "candidate_version": 2, **candidate_content()}
        snapshot = snapshot_factory(base, {"task_type": "RUN_AUTHORITY_FREEZE", "delta_ids": ()})
        first = RunAuthorityFreeze.create(
            shadow_execution_id="SHADOW::A", snapshot=snapshot, candidate=base,
            source_intent_refs=("SOURCE",), design_system_refs=("DESIGN",),
        )
        with self.assertRaisesRegex(SynthesisContractError, "RUN_AUTHORITY_FREEZE_DRIFT"):
            first.validate_authority_core(
                snapshot=snapshot, candidate=base, source_intent_refs=("SOURCE", "NEW"),
                design_system_refs=("DESIGN",),
            )
        second = RunAuthorityFreeze.create(
            shadow_execution_id="SHADOW::B", snapshot=snapshot, candidate=base,
            source_intent_refs=("SOURCE", "NEW"), design_system_refs=("DESIGN",),
        )
        self.assertNotEqual(first.run_authority_freeze_id, second.run_authority_freeze_id)
        self.assertNotEqual(first.freeze_hash, second.freeze_hash)

    def test_historical_violating_run_remains_immutable(self):
        old = Path(__file__).resolve().parents[4] / "shadow/runs/SHADOW-R3-20260828T090000Z"
        identity = tree_identity(old)
        self.assertEqual(51, identity.file_count)
        self.assertEqual(
            "718f14d618caeaf08f738397b251227a7adb1d6f6eb6a2fe05caff30d93bbd50",
            identity.tree_hash,
        )


if __name__ == "__main__":
    unittest.main()
