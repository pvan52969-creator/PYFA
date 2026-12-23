#!/usr/bin/env python3
"""Verify the zero-argument active R7 binding as a normal runtime consumer."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import yaml


SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))


def _q2(binding):
    from aipe_vnext_m2.gates import GateReviewConsumer, initialize_shadow_runtime_gate_evidence_context

    candidate = binding.read_json("candidate")
    manifest = binding.read_json("decisions")
    global_context = binding.read_json("decision_content")
    decision_content = next(
        item["value"] for item in global_context["global"]
        if item["source_type"] == "ACCEPTED_DECISIONS"
    )
    r5 = binding.read_json("r5")
    projection = yaml.safe_load(binding._source_path("projection").read_text(encoding="utf-8"))
    projection["projection_hash"] = r5["projection_hash"]
    attention = yaml.safe_load(binding._source_path("attention").read_text(encoding="utf-8"))["items"]
    r6 = binding.read_json("r6")
    revalidation = binding.read_json("revalidation")
    r6["runtime_validation"].update(revalidation["runtime_revalidation"])
    r6["historical_run"] = revalidation["historical_run"]
    return GateReviewConsumer.q2(
        candidate,
        projection=projection,
        projection_binding=r5,
        prototype_evidence=r6,
        reconciliation=binding.read_json("reconciliation"),
        attention_items=attention,
        accepted_decisions=manifest["accepted_decisions"],
        accepted_decision_content=decision_content,
        trusted_evidence_context=initialize_shadow_runtime_gate_evidence_context(),
        mode="SHADOW_REPLAY",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("gate", choices=("q1", "q2"))
    args = parser.parse_args()
    from aipe_vnext_m2.gates import GateReviewConsumer
    from aipe_vnext_m2.governance.runtime_evidence import resolve_runtime_evidence_source_binding

    binding = resolve_runtime_evidence_source_binding()
    candidate = binding.read_json("candidate")
    packet = GateReviewConsumer.q1(candidate, mode="SHADOW") if args.gate == "q1" else _q2(binding)
    payload = {
        "gate": args.gate.upper(),
        "binding_id": binding.binding_id,
        "binding_hash": binding.binding_hash,
        "candidate_ref": binding.source_refs["candidate"],
        "source_identities": dict(binding.source_identities),
        "readiness": packet["readiness"],
        "activation_state": packet["activation_state"],
        "transition_allowed": packet.get("transition_allowed"),
        "trust_domain": packet["trace_anchors"]["evidence_trust_domain"],
    }
    print("R7_RUNTIME_CONSUMER_RESULT=" + json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if packet["readiness"] == "READY_FOR_REVIEW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
