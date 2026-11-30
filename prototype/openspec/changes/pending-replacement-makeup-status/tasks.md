# Tasks

## 1. Status 映射核心

- [x] 1.1 调整 `getAdjustmentCancelMakeupStatus`：补上 `cancelled`→可申请；`returned` 设 `blocked:true`；`open` 文案改为 `—` 且不再使用 `pending` class；验证无补课/撤销后返回 `{ key:'open', label:'—', blocked:false }`
- [x] 1.2 调整 `formatAdjustmentCancelMakeupStatus`（或样式）：`—` 中性展示，验证 Pending Replacement Status 列不再出现文案 `Pending`

## 2. 列表过滤与筛选 UI

- [x] 2.1 确认 `getAdjustmentTeacherMakeupCancelTableRows` 默认仍按 `blocked` 隐藏；验证 In Progress / Update Required / Approved 默认不可见，Rejected / open 可见
- [x] 2.2 更新 Pending Replacement Status 下拉：去掉 Pending；`open` 选项文案改为「可申请」或等价；选项与 In Progress / Update Required / Approved / Rejected / Cancelled（若需）对齐；验证筛选 In Progress 能查出短暂隐藏行
- [x] 2.3 同步导出 CSV / 角标计数：默认待补数量不含 `blocked` 行；验证 Approved 不计入角标
- [x] 2.4 收紧学期硬过滤：`term` 有值时 `!cancel?.term || cancel.term !== term` 排除；为 `#adjustment-teacher-makeup-cancel-term` 绑定 `onchange` 重查；补齐缺 `term` 的演示停课种子；验证切换学期后列表仅含该学期行

## 3. Apply 与撤销闭环

- [x] 3.1 确认 `applyAdjustmentTeacherMakeupFromCancels` 对 `data-makeup-blocked` / `blocked` 拦截覆盖 Update Required；验证勾选 Update Required 行无法 Apply
- [x] 3.2 确认 `cancelAdjustment` 后刷新 Pending 表；验证撤销补课单后对应课堂重新出现且 Status 为 `—`，可再次 Apply
- [x] 3.3 必要时补/改演示种子（含 In Progress、Update Required、Cancelled、Rejected、Approved）；验证各态显隐与文案符合 design 表

## 4. 验收

- [x] 4.1 手测路径：Apply 提交 → 列表短暂消失且 New Application 为 In Progress → 撤销 → 回到 Pending 可再 Apply → 再提交并 Approved → 永久消失；Update Required 行默认不可见；切换 Academic Session 仅见该学期已通过停课课堂
