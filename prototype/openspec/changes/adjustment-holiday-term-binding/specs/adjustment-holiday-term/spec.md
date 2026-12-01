# Spec Delta

## Purpose

Defines reading term holidays from the academic calendar, enabling them to start automatic class cancellation, and keeping the manage list free of session-detail drawers and HR sync intake.

## ADDED Requirements

### Requirement: Manage list reads term calendar holidays

The public-holiday manage list MUST show holidays for the selected academic term from the school calendar (校历). The term filter MUST default to the current display term and MUST NOT offer “全部”. The manage surface MUST NOT require a sync-from-HR action to populate the list.

#### Scenario: Open manage for a term

- **WHEN** the user opens the manage tab with term T selected
- **THEN** the list shows calendar holidays belonging to term T
- **AND** no “同步人事假日” (or equivalent sync) control is required to see those holidays

#### Scenario: Switch term

- **WHEN** the user selects another term U
- **THEN** the list shows calendar holidays for term U only

### Requirement: Enable starts automatic stop-class for holiday dates

Each listed holiday MUST provide an enable switch. **WHEN** the user enables a holiday, the system MUST start automatic cancellation for scheduled sessions on that holiday’s dates under the holiday’s term (system cancels with holiday id and term). Disabled holidays MUST NOT receive new auto-cancels from the job. System auto-cancels MUST NOT present an Approval Log.

#### Scenario: Enable holiday cancels sessions on its dates

- **WHEN** the user enables a calendar holiday under term T covering date(s) D
- **THEN** scheduled sessions for term T on those dates are auto-cancelled as system holiday cancels
- **AND** those cancels appear on the stop-class record list filtered to term T

#### Scenario: Disabled holiday does not auto-cancel

- **WHEN** a holiday is disabled
- **AND** a daily catch-up job runs for a date covered by that holiday
- **THEN** no new auto-cancels are created for that holiday

### Requirement: Manage list has no session-detail entry

The manage Action column MUST NOT open a per-holiday session-detail drawer. Session rows MUST be viewed on the public-holiday stop-class record tab.

#### Scenario: No detail link

- **WHEN** the user views a manage-list row
- **THEN** no “详情” control opens the holiday session-detail drawer

### Requirement: Manual add under term calendar set

The user MAY manually add a holiday under the selected term so it appears with calendar holidays; enabling it MUST follow the same auto-cancel rules as calendar holidays.

#### Scenario: Manual holiday enable

- **WHEN** the user adds a holiday under term T and enables it
- **THEN** sessions on its dates for term T are auto-cancelled as for calendar holidays
