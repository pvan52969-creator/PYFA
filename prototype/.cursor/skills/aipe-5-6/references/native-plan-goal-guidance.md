# 原生 Plan / Goal 指南

AIPE 对齐产品定义；Codex Plan Mode 负责实现规划；Codex Goal 在原授权内持续执行到可验证结果。本指南只有建议和提示构造，不新增调度器、Goal 生命周期、authority store、Gate、资格或 runtime contract。四个建议名称与下文提示字段均为人可读文案，不是持久化状态或 schema。

## 1. 读取当前上下文，再推荐

复用 SKILL 的开始/恢复、产品定义审阅与交接，不创建另一份 PRD 或 Decision Ledger。按当前目标与 Candidate、有效决定及来源/替代关系、WorkingContext 的活动假设/未决、Product/UI Definition、当前 Gate/授权和已观察交互证据识别状态。存在 live Session 时按原只读 `product_definition_review()`/inspection 获取；无 live runtime 只恢复认知，不伪造已接受定义、运行资格或执行恢复。

使用现有文件/原 owner 引用和可识别版本/身份；不要编造路径、hash、accepted plan 或 Human ACCEPT。引用文件打不开、定义陈旧或彼此冲突时指出精确缺项与受阻动作。Source 特有角色、对象、流程、权限、状态、异常应进入提示正文，而非仅列路径。假设仍标假设，未决仍列未决；旧接受不授权新的定义。

| 建议 | 适用理由 | 前提与限制 |
|---|---|---|
| NORMAL_EXECUTION | 普通发现讨论、边界清楚的单点修正或一次可直接验证的工作 | 正常执行仍遵守原权限；小任务不强加 Plan/Goal |
| PLAN_RECOMMENDED | 跨对象影响、依赖或范围/实现选项需要分析；业务歧义也可用 Plan 组织问题 | 输出方案和待决定问题；不能自动解决业务取舍或执行计划 |
| GOAL_RECOMMENDED | 已确认可执行计划（可为已有简短计划）、明确有效定义/原授权；主要挑战是多轮制作、核验和纠错 | 结果可独立观察；没有实质业务未决阻碍该范围；不重新强制 Plan |
| PLAN_THEN_GOAL_RECOMMENDED | 既需协调依赖与验证策略，也预计需多轮执行的批量交付 | Goal 是后续条件建议；先确认计划、重验原授权，再构造可激活提示 |

综合判断产品成熟度、业务歧义、相互依赖工作、范围/执行复杂度、可验证产物、迭代需要、material 未决及生命周期授权。没有页数、模块数或项目大小阈值。Plan/Goal 不值得额外成本时正常完成；“多个模块”本身不充分。对阻塞业务决定可先规划影响或完成不依赖它的工作，不把整个项目一律阻断。

推荐时简述理由、前提及下一步，用户已明确选择时直接遵循。用户没有模式意图时只提供建议/可用提示，不自动切 Plan、不调用 Goal 创建。检查当前环境实际能力；没有原生 Goal 时明确“当前环境无法激活原生持久 Goal”，仍可交付提示或在用户原授权内普通执行，不伪称 Goal 已开启、不自建替代调度。Plan 由用户在支持的原生入口使用；不要宣称工具能自动切换。提示构造不要求实际激活模式。

## 2. 构造上下文专用 Plan 提示

从上一步来源中提取实际事实，围绕任务写出：

涉及对象或页面时，按[对象过程与页面信息指引](object-process-and-page-information.md)带入本切片信息的创建／提供、修改责任及下游使用关系；缺定义不补业务答案。涉及原型时，再明确角色、任务、状态及必要信息、按需信息和不展示的理由，同时检查必要信息是否遗漏。复用现有定义，小任务不强制全量建模或另起表格。

