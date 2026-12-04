# Prototype revision semantic safety — Controlled V1

`classify_prototype_revision(impact, reason)` keeps the existing two impact values.
`impact` is a conservative hint; `reason` is annotation, never replacement Human input.
Neither required_gate, resolved, prototype_only nor materiality is accepted as an override.
The Host already used by Q3 completeness reuses `assess_support` with review_kind PRODUCT_MEANING_DELTA when the original revision is recorded. Callers cannot replace that Host in classification.
It returns normalized effects, not a final classification. No new remote service is added.

The latest canonical HG-Q3 ACCEPT freezes accepted_definition and its hash inside the
existing acceptance fact. Its decision_hash identifies the assessment baseline. Human
Q4 REVISE/REJECT raw input is retained in the existing revision history and Working
Context path. It does not become an accepted Product fact.

Runtime constructs a request from this baseline and original retained Human revision.
Host normalization must preserve all actors, conditions, constraints, time units and
exceptions; exact baseline_refs must resolve the accepted definition. Before/after are
normalized JSON meanings of each effect. Runtime compares their canonical values.
Missing extraction or unresolved protected meaning blocks Q4. Empty, malformed,
stale, wrong-reference, duplicate-target and materiality-flag responses are rejected.

All 16 protected dimensions are recognition metadata, not an Authority ontology.
Presentation has a narrow whole-input grammar; mixed semantic clauses do not match.
Any unsupported presentation phrasing requires extraction or Q3. Presentation assertions
from the Host alone cannot clear unknown raw text. Equivalent Product restatements
need supported equal before/after effects from the bound Q3 support Host. After reload without that Host, new unknown wording safely requires Q3. Calendar duration equivalence must be
established by product context; do not silently equate arbitrary months to fixed days.

Initial UNRESOLVED metadata is a safety hold, not a confirmed semantic delta. A complete
supported restatement at ingestion avoids that hold. No later caller classification can replace the extraction. Once any assessment confirms a changed
meaning, subsequent equal effects or caller hints cannot erase it. Revision and
assessment histories are retained, hash checked, and bound to the original accepted
Q3 identity. A new canonical Q3 ACCEPT of a revised definition records the reviewed
revision hashes. REVISE and REJECT cannot close them; old prototype bindings go stale.

Q4 OPEN and canonicalization both use require_q3_acceptance, which independently checks
underlying revision history through require_no_unresolved_material_revision. Public
engineering handoff uses that same guard and the valid Q4 canonical baseline consumer.
Mutable required_gate is not the sole safety source. Gates, decisions, maturity, Product
Authority, Driving Control, Human Decision Port and Controlled V1 major are unchanged.

## Validation boundary

Host semantic extraction is the existing non-authoritative Agent reasoning boundary,
not a deterministic natural-language entailment prover. Tests use explicitly synthetic
captured before/after effects and real Runtime comparison, binding and progression code.
They establish interface safety and recorded semantic cases, not unrestricted live-model
accuracy or proof that every future Host interpretation is semantically correct. No
new external model calls, live Human validation, installation or activation occur here.
