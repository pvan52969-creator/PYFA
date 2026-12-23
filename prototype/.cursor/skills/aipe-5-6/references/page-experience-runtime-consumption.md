> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Page Experience & Runtime Consumption Integrity（candidate.17）

每个 Canonical PAGE 必须先形成 `PRIMARY_USER_TASK`，再形成 `AIPE_PAGE_EXPERIENCE_CONTRACT_V1`。Page Experience 以 Role、User Task、State、Action Scope 与 Data Scope 为 authority，Business Object 只能作为输入之一。同一 BO 可分别投影为学生发现、企业管理与管理员审核体验。

Standard Page 不再等于 Generic ContractPage。缺 `page_experience_ref` 返回 `PAGE_EXPERIENCE_MISSING`；只有 Contract 明确声明 `GENERIC_MANAGEMENT_CRUD` 时才允许 Generic CRUD renderer。Query、Result、List、Action Placement、Human UI Label 与 Role Variant 都属于 HG-Q2 Design Baseline，HG-Q3 不得重新决定这些业务体验。

List Columns 必须服务 Primary User Task，禁止 Business Object field union 和 first-N。Query/Filter/Reset 进入 Query Area；toolbar 只消费 Page Toolbar/Create/Import/Export；Row Action 必须携带 record/action/role/state/data-scope/page context 并绑定 Carrier 或 Detail Route。有 Row Action、Row State Action 或 Detail Entry 时 Operation Column 为 REQUIRED。

`AIPE_RUNTIME_CONTRACT_CONSUMPTION_V1` 记录 Contract → Registry V5 → Renderer Selection → actual component → DOM/tree/event wiring 的证据。验证源只接受实际 component import、route binding、React component tree、browser DOM 或 event wiring；根据 expected contract 自构造 actual 值禁止 PASS。Page、Section、Special Page 与 Carrier 的 runtime mismatch 在 HG-Q3 前 fail closed。

candidate.9–16 缺 Page Experience 时分类 `HG_Q2_PAGE_EXPERIENCE_BASELINE_INCOMPLETE`，仅 reopen HG-Q2 revision，invalidate Full Prototype；Product、Navigation、Route、Field semantic delta 均为 0。

candidate.21 在 Completeness 与 Semantic Coherence 之后增加 Executability：Primary User Task 必须由 `AIPE_PAGE_TASK_EXECUTABILITY_CONTRACT_V1` 的实际 capability/path 支撑。Action Placement 只表示 UI 放置位置，不证明 Action 有 Effect 或 Authority；完整规则见 [page-task-action-executability.md](page-task-action-executability.md)。
