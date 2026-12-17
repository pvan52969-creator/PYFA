# Spec Delta

## Purpose

Defines how public-holiday suspension splits schedule-origin vs adjustment-origin class meetings: auto-suspend only the former, queue the latter for drawer-based confirm/skip, with a term-scoped toolbar badge.

## ADDED Requirements

### Requirement: Auto-suspend only schedule-origin meetings

When enabled holidays are scanned (on enable or by the daily scheduler), the system SHALL auto-create holiday cancel records only for meetings whose origin is **排课**. Meetings whose origin is **调课** MUST NEVER be auto-suspended.

#### Scenario: Enabled holiday auto-stops schedule slots only

- **WHEN** a holiday is enabled and its date range covers a weekday that has both a schedule-origin meeting and an adjustment-origin meeting
- **THEN** the system creates a holiday cancel record for the schedule-origin meeting
- **AND** does not create a holiday cancel record for the adjustment-origin meeting from that scan

#### Scenario: Daily scheduler scans all enabled holidays

- **WHEN** the daily scheduler runs
- **THEN** it scans every enabled holiday across that holiday’s date range (not only “today”)
- **AND** applies the same origin split: 排课 auto-cancel, 调课 enqueue for confirm

### Requirement: Adjustment-origin meetings enter pending confirm queue

For each enabled-holiday date that matches an adjustment-origin meeting not already cancelled for that holiday+date+slot and not marked “不停课确认” for that holiday scope, the system SHALL upsert a pending suspend-confirm item.

#### Scenario: Queue item shows class and holiday fields

- **WHEN** an adjustment-origin meeting is queued
- **THEN** the pending item exposes at least: course code, group short name, Week, Date, Day, Time, Venue, teachers, shared teaching code, link group, and holiday name to suspend

#### Scenario: Drawer filters and display conventions

- **WHEN** the admin opens the suspend-confirm drawer
- **THEN** filters include course code, group, Week, Date, Day, Time, Venue, teacher, holiday name, shared teaching code, and link group
- **AND** Time is shown on a single line without wrapping
- **AND** Day uses English short labels (Mon…Sun)

#### Scenario: Skip stays out until different holiday scope

- **WHEN** an admin confirmed “不停课” for a meeting under a holiday scope
- **THEN** subsequent scans MUST NOT re-queue or auto-suspend that meeting for that same holiday scope
- **AND** IF the meeting is adjusted again and the new arrangement falls under a **different** holiday range
- **THEN** the system MAY enqueue a new pending confirm for that new holiday match

### Requirement: Toolbar 停课确认 entry with badge

On the holiday manage tab action bar, the system SHALL provide **停课确认** to the left of **新增公假日停课**. The badge SHALL count pending items for the **academic session selected in the manage-term dropdown** (page default = default query term). When count is 0, the badge SHALL be hidden.

#### Scenario: Badge follows manage term

- **WHEN** the manage term dropdown is set to term T with N pending items
- **THEN** the 停课确认 badge shows N
- **AND** changing the dropdown to another term updates the badge to that term’s pending count

### Requirement: Drawer batch confirm suspend or skip

Opening 停课确认 SHALL open a **drawer** listing pending items for the selected manage term with multi-select. The admin SHALL be able to:

1. **停课确认** — create holiday cancel records for selected rows, then remove them from pending.
2. **不停课确认** — record skip for those rows without cancel records, remove them from pending and badge.

#### Scenario: Confirm suspend generates cancel records

- **WHEN** the admin selects one or more pending rows and chooses 停课确认
- **THEN** the system creates holiday cancel records for those rows
- **AND** those rows leave pending and the badge
- **AND** the holiday suspension record list can show the new cancels

#### Scenario: Confirm skip removes without cancel

- **WHEN** the admin selects one or more pending rows and chooses 不停课确认
- **THEN** the system does not create cancel records
- **AND** those rows leave pending and the badge
- **AND** the same holiday-scope match is not re-queued by later scans

#### Scenario: No selection blocked

- **WHEN** the admin clicks 停课确认 or 不停课确认 with no rows selected
- **THEN** the system prompts to select rows and does not change the queue
