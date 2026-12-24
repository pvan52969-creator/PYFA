# 第 2/5 个关键确认 · 设计方向确认

本次 ACCEPT 将冻结：

- 全部适用 Application 的人类可读名称与产品结构
- 各 Application 的视觉与交互模式
- 各 Application 的导航结构
- 各 Application 的页面与路由
- 各 Application 的应用壳层
- 原型展示规则
- 面包屑规则
- 原型说明边界
- 聚合首页组成
- Special Page Experience（模式、步骤、状态、字段分组与操作位置）
- 页面区块体验（体验角色、信息主次、内容展示方式、动态内容与主要操作）
- 审核弹窗 / 抽屉体验（审核类型、显示信息、可编辑信息、审核操作与状态变化）
- 响应式策略

任一项未就绪时显示“未纳入本次 Baseline”并禁止 ACCEPT。Machine ID 与 schema 名称默认折叠到 Machine Evidence。

旧 HG-Q2 重新打开时说明：此前设计基线未完整绑定适用 Application 的导航、路由与应用壳层；产品功能没有变化；本次只重新确认导航、页面进入方式、Route 与 Shell。

原型展示规则、面包屑规则或原型说明边界任一未绑定当前 hash 时显示“未纳入本次 Baseline”并禁止 ACCEPT。Human View 不嵌入正式产品页面。

对于 Landing / Aggregate / Workbench，中文 Human View 必须展示：首页目标、核心区块、区块顺序、主要入口、动态内容、用户相关内容。任何聚合页缺 Composition 或 Human IA `home.content` 未 promotion 时显示“首页组成未纳入本次 Baseline”并禁止 ACCEPT。产品功能没有变化。

对于认证入口、多模式、Wizard 与状态化流程页，中文 Human View 展示“登录与注册 / 登录方式 / 注册流程 / 状态处理 / 用户可见入口”，不展示内部 Contract。任何 Special Page 缺 Experience、Field Group、Action Carrier、State 或 Transition 时显示“特殊页面体验未纳入本次 Baseline”并禁止 ACCEPT。产品功能没有变化。

对于 Aggregate Section，Human View 必须展示每个区块的体验角色、信息主次、内容展示方式、动态/摘要模式与主要操作；不得只显示机器 Contract 或统一“入口卡片”。对于 Action Carrier，必须展示不同审核类型的内容差异、只读证据、可编辑字段、可用操作和操作后的状态/刷新行为。任一 Section 或 Carrier Experience 缺失时显示“设计体验投影未纳入本次 Baseline”并禁止 ACCEPT。
