# Page Action Binding & Navigation Role Integrity

candidate.30 在 candidate.29 与 Semantic Support 已稳定“Action 是什么”之后，独立判断该行为应由哪个 Page/UI carrier 承载，以及对应 Navigation 对哪些 Human roles 可发现。

## Binding authority

有效绑定必须同时得到 L0/L1 authority-safe business semantic、Page Task、candidate.22 Placement、candidate.23 Applicability、Role/Permission/Data Scope、UI carrier requirement 与 Application context 支持。Feature、Business Object、route、label、machine enum 或 broad role union 均不能单独建立绑定。

现有 candidate.21 binding 仅是被审计对象。独立期望集从上述 authorities 重建，producer 与第二验证器使用不同的比较路径；proposed baseline 只写入 Stage A evidence。

## Navigation roles

Role collection 只接受 canonical collection shape 或显式支持的 JSON array serialization。字符串不能按字符、下划线、连字符或 camel case 猜测拆分。显示名必须通过当前 Page role variant 显式映射到 canonical role ID；未知角色 fail closed。

Navigation visibility 从 Application audience 与 Page role/capability 派生，不反向修改 Product Permission。空集合不自动表示 public，`PUBLIC_VISITOR` 也不是通配符。

## Stage boundary

Stage A 只允许发现、验证、提出修正、反事实测试、Real Canary read-only replay、证据与 Dark Candidate 打包。不得修改 Real Canary、candidate.21–23、Navigation canonical assets、Human View、HG-Q2、Runtime、Prototype 或应用源码，也不得执行 candidate.31。
