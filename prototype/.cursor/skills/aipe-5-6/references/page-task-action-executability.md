> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Page Task & Action Executability Integrity（candidate.21）

candidate.20 回答“谁有权改字段”；candidate.21 回答“页面声称能完成的任务，是否存在合法、可达、被 authority 支持的执行路径”。字段、状态和关系 authority 是上游输入，不能从 Task 文本、页面名称、Action label 或当前 React 按钮反向生成。

## Canonical chain

`Primary User Task → Executable Capability → Action Placement → Trigger → Execution Path → Effect → Effect Authority → Result` 是 HG-Q2 强制链。`AIPE_PAGE_TASK_EXECUTABILITY_CONTRACT_V1` 表达 Page 真正支持的能力；`AIPE_ACTION_EXECUTION_PATH_CONTRACT_V1` 表达 Form、Carrier、Route handoff、直接状态迁移或只读 handler；`AIPE_ACTION_EFFECT_AUTHORITY_CONTRACT_V1` 解释 Effect 的 Field、State、Relationship、Create/Delete authority。

Task 不等于 Action 列表。Primary Task 的核心能力必须至少由一个合法 path 支撑，但次要 Action 不必全部写入 Task。`MANAGE` 不自动包含 `EDIT`，名称含“管理”也不产生 mutation authority。Master Data Directory 可以完全只读；当全部字段为 upstream/read-only 且只有 Query/View 时，`MAINTAIN_MASTER_DATA` 必须 fail closed 为 Page Task Projection Defect。

## Effect and execution

Effect 分为 `READ_ONLY / FIELD_MUTATION / STATE_TRANSITION / RELATIONSHIP_MUTATION / CREATE_RECORD / DELETE_OR_ARCHIVE / REVIEW_DECISION / CONFIGURATION / ASSIGNMENT / NAVIGATION / IMPORT_DATA / EXPORT_DATA / SYSTEM_EFFECT`。FIELD_MUTATION 必须引用 candidate.20 Write Authority。State transition、Review decision、Relationship mutation、Delete/Archive 不因缺 editable field 而失败，但必须引用各自 authority。Query input 不是 Business Field mutation。

Execution mode 分为 `PAGE_FORM / CARRIER / INLINE / ROUTE_HANDOFF / DIRECT_STATE_TRANSITION / CONFIRMATION / BATCH_HANDLER / READ_ONLY_HANDLER / NAVIGATION / SYSTEM_TRIGGER`。Human-facing mutation 必须具备 Action Placement、Trigger、Path、Effect、Authority 与 Result。Portal Action 绑定 Admin Carrier 默认失败；candidate.21 不引入跨应用 UI handoff architecture。

Review comment 只有 Product Requirement 明确要求时才需要 Write Authority。Approve/Reject/Return 可以仅由 Canonical Action + State Transition Authority 完成。模糊的 PROCESS/CONFIGURE 且 authority 不能唯一确定时进入 `HUMAN_DECISION_REQUIRED`，不得靠 label 猜测。

## Machine gates and ordering

- `MG-PAGE-TASK-EXECUTABILITY-INTEGRITY`
- `MG-ACTION-EXECUTION-PATH-INTEGRITY`
- `MG-ACTION-EFFECT-AUTHORITY-INTEGRITY`
- `MG-FIELD-WRITE-AUTHORITY-REACHABILITY`
- `MG-REVIEW-TASK-EXECUTABILITY-INTEGRITY`
- `MG-PAGE-MUTABILITY-EXECUTABILITY-INTEGRITY`
- `MG-CROSS-APPLICATION-ACTION-CARRIER-INTEGRITY`
- `MG-HG-Q2-TASK-ACTION-EXECUTABILITY-INTEGRITY`

Quick Graph 强制顺序为 candidate.20 Field Authority PASS → capability/effect/path derivation → 七个 Gate → aggregate Gate → HG-Q2。只有 `AIPE_APPLICATION_TOPOLOGY_V1` 判定为适用的 UI Application 执行这些节点；非 UI Application 为有证据的 N/A。Full Prototype generation 依赖 aggregate Gate PASS，HG-Q3 不得发明业务 Effect、Carrier、Field authority 或 State transition。

## Remediation boundary

Stage B 可在 authority 唯一时修正 Primary Task、Task Type、Mutability、Action Placement、Carrier/Route binding 与 Effect binding。缺 Product Action、State transition 或 Relationship authority分别分类为 Product Semantic Gap，不能由 Design Projection 自动补造。所有修订保持 Product/Navigation/Route/Field Semantic Delta 为 0。
