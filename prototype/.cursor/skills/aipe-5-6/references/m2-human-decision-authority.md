# M2 可审计 Human Decision（Corrective 03 Producer Retry 01）

信任模型为 `AUDITABLE_PLATFORM_MEDIATED_USER_TURN`。Human 决定 Product Truth；Codex 本地平台记录提供可审计来源。文件摘要用于关联及变化检测，不提供密码学 Human 身份认证，也不防御能够任意改写 Runtime、平台记录和磁盘的恶意执行者。

## Production 调用

QUICK 已通过 `start_quick_product` 得到 `session`，Formal Gate 已 OPEN，且已展示该 Gate 的正式 Product Projection 后，在提出决策请求之前调用：

```python
context = session.bind_codex_decisions()
# 向 Human 提出当前 Gate 的接受 / 调整后再审 / 拒绝问题，然后等待新 user turn。
# 新 turn 到达后，继续使用这个 context_id，不重新 bind 以免移动游标。
result = session.submit_codex_decision(context_id=context['context_id'])
```

只有一个 eligible turn 时无需指定消息 ID；有多个后续 turn 时必须明确选择其 `interaction_id`。这些绑定参数由 Agent 从当前运行记录中处理，Human 只回答产品决策。不得让 Human 填 JSON、hash、路径或 ID。

`bind_codex_decisions` 从当前 `CODEX_THREAD_ID` 定位本机 `~/.codex/sessions` 下唯一 Codex Desktop rollout。Production 不接受 transcript 路径、raw text、actor 字段或可注入 Human callback。观察需要对应的 `response_item/message/user`，其 metadata 明确为单一 `user.text`，并与相同 thread/turn 的 `event_msg/item_completed/UserMessage` 正文一致。tool output、Agent message、注入的配置/环境消息、缺事件对应的 user 标签均不合格。

当前实现针对已观察到的 Codex Desktop JSONL 格式；格式、来源或排序缺失时 fail closed。暂不支持 Cursor、Claude Code、附件中的隐含决定、tool reply、纯语音转录或无法关联的 async response 作为自动决策来源；需要一条合格的后续文字 user turn。不存在 test helper fallback。

## Context 与交互窗口

Core 绑定 Product session、Candidate ID/version/hash、Gate、source Gate revision、suspended execution、packet/projection、Production Binding。Adapter 另冻结平台 thread、JSONL 完整前缀摘要、ordinal 和创建时间。只有冻结后追加且原始 create_time 也在窗口内的 user turn 可进入。延迟落盘的旧消息、旧 Gate、其他 Candidate、其他 task 或被改写/截断的记录被拒绝。

同一 Codex task 只有一个活动决策上下文；其关联记录位于平台 `session_meta.cwd/.aipe-human-decision-context/<thread-id>/`。打开其他 Candidate 的正式上下文会使旧关联失效。该目录属于运行项目的交互关联数据，不是新的 Product store。提交和切换通过本地文件锁串行；不写 Codex 平台会话文件。

Q2/Q3 的后续 Formal OPEN 会自动冻结新窗口。Agent 仍需展示该新 Gate 并等待后续 user turn。NORMAL 先遵守 [Progression Policy](m2-progression-policy.md)，只有 Human REVIEW_REQUEST 经 Stage Synthesis 后才能 OPEN；在正式 Packet OPEN 后使用相同 `CodexHumanDecisionAdapter(formal_runtime).activate(gate_id)` 与 `adapter.submit(...)`；普通 authoring/proposal API 不创建 Envelope，不从普通聊天自动调用 Formal Port。

## 解释与语义

`USER_TURN ≠ HUMAN_DECISION`。在当前 Formal Gate / Candidate 已绑定的上下文中，先解释 Human 是否授权正式动作，再归一化：整体按现状接受为 ACCEPT；明确要求改变 Candidate 且修改对象或含义可识别为 REVISE；否定当前整体 Candidate / Gate direction 为 REJECT。REVISE 不要求固定词语、完整 specification 或“调整后重新确认”；局部评价不能升级为整个 Gate 的 ACCEPT / REJECT。

