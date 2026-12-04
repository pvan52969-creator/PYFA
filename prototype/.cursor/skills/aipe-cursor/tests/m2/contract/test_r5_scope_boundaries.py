from __future__ import annotations

import unittest
from pathlib import Path

from aipe_vnext_m2.projection import ProjectionContractError, build_projection_context
from tests.m2.r5_fixtures import args


class R5ScopeBoundaryTests(unittest.TestCase):
    def test_g1_to_g4_r4_1_input_path_rejected(self):
        run_args = args()
        with self.assertRaisesRegex(ProjectionContractError, "R4.1 experimental"):
            build_projection_context(
                candidate_value=run_args["candidate_value"], goal=run_args["goal"], scope=run_args["scope"],
                accepted_decisions=run_args["accepted_decisions"], finding_set=run_args["finding_set"],
                authority_snapshot_ref=run_args["authority_snapshot_ref"],
                source_paths=["/implementation/M2-R4.1-CRITIC-GUIDED-REVISION-v0.1/revision-plan.json"],
            )

    def test_r5_module_does_not_import_reviser_or_committer(self):
        root = Path(__file__).resolve().parents[3] / "scripts/lib/aipe_vnext_m2/projection"
        text = "\n".join(path.read_text(encoding="utf-8") for path in root.glob("*.py"))
        self.assertNotIn("CandidateCommitter", text)
        self.assertNotIn("ProductReviser", text)

    def test_shared_contract_has_mode_but_runner_is_quick_v01(self):
        schema = (Path(__file__).resolve().parents[3] / "contracts/schemas/AIPE_M2_HUMAN_REVIEW_PROJECTION_V1.yaml").read_text(encoding="utf-8")
        self.assertIn("enum: [QUICK, NORMAL]", schema)
        self.assertNotIn("NORMAL_FULL", schema)

    def test_four_compact_machine_schemas_are_shipped(self):
        root = Path(__file__).resolve().parents[3] / "contracts/schemas"
        for name in (
            "AIPE_M2_HUMAN_REVIEW_PROJECTION_V1.yaml",
            "AIPE_M2_HUMAN_ATTENTION_ITEM_V1.yaml",
            "AIPE_M2_CLAIM_SUPPORT_ATOM_V1.yaml",
            "AIPE_M2_PROJECTION_SUPPORT_INDEX_V1.yaml",
        ):
            self.assertTrue((root / name).is_file())

    def test_no_r6_or_r7_implementation_added(self):
        root = Path(__file__).resolve().parents[3]
        self.assertFalse((root / "scripts/lib/aipe_vnext_m2/prototype_r6").exists())
        self.assertFalse((root / "scripts/lib/aipe_vnext_m2/gate_cutover_r7").exists())

    def test_real_runner_requires_exact_one_call_authorization(self):
        source = (Path(__file__).resolve().parents[3] / "tools/m2_shadow/run_r5_projection.py").read_text(encoding="utf-8")
        self.assertIn('args.authorized_call_count != 1', source)
        self.assertIn('YES_FOR_CODEX_OWN_RUNTIME_STATE_ONLY', source)
        self.assertIn('AIPE_VNEXT_M2_R5_HUMAN_REVIEW_PROJECTION_FOCUSED_CORRECTIVE_01_ONLY', source)
        self.assertIn('shadow/bindings/{run_dir}/r5-shadow-binding.json', source)

    def test_h4_no_credentials_or_secret_persistence(self):
        root = Path(__file__).resolve().parents[3] / "scripts/lib/aipe_vnext_m2/projection"
        text = "\n".join(path.read_text(encoding="utf-8") for path in root.glob("*.py"))
        self.assertNotIn("API_KEY", text)
        self.assertNotIn("credential", text.casefold())


if __name__ == "__main__":
    unittest.main()
