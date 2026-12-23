# Revalidation scope and closure sufficiency

Owner: `production/revalidation_scope.py`; existing Corrective, Validation and shared Audit/CurrentIssueView closure owners consume it. No Scope Store or new issue lifecycle.

Corrective records the actual original and current production manifests, exact changed paths/digests, original finding and formal contract ref, corrected subject and delta identity. Validation receives this only through the sealed Corrective handoff. A caller-selected TARGETED label is not permission.

| Scope | Eligibility |
|---|---|
| TARGETED | Exact bounded local delta; complete protected ownership/dependency proof; no shared, authority, schema, evidence, cross-cutting or material flag; risk remains local/reversible |
| AFFECTED_SCOPE | Shared owner, authority, schema, evidence, cross-cutting impact or shared risk; include all declared dependent sets |
| FULL | Material boundary, global/irreversible risk, unknown paths/dependencies, absent policy or unbounded/no delta; include declared full set |

A formal minimum_scope is a floor. Missing metadata cannot downgrade to targeted. Unknown paths/dependencies select FULL but mark definition incomplete, so no closure is possible until a complete new formal definition is available. Authority/schema changes are at least affected; material changes require full. Artifact type alone does not override actual impact.

The pinned versioned contract's governance metadata declares path_contracts (owners, validation_sets, dependencies and typed impact booleans), dependency_validation_sets and full_validation_sets. This extends existing formal expected-behavior/source-ref ownership. It is not an inferred static dependency graph or an LLM relevance score. Caller declarations can raise scope but cannot establish completeness or lower the protected owner floor.

The derived decision exposes selected scope, reason, affected subjects, finding/corrective refs, dependency refs, risk factors, shared owners, escalation reasons, required sets, corrective generation and policy identity. Revalidation must preserve the original claim and all formal contract content except its execution-subject wrapper, per the Batch 2 reviewed closure contract.

A successful provider observation reports the actually executed validation_sets. All required sets must report PASS. Missing coverage or incomplete definition yields INVALID_EVIDENCE and cannot close the finding. Audit and CurrentIssueView recompute scope sufficiency from original/corrective/validation evidence; correct finding ID alone, different claim, stale delta or a failed-test-only rerun is insufficient. Providers remain evidence producers, not self-issued final PASS authority.

Closure preserves historical findings and remains independent of risk acceptance. Legacy evidence is readable; legacy evidence without exact original manifest/coverage cannot establish the new targeted closure contract. No migration rewrites old evidence.


## Corrective 01: dependency authority

AUTHORITATIVE changed paths are recomputed from original Validation and Corrective production manifests. Caller changed_paths, if present, must match. Ownership completeness is supplied by the trusted workflow's existing protected roots, using `validation-ownership.json` (AIPE_VALIDATION_OWNERSHIP_V1), pinned at Requirement entry and carried by sealed Role handoffs and emitted evidence. It binds project_ref/candidate_ref, complete=true, path_contracts, dependency_validation_sets and full_validation_sets; the full before/after subject file set must be covered. This is protected metadata, not a registry or a request-created Store. The workflow owns its correctness; a request cannot self-issue the pin. Unsupported direct filesystem writes remain a SOFT boundary.

DERIVED: scope, completeness and required sets. CALLER_ADVISORY: governance.path_contracts, dependency lists, risk flags and arbitrary pinned source declarations. Their hashes prove bytes, not ownership/completeness. They may escalate scope/required sets only. Missing trusted proof means FULL with incomplete definition, and closure is denied. Protected shared/authority/evidence/schema flags and actual production/inspection owner paths floor at AFFECTED_SCOPE; gate/schema paths and material boundaries floor at FULL. Referenced known consumers widen required coverage. Audit recomputes all of this; revalidation_scope_sufficient from a caller has no authority.

Protected full_validation_sets apply only to FULL scope. TARGETED/AFFECTED_SCOPE require the changed owners and their affected consumer sets, preserving isolation from unchanged unrelated owners. Protected owner/dependency names remain visible even when caller metadata lowballs them.
