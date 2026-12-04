# Host Task and External Tool Boundary

Codex 是 Host Task 的实际执行者。Shared Delivery Core 仅产生带授权范围、输入 Hash、预期制品和证据引用的 HostTaskRequest。

- 已绑定 Host Executor：返回 `HostTaskResult`，不得包含 routing 字段。
- 必需的内部 Codex Host Executor 未绑定：返回 `BLOCKED / HOST_EXECUTOR_UNBOUND`，并保留 `SHARED_DELIVERY_HOST_TASK_ADAPTER_GAP` 作为历史兼容诊断；不能伪装为 PASS。
- 可选手工外部 Provider 不可用：允许返回 `EXTERNAL_WAIT` 与可追溯 Gap。
- Quick 与 Shared Delivery 的全部声明式 Host 节点通过同一 materializer 进入 `NodeAdapterRegistry`；Consumer Profile 在 fresh load、resume 与 upgrade resume 时重新注入进程内 Executor。
- OpenDesign Manual Bridge：产生 External Action Card，等待制品回流并校验；不是 Human 决策 Gate。
- Future Connector：替换 Provider Adapter，不改变 Graph 与 Human Gate 集合。

Human Gate 下游 Host Task 只有在对应 `HUMAN_RESPONSE_COMMITTED` 及 commit journal `COMMITTED` 均已落盘后才可调度。Gate 暂停期间允许只读检查，但 Product/Prototype 生成、浏览器验收和正式 Q2 资产生成均属于禁止的 precommit execution。
# Patch 007 boundary

The canonical Host execution binding inventory remains 19/19 (13 Quick + 6 Shared Delivery). `HUMAN_REVIEW_TASK` and `HUMAN_OPTION_DECISION` are Runtime interactions, not Host Tasks. Enhanced Security Review is selected through a provider-neutral security registry and is not a hard-coded Codex Security Host binding.

# candidate.13 Presentation bindings

Quick Graph 新增 `PROTOTYPE_PRESENTATION_CONTRACT` Host Task，以及 `BREADCRUMB_POLICY_VALIDATION`、`ANNOTATION_BOUNDARY_VALIDATION`、`MG_FULL_PROTOTYPE_PRESENTATION_INTEGRITY` deterministic bindings。Quick Graph 73/73 nodes/bindings；所有节点继续通过统一 Registry materialize，未绑定时 fail closed。
