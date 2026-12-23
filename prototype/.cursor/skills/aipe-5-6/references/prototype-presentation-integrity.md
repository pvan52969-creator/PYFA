> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Full Prototype Presentation Integrity

## 三层投影

Canonical Page Contract 是行为 authority，但不是可见 UI 清单。Full Prototype 必须分别执行 `Page Contract → Product Projection → Product Renderer` 与 `Review Metadata → Annotation Projection → Review Renderer`。

正式入口默认使用 `PRODUCT_PROTOTYPE_VIEW`，只允许 `PRODUCT_CONTENT` 与 `PRODUCT_HELP_TEXT`。Review/Inspector 默认关闭；Annotation 必须位于独立 inspector、review panel、review route 或 dev overlay，且 `review_only=true`、`product_dom_separated=true`、`exclude_from_product_build=true`。

无法判定分类的 section fail closed，不进入 Product View。关键词只在 component type、presentation class、metadata source 或 machine value kind 同时提供结构化证据时参与判断，合法产品帮助文字不能被简单 grep 误杀。

## 面包屑规则

Breadcrumb 由 Route Type、Navigation Placement、Shell Type、Surface Policy 与 Page Role 联合决定，来源只允许 Canonical Navigation 和 Canonical Route Model，禁止 pathname 拆分与 demo route 推导。

- `PRIMARY_HOME`、`LANDING_PAGE`、`INTERNAL_VIEW`：隐藏。
- Portal 当前一级导航入口：隐藏；Detail Page：可见。
- Admin Workbench/Primary Landing：隐藏；Secondary Navigation Page/Detail Page：可见。
- 相邻同名 segment 拒绝，二级菜单与页面同名时不生成重复第三层。

Admin placement 仍为 Header → Breadcrumb → Content；visibility policy 不允许把 Breadcrumb 移入 Header。

## Machine Gates 与交接边界

- `MG-PROTOTYPE-ANNOTATION-LEAKAGE`：结构化检测 Product View 泄漏。
- `MG-PROTOTYPE-ANNOTATION-BOUNDARY`：检测视觉、语义和实现边界。
- `MG-PROTOTYPE-DEVELOPMENT-HANDOFF-SAFETY`：防止 Annotation/Machine Evidence 进入组件清单、PRD 和 Engineering Handoff。
- `MG-FULL-PROTOTYPE-PRESENTATION-INTEGRITY`：在 HG-Q3 前汇总 Breadcrumb、泄漏、边界与 handoff 指标，任一非零即阻断。

HG-Q2 必须绑定 `presentation_contract_hash` 与 `breadcrumb_policy_hash`。Presentation revision 只使 Full Prototype candidate 进入 `INVALIDATED_BY_PRESENTATION_BASELINE_REVISION`，不使 Product Model、Navigation、Route 或 Field semantics 失效。

## Compatibility

candidate.9–12 与无 Presentation Contract、Breadcrumb always-on 或 annotations inline 的旧项目均可读。检测到可见 metadata 时分类 `PROTOTYPE_PRESENTATION_BASELINE_INCOMPLETE`。HG-Q2 未接受时补入当前 candidate；已接受或 HG-Q3 已打开时 invalidate Full Prototype 并 reopen HG-Q2 revision。authority 不唯一时 fail closed，禁止静默产品变更。
