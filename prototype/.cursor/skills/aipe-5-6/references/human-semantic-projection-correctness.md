# Human Semantic Projection Correctness & Validation（candidate.31）

Retry 不恢复上一轮失败输出。每次执行先验证 active Corrective.6、current Semantic Support 与专家分配/评分闭环，再冻结 Real Canary，完整执行 Authority Freeze、Inventory、Application、Navigation/Page、Purpose/Task、Role、Field、Query、Action、Transaction、Result、Permission/Data Scope、Lifecycle、System Process、Human Decision、Cross-context、Language、Historical Canary、Independent Reconstruction、Projection、Precision、Recall、Unsupported、Omission、Deep Review、HG-Q2 Readiness、Regression/Determinism/Packaging 共 29 个 Pass。

candidate.31 将 Human View 固定为 Product Canonical、Human Decision、authority-safe L0/L1、candidate.30 Page Action Binding / Navigation、candidate.22 Placement、candidate.23 Record Applicability、Field Authority、Page Field Usage 与 Lifecycle Authority 的中文业务投影。Human View 不是 Product authority，旧 Human View 只能作为缺陷证据。

生产路径为 `Authority → Human Projection Source Registry → Proposed Human Projection → 中文 Human View`。独立验证路径不读取 proposed prose，而是从同一冻结权威通过独立 population reconstruction 形成 `AIPE_HUMAN_SEMANTIC_FACT_SET_V1`，再按 canonical fact identity 计算 Precision / Recall。两者必须均为 100%，unsupported fact 与 critical omission 必须为零。

页面名称优先使用 canonical Navigation 业务名称，Route 只允许进入 machine companion。角色中文名称消费 application binding 的 canonical alias，`SYSTEM` 只可进入“系统自动处理”，不得进入人工角色。关键操作只消费 candidate.30 当前有效绑定；superseded requirement、display requirement、process result、system-only process 与 unbound action 不得进入操作列表。Human-confirmed Expert Assignment 与 Expert Scoring 按交易边界各投影为一个完整操作。

字段投影消费 Page Field Usage、Business Field Model、Source 与 Maintenance Authority。通用“业务对象标识/业务状态”必须带上具体业务对象；字段分组必须列出代表性实际字段。生命周期必须说明具体业务对象、动作和中文状态；只读 Action 不产生业务状态迁移。权限描述分别说明角色、数据范围与状态/前置条件，不暴露 raw predicate。

Stage A 只允许真实 Canary read-only replay、证据目录内 Proposed Human View 与 Dark Candidate。不得覆盖 current Human View、创建 HG-Q2 revision24、恢复 Runtime、重放 Prototype，或修改任何 Product/Design/Field/Lifecycle authority 和应用源码。

Retry 的当前专家配置事务由学院管理员与校级业务管理员在申报批次中配置专家资源并选定具体评审人员，统一保存。专家评分事务由评审专家在正式提交前填写或调整评分和评语，二者共同构成一次完整评审并统一提交；不得投影独立草稿、局部提交或提交后编辑能力。
