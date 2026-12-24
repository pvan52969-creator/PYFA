# M2 R4 Holistic Product Critic

R4 回答“完整 Product Candidate 是否整体合理”，而不是 R2 的“事实是否合法”。Critic 必须读取 Goal、Scope、Accepted Intent/Decisions、相关 Authority Snapshot、Candidate、lineage、maturity 与 capability context，并在产生局部 Finding 前构建 Whole Product Model。

Finding 使用 `AIPE_M2_PRODUCT_CRITIC_FINDING_V1`，属于 `REVIEW_FINDING_NON_AUTHORITATIVE`。每条 Finding 同时引用 Goal/Intent evidence 与 Candidate element evidence，记录产品影响、用户影响、简洁可审计 reasoning、建议方向、产品 severity 和 confidence。Recommendation 不会成为 Accepted Decision 或 Product fact。

Critic 可理解 Authority 约束，但 Authority 不是产品质量模板。Expected Page/Action Set、placement/carrier expectation、fixed wording、Applicable-as-Must-Display 与 Available-Field-as-Should-Render 均禁止成为 Finding truth。

Critic Host 负责基于原则的 Agent reasoning。确定性 Runtime 仅验证 schema、Candidate binding、evidence refs、hash、receipt、provenance、Candidate immutability 与 write scope。Finding Store 独立于 Candidate Repository；R4 不含 Reviser、Finding-to-Delta、Commit、R5 或 R6。
