# E3 B1 internal interaction adapter

## 轻量接续与交接

接手已有产品，先定位项目导航、有效版本、决定原件和当前工作范围。逐项对照业务模型、功能清单和已有原型，区分多出、遗漏、过期与未证实。只对会改变业务结果的歧义提出有输入、有后果的回问。已确认的独立分支继续。仅改文案时复核提示、权限保持项及对应样例，不重写整套文档。重复请求先查是否存在真实差异，无差异不新增版本、索引或重复记录。交接与修订按[产品交接指引](product-handoff.md)执行。

## 原有交互适配说明

本说明只接入 Item 5/6/16/22；不进行 B3 Skill restructure、install、activation、release 或 packaging。

- `interaction.grammar`：不可变 canonical definitions 与 `grammar_identity()`；Production/Validation 共用同一 identity。
- `interaction.routing.resolve_intent(text, next_operations=...)`：有界 exact phrases；返回 intent candidate，没有执行 authority。未知/歧义 ASK_HUMAN。
- `interaction.entry.current_interaction(runtime, text)`：只读 STATUS/CONTINUE；每次使用新 WorkingContext。既有动作仍走原显式 owner。
- `interaction.transitions.transition(request, role, ...)`：复用 E2 handoff 与独立性验证。当前 Producer 不能只改字符串成为独立 reviewer；接收目标角色，不复用 producer writer。
- `interaction.bootstrap.detect_bootstrap(root)`：只读分类与来源 identity；`complete_bootstrap(..., runtime=..., iteration_id=...)` 读取既有项目；无 live runtime 不恢复执行能力。
- `initialize_bootstrap(detection, goal=..., synthesis_host=..., run_id=...)`：明确新/Legacy 接入，使用已有 NORMAL 初始化与 WorkingContext。Legacy prior approvals/PASS 永远未验证；材料冲突要问 Human。
- `entry.execute_validation(canonical_request, issued_validation_role, validation_request=existing_e2_request, provider=existing_e2_provider)`：三层记录闭环，原 E2 保留 admission/result/evidence authority。
- `records` / `presentation`：8KB 当前 Prompt，按 refs 分开 governance/evidence，三层 disclosure。没有第二 state/store。

最小内部用法（当前 host/workflow 已持有 runtime、issued role 和 E2 request 时）：

```python
from aipe_vnext_m2.interaction.grammar import CanonicalRequest
from aipe_vnext_m2.interaction.entry import execute_validation
from aipe_vnext_m2.production.validation_evidence import subject
identity = subject(validation_role)
request = CanonicalRequest.create('VALIDATE', identity['project_ref'], identity['candidate_ref'])
result = execute_validation(request, validation_role,
    validation_request=e2_request, provider=e2_provider)
```

不要从自然语言创建 validation_role、Human receipt、execution envelope 或 provider independence。执行前 owner重新读 state；intent不是永久 token。默认继续 Producer Task，独立审查交接才考虑独立 Task。B1 不提供跨 Task runtime continuation。

## 锚点驱动的前置补齐与后续推进

**Anchor-Driven Backfill & Forward Progression** 适用于已有部分或大量产品资产的 legacy 接入与 AIPE iteration，是现有 B1 延续的指令层判断，不改变 bootstrap 分类、canonical operation、owner admission 或 lifecycle。先按原入口只读识别并恢复 WorkingContext；无 live runtime 只恢复认知。文档追溯不要求 runtime，也不能据此声称恢复执行资格。

### 工作锚点与来源适用性

工作锚点可以是业务需求、Product Model、Feature List、PRD、UI Definition、交互原型、代码，或相关资产组合；按实际成熟度与本次目标选择，不默认采用最新文件。Human 已明确选择时沿用，不重复确认；未选时检查实际材料并推荐合理锚点，仅在选择实质影响范围、authority 或后续工作时请求 Human 确认，明显可逆的组织选择不另设批准。

用真实文件、已知版本及适用范围识别锚点；未知身份/批准仍标未知。复用现有 WorkingContext、项目文档和入口说明，不新增 anchor registry、Decision Ledger 或 authority store，也不为新目录规范再造 Project Model、Product Model 或 Feature List。

