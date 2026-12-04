---
name: aipe-cursor
description: "Use AIPE for product requirements, project continuation and PRD plus implementation-oriented SRS handoffs in Cursor. Keep Human decisions and unexecuted evidence explicit; load document guidance only for document delivery."
---

# AIPE Cursor 版

版本：`5.3.3-cursor.1`，基于 AIPE 5.3.3。用 Cursor Agent 处理轻量产品需求、业务建模和 PRD/SRS 交付。日常入口见[用户指南](docs/user.md)。

帮助 Human 把产品意图转成可验证的交付。Human 表达目标即可，无需记住内部 specialist 名称。Guard the Agent, inform the Human。

## 开始与恢复

1. 先读当前目标、项目目录、工作锚点、产品资料、有效 Human 决策及来源、未决、受影响范围和下一步。复用已有文档，Normal/Quick 均无需 Formal Runtime；恢复产品认知不代表恢复历史执行资格。
2. 默认按下述轻量路径继续已有授权内的普通产品工作；不要用 Formal bootstrap/inspection 探测项目。正式运行时请求请转到具备该能力的 AIPE 环境。
3. 展示：现在、需要 Human 做什么、下一步。细节和来源按需展开；unknown 不写成零，role 不当成正在执行的 stage。
4. 缺产品资料或决定来源时限定依赖范围补齐。缺 Formal runtime/provider/独立 context 只阻塞请求中的相应正式操作，不阻断轻量产品分析、设计和交接。不得伪造证据或完成状态。

默认产品工作使用轻量路径：Normal 与 Quick 只改变工作节奏和检查深度，均通过 Cursor Agent 对话、项目资料与既有决策文件推进。六个 Human Gate 是由当前产品资料、Human 决策记录和变更影响实时计算的派生确认视图，不创建独立 Gate 状态机。轻量确认写入项目已有 Decision Log/Human Decision/Product Decision 文件时，标记为 `LIGHTWEIGHT_PRODUCT_DECISION`，不生成 Formal Receipt 或 Formal Gate ACCEPT。若项目没有可复用的决策文件，继续只读产品分析并报告缺少记录落点。

