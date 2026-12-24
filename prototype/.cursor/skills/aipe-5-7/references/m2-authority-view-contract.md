# M2 R2 Authority View Contract Extension

Status: shadow-only compatibility extension; not installed, accepted, or active.

## Authority separation

`AIPE_M2_AUTHORITY_SNAPSHOT_V1` answers what authority truth was frozen. Its
identity and content hash remain the only authority binding carried by an R2
verdict and trusted by commit authorization.

`AIPE_M2_AUTHORITY_VIEW_V1` answers which exact subset of that truth is useful
for one evaluation scope. It is always `NON_AUTHORITATIVE_PROJECTION`. A View
contains only exact copies of source facts selected by `fact_id`; validation
rejects an unknown fact, any changed fact field, a source ID/version/hash
mismatch, or a changed View hash. An empty View is valid.

Hard claims and coverage are derived from Candidate + Delta + contract surface.
The evaluator uses the full validated source Snapshot for resolution. Therefore
a View cannot add authority, mutate authority, define completeness, or hide a
claim that it omits.

## Candidate version semantics

The Snapshot `candidate_id` identifies the only Candidate lineage to which the
frozen truth may apply. Its existing `candidate_version` is the freeze/base
version; it is not silently rewritten as later commits advance that Candidate.
The optional `shadow_execution_id` freezes applicability to one execution.

Legacy evaluation remains exact-version: without an Authority Evaluation
Binding, Snapshot and Candidate versions must match as in Accepted R2.

For a later Candidate version in the same execution,
`AIPE_M2_AUTHORITY_EVALUATION_BINDING_V1` separately exact-binds the source
Snapshot, current Candidate/hash/version, current Delta/hash, execution, and a
gap-free chain of validated R1 lineage and commit-receipt artifacts from the
Snapshot base version to the evaluation subject. Cross-candidate,
cross-execution, incomplete, stale, and hash-tampered chains fail closed.

The binding payload is never the source of lineage truth. Creation, evaluation,
verdict materialization, and commit revalidation resolve the current subject
Candidate and every historical Delta, Lineage, Receipt, and Journal through the
runtime-bound `CandidateRepository`. The canonical persisted artifacts must
match the payload exactly. A self-consistent re-sealed fork, missing persisted
artifact, non-current subject, or execution mismatch fails closed with
`EVALUATION_BINDING_REPOSITORY_MISMATCH`. The current proposed Delta remains an
immutable evaluation input and need not be committed yet.

## Trusted repository binding

Repository interface compatibility does not establish trust. Before a
Repository is presented, the Extension shadow runtime initializes an issued,
sealed `TrustedRepositoryBootstrapContext` from its fixed workspace
configuration. The context owns runtime identity, expected repository/root/store
identities, trust domain, workspace binding reference, version, and hash; none
is supplied by the evaluation caller. Raw-field reconstruction and serialized
descriptors are not issued capabilities.

Only that already-trusted context can issue a
`TrustedCandidateRepositoryBinding`, after exact comparison with the actual
nominal `CandidateRepository`. The binding retains exact bootstrap provenance
as well as repository identity, resolved root identity, store implementation,
runtime context, trust domain/source, version, and hash. A test harness must
first issue a distinct `TEST_RUNTIME` bootstrap context; a temporary directory
or an enable-test boolean does not establish trust by itself.

The evaluator receives this capability at construction and exposes no
per-evaluation repository or resolver parameter. Its binding lives in a frozen,
single-assignment runtime context for the evaluator lifetime. Production-default construction rejects
`TEST_RUNTIME` capabilities; a test harness must explicitly enable its
test-runtime setup seam. Duck-typed resolvers, different roots, unissued binding
objects, modified binding identifiers, and serialized binding descriptors
cannot establish trust. Repository paths, URIs, resolver classes, or overrides
are not fields of an Authority Evaluation Binding request.

Repository binding provenance is execution/history evidence, never Product
authority. A verified Authority Evaluation Binding and its verdict record the
exact `repository_binding_id` and `repository_binding_hash`; Snapshot, Policy,
and governance-derived Coverage remain the authorization inputs.

The evaluation binding is applicability evidence, not Product authority and not
a new Gate or decision authority.

## Verdict and commit

The verdict always binds `authority_snapshot_identity`,
`authority_snapshot_version`, and `authority_snapshot_hash`. Optional View ID
and hash are evaluation provenance only. For a later Candidate version, optional
evaluation-binding ID/hash prove Snapshot applicability; they do not replace the
Snapshot authority identity. Changing the View cannot authorize a different
Snapshot, and changing the Snapshot invalidates the old verdict.

The Committer is constructed with the same trusted repository binding and
repeats the same closure resolution before authorization. It exact-compares its
own issued binding with both Evaluation Binding and verdict provenance; it does
not trust a verdict's repository ID by itself. Repository and binding handles
share one frozen, single-assignment Committer runtime context. Therefore a PASS verdict cannot
bypass repository state changes, substitute an unverified binding dictionary,
or cross from an evaluator bound to Repository A into a committer bound to
Repository B.
