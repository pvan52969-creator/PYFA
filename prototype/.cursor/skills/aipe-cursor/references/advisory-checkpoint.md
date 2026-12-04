# Advisory Checkpoint V1

Checkpoint = Advisory Recovery Index. This artifact is not Project State, a runtime
snapshot, execution cursor, resume token, capability, or execution authority.

The single owner is `knowledge.checkpoints.AdvisoryCheckpointStore(workspace,
candidate_id)`. No suitable generic project artifact owner exists in this tree;
Learning events retain their own specialized owner. Checkpoints use a separate
project artifact directory `advisory-checkpoints/generations/00000001.json`.

Explicit APIs:

```python
store = AdvisoryCheckpointStore(workspace, candidate_id)
checkpoint = store.create_advisory_checkpoint(production_binding=current_binding)
view = store.bootstrap(production_binding=current_binding)
print(view.summary())
next_generation = store.refresh_advisory_checkpoint(production_binding=current_binding)
```

`latest()` locates and checks the immutable lineage only; it does not declare
freshness. `validate()` / `bootstrap()` invoke fresh Runtime Authority Inspection,
Active Decision derivation, Decision Context projection, Project Learning View
and the shared Knowledge/Convention projection. No runtime is constructed. The
binding is obtained through the existing current production registry by the caller.

## Persisted information

The structured schema retains project/Candidate/Gate identities, source inspection
and Decision View/Context hashes, selected Decision/Learning/Convention IDs,
authority/evidence/effect refs, short advisory stage/milestone labels, diagnostic
codes and scoped blockers, recovery requirements and a fixed advisory recommendation.
It does not persist Candidate or Decision/Learning/Convention payloads, WorkingContext,
Host output, Formal state, runtime snapshot, capability, seal, token, nonce or registry.
Objective/task prose is intentionally omitted: these optional advisory labels add no
verified source identity in this implementation. No arbitrary caller summary is accepted.

The last known safe milestone is deliberately bounded to the **latest committed
Candidate**, with version and persisted artifact refs proven by the Candidate owner
through Inspection. It is not a claim that every later operation finished, nor a
cursor selecting the next instruction. Blockers come from Inspection diagnostics,
effect observations and unresolved Decision Context, never Chat summaries.

## Freshness

- FRESH: all component identities match freshly read authority.
- PARTIALLY_STALE: only Learning and/or Convention source views changed; explicit
  `stale_components` identifies them. The refreshed sections exclude stale,
  superseded, removed-source, conflicting or out-of-scope knowledge.
- STALE: Candidate, Gate/revision, binding, Decision View/Context or relevant
  authority/effect/evidence inputs changed.
- INVALID: malformed/missing/foreign checkpoint, broken lineage, invalid owner
  state, changed-during-read inputs or an unvalidated current production binding.
  No current context or execution permission is returned.

Timestamps are audit metadata only. Exact original inspection/view identities are
retained, but their full-workspace inventory hashes are not freshness comparators:
writing an index or changing unrelated Chat files must not stale the index itself.
Comparison uses owner-derived identities, selected knowledge source/status/scope
and pinned authority refs. Original readers remain responsible for validation;
this module does not parse Decision receipts or reconstruct their lifecycle graph.

## Bootstrap and WorkingContext

The human summary is derived from structured values. `recorded` is historical;
`current` always comes from fresh reads. Stale checkpoint refs are never injected
as current facts. `working_context_sections` contains newly assembled Decision,
Learning and Convention context in memory only. This is not the complete mutable
WorkingContext and conveys no execution permission. Once the existing Router/Human
flow has supplied a legitimate live runtime, use its existing
`WorkingContext(runtime).execution_snapshot()` to reconstruct the full context.
Do not restore Working control, platform windows, Host handles or capability from
checkpoint data. An explicit fresh binding, fresh authority and fresh owner context
are still necessary. Future “continue AIPE” routing may consume this advisory input;
no NLP, command grammar, automatic next Task, retry, resume or recovery entry exists.

## Local storage guarantees

Canonical JSON, content-digest checkpoint identity, increasing generation and
previous-checkpoint digest form a stable lineage. All generations are retained;
there is no mutable latest pointer. Writers use the same local flock pattern as
Project Learning and publish a fully fsynced temporary artifact using a no-overwrite
atomic link. Readers see complete generations. Orphan `.pending-*` files from a
crashed writer are ignored, never treated as checkpoints. Invalid committed history
blocks additional writes. Source changes during capture/validation are rejected;
there is no cross-owner transaction lock, linearizability claim or distributed/
power-loss qualification. Freshness is an observation, never a lease to execute.
