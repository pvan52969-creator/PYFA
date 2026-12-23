# Product Action Lifecycle & Applicability Semantic Integrity（candidate.24）

candidate.24 修复 candidate.23 上游语义：先回答 Action 是什么、是否依赖真实业务生命周期、从什么业务状态执行、执行后进入什么业务状态，再由 candidate.21–23 派生 Effect、Execution、Placement 与 Visibility。

## 状态命名空间

`BUSINESS_LIFECYCLE_STATE`、Execution Guard/Capability/Permission/Data Scope Predicate、Outcome、Page Runtime、Form/Session Flow、Placeholder 与 Unknown 必须分离。`ACTION_AVAILABLE` 固定按 Placeholder 处理；Permission/Data Scope predicate、Page Runtime State 和 generic Outcome 不得因调用者声明而被提升为业务状态。未知 token 只有携带现有 authority precedence 下的 `authority_refs` 和显式 semantic kind 才能成为 Business Lifecycle State。

## Action 与 Transition

Action 使用 `STATE_INDEPENDENT / BUSINESS_RECORD_STATE_DEPENDENT / FORM_FLOW_STATE_DEPENDENT / SESSION_FLOW_STATE_DEPENDENT / PARENT_OBJECT_STATE_DEPENDENT / CONTEXT_PREDICATE_ONLY / UNRESOLVED`。真实 transition 分离 `pre_business_states` 与 `precondition_predicates`、`post_business_state` 与 `effect_outcome`。只读、导航与 outcome-only Action 不制造 fake business transition；字段或关系改变但生命周期不变使用 `STATE_PRESERVING_COMMAND / SAME_AS_PRE_STATE`。

## Atomicity 与 Variant

Action ID 和 label 只用于 discovery，不能作为 lifecycle、atomicity 或 variant authority。Duplicate detection 使用 Feature、Business Object、Actor、Effect、Precondition、Result 与相同 source 的完整 signature。历史 Action 需要纠正时优先 canonical supersession，不直接破坏历史引用。Record Variant 是 Product semantic，Carrier Variant 仅在有 source/Human lineage 时成为 authority。

## 传播与 Gate

Product semantic 变化按 affected Action 做 targeted invalidation：candidate.21 在 Product semantic 改变处重建 Effect/Execution；candidate.22 仅在 Effect/Scope-sensitive 时重算；candidate.23 必须重新运行 Applicability。Registry 与 HG-Q2 在受影响资产完成前保持 stale/open。所有 Product lifecycle nodes 位于 candidate.21 derived chain 之前。

Human Decision 按 Business Object + Lifecycle Family + Action Family 聚合，不逐条询问 Action ID。Stage A 对真实 Canary 只读；Stage B 仅在 source-first 仍不充分时打开 Human Decision，禁止猜测 DRAFT、PENDING_REVIEW 或常见审批流。
