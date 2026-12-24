# AIPE 5.1 E1 — Durable Decision Contract V1

## Authority boundary and existing owner

`FORMAL_HUMAN_GATE_AUTHORITY` accepts the exact Candidate / definition / prototype /
baseline presented at a Gate. Gate ACCEPT does **not** declare independently
identified constraints that persist across later Candidates. Candidate lineage,
Gate revision and receipt ordering prove acceptance provenance, not business
supersession. Existing `accepted-decisions` names do not change that meaning.

`DURABLE_PROJECT_DECISION` is a separately typed accepted payload in the existing
`HumanDecisionPort` APPLIED receipt's `result.durable_decision`. Its operation and
statement must occur explicitly in the observed Human ACCEPT input. This owner
already owns the cross-Gate envelope → response → COMMITTED journal → accepted
result → APPLIED receipt transaction. No new store, authority registry, approval
port or Candidate mutation path exists. The existing per-Gate accepted facts stay
unchanged; their type and lifecycle do not become Durable Decisions.

The input is exactly `ACCEPT`, a newline, `AIPE_DURABLE_DECISION_V1`, a newline,
and one JSON request satisfying `contracts/schemas/AIPE_DURABLE_DECISION_V1.yaml`.
One ACCEPT carries at most one operation. No natural-language extraction, title
identity, Agent interpretation injection, transcript backfill or summary parsing
is supported. The production Adapter still observes and verifies the Human turn;
the contract does not accept arbitrary caller-supplied approval evidence.

## Request and persisted event

Request fields: `schema_version`, `decision_type`, `decision_payload.statement`,
`scope`, `relation`. Types are ARCHITECTURE, SCOPE, PRODUCT_BEHAVIOR, BUSINESS_RULE,
CONSTRAINT. The statement is a nonblank exact Human-authored project constraint.
Downstream can consume the statement and typed context without extracting an
entire Candidate or looking up chat history. V1 does not claim to prove natural
language equivalence or consistency between independent NEW statements.

The persisted event uses `AIPE_DURABLE_DECISION_EVENT_V1` and its independently
validated schema. It adds `authority_type`, `decision_id`, `decision_hash`,
`source_human_authority`, `event_hash`. The source includes project/session identity,
exact Candidate ref, Gate revision, packet/context/binding hashes, response ID/hash,
commit ID, evidence hash and exact receipt ref. Response and journal are resolved
by the existing receipt owner/Batch 1 validators, not a second discovery routine.

NEW and SUPERSEDE identity is `DURABLE::` plus canonical_hash of the exact request
and source authority. Decision hash covers identity, type, payload and scope.
Event hash covers the entire event except itself. Receipt verification recomputes
the exact event from the retained canonical Human envelope and evidence; merely
rehashing a changed payload is insufficient. No time, mtime, file iteration order
or conversational context supplies identity or relations.

## Operations and history

* NEW creates an independently identified constraint; it replaces nothing, even
  when text or scope is identical to another decision.
* REAFFIRM requires `reaffirms_decision_id` and `predecessor_hash`. Identity, hash,
  type, statement and scope must equal the predecessor. A new audit event retains
  the fresh Human response/journal/receipt evidence; no new business semantics or
  decision revision is created. A writer rejects reaffirmation of an already
  superseded constraint; reaffirmation never reactivates historical authority.
* SUPERSEDE requires `supersedes_decision_id` and `predecessor_hash`. Only explicit
  whole exact-scope replacement is supported. When its transaction is APPLIED,
  the old identity is semantically HISTORICAL/SUPERSEDED and the new identity is
  ACTIVE unless subsequently explicitly superseded. No old bytes are modified.
  These are contract meanings; this task does not assemble an active view.

Missing/nonexistent/unclosed predecessor, cross-project references, hash mismatch,
self-loop, multi-hop cycle, malformed relation, incompatible exact scope and
competing whole-scope successors fail closed before transaction reservation.
Exact replay retains the existing replay rejection; it cannot create another event.
The relation validator accepts unordered history and follows only explicit edges.

