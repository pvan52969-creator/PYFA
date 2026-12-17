# Tasks

## 1. Store & scan split

- [x] 1.1 在 `ADJUSTMENT_STORE` 增加 `holidaySuspendPending` / `holidaySuspendSkipped` 及唯一键工具，验证键可区分假日范围且含课节身份
- [x] 1.2 改造 `runAdjustmentHolidayAutoCancel`：排课 upsert 停课；调课只入 pending（已有 cancel/skip 则跳过），验证调课永不自动生成停课
- [x] 1.3 每日调度改为扫**全部启用假日的全部日期**（弃用或旁路仅 today 的窄补跑），启用路径复用同一分流，验证全量扫后 pending/停课记录符合来源分流

## 2. 停课确认 UI（抽屉）

- [x] 2.1 管理 Tab 在「新增公假日停课」左侧加「停课确认」按钮与角标，验证位置与功能按钮描边约定
- [x] 2.2 `syncAdjustmentHolidaySuspendConfirmBadge`：按管理页学年学期下拉统计，进页默认查询学期，0 隐藏角标，验证切学期角标变化
- [x] 2.3 新增**抽屉**：列含课号、课程组短名、Week/Date/Day/Time/Venue、授课教师、共同授课课号、联动组、停课假日名称；筛选对齐；勾选+空态；Time 单行；验证打开后展示所选学期 pending（PRD：公假日停课20261217V2）

## 3. 批量确认动作

- [x] 3.1 「停课确认」：勾选行生成公假日停课并出队，刷新角标与停课记录；未勾选提示无变更
- [x] 3.2 「不停课确认」：写 skip、出队、不生成停课；同假日范围再扫不回流；新调课落入**别的假日**可再进 pending，验证这两条路径
- [x] 3.3 演示种子：启用假日 + 调课节次 → 角标 ≥ 1，点验停/不停全流程

## 4. 联调与同步

- [x] 4.1 启用 / 一键启用 / 模拟每日调度 / 切学期后角标与抽屉一致，验证无控制台错误
- [x] 4.2 按项目惯例同步 `docs/`（若需要），验证与 prototype 行为一致