普通探索、评价、提问、比较、暂缓与继续分析，若没有正式动作或未解决的决定尝试，返回 `NO_FORMAL_DECISION` / `CONTINUE_PRODUCT_DISCUSSION`。这只是非权威交互分类，不写 canonical Decision Ledger、不关闭 Gate、不推进 Candidate、不生成 Completion Authorization，也不触发 Canonicalization。仅在 Human 明显尝试决定但动作、条件或冲突无法可靠确定时，返回 `REQUIRES_DECISION_CLARIFICATION` / `REQUEST_HUMAN_DECISION_CLARIFICATION`；普通讨论有模糊性并不要求决定澄清。空答和超时不作决定。

混合评价或“其他接受”与明确修改时，整个 Gate 只产生一条 REVISE；未修改部分的反馈保留在原文中，不先 ACCEPT Gate。明确暂缓的修改不得执行；局部建议暂缓不自动否定另一条明确 Candidate 修改。修改后沿用现有 Support/R2/Committer、Projection 和 reopen 语义，再等待新 Human decision。

可选 `interpretation` 包含 `normalized_decision`、`revision_payload`、`reason`。决定必须与保守解释一致，修订内容只允许直接提取原文子串；无法可靠解释的转述需要澄清。raw input、Agent 解释及二者关系全部保存在 V1 payload；interpretation 标为 `AGENT_INFERENCE`。额外建议不能随修订获得 Human Authority。

- ACCEPT：经现有 M1 journal、Formal evidence、R2 和 CandidateCommitter 推进 Q1/Q2；Q2 保留原 Completion Authorization。Q3 接受完整 Product/UI Definition 并授权原型；Q4 复用同一 Port，接受后经 canonical repository 生成 baseline，不触发 D1。
- REVISE：映射现有 `RETURN_WITH_NOTES`，保存原文指令及 canonical revision evidence；Candidate maturity 不变，不形成 accepted decision。Agent 使用现有 Support/R2/Committer 修改产品，每个主张保持正确 Authority Basis；重新形成 Projection、OPEN，再等待新 turn。旧修订始终保留。
- REJECT：保持 `REJECT`，关闭本 Gate，保存 canonical rejection evidence；不生成 accepted truth、不转换为 REVISE、不自动继续。

Canonical Human Decision 不等于所有关联内容都获 `HUMAN_ACCEPTED_DECISION`。修订/拒绝 receipt 不是 accepted product claim；之后的新增 Agent 内容仍需原有 Authority Closure。

## Evidence、重启与中断

原文和对应平台 user record/event 被复制到项目 `human-decisions/receipts` 中；M1 Human Response 的 V1 payload 也保存完整 envelope。原始记录引用、摘要、normalization、context、canonical evidence 与应用结果可互相核对。只保存相关 Human record/event，不复制整段平台聊天或工具日志。

同一个 interaction 或 context 先持久化占用，再执行 journal / transition。完成后再次提交 fail closed，不重新转换状态。Gate journal 按 source revision 读取，resume receipt 按 response identity 保存，旧记录不覆盖；legacy Gate lookup 保持 latest view。

OPEN 窗口的 Runtime 重新构造后可调用 `adapter.resume()` 验证并恢复原窗口；不需要修改游标。Formal packet 与 Q3 上下文保存在 `human-decisions/formal-state.json`，再次使用仍须验证当前 Candidate/Projection/Binding。

若进程在正式提交中途停止，receipt 保留 `PROCESSING` 或 `EVIDENCE_ISSUED`，之后自动重发返回 `HUMAN_DECISION_REPLAYED_OR_RECOVERY_REQUIRED`，QUICK continuation 返回 `HUMAN_DECISION_RECOVERY_REQUIRED`。这是明确的 fail-closed 恢复边界：不在未知提交状态下重发授权。可核对既有 M1 journal、Candidate commit receipt 和本次 evidence 后进行有界恢复；本 Corrective 不新增跨多个存储的事务自动修复器，也不声称中断后保证自动完成。

## 测试与安装边界

`_for_test` 只可在已有私有测试 registry 和临时工作区使用，始终发行 `TEST_OBSERVED_USER_TURN_DECISION_EVIDENCE`，不可视为真实 Human 来源。现有 fixed ACCEPT helper 仍需独立测试开关；production 不调用它。

本包为 Producer installable candidate，仅等待 Independent Re-Audit。此任务不安装、不修改 Production Current/Binding、不 Activation、不执行 Real Human smoke。五个 Gate、四种 Candidate maturity、四类 Authority Basis 和 V1 合同保持；模型策略为 `INHERIT_RUNTIME`。Product Effectiveness 为 `NOT_EVALUATED`。
