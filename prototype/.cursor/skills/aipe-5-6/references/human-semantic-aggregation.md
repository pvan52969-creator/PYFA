# Human Semantic Aggregation & Review Compression Integrity（candidate.27）

candidate.27 将人类审阅链路固定为：Machine Truth → Canonical Source Registry → Gate Source Contract → Semantic Aggregation → Human Review Aggregate → Human Review Model → 中文投影 → Human Review Surface。

## 核心约束

- `AIPE_HUMAN_REVIEW_AGGREGATE_MODEL_V1` 是 raw record 与 Human Review Model 之间的确定性语义层。
- Human 正文只能消费 application、role capability、page inventory、critical page、field responsibility、lifecycle family 和 contextual action aggregates；raw record 只进入 structured traceability。
- Product Action 必须先应用 canonical supersession map，只有 active canonical action 能进入角色、页面、流程和动作摘要。
- Page inventory 保持 100% 页面覆盖；普通页每页一个紧凑条目，只有动态识别的关键页进入详情。
- 字段按业务对象、维护责任、来源权威和页面用途聚合；生命周期按业务对象 family 聚合；动作按对象、角色、状态、记录情境和前置条件聚合。
- `raw_source_ref → aggregate_ref → human_section_ref` 必须完整保存；未聚合记录必须显式标记 `REFERENCE_ONLY / MACHINE_ONLY / NOT_HUMAN_RELEVANT`，禁止 silent drop。
- Reference 与 Machine Validation 是 appendix，不得进入 unordered business sections；section order 由 Gate Review Model 决定。
- `MG-HUMAN-REVIEW-EXPLOSION-INTEGRITY`、`MG-HUMAN-AGGREGATION-COVERAGE-INTEGRITY`、`MG-HUMAN-ACTIVE-CANONICAL-ACTION-INTEGRITY` 与 `MG-HUMAN-CONTEXTUAL-ACTION-PROJECTION-INTEGRITY` fail closed。

Q1 按意图/范围/约束主题聚合；Q2 使用完整领域聚合；Q3 按 Journey/关键场景/页面体验聚合；D1 按架构/边界/风险/计划聚合；D2 按交付物/验证/限制/发布准备度聚合。Decision Card、Decision Package、Checklist、Blocker 与 Stage Summary 只消费同一人类模型或其 root-cause aggregates。
