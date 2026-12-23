# Project Learnings V1 — advisory project artifacts

Owner: `aipe_vnext_m2.knowledge.learnings.ProjectLearningStore`.

This owner stores project knowledge only. Requirements describe product/business needs;
Durable Decisions record formally accepted Human decisions; Evidence establishes a
fact or verification result. A Learning describes a reusable fact, convention,
pitfall, operational constraint or stable project preference, with references to
its supporting evidence. It cannot create any of those higher authorities.

## Storage and identity

The existing bound workspace owns `project-learnings/events/<event-hash>.json`.
There is no new project registry, database, current pointer or consolidated project
state. Project identity reuses the workspace path hash and Candidate ID. The existing
`human-decisions/session.json` anchors the project; product session/Task identity
is provenance, not Learning identity. Relocating the workspace is not transparently
supported by V1, consistent with the existing workspace identity contract.

Canonical UTF-8 JSON uses sorted keys, two-space indentation, final newline and
finite values. Learning identity hashes project, type, exact scope, normalized
content (NFC, trimmed edges, normalized line endings), and source identity. Same
logical ID with different metadata is an explicit conflict, never an overwrite.
Timestamp is audit metadata and never decides identity, order or supersession.

Records, promotions and explicit stale markers are immutable events. The record
and its `supersedes` edge are published together. No migration, report scan or
automatic extraction is performed; an empty Learning Store is valid.

## API and lifecycle

- `reference(ref, contract_version=...)` pins an existing project-local artifact;
  it does not produce or import evidence. Paths cannot escape the workspace or
  depend on the Learning Store itself. Embedded project identities are checked.
- `record_learning(subject, promotion=None)` creates CANDIDATE by default.
- `promote_learning(id, promotion=...)` appends explicit acceptance evidence.
- `supersede_learning(id, subject, promotion=...)` creates an accepted replacement
  of the exact same scope and type. Candidate records cannot retire old knowledge.
- `mark_stale(id, reason=...)` appends a terminal stale marker; reactivation is not
  implicit. A new accepted Learning may explicitly replace it.
- `read_view(binding_hash=..., candidate_ref=...)` performs no writes, does not
  repair history, and returns a detached immutable `ProjectLearningView`.

Types: FACT, CONVENTION, PITFALL, OPERATIONAL, PREFERENCE. PITFALL requires
what_happened, trigger, consequence and mitigation. Content is a small string map;
refs carry identities, not evidence bodies. Source kinds: HUMAN_EXPLICIT,
RUNTIME_OBSERVED, IMPLEMENTATION_EVIDENCE, VALIDATION_EVIDENCE. IMPORTED/MIGRATED
is not needed in V1. MODEL_INFERRED is never an accepted source kind.

Lifecycle is CANDIDATE / ACTIVE / SUPERSEDED, orthogonal to freshness FRESH /
STALE / UNKNOWN. `active_learnings`, `candidate_learnings`, `stale_learnings` and
`superseded_learnings` index the full rows by ID. `select` filters type, exact scope,
freshness and confidence. Overlapping rows coexist without an explicit edge.

Scopes: PROJECT; exact pinned ARTIFACT; exact GATE ID/revision. No complex policy
DSL or FEATURE/PAGE/ROLE identities. Explicit supersession never depends on file
order, timestamp, similarity or model judgment. Branching successors and cycles
are invalid, and an invalid store projects no knowledge with diagnostics.

## Promotion policy and trust boundary

The writer does not infer acceptance from confidence, observation text or a PASS
report. Promotion is an explicit API argument containing pinned support receipts.
Receipts use `AIPE_LEARNING_SUPPORT_V1`, project_ref, exact subject_hash and event_id.

- HUMAN_EXPLICIT_V1: exactly one receipt, actor HUMAN, action
  CONFIRM_PROJECT_LEARNING, persistence PROJECT, human_source_ref naming a pinned
  source artifact. That source must contain actor HUMAN, nonempty raw_human_input
  and persistence PROJECT. A one-task instruction is insufficient.
- REPEATED_DETERMINISTIC_EVIDENCE_V1: implementation/validation source, at least
  two distinct paths, byte hashes and event IDs; each receipt declares
  DETERMINISTIC_VALIDATOR, PASS and a validator identity. PREFERENCE is excluded.

These are local trusted-producer contracts, not cryptographic authentication or a
natural-language truth checker. The caller must obtain Human source artifacts from
an actual explicit Human instruction and support receipts from actual deterministic
validation runs. An LLM may propose CANDIDATE; it is not authorized to manufacture
Human/validator receipts. There is no automatic receipt generator or auto-promotion
hook in this task. Test receipt producers are synthetic and confer no real Human
approval. Writing arbitrary source files with filesystem privileges is outside the
trust guarantee, as with other local project artifacts.

Confidence is LOW/MEDIUM/HIGH and never authority. HIGH requires explicit Human or
artifact/repeated-evidence support to become useful ACTIVE context; MEDIUM can
express reliable single-event knowledge but still needs one of the promotion rules.
LOW remains visible in the view but cannot enter default execution context, even
if promoted. The context floor can be raised to HIGH but not lowered to LOW.

## Freshness

