# 排课管理 · 菜单需求文档索引（V0）

> 生成日期：2026-12-08 · 版本戳：20261208V0
> 结构：分组/菜单/菜单20261208V0/菜单20261208V0.{docx,md}
> Word 版式基线：开课计划20260915V3（A4 横向 · 小五居中表 · 蓝表头）
> 审阅请以 **docx** 为准；md 仅为对照提纲。

| 编号 | 分组 | 菜单 | 英文 | 原型 page | 版本文件夹 |
|------|------|------|------|-----------|------------|
| 00.01 | 操作流程图 | 操作流程图 | Schedule Workflow | `page-schedule-workflow` | 操作流程图20261208V0 |
| 01.01 | 排课基础设置 | 排课模块设置 | Schedule Module Setting | `page-schedule-module-setting` | 排课模块设置20261208V0 |
| 01.02 | 排课基础设置 | 课表节次维护 | Period Maintenance | `page-schedule-period` | 课表节次维护20261208V0 |
| 01.03 | 排课基础设置 | 排课时间设置 | Schedule Time Setting | `page-schedule-time-setting` | 排课时间设置20261208V0 |
| 01.04 | 排课基础设置 | 排课规则设置 | Schedule Rule Setting | `page-schedule-rule-setting` | 排课规则设置20261208V0 |
| 02.01 | 排课表时间 | 按入学批次排 | Schedule by Intake Batch | `page-schedule-time` | 按入学批次排20261208V0 |
| 02.02 | 排课表时间 | 按教师排 | Schedule by Teacher | `page-schedule-teacher` | 按教师排20261208V0 |
| 02.03 | 排课表时间 | 按课程排 | Schedule by Course | `page-schedule-course` | 按课程排20261208V0 |
| 02.04 | 排课表时间 | 联合排课 | Joint Scheduling | `page-schedule-joint` | 联合排课20261208V0 |
| 02.05 | 排课表时间 | 课表冲突查询 | Time Conflict Query | `page-schedule-time-conflict` | 课表冲突查询20261208V0 |
| 03.01 | 自动排课表时间 | 自动排课规则 | Auto Time Rules | `page-schedule-auto-time-rule` | 自动排课规则20261208V0 |
| 03.02 | 自动排课表时间 | 自动排课 | Auto Schedule Time | `page-schedule-auto-time` | 自动排课20261208V0 |
| 04.01 | 排课表教室 | 按时间排 | Schedule Room by Day | `page-schedule-room-week` | 按时间排20261208V0 |
| 04.02 | 排课表教室 | 按场地类型排 | Schedule Room by Venue Type | `page-schedule-room-category` | 按场地类型排20261208V0 |
| 04.03 | 排课表教室 | 场地冲突查询 | Room Conflict Query | `page-schedule-room-conflict` | 场地冲突查询20261208V0 |
| 05.01 | 课表查询 | 课表查询 | Timetable Query | `page-schedule-timetable-query` | 课表查询20261208V0 |
| 05.02 | 课表查询 | 课表密度查询 | Timetable Density Query | `page-schedule-density-query` | 课表密度查询20261208V0 |
| 06.01 | 调课管理 | 教室开放时间设置 | Room Open Hours | `page-adjustment-room-open` | 教室开放时间设置20261208V0 |
| 06.02 | 调课管理 | 调课原因类型 | Adjustment Reason Type | `page-adjustment-reason-type` | 调课原因类型20261208V0 |
| 06.03 | 调课管理 | 调课申请 | Class Adjustment | `page-adjustment-teacher` | 调课申请20261208V0 |
| 06.04 | 调课管理 | 调课申请审批 | Adjustment Approval | `page-adjustment-approval` | 调课申请审批20261208V0 |
| 06.05 | 调课管理 | 调课申请管理 | Adjustment Admin | `page-adjustment-admin` | 调课申请管理20261208V0 |
| 06.06 | 调课管理 | 调课申请记录 | Adjustment Records | `page-adjustment-record` | 调课申请记录20261208V0 |
| 06.07 | 调课管理 | 公假日停课 | Holiday Suspension | `page-adjustment-holiday` | 公假日停课20261208V0 |
| 06.08 | 调课管理 | 批量调课管理 | Batch Adjustment | `page-adjustment-batch` | 批量调课管理20261208V0 |

## 本轮不生成（侧栏已隐藏/移除）

- 场地区间控制、联合排课（演示版本）、排课表教室·按课程排、自动排课表教室组、学期安排导出

## 重新生成

```bash
node scripts/generate-schedule-menu-prds.mjs
```
