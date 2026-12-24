"""Production Q4 canonicalization; explicit historical Q3 shadow compatibility."""

from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping, Sequence

import jsonschema
import yaml

from aipe_vnext_m2.gates.contracts import canonical_hash, validate_packet_integrity
from aipe_vnext_m2.product.contracts import validate_candidate_artifact

from .contracts import candidate_ref, decision_bindings, validate_execution_binding


class CanonicalizationRejected(ValueError):
    pass


def _decision_hash(decision: Mapping[str, Any]) -> str:
    value = deepcopy(dict(decision))
    value.pop("decision_hash", None)
    return canonical_hash(value)


def make_q3_shadow_decision(
    packet: Mapping[str, Any], *, decision_id: str, outcome: str, decided_at: str,
) -> dict[str, Any]:
    value = {
        "schema_version": "AIPE_M2_SHADOW_GATE_DECISION_V1",
        "decision_id": decision_id,
        "gate_id": "HG-Q3",
        "candidate_ref": deepcopy(packet["candidate_ref"]),
        "packet_id": packet["packet_id"],
        "packet_hash": packet["packet_hash"],
        "decision_content_set_hash": packet["trace_anchors"]["decision_content_set_hash"],
        "completion_receipt_hash": packet["trace_anchors"]["completion_receipt_hash"],
        "active_execution_binding_hash": packet["trace_anchors"]["active_execution_binding_hash"],
        "reviewed_artifact_refs": list(packet["review_artifact_refs"]) + list(packet["prototype_refs"]),
        "outcome": outcome,
        "decided_at": decided_at,
        "provenance": "R8_SYNTHETIC_SHADOW_Q3_VALIDATION",
        "authority_class": "NON_AUTHORITATIVE",
        "activation_state": "NOT_ACTIVE",
        "real_human_decision": False,
    }
    value["decision_hash"] = _decision_hash(value)
    return value


