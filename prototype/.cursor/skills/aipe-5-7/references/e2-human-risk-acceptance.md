# Human Risk Acceptance

Owner chain: existing Audit Role → Decision Question → HumanDecisionPort → Durable Decision → Active Decision reader → fresh derived risk view. There is no RiskAcceptanceStore, RiskStateStore or alternate Human identity source.

Audit proposes a pinned question with risk description, facts, unknowns, subject/finding, severity, evidence performed/not performed, residual risk, impact, reversibility, expiry, options and NO_RECOMMENDATION unless formally supported. Options are ACCEPT_RISK_AND_PROCEED, DO_NOT_ACCEPT, REQUEST_MORE_VALIDATION, REQUEST_CORRECTIVE. An Audit proposal is not acceptance.

RISK_ACCEPTANCE and VALIDATION_RETRY_AUTHORIZATION are explicit Durable Decision subtypes, limited to exact ARTIFACT/PRODUCT_CANDIDATE scope. Governance payloads are forbidden on ordinary product decision types. Existing relation rules support explicit whole-scope supersession/reaffirmation; governance/product and different governance subtype relations cannot overwrite each other.

The existing Port admits exact observed Human input, serializes submission, validates context/binding/scope and stores a GOVERNANCE_ONLY transaction in its existing receipts/context-receipts owner. The structured GOVERNANCE marker distinguishes it from ordinary ACCEPT. It never issues a Formal Gate response, accepts a Gate, advances candidate, or grants a runtime continuation. Missing/incomplete receipt or context journal fails closed. Normal Gate and product Durable Decision semantics remain unchanged. This minimum typed transport is not E3 grammar/productization.

ActiveDecisionReader keeps governance decisions in separate active/historical governance arrays; DecisionContext does not treat them as product choices or conventions. Proposal and acceptance are advisory governance facts, never WorkingContext execution capabilities.

Consumption re-reads Human authority, original finding, CurrentIssueView, exact subject/candidate, formal risk profile, requirement source, validation refs, mandatory Gate evidence and decision conflicts. Exact boundary, expiry and the proposal's semantic snapshot must still match. A second fresh read rejects concurrent change. Subject/candidate drift, finding escalation, changed validation/closure state, expanded scope, supersession or expiry makes old acceptance inapplicable; history is retained.

The supported initial continuation boundary is a formally declared bounded non-release action such as CONTINUE_DESIGN. ALL, RELEASE, DEPLOY and GATE_ACCEPT are forbidden. The derived view reports accepted_by, acceptance_ref/scope, freshness and whether that exact boundary may proceed; execution_authorization and gate_accept remain false. Rejection/more-validation/corrective choices report their route without scheduling work.

CurrentIssueView and risk disposition remain two separate axes: RISK_ACCEPTED_FOR_PROGRESSION keeps CURRENT_OPEN and the original NEEDS_CORRECTIVE/other outcome. It does not create PASS, valid evidence, independent validation, issue closure or accepted mandatory Gate. Eligibility is re-evaluated even when Human has signed; signing an ineligible request cannot override policy.

Risk profile dimensions: severity, reversibility, blast radius, evidence confidence and active non-waivable constraints, tied to the exact formal finding contract. Local/reversible/verified eligible P2/P3 can be considered; shared/global impact requires stronger validation; insufficient evidence does not qualify. No scoring/ranking engine. Additional artifact-specific profiles, wider release boundaries and a generic presentation UI are not implemented here.

All Producer Human tests are synthetic observed-input fixtures. Real Human Validation remains OPTIONAL_FOLLOW_UP.


## Corrective 01: final progression scope

AUTHORITATIVE: existing Human governance receipt, active Durable Decision, exact selected finding/candidate/subject/boundary/expiry and current Gate authority. DERIVED: fresh ProgressionBlockingSet over CurrentIssueView, applicable OPEN findings and exact-subject evidence integrity/effect constraints. CALLER_ADVISORY: copied prior projection or acceptance reference alone. `acceptance_view` is the final bounded progression query and returns no reusable execution capability.

Accepting one eligible P2 never waives another applicable OPEN P1/non-waivable blocker, another unaccepted OPEN risk, UNKNOWN external effect or a mandatory Gate. Closed history and unrelated subjects/boundaries do not create a global P1 stop. Two fresh passes bind current blockers; appending a relevant P1 invalidates an old acceptance projection. Risk acceptance and finding closure remain separate axes; no HumanDecisionPort authority semantics change.
