# Spec Delta

## Purpose

Define how Academic Affairs business events request Finance billing, consume payment results, and apply outstanding-fee gates across registration, appeals, documents, and graduation release.

## ADDED Requirements

### Requirement: Canonical billing handshake for AAO-triggered fees
For every AAO-originated payable item, the academic system SHALL follow this observable handshake:

1. Academic event approved or accepted as billable
2. Finance invoice / ePayment order created (or requested)
3. Student pays through Finance channel
4. Payment confirmation reaches AAO (receipt / callback / status sync)
5. AAO completes the academic action (process appeal, add retake course, arrange postage, release document)

#### Scenario: Final exam appeal requires paid receipt before processing
- **WHEN** a student submits a final-exam appeal for a course
- **THEN** Finance MUST be requested to generate an ePayment invoice for RM 50.00 per course
- **AND** Exam Unit MUST wait until payment receipt / paid status is confirmed before processing the appeal

#### Scenario: Successful appeal waives fee
- **WHEN** a final-exam appeal result is successful
- **THEN** the appeal fee MUST be marked waived / refundable per Finance policy integration
- **AND** when unsuccessful, the fee MUST remain non-refundable

#### Scenario: Retake or extra-credit add waits for payment
- **WHEN** AC approves a retake or extra-credit course add that requires payment
- **THEN** a Finance bill MUST be generated for the student
- **AND** the course MUST NOT be added to the timetable until payment is confirmed
- **AND** if the student cancels within the allowed registration window and AC approves, Finance MUST cancel or refund the bill accordingly

### Requirement: Outstanding fee gate blocks academic actions
The academic system SHALL block or reject the following actions while Finance reports outstanding fees for the student, unless Finance/policy explicitly grants an exception:

- New-semester course registration and timetable access
- Programme transfer / resumption approval
- Collection of transcript / graduation certificate / degree certificate
- Attendance at convocation where Finance clearance is required
- Miscellaneous document issuance when the student is suspended for outstanding fees

#### Scenario: Unpaid previous-semester fees block registration
- **WHEN** a student with outstanding fees attempts course registration for a new semester
- **THEN** registration access MUST remain blocked
- **AND** after Finance confirms payment and unblocks, registration MUST become available

#### Scenario: Certificate withheld until fees cleared
- **WHEN** a graduate attempts to collect certificates or transcript while fees remain outstanding
- **THEN** AAO MUST withhold release
- **AND** after outstanding fees are cleared, release MAY proceed

### Requirement: Document postage is bill-then-fulfil
Hardcopy document delivery requested through AAO miscellaneous application SHALL require Finance billing for applicable envelope/courier fees before AAO arranges delivery and records tracking information.

#### Scenario: Postage paid then tracking recorded
- **WHEN** a student submits a miscellaneous form requesting hardcopy delivery and pays the postage bill
- **THEN** AAO MUST be notified to arrange courier
- **AND** the tracking number MUST be recordable against the application

### Requirement: Fee event identifiers are stable for Finance mapping
Each billable AAO event SHALL expose a stable business key for Finance mapping, including at least: student ID, fee family code, academic term (when applicable), course code (when per-course), quantity, and requesting AAO unit.

#### Scenario: Appeal maps per course
- **WHEN** a student appeals two final-exam courses
- **THEN** billing MUST be identifiable per course (quantity 2 × appeal fee family)
- **AND** each line MUST carry student ID and course identity for reconciliation

### Requirement: Non-AAO payments are not created by AAO modules
AAO modules MUST NOT create invoices for tuition, accommodation, visa, or third-party photography. They MAY display or consume clearance status provided by Finance / owning offices.

#### Scenario: Convocation robe deposit handled at Finance counter
- **WHEN** a graduate collects a graduation robe
- **THEN** robe deposit payment and refund remain Finance-counter processes
- **AND** AAO ceremony checklists MAY require deposit/outstanding clearance evidence without issuing the deposit invoice themselves
