> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Human View 与中文投影

## 权威边界

Current YAML/JSON 是运行、恢复、路由、验收和审计的唯一机器权威源。中文 Markdown 只用于人类理解与决策，不可编辑后反向覆盖机器状态。Product/PRD/Engineering 等可发布投影继续携带 `AIPE_HUMAN_READABLE_PROJECTION` provenance；Human Gate Decision Document 不在 Markdown 首屏或头部嵌入机器 metadata，完整来源、SHA-256、关键事实与绑定统一保存在 `human-view.yaml`。

## 四类投影

- 产品基线：目标、角色、功能、权限、流程、规则、页面、状态流转、原型验收和冻结边界。
- 产品阶段交接：已确认内容、工程阶段约束和后续阶段。
- PRD：从已接受 Product authority 生成中文开发就绪正文，除来源、Feature ID 与对账状态外，还必须覆盖 Action 行为、权限/数据范围、State × Action、规则、页面、Journey、负向场景与场景级验收。
- 工程方案与构建授权：实现范围、技术选择、模块与数据、安全边界、授权/禁止项、质量门和风险。

投影必须由机器源确定性生成。Gate 展示前由一致性验证器检查来源哈希与版本、语言、关键计数、必需章节/字段以及不受支持的 Feature ID。任一检查失败都视为陈旧或语义漂移，必须重新生成，不得将旧投影呈现为当前事实。

## Decision View

默认 Human View 面向“此刻需要人决定什么”：显示中文阶段、五 Gate 进度、当前确认、决定影响、已完成与后续 Gate、阻塞和详细资料入口。Gate ID 保留为内部证据锚点；下一 Gate 只由图推导；Machine Evidence 默认隐藏。

candidate.25 起，Human Gate Review Surface 采用 Gate-specific 投影：HG-Q1 聚焦目标与范围，HG-Q2 聚焦应用、角色权限、菜单页面、页面任务、关键字段、操作、流程与数据范围，HG-Q3 聚焦真实完整原型，HG-D1 聚焦工程方案和授权，HG-D2 聚焦构建交付。HG-Q2 Human View 是当前完整 Design Baseline 的人类可读文档，不是 candidate delta report；Reference 与 Machine Snapshot 必须位于决定入口之后。完整规则见 [human-gate-review-surface-integrity.md](human-gate-review-surface-integrity.md)。

## HG-D1 准备度

在打开“工程方案与构建授权”前，PRD 必须达到 `LEVEL_3_DEVELOPMENT_READY` 以上且关键语义可推导测试；工程基线还必须具有可决策的架构级选择：应用架构，适用的前端、后端与持久化方案，认证、授权、模块边界、测试策略和本地构建运行；同时包含实现范围、质量门、授权边界与风险摘要。笼统的 `TBD`、`DEFERRED`、`UNKNOWN` 不允许过 Gate。具体依赖小版本、内部命名等低风险实现细节可在授权范围内显式延后。

PRD 投影 hash 改变但 Product semantic delta 为 0、Product Baseline 与 Engineering scope 均不变时，既有 HG-D1 进入 `NEEDS_REVALIDATION`，不自动进入 `NEEDS_REAUTHORIZATION`；原授权 hash 历史必须保留。

## 原型说明与 PRD / Engineering Handoff

HG-Q2 Human View 可以展示 machine-ready 摘要，但它不是 Product Prototype。PRD 和 Engineering Handoff 的 UI extraction 只接受 `PRODUCT_CONTENT` 与 `PRODUCT_HELP_TEXT`；Review Annotation、Developer Metadata、Machine Evidence、Debug Metadata 必须排除，且 `annotation_promoted_to_product_requirement=0`。

# Release-candidate Human View

Human Functional Review and the Enhanced Security option are shown as intermediate activities after formal step 4/5 and before HG-D2; neither is labeled step 5/5. The security option view is Chinese-first, summarizes mandatory baseline security, explains potential time/model cost, and shows RUN/SKIP without internal graph IDs. HG-D2 discloses Functional Review PASS, baseline security PASS, and either EXECUTED provider/finding/remediation details or `SKIPPED_BY_HUMAN`.
