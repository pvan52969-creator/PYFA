"""Accepted R3/R4/R5 input loader shared by R6 preflight and the authorized run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


R3_RUN = "SHADOW-R3-20260829T012500Z"
R3_CANDIDATE = "R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z"
R5_ACCEPTED_RUN_DIR = "PROJECTION-R5-20260830T080000Z"
R5_ACCEPTED_TREE_HASH = "2825befa66d2cd80000f7ec57549c2ee1dd98b0ece57180743fc9cd36ec20ce1"


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def global_value(package: Mapping[str, Any], item_id: str) -> Any:
    for item in package.get("global", []):
        if item.get("item_id") == item_id:
            return item.get("value")
    raise ValueError(f"R3 context item missing: {item_id}")


def roots(implementation: Path) -> dict[str, Path]:
    values = {
        "accepted_r5": implementation / "M2-R5-HUMAN-REVIEW-PROJECTION-v0.1",
        "accepted_r4": implementation / "M2-R4-HOLISTIC-PRODUCT-CRITIC-v0.1",
        "accepted_r3": implementation / "M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1",
        "r2_extension": implementation / "M2-R2-AUTHORITY-VIEW-EXT-v0.1",
        "r2_parent": implementation / "M2-R2-GUARDRAIL-v0.1",
        "r1_parent": implementation / "M2-R1-CANDIDATE-v0.1",
        "r0_parent": implementation / "M2-R0-FOUNDATION-v0.1",
        "r4_1_deferred_workspace": implementation / "M2-R4.1-CRITIC-GUIDED-REVISION-v0.1",
        "source_current": Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
        "real_canary": Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
    }
    values["historical_failed_r6_run"] = implementation / "M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/shadow/prototype-runs/PROTOTYPE-R6-20260830T080856Z"
    values["historical_failed_r6_corrective_01_run"] = implementation / "M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-01"
    values["historical_failed_r6_corrective_02_run"] = implementation / "M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-02"
    values["historical_failed_r6_corrective_03_run"] = implementation / "M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-03"
    values["historical_failed_r6_corrective_05_run"] = implementation / "M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/shadow/prototype-runs/PROTOTYPE-R6-20260830TREAL-CORRECTIVE-05"
    return values


def accepted_inputs(implementation: Path) -> tuple[dict[str, Any], list[str]]:
    protected = roots(implementation); r3 = protected["accepted_r3"]; r4 = protected["accepted_r4"]; r5 = protected["accepted_r5"]
    candidate_path = r3 / "shadow/candidates" / R3_CANDIDATE / "versions/00000004/candidate.json"
    global_path = r3 / "shadow/runs" / R3_RUN / "context/global-context.json"
    freeze_path = r3 / "shadow/runs" / R3_RUN / "authority/run-authority-freeze.json"
    r4_binding_path = r4 / "shadow/binding/r4-shadow-binding.json"; r4_binding = read(r4_binding_path)
    r4_run_dir = str(r4_binding["critic_run_id"]).replace("::", "-")
    finding_path = r4 / "shadow/critic-runs" / r4_run_dir / "findings/finding-set.json"
    r5_binding_path = r5 / "shadow/bindings" / R5_ACCEPTED_RUN_DIR / "r5-shadow-binding.json"; r5_binding = read(r5_binding_path)
    if r5_binding.get("r5_tree_hash") != R5_ACCEPTED_TREE_HASH:
        raise ValueError("ACCEPTED_R5_TREE_HASH_MISMATCH")
    r5_run_dir = str(r5_binding["projection_run_id"]).replace("::", "-")
    projection_path = r5 / "shadow/projection-runs" / r5_run_dir / "human-review-projection.yaml"
    attention_path = r5 / "shadow/projection-runs" / r5_run_dir / "human-attention-items.yaml"
    import yaml
    global_context = read(global_path); freeze = read(freeze_path)
    values = {
        "candidate_value": read(candidate_path), "goal": global_value(global_context, "GLOBAL::GOAL"),
        "scope": global_value(global_context, "GLOBAL::INTENT").get("scope_names", []),
        "accepted_decisions": global_value(global_context, "GLOBAL::DECISIONS"),
        "authority_context": {
            "authority_snapshot_id": freeze["authority_snapshot_id"], "authority_snapshot_hash": freeze["authority_snapshot_hash"],
            "run_authority_freeze_id": freeze["run_authority_freeze_id"], "freeze_hash": freeze["freeze_hash"],
            "capability_context": global_value(global_context, "GLOBAL::PRODUCT_CAP"),
        },
        "r4_review_context": {"authority_class": "NON_AUTHORITATIVE_REVIEW_CONTEXT", "finding_set": read(finding_path)},
        "r5_review_context": {"authority_class": "NON_AUTHORITATIVE_REVIEW_CONTEXT", "projection": yaml.safe_load(projection_path.read_text(encoding="utf-8")), "attention_items": yaml.safe_load(attention_path.read_text(encoding="utf-8"))},
        "design_context": [
            {
                "design_context_ref": "AIPE_QUICK_RESPONSIVE_375_1440",
                "guidance": (
                    "Mobile 375px and Desktop 1440px; every rendered nav anchor must remain "
                    "visible and inside the viewport, and a primary action must remain reachable"
                ),
            },
            {"design_context_ref": "AIPE_R6_BASIC_ACCESSIBILITY", "guidance": "semantic controls, reachable primary actions, readable content"},
        ],
    }
    paths = [candidate_path, global_path, freeze_path, r4_binding_path, finding_path, r5_binding_path, projection_path, attention_path]
    values["source_paths"] = [str(path) for path in paths]
    return values, [str(path) for path in paths]