区分四种概念：`WORKING_ANCHOR` 是本次延续参考；`CURRENT_EFFECTIVE_PRODUCT_DEFINITION` 是经原来源/决定规则确认当前适用的定义；`HISTORICAL_EVIDENCE` 保留原意义；`FORMAL_HUMAN_ACCEPTANCE` 只能由原 Human/owner 契约建立。这些不是新持久状态。选择锚点不等于 Q1/Q2/Q3 接受；原型/代码只证明观察到的行为，不能独立证明业务正确或已接受；PRD 存在也不证明当前完整有效。历史 AIPE 3.x/4.0 确认不自动转换成 AIPE 5.2 ACCEPT。

按内容与决定来源辨别当前工作输入、部分替代、全部替代的历史材料、仍可解释历史决定的参考，以及需局部对齐的文档。不把历史材料一律废弃，也不把最新文档自动视为权威。新 Human 决定替代部分旧 PRD 时，保留原文及未影响规则，在现有索引/入口注明受影响部分与来源；未获授权不自动编辑历史记录。待对齐的 PRD 仍可按可证实适用范围复用，不能让项目因此失去全部定义来源。适用性说明不发行 Gate 状态。

### 从下一交付物反查必要上游定义

从锚点当前产品含义和拟继续的交付物追溯实际来源与关系。按需核对目标/价值、范围/交付边界、业务与产品需求、角色职责/权限、对象关系/状态转换、流程/规则、前提/异常、验收条件及相关 Human 决定；不机械套完整清单或要求所有上游文档重写。

对每项必要依赖说明来源、适用性、影响范围及以下描述之一：`ALREADY_SUPPORTED`、`NEEDS_TARGETED_COMPLETION`、`CONFLICTING`、`UNRESOLVED`、`NOT_APPLICABLE`。它们仅组织分析，不是 Runtime/Gate status 或新 schema。历史文件不符合 5.2 结构时，只要含义和适用性可建立，就复用等价内容。

缺项先做有证据、增量、限受影响含义的前置补齐；充分证据已有时不重复业务发现、不重建完成文档。优先在获授权的适用文档中补齐并复用到关联资产，不改写原始历史来源，不发明业务规则让上游迎合锚点。

锚点与适用需求冲突时，列精确冲突、来源、受影响资产/流程及合理选项，保留原证据；material 取舍交 Human 判断，按原 Meaning Delta 确定最早受影响定义边界，再在授权范围应用已接受解决方案。不得静默重写锚点；合法 Human 决定可以修订它，工作锚点不是不可变的业务真理。无法确定局部替代时保持 UNRESOLVED，遵守 SKILL 的 `product_definition_review()` 只读与来源边界，不拆造权威决定。

### 进入PRD/SRS前的功能范围与三方对齐检查

已有原型接入、补建对象模型后准备进入PRD/SRS，或评估这类工作的阶段进度时，先检查本次交付范围的功能定义及模型—功能清单—原型对齐依据。建模充分、局部业务问题答完、清单文件存在或原型曾被确认，均不能单独证明这三项已对齐或当前范围已接受。

- **功能范围**：复用已有FeatureList、功能清单或等价内容及稳定编号，查明本期、排除、后移与仅由原型观察到的候选。不能把对账项总数当建设项数。范围已有适用的Human决定就复用；若尚缺选择或有实质变化，只提交受影响取舍，不要求全清单重新确认。
- **三方关系**：检查原型有而模型/清单缺、模型有而清单缺、清单有而原型缺，以及角色权限、对象/状态、流程/规则和当前分期是否冲突。复用已有映射和差异记录；一条功能有多个规则时，编号出现不代表内部含义完整。
- **差异处置**：区分按有效决定应调整的原型、待补的表达/定义、需Human取舍的业务冲突和未核实的实施/运行证据。已确认规则不因旧原型不符而重开；缺原型页面不自动删除已定功能，原型多出的能力也不自动纳入范围。只能对依赖受影响的部分停止或限定。
- **阶段交接结论**：在现有工作上下文或交付说明中，简述采用的功能范围/版本及决定来源、静态对齐已查什么、差异处置与剩余影响、哪些范围可进入PRD/SRS及下一步。分别表达“已有产物、已做语义审阅、Human已确认、交互/运行已验证”；不能用文档计数或关闭局部问题代替这些判断。缺关键范围或冲突取舍时先补该部分，不笼统宣称整体可进入下一阶段。

