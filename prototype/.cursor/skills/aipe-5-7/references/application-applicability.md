# Application Applicability（candidate.19）

`Application Topology + AIPE_APPLICATION_APPLICABILITY_POLICY_V1` 确定 Node、Contract、Gate、Artifact 对每个 Application 是 `REQUIRED / OPTIONAL / NOT_APPLICABLE`。调用参数只保留为 legacy adapter，不是 authority；与 topology 冲突且没有 override authority 时 fail closed。

Non-UI Application 的 Navigation、Page/Section/Special/List Experience、Prototype、Responsive UI、UI Renderer、Browser DOM validation 默认 N/A。UI Application 仍按显式 surface capability 决定 Navigation、Page Experience、Prototype、Responsive；单页、嵌入和独立工具可明确 Navigation N/A。

每个 N/A 必须生成 `AIPE_APPLICATION_APPLICABILITY_DECISION_V1`，记录 application、target、reason、policy/topology authority 与 topology hash。全部 Application 都 N/A 时 aggregate 结果是 `NOT_APPLICABLE`，不是空输入 PASS。Graph 自动路由到下一个 applicable node，Human 不承担跳转。

Product-scoped node 只执行一次。Application-scoped node按 selector 展开到 N 个 applicable Applications，结果保留 per-application evidence 并聚合；任一 REQUIRED Application FAIL 则 aggregate FAIL。
