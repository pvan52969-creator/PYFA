# Human Gate Review Surface Integrity（candidate.25）

Human Gate Review Surface 把复杂 Machine Truth 稳定投影为完整、中文优先、业务优先且可决策的 Human 文档。YAML/JSON 继续拥有运行、恢复、路由和审计权威；Markdown 不可反向覆盖机器基线。

Human View 的阅读顺序固定为：当前决定 → 有业务意义的变化 → 当前完整基线 → 角色/权限/数据范围 → 菜单与全部页面 → 关键页面 → 字段责任 → 业务规则 → 检查清单 → ACCEPT 后流程 → 决定入口 → Reference → Machine Snapshot。Markdown 首屏禁止隐藏 metadata、hash dump 和 contract dump；完整绑定进入 `human-view.yaml`。

HG-Q2 必须动态读取 Application Topology，不预置 Portal/Admin slot；必须覆盖全部适用应用、人工角色、角色权限、菜单、页面、关键页面、生命周期与字段责任。关键页面根据 Page Task、Action Effect、Carrier、Mutability 与 Lifecycle dependency 自动识别，禁止硬编码 Page ID。

角色摘要必须同时满足 Role/Permission、Application/Page applicability、Data Scope 与 Action applicability；禁止直接把 Feature 或 Page 的 flat Action union 当作单条记录操作。记录操作只说明代表性合法组合，真实呈现消费 resolved visible action set。

来源不足时返回 `HUMAN_REVIEW_PROJECTION_SOURCE_GAP`；发现上游冲突时返回 `UPSTREAM_CANONICAL_SEMANTIC_CONFLICT` 并停止，禁止用文案掩盖。Human View 变化必须创建下一顺序 revision，新 revision 保持 OPEN，不自动 ACCEPT、不触发 Prototype replay。
