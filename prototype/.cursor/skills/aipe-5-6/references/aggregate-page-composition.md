> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Aggregate Page Composition（candidate.14）

`LANDING_PAGE / AGGREGATE_PAGE / WORKBENCH / DASHBOARD / PORTAL_HOME / PERSONAL_HOME / MODULE_HOME` 统一属于 `COMPOSITE_PAGE`，必须使用 `AIPE_AGGREGATE_PAGE_COMPOSITION_CONTRACT_V1`。Composition 只组合已有 Feature、Action、Business Object、Field 与 Journey，不创建首页 Feature，默认 Product / Navigation / Route / Field Semantic Delta 均为 0。

## Authority 与 promotion

Authority 顺序是 Accepted Human Page Composition Decision → Accepted Canonical Page Composition → Accepted Human IA home/content → Canonical Product/Journey/Object → Existing Engineering Baseline。工程基线可提供布局组件，不得决定区块语义和顺序。Human-confirmed `home.content` 必须经过 STRUCTURE → VALIDATE → PROMOTE 并形成 `AIPE_AGGREGATE_PAGE_COMPOSITION_PROMOTION_V1`；source hash/version、Human decision、目标页、promoted hash 与 reconciliation 必须绑定。歧义映射返回 `HUMAN_DECISION_REQUIRED` 并聚合批量确认。

## Section scope

每个 section 独立声明 source、Feature、Action、Business Object、Field、Journey、entry action、route、visibility、state、ordering、limit 以及 loading/empty/error。Field 与 Action 只能按 section 投影；page-level union 仅可作 machine coverage evidence，不能驱动 table/form/action panel。Portal 与 Admin 分别使用 `PORTAL_AGGREGATE_PAGE_POLICY` 和 `ADMIN_WORKBENCH_COMPOSITION_POLICY`。

## Renderer 与 fail-closed

`AggregatePageRenderer` 严格保持 contract section sequence、source、action route、role visibility、states 与 375/1440 responsive ordering。Composite Page 缺 Composition 时 `LANDING_PAGE_FALLBACK_POLICY = FAIL_CLOSED`，返回 `LANDING_PAGE_COMPOSITION_MISSING`；不得进入 Generic ContractPage，不得生成“常用服务、业务数据、业务表单、可执行操作、办理提示”。普通 CRUD/Form/Detail Page 仍可使用通用 renderer。

candidate.16 进一步要求每个 Composition Section 绑定独立 Section Experience。Composition 继续回答“有哪些区块及其语义来源”，Section Experience 回答“区块以何种任务角色、信息层级、内容密度、数据模式和展示 Pattern 成为用户体验”。缺 Experience 返回 `SECTION_EXPERIENCE_MISSING`，不得降级为统一 Entry Card。

## Gates

- `MG-HG-Q2-PAGE-COMPOSITION-COMPLETENESS` 在 HG-Q2 前检查所有 Aggregate/Landing/Workbench/Dashboard、Human IA promotion、authority、freshness 与 section scope。
- `MG-FULL-PROTOTYPE-COMPOSITION-INTEGRITY` 在 HG-Q3 前检查 Registry composition ref、section/source/field/action/route 与 unauthorized generic UI。
- `MG-CANONICAL-PRODUCT-CATALOG-CONSISTENCY` 检查 catalog/model count、stale Feature、normalized Feature reintroduction 与 stale preserve action。

HG-Q2 Accepted 或 HG-Q3 OPEN 的 legacy 项目缺 Composition 时分类 `HG_Q2_PAGE_COMPOSITION_BASELINE_INCOMPLETE`，invalidate Full Prototype 为 `INVALIDATED_BY_PAGE_COMPOSITION_BASELINE_REVISION`，只 reopen HG-Q2 revision，不 reopen HG-Q1。