1. 规划目标和当前阶段（规划本身不授权执行）。
2. 当前权威输入/身份、有效 Human Decisions 与 WorkingContext；区分 accepted、假设、未决。
3. 范围与排除项，已有授权与缺失的执行前提。
4. 相关角色、业务对象及数据/操作权限。
5. 主要流程、状态、异常和业务约束。
6. 本次要回答的规划问题，包括冲突、风险和取舍。
7. 依赖与建议工作批次：让 Codex 按业务依赖提出并解释，不任意预设批数。
8. 静态、真实交互和 Host 语义验证策略及可复查证据。
9. 需 Human 决定的具体问题及受阻范围。
10. 计划接受标准：覆盖原范围、依赖合理、可验证、未决可见、原 Gate 未绕过。

保留规划自由：不预定页面数、组件细节或无业务必要的架构；需要时比较合理方案。Plan 产物是执行方案而非产品定义的替代源。Human 确认计划只是接受执行安排；执行仍需原 lifecycle 授权，不将同一句“确认”自动映射成 Formal ACCEPT。

## 3. 从确认计划构造简洁 Goal

先定位有效定义与 Human 确认的执行计划；缺任一项时先补充/确认，不虚构。重验当前原授权，特别是 Q3 的精确 Product/UI Definition 绑定与未决 material revision。以下字段组织一个短 Goal，引用现有源而不复制 PRD/决定历史：

- OUTCOME：具体可访问产物及授权覆盖范围；由实际来源填角色/对象/流程。
- VERIFICATION_SURFACE：入口、覆盖清单、操作与预期结果、状态/权限反例、产物身份和可复查证据；没有已存在入口则要求产出后记录真实入口，不编造 URL。
- CONSTRAINTS：当前有效定义、Human Decisions、业务规则/权限、活动假设/未决与范围排除；引用原材料身份。对象／页面任务沿用已明确的信息责任及页面取舍依据，不退回对象全字段铺排；不因精简删除已确认或任务必需信息。
- EXECUTION_BOUNDARIES：只能做原授权范围的制作、检查和表达/实现缺陷修正；不得扩大产品含义、发行 authority、Build/deploy 或推进未授权阶段。
- ITERATION_POLICY：按计划制作→观察→对账→限定修正→重验；失败保留真实记录，产物变化重绑证据。复验只覆盖受影响部分及关键回归；重复同一阻碍且无新证据/可行修正时停止依赖动作并报告，不无限重试。允许调整实现顺序，不允许自定业务取舍。
- COMPLETION_CRITERIA：覆盖完整授权范围，要求的实际动作/状态/权限观察与源语义一致，无该范围的 blocking conflict/未决；证据绑定最终产物。分别报告实现完成、静态检查、实际交互、Host 语义审阅、Human 接受五项，未执行不标 PASS。Goal 可完成于“待 Human Q4 审阅”的明确产物，不能声称 AIPE 正式接受。
- BLOCKED_STOP_CONDITIONS：material/未知含义、权限或来源冲突、定义/计划漂移、范围扩张、原授权/运行资格不明、必需验证能力缺失、Human 暂停或正式决定需要时停下相应依赖工作；列来源、观察、受阻交付物与需决定问题。

上述停止条件描述工作边界，不定义 Codex Goal 状态机。若真实运行 Goal，遵守原生工具的状态/阻塞判定规则，不把首次遇到需澄清事项直接伪造为原生 blocked，也不因预算将未完成标 complete。能力缺失或暂停时如实报告交付状态。业务澄清经原 AIPE 流程处理，不另造 Goal Human Gate。

## 4. 批量交互原型示例

`BATCH_INTERACTIVE_PROTOTYPE_PRODUCTION`：识别当前定义→判断规划必要性→生成 Plan→Human 确认计划→原 owner 重验 Q3 原型授权→构造 Goal（用户明确选择后才使用原生 Goal）→制作/真实核验/限定纠错→建议 Human Q4 Review。Q4 的正式 OPEN、后续接受和 canonicalization 均沿原流程。

