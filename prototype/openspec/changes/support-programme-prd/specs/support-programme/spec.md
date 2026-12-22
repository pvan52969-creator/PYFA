# Spec Delta

## Purpose

Defines Support as programme-level sharing across course offering: course defaults, section manage/apply, history derivation, exclusion rules, and teacher-arrangement visibility—without inventing unconfirmed school policy.

## ADDED Requirements

### Requirement: Support object is programme, not college

The system SHALL treat Support targets as programme codes (Support Programmes). UI labels and selectable options SHALL use programme terminology. Legacy college codes MAY be expanded to the programmes under that college for display and persistence compatibility; new selections SHALL be programme codes.

#### Scenario: User picks Support targets

- **WHEN** a user opens Support multi-select (special course defaults or section Support manage)
- **THEN** options are programmes from the programme catalog
- **AND** labels present programme code and programme name

#### Scenario: Legacy college code in stored data

- **WHEN** stored Support values contain a college/school code that is not a programme
- **THEN** the system expands that code to the programmes belonging to that school for display and further editing
- **AND** does not invent programmes outside that school

### Requirement: Exclude programmes under the offering unit

The system SHALL NOT allow selecting programmes that belong to the same offering unit (college/department) as the course/section. Empty offering unit SHALL NOT invent an exclusion set beyond what the resolved unit provides.

#### Scenario: Save blocked or filtered for home-unit programmes

- **WHEN** the user selects a programme whose school matches the section’s offering unit
- **THEN** that programme is not accepted as Support
- **AND** the selectable list excludes those programmes

### Requirement: Course-level default Support programmes

Special Course Settings SHALL allow maintaining zero or more default Support programmes per listed course code. Empty defaults SHALL mean no Support is auto-applied for that code.

#### Scenario: Save course defaults

- **WHEN** the user saves default Support programmes on a special-course row
- **THEN** those programmes become the course-code defaults
- **AND** the list shows a Support programmes summary

#### Scenario: Empty defaults do not invent Support

- **WHEN** a listed course has no default Support programmes
- **THEN** applying defaults to a new or empty section SHALL NOT invent Support programmes

### Requirement: Support history is derived at course default layer

For special course settings, Support History SHALL be derived: Y when one or more default Support programmes are selected, N otherwise. Users SHALL NOT manually edit Support History on that form. Course codes not in the special-course list SHALL be treated as Support History N when read for plan display.

#### Scenario: Derive Y from selected programmes

- **WHEN** at least one default Support programme is checked and saved
- **THEN** Support History is Y and read-only

#### Scenario: Derive N when none selected

- **WHEN** no default Support programmes are selected
- **THEN** Support History is N and read-only

#### Scenario: Unlisted course code

- **WHEN** a course code is not in the special-course settings list
- **THEN** Support History shown from that source is N

### Requirement: Apply course defaults to section only when Support empty

When initializing or opening a major offering section for a course with default Support programmes, the system SHALL copy those defaults into the section only if the section has no Support programmes yet. Existing section Support SHALL NOT be overwritten by later changes to course defaults.

#### Scenario: Empty section gets defaults

- **WHEN** a section has empty Support and the course code has defaults
- **THEN** the section Support programmes are set to those defaults

#### Scenario: Existing section Support preserved

- **WHEN** a section already has one or more Support programmes
- **THEN** applying course defaults SHALL leave section Support unchanged

### Requirement: Section Support manage / apply

Major offering (and shared Support-manage entry points that reuse the same modal) SHALL allow viewing current Support programmes and selecting programmes to save on the section. Saving SHALL persist programme codes on the section and share the offering task with the selected Support programmes so their administrators can participate in teacher arrangement for that task per the visible product hint.

#### Scenario: Save Support programmes on section

- **WHEN** the user confirms Support manage with one or more programmes selected
- **THEN** the section stores those programme codes
- **AND** the user is informed that the task is shared with those Support programmes for teacher arrangement

#### Scenario: Clear Support programmes

- **WHEN** the user confirms Support manage with no programmes selected
- **THEN** the section Support programmes are cleared

### Requirement: Offering plan shows Support history read-only

The major offering plan edit drawer SHALL show Support History as read-only from special-course settings (or N if unlisted). Users SHALL NOT change Support History on the plan drawer.

#### Scenario: Plan drawer history

- **WHEN** the user opens the modify teaching-task drawer on offering plan
- **THEN** Support History is displayed read-only
- **AND** cannot be edited there

### Requirement: Documentation exclusivity for unconfirmed rules

Requirements documents for this capability SHALL mark only prototype-visible UI/tip/alert behavior as 已明确. Items not confirmed in product discussion SHALL be listed as 未确认 / UC and MUST NOT be labeled 已明确.

#### Scenario: Unknown elective/special parity

- **WHEN** whether elective or special offering fully shares the same Support manage rules is not confirmed beyond shared modal reuse in the prototype
- **THEN** the PRD records it as 未确认 rather than asserting full parity as 已明确
