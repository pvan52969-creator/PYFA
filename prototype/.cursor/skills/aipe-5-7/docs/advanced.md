Document status: COMPATIBILITY_REFERENCE_WITH_CURRENT_SCOPE
Skill version: 5.3.0

# AIPE 5.3 高级兼容接口说明

原生轻量分析与文档交付不调用下列程序入口；辅助函数依赖PyYAML、jsonschema及历史模块，缺依赖不阻断原生对话，也不自动安装。 本制品不改变历史资格；安装、加载及发布状态以制品外对应记录为准。当前日常方式见[用户指南](user.md)及[轻量边界](../references/lightweight-formal-boundary.md)。

## 继承的5.2兼容说明原文

以下到文件末尾为5.2历史原文，保留其当时的CURRENT、版本、已通过或未安装表述；不据此推定5.3已通过资格或将其用作轻量路径前置。

Document status: CURRENT
Skill version: 5.2.0-dev.1

# Advanced：入口与身份

当前产品入口为 `aipe_vnext_m2.product_shell.route`，读取 B1 `routing.resolve_intent`；不增加 parser 或 canonical operation。需求/规划共用原 REQUIREMENT 能力，工程实施使用 IMPLEMENTATION，验证使用 B2 compatibility → B1 → E2，corrective 与 review 使用原角色边界。生命周期导航用 `lifecycle_journey`，它仅返回文档与原入口，不执行 mutation。

```python
from aipe_vnext_m2.product_shell import route
view = route("开始一个新项目", project_root="/absolute/project")
# 只读 detection / capability / guidance；不是初始化或授权。
```

已有 host 可传原 runtime、issued role、当前 scope 及 B2 query locators。`recover` 每次重读 WorkingContext 与 B2 state，暴露目标、Candidate、当前阶段、历史 accepted facts、active decisions、Gate、blockers 和 next action。历史事实不等于当前适用；无 runtime 时不恢复 role/capability。read-only query 不改变 stage。

`hosts={"validation_provider": actual_callable}` 表示当前环境提供某个 callable，不能证明它的兼容资格或独立性。catalog 的 `available` 仅指能力材料可用；原 owner 仍检查 RoleExecution、Human provenance、scope、candidate 和 admission。缺能力时展示 missing/can_do/cannot_do/human_option，不自动替换或安装。独立 Reviewer 不能靠传 callable 或改 role 字符串得到。

`PROJECT_CONTINUE/STATUS/NEXT_ACTION` 读取 B2 建议后选择相应内部能力；STOP_BLOCKED 保留。普通未知表达需澄清；已支持组合请求使用 B1 bounded plan，不能跳过 Human 或独立 context。Agent 可以使用主 SKILL 理解自然语言并确认意图，但不能把任意文字变成新 grammar authority。

身份分别观察：Skill ID/产品版本来自 product map 和 VERSION；Candidate 为全部源文件的 sorted-path SHA256 JSON identity；包为 tar.gz bytes SHA256 加成员清单；runtime/installed tree 使用原 packaging.identity；loaded binding 必须来自原 activation owner 的已验证对象，并同时比较实际 root/tree。Docs version 来自当前文档标记和清单；fixture/runner 仍由 B2 pinned metadata。不同算法不互换。

`packaging.distribution.identity_mapping` 未提供原 binding 时 loaded_status=UNKNOWN，不能写 MATCH。package bytes 从实际 package receipt 读取。版本、路径或内容不匹配时不得声称升级成功。

当前 [B1 contract](../references/e3-b1-interaction.md)、[B2 contract](../references/e3-b2-compatibility-state.md)、[Authority](authority.md) 保持原语义。历史入口保留在源码 references/history，旧 manifest 保留历史名称，默认不分发、不作为 current authority；不因它们存在而自动加载。

## Corrective 01：目录只读恢复

新 session 可仅传 project_root。product_recovery 限定读取 Candidate、Human/Gate 等原 owner 目录（最多 4096 项/16 MB），不扫描代码仓库。Candidate 使用原只读 current pointer/版本链；stage 为原 runtime snapshot 的 current_node，Gate 经原 inspection 校验。无完整决策 applicability、live admission 或 scope 时返回 UNKNOWN；B2 投影据此保留 STOP，不自动恢复 role 或推进动作。历史 Reviewer 文件不决定 stage。普通措辞未被 B1 识别时仍返回恢复事实并澄清，不增加 parser。

5.2 开发能力及未完成资格见 [开发说明](../references/aipe-5-2-development.md)。本隔离源码未安装、激活或发布。
