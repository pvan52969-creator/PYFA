# Spec Delta

## Purpose

Defines how batch course adjustment selects a course class, matches teaching-group slots by shared time pattern, generates preview rows, and keeps period/day dropdowns readable above the preview table.

## ADDED Requirements

### Requirement: Course class is the entry grain
The system SHALL require the user to select a course class (by course code within the drawer term) before enabling source/target pattern controls and batch action buttons. Selecting a course class SHALL NOT by itself rewrite every teaching group's timetable; only slots that later match the chosen source pattern SHALL be adjusted.

#### Scenario: Locked until course selected
- **WHEN** the batch-course drawer is open and no course class is selected
- **THEN** date-mode, week/day/period controls, preview actions, and reason/attachment fields are not operable
- **AND** the user is guided to select a course first

#### Scenario: Selecting a course unlocks pattern controls
- **WHEN** the user confirms a course class that has at least one scheduled slot
- **THEN** source and target pattern controls become operable
- **AND** source options are derived only from that course class's scheduled slots in the drawer term

### Requirement: Source match is a time pattern within the course class
The system SHALL treat the source selection as a time pattern of teaching weeks × weekday(s) × large period block(s). Generating preview SHALL hit only teaching-task slots of the selected course class whose occurrence matches that pattern. Teaching groups that do not carry the pattern SHALL be omitted from the preview without forcing them onto the pattern.

#### Scenario: Heterogeneous groups only hit matching slots
- **WHEN** a course class has Group A on Wednesday 8:00–10:00 and Group B on Friday 14:00–16:00
- **AND** the user selects source weeks covering both, source Day = Wednesday, and source large period = 8:00–10:00
- **THEN** preview rows include Group A's matching sessions
- **AND** preview rows do not include Group B's Friday sessions

#### Scenario: Shared pattern hits multiple groups
- **WHEN** Group A and Group B both have Wednesday 8:00–10:00 in the selected weeks
- **AND** the user selects that weekday and large period as the source pattern
- **THEN** preview includes matching sessions for both groups

### Requirement: Optional teaching-group filter
The system SHALL allow the user to optionally narrow the course class to one or more teaching groups. When no group filter is set, all groups of the selected course class remain in scope for pattern matching. When a group filter is set, source options and hits SHALL consider only the filtered groups.

#### Scenario: Filter to one group
- **WHEN** the user selects a course class with multiple groups and filters to Group A only
- **THEN** source day/period options reflect Group A's scheduled slots only
- **AND** preview hits exclude other groups even if they share a similar clock time outside the filter

### Requirement: Large period blocks are the period grain
Source and target period pickers for batch course adjustment SHALL present large period blocks (slot `periodFrom`–`periodTo`), not expanded hourly checkboxes. Mapping SHALL be one-to-one by ordered source block to ordered target block, and submit SHALL write back the full target block span.

#### Scenario: Block write-back
- **WHEN** a preview row maps source block 8:00–10:00 to target block 14:00–16:00
- **AND** the user submits without conflict
- **THEN** the underlying slot's period range becomes the target block's from–to, not a single hour

### Requirement: Preview makes group impact visible
Each preview row SHALL identify the teaching group (or equivalent group label) together with course code, source date/period, and target date/period so the user can see which groups will move before submit.

#### Scenario: Empty hit set
- **WHEN** the user generates preview with a valid course and pattern that matches no scheduled slot
- **THEN** the system shows a clear empty/no-hit message
- **AND** does not invent demo rows for that course class

### Requirement: Ignore secondary adjustment slots switch
The system SHALL provide a control to ignore secondary adjustment-written slots when deriving source options and hits. When the control is on, only original schedule slots participate; when off, adjustment-written slots may also contribute to options and hits.

#### Scenario: Ignore on excludes secondary slots
- **WHEN** ignore-secondary-slots is on
- **AND** a group has both original weekly blocks and scattered adjustment-written hours
- **THEN** source options and hits use the original blocks only

### Requirement: Dropdowns must not smother the preview table
Open Day / large-period multi-select dropdowns in the batch-course form SHALL remain visually separable from the preview table (higher stacking above the table or open without being clipped into an unreadable overlap of table headers and empty-state copy).

#### Scenario: Open target period list above preview
- **WHEN** the user opens the target large-period dropdown while the preview table is visible below
- **THEN** the dropdown list is readable as a distinct overlay
- **AND** table headers such as operations remain identifiable as table chrome rather than appearing fused into the list
