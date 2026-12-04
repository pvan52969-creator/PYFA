# HG-Q2 Canonical Design Baseline Integrity

HG-Q2 的正式设计基线由代表性设计、页面交互契约、Portal/Admin Canonical Navigation、Route Model、Application Shell Contract 与响应式策略共同组成。Product Capability Taxonomy 与 User-facing Navigation IA 是不同资产；FeatureList 只能用于产品能力分类、页面投影和 cross-check，禁止直接成为 Navigation Authority。

Authority precedence：Accepted Human Decision / Accepted Canonical Navigation → Accepted Design Baseline → Canonical Page / Route Model → Product Functional Model → Existing Engineering Baseline → Demo / Reference。允许的 Navigation Authority 为 `HUMAN_CONFIRMED_IA`、`PRODUCT_DERIVED_IA`、`MIGRATED_LEGACY_IA`；`FEATURELIST_ONLY`、`DEMO_ROUTE_ONLY`、`GENERATOR_DEFAULT` 和 `CANONICAL_FEATURELIST_ONLY` 均禁止。

Human-confirmed IA 必须经过 VALIDATE → PROMOTE 并生成 `AIPE_HUMAN_CONFIRMED_IA_PROMOTION_V1`。未 promotion、stale、superseded 或 authority 冲突时，`MG-HG-Q2-CANONICAL-DESIGN-BASELINE-INTEGRITY` fail closed，HG-Q2 不得 ACCEPT。

Portal 使用 `PORTAL_NAVIGATION_POLICY / TOP_PRIMARY_ONLY / HOME_DRIVEN_SECONDARY_ENTRY`，默认壳层为 Top Header → Primary Navigation → Page Content。Admin 使用 `ADMIN_NAVIGATION_POLICY / SIDER_TWO_LEVEL / SECONDARY_MENU_OPENS_PAGE`，最大深度 2；壳层顺序为 Header → Breadcrumb → Page Content。Tab、Internal View、Modal、Drawer 不进入第三级菜单。

Existing Engineering Baseline 只允许 `REUSE / ADAPT / REPLACE`：组件结构可 REUSE，面包屑位置或菜单深度策略可 ADAPT；实现证据不得覆盖 Human-confirmed IA 或 Canonical Shell Contract。

candidate.13 起，HG-Q2 还必须包含 `AIPE_PROTOTYPE_PRESENTATION_CONTRACT_V1` 与 `AIPE_BREADCRUMB_PRESENTATION_CONTRACT_V1`，并冻结“原型展示规则、面包屑规则、原型说明边界”。缺少 contract/hash 或 annotation boundary 不清时禁止 ACCEPT。Presentation revision 不改变 Product、Navigation、Route 或 Field semantics。

candidate.14 起，HG-Q2 还必须绑定所有 Composite Page 的 `AIPE_AGGREGATE_PAGE_COMPOSITION_CONTRACT_V1` 与 `aggregate_page_composition_hash`。Human View 中文优先展示“首页由什么组成、核心区块、主要入口、动态内容、用户相关内容”，Machine IDs 下沉。任一 Landing/Workbench 缺 Composition 时 `MG-HG-Q2-PAGE-COMPOSITION-COMPLETENESS` FAIL，HG-Q2 不得 ACCEPT。
