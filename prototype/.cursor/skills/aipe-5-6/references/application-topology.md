# Application Topology（candidate.19）

`AIPE_APPLICATION_TOPOLOGY_V1` 是 Product 的 canonical Application architecture authority。Application 表示当前产品的独立工程或运行边界，不表示服务器、Kubernetes 或部署拓扑，也不表示外部 Source System。

Machine identity 只能使用稳定、project-scoped unique 的 `application_ref`。`project_path`、pathname 和数组位置只是 binding/location，不能成为 identity。Topology 使用 `applications[]`，支持 1..N Applications、0..N Frontend、0..N Backend API、Worker、Batch、Integration 与 Other Runtime；不得预置 Portal/Admin slot，也不得为通过 Gate 合成 Frontend 或 Backend。

`application_type` 与 Audience/Role 分离。Portal、Admin 可作为 Human Name 或历史 project path，但不是 Application Type。UI Application 的 `allowed_role_refs` 必须引用既有 Product Role；Non-UI Application 可以没有 Human Role。

Legacy Recovery 只能依据 Human-confirmed structure、engineering baseline、explicit manifest、canonical routes/pages/project refs 与 safe repository evidence。唯一且高置信度时 AUTO_PROMOTE；否则一次聚合 `HUMAN_DECISION_REQUIRED`。目录名字不能推导业务 Audience 或 Role。

Topology freeze 生成 `topology_hash`。Application 增删、type/ui_surface/project binding 改变时只 invalidates 受影响 Application 的 Navigation、Page Experience、Prototype 与 Engineering Handoff；Product semantics 不做全局无条件失效。
