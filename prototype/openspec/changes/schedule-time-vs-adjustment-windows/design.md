# Design

## Context

See proposal.md — Why. Existing pieces:

- `#page-schedule-module-setting`：`timeSetting` / 排课权限列 / `adjustment`；**已拍板同开同关**（`applyScheduleModuleSettingCascade`）。
- `#page-schedule-time-setting`：学期配置含教师调课开放、调/补/加可选日期、教师/学生查看窗。
- 菜单 PRD V0（20261209）第 12 章 G04/G05 为交付口径；本 design 与之对齐。

## Goals / Non-Goals

**Goals:**

- 固定：`timeSetting` = 排课时间约束；门户开放时间独立。
- 固定：`timeSetting` ↔ `adjustment` 勾选态一致（同开同关）。
- 定义调课入口判定：`!disabled(adjustment) && inTeacherAdjWindow`。
- 定义学生课表查看判定：`inStudentWindow`（与调课权限无关）。
- tip / 表头与 PRD 一致。

**Non-Goals:**

- 新增第二列「调课时间设置」。
- 改排时间 / 排教室详情、教室开放时间（审批用）。
- 完整教师/学生门户实现；契约 + 原型示意即可。

## Decisions

### 1. 三轨模型

```
+------------------+     +------------------------+     +----------------------+
| timeSetting      |     | teacher adj window     |     | studentView window   |
| 排课时间约束      |     | 教师调课开放/可选日期    |     | 学生查看开放时间       |
+--------+---------+     +-----------+------------+     +----------+-----------+
         |                           |                             |
         v                           v                             v
  学期窗/不排课等              调课申请入口                    学生课表查看
  （与 adjustment 同开同关）   + 需 adjustment 开放              （只读查看）
```

**拒绝：** 调课挂在 timeSetting 关闭后仍可强开；「可并存不联动」；开放调课强制关掉排课权限（旧互斥）。

### 2. 模块闸

- 改 `timeSetting` → `adjustment` 同步同一禁用态；开放时排课权限列默认开放。
- 改 `adjustment` → `timeSetting` 同步；不可单独强开调课。
- 禁用任一排课权限列或排课全关 → `timeSetting` 与 `adjustment` 均关（强开排课场景）。
- 同开时：排课/排教室窗与调课/查看窗正式禁止重合。

### 3. 判定函数边界（原型）

- `canTeacherStartAdjustmentApply` → `!isScheduleModuleDisabled('adjustment') && inTeacherAdjWindow`。
- `timeSetting` **不**单独进入调课入口函数（已由同开同关保证与 adjustment 一致）。
- 排课侧约束：`!isScheduleModuleDisabled('timeSetting')` 再叠学期窗/黑名单。

### 4. 文案

- 列名：「排课时间设置」；tip 写明同开同关与强开排课关调课。
- 废止：「可并存、不联动」「与调课不互斥且不联动」。

## Risks / Trade-offs

- [运营误以为开调课即可申请] → tip + 窗外禁用。
- [后续要管理员无视教师窗] → 独立 override，不回绑 timeSetting。

## Migration Plan

- tip + cascade 对齐；store key 不变。
- OpenSpec 与菜单 PRD 双源：以对齐后的共同口径为准，PRD V0 为交付真源。

## Open Questions

- 教师/学生窗口「起止皆空」：默认未开放；若改「空=始终开放」只改 helper。