以下是上下文专用的非权威演示，不是当前真实项目或可直接激活的授权。业务事实来自源码 `tests/m2/r8_fixtures.py:projection()`：学生提交申请，评审者处理分配记录，申请/评审工作台，提交→等待评审→查看结果，退回后修订再提交，草稿/已提交/评审中/退回/完成，学生只维护自己的申请，评审者只处理分配记录。fixture 不证明真实 Human 接受；批量示例额外假定 Product/UI Definition 和 Q3 已由原 owner 有效接受、无阻塞业务未决，并假定后续计划已确认；这两个前提仅供场景推演，实际必须替换为已读到的真实来源/身份。不得把这些假定导入正式运行。

### 示例 Plan 提示（规划阶段）

请在原生 Plan Mode 为学生申请与分配评审的完整交互原型制定执行计划，暂不执行。当前业务输入是 `tests/m2/r8_fixtures.py:projection()` 的上述合成语义；治理输入是 `docs/authority.md`、`references/m2-progression-policy.md`、`references/product-meaning-delta-retry-02.md`。本演示假定存在有效 Q3 Product/UI Definition；真实任务先读取原 inspection/当前定义/有效 Human Decisions/WorkingContext，列出实际身份、来源及假设，缺来源不得填成已接受。

覆盖申请和评审工作台、学生自己的申请与评审者分配记录、提交/等待/结果及退回重提流程；排除新增业务能力、后端、部署和 D1 研发。必须保留五种源状态及两类数据权限；具体转换、页面入口和 UI 采用当前有效 Product/UI Definition，projection 未给出的转换或控件不能当已确认事实。

请分析跨工作台的对象/状态共享、导航/页面与操作覆盖、权限反例、退回重提的验证顺序；按依赖提出合理批次和取舍理由，不预定页面数量或组件架构。规划中区分页面内容、实际交互/状态反馈与审阅信息，并按角色、任务、状态核对信息必要性及过程使用关系；业务含义未知处保留未决。遵循当前六 Gate 政策，历史 Q3-final 说明不覆盖它。

提出源→页面/流程/动作/状态的覆盖核验和可复查证据：静态检查、真实角色操作、越权负例、空/异常状态（仅在源定义要求时）、Product/Prototype reconciliation、Host 语义审阅分别安排。列出未定义的转换、权限冲突或业务问题及各自受阻范围，不替 Human 决定。计划可接受条件是覆盖完整授权范围、依赖可行、每条关键流程有动作/预期观察、未决可见、Q3/Q4 不被替代。等待 Human 确认计划及原执行授权后再讨论执行。

### 示例 Goal 提示（仅在上述前提实际成立后）

OUTCOME：按 Human 确认的执行计划，交付有效 Q3 Product/UI Definition 范围内学生申请与分配评审的完整可访问交互原型，供 Human Q4 审阅。实际使用前将当前定义/计划/决定的真实引用与身份附在此句，缺失时不激活。

VERIFICATION_SURFACE：记录真实访问入口、最终产物身份，以及定义→页面/流程/动作/状态的覆盖证据。操作申请提交、等待/结果、退回后修订重提和分配评审；观察源定义规定的状态/反馈与跨工作台一致性；验证学生不能维护他人申请、评审者不能处理未分配记录。仅链接不算流程通过。

CONSTRAINTS：保持当前有效定义、有效 Human Decisions 和 WorkingContext；本例业务内容由 `tests/m2/r8_fixtures.py:projection()` 提供，仅是演示来源，不是生产 authority；实际执行以当前项目原 owner 来源替换。源未定义的条件列未决，不创造规则。

EXECUTION_BOUNDARIES：仅原 Q3 已授权原型制作/检查/纠错；不新增角色、规则、状态、权限或范围，不建设后端/部署，不发行正式接受，不进入 D1。current six-Gate policy 与原 Meaning Delta 为准。

