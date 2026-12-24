Document status: COMPATIBILITY_REFERENCE_WITH_CURRENT_SCOPE
Skill version: 5.3.0

# AIPE 5.3 本机原生Skill与历史生命周期

本轮仅整理5.3.0本机正式版隔离候选，不安装、加载或发布。未来本机原生Skill安装／发布需独立授权、精确候选清单及对应验收；不要求运行下列Formal打包、资格或激活流程，也不声称取得这些资格。保留的5.2 profile和旧包声明不是5.3当前绑定。 本制品不改变历史资格；安装、加载及发布状态以制品外对应记录为准。当前日常方式见[用户指南](user.md)及[轻量边界](../references/lightweight-formal-boundary.md)。

## 继承的5.2兼容说明原文

以下到文件末尾为5.2历史原文，保留其当时的CURRENT、版本、已通过或未安装表述；不据此推定5.3已通过资格或将其用作轻量路径前置。

Document status: CURRENT
Skill version: 5.2.0-dev.1

# Skill 生命周期与包

这是已有 owner 的旅程映射，不是新状态机。B3 包为 Producer candidate，不等于 released 或 approved installation。

| 操作 | owner / 输入与完成依据 | 边界 |
|---|---|---|
| plan | Human scope + current planning artifacts / planning exit | 不授权安装 |
| build | 原 Producer + 隔离 successor + delta / Candidate identity | 不代表 independent PASS |
| validate | 原 B1/B2/E2 evidence + affected tests + 独立审查要求 | 局部 PASS 不等于 release |
| package | packaging.identity + distribution / 明确文件集合、版本、manifest、实际 tar bytes | 写包不激活；包 receipt 只是可核验观察 |
| install | 现有 Codex installer 本地 _validate_skill/_copy_skill / 精确解包目录、目标、安装后 inventory | 当前只验证 ISOLATED_TEST_ONLY；不执行 GitHub transport、live skills 或旧 AIPE 历史资格脚本 |
| activate | 原 governance.runtime_activation prepare/activate/resolve / installed tree、qualification linkage、private registry | 本轮 private-test only；原 low-level 绑定不代表全局 qualification 或 Human Gate |
| release | 原 exact-package release task / 独立裁决、相关验证、包与必要安装证据、Human 明确授权 | B3 只描述，不发布；不得用旧 5.0 release record 批准新包 |
| upgrade | 旧安装 identity + 新包 + B2 grammar/兼容契约对照 + 原 prepare/activate/rollback | 保留 previous binding/旧 tree；拒绝不兼容；不实现历史 state migration |

Freeze 是另行授权的末端记录，release≠Freeze。旧安装/receipt 不能重写；旧 `$aipe-5-0` 仍是旧入口，新 `aipe-5-2` 仅为明确的目标 Skill ID，不做静默 alias 或 Current 替换。

包结构由 [product map](../manifests/aipe-product.json) 定义：REQUIRED 为主 SKILL、agents、runtime scripts、原 contracts/policies/graphs/compatibility、references、templates/tools、五份当前 docs、profiles 和七例；tests 是 OPTIONAL（本轮验证包包含）。源码 archive 和三份旧候选 manifests 为 HISTORICAL / NOT SHIPPED。不能把整个项目仓库装成 Skill。

`distribution.build_package(root, output)` 输出必须在 Candidate 外；生成成员哈希与 package bytes identity。sidecar receipt 不放入自身哈希循环。安装前 `verify_package` 验证 bytes 和成员；解包后再次检查 product/docs profile，再调用现有 installer 本地 API。安装后比较逐文件清单并用 fresh subprocess 验证模块来自实际 target，才记录隔离安装观察。

本轮不提供 live install convenience command。现有 tool 的本地 API 可用性在实际 5.1 包上重新验证；不修改其代码，不替换 qualification predicate，不把复制成功当正式 native qualification。

隔离激活从临时 installed tree 使用原 prepare/activate/resolve。测试 qualification hash 绑定实际隔离验证证据且明确是 synthetic；不是 production qualification。升级测试保留 old identity、source lineage、previous/new binding，并验证不兼容拒绝、准备失败和 rollback。实际 loaded 模块 root 与 binding target 分别读取；只安装文件不能写“session 已加载”。

四类 [artifact profiles](../manifests/aipe-profiles.json) 分别指定 owner/source/identity/version/freshness/正反例。Docs-only 无 runtime activation，可说明 N/A；包内 docs 改变 package identity。未执行或未知不写 N/A，混合包采用所有适用要求，不能降资格。

## Corrective 01：四 profile 是必要资格

metadata 校验四类非空 typed profile、当前 Skill/docs/required set 与实际 payload identity。payload 使用原 packaging.identity，排除 profile 自身及明确不分发的历史文件，不冒充完整 Candidate hash。build_package 另要求 qualification：当前完整 candidate_identity、source_lineage、原 baseline_review_ref、validation_linkage 与真实 B2 request/provider/declaration。缺失、不匹配或原 preflight 拒绝均不写包。profile errors 提供 profile/field/expected/actual/source/remedy。

baseline review 只说明 lineage；本候选仍是 PRODUCER_CANDIDATE_NOT_INDEPENDENT_PASS，validation_linkage 显式 NOT_EVALUATED_FOR_RELEASE。ELIGIBLE 仅表示包结构/profile/兼容关系合格，不能批准 release。Fixture/Runner profile 绑定当前包内 B2 合成 runner 与其 fixture/grammar/expected contract；不是任意 runtime fixture 的通用资格。排除该 runner 的包不可声称该 profile 合格。

5.2 开发能力及未完成资格见 [开发说明](../references/aipe-5-2-development.md)。本隔离源码未安装、激活或发布。
