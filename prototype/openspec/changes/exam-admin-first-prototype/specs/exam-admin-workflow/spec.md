# Spec Delta

## Purpose

Provides the first academic-admin prototype for examination management: enter from the portal, run the existing ten-page final-exam workflow, and generate exam classes from Final Exam grade components plus offering, roster, and exam-seat data.

## ADDED Requirements

### Requirement: Portal exam card opens the exam admin module

The Academic Portal assessment section MUST present Examination Management / 考务管理 as an enabled application. Activating it MUST leave portal mode and open the examination admin module. Grade Management and Teaching Evaluation MUST remain unavailable placeholders.

#### Scenario: Enter exam management from portal

- **WHEN** the academic admin activates 考务管理 on the portal
- **THEN** the examination admin module opens
- **AND** the portal no longer shows 考务管理 as under development

#### Scenario: Other assessment cards stay placeholders

- **WHEN** the academic admin views the 学生考评 section
- **THEN** 成绩管理 and 评教管理 remain under-development placeholders

### Requirement: Exam admin navigation follows the existing ten-page workflow

The examination admin module MUST provide these pages in this order: 设置, 考试, 考场, 监考, 监考人员, 座位, 大考场, 检查, 查询, 考试情况. The first version MUST be academic-admin only. It MUST NOT add full teacher or student portals.

#### Scenario: Open each workflow page

- **WHEN** the academic admin opens the examination module
- **THEN** each of the ten pages is reachable from module navigation
- **AND** no separate teacher or student examination portal is required to complete the admin walkthrough

### Requirement: Exam batch settings control edit and query windows

The 设置 page MUST list final-exam batches by academic term. Each batch MUST show type 期末考核, academic-affairs edit deadline, student/teacher query window, publish state, and lock state. Publishing MUST make arrangements visible in 查询 for the configured query window. The page MUST remind the admin to unpublish the previous term after a new term starts.

#### Scenario: View current term batch

- **WHEN** the academic admin opens 设置
- **THEN** the current term Final Exam batch is listed with edit deadline, query window, publish, and lock

#### Scenario: Query after publish

- **WHEN** a batch is published and the query date is inside its query window
- **THEN** 查询 can show that batch's arrangements

### Requirement: Exam tasks are generated from Final Exam course classes

The 考试 page MUST include a course class only when that class's grade composition contains Final Exam. Course classes whose composition is continuous assessment, project, portfolio, thesis, or internship without Final Exam MUST NOT enter centralized final-exam scheduling. Mid-term Exam MUST remain allowed as a grade component on the offering side, and MUST NOT create a midterm exam-scheduling batch in this version.

#### Scenario: Class with Final Exam is listed

- **WHEN** a course class grade composition includes Final Exam
- **THEN** 考试 lists that course class for the selected Final Exam batch

#### Scenario: Class without Final Exam is excluded

- **WHEN** a course class grade composition has no Final Exam
- **THEN** 考试 does not list that course class for centralized final-exam scheduling

#### Scenario: Midterm is not scheduled

- **WHEN** a course class grade composition includes Mid-term Exam
- **THEN** the examination module does not create a midterm scheduling workflow for that class

### Requirement: Exam arrangement records class, time, mode, and room type

Each 考试 row MUST show responsible officer, course code, course class name, instructor, enrolled count, exam duration, assessment mode Open Book or Closed Book, exam date, week, weekday, exam time, period, classroom type, invigilation requirement, review status, and paper number when present. The first version MUST support manual maintenance of these fields. It MUST NOT require an automatic timetabling algorithm.

#### Scenario: Maintain one class exam slot

- **WHEN** the academic admin sets date, time, duration, assessment mode, and classroom type for a listed course class
- **THEN** 考试 shows the saved arrangement for that class

### Requirement: Room assignment uses exam seats and class roster size

The 考场 page MUST assign listed exam classes to rooms. Capacity MUST use the room exam-seat count, not the teaching seat count. The page MUST show assigned room and merge/split status. Enrolled count MUST come from the course-class roster.

#### Scenario: Assign a room with enough exam seats

- **WHEN** the academic admin assigns a room whose exam seats are greater than or equal to the class enrolled count
- **THEN** 考场 shows that room on the class row

#### Scenario: Capacity uses exam seats

- **WHEN** a room's teaching seats and exam seats differ
- **THEN** room capacity for examination uses exam seats

### Requirement: Invigilation and invigilator pool are maintainable

The 监考 page MUST show invigilation assignment against each arranged class and room. The 监考人员 page MUST list the invigilator pool with identity, department, visibility, and leave status. The first version MUST allow selecting invigilators from that pool. It MUST NOT implement the full later rule set for class-based chief/deputy invigilation.

#### Scenario: Assign invigilator from pool

- **WHEN** the academic admin assigns a pool member as invigilator for an arranged exam class
- **THEN** 监考 shows that invigilator on the class row

### Requirement: Seat and large-hall views support multi-class rooms

The 座位 page MUST list arrangements by exam date, time, and room, including exam-seat count, course class, candidate count, instructors, invigilators, and paper number. The 大考场 page MUST list rooms that can host one or more course classes in the same slot, with class count and candidate count. When multiple classes share a large hall, seat numbers MUST be consecutive across classes and MUST NOT restart from 1 for each class.

#### Scenario: Large hall hosts multiple classes

- **WHEN** two or more exam classes are placed in the same room and slot
- **THEN** 大考场 shows class count greater than 1
- **AND** seat numbers continue across those classes

### Requirement: Roster changes after room assignment require recheck

If a course-class roster is edited after exam-room assignment, 检查 MUST list that class and require the admin to reconfirm the room arrangement. The first version MUST NOT automatically reshuffle remaining students' seat numbers when a student leaves the roster.

#### Scenario: Roster edited after room assignment

- **WHEN** a course-class roster is changed after its exam room was assigned
- **THEN** 检查 lists that class as needing room-arrangement reconfirmation

#### Scenario: Withdrawn student does not compact seats

- **WHEN** a seated candidate later leaves the roster
- **THEN** the prototype keeps the original seat map and marks the vacant seat
- **AND** later seat numbers are not automatically moved forward

### Requirement: Query and exam-status pages support admin follow-up

查询 MUST let the academic admin look up arrangements by exam batch and student identity, and MUST be able to demonstrate the arrangements teachers and students would see after publish. 考试情况 MUST list candidate exam-status records for a batch, including the existing status codes used by the live system. This version MUST NOT add appeal or payment workflows.

#### Scenario: Query a student's exam arrangement

- **WHEN** the academic admin queries a published batch by student number
- **THEN** 查询 shows that student's exam arrangements for the batch

#### Scenario: Record exam status without appeal

- **WHEN** the academic admin opens 考试情况 for a batch that has status records
- **THEN** the list shows candidate, class, status code, and exam date
- **AND** no appeal or payment action is offered

### Requirement: Prototype uses local mock data and does not change the live school system

The prototype MUST use local offering, roster, classroom, and exam mock data. It MUST NOT write to the live school examination system.

#### Scenario: Walkthrough stays in prototype

- **WHEN** the academic admin completes the first-version exam workflow in the prototype
- **THEN** all reads and writes stay in prototype mock data