Read-time validation checks every source/evidence/promotion ref: existence, exact
SHA-256, optional schema_version and project binding. ARTIFACT scope adds its exact
reference. Optional dependencies pin production binding and Candidate
(candidate_id, candidate_version, candidate_hash); missing current values yield
UNKNOWN, mismatches STALE. WorkingContext supplies current binding and Candidate
from their existing owners. Source contract mismatch, explicit stale and supersede
also yield STALE. No mtime-based expiry or background daemon is used. Unchanged
sources without version-sensitive dependencies remain FRESH; writers must declare
version dependencies when the knowledge depends on them. Explicit stale remains
stale after source restoration. References and metadata survive restart.

## Context and precedence

CONVENTION remains a Project Learning subtype stored by the single
`ProjectLearningStore`; there is no separate Convention registry or store.
At assembly, one `ProjectLearningView` supplies two derived, immutable projections:
ordinary `LearningContextProjection` and the Convention applicability resolver's
`ConventionContextProjection`. `WorkingContext.execution_snapshot` adds them as
`learning_context` and `convention_context`. Ordinary runtime Learning projection
excludes all CONVENTION rows, so Convention payloads are not injected twice.
Legacy direct Learning projection remains available for inspection. Existing
`snapshot()` and its control hash retain their semantics. Requirement synthesis
and Stage Validation receive the assembled sections through their existing Host
request paths. No execution-capability, Gate, Decision or Candidate writer is
called by the projections.

Only ACTIVE + FRESH + applicable + confidence-qualified rows enter context; the
default floor is MEDIUM, and HIGH is an allowed stricter floor. Ordinary Learning
assembly selects PROJECT scope; ARTIFACT/GATE selection remains available through
explicit Learning projector applicability. Current 5.1 automatic Convention
inheritance additionally requires exact project/artifact/current formal OPEN Gate
scope applicability, current consumer applicability and no higher-authority
conflict. Conflicting eligible Conventions on the same structured target are
excluded as CONVENTION_CONFLICT. See [Project Convention Inheritance](project-convention-inheritance.md)
for exact applicability, consumer tags and the derived inheritance contract.

Precedence: Requirement / Human Approved Spec → Durable Decision → Formal Runtime
Authority → Project Convention → Other Project Learning → Chat Context.
These are the six levels of the shared implementation `PRECEDENCE` constant;
`PROJECT_LEARNING` denotes Other Project Learning in this ordering. Convention
priority over ordinary Learning only resolves structured same-target conflicts
within advisory knowledge: the lower Learning is excluded with a diagnostic and
the winning Convention reference. It gives Convention no business authority and
does not alter higher-authority arbitration. Evidence and Gate facts cannot be
overridden either. `execution_authorization` is always false. No Learning becomes
a Durable Decision or accepted product fact.

Optional structured `claim {key, value}` binds a knowledge assertion to an exact
higher-authority comparison. WorkingContext supplies committed product fields as
`requirement:<JSON-pointer>` (intent, scope and existing entity collections) and
active typed decisions as `decision:<decision-id>`. Shared assembly also supplies
narrow runtime identity claims as `runtime:/...` and selected structured Convention
claims to the ordinary Learning projector. Exact key/value comparison detects
Requirement, Durable Decision, Runtime Authority and Convention-vs-Learning
conflicts; different values are excluded with HIGHER_AUTHORITY_CONFLICT and
winner/ref diagnostics. Unresolved Learning targets and reserved higher-authority
Convention targets are excluded as CLAIM_TARGET_UNRESOLVED; explicit advisory
Convention targets can be compared without a higher claim. Equal strings do not
issue authority. Free-text Convention and Learning retain
PROSE_CONFLICT_NOT_SEMANTICALLY_EVALUATED diagnostics: no LLM semantic adjudication
or universal natural-language contradiction detection is performed. Consumers
must defer conflicts to higher authority and existing product guardrails.

Automatic inheritance places relevant Convention context in WorkingContext; it
is advisory, not automatic enforcement or all-prompt injection. It does not
automatically edit code, block commits, fail Validation, create Corrective work,
upgrade a Convention into a Durable Decision or grant execution authorization.
KNOWN_PROJECT_CONVENTION lets consumers avoid repeating the same stable Human
question. Stale, conflicting or out-of-scope knowledge, changed higher authority,
or an explicit Human reopening requires reconsideration, not unconditional reuse.

The projection is a snapshot. `freshness_against(fresh_view)` compares exact view
identity; new assembly reads the store again. There is no persistence dependency on
Chat transcripts, Chat summaries, prior model memory or live recovery capabilities.

## Concurrency and durability

A workspace-local flock serializes all writer operations, with re-reading and
validation under the lock. Record+supersede is a single immutable event. Competing
successors are rejected; identical writes return the original ID. Publication uses
a same-directory temporary file, file fsync, atomic replace and directory fsync.
Unpublished `.pending-*` files are ignored. Readers need no write lock and only see
complete events. No distributed filesystem or power-loss qualification is claimed.

The Project Learning subsystem does not own Checkpoint. The current cumulative
candidate provides [Advisory Checkpoint](advisory-checkpoint.md) through the separate
`AdvisoryCheckpointStore` owner. It references Learning / Convention identities
and refs, not their payloads; it is an advisory recovery index, not an execution
checkpoint or execution authorization.

No execution Cursor, Resume, Goal Engine, Memory UI, global memory, Learning
extraction, installation, activation, release or Freeze is included in this subsystem.
