from __future__ import annotations

import copy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import (  # noqa: E402
    GuardrailContractError,
    GuardrailEvaluator,
    create_authority_evaluation_binding,
    create_authority_view,
    create_trusted_test_repository_binding,
    validate_authority_view,
)
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy  # noqa: E402
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository  # noqa: E402
from aipe_vnext_m2.product.contracts import content_hash, create_candidate, create_delta  # noqa: E402
from aipe_vnext_m2.product.errors import CandidateError  # noqa: E402

from tests.m2.r2_fixtures import base_facts, candidate, delta, fact, snapshot  # noqa: E402


EXECUTION = "SHADOW::R2::AUTHORITY_VIEW_EXT_01"


def view(authority, view_id="VIEW::SKELETON", refs=None):
    return create_authority_view({
        "view_id": view_id,
        "evaluation_scope": view_id.rsplit("::", 1)[-1],
        "selected_authority_refs": list(refs or []),
        "projection_purpose": "PHASE_SPECIFIC_EVALUATION_FOCUS",
    }, authority)


def changed_delta(base, delta_id, **operations):
    value = copy.deepcopy(delta(base, delta_id=delta_id))
    value.pop("delta_hash")
    value.update(operations)
    return create_delta(value)


class AuthorityViewContractTests(unittest.TestCase):
    def setUp(self):
        self.base = candidate()
        self.authority = snapshot(self.base, shadow_execution_id=EXECUTION)

    def test_a1_valid_subset_and_a6_two_views_share_snapshot(self):
        first = view(self.authority, refs=["FACT::SOURCE"])
        second = view(self.authority, "VIEW::ELABORATION", ["FACT::DECISION", "FACT::CAP_PRODUCT"])
        self.assertEqual(first["authority_class"], "NON_AUTHORITATIVE_PROJECTION")
        self.assertEqual(first["projected_facts"], [self.authority["facts"][2]])
        self.assertEqual(first["source_snapshot_hash"], second["source_snapshot_hash"])
        self.assertNotEqual(first["view_hash"], second["view_hash"])

    def test_a2_unknown_authority_is_rejected(self):
        with self.assertRaisesRegex(GuardrailContractError, "unknown authority"):
            view(self.authority, refs=["FACT::ABSENT"])

    def test_a3_mutated_authority_is_rejected_even_with_rehashed_view(self):
        artifact = view(self.authority, refs=["FACT::CAP_PRODUCT"])
        artifact["projected_facts"][0]["capability_status"] = "PLANNED"
        payload = copy.deepcopy(artifact)
        payload.pop("view_hash")
        artifact["view_hash"] = content_hash(payload)
        with self.assertRaisesRegex(GuardrailContractError, "cannot add or mutate"):
            validate_authority_view(artifact, self.authority)

    def test_a4_a5_wrong_source_identity_or_hash_is_rejected(self):
        for field, replacement in (
            ("source_snapshot_id", "SNAPSHOT::OTHER"),
            ("source_snapshot_hash", "0" * 64),
        ):
            artifact = view(self.authority)
            artifact[field] = replacement
            payload = copy.deepcopy(artifact)
            payload.pop("view_hash")
            artifact["view_hash"] = content_hash(payload)
            with self.subTest(field=field), self.assertRaises(GuardrailContractError):
                validate_authority_view(artifact, self.authority)

    def test_a7_none_is_legacy_contract_equivalent(self):
        proposed = delta(self.base)
        evaluator = GuardrailEvaluator()
        implicit = evaluator.evaluate(self.base, proposed, self.authority, shadow_execution_id=EXECUTION)
        explicit = evaluator.evaluate(
            self.base, proposed, self.authority, None, shadow_execution_id=EXECUTION
        )
        self.assertEqual(implicit.to_dict(), explicit.to_dict())
        self.assertNotIn("authority_view_id", implicit.to_dict())


