# Decision Context Projection V1

Decision Context is a disposable derived execution snapshot. It is not Project
State, a Durable Decision store, Human Gate authorization, or a capability.
The only projection input is `ActiveDecisionView`. No receipt, journal, legacy
ACCEPT, transcript, or HumanDecisionPort file is parsed by the projection.

## Existing assembly and consumer contract

`WorkingContext(runtime).execution_snapshot()` extends the existing Working
snapshot with `decision_context`. Assembly calls fresh `read_active_decisions`
(which owns the Inspection dependency), then `project_decision_context(view)`.
No view cache or decision registry is created. Assembly does not construct a
runtime, rebind a Host, repair storage, or advance a Gate.

The production `QuickProductSession._invoke_host` passes this snapshot through
the existing `goal.working_context` request field. `assess_stage` passes it as
the existing `working_context` field. Requirement, Implementation and Validation
can share a single assembled snapshot and call:

```python
context = current_decision_context(working_context)
data = context.to_dict()
applicable = data['applicable_active_decisions']
unresolved = data['unresolved_decisions']
diagnostics = data['diagnostics']
source = data['source_view_identity']
```

This accessor performs no I/O and does not call Reader. Implementation consumption
is contract-tested; the engineering HostTaskRequest/envelope is not refactored.
There is no decision enforcement engine or role-authority change.

`DecisionContext` is a frozen dataclass backed by canonical JSON. `to_dict()`
returns a detached serialization copy, consistent with ActiveDecisionView. Mutating
a wire copy cannot alter the original context. `WorkingContext.snapshot()` remains
the control/Working-input snapshot, because its hash binds Human review requests.
Decision metadata is excluded from that control hash, but included in the existing
Host/assessment request hash. `working.json` does not store Decision Context.
The existing assessment persistence may retain its request as historical evidence;
that nested context is not reused as a fresh Decision source.

## Structure and uncertainty

The `AIPE_DECISION_CONTEXT_V1` section contains:

- `applicable_active_decisions`: only COMPLETE view, ACTIVE row, APPLICABLE scope.
- `unresolved_decisions`: Reader graph/scope locators unchanged, plus active rows
  with unresolved applicability, including the exact reason and applicability.
- `decision_lineage_refs`: compact event relations and authority refs from Reader;
  historical decision payloads are not injected into current constraints.
- `source_view_identity`: canonical hash of the entire Reader view, its composite
  identity, authority input manifest hash, and applicability-context selection.
- `diagnostics` and `inspection_diagnostics`: retained Reader diagnostics, with
  explicit unresolved-applicability diagnostics added for consumers.

Each applicable/projected active row preserves ID, type, payload, scope,
applicability, source authority/ref, ancestor/successor and reaffirmation refs.
Reaffirmations do not duplicate constraints or embed their full event payloads.
Superseded history and NOT_APPLICABLE rows never enter the applicable bucket.
Graph/scope uncertainty is never inferred away. Legacy ACCEPT has no typed Reader
decision, so it cannot enter this projection. No migration occurs.

## Freshness and restart

Every execution assembly gets a new Reader snapshot. A projection says
`SNAPSHOT_ONLY_REQUIRES_FRESH_VIEW_COMPARISON`, never “current authority”. Upstream
obtains a fresh view and uses `context.freshness_against(fresh_view)`:
`MATCHES_SUPPLIED_VIEW` or `STALE`. Matching only certifies the supplied snapshot;
it is not a perpetual assertion about the live workspace. Unrelated inspected
workspace changes may conservatively invalidate the hash. Old contexts remain
immutable; consumers do not each rerun Reader. Applicability selection changes
also change the full view hash.

At a new session boundary, an already available runtime can assemble a new
Working execution snapshot. `WorkingContext.decision_context()` rebuilds only
the derived section, without calling the transcript-dependent Working control
snapshot; an upstream read-only caller can also project a fresh Reader view
without constructing Runtime. This batch does not implement a new session resume
API or relax the original control validation. Q2 persisted decisions remain readable after reconstruction,
while completion authorization remains ABSENT and execution continuability remains
RUNTIME_RECONSTRUCTION_REQUIRED. Context recoverability does not restore a Host
or execution capability. Checkpoint/Recoverable Execution still needs its own
design, Human authorization and capability/boundary validation.

Reader unresolved graph locators may lack a validated payload/type/scope. They
are preserved exactly with diagnostics; projection never fills in guessed fields.
