> 适用范围：历史 M1/旧生命周期说明。当前 M2 六 Gate、Q4 Canonicalization 与动态驾驶权以 [M2 当前政策](m2-progression-policy.md) 为准；本说明不提供 Q3-final 生产兼容通道。

# Human Gate Projector Generalization（candidate.26）

candidate.26 将 Human Gate 的权威链路固化为：Canonical Machine Truth → Source Registry → Gate-specific Source Contract → Gate Projector → Human Review Model → zh-CN Language Projection → Human Surface。投影不得反向修改 machine truth。

五个 Gate 使用独立 Source Contract 和正文语义。HG-Q1 聚焦产品目标与范围；HG-Q2 聚焦应用、角色权限、导航页面、字段责任、生命周期与动态操作；HG-Q3 聚焦实际完整原型；HG-D1 聚焦工程方案与授权；HG-D2 聚焦构建、验证与交付。

Application、Human-facing Role、Navigation 与 Page 均支持 0..N。Application 名称来自 canonical human name；`application_ref` 仅用于追溯。相同 path 可在不同 Application 中存在，页面语义身份不使用 pathname。

缺少 required source 时返回 `HUMAN_REVIEW_PROJECTION_SOURCE_GAP`，明确 missing source、affected section 和 gate impact，不使用项目常识补全。Reference 由 framework 统一放在决定入口之后。

默认 Human locale 为 zh-CN。Machine enum、schema、hash 和 ref 保持 canonical English；中文只存在于 phrase/terminology catalog 和 projection layer。Decision Card、Decision Package、Checklist、Waiting/Blocker、Stage Summary 与决定解释统一消费 Human Review Model 或同一 Language Policy。

Package manifest 只描述 immutable package provenance。FORMALLY_INSTALLED 必须来自外部 installation receipt；当前 Host 是否激活由 loaded version/tree SHA 决定。Dark staged package 不等于正式安装。
