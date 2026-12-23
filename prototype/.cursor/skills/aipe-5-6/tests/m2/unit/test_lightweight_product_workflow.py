"""Focused tests for the runtime-independent product workflow."""
from pathlib import Path
import tempfile
import unittest

from aipe_vnext_m2.product.contracts import create_candidate
from aipe_vnext_m2.product.lightweight import (
    LIGHTWEIGHT_DECISION_TYPE,
    LightweightRecordError,
    append_lightweight_decision,
    build_lightweight_review,
    derive_gate_views,
    discover_decision_file,
    read_lightweight_decisions,
    start_lightweight_product,
)


def candidate():
    return create_candidate("C", {"created_by": "LIGHTWEIGHT_TEST"}, {
        "intent": {"summary": "申请流程"}, "scope": {"included": ["申请"]},
        "capabilities": {"APPLY": {"capability_id": "APPLY", "human_label": "申请"}},
        "roles": {"USER": {"role_id": "USER", "human_label": "用户"}},
        "actions": {"SUBMIT": {"action_id": "SUBMIT", "human_label": "提交"}},
        "navigation": {"HOME": {"navigation_id": "HOME", "human_label": "首页"}},
        "pages": {"HOME": {"page_id": "HOME", "human_label": "首页"}},
    })


class LightweightProductWorkflowTests(unittest.TestCase):
    def test_existing_decision_file_is_discovered_and_round_trips(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Decision Log.md"
            path.write_text("# Decisions\n", encoding="utf-8")
            self.assertEqual(path.resolve(), discover_decision_file(directory))
            source = Path(directory) / "brief.md"
            source.write_text("Human confirms scope", encoding="utf-8")
            session = start_lightweight_product(candidate(), project_ref="P1", decision_file=path)
            record = session.confirm(gate_id="HG-Q1", decision="CONFIRM", decision_scope="scope",
                                     source_refs=["brief.md"], next_action="requirements",
                                     decision_text="Human confirms scope",
                                     human_source={"path": "brief.md", "quote": "Human confirms scope", "turn_ref": "T1"})
            self.assertEqual("NONE", record["formal_equivalent"])
            self.assertEqual("LIGHTWEIGHT_PRODUCT_DECISION", record["authority_class"])
            self.assertEqual([record], read_lightweight_decisions(path))

    def test_missing_file_does_not_get_created(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "Decision Log.md"
            with self.assertRaisesRegex(LightweightRecordError, "EXISTING_PROJECT_DECISION_FILE_REQUIRED"):
                append_lightweight_decision(missing, {})
            self.assertFalse(missing.exists())

    def test_formal_receipt_path_is_never_a_lightweight_sink(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "human-decisions" / "receipts" / "receipt.json"
            path.parent.mkdir(parents=True)
            path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(LightweightRecordError, "FORMAL_RECEIPT_PATH_FORBIDDEN"):
                read_lightweight_decisions(path)

    def test_gate_state_is_derived_and_lightweight_confirmation_is_not_formal_accept(self):
        c = candidate()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Decision Log.md"
            path.write_text("# Decisions\n", encoding="utf-8")
            source = Path(directory) / "brief.md"
            source.write_text("Human confirms scope", encoding="utf-8")
            session = start_lightweight_product(c, project_ref="P1", decision_file=path)
            session.confirm(gate_id="HG-Q1", decision="CONFIRM", decision_scope="scope",
                            source_refs=["brief.md"], next_action="requirements",
                            decision_text="Human confirms scope",
                            human_source={"path": "brief.md", "quote": "Human confirms scope", "turn_ref": "T1"})
            views = derive_gate_views(c, decisions=read_lightweight_decisions(path),
                                      project_ref="P1", workspace=directory)
        q1 = next(row for row in views["gates"] if row["gate_id"] == "HG-Q1")
        self.assertEqual("CONFIRMED_LIGHTWEIGHT", q1["state"])
        self.assertTrue(q1["derived"])
        self.assertEqual("NOT_ISSUED", views["formal_gate_state"])

    def test_review_builds_without_formal_runtime(self):
        result = build_lightweight_review(candidate())
        self.assertEqual("LIGHTWEIGHT_PRODUCT", result["execution_mode"])
        self.assertEqual("NOT_REQUESTED", result["formal_runtime_status"])
        self.assertFalse(result["execution_authorization"])
        self.assertEqual("NOT_ISSUED", result["gates"]["formal_gate_state"])

    def test_lightweight_session_reloads_decisions_without_gate_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Decision Log.md"
            path.write_text("# Decisions\n", encoding="utf-8")
            (Path(directory) / "brief.md").write_text("Human confirms scope", encoding="utf-8")
            session = start_lightweight_product(candidate(), project_ref="P1", decision_file=path)
            session.confirm(gate_id="HG-Q1", decision="CONFIRM", decision_scope="scope",
                            source_refs=["brief.md"], next_action="requirements",
                            decision_text="Human confirms scope",
                            human_source={"path": "brief.md", "quote": "Human confirms scope", "turn_ref": "T1"})
            result = session.review()
            q1 = next(row for row in result["gates"]["gates"] if row["gate_id"] == "HG-Q1")
            self.assertEqual("CONFIRMED_LIGHTWEIGHT", q1["state"])
            self.assertEqual("NOT_REQUESTED", result["formal_runtime_status"])

    def test_old_candidate_decision_is_not_currently_effective(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Decision Log.md"
            path.write_text("# Decisions\n", encoding="utf-8")
            (Path(directory) / "brief.md").write_text("Human confirms scope", encoding="utf-8")
            session = start_lightweight_product(candidate(), project_ref="P1", decision_file=path)
            record = session.confirm(gate_id="HG-Q1", decision="CONFIRM", decision_scope="scope",
                                     source_refs=["brief.md"], next_action="requirements",
                                     decision_text="Human confirms scope",
                                     human_source={"path": "brief.md", "quote": "Human confirms scope", "turn_ref": "T1"})
            record["candidate_hash"] = "stale"
            rows = read_lightweight_decisions(path)
            rows[0]["candidate_hash"] = "stale"
            views = derive_gate_views(candidate(), decisions=rows, project_ref="P1", workspace=directory)
            q1 = next(row for row in views["gates"] if row["gate_id"] == "HG-Q1")
            self.assertNotEqual("CONFIRMED_LIGHTWEIGHT", q1["state"])

    def test_downstream_gate_waits_for_upstream_confirmation(self):
        views = derive_gate_views(candidate())
        q2 = next(row for row in views["gates"] if row["gate_id"] == "HG-Q2")
        self.assertEqual("NOT_STARTED", q2["state"])
        self.assertIn("UPSTREAM_PRODUCT_CONFIRMATION_REQUIRED", q2["diagnostics"])


if __name__ == "__main__":
    unittest.main()
