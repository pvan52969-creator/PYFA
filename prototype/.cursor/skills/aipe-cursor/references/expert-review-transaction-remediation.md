# Expert Review Scoring Field Authority Corrective.2

Corrective.2 is a focused, dark Stage A repair for scoring-field write authority
and Page Field Usage. It preserves the Corrective.1 assignment outcome and does
not execute Stage B or modify Real Canary.

## Canonical field discovery

Score and comment field IDs must be resolved dynamically from the Business Field
Model. Each field must independently close to `BO-EXPERT-REVIEW`, authoritative
human input, user-entered derivation, Product scoring semantics, and the preserved
Human Decision. A familiar field name is not authority.

The current absence of local write authority and target-page usage is evidence of
the blocker, not permission to infer defaults. A form requirement cannot create
write authority by itself.

## Minimal proposed authority

For each dynamically resolved scoring field, Stage B may replace the target
application's `NONE` rule only with this bounded rule:

- application `APP-STUDENT-SERVICE-UI`;
- role `REVIEW_EXPERT`;
- page `PG-PORTAL-PROJECT-EXPERT`;
- mode `EDIT_BEFORE_SUBMIT`;
- state `DRAFT_OR_RETURNED`;
- permission/data-scope match, before-final-submission, and unified
  score/comment-submission preconditions.

This is not global write access. Partial submission and post-submission editing
remain prohibited.

The same two fields must be declared as canonical Product Action inputs and as
required, editable `FORM`/`INPUT` Page Field Usage records on the project expert
Page. Product Action input authority precedes Page demand, so Page Usage cannot
reverse-create an undeclared Product input.

## Transaction and propagation

Score and comment remain one `ATOMIC_SCORE_AND_COMMENT` transaction using
`ACT-F-PROJECT-04-05-ACTION` and
`FORM::PG-PORTAL-PROJECT-EXPERT::COMPLETE-PROJECT-REVIEW`. Candidate.21, .22,
.23, and .30 must all bind the same application, Page, action, carrier, role,
inputs, and submission boundary.

Product input and field-authority changes mark Semantic Support stale. The full
dynamically discovered governed population must be regenerated and pass L0, L1,
L2, provenance, and authority-safe checks at 100% before downstream consumption.

Stage A does not formally install this package, mutate Product truth or Real
Canary, rebuild Human View, create an HG-Q2 revision, resume Runtime, replay
Prototype, execute candidate.31, or alter application code.

## Corrective.3 canonical materialization

Corrective.3 supersedes the Corrective.2 proposal dictionaries as promotion
authority. Each proposed Field Write Authority, Page Field Usage, C21 execution
path/Page Task, C22 target/trigger/placement, C23 applicability, and C30 binding
is now an instance of its shipped governed schema and is validated directly with
Draft 2020-12. Singular aliases such as `role_ref`, `page_ref`, and
`applicable_state_refs` are invalid for Field Write Authority.

Assignment remains one administrator-owned expert-pool plus reviewer-selection
transaction. Scoring remains one reviewer-owned form transaction with score and
comment as required inputs and one submit boundary. Schema validity cannot
override these semantics: wrong role, Page, field, carrier, task, partial submit,
draft capability, post-submit edit, dangling reference, or premature C30 binding
fails closed.

This is still a dark Stage A package. Future Stage B must apply Product and field
authority changes, mark Semantic Support stale, regenerate the full dynamically
discovered governed baseline, pass 100% authority-safe revalidation, and only
then promote C21 through C30. Candidate.31 is not executed here.
