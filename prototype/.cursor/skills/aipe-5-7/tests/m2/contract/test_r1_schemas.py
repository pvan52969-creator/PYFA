from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

import jsonschema
import yaml


SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.product.contracts import (  # noqa: E402
    content_hash,
    create_candidate,
    create_commit_receipt,
    create_delta,
    create_lineage,
    validate_candidate_artifact,
    validate_commit_receipt,
    validate_delta,
    validate_lineage,
)
from aipe_vnext_m2.product.errors import CandidateError  # noqa: E402
from tests.m2.product_fixtures import candidate_content, delta, verdict_for  # noqa: E402


class R1SchemaContractTest(unittest.TestCase):
    def schema(self, name: str):
        return yaml.safe_load((SKILL_ROOT / "contracts/schemas" / name).read_text(encoding="utf-8"))

    @staticmethod
    def reseal(value, hash_field: str):
        result = copy.deepcopy(value)
        result.pop(hash_field, None)
        result[hash_field] = content_hash(result)
        return result

    def assert_conformance(self, schema_name: str, value, runtime_validator, *, schema_valid: bool) -> None:
        validator = jsonschema.Draft202012Validator(self.schema(schema_name))
        actual_schema_valid = not list(validator.iter_errors(value))
        try:
            runtime_validator(value)
            runtime_valid = True
        except CandidateError:
            runtime_valid = False
        self.assertEqual(actual_schema_valid, schema_valid)
        if not actual_schema_valid:
            self.assertFalse(runtime_valid, "SCHEMA_INVALID artifact was accepted by runtime")
        else:
            self.assertTrue(runtime_valid, "schema-valid control artifact was rejected by runtime")

    def test_candidate_and_delta_instances_validate(self) -> None:
        candidate = create_candidate("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
        created_delta = create_delta(delta())
        jsonschema.Draft202012Validator(self.schema("AIPE_M2_PRODUCT_CANDIDATE_V1.yaml")).validate(candidate)
        jsonschema.Draft202012Validator(self.schema("AIPE_M2_PRODUCT_CANDIDATE_DELTA_V1.yaml")).validate(created_delta)

    def test_synthetic_guardrail_reference_validates(self) -> None:
        created_delta = create_delta(delta())
        verdict = verdict_for(created_delta)
        verdict["schema_version"] = "AIPE_M2_GUARDRAIL_VERDICT_REFERENCE_V1"
        jsonschema.Draft202012Validator(self.schema("AIPE_M2_GUARDRAIL_VERDICT_REFERENCE_V1.yaml")).validate(verdict)

    def test_receipt_and_lineage_instances_validate(self) -> None:
        created_delta = create_delta(delta())
        receipt = create_commit_receipt({
            "commit_id": "COMMIT::CANDIDATE_TEST::00000002",
            "candidate_id": "CANDIDATE_TEST",
            "candidate_version": 2,
            "base_candidate_version": 1,
            "delta_id": created_delta["delta_id"],
            "delta_hash": created_delta["delta_hash"],
            "candidate_hash": "a" * 64,
            "guardrail_verdict_ref": "SYNTHETIC::PASS::DELTA_1",
            "guardrail_binding_hash": "b" * 64,
            "idempotency_verdict": "COMMITTED",
            "shadow_execution_id": "SHADOW::R1::TEST",
        })
        lineage = create_lineage({
            "candidate_id": "CANDIDATE_TEST",
            "candidate_version": 2,
            "previous_version": 1,
            "base_version": 1,
            "delta_id": created_delta["delta_id"],
            "delta_hash": created_delta["delta_hash"],
            "producer_identity": "TEST",
            "sequence": 2,
            "trace_refs": [],
        })
        jsonschema.Draft202012Validator(self.schema("AIPE_M2_CANDIDATE_COMMIT_RECEIPT_V1.yaml")).validate(receipt)
        jsonschema.Draft202012Validator(self.schema("AIPE_M2_CANDIDATE_LINEAGE_V1.yaml")).validate(lineage)

    def test_candidate_schema_runtime_conformance_matrix(self) -> None:
        valid = create_candidate("CANDIDATE_TEST", {"created_by": "TEST"}, candidate_content())
        fixtures = {"valid": (valid, True)}
        unknown = copy.deepcopy(valid)
        unknown["unexpected"] = "forbidden"
        fixtures["unknown_top_level"] = (self.reseal(unknown, "candidate_hash"), False)
        missing = copy.deepcopy(valid)
        missing.pop("roles")
        fixtures["missing_required"] = (self.reseal(missing, "candidate_hash"), False)
        wrong_type = copy.deepcopy(valid)
        wrong_type["candidate_version"] = "1"
        fixtures["wrong_type"] = (self.reseal(wrong_type, "candidate_hash"), False)
        maturity = copy.deepcopy(valid)
        maturity["maturity"] = "CANONICAL"
        fixtures["invalid_maturity"] = (self.reseal(maturity, "candidate_hash"), False)
        identity = copy.deepcopy(valid)
        identity["candidate_id"] = "candidate-test"
        fixtures["malformed_identity"] = (self.reseal(identity, "candidate_hash"), False)
        for name, (value, schema_valid) in fixtures.items():
            with self.subTest(name=name):
                self.assert_conformance(
                    "AIPE_M2_PRODUCT_CANDIDATE_V1.yaml", value, validate_candidate_artifact,
                    schema_valid=schema_valid,
                )

    def test_receipt_schema_runtime_conformance_matrix(self) -> None:
        created_delta = create_delta(delta())
        valid = create_commit_receipt({
            "commit_id": "COMMIT::CANDIDATE_TEST::00000002", "candidate_id": "CANDIDATE_TEST",
            "candidate_version": 2, "base_candidate_version": 1, "delta_id": created_delta["delta_id"],
            "delta_hash": created_delta["delta_hash"], "candidate_hash": "a" * 64,
            "guardrail_verdict_ref": "SYNTHETIC::PASS::DELTA_1", "guardrail_binding_hash": "b" * 64,
            "idempotency_verdict": "COMMITTED", "shadow_execution_id": "SHADOW::R1::TEST",
        })
        fixtures = {"valid": (valid, True)}
        unknown = copy.deepcopy(valid)
        unknown["unexpected"] = "forbidden"
        fixtures["unknown_top_level"] = (self.reseal(unknown, "receipt_hash"), False)
        missing_hash = copy.deepcopy(valid)
        missing_hash.pop("receipt_hash")
        fixtures["missing_hash"] = (missing_hash, False)
        wrong_type = copy.deepcopy(valid)
        wrong_type["candidate_version"] = "2"
        fixtures["wrong_version_type"] = (self.reseal(wrong_type, "receipt_hash"), False)
        malformed = copy.deepcopy(valid)
        malformed["delta_hash"] = "not-a-hash"
        fixtures["malformed_binding"] = (self.reseal(malformed, "receipt_hash"), False)
        for name, (value, schema_valid) in fixtures.items():
            with self.subTest(name=name):
                self.assert_conformance(
                    "AIPE_M2_CANDIDATE_COMMIT_RECEIPT_V1.yaml", value, validate_commit_receipt,
                    schema_valid=schema_valid,
                )

    def test_lineage_schema_runtime_conformance_matrix(self) -> None:
        created_delta = create_delta(delta())
        valid = create_lineage({
            "candidate_id": "CANDIDATE_TEST", "candidate_version": 2, "previous_version": 1,
            "base_version": 1, "delta_id": created_delta["delta_id"], "delta_hash": created_delta["delta_hash"],
            "producer_identity": "TEST", "sequence": 2, "trace_refs": [],
        })
        fixtures = {"valid": (valid, True)}
        unknown = copy.deepcopy(valid)
        unknown["unexpected"] = "forbidden"
        fixtures["unknown_top_level"] = (self.reseal(unknown, "lineage_hash"), False)
        missing_hash = copy.deepcopy(valid)
        missing_hash.pop("lineage_hash")
        fixtures["missing_hash"] = (missing_hash, False)
        wrong_type = copy.deepcopy(valid)
        wrong_type["previous_version"] = "1"
        fixtures["wrong_previous_version_type"] = (self.reseal(wrong_type, "lineage_hash"), False)
        malformed = copy.deepcopy(valid)
        malformed["previous_version"] = 0
        fixtures["malformed_parent_binding"] = (self.reseal(malformed, "lineage_hash"), False)
        for name, (value, schema_valid) in fixtures.items():
            with self.subTest(name=name):
                self.assert_conformance(
                    "AIPE_M2_CANDIDATE_LINEAGE_V1.yaml", value, validate_lineage,
                    schema_valid=schema_valid,
                )

    def test_delta_schema_runtime_conformance_regression(self) -> None:
        valid = create_delta(delta())
        fixtures = {"valid": (valid, True)}
        missing = copy.deepcopy(valid)
        missing.pop("scope")
        fixtures["missing_required"] = (self.reseal(missing, "delta_hash"), False)
        wrong_type = copy.deepcopy(valid)
        wrong_type["scope"] = "pages"
        fixtures["wrong_scope_type"] = (self.reseal(wrong_type, "delta_hash"), False)
        affected = copy.deepcopy(valid)
        affected["affected_entities"] = [1]
        fixtures["affected_non_string"] = (self.reseal(affected, "delta_hash"), False)
        for name, (value, schema_valid) in fixtures.items():
            with self.subTest(name=name):
                self.assert_conformance(
                    "AIPE_M2_PRODUCT_CANDIDATE_DELTA_V1.yaml", value, validate_delta,
                    schema_valid=schema_valid,
                )


if __name__ == "__main__":
    unittest.main()
