# E2 Batch 2 — Failure taxonomy

The mapping lives only in `production/validation_semantics.py:FAILURES`.

| Failure classification | Outcome | Issue owner | Suggested route |
|---|---|---|---|
| PRODUCT_BEHAVIOR_FAILURE | NEEDS_CORRECTIVE | PRODUCT | CORRECTIVE |
| VALIDATION_EXPECTATION_DEFECT | BLOCKED | VALIDATION | VALIDATION_OWNED_CORRECTIVE |
| HOST_OR_RUNTIME_VALIDATION_INTERRUPTION | INTERRUPTED | none | STOP_RECOVERY_POLICY_REQUIRED |
| EVIDENCE_INTEGRITY_FAILURE | INVALID_EVIDENCE | EVIDENCE | AUDIT |
| ENVIRONMENT_TOOL_CAPABILITY_LIMITATION | BLOCKED | none | STOP |
| AUTHORITY_PRECONDITION_FAILURE | BLOCKED | none | STOP |
| UNCLASSIFIED | BLOCKED | none | STOP |

A provider returns structured runner_status, observed, fixture_expected and test_result. COMPLETE observations must have a PASS/FAIL matching the assertion against fixture_expected. Contradiction is invalid evidence. Actual differing from the separately pinned formal contract is product failure. Actual matching the formal contract but not the fixture is a validation-owned defect, never product corrective. Explicit interrupted runner status produces INTERRUPTED. Unknown/malformed/unexplained exception stays UNCLASSIFIED/BLOCKED; exception text never infers product failure.

The request carries an exact subject-bound, claim-bound expected contract reference with pinned source refs. Before and after execution these refs are verified. Changing the fixture/contract during a run cannot earn PASS. Validation cannot repair subject through supported mutation entries; unsupported direct I/O remains the inherited SOFT boundary and a detected subject change makes evidence invalid. This is not a global sandbox.

Missing or bad preconditions prevent execution. Missing capability creates no product issue. Evidence hash/lineage/input mismatch is INVALID_EVIDENCE; a source artifact can be too damaged to persist a valid result, in which case the returned derived result explicitly records the persistence failure and no evidence ref. It must not be treated as durable SUCCESS.

Issue IDs and P1/P2/P3 are supplied by the existing validation/finding request; no second ID or severity subsystem. Validation expectation repair is only classified/routed here, not automatically executed. Original failed evidence is retained after later success. Batch 3 will decide recovery/risk/waiver behavior.
