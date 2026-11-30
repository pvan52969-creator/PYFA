# Design

## Context

见 `proposal.md` Why。当前实现要点：

- `getAdjustmentCancelMakeupStatus(val)`：按关联 `makeup` 单推导 Status；无单时 `key:'open', label:'Pending'`；`pending|reviewing` → In Progress（`blocked:true`）；`approved` → Approved（`blocked:true`）；`rejected` / `returned` → 可再申请（`blocked:false`）。
- **未处理** `cancelled`：撤销后常落回 `open`/`Pending`。
- `getAdjustmentTeacherMakeupCancelTableRows`：默认隐藏 `blocked`（In Progress / Approved）；Rejected / Update Required / Pending 仍显示。

与产品目标冲突：Update Required 应短暂消失；Cancelled/Rejected 应可再 Apply；禁止 Pending 文案。

## Goals / Non-Goals

**Goals:**

- 单一 Status 映射表，与教师端申请单徽章文案对齐（In Progress / Update Required / Approved / Cancelled / Rejected）。
- 列表默认显隐与 Apply 拦截共用同一套 `visibility` / `blocked` 语义。
- 撤销补课单后课堂重新进入待申请池。

**Non-Goals:**

- 不改 New Application / History 列表自身 Status 渲染。
- 不改停课单审批流；不改补课抽屉选节逻辑（仅消费显隐结果）。
- 不引入新后端；原型仍读 `ADJUSTMENT_STORE`。

## Decisions

### 1. Status 映射（按课堂最新有效补课单）

优先级（与现实现类似，补上 cancelled）：

| 条件 | key | 展示文案 | 列表默认 | Apply |
|------|-----|----------|----------|-------|
| 存在 pending/reviewing | `applying` | In Progress | 隐藏（短暂） | 不可 |
| 存在 approved | `applied` | Approved | 隐藏（永久） | 不可 |
| 最新为 returned | `returned` | Update Required | 隐藏（短暂） | 不可（从申请列表改/再提） |
| 最新为 rejected | `rejected` | Rejected | 显示 | 可 |
| 最新为 cancelled，或无补课单 | `open` | **—**（禁止 Pending） | 显示 | 可 |

说明：

- 「最新」仍按 `submittedAt` 降序的第一条非 superseded 逻辑；若同时存在 In Progress 与历史 Cancelled，In Progress 优先。
- **Approved 永久消除**：只要存在任意 approved 关联补课，即 `applied`（与现逻辑一致）。
- **Update Required 短暂消失**：`blocked:true`（相对现状改为不可见、不可勾选 Apply）；用户在 New Application 处理退回。

**备选**：Update Required 仍显示并允许直接 Apply 新单 → 否决，产品要求短暂消失、走申请列表。

### 2. 去掉 Pending 文案

- `open` 的 `label` 改为 `—`；CSS 可用中性/`text-muted`，不再用 `status pending`。
- Status 筛选项：去掉或改名「Pending」；保留 `open` 值表示「可申请（含撤销/驳回后）」。

### 3. 显隐与 `blocked`

- `blocked === true`：默认不进待申请列表，且勾选 Apply 拦截。
- `blocked === false`：显示并可 Apply。
- 指定 Status 筛选时仍可查出隐藏态（保留现有「筛 In Progress/Approved 能查到」能力），除非产品后续要求连筛选也禁——本变更保持可筛。

### 4. 撤销路径

- 既有 `cancelAdjustment` 将补课单置 `cancelled` 后，触发 Pending 表刷新；Status 映射到 `open`/`—`，行重新出现。

### 5. 数据范围与学期硬过滤

- 数据源保持：`type === 'cancel' && status === 'approved'` 的已提交通过停课课堂（`getAdjustmentCancelledSlots`）。
- Academic Session 下拉 `includeAll: false`（始终有选中学期）。
- `getAdjustmentTeacherMakeupCancelTableRows` 在已选 `term` 时：
  - 弃用 `if (t && t !== term) return false`（`cancel.term` 为空会漏网）。
  - 改为：`if (!cancel?.term || cancel.term !== term) return false`。
- 学期下拉绑定 `onchange` → `onAdjustmentTeacherMakeupTermChange`（或等价重绘），切换即重查，不必先点查询。

## Risks / Trade-offs

- [Update Required 隐藏后教师不知从哪改] → Mitigation：New Application 列表仍可见 Update Required + 操作；Pending 角标计数不含短暂隐藏行。
- [多张补课历史：Cancelled 后再提] → Mitigation：In Progress/Approved 优先于最新 Cancelled；仅当无占用态时回 `open`。
- [筛选文案与列文案「—」] → Mitigation：筛选项用「可申请」等可读标签，列内保持 `—`。
- [种子缺 `term` 导致整表变空] → Mitigation：补齐演示停课单 `term`；缺 term 视为不合格数据不进表。

## Migration Plan

- 纯前端原型：改映射与过滤即可；更新演示种子中带 Pending 文案/期望的用例。
- 无需数据迁移；旧请求 `cancelled` 自然落入可申请。

## Open Questions

- Rejected 英文文案是否与教师列表统一为现有 `Rejected`，或产品另有「不通过」英译——实现时对齐 `adjustmentTeacherStatusBadge` 即可。
