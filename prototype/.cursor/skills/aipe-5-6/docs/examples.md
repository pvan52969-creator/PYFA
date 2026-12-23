Document status: COMPATIBILITY_REFERENCE_WITH_CURRENT_SCOPE
Skill version: 5.3.0

# AIPE 5.3 轻量请求与历史兼容示例

原生轻量请求可围绕获准项目资料开展需求梳理和文档交付；不因“继续项目”就要求恢复旧Runtime。下面七类示例是继承的Formal/B1/B2兼容场景，不替代当前轻量用户指南。 本制品不改变历史资格；安装、加载及发布状态以制品外对应记录为准。当前日常方式见[用户指南](user.md)及[轻量边界](../references/lightweight-formal-boundary.md)。

## 继承的5.2兼容说明原文

以下到文件末尾为5.2历史原文，保留其当时的CURRENT、版本、已通过或未安装表述；不据此推定5.3已通过资格或将其用作轻量路径前置。

Document status: CURRENT
Skill version: 5.2.0-dev.1

# 七类最小示例

以下对应 Batch Plan §4 的固定七类；不以其它七类替换。可验证输入与期望见 [journeys.json](../examples/journeys.json)，由 tests/m2/test_e3_productization.py 验证 B1/B2 真实接口。

| 类别 | Human 输入 / 场景 | 期望 |
|---|---|---|
| new | 空目录：“开始一个新项目” | 只读识别 NEW_PROJECT_BOOTSTRAP；确认目标/范围后才原初始化 |
| legacy | 已有代码：“把这个旧项目接进来” | 只读 LEGACY_PROJECT_BOOTSTRAP；历史批准未验证，不覆盖旧资产 |
| iteration | 已有 AIPE：“继续这个项目” | 读取 current owners；缺 runtime 明确缺项，不伪造恢复执行 |
| decision | 当前 Gate：“ACCEPT” | 进入原 Human Port 当前上下文；文本本身不产生 receipt |
| blocked-corrective | “这个问题修一下”；当前仍有 blocker | 回原 Producer corrective；展示原阻塞，修复不等于 CLOSED |
| independent review | “独立审一下” | 原独立 context handoff；Producer 不自审为 PASS |
| risk | “忽略风险”；OPEN P2 | 原 Human risk 决定；accepted 仍 OPEN，CONTINUE_DESIGN 不覆盖 RELEASE |

正式验证、Human 显式 exploration 的区分见 [用户指南](user.md) 和 [B2](../references/e3-b2-compatibility-state.md)；包/安装/升级的隔离验证见 [Lifecycle](lifecycle.md)。这些是补充说明，不替换以上七例。

示例没有预制 Human authority。无需大型 fake project；runtime 场景的测试通过原 fixture owner 建立合成材料，并明确与真实 Human walkthrough 区分。

5.2 开发能力及未完成资格见 [开发说明](../references/aipe-5-2-development.md)。本隔离源码未安装、激活或发布。
