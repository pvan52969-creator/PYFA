# Design

## Context

See proposal.md — Why. Latest product correction:

- Holidays already live in **教务校历** under each term (term has start/end; calendar lists holidays).
- This page **reads** term holidays — **no Sync / no checkbox 纳入 / no HR confirm as primary**.
- Operator **enables** a holiday → auto-cancel for that holiday’s dates starts (cancel scheduled sessions on those dates).
- Manage list stays archive-level; sessions on 停课记录.

```
Term (校历: start ~ end + holidays[])
  |
  +-- Manage list: read holidays for selected term
  |     [启用] switch per holiday
  |     optional manual add into calendar/term holiday set
  |
  +-- On enable (and daily catch-up while enabled)
        for each holiday date → cancel all scheduled sessions that day
          --> 停课记录 (holidayId + term, no approval log)
```

## Goals / Non-Goals

**Goals:**

- Single mental model: 校历假日 → 启用 → 自动停课 → 停课记录.
- Term-scoped list from calendar; remove sync UX.
- Remove manage 详情.

**Non-Goals:**

- Building full 校历维护 module in this change (prototype: term-scoped holiday fixture standing in for 校历).
- HR sync button or confirm-and-pick-slots as primary flow.
- Real cron (prototype: enable triggers cancel for covered dates + optional「补跑今日」).

## Decisions

### 1. Data source = 校历 under term

- **Choice:** Manage list loads `getSchoolCalendarHolidays(term)` (prototype fixture keyed by term). No sync button.
- **Why:** Holidays already entered 校历 upstream.
- **Alternative:** Sync from HR on this page — rejected by product.

### 2. Enable starts auto-cancel

- **Choice:** Turning **enabled** on runs (or queues) auto-cancel for all dates of that holiday in the term: create system cancels for scheduled sessions on those dates. While enabled, a daily job also covers “today” so late-scheduled classes get cancelled. Turning **off** stops further cancels; already created cancels remain unless a later revoke feature exists (out of scope).
- **Why:** “启用后直接开始停课.”
- **Alternative:** Enable only arms a job with no immediate effect — weaker than “直接开始.”

### 3. Manual add

- **Choice:** Manual add appends a holiday into the term calendar set (same list); default can be enabled or disabled — **default enabled=false**, user turns on to start cancel (consistent control). If product wants “add and start,” they enable once.
- **Why:** One switch controls go-live.

### 4. Drop primary「公假日停课确认」

- **Choice:** Remove or demote confirm-pick-slots; list is calendar-driven + enable.
- **Why:** Avoids second intake path.

### 5. No manage 详情

- Unchanged: sessions only on 停课记录.

## Risks / Trade-offs

- [Enable cancels many sessions at once] → Confirm dialog on first enable optional in UI.
- [校历 fixture vs real API] → Abstract `getSchoolCalendarHolidays(term)`; fixture for prototype.
- [Disable does not undelete cancels] → Document; revoke later if needed.

## Migration Plan

1. Introduce term-keyed calendar holiday fixture + `enabled` state store (or field on mirrored archive).
2. Manage: term filter, list from calendar, enable toggle, remove sync/confirm primary + 详情.
3. On enable: run auto-cancel for holiday dates; wire daily catch-up for enabled holidays covering today.
4. Smoke: select term → see calendar holidays → enable → 停课记录 shows cancels.

## Open Questions

- None blocking. Immediate cancel on enable for **all** holiday dates (not only today) is assumed.
