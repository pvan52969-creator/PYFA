# Active Decision Reader 02

The exact Durable Decision V1 contract in `decision-authority-contract.md` remains
unchanged. The existing HumanDecisionPort APPLIED receipt is the sole decision
owner. No new store, writer, authority, migration or execution permission exists.

## API

Import `read_active_decisions`, `derive_active_decisions`, `ActiveDecisionView`
from `aipe_vnext_m2.inspection.active_decisions`.

`read_active_decisions(workspace_root=..., candidate_id=...,
production_binding=..., review_context_id=None, runtime=None)` invokes fresh
Runtime Authority Inspection. The optional runtime is observational only.
Inspection discovers/validates identity, receipts, transactions, Candidate and
binding. Its compatible additive `durable_decision_facts` and
`retained_review_contexts` fields copy already-validated closed receipts inside
its stable-read window. Reader performs no filesystem reads or discovery.

`derive_active_decisions(inspection, review_context_id=None)` is the reusable
pure projector of a RuntimeAuthorityInspection value. Like that value, this is a
snapshot, not cryptographically sealed authority or a live authorization token.
Do not deserialize arbitrary JSON and treat it as fresh production evidence.
Cached snapshots describe their original inspection, not later workspace state.
The production reader entry obtains the inspection itself.

## State and exact scope

NEW is independent. Explicit exact-scope SUPERSEDE chains retain all historical
nodes; terminal nodes alone are ACTIVE. REAFFIRM preserves identity/payload and
is a REAFFIRMED evidence event in the original decision's lineage, not another
active business decision. Old reaffirmations stay attached to a later superseded
node. When reaffirm and supersede coexist, existing monotonic Candidate version
or same exact Candidate/Gate source revision must prove reaffirm preceded
replacement; otherwise the snapshot is unresolved. No receipt/mtime/chat order
or text similarity decides anything.

V1 schema and `validate_relations` are reused unchanged. Missing, malformed,
self-referential, cyclic, cross-project, conflicting or incompatible relations
fail closed. Different scope kinds retain `UNRESOLVED_SCOPE_OVERLAP`; different
exact targets of the same kind retain `INCOMPATIBLE_SCOPE`. Conservative failure
is snapshot-wide, including disconnected nodes, and cannot silently promote a
possibly affected decision. This is a reader confidence boundary, not a new
business conflict rule. Independent NEW statements are never semantically merged.

PROJECT applies to the exact inspected composite project identity. ARTIFACT only
supports PRODUCT_CANDIDATE with exact id/version/hash. Default relevance is the
inspected current Candidate. GATE requires exact Candidate, Gate ID and source
revision; without an explicit verified context its ACTIVE state is preserved with
ACTIVE_BUT_APPLICABILITY_UNRESOLVED.

An optional `review_context_id` selects exactly one retained, closed Human review
context exposed by inspection. It sets the relevant Candidate and Gate tuple for
that explicit context, including historical review contexts. APPLICABLE then means
applicable **to that selected retained review**, not usable at the current Gate
or current execution cursor. An unknown context yields UNRESOLVED. No generic
Gate-current model, latest receipt heuristic, or current Gate acceptance is
provided. Downstream requesting current execution Gate applicability must leave
it unresolved unless a separately governed execution context is available.

## Output and downstream contract

`ActiveDecisionView` is a frozen JSON value; `to_dict()` returns a detached copy.
The JSON schema version is AIPE_ACTIVE_DECISION_VIEW_V1; authority_class is
DERIVED_READ_ONLY_VIEW. Fields:

- status: COMPLETE or UNRESOLVED (authority/graph derivation, not applicability).
- identity, input_manifest_hash: inspection identity and stable input fingerprint.
- active_decisions / historical_decisions: exact V1 event fields plus status,
  history_status, source_refs, lineage and applicability.
- each lineage: oldest-first ancestor_decision_ids, superseded_by, reaffirmations
  (full V1 audit events with status REAFFIRMED).
- unresolved_decisions: identity/ref/reason locators; rejected payloads are not
  presented as usable business decisions.
- lineage: all validated operation edges with event hashes and Human evidence.
- authority_refs: inspection source references and their hash/validation evidence.
- applicability_context: explicit context selection and relevant Candidate.
- diagnostics, inspection_diagnostics on failure, limitations.
- execution_continuability and runtime_capabilities: copied inspection diagnostics,
  never recomputed, restored or issued by Reader.

Requirement, Implementation and Validation projections select ACTIVE rows whose
applicability.status is APPLICABLE, then consume decision_payload, decision_type,
scope, source_human_authority, source_refs and lineage. No receipt or
HumanDecisionPort schema access is necessary. Gate-context selection must match
the projection's actual requested context; unresolved applicability is not true.
No downstream Role implementation is changed in this batch.

Legacy Gate ACCEPT/reconfirmation remain auditable inspection sources but have no
Durable event and never enter these lists. Q2 restart can return active project
decisions while completion_authorization is ABSENT and execution_continuability
is RUNTIME_RECONSTRUCTION_REQUIRED. Reader never constructs Runtime or Host,
repairs transactions, mutates files, advances Gates or resumes execution.
