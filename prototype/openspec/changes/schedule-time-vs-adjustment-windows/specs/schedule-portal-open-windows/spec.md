# Spec Delta

## Purpose

Defines that teacher and student portal open windows are independent of **scheduling-side** enforcement details, and that adjustment apply availability is gated by adjustment permission plus teacher windows. Module「排课时间设置」and「调课管理」SHALL stay linked (same open/closed).

**Source of truth:** Menu PRD V0 (20261209) G04/G05; this delta aligns to that.

## ADDED Requirements

### Requirement: Module time setting only gates scheduling time constraints

The system SHALL treat the schedule-module「排课时间设置」as enabling or disabling **scheduling-side** time rules only (term window, blackout/occupied markers, and related schedule-time enforcement). The system SHALL NOT use this module permission alone as the gate for teacher adjustment apply; adjustment apply also requires「调课管理」open and teacher windows.

#### Scenario: Time setting and adjustment stay linked

- **WHEN** an administrator toggles「排课时间设置」or「调课管理」
- **THEN** the other column updates to the same open/disabled state immediately (同开同关)

#### Scenario: Force-open schedule closes adjustment

- **WHEN**「排课时间设置」is disabled while schedule permissions remain open (强开排课)
- **THEN**「调课管理」is closed and cannot stay open alone

### Requirement: Teacher portal window gates adjustment apply

The system SHALL allow a teacher to start调/停/补/加课申请 only when both hold: (1)「调课管理」is open, and (2) current time falls within teacher adjustment open window / allowed date range. Because of 同开同关,「排课时间设置」is also open whenever「调课管理」is open; window isolation (not module mutex) separates writable schedule vs adjustment periods.

#### Scenario: Within teacher window and adjustment open

- **WHEN**「调课管理」is open and the current time is inside the teacher adjustment open window
- **THEN** the teacher can enter调/停/补/加课申请 flows

#### Scenario: Outside teacher window

- **WHEN**「调课管理」is open but the current time is outside the teacher adjustment open window
- **THEN** the teacher cannot submit new调/停/补/加课申请 and receives a clear closed-window indication

#### Scenario: Adjustment module closed

- **WHEN**「调课管理」is closed for the schedule module
- **THEN** the teacher cannot start调/停/补/加课申请 regardless of teacher windows

### Requirement: Student view window is independent of adjustment

The system SHALL use「学生查看课表时间」only to gate student timetable viewing. The system SHALL NOT use the student window to enable or disable teacher adjustment apply.

#### Scenario: Student view closed while adjustment open

- **WHEN**「调课管理」is open and student view window is outside the current time
- **THEN** students cannot view the timetable under that student-view gate, while teacher adjustment apply still follows the teacher-window rules above

### Requirement: Module table labels clarify scheduling vs portal windows

The schedule-module setting table SHALL label the time column as「排课时间设置」, and tip text SHALL state 同开同关 with「调课管理」, distinguish scheduling constraints from portal windows, and forbid legacy「可并存、不联动」copy.

#### Scenario: Operator reads module setting tip

- **WHEN** an administrator opens排课模块设置 tip
- **THEN** the tip describes 同开同关、强开排课关调课、and window isolation—not「可并存不联动」
