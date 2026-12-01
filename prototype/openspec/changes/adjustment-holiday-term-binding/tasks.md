# Tasks

## 1. Term calendar holiday source

- [x] 1.1 Add prototype `getSchoolCalendarHolidays(term)` (fixture keyed by term start/end) — verify different terms return different holiday sets
- [x] 1.2 Persist per-holiday `enabled` (and stable id) for calendar/manual rows under term — verify toggle survives re-render

## 2. Manage list UX

- [x] 2.1 Term filter (`includeAll: false`, default current display term); list from calendar API — verify no sync button on manage toolbar
- [x] 2.2 Enable switch column; on enable run auto-cancel for that holiday’s dates; on disable stop further job cancels — verify enable creates system cancels on 停课记录 for that term
- [x] 2.3 Remove manage「详情」; keep 修改记录 — verify no detail drawer from Action
- [x] 2.4 Keep manual add under selected term (same list + enable rules); remove/demote primary「公假日停课确认」勾选课节入口 — verify manual row appears under term only

## 3. Auto-cancel + record

- [x] 3.1 Implement cancel upsert for holiday dates (holidayId + term + slot); optional daily catch-up for enabled holidays covering today — verify re-enable/re-run does not duplicate
- [x] 3.2 System holiday cancels omit Approval Log — verify in detail
- [x] 3.3 Smoke: switch term → enable a holiday → 停课记录 shows cancels; disable another → no new cancels on catch-up — verify once in UI
