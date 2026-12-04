# Bounded Validation / Qualification recovery

Owner: `production/validation_recovery.py`; enforcement: the supported `RoleExecution.validate` entry in `production/validation.py`. Recovery is a derived disposition, not an execution capability, scheduler, snapshot cursor, or runtime resume engine. Existing M1 dispatcher semantics are unchanged.

| Outcome / classification | Disposition and owner |
|---|---|
| SUCCESS | NO_RECOVERY_NEEDED |
| SUCCESS_WITH_CONCERNS / NEEDS_HUMAN_DECISION | HUMAN_DECISION_REQUIRED; no inferred acceptance |
| NEEDS_CORRECTIVE / PRODUCT_BEHAVIOR_FAILURE | CORRECTIVE_REQUIRED; retry cannot close or erase the finding |
| VALIDATION_EXPECTATION_DEFECT | VALIDATION_OWNED_CORRECTIVE, separate definition/generation; not a Product failure |
| INVALID_EVIDENCE | EVIDENCE_RECONSTRUCTION_REQUIRED; keep invalid source and pinned old expectation |
| INTERRUPTED | HOST_RETRY_PERMITTED only with unchanged exact subject/contract, ready preconditions, material changed inputs and clear external-effect state; otherwise BLOCKED |
| ENVIRONMENT_TOOL_CAPABILITY_LIMITATION | Changed capability/environment inputs plus ready preconditions permit revalidation |
| BLOCKED / unknown / authority failure | BLOCKED_NO_AUTOMATIC_RECOVERY |

Admission consumes the pinned formal contract, current issue projection, exact subject/producer provenance, provider capabilities, Host checks, existing immutable validation attempt history and declared risk/environment profile. The mapping is centralized. Exception text never establishes product failure or recovery safety.

Each result retains generation ID, operation identity, prior refs, observed environment ref, input identity, context, validation kind, parent, depth and disposition. Attempts are serialized by a lock in the existing evidence owner. Automatic budget is three admissions for the canonical operation lineage, including blocked records conservatively. No callback is automatically scheduled. Repeated unchanged interruption fails before callback. A Product failure remains Corrective even if its environment changes.

The environment document is pinned at admission and must declare generation, capabilities and external_effect (`NONE`, `RESOLVED`, `UNKNOWN`). Missing metadata supports legacy original validation but grants no interruption retry safety. Unknown external effects prohibit retry. This is an adapter-provided safety contract, not platform-wide side-effect detection.

An explicit typed Human `VALIDATION_RETRY_AUTHORIZATION` may allow one additional exact operation/prior-ref/input-identity/attempt binding. It uses observed HumanDecisionPort provenance; it cannot waive preconditions, unresolved effects, product corrective, evidence integrity or depth. Reuse fails because the previous-attempt set changes. No transcript string or AI-written boolean creates authority.

Meta-validation requires a pinned contract parent and increments depth; depth greater than one stops for Human decision. Ordinary independent/focused review requires actual independent provider provenance and does not increment meta depth merely because it follows a review. This is enforcement at the declared formal operation boundary; undeclared arbitrary external runners are not globally sandboxed.

Evidence reconstruction explicitly cites the invalid original ref/hash and records the present invalid bytes/hash. A new result gets a new generation and never overwrites the invalid source. Existing CurrentIssueView remains incomplete while corrupt history remains; a new result does not silently validate old evidence or authorize closure. A validation-owned fixture correction uses CORRECTIVE_VALIDATION with the exact parent ref, unchanged subject and changed pinned formal definition. It creates a new generation while retaining the safety operation lineage; old finding lineage remains. Definition loss cannot be reconstructed from chat.


## Corrective 01: representation cannot reset recovery

AUTHORITATIVE: exact typed subject (project, candidate/generation and artifact manifest) from sealed producer handoff; the formally checked subject-bound claim identifies the conservative validation contract family. The canonical root binds that family, the existing WorkingContext/Role workflow owner and the subject/claim recovery boundary. Contract definition revisions and source wrappers stay inside this recovery root; they cannot clear safety history. Exact formal definition/source identity is additionally bound for stage transitions. CALLER_ADVISORY: requested domain, wrappers, unknown metadata, ordering, descriptions, attempt IDs, provider labels and context display names. None creates NEW_OPERATION. Actual authorized subject changes can establish a new root. Explicit fixture corrective retains the root and budget while creating a new generation.

`requested_domain` is recorded separately from `authorized_semantic_domain`. The default stage is VALIDATION. A trusted workflow may provision `validation-workflow.json` in the existing protected authority roots before Requirement Role admission. Its V1 contract binds exact project/candidate, a unique transition ID, from/to domain and the subject-bound contract family. Role handoffs carry pinned workflow refs; a caller-supplied path or transition flag is not authority. `RoleExecution.validation_stage(predecessor_ref=..., transition_id=...)` checks the existing issuer seal, exact scope, successful predecessor and the pinned policy, then carries the transition in the existing sealed Role capability. Final Validation admission repeats these checks and verifies the current formal definition/source identity. This retains the existing SOFT trusted in-process workflow bootstrap boundary; it is not a global sandbox or cross-session capability.

A permitted stage receives a distinct semantic operation identity under the same safety root, derived from its predecessor operation and pinned policy edge. Reissuing the same edge from another successful retry cannot reset its stage budget. Predecessor refs remain visible; unresolved UNKNOWN anywhere in same-subject/claim history blocks the new stage even after an environment rewrite. A later executed predecessor failure also blocks advancement. New-stage budget is separate only with this explicit workflow authority; Human extra attempts remain exact-operation/history/input-bound and never transfer to the new stage. Legacy records without transition metadata are conservatively included in the default lineage irrespective of their old domain hash; no authorized transition is inferred and no historical bytes are migrated.

The callback admission reconsumes history under the existing Validation lock. The three-admission budget spans verified contexts. Human RETRY_ONCE_MORE binds the exact canonical operation, prior refs, inputs and next attempt; an emitted attempt consumes it once. UNKNOWN in any prior same-lineage environment remains sticky, even if a later document says NONE/RESOLVED. No separate formal effect-resolution owner exists in this bounded implementation; a label alone cannot resolve it. An authorized new subject lineage remains possible. This is a conservative restriction, not runtime replay.

Evidence owner `resolve_validation_ancestry` recursively resolves pinned source refs, bundles, aliases and nested wrappers. The original Validation record/producer is retained. Sources that point to Validation evidence add meta depth irrespective of their field name. Explicit ordinary review parentage preserves, rather than increments, depth. Missing, ambiguous, cyclic or mismatched ancestry fails closed before callback, including with a Human extra-attempt decision. No meta store or global runner sandbox.

A validation-owned fixture corrective must reference the canonical operation’s latest actually executed failure. An older fixture parent cannot bypass a later Product failure; that failure still requires product Corrective.
