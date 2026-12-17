# Design

## Context

See proposal.md — Why. Today `runAdjustmentHolidayAutoCancel` walks all slots matching holiday weekday/date and upserts cancel with **no origin filter** (prototype bug relative to product: 调课也不该进自动停). Classroom origin: `fromAdjustmentId` / `isAdjustmentBatchSecondarySlot`. Manage toolbar: 新增公假日停课 | 一键启用 | 导出. Daily catch-up currently only `onlyDate=today` — product requires **daily job scans all enabled holidays** (full date ranges).

## Goals / Non-Goals

**Goals:**

- Split scan by slot origin; 排 auto-cancel, 调 → pending confirm only.
- Daily schedule: iterate **all enabled holidays** (not only “today’s date”).
- Badged 停课确认 + **drawer** batch 停/不停 for manage-term.
- Skip persists for that meeting under that holiday scope; re-enter only if调整后落入**别的假日范围**.

**Non-Goals:**

- Real cron (prototype simulates daily full scan).
- Changing holiday CRUD / 一键启用 / makeup rules.
- Any auto-suspend path for 调 slots.
- Expanding week-range matching beyond current weekday+date rules.

## Decisions

### 1. Origin detection

- **Decision**: `isAdjustmentBatchSecondarySlot(slot)`（或 `fromAdjustmentId` 非空）→ 调；否则 → 排.
- **Why**: 与课表（排）/（调）、批量调课来源列同口径.

### 2. Scan & auto-cancel filter

- **Decision**: `runAdjustmentHolidayAutoCancel`（启用时 + 每日调度）对每个已启用假日扫其**全部 dates**：
  - 排 → upsert cancel（现有路径）.
  - 调 → upsert pending；**绝不** push cancel.
- **Daily job**: 改为扫**全部启用假日全日期**（弃用/注释仅 `onlyDate=today` 的窄补跑，或保留 today 为额外增量但主路径是全量）.
- **Why**: 产品确认「所有启用的节日每天都会调度扫一遍」.

### 3. Pending / skip store

- **Decision**:
  - `holidaySuspendPending`: 展示字段至少含 **课号、小组、时间场地教师、停课假日名称**（另可带 date/term/taskId/slotId/holidayId）.
  - `holidaySuspendSkipped`: 键 `holidayId|date|taskId|slotId`（或 holidayId+slot 等价）；表示该堂在该假日范围已确认不停.
- **再入队条件**: 同一 skip 键不回流；若课堂**再次调课**产生新节次且匹配**另一假日**（不同 holidayId / 不同假日日期范围）→ 新 pending，需再确认.
- **Why**: 产品确认不停课后不再纳入；仅「去到别的假日范围」再确认.

### 4. UI

- **Toolbar**: `停课确认` 在「新增公假日停课」左侧；角标 = 管理页 `#adjustment-holiday-term` 所选学期 pending 数；0 隐藏；进页默认学期 = 默认查询学期.
- **Surface**: **抽屉**（非弹窗），因数据量大；勾选 + 停课确认 / 不停课确认 / 关闭. 列表/筛选对齐调课左侧：Week/Date/Day/Time/Venue + 课程组短名等；PRD 现行版 `公假日停课20261217V2`.
- **List columns (min)**: 课号、小组、时间场地教师、停课假日名称（日期可并入假日或单独列，实现时可读性优先）.

### 5. Confirm actions

- **停课确认**: 生成公假日系统停课 + 移出 pending；`reviewComment` 可标「公假日停课确认」.
- **不停课确认**: 写 skip + 移出 pending；不生成停课；角标减少.
- 未勾选 → 提示，不改队列.

### 6. Badge scope

- 跟随管理页学年学期下拉；与列表筛选学期一致.

## Risks / Trade-offs

- [每日全量扫性能] 启用假日多、课表大 → Mitigation: 原型可接受；正式环境需调度窗口/增量（非本期）.
- [防重三态] cancel / pending / skip → Mitigation: 已有 cancel → 不入 pending；有 skip → 不入 pending 不 auto；pending 幂等 upsert.
- [角标不同步] → Mitigation: 启用 / 每日扫 / 确认 / 切学期后统一 sync badge.
- [原型曾对调课误自动停] → Mitigation: 修分流后调课不再进自动停；演示以 pending 为准，不为「回溯撤销」单开产品故事.

## Migration Plan

1. Store + scan split + daily full enabled-holiday scan.
2. Drawer + badge + confirm actions.
3. Demo seed: 启用假日 + 调课节次 → 角标可见.
4. Rollback: 隐藏按钮；自动停恢复旧逻辑仅作注释回退，不作为产品默认.

## Open Questions

- （无；2026-12-17 产品已确认：每日扫全部启用假日、角标跟管理学期下拉、skip 至换假日范围再确认、抽屉、调课从不自动停。）
