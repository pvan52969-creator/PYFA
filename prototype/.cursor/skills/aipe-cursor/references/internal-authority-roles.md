# Internal Authority Roles — AIPE_ROLE_AUTHORITY_V1

Current implementation: `production/role_authority.py`, with optional owner scope hooks in `kernel/authority_scope.py`, PathWritePolicy, CandidateRepository and HumanDecisionPort. This is a bounded in-process workflow contract, not global RBAC or an OS sandbox.

## Entry and identity

`WorkingContext.requirement_authority(production_root=..., draft_root=..., evidence_root=..., protected_roots=..., applicable_artifacts=())` issues the fixed REQUIREMENT capability from one owner-assembled E1 view. No `role="AUDIT"` parameter exists. Trusted orchestration supplies disjoint ownership roots and approved authority roots. Canonical Candidate repository, Human Port root and accepted-decisions are additionally protected. Bootstrap root ownership and envelope origin remain SOFT_BOUNDARY; the existing envelope guard checks scope/hash/expiry, not a new signature authority.

`RoleExecution` is sealed process-locally. A serialized descriptor or mutated role is not a capability. It is not restart/resume authority; do not persist it as an execution token. Current binding/candidate mismatch fails closed. Reassembly refreshes the complete context at each use; Decision and Convention never use separate consumer scans.

## Contract and operations

`role_contract(role)` returns the versioned, hashed machine-readable contract: readable/writable domains, decision/validation/evidence/approval authority, forbidden operations, handoffs and provenance. Five roles:

- REQUIREMENT: draft requirement artifacts and requirement provenance; no production write or canonical Candidate mutation.
- IMPLEMENTATION: authorized production root and implementation evidence; no approved Requirement or Durable Decision mutation.
- VALIDATION: read/execute/observe and validation result; no subject or fixture repair during a run.
- AUDIT: read subject/evidence and emit audit judgement/finding; no missing implementation evidence injection.
- CORRECTIVE: envelope-scoped production repair tied to a Validation/Audit finding, preserving original evidence; no independent final PASS.

All five request Human decisions and consume advisory Convention. None approve Requirement, change/supersede Durable Decision, close findings or issue independent final PASS through this API. These operations stay with existing external Human/finalization contracts. Validation/Audit produce scoped observations only; text claims do not confer authority.

## Selected HARD boundaries

`activate()` scopes existing PathWritePolicy and CandidateRepository checks. `write_text(..., decision_need=...)` requires classification before writing, permits only inheritance or a bounded local choice, then enters the scope and uses the real ShadowWriter. Human-required results cannot write; successful choices/reasons are recorded as role-typed evidence, never Durable Decisions. Canonical Candidate writes and HumanDecisionPort.submit are denied inside Agent role scope; formal Human transactions occur separately through the unchanged provenance-bound entry. Valid draft changes are proposed for formal review, not written straight into an approved Candidate.

`emit()` permits only the role's evidence kind, writes content-addressed evidence, and refuses conflicting history. Handoff verifies issued evidence integrity and subject/actual production artifact identity. Validation/Audit check immutable production files at use and scope exit; direct I/O bypass can be detected but is not prevented or rolled back by an OS sandbox.

Read domains, arbitrary shell/direct I/O, unscoped legacy entries and trusted Python internal access remain SOFT. Do not describe local owner checks as total safety isolation. No global interception, RoleRegistry, AuthorityStateStore or new approval system exists.

## Handoff

Allowed: Requirement→Implementation; Implementation→Validation; Validation→Corrective/Audit; Audit→Corrective; Corrective→Validation/Audit. Each carries candidate/subject/artifact identity, source/target role, authority scope, evidence refs, findings/open questions, DecisionContext identity and Convention refs. Target consumer context is freshly assembled. Implementation/Corrective require the existing AuthorizedEnvelopeGuard; Corrective also requires issued finding lineage. Validation/Audit receive no writable subject domains.

Handoff does not establish reviewer independence. Independent context/provider/final authority remain outside Batch 1. Human risk questions never become waivers. Missing evidence produces an audit observation such as EVIDENCE_INSUFFICIENT, not invented producer evidence. Fixture correction requires a separate authorized Corrective flow; it cannot be performed during the validation run to make that run pass.

## Compatibility

No schema migration or historical artifact rewrite. Old entries retain E1 behavior; only explicit role-scoped work receives these additional checks. Role contract is code plus this reference, not a new persisted schema/store. No SKILL productization, unified outcomes, provider platform or recovery engine is added.

## Bounded corrective IR-01 / IR-02

Implementation/Corrective capabilities seal the complete validated execution envelope. Handoff records its identity; refresh/classify preserve its constraints without extending expiry. Active RoleExecution.check_path_write reuses AuthorizedEnvelopeGuard for production scope/hash/delta/expiry on every authorized subject write. ShadowWriter performs the same policy check again after temporary-file fsync, immediately before atomic replacement. Expiry <= current time is denied; invalid temporal forms fail closed. Valid or non-expiring envelopes retain their existing behavior. A rejected final replacement leaves the previous target unchanged and removes its temporary file. Evidence writes do not grant subject authority. This does not globally intercept shell/direct I/O or make wall-clock checks and filesystem operations transactional.

Trusted workflow may supply applicable_artifacts as exact typed artifact_type + artifact_ref (project/ref/sha256 and optional contract_version). The entry uses E1 WorkingContext assembly to validate current artifact identities. The resulting sealed role and authority_scope retain them through refresh/classify/handoff; the E1 Convention Projection revalidates on each assembly. Mutable caller input cannot alter the sealed context. Missing context never implies project-wide applicability. A changed source hash fails closed; no historical authority token or new store is created.
