# Spec Delta

## Purpose

Define the Academic Affairs Office (AAO) fee inventory and ownership boundaries so later modules and finance integration share one catalog of billable academic items, excluding tuition and accommodation.

## ADDED Requirements

### Requirement: AAO fee catalog excludes student-affairs primary fees
The system SHALL treat tuition fees and accommodation fees as owned by Student Affairs / Finance, not as AAO-originated bill items. AAO MAY consume outstanding-payment status for academic gates, but MUST NOT create or recalculate tuition or accommodation charges.

#### Scenario: Tuition appears in outstanding status only
- **WHEN** a student has unpaid tuition
- **THEN** AAO workflows MAY block academic actions based on outstanding status from Finance
- **AND** AAO MUST NOT generate a tuition invoice from academic modules

#### Scenario: Accommodation fee not billed by AAO
- **WHEN** a student has accommodation charges
- **THEN** AAO MUST NOT create accommodation bills
- **AND** AAO MAY still require Finance-cleared status before releasing certificates or approving status changes

### Requirement: Catalog covers known AAO-originated fee families
The AAO fee catalog SHALL include at least the following fee families with trigger context:

1. Final examination result appeal fee
2. Course retake fee
3. Extra credit / extra elective fee (beyond study-plan load where payment is required)
4. Graduation / degree certificate fee (student photo + certificate production charge referenced by AAO graduation process)
5. Document / miscellaneous application additional charges (case-by-case per university policy)
6. Hardcopy document postage / courier / envelope miscellaneous fees collected via AAO miscellaneous fees form
7. Graduation robe deposit and late-return penalty (ceremony logistics coordinated with Finance counters; listed for gate and deposit handling clarity)

#### Scenario: Appeal fee is catalogued with known amount
- **WHEN** the catalog is consulted for final-exam appeal
- **THEN** it MUST list RM 50.00 per course
- **AND** it MUST state successful appeal fee waiver and unsuccessful non-refundable policy

#### Scenario: Postage fees are catalogued with destination rates
- **WHEN** a student requests hardcopy document delivery via AAO
- **THEN** the catalog MUST include envelope and courier rate rows from the Miscellaneous Fees Collection Form (updated 01.01.2024)
- **AND** it MUST mark courier rates as variable with express-company adjustments

### Requirement: Amount confirmation status is explicit
Every catalog item SHALL carry an amount status of `confirmed`, `variable`, or `pending-finance-confirm`. Items without a documented RM amount in AAO source materials MUST be `pending-finance-confirm` and MUST NOT be treated as final billing rates in product design until Finance confirms.

#### Scenario: Retake fee amount pending confirmation
- **WHEN** product design references course retake fee
- **THEN** the catalog MUST mark the unit amount as `pending-finance-confirm`
- **AND** MUST still define the business trigger (retake / add requiring payment within registration window)

#### Scenario: Certificate fee amount pending confirmation
- **WHEN** product design references graduation certificate fee
- **THEN** the catalog MUST mark amount as `pending-finance-confirm`
- **AND** MUST still require photo submission and payment before certificate production proceeds

### Requirement: Out-of-scope academic-adjacent charges are labelled
The catalog SHALL label the following as non-AAO primary ownership even if AAO process mentions them:

- Visa / EMGS / e-Visa related payments
- Scholarship disbursement / tuition offsets
- Professional graduation photography studio payments to third parties
- On-campus temporary guest accommodation for convocation guests

#### Scenario: Visa payment not in AAO bill catalog
- **WHEN** international student registration requires visa payment
- **THEN** the AAO fee catalog MUST mark the payment as out of AAO ownership
- **AND** AAO status workflows MAY wait on clearance signals from the owning office / Finance
