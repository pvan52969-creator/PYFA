# Project Convention Inheritance

`CONVENTION` remains a Project Learning subtype. `ProjectLearningStore` is the
only persistence owner. No Convention registry, automatic extraction, promotion,
enforcement, Decision issuance, Checkpoint or Resume is introduced.

## Assembly contract

`WorkingContext(runtime).execution_snapshot(consumer='IMPLEMENTATION',
applicable_artifacts=[{'artifact_type': exact_type, 'artifact_ref': pinned_ref}])`
assembles the context before the caller invokes its consumer. REQUIREMENT is the
default used by the existing synthesis Host; Stage Readiness explicitly requests
VALIDATION. Implementation uses this same API; no new implementation dispatcher
or code executor is introduced. Artifact arguments must originate from the
execution caller's formal artifact refs, never Chat or filename similarity.

`learning_inputs → one ProjectLearningView → resolve_conventions →
ConventionContextProjection → WorkingContext.convention_context` is the single
inheritance path. Ordinary `learning_context` excludes Convention payloads and
receives the selected structured Convention claims as higher advisory context.
Neither View nor Projection persists derived state. Legacy direct Learning
projection remains available for inspection; runtime consumers use assembly.

## Exact applicability

- PROJECT: exact existing workspace/Candidate project identity.
- ARTIFACT: exact `artifact_type` and complete pinned `artifact_ref` (project,
  relative ref, SHA-256 and optional contract version). The assembler checks that
  the reference is current. Missing execution artifacts never imply applicability.
  Legacy untyped scopes remain readable but produce
  `ARTIFACT_TYPE_REQUIRED_FOR_INHERITANCE`; no type is guessed or migrated.
- GATE: exact current OPEN Gate validated by the existing formal Product Gate
  owner, with optional exact revision restriction. No revision means all revisions
  of that Gate while it is formally current. Closed/accepted historical Gates and
  next-review labels are not current Gate bindings. Product runtime currently
  supplies Q1–Q4 via its existing port; unsupported or absent formal bindings are
  not inferred. The pure resolver can consume any supported exact Gate identity.

The owner accepts optional `convention: {applies_to: [...]}` only on CONVENTION.
Tags are ALL, REQUIREMENT, IMPLEMENTATION, VALIDATION; omission means ALL. Invalid,
empty or contradictory tag lists are rejected. Other Learning schemas require no
new metadata. Existing records are unchanged; changed metadata follows the
existing explicit writer/promotion/identity contract.

## Selection and conflicts

Only ACTIVE, FRESH records at the MEDIUM floor or above are inherited. HIGH is an
allowed stricter floor; LOW cannot be requested. All freshness, missing-source,
contract, Candidate and binding checks and supersession come from the existing
Learning View. No inheritance-specific freshness policy or lock is added.
Invalid supersession graphs make the owner View INVALID and select nothing.
A stale successor never revives its superseded predecessor.

Precedence is Requirement / Human Approved Spec → Durable Decision → Formal
Runtime Authority → Project Convention → Other Project Learning → Chat Context.
Only exact structured claim keys and values are compared. Higher conflicts are
excluded with winner authority and exact reference. Current Requirement JSON
pointers, active Decision IDs and narrow runtime identity fields (`runtime:/...`)
are resolved from the existing owners. Unknown reserved authority targets are
excluded; arbitrary prose is not treated as structured authority.

Explicit advisory structured keys such as `implementation:repository_access`
permit deterministic same-target conflict checks even without a higher claim.
All otherwise eligible Conventions with different values for one exact target
are excluded as CONVENTION_CONFLICT; creation time never chooses a winner.
Same-value records retain their distinct provenance; this task does not merge or
rewrite Learning identities. Prose retains
PROSE_CONFLICT_NOT_SEMANTICALLY_EVALUATED. No semantic alias inference or LLM
conflict resolver is claimed.

Projection entries contain concise content, exact scope/target, source refs,
confidence/freshness, consumer tags, advisory=true, execution_authorization=false
and KNOWN_PROJECT_CONVENTION. Evidence bodies and promotion receipts are omitted.
The signal tells consumers to avoid asking the same project question again,
unless invalidated, conflicting, out of scope or explicitly reopened by Human.
It cannot ACCEPT or change Requirements, fail Validation, create Corrective
work, grant execution authority or issue Durable Decisions.

## Hash and restart boundary

Persisted Working state and its original control hash are unchanged. The existing
synthesis control comparison excludes all derived Decision/Learning/Convention
sections. Full Host request hashes still describe actual supplied context; they
are not execution authorization. Reassemble before each execution; do not reuse
an old projection after changes. Fresh-process results are deterministic given
the same Learning events and exact formal execution context, with no transcript.
This is context reconstruction, not execution recovery or Resume.

The immutable event publication model remains the same: one event contains the
successor and supersedes edge, writer locking is local, readers ignore pending
files. A read racing publication may observe the prior complete state or the
successor complete state. No distributed or cross-owner transaction guarantee is
introduced.
