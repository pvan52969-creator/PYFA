# M2 R5 Human Review Projection

R5 把 Accepted Goal、Accepted Decisions、Accepted R3 Candidate 与 Accepted R4 current Finding Set 投影为中文优先的产品方向审阅稿。结构化 YAML/JSON 是投影事实与 trace 的机器记录；Markdown 只由已验证投影确定性生成，不能反向成为产品权威。

共享契约保持 profile-neutral 的 `mode` 字段，但 v0.1 runner 只接受 QUICK。Human 是方向决策者，不承担 Finding 路由；machine-resolvable 的 schema、hash、ref 与 trace 修复问题不得成为 Human Attention Item。

真实 Host 运行必须在 executable tree 冻结、schema preflight 与完整本地回归通过之后获得精确的一次性授权。Focused Corrective 01 后，授权前状态固定为 `BLOCKED_BY_REAL_R5_PROJECTION_HOST_REAUTHORIZATION`。

## Focused Corrective 01：Claim-level Semantic Support Closure

R5 明确区分 Reference Validity 与 Claim Support。`AIPE_M2_PROJECTION_SUPPORT_INDEX_V1` 仅从 Accepted Goal/Intent、Accepted Decisions、Accepted R3 Candidate、Accepted R4 Finding Set 及必要 Authority/Capability context 确定性构建；它是 non-authoritative read model，不产生新 Product fact。

每个 `AIPE_M2_CLAIM_SUPPORT_ATOM_V1` 固定 source type、source ref、subject、有限 claim family、canonical value 与 canonical Chinese text。claim family 仅覆盖 R5 所需的 Goal、Actor、Task/Responsibility、Product Structure、Journey、Workflow Relation、Accepted Decision、R4 Finding、Assumption、Capability State 和 Authority Binding，不构建通用 NLI、embedding 或自由文本 entailment engine。

`SUPPORTED_FACT` 必须携带与 `source_refs` 精确闭合的 `support_atom_refs`，且正文只能为空（Host wire）或等于 Runtime 从 canonical atoms 生成的事实文本；任意自由事实文本、wrong source family、wrong subject/relation/value 或 fabricated capability 都 fail closed。`INFERRED_FOR_REVIEW` 与 `AGENT_RECOMMENDATION` 仍由 Agent 撰写，但必须显式非权威、引用有效 atoms，并不得创建 Accepted state。

Attention Item 的 factual premise 同样由 `premise_atom_refs` 确定性生成；why/recommendation 保持 Agent interpretation/recommendation。support atom IDs、claim signatures 与 raw schema 不进入 Human 主阅读流。Agent 继续负责 section grouping、attention selection、finding grouping、human explanation 与 recommendation framing；Runtime 只负责 truth safety、recall、trace 与 rendering。

旧 real Projection Run 与旧 binding 保持不可变。新 executable tree 必须重新 freeze，并在新的精确一次性授权后产生新 run-specific Shadow Binding；授权前状态为 `BLOCKED_BY_REAL_R5_PROJECTION_HOST_REAUTHORIZATION`。
