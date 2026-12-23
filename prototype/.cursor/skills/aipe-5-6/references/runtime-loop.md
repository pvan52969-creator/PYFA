> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Runtime Loop

`execute → machine gate → classify gap → repair / continue / human / external wait → persist event and evidence`。

Runtime 只依据版本化 Execution Graph 和 Node Result Contract 路由。`next_recommended_node` 与搬运式 Prompt 不是 vNext 控制面。

## Control Outcome

- `CONTINUE`：Machine Gate 通过或仅有可递延非阻断 Gap，自动流转。
- `REPAIR`：存在 `AUTO_FIXABLE_GAP` 且 repair round 小于 3。
- `HUMAN_REQUIRED`：命中五个 Mandatory Gate 或白名单条件 Gate。
- `EXTERNAL_WAIT`：等待手工工具或外部制品；不是 Human Gate。
- `BLOCKED`：安全、产品变化或不可恢复的确定性失败。
- `TERMINAL`：当前 Graph 完成。

每次执行必须携带 execution/correlation/causation id、输入引用与 Hash、授权引用和幂等键。事件、结果与证据必须可追溯。

## Quick Product Functional Model Boundary

HG-Q1 接受后，Quick 必须按以下顺序执行：

`PRODUCT_FUNCTIONAL_MODELING → PRODUCT_FUNCTIONAL_MODEL_PREFLIGHT → REPRESENTATIVE_PAGE_SELECTION`。

全量页面完成后，Quick 必须按以下顺序执行：

`FULL_PROTOTYPE_REVIEW → PRODUCT_PROTOTYPE_RECONCILIATION → MG_Q3_PRODUCT_COMPLETENESS → FULL_PRODUCT_BASELINE_ACCEPTANCE`。

Product Model Preflight 与 Product Completeness 都是 Machine Gate。Gap 继续交给统一 Gap Classifier；不得把普通缺项改写为泛化 `HUMAN_REVIEW_REQUIRED`。`MG_Q3_PRODUCT_COMPLETENESS` 未通过时不得打开 HG-Q3。

## Human Response Commit Boundary

合法的字面量 Human Response 是 Gate 决策本身，不是下一节点路由请求。Runtime 必须按以下顺序执行：

`validate binding/hash → prepare commit journal → persist response → close gate → commit READY snapshot → HUMAN_RESPONSE_COMMITTED → AUTO_RESUME`。

同一语义响应重复提交必须幂等；陈旧或冲突响应必须 fail closed。`HUMAN_RESPONSE_COMMITTED` 前不得启动下游业务 Host Task，也不得用预演产物冒充正式执行结果。
# Release-candidate interaction boundary

After `DELIVERY_BASELINE_VALIDATION`, Runtime suspends on `HUMAN_REVIEW_TASK`. After a valid functional response is committed, Runtime auto-resumes to `HUMAN_OPTION_DECISION`. RUN routes to the provider-neutral enhanced security path; SKIP routes to final regression. These interactions use their own append-only records, response store, prepare/commit journal, snapshot fields, and resume receipts. They never increment formal Human Gate count.

The snapshot preserves `repair_round` and independently tracks `security_remediation_round` and `enhanced_security_decision`. A committed interaction response is replay-safe; downstream Host/provider execution cannot start before commit finalization.
