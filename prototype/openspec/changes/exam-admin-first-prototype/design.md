# Design

## Context

See proposal.md — Why. Current prototype has a disabled 考务管理 portal card under 学生考评. There is no exam module, sidebar, or exam store. Live school flow is the ten-page 考试管理 chain. Offering already has course classes, rosters, reserved `isExamScheduled`, and course SLT types including Final Examination. Classrooms already carry `examSeats`.

This change is a prototype slice: academic-admin pages + local mock. Implementation later follows company admin UI skill `ly-skill`. Live school data stays read-only and out of the prototype.

```
Portal 考务管理
  -> exam module shell
      设置: Final Exam batch / publish / lock / query window
      考试: classes whose grade composition contains Final Exam
      考场: assign room by examSeats
      监考 + 监考人员
      座位 / 大考场: consecutive seats across classes
      检查: roster changed after room assignment
      查询 / 考试情况
```

## Goals / Non-Goals

**Goals:**

- One admin walkthrough matching the live ten-page order.
- Generate exam classes from Final Exam, not from every offering class.
- Reuse local offering, roster, and classroom exam-seat mock.
- Keep exam-room occupancy separate from teaching timetable occupancy.

**Non-Goals:**

- Auto-scheduling rules and priorities.
- Attendance-threshold exam bar.
- Full class-based chief/deputy invigilation rules.
- Paper workflow, deferred exam, exam-day check-in, appeal and payment.
- Teacher/student portals; grade and evaluation modules.
- Installing `ly-skill` during planning; that happens at implementation.

## Decisions

### 1. New module, not a schedule subpage

- **Choice:** Add `exam` to `MODULES`, dedicated sidebar, and `EXAM_PAGE_IDS`. Portal card `exam` becomes enabled and calls `enterExamModule`.
- **Why:** 考务 is a separate portal application under 学生考评.
- **Alternative:** Hang pages under 排课管理 — rejected; live system and portal grouping keep them separate.

### 2. Ten pages as sidebar items, matching live order

- **Choice:** Sidebar lists 设置 → 考试情况 in live order. New exam pages stay inside the current prototype app shell (portal + sidebar). Implementation reads `ly-skill` and applies that contract to the new exam pages without restyling existing 培养方案 / 开课 / 排课 pages.
- **Why:** Users already know the live sequence; the user asked to install `ly-skill` only when implementation starts.
- **Alternative:** Pixel-clone the live PHP tabs, or migrate the whole prototype to the `ly-` shell in this change — rejected for the first slice.

### 3. Exam class source = grade composition contains Final Exam

- **Choice:** A course class enters 考试 when its mock grade composition includes Final Exam. Mid-term Exam does not create a scheduling batch. Do not use “every offering class” as the source.
- **Why:** Live 成绩构成 already distinguishes Final Exam; 2026/09 offering exam-arrangement list is larger than 考试管理 rows.
- **Alternative:** Use reserved 是否排考 only — insufficient, because that flag is not yet the confirmed business source.
- **Assumption:** If both Final Exam and 是否排考 later disagree, that linkage stays open; first version follows Final Exam.

### 4. Local mock graph, no live API

- **Choice:** `EXAM_STORE` holds batches, class-level grade composition, exam classes, rooms, invigilators, seats, roster-change flags, and status rows. Seed from this repo's local offering, roster, and classroom fixtures. Portal 开课管理 currently jumps to an external demo; exam generation MUST NOT depend on opening that external demo or on a live 成绩构成 page that this prototype does not yet have.
- **Why:** Prototype must not write to the live school system. Local mock is the only safe data source for this slice.
- **Alternative:** Fetch live AC Online, or require the external 开课 demo — rejected.

### 5. Manual scheduling in v1

- **Choice:** Admin edits time, room, invigilator, and seats. Conflict hints MAY be shown as simple student/room overlap warnings. No auto-timetable engine.
- **Why:** Scope confirmed manual main flow first.
- **Alternative:** Demo auto-schedule — deferred.

### 6. Large-hall consecutive seats; no auto compact on withdrawal

- **Choice:** Shared room seats numbered continuously across classes. Roster removal after seating leaves a marked empty seat.
- **Why:** Live large halls already host many classes; school rejected automatic seat reshuffle.
- **Alternative:** Restart numbering per class — rejected by research notes.

### 7. Query is admin demonstration of published arrangements

- **Choice:** 查询 is an admin page that can filter by student/class and show what would be visible after publish and within the query window.
- **Why:** First version is admin-only; teacher/student portals are later.

## Risks / Trade-offs

- [This prototype has course SLT `Final Examination`, but no course-class 成绩构成 page] → Seed class-level grade composition in `EXAM_STORE`; do not treat reserved `isExamScheduled` as the first-version source.
- [Roster data is split across offering pages] → Exam module reads a single roster snapshot; it does not become a second roster editor.
- [Live status codes DE/AB/CH/DP/TR/EAC have no confirmed glossary in this slice] → Display the codes as-is; do not invent official names in v1.
- [ly-skill not installed in this project yet] → Implementation starts by installing the zip skill; planning does not restyle pages now. New exam pages follow that contract inside the current prototype shell.
- [Exam occupancy vs teaching occupancy] → Exam store keeps its own room-slot records; do not overwrite schedule room assignments.

## Migration Plan

- Planning only in this change. After apply: enable portal card, add module pages, seed mock, then browser-walk the ten pages.
- Rollback: revert exam module files and restore the portal card to disabled placeholder.

## Open Questions

- Official names of exam-status codes DE / AB / CH / DP / TR / EAC.
- Whether 是否排考 can later override Final Exam generation.
- Exact classroom-type dictionary: live 考场 uses both a short type list and a longer 教室类型2 list.
