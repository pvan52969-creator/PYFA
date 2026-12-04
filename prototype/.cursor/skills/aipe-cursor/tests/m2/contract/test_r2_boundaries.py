import ast
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

import jsonschema
import yaml

from aipe_vnext_m2.compatibility.m1_guardrail import M1HardGovernanceAdapter
from aipe_vnext_m2.governance import GuardrailContractError, GuardrailEvaluator

from tests.m2.r2_fixtures import base_facts, candidate, delta, fact, snapshot


ROOT = SKILL_ROOT


class R2BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.candidate = candidate()
        self.evaluator = GuardrailEvaluator()

    def test_verdict_schema(self):
        proposed = delta(self.candidate)
        result = self.evaluator.evaluate(self.candidate, proposed, snapshot(self.candidate)).to_dict()
        schema = yaml.safe_load((ROOT / "contracts/schemas/AIPE_M2_GUARDRAIL_VERDICT_V1.yaml").read_text())
        jsonschema.Draft202012Validator(schema).validate(result)

    def test_exact_delta_binding_rejects_reuse_through_r1_committer(self):
        from tempfile import TemporaryDirectory
        from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
        from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository
        from aipe_vnext_m2.product.errors import CandidateError, GUARDRAIL_NOT_PASS
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "shadow"
            repository = CandidateRepository(root, PathWritePolicy.create([root], [Path(temporary) / "protected"]))
            repository.create(self.candidate["candidate_id"], {"fixture": True}, {
                key: self.candidate[key] for key in (
                    "intent", "scope", "roles", "business_objects", "capabilities", "journeys", "workflows",
                    "lifecycles", "permissions", "data_scopes", "applications", "navigation", "pages",
                    "page_responsibilities", "actions", "fields", "exceptions", "solution_choices", "decisions",
                    "assumptions", "prototype_refs", "finding_refs", "traceability_refs", "product_capability_refs",
                    "execution_capability_refs",
                )
            })
            first = delta(self.candidate, delta_id="R2_DELTA_A")
            second = delta(self.candidate, delta_id="R2_DELTA_B")
            authority = snapshot(self.candidate)
            verdict = self.evaluator.evaluate(self.candidate, first, authority).to_dict()
            with self.assertRaises(CandidateError) as caught:
                CandidateCommitter(repository).commit(second, verdict, authority)
            self.assertEqual(caught.exception.code, GUARDRAIL_NOT_PASS)

    def test_no_mutation_of_candidate_delta_or_snapshot(self):
        proposed = delta(self.candidate)
        authority = snapshot(self.candidate)
        before = hashlib.sha256(json.dumps([self.candidate, proposed, authority], sort_keys=True).encode()).hexdigest()
        self.evaluator.evaluate(self.candidate, proposed, authority)
        after = hashlib.sha256(json.dumps([self.candidate, proposed, authority], sort_keys=True).encode()).hexdigest()
        self.assertEqual(before, after)

    def test_guardrail_has_no_write_or_committer_port(self):
        module = ast.parse((ROOT / "scripts/lib/aipe_vnext_m2/governance/evaluator.py").read_text())
        imports = {node.module or "" for node in ast.walk(module) if isinstance(node, ast.ImportFrom)}
        text = (ROOT / "scripts/lib/aipe_vnext_m2/governance/evaluator.py").read_text()
        self.assertNotIn("aipe_vnext_m2.product.committer", imports)
        self.assertNotIn("CandidateRepository", text)
        self.assertNotIn("CandidateCommitter", text)

    def test_forbidden_solution_generators_not_consumed(self):
        roots = [ROOT / "scripts/lib/aipe_vnext_m2/governance", ROOT / "scripts/lib/aipe_vnext_m2/compatibility/m1_guardrail.py"]
        forbidden_symbols = {
            "validate_placement_semantics", "aggregate_machine_gates", "PageTaskExecutabilityIntegrityGate",
            "RecordActionVisibleSetProjectionIntegrityGate", "human_projection", "product_task_generator",
        }
        for root in roots:
            paths = root.glob("*.py") if root.is_dir() else [root]
            for path in paths:
                tree = ast.parse(path.read_text(), filename=str(path))
                imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
                self.assertFalse(imported & forbidden_symbols, f"{path}: {imported & forbidden_symbols}")

    def test_m1_adapter_exposes_hard_subset_only(self):
        adapter = M1HardGovernanceAdapter()
        for name in ("placement_generator", "expected_binding_builder", "human_projection", "page_task_generator"):
            with self.assertRaises(AttributeError):
                getattr(adapter, name)

    def test_policy_version_mismatch_is_not_sealable(self):
        with self.assertRaises(GuardrailContractError):
            snapshot(self.candidate, policy_version="0.9.0")

    def test_stale_authority_snapshot_blocks(self):
        result = self.evaluator.evaluate(
            self.candidate, delta(self.candidate), snapshot(self.candidate, candidate_version=2)
        ).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")


if __name__ == "__main__":
    unittest.main()