这是现有依赖判断的具体化，不新增Gate、确认表、状态库或强制文件。等价内容与已有审阅足够就直接复用，单点修改只看受影响范围；无原型任务不补造第三方资产。充分支持且已获授权的范围可以继续或起草PRD/SRS，工作稿与未决须显式区分，起草不产生接受。暂不走读原型仍可静态对账；不要求先修完原型、完成全量走读或关闭所有技术依赖才写需求文档，也不因历史原型确认替新模型/范围/交互补签接受。六Human Gate、轻量/Formal及原执行授权边界不变。

### 按依赖范围判断就绪与选择后续工作

上游就绪取决于**下一交付物需要的产品含义**，不取决于文档数量或“所有文档 100% 完成”。应能支持该范围的业务含义、范围、角色/权限、对象/状态转换、必要前提/规则/异常和验收；影响该工作的 material 来源冲突已解决，剩余假设/未知明确可见，原执行资格和 Human authority 满足。未知如果影响必要含义，仍阻塞相应动作，不能仅因列出假设就算就绪。

局部权限未决只停止其依赖工作；无关模块自身前提与原授权满足时可继续。内容就绪不等于正式 Gate 就绪或接受，不新增全局 readiness certificate/schema。正式推进仍由原 Gate 与 owner 契约裁决。

根据锚点、当前有效定义、已完成资产、剩余依赖、material 未决、原授权与实际能力，自主选择最小有用的下一交付物并解释理由；可为局部产品需求补齐、PRD 对账、UI Definition 对齐、原型细化、实际交互核验、Product/Prototype reconciliation 或准备 Human review。依赖未满足时先补齐或解决受阻定义；满足时不重复充分完成的阶段，不因新建文档就自动推进，也不等待 Human 逐阶段点名。在已有授权内继续；新决定、文件编辑权限或正式 Gate 需要时停在精确边界。

沿用 [六 Gate 与推进政策](m2-progression-policy.md)、[Authority](../docs/authority.md)、[Human Decisions](m2-human-decision-authority.md) 和 [Meaning Delta](product-meaning-delta-retry-02.md)：业务范围/职责变化可能回 Q1，产品规则/权限/对象状态/需求变化可能回 Q2，UI Definition 变化可能回 Q3，确切最早边界按原政策判断。Q4 仍 Human-led，D1/D2 不由补齐完成触发；纯表达修正不额外要求业务批准。没有 Anchor Approval Gate 或 Backfill Completion Gate。

模式与提示构造复用 [原生 Plan / Goal 指南](native-plan-goal-guidance.md)：小范围补齐、文档修正和直接来源对账正常执行；多项依赖不清、material 范围取舍或共享决定需协调时建议 Plan；定义/原授权明确、结果可验证且确需多轮制作纠错时建议 Goal；两者都有需要才条件式 Plan→Goal。锚点建立不自动启动 Goal；Plan 确认不发行 AIPE authority，Goal 完成不接受 Q4 或建立发布就绪。提示带入真实锚点/来源、必要依赖、未决/受阻范围与原授权，不编造文件或批准。

### 示例：Feature List 与四端原型

Pilot C（skill-graph-engine）的 Human 已选 Feature List + 四端原型：七份已对齐 Feature Lists、47 项四端功能映射、Human 估计约 90% 原型完成，均是场景输入，不是正式接受。保留它们及现有 Project/Product Model；先追溯支持当前覆盖的目标、业务/产品需求与有效决定，复用 AIPE 3.x/4.0 材料，定位角色、权限、对象状态、规则和异常的缺项/冲突，建议最小前置补齐。只有依赖足够且原授权满足的范围才继续 PRD/UI/原型对齐，无关范围可独立继续；不先重写 PRD 或重启项目。

完整三方电子签约、毕业生档案/户籍办理、公考能力仅是未来路线候选，未授权具体发布编号；不自行扩入当前交付或分配版本。该路径仅说明此锚点的可能依赖，不成为所有项目必经顺序。本示例不执行 Pilot C、不产生 runtime evidence 或 Gate acceptance。

## Corrective 01: current record identity and composite requests

