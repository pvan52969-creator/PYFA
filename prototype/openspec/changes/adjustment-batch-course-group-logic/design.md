# Design

## Context

See proposal.md — Why.

Current prototype (`#adjustment-batch-tab-course`) already:

- Gates most controls until a course code is picked
- Derives source weekdays / large-period keys from scheduled slots of that code
- Hits by `code × date × large-period key` across all teaching tasks sharing the code
- Shows 课程组 on preview rows

Gaps vs school mental model:

1. Old systems treated「班」as the only unit (fake groups = extra 班). Here one 班 has many 组 with different cards/times.
2. Users may read「选班 + 选周三 + 选 8–10」as「整班统一改」，但实际是「凡带该模式的组才动」——语义对，表达不够。
3. No optional 课程组 filter when they only want one group.
4. Day / 大节次 `.adj-batch-ss-multi-dd` opens over the preview table and visually merges with headers/empty cell.

Constraints: do not change time/room batch tabs; keep schedule-time/room independence; keep large-period grain already started in the UI.

## Goals / Non-Goals

**Goals:**

- Nail the matching story: **班入口 + 时间模式命中 + 组可选过滤 + 明细见组**
- Keep week/day/large-period mapping and conflict/submit path
- Fix dropdown stacking so form overlays don't fuse with the preview table

**Non-Goals:**

- Rewriting 开课分组 / 名单模型
- Auto-forcing all groups onto one timetable
- Changing 批量调时间 / 批量调教室 internal fields
- Building a full「课节勾选清单」替代周次/Day/节次（可作为远期，不在本期）

## Decisions

### 1. Matching unit = time pattern, not「整班」

```
+------------------+     +------------------------+     +------------------+
| Select 课程班    | --> | Source pattern         | --> | Hits = slots of  |
| (course code)    |     | weeks x Day x 大节次   |     | that 班 matching |
+------------------+     | (+ optional 组 filter) |     | the pattern      |
                         +------------------------+     +------------------+
```

- **Why:** Matches how AAO staff talk ("把周三上午那批课挪到周五") while respecting heterogeneous groups.
- **Alternative considered:** Force pick one 组 first (like old multi-班). Rejected as default — too many clicks when several groups share a pattern; keep as optional filter instead.
- **Alternative considered:** Checklist of every concrete session. Powerful but heavier UX; defer.

### 2. Optional 课程组 filter after 班

- Default: all groups under the code.
- When filter set: `getAdjustmentBatchCourseSourceOptions` / `collectAdjustmentBatchCourseHits` restrict to filtered task ids / group keys.
- Picker stays 班级一行（课号）；组过滤放在主表单，避免把选择器改回「一组一行」又丢班级批量。

### 3. Keep large-period keys and one-hit-per-slot

- Continue `periodFrom-periodTo` keys and whole-slot hits (already in progress).
- Preview/submit use `periodFrom`/`periodTo` spans.
- Target options remain span-aligned large blocks.

### 4. Communicate impact in preview, not by inventing a second mental model

- Ensure 课程组 column is always populated and empty-hit copy mentions「无匹配该时间模式的课堂」.
- Optional light summary before generate:「将命中 N 个组 / M 个课节」(nice-to-have if cheap).

### 5. Dropdown overlay

- Raise z-index of open `.adj-batch-ss-multi-dd` above `.table-scroll` / preview chrome inside `#modal-adjustment-batch`.
- Ensure ancestors (`form-grid`, card, weekday pane) do not `overflow: hidden` clipping the menu into the table band; prefer overflow visible on the form stack, or teleport/fixed positioning if clipping persists.
- Scope CSS to batch-course / batch modal ss-multi only — do not restyle schedule-time/room grids.

### 6. Ignore-secondary-slots stays

- Keep current switch semantics; document that「模式」优先认原排周模式，写回零散小时默认可关。

## Risks / Trade-offs

- **[Risk] Staff still expect整班同迁** → Mitigation: copy + preview group column + optional group filter; empty-hit message when pattern misses.
- **[Risk] Multi-select Day × 多组爆炸明细行** → Mitigation: keep existing date×period ordered mapping; validate equal counts; conflict gate on submit.
- **[Risk] Fixed dropdown position still overlaps on short viewports** → Mitigation: prefer flip-up when below-fold space is insufficient (if timeboxed, at least z-index + overflow).
- **[Trade-off] Optional group filter adds a control** → Worth it for异构班; default「全部组」keeps simple path short.

## Migration Plan

- Prototype-only: no data migration.
- Existing `kind: 'course'` drafts/records remain; new filter is UI state only.
- Rollback: hide group filter + revert overlay CSS.

## Open Questions

- Whether to show a pre-generate「预计命中组」chip row (defer if tasks stay small).
- Whether course picker should later support multi-班 (out of scope; current single-班).
