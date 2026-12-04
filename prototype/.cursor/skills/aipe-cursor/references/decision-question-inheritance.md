# Decision Question / Inheritance — current bounded contract

Classifier 只从 `RoleExecution.classify()` 的一次完整 WorkingContext assembly 读取 Decision Context、Convention Context、Learning Context、formal runtime/gate/candidate/source manifest。它不扫描 Human receipts 或 LearningStore，也不重新解释 E1 precedence。

| 顺序 | 条件 | Class / Action |
|---|---|---|
| 1 | mandatory fresh Gate / authority or scope or requirement or Decision change / reopen / explicit requirement-decision conflict / unresolved Decision graph | Blocking Decision / MUST_ASK_HUMAN |
| 2 | Human Risk Acceptance request | HUMAN_RISK_ACCEPTANCE / NEEDS_HUMAN_RISK_DECISION |
| 3 | 明确 decision_id 或 exact statement 对应 Reader 已确认 applicable active Decision | Previously Approved / INHERIT_DURABLE_DECISION |
| 4 | 明确 structured claim key 或 exact statement 对应 Resolver 已选 Convention | Known Convention / INHERIT_CONVENTION |
| 5 | 当前 need blocking | Blocking Decision / MUST_ASK_HUMAN |
| 6 | impact HIGH | High-impact Preference / ASK_HUMAN |
| 7 | local + reversible + LOW 且无以上 authority effect | Reversible Choice / AI_MAY_DECIDE，必须有 choice/rationale |
| 8 | 信息不足 | Blocking Decision / MUST_ASK_HUMAN |

Risk request 在 prior inheritance 前处理，避免已有同名规则使风险问题被静默吞掉。问题关联通过 explicit identity/structured key/exact statement，不能用模糊语义猜测。同 scope 多个独立 Decision 不自动视为冲突；E1 graph unresolved、同 selector 多匹配会要求 Human。

## Question quality

重要问题校验 stakes、至少两个带 pros/cons 的 options、recommendation 或 NO_RECOMMENDATION、impact、reversibility。补充 issue、why_this_matters、blocking_reason、related refs；小可逆选择不要求问卷。推荐不等于接受，不签发 Durable Decision。

## Inheritance / Gate protection

- 每次使用重新 assembly；不得复用失配的 candidate/binding。原 capability 的 context 只是 provenance，输出绑定当前完整 view。
- 继承发出 QUESTION_SUPPRESSED_BY_EXISTING_AUTHORITY diagnostic，不创建 Question history store。
- Convention 的 ACTIVE/FRESH/scope/consumer/conflict 过滤仍唯一归 E1 Resolver。stale/superseded 被排除，重新分类；structured conflict 保留 diagnostic。Decision vs Convention、Requirement vs Convention 仍由 E1 higher-authority filtering 处理。
- 需要 Gate passage 的 operation 必须标 mandatory_gate。所有分类输出均 gate_accept=false / execution_authorization=false，无法被原 Gate owner 当 ACCEPT；即使额外问题被 suppress，HG-Q1/Q2/Q3/Q4/D1/D2 既有 fresh authorization 不被取代。
- Risk 只请求 Human：不产生 WAIVED / ACCEPTED_RISK / PASS，不实现 expiry/rollback/non-waivable contract。
- Human回答仍走原 Adapter → HumanDecisionPort → Durable writer。Role scope 内直接 Port.submit 被拒绝；先结束 Agent scope，再走真实 Human entry。

## Deliberate limits

DecisionNeed 的业务影响分类、ownership roots 和 envelope 来源由可信 workflow 提供；当前没有 LLM semantic guess、完整 RBAC 或 OS sandbox。 transient identity 与进程内 role seal 不可作为跨进程恢复 token；旧 artifacts 无需 migration。普通旧入口仍保留 E1 原有保护，不宣称已被所有 Role 自动覆盖。

Current entry: `RoleExecution.classify(DecisionNeed(...))`; `DecisionNeed` is a code contract, not a durable approval artifact. Exact identifiers and typed flags are required. Returned choice/rationale is a non-durable record for the caller to include in its existing evidence.

## Bounded corrective IR-02 / IR-03

ARTIFACT Convention 由可信 workflow 经 WorkingContext.requirement_authority(applicable_artifacts=...) 传入精确 typed identity。Role refresh/classify/handoff 持续消费同一次 WorkingContext / Convention Projection；保留原 assembly source manifest 校验，并校验 sealed artifact context。ACTIVE/FRESH/applicable 的匹配约定产生 KNOWN_PROJECT_CONVENTION 与 QUESTION_SUPPRESSED_BY_EXISTING_AUTHORITY；类型、ref、hash 不匹配或没有 context 时不继承，不降级成 PROJECT scope。mandatory Human Gate 仍先于 Convention。

Caller 对推荐依据负责。非 NO_RECOMMENDATION 的选项须携带 recommendation_support 列表，每项为 {kind: DURABLE_DECISION 或 CONVENTION, ref: 精确当前 ID}。选项 label 必须精确等于同一问题 selector 匹配的当前 Decision decision_payload.statement 或 Convention content.statement。仅有引用存在、自由文字宣称、未投影 evidence 路径或陈旧来源不构成支持；没有可核对支持时返回 NO_RECOMMENDATION、清空支持列表并附 UNSUPPORTED_RECOMMENDATION。Convention 的支持 evidence 仍由 E1 projection 负责，不直接扫描 ProjectLearningStore 或 evidence 文件。

这是保守的精确来源匹配，不是语义推断/推荐评分引擎。不能证明的改写建议应使用 NO_RECOMMENDATION。所有保留的推荐仍是 RECOMMENDATION_ONLY_NOT_HUMAN_DECISION，既不 ACCEPT Gate，也不产生执行权限或 Durable Decision。