class HardClaimCompletenessWithViewTests(unittest.TestCase):
    def setUp(self):
        self.base = candidate()
        self.evaluator = GuardrailEvaluator()

    def test_b1_permission_claim_cannot_be_hidden_by_empty_view(self):
        proposed = changed_delta(self.base, "DELTA::PERMISSION", additions=[{
            "collection": "actions",
            "entity": {
                "action_id": "ACTION::ADMIN", "human_label": "Admin", "aliases": [],
                "source_refs": [], "applicable_role_refs": ["ADMIN"],
            },
        }])
        authority = snapshot(
            self.base,
            base_facts() + [fact("FACT::ADMIN", "PERMISSION", "ACTION::ADMIN", allowed_values=["ADMIN"])],
            shadow_execution_id=EXECUTION,
        )
        result = self.evaluator.evaluate(
            self.base, proposed, authority, view(authority), shadow_execution_id=EXECUTION
        ).to_dict()
        self.assertEqual(result["verdict"], "PASS")
        self.assertIn("PERMISSION", result["required_responsibilities"])

    def test_b2_lifecycle_claim_resolves_from_snapshot_when_view_omits_it(self):
        proposed = changed_delta(self.base, "DELTA::LIFECYCLE", additions=[{
            "collection": "actions",
            "entity": {
                "action_id": "ACTION::SUBMIT", "human_label": "Submit", "aliases": [],
                "source_refs": [], "state_ref": "DRAFT",
            },
        }])
        authority = snapshot(
            self.base,
            base_facts() + [fact("FACT::LIFE", "LIFECYCLE", "ACTION::SUBMIT", allowed_values=["DRAFT"])],
            shadow_execution_id=EXECUTION,
        )
        result = self.evaluator.evaluate(
            self.base,
            proposed,
            authority,
            view(authority, refs=["FACT::SOURCE"]),
            shadow_execution_id=EXECUTION,
        ).to_dict()
        self.assertEqual(result["verdict"], "PASS")
        self.assertIn("LIFECYCLE", result["required_responsibilities"])

    def test_b3_unknown_authority_claim_still_fails_coverage_closed(self):
        proposed = changed_delta(self.base, "DELTA::UNKNOWN", additions=[{
            "collection": "actions",
            "entity": {
                "action_id": "ACTION::UNKNOWN", "human_label": "Unknown", "aliases": [],
                "source_refs": [], "permission_contract_v2": "CUSTOM",
            },
        }])
        authority = snapshot(self.base, shadow_execution_id=EXECUTION)
        result = self.evaluator.evaluate(
            self.base, proposed, authority, view(authority), shadow_execution_id=EXECUTION
        ).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertEqual(result["coverage_status"], "INCOMPLETE")

    def test_b4_pure_placement_remains_non_authoritative(self):
        proposed = changed_delta(self.base, "DELTA::PLACEMENT", additions=[{
            "collection": "pages",
            "entity": {
                "page_id": "PAGE::CHOICE", "human_label": "Choice", "aliases": [],
                "source_refs": [], "modal": True, "field_priority": ["FIELD::NAME"],
            },
        }])
        authority = snapshot(self.base, shadow_execution_id=EXECUTION)
        result = self.evaluator.evaluate(
            self.base, proposed, authority, view(authority), shadow_execution_id=EXECUTION
        ).to_dict()
        derived_paths = {item["source_path"] for item in result["derived_claims"]}
        self.assertFalse(any("modal" in item or "field_priority" in item for item in derived_paths))


class MultiVersionExecutionBindingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        root = Path(self.temporary.name) / "shadow"
        self.repository = CandidateRepository(
            root, PathWritePolicy.create([root], [Path(self.temporary.name) / "protected"])
        )
        self.repository_binding = create_trusted_test_repository_binding(
            self.repository, test_runtime_id=EXECUTION
        )
        fixture = candidate()
        content = {key: fixture[key] for key in (
            "intent", "scope", "roles", "business_objects", "capabilities", "journeys",
            "workflows", "lifecycles", "permissions", "data_scopes", "applications",
            "navigation", "pages", "page_responsibilities", "actions", "fields", "exceptions",
            "solution_choices", "decisions", "assumptions", "prototype_refs", "finding_refs",
            "traceability_refs", "product_capability_refs", "execution_capability_refs",
        )}
        version_one = self.repository.create(fixture["candidate_id"], {"fixture": True}, content)
        prepare = delta(version_one, delta_id="DELTA::PREPARE_V2")
        prepare_snapshot = snapshot(version_one)
        prepare_verdict = GuardrailEvaluator().evaluate(
            version_one, prepare, prepare_snapshot, shadow_execution_id=EXECUTION
        ).to_dict()
        CandidateCommitter(self.repository).commit(prepare, prepare_verdict, prepare_snapshot)
        self.base = self.repository.read(fixture["candidate_id"])
        self.authority = snapshot(self.base, shadow_execution_id=EXECUTION)

    def tearDown(self):
        self.temporary.cleanup()

    def binding(self, current, proposed, *, execution=EXECUTION, omit_version=None, tamper=False):
        steps = []
        for version in range(self.authority["candidate_version"] + 1, current["candidate_version"] + 1):
            if version == omit_version:
                continue
            lineage = self.repository.lineage(current["candidate_id"], version)
            if tamper and version == current["candidate_version"]:
                lineage["previous_version"] = 1
            steps.append({
                "candidate_version": version,
                "candidate_hash": self.repository.read(current["candidate_id"], version)["candidate_hash"],
                "lineage": lineage,
                "receipt": self.repository.receipt(current["candidate_id"], version),
            })
        return create_authority_evaluation_binding({
            "binding_id": f"BINDING::{current['candidate_version']}::{proposed['delta_id']}",
            "shadow_execution_id": execution,
            "lineage_steps": steps,
        }, self.authority, current, proposed, repository_binding=self.repository_binding)

    def test_c_and_d_one_snapshot_two_views_three_candidate_versions(self):
        evaluator = GuardrailEvaluator(
            repository_binding=self.repository_binding, allow_test_repository_binding=True
        )
        committer = CandidateCommitter(
            self.repository, self.repository_binding, allow_test_repository_binding=True
        )
        skeleton_view = view(self.authority, refs=["FACT::SOURCE"])
        elaboration_view = view(
            self.authority, "VIEW::ELABORATION", ["FACT::DECISION", "FACT::CAP_PRODUCT"]
        )

        d1 = delta(self.base, delta_id="DELTA::SKELETON")
        v1 = evaluator.evaluate(
            self.base, d1, self.authority, skeleton_view, shadow_execution_id=EXECUTION
        ).to_dict()
        committer.commit(d1, v1, self.authority)

        candidate_v3 = self.repository.read(self.base["candidate_id"])
        d2 = delta(candidate_v3, delta_id="DELTA::ELABORATION")
        binding_v3 = self.binding(candidate_v3, d2)
        v2 = evaluator.evaluate(
            candidate_v3,
            d2,
            self.authority,
            elaboration_view,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=binding_v3,
        ).to_dict()
        committer.commit(d2, v2, self.authority, binding_v3)

        candidate_v4 = self.repository.read(self.base["candidate_id"])
        d3 = delta(candidate_v4, delta_id="DELTA::FINAL_CHECK")
        binding_v4 = self.binding(candidate_v4, d3)
        v3 = evaluator.evaluate(
            candidate_v4,
            d3,
            self.authority,
            skeleton_view,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=binding_v4,
        ).to_dict()

        self.assertEqual(candidate_v4["candidate_version"], 4)
        snapshot_bindings = {
            (item["authority_snapshot_identity"], item["authority_snapshot_hash"])
            for item in (v1, v2, v3)
        }
        self.assertEqual(snapshot_bindings, {
            (self.authority["snapshot_id"], self.authority["authority_snapshot_hash"])
        })
        self.assertEqual(v1["authority_view_id"], skeleton_view["view_id"])
        self.assertEqual(v2["authority_view_id"], elaboration_view["view_id"])

    def test_cross_execution_fails_closed(self):
        proposed = delta(self.base, delta_id="DELTA::CROSS_EXEC")
        result = GuardrailEvaluator().evaluate(
            self.base, proposed, self.authority, shadow_execution_id="SHADOW::OTHER"
        ).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertIn("AUTHORITY_SNAPSHOT_EXECUTION_MISMATCH", {
            finding["reason_code"]
            for item in result["responsibility_results"] for finding in item["findings"]
        })

    def test_cross_candidate_fails_closed(self):
        other = create_candidate("OTHER_CANDIDATE", {"fixture": True}, {
            key: copy.deepcopy(self.base[key]) for key in (
                "intent", "scope", "roles", "business_objects", "capabilities", "journeys",
                "workflows", "lifecycles", "permissions", "data_scopes", "applications",
                "navigation", "pages", "page_responsibilities", "actions", "fields", "exceptions",
                "solution_choices", "decisions", "assumptions", "prototype_refs", "finding_refs",
                "traceability_refs", "product_capability_refs", "execution_capability_refs",
            )
        })
        proposed = delta(other, delta_id="DELTA::OTHER")
        result = GuardrailEvaluator().evaluate(
            other, proposed, self.authority, shadow_execution_id=EXECUTION
        ).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")

    def test_stale_delta_is_blocked(self):
        d1 = delta(self.base, delta_id="DELTA::ADVANCE")
        verdict = GuardrailEvaluator().evaluate(
            self.base, d1, self.authority, shadow_execution_id=EXECUTION
        ).to_dict()
        CandidateCommitter(self.repository).commit(d1, verdict, self.authority)
        current = self.repository.read(self.base["candidate_id"])
        stale = delta(self.base, delta_id="DELTA::STALE")
        binding = self.binding(current, stale)
        result = GuardrailEvaluator(
            repository_binding=self.repository_binding, allow_test_repository_binding=True
        ).evaluate(
            current,
            stale,
            self.authority,
            shadow_execution_id=EXECUTION,
            authority_evaluation_binding_value=binding,
        ).to_dict()
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertIn("DELTA_BASE_VERSION_STALE", {
            finding["reason_code"]
            for item in result["responsibility_results"] for finding in item["findings"]
        })

    def test_incomplete_or_tampered_lineage_is_rejected(self):
        d1 = delta(self.base, delta_id="DELTA::ADVANCE_FOR_TAMPER")
        verdict = GuardrailEvaluator().evaluate(
            self.base, d1, self.authority, shadow_execution_id=EXECUTION
        ).to_dict()
        CandidateCommitter(self.repository).commit(d1, verdict, self.authority)
        current = self.repository.read(self.base["candidate_id"])
        proposed = delta(current, delta_id="DELTA::AFTER_TAMPER")
        with self.assertRaises(GuardrailContractError):
            self.binding(current, proposed, omit_version=current["candidate_version"])
        with self.assertRaises(GuardrailContractError):
            self.binding(current, proposed, tamper=True)

    def test_old_verdict_cannot_authorize_different_snapshot(self):
        proposed = delta(self.base, delta_id="DELTA::SNAPSHOT_SWAP")
        authority_view = view(self.authority, refs=["FACT::SOURCE"])
        verdict = GuardrailEvaluator().evaluate(
            self.base, proposed, self.authority, authority_view, shadow_execution_id=EXECUTION
        ).to_dict()
        other_snapshot = snapshot(
            self.base, snapshot_id="SNAPSHOT::OTHER", shadow_execution_id=EXECUTION
        )
        with self.assertRaises(CandidateError):
            CandidateCommitter(self.repository).commit(proposed, verdict, other_snapshot)


if __name__ == "__main__":
    unittest.main()