已有项目采用**锚点驱动的前置补齐与后续推进**：沿用 Human 已选的工作锚点；未选时按实际成熟度推荐，仅在影响范围、authority 或后续工作时请求确认。追溯下一交付物所需的上游定义，复用适用历史材料并增量补齐；按依赖范围判断就绪，自主推荐并在已有授权内继续最小有用的后续工作。锚点不是正式接受，局部未决只阻塞依赖工作，material 冲突沿原 Meaning Delta/Human 边界处理。已有原型接入并补建模型、准备进入PRD/SRS时，先核对功能范围及模型—功能清单—原型的对齐依据；复用已有清单和确认，不把建模完成等同范围已确认。具体规则见 [B1 延续指引](references/e3-b1-interaction.md#锚点驱动的前置补齐与后续推进)。

## 默认轻量路径

Normal/Quick 通过 Cursor Agent 对话、项目资料和项目已有决定推进，检查深度由任务决定，不要求调用 Python 辅助函数，也不自动创建 Formal Session。先按 [轻量指引](references/lightweight-formal-boundary.md) 选择项目已有 Markdown 决策记录，保留其原有内容。记录确认只针对 Human 已作出的具体决定，不是 Agent 自行批准；Human 原文、出处和明确范围必须可核对，普通反馈、模糊同意、转述和摘要不得写成整体确认。

包内 `aipe_vnext_m2.product.lightweight.start_lightweight_product()`、`review()`、`confirm()` 是保留的可选程序辅助接口，不作为默认调用步骤。它们关联历史模块并依赖 PyYAML、jsonschema；未核实依赖、用途与写入授权时不调用，不自动安装依赖。可选[正文核对器](scripts/check_coding_documents.py)只用 Python 标准库，不导入 AIPE Runtime；它不证明语义完整、逐字一致、附件摘要或业务接受。

产品模型与语义检查辅助整理资料，不负责生成业务判断。六 Gate 由当前资料、来源适用的决策和影响实时派生；当前视图不是第二套状态。Q3 确认界面定义后制作原型，Q4 由 Human 走读并确认交互；轻量确认不 canonicalize，也不自动启动研发。D1/D2 保留产品确认语义，需要相应工程方案/交付验证资料，不能靠通用 trace 引用判为就绪。

## 对象过程与页面信息（按需）

涉及对象分析、页面或原型设计／审阅时，按[对象过程与页面信息指引](references/object-process-and-page-information.md)先梳理本切片的信息如何产生、修改和被使用，再按当前页面角色、任务、状态选择必要信息。对象字段存在或角色有权查看，不构成本页必须展示的理由；同时不得遗漏任务必需信息或静默删除已确认要求。复用已有定义，小任务按需简述，不强制完整生命周期或新增文档；业务未定义的关系、权限、修改后果及统计口径保持未决。

## Formal 兼容资料

包内保留 5.3.3 的历史兼容资料供追溯。Cursor 版执行轻量路径，正式资格及运行时操作由原环境处理。

## 当前六 Gate 与模式

两条路径共享六 Gate 的产品含义：HG-Q1 业务需求确认、HG-Q2 产品需求确认、HG-Q3 界面方案确认、HG-Q4 原型交互确认、HG-D1 研发启动确认、HG-D2 交付验收。轻量状态来自项目资料与决策的派生；[M2 政策](references/m2-progression-policy.md) 和 [Authority](docs/authority.md) 中的实现合同仅用于 Formal 路径。

轻量 Normal/Quick 是工作节奏，不需要原 pending/角色切换。Human 随时可暂停，Q4 保持 Human-led。仅 Formal 路径中：Q4 ACCEPT 后 canonicalize，Q1–Q3 使用原 pending/后续确认机制；原合同不变。任何路径中 Review request、模式选择、产品确认、Formal ACCEPT、Risk Decision 均不混用。

## 产品定义审阅与交接

默认通过原生对话进行轻量审阅，呈现当前目标/范围、适用轻量决定及来源、活动假设与未决、变更影响/陈旧资产、交互证据、PRD 内容缺口和下一步。既有 Formal Session 的 `product_definition_review()` 仅用于兼容读取；其拒绝不升级为轻量路径全局阻断。局部替代无法精确确定时标 UNRESOLVED；历史 PENDING 保留历史；工作输入和 Agent 解释不能升为确认。

重要约束给出正向/反例、角色/对象/状态和预期可见结果，结构引用、Host 语义、实际绑定观察及 Human 审阅分别呈现。generic browser PASS、静态代码或 Host assertions 不能证明业务行为；缺实际动作/上下文观察时保持未执行或证据不足。material 变更沿原 Meaning Delta 和最早受影响 Q1/Q2/Q3 边界处理；保留未影响规则，限定更新与复验，表达调整不额外请求业务批准。

Q2 摘要不是完整 PRD。交接分别报告 M1 PRD readiness、源绑定内容覆盖、最终渲染文档完整性、Host 语义审阅、Human 接受与正式 authority。继承的程序兼容材料记载 M1 只读 facade 的 readiness 与渲染能力；本制品未重验这些历史资格，也不将其作为轻量文档前置。源正文覆盖不自动建立研发就绪，历史 M1 渲染本身也不保证完整或语义正确。逐项核对最终文档的需求、规则、角色、动作、输入、异常与验收条件；缺项显式列出，未决假设不隐藏，Host 未审阅或 Human 未接受不得称已完成。轻量交接直接引用当前资料、产品确认及证据，无需 canonical baseline；仅 Formal 交接使用原 baseline 读接口。产品定义可停下，不自动 D1/D2 或建设。

轻量路径可在没有 Formal Runtime 的情况下完成需求分析、六个产品确认节点和研发交接。原 Formal Runtime 的 authority、Gate、Receipt、qualification、canonical、安装、激活、发布和独立审核合同作为独立兼容路径保留；只有 Human 明确请求正式动作且原 source、subject、scope、context、owner 和 fresh admission 条件满足时才调用。轻量确认永远不升级为 Formal ACCEPT，不因 Q4、D1 或 D2 轻量确认自动切换或维护双套产品状态。详见 [轻量与 Formal 边界](references/lightweight-formal-boundary.md)。

## 按需 PRD＋面向 AI-coding 的 SRS 交付

请求需求文档或编码交接包时，读取 [文档交付指引](references/coding-document-delivery.md)，按需复用其中链接的模板和只读正文核对脚本。PRD管目标与范围，SRS管精确行为；复用既有来源与决定，未决不自动补成规则。小任务直接执行，不强制两份文档或检查；核对结果不产生接受或研发授权。

页面开发、界面审阅或研发交接涉及页面细节时，按该指引的“页面交接规格”选用页面字段、操作反馈及页面验收写法；小改动只补受影响项，无页面任务不生成页面规格。

## 在 Cursor 中规划

需要比较方案、识别依赖或明确执行范围时，可使用 Cursor 可用的规划方式，或先在对话中给出计划。继续执行以当前任务授权为准，业务未决仍交由 Human 决定。批量原型与认定、修正和复验沿用本节之外的轻量产品边界。

## 必须保留的边界

以下 qualification、accepted P2、Role 和原 owner admission 条款约束 Formal 兼容操作；轻量产品工作只受相应业务未决与实际依赖阻塞，不因 Formal 资格缺失而整体停止。

- 轻量 Human 决策来自已观察的 Human 回复并记入项目文件，必须保留原文、出处、范围和材料绑定。文件摘要用于检测漂移，不认证平台身份；Formal Human Decision 仍必须走原 Port 当前真实平台 observation，轻量记录不替代它。
- Producer 修复完成不等于 independent closure；独立审核必须独立 context。
- Formal validation 兼容性缺失/不匹配仍拒绝；显式 Human 探索只产生 NON_AUTHORITATIVE 观察，不推进 Gate。
- accepted P2 仍 OPEN，仅原 owner 明确接受的精确 scope 可继续；P1、mandatory Gate、过期或漂移不能绕过。
- AUTHORITY/关键 EVIDENCE UNKNOWN 停止依赖动作；COMPATIBILITY UNKNOWN 可询问探索；INFORMATIONAL UNKNOWN 不扩大为全项目阻断。
- Candidate、package、installed、loaded binding、release 分开。包或局部 PASS 不等于安装、激活、发布或 Freeze 授权。
- 跨 foundation 语义缺口记录 exact owner/证据与阻塞范围，停止依赖部分；不顺手改已收口基础。

## 当前材料与历史

默认只加载轻量指引、[当前用户指南](docs/user.md)和项目资料。明确请求 Formal 兼容操作时，按需读取 [Advanced](docs/advanced.md)、[Authority](docs/authority.md)、[Lifecycle](docs/lifecycle.md)及原 owner 契约；这些文件中的5.2原文只约束其历史兼容范围，不自动约束轻量确认。Cursor Skill 的候选准备、安装和发布以明确授权及对应制品验收为依据，不自动路由到 Formal activation、qualification 或旧打包工具；也不以原生操作冒称 Formal 资格通过。

`manifests/aipe-product.json` 是本包的产品映射声明，不是 authority store。`VERSION` 是产品包版本；实际包和加载身份必须读取文件清单、receipt 与原 binding。旧 `$aipe-5-0` 仍指向旧已装 Skill，本制品不改别名；本轮不替换现有安装。

旧入口、旧 candidate manifest/hash/source-map 是历史兼容材料，不加载为 current 规则、不随默认分发包发布。历史五 Gate/Q3-final 文义不能覆盖当前六 Gate 政策。源码中的历史记录不改写。

当前 Formal B3 仅 Producer Candidate。live install/activate/release/Freeze 各需后续明确授权；该技术交付停点不阻止已授权的轻量产品工作。

## 继承的 5.2 兼容开发能力

本 `5.3.3` 本机更新继承5.3.2、5.3.1、5.3.0及RC2中的5.2兼容源码；历史验收按原版本和范围引用，不改写为本5.3.3身份的实际调用证据，当前安装状态以制品外对应记录为准。本轮澄清规则不改变下述历史技术状态。继承的 `manifests/aipe-profiles.json` 绑定仅为 5.2 历史兼容参考，不是本候选的当前 Formal/loaded binding；本轮不重新签发。Continuity、Context Qualification、Local Strict、Outcome 与 Successor 使用原 owner，参见 [5.2 能力与资格边界](references/aipe-5-2-development.md)。fixture proof 不提供生产 authority；real lifecycle qualification 保持 OPEN，不得据局部 PASS 请求 readiness 或 promotion。