`records` 使用 `AIPE_INTERACTION_ARTIFACT_V2`。现有 E2 pin（ref + sha256）保持兼容；`typed_reference` 从固定字节解析 PromptRef / GovernanceRef / EvidenceRef，内含 WorkingContextRef。每条 current record 绑定 subject、candidate、canonical operation、producer role/owner scope、WorkingContext generation、step_id。builder、引用解包以及 persist→RoleExecution.emit 前都核对；payload 自己重新计算 hash 不能绕过 current identity 检查。Governance builder 现在必须传入 working 和 issued role。

V1 历史 artifact 可通过原 read_ref 读取；不补写、重签或自动升级为 V2 current linkage。E2 evidence 保留原 producer，request 中的 `e3_interaction` 只记录绑定和 prompt/governance refs，不授予 authority。该关联由 E2 原 evidence owner 随实际 validation result 保存；不同 step 的原 evidence 不能重新包装为本 step 的 current evidence。

`routing.resolve_intent` 新增明确同意的 exact phrases，以及至多四步的有界复合分解。Composite 顶层 operation 为 null，完整计划在 plan.ordered_intents；这是刻意避免丢弃 Bootstrap/Human/独立 context 边界。未知子句保留部分解析并 ASK_HUMAN。不存在 substring 同意/确认/通过授权规则。

`plan.bind_interaction(text, runtime=..., detection=...)` 返回不可变临时 CanonicalInteractionPlan；`run_interaction` 每一步重读当前 context。无外部“前一步成功”输入，不缓存 authority，不持久化 Workflow Store。Bootstrap intake/确认、DECIDE、独立审查请求均停在既有 owner 边界；明确完成这些步骤后必须重新绑定当前状态，不能恢复旧计划作令牌。VALIDATE 调用原 E2 admission，IMPLEMENT 调用原 RoleExecution.write_text；不实现通用工作流引擎。

同意表达只读取真实 HumanDecisionPort 当前 question/context 标识；提交仍是单独的当前 Human 操作。Question 或 candidate 改变会使旧 plan 失效。复合 Governance 仅记录原请求、ordered operation 和当前 step；结果引用分别位于各 step 的分层记录中，不拼接 evidence 正文或多个完整 Prompt。

所有 disclosure level 均含同一个 `next_action_code`，中文 next_action 独立。未知 action 降为 STOP_BLOCKED；修改 presentation 字段不改变 owner admission。

Generation 区分：E1 完整 assembly source identity 保留于每个持久 artifact 的 owner_context；它包含整个 inspection 文件清单，会随记录自身新增而改变。current linkage 使用由 fresh E1 assembly 派生的 relevant generation，包含 candidate、binding、Gate/revision、runtime lifecycle、Working records、Learning view、Decision 内容/lineage/适用性/诊断，排除全工作区 inventory 的递归记录噪声。该值只用于 E3 记录一致性，不取代 E1 assembly 校验或 E2 execution admission。Candidate、Decision、Question/Gate 或 Working facts 变化仍拒绝旧 current linkage。


## Corrective 02: F01 current linkage

Current typed refs require the canonical original RoleExecution envelope (complete owner kind/issuer/identity/HMAC, version, signed origin path and current-commit marker). An ordinary signed observation containing E3-shaped JSON is not current authority. Historical bytes remain readable; owner seals and live roles remain process-local, so restart requires current revalidation/reissuance.

The declared authoritative dependency graph is bounded to 64 pinned nodes and depth 16, cycle-safe, and checked transitively. Prompt/Governance/Link, E2 interaction association/input evidence and contract source/parent fields are checked. Plain pinned contract data is not promoted into an authority record; arbitrary presentation JSON is not recursively interpreted as a workflow.

`validated_subject` is separate from Candidate and relevant Working generation. It uses the unchanged E2 canonical artifact identity over the actual production subject members. Unrelated workspace inventory remains excluded; changing any subject member invalidates old current linkage.

RoleExecution current commits run a fixed owner validator inside ShadowWriter's final atomic replacement fence. The existing M2 atomic-file facade shares the same process-local serialization; reentrant state mutation during final validation/replacement is rejected. No caller token/callback replaces this check. Failed writes remove temporary files and newly-created empty directories. This is the existing trusted in-process owner contract, not an OS sandbox or distributed filesystem transaction.
