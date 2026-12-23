> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Special Page Experience Integrity（candidate.15）

正式页面先分类为 `STANDARD_PAGE / COMPOSITE_PAGE / SPECIAL_PAGE`。普通 CRUD/Form/Detail 可使用 `StandardRenderer`；Landing/Aggregate/Workbench 延续 candidate.14 的 Composition Contract 与 `AggregatePageRenderer`；认证入口、多模式表单、Wizard、状态化 onboarding 与其他 flow-oriented 页面必须使用 `AIPE_SPECIAL_PAGE_EXPERIENCE_CONTRACT_V1` 和 `SpecialPageRenderer`。未知分类 fail closed。

## Experience truth

Page Interaction Contract 继续提供 Field、Action、Permission、Data Scope 与 State authority。Special Page Experience 决定用户任务、模式、步骤、字段分组、Action Carrier、状态/视图/Route transition 和响应式行为。它们组合使用，互不替代。Archetype 是可复用模式，也不能替代当前页面的 executable Experience truth。

Human-confirmed intent 经过 `STRUCTURE → VALIDATE → PROMOTE` 形成 Canonical Special Page Experience，并绑定 source hash/version、Human decision、target page、promoted hash 和 reconciliation。唯一意图可自动派生；存在 materially different UX 选择时聚合为一次 `HUMAN_DECISION_REQUIRED`，不得猜测或创造业务步骤、账号机制、身份类型与审批规则。

## Isolation 与 renderer

Field Group 和 Action Carrier 必须绑定 Mode、Step、State；page-level field/action union 只可用于 coverage evidence，不能生成 UI。`SpecialPageRenderer` 只消费 Accepted Experience Contract。Special Page 缺 Experience 时返回 `SPECIAL_PAGE_EXPERIENCE_MISSING`，禁止进入 Generic Table/Form/Action/Tip 或 `ContractPage`。

## Gates 与 baseline

- `MG-HG-Q2-SPECIAL-PAGE-EXPERIENCE-COMPLETENESS` 在 HG-Q2 前检查 Experience、结构、任务、Field Group、Action Carrier、State、Transition 与 Human promotion。
- `MG-SPECIAL-PAGE-GENERIC-FALLBACK` 保证 Generic renderer、field union、action union 均为 0。
- `MG-FULL-PROTOTYPE-SPECIAL-PAGE-INTEGRITY` 在 HG-Q3 前检查 Registry、renderer、isolation、transition、visibility 和 unauthorized field。
- `MG-PAGE-RENDERER-SELECTION-INTEGRITY` 保证 Standard/Composite/Special 的 renderer 与 required contract 一致。

HG-Q2 Design Baseline V3 / Canonical Design Baseline V2 必须绑定 Special Experience refs/hash。Full Prototype Registry V3 显式携带 experience、modes、steps、field groups、action carriers、state model、transitions 与 renderer selection。Formal Human Gate 始终只有五个。