`reconfirmation=True` on a Gate fact means Human confirmed the reviewed object
again. It does not reaffirm, supersede or replace any Durable Decision. A Human
may explicitly attach an operation to that new acceptance, but the operation is
independent of the Gate reconfirmation flag.

## Typed scopes and deliberately unresolved cases

PROJECT uses existing `product_session_id`, inspection `workspace_identity` and
`candidate_id` as a composite exact project ref. This is the supported existing
project identity, not a new global project identifier or relocation capability.
ARTIFACT currently supports only `PRODUCT_CANDIDATE` with the canonical Candidate
id/version/hash. GATE includes Gate ID, source revision and the exact Candidate
ref. NEW ARTIFACT/GATE must target the object currently reviewed. A later explicit
relation may target the predecessor's retained exact scope.

Distinct scoped NEW decisions can coexist. V1 does not assume every one-to-many
business relationship is illegal: exact same-scope whole replacements conflict;
cross-scope partial replacement/splitting returns `UNRESOLVED_SCOPE_OVERLAP` when
scope kinds differ, and different exact targets of the same kind are incompatible.
V1 cannot prove a partition of a PROJECT constraint into artifact/Gate scopes, so
it does not allow such branches to claim full supersession. Partial replacement
requires a future approved contract; no general policy DSL is introduced.

FEATURE, REQUIREMENT, PAGE, SURFACE, ROLE and arbitrary semantic scopes are absent.
Other artifact families are not assumed equivalent to canonical Candidate refs.

## Inspection, transaction safety and backward compatibility

The writer runs fresh Runtime Authority Inspection under the existing submission
lock before PROCESSING. Identity/integrity and transactions must be COMPLETE.
It consumes only exact receipt refs returned by inspection and checks their bytes
against the inspection source hashes. It never accepts a caller-provided history
or cached inspection as authority. The pure graph validator is not a write API.

Malformed structured input yields `INVALID_DURABLE_DECISION` with no normalized
action or issued authority, allowing a later corrected Human input in the same
window. Existing non-authoritative interaction traces may record rejected input;
rejection must not create or mutate response/journal/receipt/Candidate authority.

After existing Human evidence issuance and Gate application, the deterministic
payload is included in the same atomic APPLIED receipt write. Crashes retain the
existing fail-closed recovery policy; EVIDENCE_ISSUED is not an accepted Durable
Decision, and earlier decisions are not mutated. This extension does not repair
transactions or introduce cross-owner rollback.

Receipt validation reconstructs typed payload only when the original observed
turn contains the new explicit contract. Legacy ACCEPT receipts are read exactly
as before and must contain no injected durable payload. There is no migration,
extraction, predecessor completion, scope conversion or demand to repeat old
Human ACCEPTs. Existing unsupported historical lifecycles remain unsupported by
Batch 1; this extension does not claim wider compatibility.

Decision authority is independent of execution authorization. Historical Q2
payloads remain readable after runtime reconstruction with no transcript. Neither
inspection nor contract validation restores completion authorization or Host
capability. No install, binding change, release or freeze is authorized here.

## Gate current view and remaining Reader work

No general CURRENT_GATE_ACCEPTANCE view is emitted. Q3 lifecycle has a current
definition slot but upstream revision obligations can make it inapplicable; Q1/Q2
append retained refs. Determining usable current Gate acceptance needs a separate
bounded view using lifecycle evidence, and must never alter Durable Decision
history. This gap is not resolved by sorting receipts.

Batch 2 still owns the immutable Active Decision Reader, graph-to-active/history
projection, applicability, unresolved diagnostics, read-only guarantees and reader
tests. No Active Decision Context, downstream automatic inheritance, Batch 3,
learning, checkpoint, resume or capability reconstruction is implemented here.