class CanonicalBaselineRepository:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.baselines = self.root / "canonical-baselines"
        self.decisions = self.root / "q3-decisions"
        self.baselines.mkdir(exist_ok=True)
        self.decisions.mkdir(exist_ok=True)

    @staticmethod
    def _safe_id(value: str) -> str:
        if not value or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_:.-" for char in value):
            raise CanonicalizationRejected("UNSAFE_CANONICAL_IDENTITY")
        return value

    @staticmethod
    def _write_atomic(path: Path, value: Mapping[str, Any]) -> None:
        data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
        fd, name = tempfile.mkstemp(prefix=".r8-canonical-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    @staticmethod
    def _schema() -> Mapping[str, Any]:
        path = Path(__file__).resolve().parents[4] / "contracts/schemas/AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1.yaml"
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    @classmethod
    def validate_baseline(cls, value: Mapping[str, Any]) -> dict[str, Any]:
        baseline = deepcopy(dict(value))
        expected = baseline.pop("baseline_hash", None)
        if expected != canonical_hash(baseline):
            raise CanonicalizationRejected("CANONICAL_BASELINE_INTEGRITY_INVALID")
        baseline["baseline_hash"] = expected
        errors = list(jsonschema.Draft202012Validator(cls._schema()).iter_errors(baseline))
        if errors:
            raise CanonicalizationRejected(f"CANONICAL_BASELINE_SCHEMA_INVALID:{errors[0].json_path}")
        return baseline

    def canonicalize(
        self, candidate_value: Mapping[str, Any], packet: Mapping[str, Any], decision: Mapping[str, Any], *,
        accepted_decisions: Sequence[Mapping[str, Any]], active_execution_binding: Mapping[str, Any],
        completion_receipt: Mapping[str, Any], created_at: str,
    ) -> dict[str, Any]:
        if packet.get("mode") not in {"SHADOW", "SHADOW_REPLAY", "SYNTHETIC_SHADOW"} or candidate_value.get("metadata", {}).get("lifecycle_policy") == "Q4_ENABLED":
            raise CanonicalizationRejected("LEGACY_Q3_CANONICALIZATION_HISTORICAL_SHADOW_ONLY")
        candidate = validate_candidate_artifact(candidate_value)
        bindings = decision_bindings(accepted_decisions)
        binding = validate_execution_binding(active_execution_binding, candidate, accepted_decisions)
        decision_id = self._safe_id(str(decision.get("decision_id", "")))
        decision_path = self.decisions / f"{decision_id}.json"
        if decision_path.exists():
            stored = json.loads(decision_path.read_text(encoding="utf-8"))
            if canonical_hash(stored) != canonical_hash(decision):
                raise CanonicalizationRejected("Q3_DECISION_ID_TAMPERED_REPLAY")
            baseline_path = self.baselines / f"CANONICAL::{candidate['candidate_id']}::{candidate['candidate_version']:08d}.json"
            if not baseline_path.exists():
                raise CanonicalizationRejected("CANONICALIZATION_TRANSACTION_CLOSURE_INVALID")
            return {"status": "DUPLICATE_NO_OP", "baseline": self.validate_baseline(json.loads(baseline_path.read_text(encoding="utf-8")))}
        reasons: list[str] = []
        if candidate["maturity"] != "FULL_PRODUCT_CANDIDATE":
            reasons.append("Q3_REQUIRES_FULL_PRODUCT_CANDIDATE")
        if not validate_packet_integrity(packet) or packet.get("gate_id") != "HG-Q3":
            reasons.append("Q3_PACKET_INTEGRITY_INVALID")
        if packet.get("readiness") != "READY_FOR_REVIEW" or not packet.get("transition_allowed"):
            reasons.append("Q3_PACKET_NOT_READY")
        if packet.get("candidate_ref") != candidate_ref(candidate) or decision.get("candidate_ref") != candidate_ref(candidate):
            reasons.append("Q3_CANDIDATE_BINDING_STALE")
        if decision.get("decision_hash") != _decision_hash(decision):
            reasons.append("Q3_DECISION_INTEGRITY_INVALID")
        if decision.get("gate_id") != "HG-Q3" or decision.get("packet_hash") != packet.get("packet_hash"):
            reasons.append("Q3_PACKET_BINDING_STALE")
        if decision.get("outcome") != "ACCEPT":
            reasons.append("Q3_OUTCOME_DOES_NOT_CANONICALIZE")
        if decision.get("activation_state") != "NOT_ACTIVE" or decision.get("real_human_decision") is not False:
            reasons.append("REAL_Q3_DECISION_FORBIDDEN")
        semantic_hash = canonical_hash(bindings)
        if packet.get("trace_anchors", {}).get("decision_content_set_hash") != semantic_hash or decision.get("decision_content_set_hash") != semantic_hash:
            reasons.append("Q3_ACCEPTED_DECISION_SET_STALE")
        if packet.get("trace_anchors", {}).get("active_execution_binding_hash") != binding["binding_hash"] or decision.get("active_execution_binding_hash") != binding["binding_hash"]:
            reasons.append("Q3_ACTIVE_EXECUTION_BINDING_STALE")
        completion_hash = completion_receipt.get("completion_receipt_hash")
        if packet.get("trace_anchors", {}).get("completion_receipt_hash") != completion_hash or decision.get("completion_receipt_hash") != completion_hash:
            reasons.append("Q3_COMPLETION_EVIDENCE_STALE")
        if reasons:
            raise CanonicalizationRejected(";".join(reasons))

        baseline_id = f"CANONICAL::{candidate['candidate_id']}::{candidate['candidate_version']:08d}"
        baseline = {
            "schema_version": "AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1",
            "canonical_baseline_id": baseline_id,
            "source_candidate_ref": candidate_ref(candidate),
            "source_repository_identity": binding["repository_identity"],
            "source_lineage_identity": binding["lineage_identity"],
            "accepted_decision_bindings": bindings,
            "accepted_decision_semantic_set_hash": semantic_hash,
            "hg_q3_gate_decision_id": decision_id,
            "hg_q3_gate_decision_hash": decision["decision_hash"],
            "hg_q3_review_packet_id": packet["packet_id"],
            "hg_q3_review_packet_hash": packet["packet_hash"],
            "completion_receipt_hash": completion_hash,
            "active_execution_binding_id": binding["binding_id"],
            "active_execution_binding_hash": binding["binding_hash"],
            "canonicalization_provenance": "R8_ISOLATED_SHADOW_CANONICALIZATION",
            "created_at": created_at,
            "lifecycle": "IMMUTABLE_ACCEPTED",
        }
        baseline["baseline_hash"] = canonical_hash(baseline)
        baseline = self.validate_baseline(baseline)
        baseline_path = self.baselines / f"{baseline_id}.json"
        if baseline_path.exists():
            raise CanonicalizationRejected("CANONICAL_BASELINE_ID_COLLISION")
        # Decision is written last only after the immutable baseline is fully validated.
        # A visible decision therefore always has a corresponding baseline.
        self._write_atomic(baseline_path, baseline)
        try:
            self._write_atomic(decision_path, decision)
        except Exception:
            baseline_path.unlink(missing_ok=True)
            raise
        return {"status": "CANONICALIZED", "baseline": deepcopy(baseline), "hg_d1_executed": False}

    def _persist_formal_q3_acceptance(self, *args, **kwargs):
        raise CanonicalizationRejected("Q3_FINAL_CANONICALIZATION_REMOVED_REQUIRE_Q4")

    def _persist_formal_q4_acceptance(self, candidate, packet, evidence, *, runtime, q3_fact, prototype):
        from datetime import datetime, timezone
        from aipe_vnext_m2.gates.formal import FormalHumanDecisionEvidence, _EVIDENCE_SEAL, _ISSUED
        issued = _ISSUED.get(id(evidence))
        if (type(evidence) is not FormalHumanDecisionEvidence or evidence._seal is not _EVIDENCE_SEAL
                or not issued or issued[0]() is not evidence or issued[1] != evidence.evidence_hash
                or evidence._runtime is not runtime or runtime._canonical_repository is not self
                or evidence.gate_id != "HG-Q4" or evidence.outcome != "ACCEPT"):
            raise CanonicalizationRejected("CANONICAL_Q4_HUMAN_EVIDENCE_REQUIRED")
        runtime.require_no_unresolved_material_revision()
        if packet != runtime._packets.get("HG-Q4") or packet["packet_hash"] != evidence.packet_hash:
            raise CanonicalizationRejected("Q4_PACKET_BINDING_STALE")
        runtime._validate_product_projection(packet, candidate)
        if prototype != packet["trace_anchors"].get("prototype_review"):
            raise CanonicalizationRejected("Q4_PROTOTYPE_BINDING_STALE")
        if q3_fact != runtime.require_q3_acceptance():
            raise CanonicalizationRejected("Q3_ACCEPTANCE_BINDING_STALE")
        context = runtime._q3_context
        bindings = decision_bindings(context["accepted_decisions"])
        binding = validate_execution_binding(context["active_execution_binding"], candidate, context["accepted_decisions"])
        q3 = q3_fact["decision"]
        q3_packet = runtime._packets["HG-Q3"]
        if (q3["completion_receipt_hash"] != context["completion_receipt"]["completion_receipt_hash"]
                or q3["decision_content_set_hash"] != canonical_hash(bindings)):
            raise CanonicalizationRejected("Q4_COMPLETION_CHAIN_STALE")
        decision = {"gate_id": "HG-Q4", "decision_id": evidence.response_id, "outcome": "ACCEPT",
                    "packet_hash": packet["packet_hash"], "candidate_ref": candidate_ref(candidate),
                    "formal_human_evidence_hash": evidence.evidence_hash, "prototype_review_hash": canonical_hash(prototype)}
        decision["decision_hash"] = canonical_hash(decision)
        baseline_id = f"CANONICAL::{candidate['candidate_id']}::{candidate['candidate_version']:08d}"
        value = {
            "schema_version": "AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1", "lifecycle_policy": "Q4_ENABLED",
            "canonical_baseline_id": baseline_id, "source_candidate_ref": candidate_ref(candidate),
            "source_repository_identity": binding["repository_identity"], "source_lineage_identity": binding["lineage_identity"],
            "accepted_decision_bindings": bindings, "accepted_decision_semantic_set_hash": canonical_hash(bindings),
            "hg_q3_gate_decision_id": q3["decision_id"], "hg_q3_gate_decision_hash": q3["decision_hash"],
            "hg_q3_review_packet_id": q3_packet["packet_id"], "hg_q3_review_packet_hash": q3_packet["packet_hash"],
            "hg_q4_gate_decision_id": decision["decision_id"], "hg_q4_gate_decision_hash": decision["decision_hash"],
            "hg_q4_review_packet_id": packet["packet_id"], "hg_q4_review_packet_hash": packet["packet_hash"],
            "accepted_prototype": deepcopy(prototype),
            "completion_receipt_hash": context["completion_receipt"]["completion_receipt_hash"],
            "active_execution_binding_id": binding["binding_id"], "active_execution_binding_hash": binding["binding_hash"],
            "canonicalization_provenance": "FORMAL_HG_Q4_ACCEPTANCE", "created_at": datetime.now(timezone.utc).isoformat(),
            "lifecycle": "IMMUTABLE_ACCEPTED",
        }
        value["baseline_hash"] = canonical_hash(value)
        value = self.validate_baseline(value)
        path = self.baselines / (baseline_id + ".json")
        decision_path = self.root / ("q4-" + canonical_hash(decision["decision_id"]) + ".json")
        if decision_path.exists():
            if json.loads(decision_path.read_text()) != decision or not path.exists():
                raise CanonicalizationRejected("Q4_DECISION_TAMPERED_REPLAY")
            return {"status": "DUPLICATE_NO_OP", "baseline": self.read(baseline_id)}
        if path.exists():
            raise CanonicalizationRejected("CANONICALIZATION_RECOVERY_REQUIRED")
        from aipe_vnext_m2.production.execution_admission import admit
        admit(runtime,'Q4_CANONICAL_COMMIT')
        self._write_atomic(path, value)
        try:
            self._write_atomic(decision_path, decision)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return {"status": "CANONICALIZED", "candidate": deepcopy(candidate), "baseline": value,
                "accepted_decision": decision, "hg_d1_executed": False, "build_authorized": False}

    def require_engineering_baseline(self, baseline_id, *, consumer_policy):
        if consumer_policy != "Q4_ENABLED":
            raise CanonicalizationRejected("LEGACY_CONSUMER_REQUIRES_UPGRADE")
        value = self.read(baseline_id)
        if value.get("lifecycle_policy") != "Q4_ENABLED" or value.get("canonicalization_provenance") != "FORMAL_HG_Q4_ACCEPTANCE":
            raise CanonicalizationRejected("ENGINEERING_REQUIRES_Q4_CANONICAL_BASELINE")
        path = self.root / ("q4-" + canonical_hash(value["hg_q4_gate_decision_id"]) + ".json")
        if not path.exists() or json.loads(path.read_text())["decision_hash"] != value["hg_q4_gate_decision_hash"]:
            raise CanonicalizationRejected("CANONICALIZATION_TRANSACTION_CLOSURE_INVALID")
        from aipe_vnext_m2.prototype.lifecycle import _files
        prototype = value["accepted_prototype"]
        if _files(Path(prototype["artifact_root"])) != prototype["files"]:
            raise CanonicalizationRejected("ACCEPTED_PROTOTYPE_CONTENT_STALE")
        decision = json.loads(path.read_text())
        if (decision['decision_hash'] != canonical_hash({k:v for k,v in decision.items() if k != 'decision_hash'})
                or decision['packet_hash'] != value['hg_q4_review_packet_hash']
                or decision['candidate_ref'] != value['source_candidate_ref']
                or decision['prototype_review_hash'] != canonical_hash(value['accepted_prototype'])):
            raise CanonicalizationRejected("Q4_BASELINE_BINDING_TAMPERED")
        return value

    def count(self) -> int:
        return len(tuple(self.baselines.glob("*.json")))

    def read(self, baseline_id: str) -> dict[str, Any]:
        path = self.baselines / f"{self._safe_id(baseline_id)}.json"
        if not path.exists():
            raise CanonicalizationRejected("CANONICAL_BASELINE_NOT_FOUND")
        return self.validate_baseline(json.loads(path.read_text(encoding="utf-8")))
