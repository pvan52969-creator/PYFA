from __future__ import annotations

from typing import Any, Dict, Mapping

from aipe_vnext_m1.contracts import ContractValidator


class QuickProductConvergenceEntryBuilder:
    def __init__(self, validator: ContractValidator) -> None:
        self.validator = validator

    def build(self, *, entry_id: str, acceptance_reference: str, acceptance_status: str,
              product_scope: Mapping[str, Any], trace_reference: str, prototype_reference: str,
              prototype_hash: str, product_functional_baseline: Mapping[str, Any],
              protected_hashes: Mapping[str, str], blocking_reasons=(),
              trace_kind: str = "FEATURE", atomic_intent_catalog_ref: str = "",
              atomic_intent_catalog_hash: str = "") -> Dict[str, Any]:
        blockers = list(blocking_reasons)
        allowed = acceptance_status == "ACCEPTED" and not blockers and bool(prototype_reference and trace_reference)
        value = {
            "schema_version": "AIPE_PRODUCT_CONVERGENCE_ENTRY_V1.1", "entry_id": entry_id,
            "producer": {"convergence_profile": "QUICK", "producer_graph": "AIPE_QUICK_CONVERGENCE_GRAPH_V1",
                         "terminal_node": "PRODUCT_CONVERGENCE_ENTRY_ACCEPTED",
                         "acceptance_reference": acceptance_reference},
            "product_scope": dict(product_scope), "trace_model": {"kind": trace_kind, "trace_reference": trace_reference},
            "product_functional_baseline": dict(product_functional_baseline),
            "prototype": {"profile_uses_prototype_expression": True, "baseline_reference": prototype_reference,
                          "baseline_hash": prototype_hash},
            "acceptance": {"status": "ACCEPTED", "reference": acceptance_reference},
            "protected_hashes": dict(protected_hashes), "blocking_reasons": blockers, "entry_allowed": allowed,
        }
        if atomic_intent_catalog_ref or atomic_intent_catalog_hash:
            value["product_intent"] = {
                "atomic_intent_catalog_ref": atomic_intent_catalog_ref,
                "atomic_intent_catalog_hash": atomic_intent_catalog_hash,
                "completeness_gate": "MG-Q1_PRODUCT_INTENT_COMPLETENESS",
                "deferred_resolution_contract": {
                    "consumer": "PRODUCT_FUNCTIONAL_MODELING",
                    "resolve_at_target": "POST_Q1_PRODUCT_FUNCTIONAL_MODEL",
                },
            }
        if acceptance_status != "ACCEPTED":
            raise ValueError("QUICK_ENTRY_ACCEPTANCE_NOT_ACCEPTED")
        artifact_ids = {item.get("artifact_id") for item in product_functional_baseline.get("artifacts", ())}
        if artifact_ids != {
            "FEATURE_CATALOG_V1", "FEATURE_ACTION_MODEL_V1", "ROLE_FEATURE_PERMISSION_MATRIX_V1",
            "PAGE_FEATURE_MAPPING_V1", "JOURNEY_FEATURE_MAPPING_V1",
        }:
            raise ValueError("PRODUCT_FUNCTIONAL_BASELINE_INCOMPLETE")
        validation = self.validator.validate("AIPE_PRODUCT_CONVERGENCE_ENTRY_V1_1", value)
        if not validation.valid:
            raise ValueError("INVALID_PRODUCT_CONVERGENCE_ENTRY:" + ";".join(validation.findings))
        if not allowed:
            raise ValueError("PRODUCT_CONVERGENCE_ENTRY_BLOCKED")
        return value
