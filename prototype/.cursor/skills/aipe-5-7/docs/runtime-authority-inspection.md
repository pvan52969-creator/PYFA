# Runtime Authority Inspection — Batch 1

```python
from aipe_vnext_m2.inspection import inspect_runtime_authority

inspection = inspect_runtime_authority(
    workspace_root=workspace,
    candidate_id=candidate_id,
    production_binding=issued_active_binding,
    expected_candidate_ref=expected_ref,  # optional exact current identity
    runtime=existing_runtime,             # optional observation; never constructed
)
result = inspection.to_dict()
```

The API returns a frozen `RuntimeAuthorityInspection` containing canonical JSON.
`to_dict()` returns a detached copy. It carries no repository, Host, writer,
resume token or recovered capability. Recompute from original owners after any
change; cached output is never authority. No transcript is read.

Supported input: one explicit Frozen 5.0 Q4_ENABLED product workspace and an
issued binding matching the existing ACTIVE production registry. Workspace,
Candidate current/version/lineage, session, binding, lifecycle, canonical baseline
and snapshot identities are reported; `sources` holds exact references and hashes.
Validation uses existing stores, Candidate closure, receipt/journal closure,
canonical validation and shipped schemas. Missing progress alone does not erase
persisted facts. Staging and orphans are diagnosed without cleanup.

`checks`, `transaction_completeness` and `authority_data_integrity` use COMPLETE,
INCOMPLETE, INCONSISTENT, UNSUPPORTED and UNKNOWN. COMPLETE means the supported
persisted correlations passed, not live Human provenance, semantic correctness,
authority issuance or permission to execute. Each source reports its limited
validation scope. Inventory-only traces and staging are not validated authority.
Support content hashes are checked without restoring the live issuer registry.
Machine evidence uses its existing index/hash/context contract; Frozen 5.0 ships
no independent evidence-record schema. No new evidence authority is introduced.

`runtime_rebindability` remains NOT_ESTABLISHED (or BLOCKED); Host is NOT_INSPECTED.
A present completion capability is PRESENT_NOT_REVALIDATED. At Q2, complete
persisted facts with absent/unobserved completion capability yield
RUNTIME_RECONSTRUCTION_REQUIRED. This does not repair the runtime.
`recovery_required` concerns transaction/effect diagnostics independently.

Limitations: unsupported old lifecycle, symlinks/special files and WorkingContext
control events needing platform reconstruction fail closed. Unknown in-flight
or non-idempotent effects require recovery. Inspection checks stable before/after
workspace hashes but does not lock external writers or make a point-in-time
snapshot of the external binding registry. Callers must quiesce writers and
revalidate the binding before execution. It does not detect an adversary who
rewrites the entire persisted chain consistently; live provenance checks remain
at the existing execution boundary. No repair, resume, migration or capability
issuance is provided.

Batch 2 may consume exact refs/identities and supported closure diagnostics to
locate facts, while keeping original owners authoritative. Batch 3 must separately
establish live provenance, Host binding and process capability reconstruction;
COMPLETE is never a resume authorization.
