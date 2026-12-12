# Tasks

> 2026-12-09 对齐菜单 PRD V0：同开同关；废止「开放调课强制关时间设置」旧互斥表述。交付真源为 PRD。

## 1. 文案与模块表头

- [x] 1.1 模块列展示为「排课时间设置」（key 仍 `timeSetting`）
- [x] 1.2 更新 `#page-schedule-module-setting` tip：同开同关 + 强开排课关调课；废止可并存不联动
- [ ] 1.3 在排课时间设置页为教师/学生开放时间核副说明（若仍缺）

## 2. 模块闸联动

- [x] 2.1 `applyScheduleModuleSettingCascade`：timeSetting ↔ adjustment 同开同关；强开排课关调课
- [ ] 2.2 手测：改一列另一列同步；强开排课时调课保持关

## 3. 窗口判定 helper

> **另排（2026-12-09）**：本期以菜单 PRD V0（审核中）为交付真源；审核通过后再升 V1。下列 helper **不阻塞文档定稿**，实现另排期。

- [ ] 3.1 `isScheduleTeacherPortalOpen` / `canTeacherStartAdjustmentApply`（不单独依赖 timeSetting；同开同关已保证）— 另排
- [ ] 3.2 `isScheduleStudentPortalOpen` — 另排

## 4. 集成核对

- [ ] 4.1 同开 + 窗隔绝：排课窗与调课窗不重合时可各自按窗写入 — 随 helper 另排
- [ ] 4.2 调课开但窗外：不可申请；学生窗不影响教师申请 — 随 helper 另排
