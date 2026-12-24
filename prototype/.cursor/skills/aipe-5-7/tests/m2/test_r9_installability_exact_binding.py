from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from aipe_vnext_m2.qualification import native


class ExactBindingContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.target = Path(__file__).resolve().parents[2]
        cls.base = cls._payload(cls.target)

    @staticmethod
    def _payload(target: Path):
        tree = native._tree_identity(target)
        payload = {
            "schema_version": native.SCHEMA,
            "target_tree": tree,
            "relocated_tree": {**tree, "root": "/tmp/audit-owned-relocated-tree"},
            "runtime": native._runtime_identity(),
            "runner_identity": native._runner_identity(),
            "profile_identity": native._profile_identity(target),
            "manipulation": {flag: False for flag in native.MANIPULATION_FLAGS},
            "module_provenance": {"status": "PASS", "all_modules_from_relocated_tree": True},
            "native_compile": {"status": "PASS", "process_exit_code": 0},
            "native_suite": {"status": "PASS", "failure": 0, "error": 0, "exit_code": 0},
            "native_status": "PASS",
            "native_exit_result": 0,
            "trusted_lifecycle": "DIRECT_FINALIZER_INVOCATION_IN_MEMORY_RECEIPT",
            "persisted_receipt_is_trust_input": False,
        }
        payload["qualification_target_identity"] = native._canonical_hash({key: payload[key] for key in (
            "target_tree", "runtime", "runner_identity", "profile_identity", "relocated_tree"
        )})
        payload["receipt_id"] = native._canonical_hash({
            "schema_version": payload["schema_version"],
            "qualification_target_identity": payload["qualification_target_identity"],
            "trusted_lifecycle": payload["trusted_lifecycle"],
        })
        payload["receipt_hash"] = native._canonical_hash(payload)
        return payload

    def _mutate(self, dotted, value):
        payload = copy.deepcopy(self.base)
        cursor = payload
        parts = dotted.split(".")
        for part in parts[:-1]:
            cursor = cursor[part]
        cursor[parts[-1]] = value
        payload.pop("receipt_hash")
        payload["receipt_hash"] = native._canonical_hash(payload)
        return payload

    def _rejected(self, dotted, value, target=None):
        with self.assertRaises(native.NativeQualificationRejected):
            native._validate_payload(self._mutate(dotted, value), target or self.target)

    def test_n01_shim_rejected(self):
        self._rejected("manipulation.compatibility_shim_used", True)

    def test_n02_monkey_patch_rejected(self):
        self._rejected("manipulation.monkey_patch_used", True)

    def test_n03_rewrite_patch_and_import_hook_rejected(self):
        for flag in ("source_rewrite_used", "patched_copy_used", "import_hook_used"):
            with self.subTest(flag=flag):
                self._rejected("manipulation." + flag, True)

    def test_n04_wrong_python_version_rejected(self):
        self._rejected("runtime.version_info", [3, 11, 0])

    def test_n05_wrong_executable_rejected(self):
        self._rejected("runtime.executable_realpath", "/usr/bin/python3")

    def test_n06_wrong_tree_hash_rejected(self):
        self._rejected("target_tree.tree_hash", "0" * 64)

    def test_n07_wrong_file_count_rejected(self):
        self._rejected("target_tree.file_count", -1)

    def test_n08_missing_runtime_identity_rejected(self):
        payload = copy.deepcopy(self.base)
        payload.pop("runtime")
        payload.pop("receipt_hash")
        payload["receipt_hash"] = native._canonical_hash(payload)
        with self.assertRaises(native.NativeQualificationRejected):
            native._validate_payload(payload, self.target)

    def test_n09_missing_target_identity_rejected(self):
        payload = copy.deepcopy(self.base)
        payload.pop("target_tree")
        payload.pop("receipt_hash")
        payload["receipt_hash"] = native._canonical_hash(payload)
        with self.assertRaises(native.NativeQualificationRejected):
            native._validate_payload(payload, self.target)

    def test_n10_development_source_provenance_rejected(self):
        self._rejected("manipulation.development_source_used", True)

    def test_n11_stale_receipt_rejected_after_tree_mutation(self):
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "skill-tree"
            shutil.copytree(self.target, target)
            payload = self._payload(target)
            (target / "stale-mutation.txt").write_text("changed", encoding="utf-8")
            with self.assertRaises(native.NativeQualificationRejected):
                native._validate_payload(payload, target)

    def test_n12_top_level_pass_dict_rejected_by_public_validator(self):
        with self.assertRaises(native.NativeQualificationRejected):
            native.validate_native_qualification({"status": "PASS"}, self.target)  # type: ignore[arg-type]

    def test_n13_exact_native_payload_is_accepted(self):
        checked = native._validate_payload(copy.deepcopy(self.base), self.target)
        self.assertEqual(checked["native_status"], "PASS")
        self.assertEqual(checked["runtime"]["version_info"], [3, 9, 6])

    def test_same_receipt_object_tampering_is_rejected(self):
        unsigned = copy.deepcopy(self.base)
        unsigned.pop("receipt_hash")
        receipt = native._issue(unsigned)
        changed = json.loads(receipt.payload_json)
        changed["native_status"] = "FAIL"
        tampered = replace(receipt, payload_json=json.dumps(changed, sort_keys=True))
        with self.assertRaisesRegex(native.NativeQualificationRejected, "UNISSUED_OR_TAMPERED"):
            native.validate_native_qualification(tampered, self.target)

    def test_receipt_lifecycle_cannot_be_relabelled(self):
        self._rejected("trusted_lifecycle", "CALLER_SUPPLIED_JSON")


if __name__ == "__main__":
    unittest.main()