ITERATION_POLICY：按确认计划制作并实际操作观察，与定义对账，自主修正实现和表达缺陷，重验影响流程；保留失败/修正记录并使最终证据绑定最新产物。没有新证据或可行修正的重复阻碍停止依赖工作并报告。

COMPLETION_CRITERIA：完整授权范围均有最终产物覆盖；上述关键流程和权限反例有实际上下文/动作/结果，Host 完成对源语义的一致性审阅，无阻塞冲突或该范围未决。分别说明实现、静态、交互、Host 语义与 Human 接受状态；达到制作/核验终点即交付待 Q4 审阅，不声称 Q4 接受或 canonicalization。

BLOCKED_STOP_CONDITIONS：定义/计划/授权漂移、material 或 unknown meaning、权限冲突、范围扩张、必需验证不可用或 Human 暂停时停依赖动作，报告证据和需决定事项。沿原受影响 Q1/Q2/Q3 修订/重新接受后才更新原型；不得借 Goal 完成关闭 AIPE Gate。

## 5. 负例与修正边界

| 场景 | 合理建议与提示重点 | 禁止的替代 |
|---|---|---|
| A：早期业务探索、规则/角色不清 | 正常讨论；复杂相互依赖时 Plan 组织证据/问题。提示把未知标未知，先问 Human | 以“完成产品”为 Goal 让 Agent 自定业务规则 |
| B：既有页面小视觉调整 | 正常执行；只改源语义不变的表达，做相关观察 | 为单点间距强制 Plan→Goal，或借视觉调整改权限/状态 |
| C：跨模块 material 需求变化 | 需要时 Plan 分析 Meaning Delta、保留未影响规则、定位最早受影响 Q1/Q2/Q3；先 Human 决定后限定更新 | 把提议、REVISE 或计划确认当新定义 ACCEPT |
| D：已接受 UI Definition 的批量原型 | 依赖与迭代确有需要时条件式 Plan→Goal；Q3 原授权及 Q4 Human-led 不变 | 计划自行授权 Q3、Goal 完成自动 Q4/canonicalize/Build |
| E：已授权原型后的限定一致性纠错 | 已确认纠错计划/范围和观察条件时可直接 Goal；简单纠错仍正常执行 | 为消除冲突修改产品定义或用静态 PASS 代替实际业务操作 |

自主纠错仅限已授权范围内实现或表达缺陷。表面上改标签/布局但影响 Actor、权限、State、Rule、Scope 或条件/例外时按原 Meaning Delta，无法判定时保持 UNRESOLVED，不能靠提示里的“presentation-only”免责。表达修正导致产物内容变化时原证据/review 需按原 owner 失效与重验。

## 6. 复用原规则

- [当前六 Gate 与原型一致性流程](m2-progression-policy.md)、[Authority](../docs/authority.md)：Q3 授权原型，Q4 接受才 canonicalize；Q4 不授权 Build。
- [Human Decisions](m2-human-decision-authority.md)：正式决定只由原 Port 当前真实平台 observation 与精确上下文处理；提示/摘要不能代签。
- [Meaning Delta](product-meaning-delta-retry-02.md)、[material revision obligation](m2-material-revision-q3-obligation.md)：含义变更和未决阻塞、历史保留及新定义重新接受沿原 owner。
- 按现有定义适用性消费 [Full Prototype Design Input](full-prototype-design-input.md)、[Design Baseline](design-baseline-integrity.md)、[Presentation](prototype-presentation-integrity.md) 的设计/表达约束；它们已标历史 M1，不能将旧 HG-Q2/HG-Q3-final 时序套到当前 M2。以实际 Product/UI Definition 决定导航、路由、壳层和交互，不用 generator defaults 填业务缺口。

不新增文件注册、产品状态字段、验证资格或 owner API。Goal 的完成证据只能支持原流程的 Human review，不能代替它。
