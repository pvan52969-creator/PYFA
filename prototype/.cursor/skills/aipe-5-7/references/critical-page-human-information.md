# Critical Page Human Information & Detail Projection Integrity（candidate.28）

candidate.28 将全局字段责任与页面业务信息正式分层：前者回答谁提供、维护或只读数据；后者回答人在具体页面完成任务时需要查询、查看、填写、审核和理解哪些信息。两层共享 canonical field truth，但不得互相替代。

关键页面先通过 `AIPE_HUMAN_PAGE_INFORMATION_SOURCE_APPLICABILITY_V1` 判定信息源域。判定只消费页面类型、任务、Special Page 分类、交互模型、业务对象绑定、可变性与 Auth/Session 上下文，不使用 Page ID、名称或路由字符串。

普通业务页主链为 `Canonical Page → Page Semantic Context → Page Field Usage + Field Authority → Page Information Group → Critical Page Summary → Human Section`。缺少 Page Field Usage 时返回 `CRITICAL_PAGE_FIELD_USAGE_SOURCE_GAP`。

正式 Special/Auth/Session 页主链为 `Canonical Page → Special Page Experience / Interaction / Session / Mode / State Authority → Page Information Group → Critical Page Summary → Human Section`。它不自动要求 Product Page Field Usage；权威交互来源缺失时返回 `SPECIAL_PAGE_INTERACTION_INFORMATION_SOURCE_GAP`。同一页面若同时具有业务字段和会话交互，两条主链分别投影并保持来源域隔离。

`AIPE_HUMAN_PAGE_INFORMATION_GROUP_V1` 记录 `information_source_kind`、`source_refs`、`authority_refs`、human purpose、page/mode/state context 与 traceability。业务信息组可携带 `field_refs`；非 Product Field 的 special/session/mode-state 信息组不得被迫携带 `field_refs`。认证凭据只暴露“账号凭据/身份验证信息/认证方式”等语义类别，不输出实际值或秘密示例。Machine projection 必须为每条 human-relevant 来源记录保留 disposition，silent drop 必须为零。

`AIPE_HUMAN_CRITICAL_PAGE_SUMMARY_V2` 明确角色、目的、任务、业务信息组、查询筛选、Active Canonical contextual actions、操作结果、数据范围、交互载体、限制、生命周期关联及逐页 traceability。组件使用 `REQUIRED / OPTIONAL / NOT_APPLICABLE`，不得通过空数组或 generic placeholder 伪造完整性。

页面动作只消费 active canonical action 与 page-bound Action Execution Path；superseded action 和 flat union 禁止进入详情。结果语义消费 Action Effect Authority 与 Execution Path，载体语义消费 canonical carrier/execution mode，并在 Human Surface 中转换为业务语言。

完整性 V2 检查每个 REQUIRED 信息源域均被覆盖，而不是机械要求每页至少一个业务字段组。强制门禁还包括 Source Applicability、Special Page Authority、Business Field / Session Input Separation、Sensitive Projection、No Field Authority Forcing、Explosion/Placeholder、Traceability 与 Semantic Comparison V2；任一 REQUIRED 域缺失均 fail closed。

维护只允许 dark stage。真实 Canary 只读；不得修改 HUMAN_VIEW、human-view.yaml、HG-Q2 revision、Runtime、Prototype Registry 或任何 Product/Design authority。
