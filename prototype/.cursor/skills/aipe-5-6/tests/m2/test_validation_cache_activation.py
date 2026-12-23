import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product.store import CandidateRepository
import aipe_vnext_m2.product.store as store_module


CONTENT = {
    "intent": {"summary": "audit cache closure"},
    "scope": {"included": ["audit"]},
    "roles": [], "business_objects": [], "capabilities": [], "journeys": [],
    "workflows": [], "lifecycles": [], "permissions": [], "data_scopes": [],
    "applications": [], "navigation": [], "pages": [], "page_responsibilities": [],
    "actions": [], "fields": [], "exceptions": [], "solution_choices": [],
    "decisions": [], "assumptions": [], "prototype_refs": [], "finding_refs": [],
    "traceability_refs": [], "product_capability_refs": [], "execution_capability_refs": []
}


class CacheClosureTests(unittest.TestCase):
    def test_exact_p1_12_cache_active(self):
        with tempfile.TemporaryDirectory(prefix="audit-p1-12-", dir="/private/tmp") as raw:
            root = Path(raw)
            policy = PathWritePolicy.create((root,), ())
            first = CandidateRepository(root / "repo", policy)
            first.create("CANDIDATE_AUDIT", {"created_by": "AUDIT"}, copy.deepcopy(CONTENT))
            repository = CandidateRepository(root / "repo", policy)
            self.assertIsInstance(repository._validation_cache, dict)
            self.assertEqual({}, repository._validation_cache)
            calls = 0
            original = store_module.validate_candidate_artifact

            def counted(value):
                nonlocal calls
                calls += 1
                return original(value)

            with patch.object(store_module, "validate_candidate_artifact", counted):
                repository.read("CANDIDATE_AUDIT")
                after_first = calls
                repository.read("CANDIDATE_AUDIT")
            self.assertEqual(1, after_first)
            self.assertEqual(1, calls)
            self.assertEqual(1, len(repository._validation_cache))
