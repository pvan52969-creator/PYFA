Document status: COMPATIBILITY_REFERENCE_WITH_CURRENT_SCOPE
Skill version: 5.3.0

# AIPE 5.3 Human决定与Formal兼容边界

轻量决定以真实Human原文、适用范围及项目已有记录为依据，不需要Formal Receipt。六节点保持产品含义；下列原Port、Receipt、completion及owner合同只适用于明确请求的Formal兼容操作。 本制品不改变历史资格；安装、加载及发布状态以制品外对应记录为准。当前日常方式见[用户指南](user.md)及[轻量边界](../references/lightweight-formal-boundary.md)。

## 继承的5.2兼容说明原文

以下到文件末尾为5.2历史原文，保留其当时的CURRENT、版本、已通过或未安装表述；不据此推定5.3已通过资格或将其用作轻量路径前置。

Document status: CURRENT
Skill version: 5.2.0-dev.1

# Authority 与六 Gate

Human 提供正式决定；Producer 产生草案、实现和修复；Validation owner 产生 scoped evidence；独立 Reviewer 在真实独立 context 判断/closure。名称、包清单、路由、UI、NextAction 不发行这些 authority。

六 Gate 以 [当前生命周期政策](../references/m2-progression-policy.md) 和 [受控 policy](../policies/m2/product-lifecycle-driving-control-v1.yaml) 为准。Q1–Q4 由原 Formal Gate kernel / HumanDecisionPort 消费当前真实平台决定；D1/D2 沿用原 shared delivery Gate owner。

| Gate | 输入与 evidence | Human authority / 成功条件 | 失败或阻塞 / next eligible action |
|---|---|---|---|
| HG-Q1 业务需求确认 | 当前业务范围、源主张、已评估 Candidate、精确 packet | 当前窗口 Human ACCEPT，经原提交/准入 | 缺来源/过期/REVISE 返回业务需求；成功进入产品需求 |
| HG-Q2 产品需求确认 | 产品需求、支持与 traceability、readiness packet | 原 Human ACCEPT 与 Completion Authorization | 不完整或 REVISE 返回产品需求；成功进入界面需求 |
| HG-Q3 界面方案确认 | Product/UI Definition、原投影完整性 | 原 Human ACCEPT；只授权原型设计 | stale/含义变化重做受影响定义；成功进入原型，不 canonicalize |
| HG-Q4 原型交互确认 | Q3 精确接受、原型 artifact/hash、语义/浏览器一致性 evidence | Human-led review request + 后续真实 ACCEPT；原 owner canonicalize | 缺 Q3/原型漂移/未知语义阻塞；表达修订留原型，含义变更回原定义 Gate；成功进入研发规划 |
| HG-D1 研发启动确认 | 闭合基线、PRD/工程方案、启动 review 材料 | 原交付 Gate 的 Human ACCEPT 与工程授权范围 | 未就绪/REVISE 不开始 construction；成功按原 envelope 实现 |
| HG-D2 交付验收 | construction、基线验证、功能审查、安全选项、最终回归、as-built | 原交付 Gate 的 Human ACCEPT | blocking findings/未验证项仍阻塞或按原风险 owner；成功仅交付验收，不是 Skill release |

D1/D2 沿用 shared delivery/gates，不由 B3 路由创建新 transaction。详见 [交付审查顺序](../references/release-candidate-review.md)、[原角色契约](../references/internal-authority-roles.md)、[最终准入](../references/e2-final-execution-admission.md)。六 Gate 是产品交付生命周期，和 Skill publication lifecycle 分开。

Q1–Q3 委托 QUICK 先 pending 再后续确认；NORMAL review request 不是 ACCEPT。Human takeover 不丢失；Q4 固定 Human-led。source/subject/window 改变，旧决定不能再消费。

原 B1 grammar/envelope/ref/validated-subject/commit fence、原 B2 typed UNKNOWN/精确 accepted-risk scope/非权威 exploration 均不可由产品层重定义。必须改变 owner 才能完成工作时，记录 CROSS_BATCH_GAP、exact owner/reason/evidence/severity/受阻交付物并停止依赖部分。

Lifecycle owner：原 installer 处理安装文件；runtime_activation 处理 prepared/active/previous binding；正式 release/Freeze 由后续 Human 授权的 exact-artifact task 和原 evidence 裁决。B3 没有 release writer。合成平台数据不是 Real Human Validation。

5.2 开发能力及未完成资格见 [开发说明](../references/aipe-5-2-development.md)。本隔离源码未安装、激活或发布。
