# E2 Batch 2 — Validation execution semantics

Supported entry: `Role.validation_request(...)` → `Role.validate(request, ValidatorProvider)`; Audit consumes `Role.audit_evidence(refs, ...)`. `request.domain` may be VALIDATION or QUALIFICATION. Existing legacy Gate / graph / qualification owners retain their business status and enforcement; this is the new role-scoped entry, not a retrofit of every historical script.

`production/validation_semantics.py` is the single mapping contract. A derived result is immutable serialized data with a content identity; it is not an Outcome Store and carries no execution authorization.

| outcome_code | terminal (scoped attempt) | blocking | suggested next role |
|---|---|---|---|
| SUCCESS | true | false | NORMAL_PROGRESSION |
| SUCCESS_WITH_CONCERNS | true | false | NORMAL_PROGRESSION |
| NEEDS_HUMAN_DECISION | false | true | HUMAN |
| NEEDS_CORRECTIVE | true | true | CORRECTIVE |
| BLOCKED | false | true | STOP |
| INVALID_EVIDENCE | true | true | AUDIT |
| INTERRUPTED | false | true | STOP_RECOVERY_POLICY_REQUIRED |

Terminal describes result completeness in this scope, not final product acceptance or graph completion. All outcomes include domain, subject, evidence refs, failure classification, current issue refs, provenance, produced_by_role, produced_by_validator, diagnostics and next_required_role. `independent_final_success=false`, `execution_authorization=false`, `automatic_action=false` always. Validation produces its outcome; Audit produces its judgement. Implementation/Corrective cannot produce these outcomes. Corrective records only CORRECTIVE_ACTION_COMPLETED.

Legacy mapping is explicitly domain-qualified and requires verified evidence: NODE_BUSINESS PASS/PASS_WITH_GAPS → SUCCESS/SUCCESS_WITH_CONCERNS; FORMAL_GATE ACCEPT/ACCEPTED → scoped SUCCESS; REVISE → NEEDS_HUMAN_DECISION; REJECT → BLOCKED; NODE_CONTROL HUMAN_REQUIRED → NEEDS_HUMAN_DECISION, BLOCKED/EXTERNAL_WAIT → BLOCKED; HOST BLOCKED/INTERRUPTED → corresponding outcome. An evidence-backed explicit failure classification uses the centralized failure map. Other combinations return LEGACY_UNCLASSIFIED/BLOCKED. A bare FAIL/COMPLETE/ACCEPTED does not establish a product verdict. No history migration and no Gate status rename.

Preconditions run before the provider callback and before Audit evidence judgement. `ValidationPreconditionResult` contains check/status/source/required/blocking/diagnostic for authority integrity, exact project/candidate, production binding, runtime, loaded skill path, thread/task and platform provenance, provider capability, evidence root readiness, WorkingContext/Role readiness and pinned expected contract plus producer-side execution provenance from verified Role handoff. Existing RuntimeAuthorityInspection supplies persisted binding/runtime/authority checks. Existing CodexHumanDecisionAdapter supplies live transcript provenance read-only; it neither asks a question nor consumes a Human answer here. Inspection COMPLETE alone does not imply live platform readiness.

Missing required capabilities report UNSUPPORTED/UNVERIFIABLE_IN_CURRENT_ENVIRONMENT; invalid binding/provenance reports INVALID; aggregate readiness is NOT_READY. No callback runs. Both are BLOCKED, never product failure. Preconditions are evidence snapshots, not recovery permissions. E1 Inspection output/algorithm is unchanged.

Host capabilities are supplied by a bound trusted provider adapter, not independently discovered browser/service capabilities. Expected contracts are pinned versioned/approved workflow sources; a label does not create Human approval. Provider integrations must obtain these sources from their existing owner. This Batch adds no approval mechanism, cross-model dispatcher, recovery, waiver or release policy.
