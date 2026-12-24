# Action Placement Semantic Integrity

candidate.22 消费 candidate.21 的 Action Effect Authority、Execution Path 与 Task Executability，判断 Human-facing Action 的 Target Scope、Trigger Context、UI Scope 与 UI Region。它不改变 Product Action、Effect、Field/State/Relationship Authority。

Target Scope 使用 `PAGE / SINGLE_RECORD / MULTI_RECORD / CURRENT_OBJECT / FORM / SESSION / GLOBAL / NO_RECORD_CONTEXT`。`list_record_action` 是 Target Scope 与 canonical List Experience 的派生调试字段，不是第二套 authority。

Query/Filter/Reset 必须位于 Query Area；Import/Export/Create 分别要求对应 Effect；Single-record list action 必须具有 record identity 并进入 Table Operation Column 或等价 Item Action Region；Batch 必须具有 selected record set；Form 与 Special Page 禁止 current-row context 泄漏；System-only/No-direct-UI 不得可见。

Placement 的 authority precedence 继承现有 AIPE authority framework。数组位置、Action index、Feature order、Generic sequence mapping、Human label-only 与当前 frontend 位置均禁止作为 authority。多个合法 placement 无法唯一判断时按 Page/Action Pattern 聚合为 Human Decision。

Machine chain 位于 `MG-HG-Q2-TASK-ACTION-EXECUTABILITY-INTEGRITY` 之后：Target Scope Derivation/Validation → Trigger Context Derivation/Validation → Placement Semantic Derivation → UI Region → List Single-record → Operation Column Recalculation → `MG-HG-Q2-ACTION-PLACEMENT-SEMANTIC-INTEGRITY`。

Registry V5 保持可读兼容；未来 renderer 消费 Placement、UI Region 与 Target Scope。本轮 Stage A 只读审计真实项目，不更新 Registry、HG-Q2 或 frontend。
