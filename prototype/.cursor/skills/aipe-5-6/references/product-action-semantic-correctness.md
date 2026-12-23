# Product Action Semantic Correctness & Atomicity Revalidation — Corrective V2

candidate.29-corrective.1 在 candidate.24 lifecycle classification 之前建立独立 correctness 与 sanity precheck。Action label、Page wording、Human View wording、contract 存在性及旧 Stage A 的 Proposed 结论都不是独立业务语义 authority。

处理顺序固定为：Source Statement Classification → Executable Qualification → Semantic Kind → Effect Semantic V2 → Atomicity Revalidation V2 → Corrective Sanity Precheck → Lifecycle Coherence → Independent Revalidation。

每条 Action 必须分别记录四个正交维度：

- Historical Lineage：ACTIVE 或 SUPERSEDED；既有 supersession 必须原样保存。
- Executability：EXECUTABLE、NON_EXECUTABLE_REQUIREMENT 或 SOURCE_UNRESOLVED。
- Semantic Validity：VALID、REPAIRABLE、COMPOSITE_PARENT、INVALID 或 HUMAN_DECISION_REQUIRED。
- Promotion Disposition：keep、repair、preserve history、reclassify、decompose、经证明的 supersession，或真实 authority/human decision readiness。

可执行性充分维度是 actor、operation/trigger、target 与 independent result。Context 和 Effect 是可选增强，不得因缺失而删除可执行 Action。Query、View、Search、Analytics、Export 与 Navigation 是一等 read-only Action，默认 NO_BUSINESS_STATE_EFFECT；effect 修复必须保留其 executability。

Display、Field、Constraint、Result、Process consequence 和 generic fragment 不得因包含动词而成为 Product Action，但其 requirement 语义必须迁移到明确的 Page/Field/Rule/Result authority。混合“可执行能力 + 字段约束”必须拆分保存两部分，不能整体降级。

复合来源陈述与 Action 原子性分开判断：多 effect 不等于多 operation；父陈述为 composite 不得阻塞已拆分的 atomic child。只有 action-specific operation 本身具有多个明确并列操作时才标记 composite parent。

Exact duplicate/semantic alias 必须比较 operation、actor、target、precondition、effect、result、lifecycle stage、record variant、transaction boundary 与 source meaning。Alias 只能忽略 provenance authority 差异；中期/结项、列表/详情、预览/下载等含义不同的 Action 不得合并。

BLOCKED 仅用于真实 source authority 缺口、需要 Human 决策的事务边界或已证明的语义矛盾。Effect repair、历史 lineage、read-only 和可机器纠正的分类错误都不是 blocker。

Corrective.2 在四维状态之外增加独立 Triggerability 和 Pair Relationship 模型。`PUBLISH` 必须有 `EXPLICIT_TRIGGER` 或 `IMPLIED_TRIGGER_WITH_AUTHORITY`；被动展示、公开可见与状态描述不是发布指令。Actor + Target 不足以证明可执行性。

Alias 候选必须先由 source cohort/provenance 发现，再用 actor、trigger、target、precondition、result、effect 与 transaction boundary 确认。Same source 只是候选信号。`SEMANTIC_SUBSUMPTION_ALIAS` 表示同一事务中一条记录仅是完整操作的 effect/result fragment；存活者按权威结果、触发语义和下游绑定选择，不按 ID 或顺序选择。

Per-action atomicity 只回答单条记录是否原子；Pair Relationship 单独回答两条记录是否同一业务能力。`TRANSACTION_BOUNDARY_UNRESOLVED` 必须保持 Human Decision，不得同时标记 Exact Duplicate 或 Auto Supersede。

Corrective Stage A 只生成 evidence-only V3 baseline、pair inventory、impact report 和 dark-staged package。不得写回 Product、candidate.21–23、Human View、HG-Q2、Runtime、Prototype 或前后端，也不得正式安装、进入 Stage B 或恢复运行。

Corrective.3 在 source cohort 与 pair decision 之间增加 Clause Decomposition 与 Business Operation Unit。`或` 表示 alternative signal；`和/并/以及` 表示需要重建 operation boundary，均不得仅因 same source 自动合并。Return 与 Reject 是独立 operation identity；Publish 与 Manage 的单边 survivor 必须证明完整覆盖。

`SEMANTIC_SUBSUMPTION_CONFIRMED` 只允许在 `SAME_TRANSACTION_CONFIRMED` 且 survivor coverage 为 `SURVIVOR_FULLY_COVERS_LEGACY` 时产生。Pair survivor 必须属于 pair；partial overlap、compound distinct capability、source scope 或证据不足全部 fail closed，不自动 supersede，也不因 classifier 不确定而扩大 Human Decision。

View/Publish 使用主触发语法：`查看/浏览已发布内容` 的主动作是 View，`已发布` 只是对象状态。System consequence 使用 causal chain；上游动作完成后自动生成的结果不是独立 System Action，只有明确的定时/独立系统 trigger 才可成为 System Action。

Corrective.3 Stage A 生成 evidence-only V4 baseline、Pair Relationship V2 与 Survivor Completeness proof；其暗阶段边界与 Corrective.2 相同。
