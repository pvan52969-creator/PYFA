# Tasks

## 1. Implementation prep

- [x] 1.1 Install the company admin UI skill from `/Users/peter/Desktop/Work(ly)/1、资料文件/2、技能文档/skill安装包/ly-skill.zip` into the Cursor skill path used at implementation time, then verify `SKILL.md` / `DESIGN.md` / `MIGRATE.md` are readable
- [x] 1.2 Read the installed skill and keep this change inside the current prototype shell; verify no restyle is planned for existing 培养方案 / 开课 / 排课 pages
- [x] 1.3 Confirm `openspec/changes/exam-admin-first-prototype/` still matches the confirmed first-version scope before coding; verify proposal, spec, and design still list the ten admin pages and the agreed non-goals

## 2. Module shell and portal entry

- [x] 2.1 Enable the portal 考务管理 card in `PORTAL_APPS`, add `enterExamModule`, and verify clicking 考务管理 leaves portal mode instead of showing the under-development prompt
- [x] 2.2 Add `MODULES.exam`, `EXAM_PAGE_IDS`, `getPageModule` / `setActiveModule` wiring, and `#sidebar-nav-exam` in `index.html`; verify the sidebar title becomes 考务管理 and the ten pages appear in live order
- [x] 2.3 Register ten exam page sections and `goPage` render hooks; verify each sidebar item opens its own page and 成绩管理 / 评教管理 remain disabled placeholders
- [x] 2.4 Apply query-filter layout and outlined function buttons on exam list pages; verify first-row filters stay on the four-column standard and footer/query buttons are not `btn-ghost`

## 3. Local exam mock and Final Exam source

- [x] 3.1 Add `EXAM_STORE` with batches, class-level grade composition, exam classes, rooms, invigilators, seats, roster-change flags, and status rows; verify all reads and writes stay in prototype memory and do not call the live school site
- [x] 3.2 Seed a mixed fixture from local offering / roster / classroom data: at least one class with Final Exam, one without Final Exam, and one with Mid-term Exam plus Final Exam; verify generation uses Final Exam and ignores reserved `isExamScheduled` as the first-version source
- [x] 3.3 Seed at least one room whose `examSeats` differs from teaching `capacity`, and one large hall that can host multiple classes; verify exam pages read `examSeats` rather than teaching capacity

## 4. Settings and exam arrangement

- [x] 4.1 Build 设置 with term batch, type 期末考核, edit deadline, query window, publish, lock, and the previous-term unpublish reminder; verify the current Final Exam batch is visible with those fields
- [x] 4.2 Build 考试 so only Final Exam classes are listed, with manual edit of duration, Open/Closed Book, date, time, classroom type, and invigilation requirement; verify a non-Final Exam class is absent and a saved slot remains after reopening the page
- [x] 4.3 Keep scheduling manual; verify the page has no automatic timetabling action and Mid-term Exam does not create a midterm scheduling batch

## 5. Rooms, invigilation, and seats

- [x] 5.1 Build 考场 to assign rooms using roster count and `examSeats`, and show assigned room plus merge/split status; verify a room with enough exam seats can be saved onto the class row
- [x] 5.2 Build 监考人员 as the staff pool with identity, department, visibility, and leave status, and 监考 to assign pool members; verify an assigned invigilator appears on the class row
- [x] 5.3 Build 座位 grouped by date / time / room, and 大考场 with class count and candidate count; verify two classes in the same hall keep consecutive seat numbers instead of restarting from 1
- [x] 5.4 Keep exam room-slot records separate from teaching timetable room assignments; verify assigning an exam room does not overwrite schedule-room data

## 6. Check, query, and exam status

- [x] 6.1 Build 检查 so a roster change after room assignment lists the class for reconfirmation; verify the changed class appears after a mock roster edit
- [x] 6.2 When a seated candidate leaves the roster, keep original seat numbers and mark the vacant seat; verify later numbers are not compacted forward
- [x] 6.3 Build 查询 as an admin view of published arrangements inside the query window, filterable by student number; verify an unpublished or out-of-window batch does not show student arrangements
- [x] 6.4 Build 考试情况 to list candidate, class, live status code, and exam date, and display DE / AB / CH / DP / TR / EAC as codes; verify no appeal or payment action is present

## 7. Integration walkthrough

- [x] 7.1 Start the prototype and browser-walk portal → 设置 → 考试 → 考场 → 监考 → 座位 / 大考场 → 检查 → 查询 → 考试情况; verify the first-version main flow can be completed with local mock data
- [x] 7.2 Recheck that 排时间 / 排教室 pages and existing offering pages are unchanged; verify this change did not alter schedule-detail interaction or live school data
- [x] 7.3 Run `openspec validate exam-admin-first-prototype --strict` and verify the change still passes after implementation
