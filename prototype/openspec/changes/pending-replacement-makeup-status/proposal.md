# Proposal

## Why

Pending Replacement（待补课）列表把「尚未发起补课」标成 Status=`Pending`，与教师端申请单 Status（In Progress / Cancelled / Approved / Update Required）语义打架；且补课申请撤销后未正确回到可再 Apply，Update Required 与 In Progress 的显隐规则也不一致。需要按补课生命周期统一 Status 文案、列表显隐与再次申请条件。

## What Changes

- Pending Replacement 列表 **不再出现** Status=`Pending`（页签名已表达「待补」）。
- 补课申请提交后，该课堂在关联 Status 上展示与 New Application 一致的 **In Progress**（非 Pending）。
- 支持教师对补课单 **撤销** → Status=`Cancelled`；亦保留 **Approved** / **Update Required**（及不通过 Rejected）等终结/半终结态。
- **待申请列表显隐**：
  - **永远消除**：仅当关联补课单为 **Approved**（已补回）。
  - **短暂消失**：补课单处于 **In Progress** 或 **Update Required**（未终结，用户从申请列表处理）。
  - **可再出现并可 Apply**：无有效补课占用，或最新补课单为 **Cancelled** / **Rejected（不通过）**。
- Status 列与筛选、勾选 Apply 拦截逻辑与上述规则对齐；演示种子同步。
- **数据范围**：仅已提交且已通过的停课单拆出的课堂；**Academic Session**（`#adjustment-teacher-makeup-cancel-term`）必选且硬过滤，无 term / 学期不符的行一律不进表。
- 不改排时间 / 排教室详情；不改补课原因合并规则。

## Capabilities

### New Capabilities

- `adjustment-pending-replacement-status`: Pending Replacement 补课 Status 映射、列表显隐与再次 Apply 规则。

### Modified Capabilities

- （无主库同名规格；与已归档/进行中的 pending 拆行、mixed-reason 正交，本变更只动 Status/显隐生命周期。）

## Impact

- `getAdjustmentCancelMakeupStatus` / `formatAdjustmentCancelMakeupStatus`
- `getAdjustmentTeacherMakeupCancelTableRows` 默认过滤与 Status 筛选项
- Pending 表渲染、Apply 勾选拦截（`blocked`）
- 补课撤销（`cancelAdjustment`）后列表刷新与种子数据
- 不影响排课表时间 / 教室独立产品面
