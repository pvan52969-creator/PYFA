> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Full Prototype Canonical Design Input

Full Prototype 必须显式消费 `AIPE_CANONICAL_DESIGN_BASELINE_V1`，并按 Navigation → Route → Page Registry → Page Interaction 派生。缺少 Accepted Canonical Navigation、Route Model 或 Shell Contract 时 BLOCK；禁止回退到 FeatureList Markdown、demo routes、existing app menu 或 generator defaults。

Full Prototype 完成后必须运行 `MG-FULL-PROTOTYPE-NAVIGATION-INTEGRITY` 与 `MG-APPLICATION-SHELL-INTEGRITY`。HG-Q3 对账覆盖 Product ↔ Prototype、Navigation ↔ Route、Route ↔ Page、Shell ↔ Page、Journey ↔ Page 与 Cross-Surface。

若 HG-Q3 发现 Canonical Navigation、Shell authority 或 HG-Q2 accepted hash 不完整，分类为 `DESIGN_BASELINE_INCOMPLETE / HG_Q2_ACCEPTANCE_BASELINE_INCOMPLETE`，回到 HG-Q2 revision；不得在 HG-Q3 下游静默补齐。HG-Q2 revision 变化时，现有 Full Prototype candidate 标记 `INVALIDATED_BY_DESIGN_BASELINE_REVISION`。

candidate.13 的输入顺序扩展为 Navigation → Route → Shell → Presentation → Breadcrumb → Page Registry → Page Interaction。正式输出默认 `PRODUCT_PROTOTYPE_VIEW`。`MG-FULL-PROTOTYPE-PRESENTATION-INTEGRITY` 必须在 Product/Prototype reconciliation 与 HG-Q3 前 PASS；Presentation revision 将现有原型标记为 `INVALIDATED_BY_PRESENTATION_BASELINE_REVISION`。

candidate.14 的输入顺序末尾增加 Accepted Page Composition。Full Prototype Registry V2 为 Composite Page 输出 composition ref、sections、section sources/fields/actions/routes/states；composition ref 为空时 batch BLOCK。`AggregatePageRenderer` 消费 section-scoped contract，`MG-FULL-PROTOTYPE-COMPOSITION-INTEGRITY` 必须在 HG-Q3 前 PASS。既有 generic Landing prototype 标记为 `INVALIDATED_BY_PAGE_COMPOSITION_BASELINE_REVISION`。

candidate.15 使用 `AIPE_CANONICAL_DESIGN_BASELINE_V2`，继续保留 candidate.14 Composition，并在输入末尾增加 Accepted Special Page Experience 与 Renderer Selection。Full Prototype Registry V3 为 Special Page 输出 experience ref/type、modes、steps、field groups、action carriers、state model 与 transitions；experience ref 为空时 batch BLOCK。`SpecialPageRenderer` 禁止读取 flat field/action union；`MG-FULL-PROTOTYPE-SPECIAL-PAGE-INTEGRITY`、`MG-SPECIAL-PAGE-GENERIC-FALLBACK` 与 `MG-PAGE-RENDERER-SELECTION-INTEGRITY` 必须在 HG-Q3 前 PASS。

candidate.16 使用 `AIPE_CANONICAL_DESIGN_BASELINE_V3` 与 Full Prototype Registry V4。输入顺序增加 Section Experience 与 Action Carrier Experience；Registry 不再过滤 Overlay，并保留 trigger action、carrier type、variants、field groups、actions、state transition 与 result behavior。`AggregatePageRenderer` 读取每个 Section 的 accepted pattern；Carrier renderer 按 trigger action 与 variant condition 选择 Modal/Drawer/Confirm 等具体 renderer。`MG-FULL-PROTOTYPE-SECTION-EXPERIENCE-INTEGRITY`、`MG-FULL-PROTOTYPE-ACTION-CARRIER-INTEGRITY` 与总 Experience Projection Gate 必须在 Product/Prototype reconciliation 前 PASS。
