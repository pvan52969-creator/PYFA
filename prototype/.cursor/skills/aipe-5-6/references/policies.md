> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Quick Policies

## Human Gate

正常路径固定 `HG-Q1/HG-Q2/HG-Q3/HG-D1/HG-D2`。HG-Q3 的 canonical 语义是 `FULL_PRODUCT_BASELINE_ACCEPTANCE`；旧 `FULL_PROTOTYPE_ACCEPTANCE` 仅为兼容别名。Human Response 只表达信息、决定、验收或授权；禁止承担路由。

默认中文导航标签依次为：产品目标确认、设计方向确认、完整产品验收、工程方案与构建授权、最终构建与交付验收。Gate ID 仍是机器恢复与证据锚点；标签不参与路由。已完成项只能由已提交的 Gate 证据得出，下一 Gate 必须由 Execution Graph 推导。

## Human-readable Projection

- YAML/JSON 保持权威；Markdown 是中文派生视图。
- Product Baseline、Product Convergence、PRD、Engineering Baseline 投影必须记录来源引用、版本、SHA-256、`zh-CN` 和关键事实。
- 展示前校验陈旧性、计数、必需章节、决策字段和 Feature ID；不一致时 fail closed，禁止展示为当前基线。
- Human View 默认采用 Decision View，机器证据仅在异常或人工展开时出现。

## HG-D1 Engineering Decision Readiness

HG-D1 打开前必须解析应用架构、适用的前端/后端框架、适用的持久化方案、认证、授权、模块边界、测试策略、本地构建运行、实现范围、质量门、授权边界和风险摘要。通用 `TBD`、`DEFERRED`、`UNKNOWN` 或无实质选择的 `RESOLVED` 均阻断。明确记录且位于授权边界内的低风险实现细节可以延后。

## Compatibility

- `LEGACY_MANUAL`：默认保持现有项目行为。
- `VNEXT_QUICK`：新项目显式选择后使用自动执行策略。
- Existing Project 迁移：必须通过 Admin opt-in、候选 Hash、兼容性预检与可回滚记录。
- 未知状态 fail closed；不得静默猜测 alias。

## Responsive Acceptance

- Required：375 Mobile、1440 Desktop。
- Additional widths：Machine Smoke only。
- Required checks = Current Page Count × 2；页面数动态读取。
- 历史项目已有 viewport evidence 不回写。

## Gap Classification

支持 `AUTO_FIXABLE_GAP`、`NON_BLOCKING_EXTERNAL_GAP`、`ENGINEERING_IMPLEMENTATION_DELTA`、`HUMAN_INFORMATION_REQUIRED`、`HUMAN_DECISION_GAP`、`SECURITY_COMPLIANCE_BLOCKER`、`PRODUCT_CHANGE_REQUIRED`。

## Product Functional Model

- 必需资产：Feature Catalog、Feature Action Model、Role/Feature/Permission Matrix、Page/Feature Mapping、Journey/Feature Mapping。
- Feature 必须落到可验证的 Action；Page 与 Journey Action 必须存在于 Feature Action Model。
- 权限缺失时 fail closed；Data Scope 未声明时不得使用 `ALL` 兜底。
- Business Rule 与 State Transition 必须结构化并可追溯。
- Representative Page Selection 必须覆盖角色、动作、状态/条件和 Journey 参与模式，而不只按页面视觉类型抽样。
- Product/Prototype Reconciliation 必须双向执行；纯展示差异可排除，业务语义差异必须阻断或进入 Product Change。
# Functional review and optional security

- Formal Gate IDs remain exactly Q1/Q2/Q3/D1/D2.
- Functional Review is mandatory after baseline PASS and before release-candidate completion.
- Enhanced Security requires an explicit RUN/SKIP Human option decision after Functional Review PASS.
- Mandatory baseline security is never optional and never invokes Codex Security automatically.
- Security Finding validation is required before remediation; unresolved VALID High/Critical findings block HG-D2.
- General auto repair and security remediation each have an independent maximum of 3 rounds.

## Presentation compatibility（candidate.13）

- Read candidate.9–12、无 Presentation Contract、已生成 Full Prototype、inline annotation 与 Breadcrumb always-on 状态。
- 发现 metadata 可见时分类 `PROTOTYPE_PRESENTATION_BASELINE_INCOMPLETE`；authority 模糊时 fail closed。
- HG-Q2 未接受时补入当前 candidate；已接受或 HG-Q3 进行中时 reopen HG-Q2 revision，并只 invalidate Full Prototype。
- 禁止静默 Product/Navigation/Route/Field change，不新增 Presentation/Breadcrumb/Annotation Human Gate。
