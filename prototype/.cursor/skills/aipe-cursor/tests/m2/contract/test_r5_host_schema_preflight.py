from __future__ import annotations

import copy
import unittest

from aipe_vnext_m2.projection import (
    ExecutingHumanReviewProjectionHost,
    HumanReviewProjectionHostError,
    ProjectionContractError,
    build_host_result_schema,
    preflight_host_schema,
)


class R5HostSchemaPreflightTests(unittest.TestCase):
    def test_h1_generated_schema_passes_known_good_profile(self):
        result = preflight_host_schema(build_host_result_schema(["GOAL::TEST"], ["SUPPORT::TEST"]))
        self.assertEqual("PASS", result["status"])

    def test_h2_unsupported_union_fails_locally(self):
        bad = copy.deepcopy(build_host_result_schema(["GOAL::TEST"], ["SUPPORT::TEST"]))
        bad["oneOf"] = []
        with self.assertRaisesRegex(ProjectionContractError, "HOST_SCHEMA_UNSUPPORTED"):
            preflight_host_schema(bad)

    def test_h2_unique_items_fails_locally(self):
        bad = copy.deepcopy(build_host_result_schema(["GOAL::TEST"], ["SUPPORT::TEST"]))
        bad["properties"]["sections"]["uniqueItems"] = True
        with self.assertRaisesRegex(ProjectionContractError, "HOST_SCHEMA_UNSUPPORTED"):
            preflight_host_schema(bad)

    def test_h3_provider_failure_does_not_publish_evidence(self):
        def fail(_request):
            raise RuntimeError("provider unavailable")
        host = ExecutingHumanReviewProjectionHost(fail, provider_identity="TEST", model_identity="TEST", adapter_identity="TEST", adapter_version="1")
        with self.assertRaises(HumanReviewProjectionHostError):
            host.project({"projection_run_id": "PROJECTION::FAIL"})
        self.assertIsNone(host.last_evidence)


if __name__ == "__main__":
    unittest.main()
