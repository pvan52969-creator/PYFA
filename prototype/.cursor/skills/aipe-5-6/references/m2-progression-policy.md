# M2 六阶段与动态驾驶权（Producer，待独立审计）

受控 V1 lifecycle policy 为 `Q4_ENABLED`。业务需求梳理 → HG-Q1 业务需求确认 → 产品需求梳理 → HG-Q2 产品需求确认 → 界面需求梳理 → HG-Q3 界面方案确认 → 原型交互设计 → HG-Q4 原型交互确认 → 研发方案规划 → HG-D1 研发启动确认 → 研发实现与验证 → HG-D2 交付验收。

Q1/Q2 接受保留原 maturity 转换及 Q2 Completion Authorization。Q3 接受精确 Product/UI Definition，保存原 Human Gate fact，授权原型；不写 Canonical Baseline。Q4 接受通过原 Port、精确 packet/原型/定义绑定，才写 `AIPE_M2_CANONICAL_PRODUCT_BASELINE_V1`。`hg_q3_*` 继续引用真正 Q3，新增 `hg_q4_*` 与 `accepted_prototype` 条件字段。Q4 不执行 D1，不授权 Build。四种 maturity、四种 Authority Basis、ACCEPT/REVISE/REJECT 均保持。

`start_quick_product` / `start_normal_product` 只选择 initial control，后续共享同一 Session、Candidate、WorkingContext、Stage Synthesis 与 Formal Gate Kernel。Q1～Q3 使用会话 `progression_control=HUMAN|AGENT`，分别展示 NORMAL/QUICK；Candidate metadata.convergence_mode 继续作为初始绑定，切换不改 Candidate。

通过 `session.bind_codex_interactions()` 建立平台输入窗口；`session.interact(host)` 读取真实平台原文。Human“切 QUICK”或明确委托只创建待确认请求，仍 HUMAN/NORMAL、零切换事件。先保存同轮 Working input、呈现确认问题；后续独立“确认”绑定当前 session/Candidate/request 后，才产生 typed event，再 self-review/readiness/OPEN。确认提示、确认和切换本身都不 ACCEPT Gate。没有 live pending 的“确认”、旧 request、拒绝、暂缓及问题均不切换。Pending 不持久化，restart 后重新请求并确认；已确认事件持久化。Human“切 NORMAL”“暂停自动推进”停止后续自动推进；实际 OPEN 前再读平台输入。保存产品输入失败也不撤销 Human 停止权。事件保存在已有 working.json，含原文引用、from/to、stage、顺序与生效边界，重复事件不重复应用。

Working 中不调用 Formal classifier。纯切换不进入 Product snapshot；混合原文完整保留。REVIEW_REQUEST 不等于正式 ACCEPT。Host 从已提交 Working snapshot 读取全部当前方向、限制、假设和 supersession；结构化变更继续经 Support/R2/Commit。HUMAN control 下 `continue_product(host)` 可完成工作和推荐，只有真实 Review Request 才 OPEN。AGENT control 先 self-review 再自动 OPEN，不能自动 ACCEPT。

OPEN 中切换保存 post-review preference，不改变 packet 或呈现窗口；明确 Product Decision 仍由原 Human Decision Port 单独处理。ACCEPT 后应用下一适用阶段，REVISE 后应用当前工作阶段，REJECT 保持停止。Q3 ACCEPT 进入原型阶段时固定 HUMAN，不继承 QUICK 的 auto-open。

原型工作使用 `session.generate_prototype(runner, consistency_reviewer=..., ...)`，复用 GoalDirectedPrototypeRunner 的 artifact/semantic/browser 检查，并对实际原型文件与 Q3 定义进行一致性评估；结果是非权威证据。无有效 Q3 不允许生成。原型 artifact identity、内容清单摘要、可访问快照、评估与假设绑定 Q4 packet，任何内容变化导致旧 review stale。原型新增的 Feature/Rule/Role/State/Scope 不被 Q4 顺便转正。

原型阶段固定 Human-led。Agent 可自主制作和检查表达，准备好只建议 Review；Human“进入原型交互审核”后共享 Formal Runtime OPEN Q4，后续 eligible turn 才 ACCEPT/REVISE/REJECT。表达修订留原型阶段；改变产品含义必须 `session.revise_product_definition(earliest_gate=...)` 经既有定义修改/一致性检查后重新接受受影响的 Q1/Q2/Q3，再更新原型。旧接受事实保留历史但不授权新定义。

工程消费者通过 `session.engineering_handoff(consumer_policy="Q4_ENABLED")` 取得已闭合基线；旧语义消费者或缺 Q4 证据显式拒绝。历史 Q3-only baseline 仅历史读取；旧 shadow canonicalization 不提供生产升级通道。Runtime 重载缺少新 profile 的 session 拒绝静默降级。

本 Producer 复用 Corrective03 的平台来源、精确绑定、temporal supersession、stale/replay、durable receipt 及失败后的 recovery-required 行为。合成测试不代表真实 Human Validation。本包止于 Installable Candidate，等待独立 Audit；不安装、不切换 Current/Binding、不激活。
