> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Design Experience Projection Integrity（candidate.16）

`DESIGN_EXPERIENCE_PROJECTION` 位于 canonical business/design semantics 与 renderer input 之间，负责把已存在的业务语义投影为可执行、可验收的体验结构，不定义像素、间距、图标或动画。

## Aggregate Section

每个 Composite Page Section 必须拥有 `AIPE_AGGREGATE_SECTION_EXPERIENCE_CONTRACT_V1`，分别表达 Experience Role、Presentation Pattern、Content Density、Priority、Data Mode、Field/Action/State projection 与 375/1440 responsive behavior。Role 与 Pattern 分离；Pattern 只能来自 accepted Human intent、canonical design pattern 或无歧义 safe derivation。

`AggregatePageRenderer` 必须先解析 Section Experience 与 `AIPE_SECTION_RENDERER_SELECTION_CONTRACT_V1`。缺失返回 `SECTION_EXPERIENCE_MISSING`；`SectionCard / ENTRY_CARD` 不构成 Composite Section fallback。

## Action Carrier

每个 Modal、Drawer、Confirmation、Inline Panel、Popover 或 Full Page Handoff 必须拥有 `AIPE_ACTION_CARRIER_EXPERIENCE_CONTRACT_V1`，并一等绑定 `trigger_action_ref`。Carrier Variant 以 Action、Object、Role、State、Identity/Registration Type 与 Data Scope 条件隔离 context/evidence/editable/readonly fields、available actions、pre/post state 与 result behavior。

多个业务对象或 materially different UX 不可合并成 parent page field/action union；无法唯一判断时聚合为一次 `HUMAN_DECISION_REQUIRED`。Renderer 按 trigger action → variant condition → carrier type 执行；Modal 与 Drawer 不得互换。

## Baseline 与 Gate

Section Experience、Special Page Experience、Carrier Experience 与 Renderer Selection 均属于 HG-Q2 Canonical Design Baseline V3。accepted hashes 缺任一项时 HG-Q2 不得 ACCEPT。Full Prototype Registry V4 保留 Section/Carrier experience ref、variant、field groups、actions、transition 与 result behavior。

HG-Q3 仅验证实现是否符合 accepted Experience Projection。错误 Pattern、错误 Carrier Type、parent union fallback 或未消费 Contract 均 fail closed。Experience revision 只 invalidates Full Prototype，不改变 Product、Navigation、Route 或 Field semantics。

## Legacy

candidate.9–15 可读。Composition 存在但 Section Experience 缺失时分类 `HG_Q2_SECTION_EXPERIENCE_BASELINE_INCOMPLETE`；Carrier 有类型但缺 action-specific Experience 时分类 `HG_Q2_ACTION_CARRIER_BASELINE_INCOMPLETE`。已过 HG-Q2 的项目 reopen HG-Q2 revision，不 reopen HG-Q1。

candidate.21 将 Carrier 作为 Execution Path 的一种模式消费。Carrier 存在或可达并不自动证明可执行：其 variant 必须产生合法 Field/State/Relationship/Review Effect 与 Result；只读 Drawer 不能支撑 `CARRIER_ONLY` mutation。跨 Application Carrier 在没有正式 handoff authority 时 fail closed。
