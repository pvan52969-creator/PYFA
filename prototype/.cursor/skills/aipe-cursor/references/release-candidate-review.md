# Release Candidate Review and Optional Security

## Fixed ordering

`Construction → Baseline Validation → Prepare Human Review Surface → MG-Human-Review-Surface-Ready → Human Functional Review → Enhanced Security Option → Final Regression → As-built → HG-D2`.

Human Functional Review is a mandatory `HUMAN_REVIEW_TASK`, not a sixth formal Gate. Baseline PASS alone is insufficient: the Host prepares a profile-neutral Review Surface and the machine gate verifies the real review entry, applicable frontend/backend health, existing test identities, fixture coverage, concise instructions, liveness, construction hash and baseline reference. No verified entry means no Human Review. `RETURN_WITH_NOTES` marks the old Surface stale before bounded remediation, baseline regression and Surface re-preparation.

The Review Surface is a temporary authorized review environment, not production deployment. Persisted URLs are revalidated in a fresh session. Cleanup may affect only resources identified by the Surface ownership handle; unknown port owners and unrelated processes are never stopped.

The security option is a separate `HUMAN_OPTION_DECISION`. `RUN_ENHANCED_SECURITY` records `REQUESTED_BY_HUMAN`; `SKIP_ENHANCED_SECURITY` records `SKIPPED_BY_HUMAN`, never `SECURITY_VALIDATION_PASS`. No second routing confirmation is allowed.

## Security boundary

Server authorization, permission negative cases, Data Scope, state/action authorization, business-rule enforcement, PRD input validation, concurrency correctness, dependency advisory checks, and existing basic secret/exposure checks remain mandatory baseline validation.

Enhanced review is provider-neutral. Codex Security can be selected as one optional provider only after Human RUN. Provider availability alone has no routing effect. Provider technical failure, provider unavailable, finding blocker, and PASS are distinct states.

Every imported Finding begins `UNVERIFIED` and must receive `VALID`, `INVALID`, or `NEEDS_MORE_EVIDENCE`. Only VALID implementation defects or bounded hardening deltas with zero Product/authorization/architecture delta and within the authorized envelope may auto-remediate. Policy gaps and architectural changes require Human authority. VALID unresolved High/Critical findings block HG-D2.

Security remediation has an independent maximum of 3 rounds. Each fix requires targeted finding validation, affected feature tests, permission/security negative tests, integration tests, relevant concurrency/state tests, security retest, then final full regression.

## Candidate 8 recovery

An existing `DELIVERY_CONSTRUCTION / BASELINE_VALIDATION_PASS` snapshot resumes at `DELIVERY_PREPARE_HUMAN_REVIEW_SURFACE` without replaying Q1/Q2/Q3/D1/Construction. A candidate.8 OPEN Functional Review is temporarily non-actionable until its Surface is prepared and rebound; a committed Functional Review or terminal delivery is never reopened.
