# Page Experience Semantic Coherence（candidate.18）

candidate.17 回答“Canonical Page Experience 是否存在”；candidate.18 进一步回答“该 Page Experience 的任务、角色、页面类型、动作、可编辑范围、状态、数据范围与 Role Variant 是否内部自洽”。Completeness 与 Semantic Correctness 是两个独立条件，HG-Q2 只有在两者都 PASS 时才具备 ACCEPT readiness。

`PRIMARY_USER_TASK` 使用结构化 authority：`task_id / actor_role_refs / primary_task_type / secondary_task_types / target_object_refs / expected_outcome / interaction_mode / mutability / authority_refs`。`task_goal` 是由结构语义派生的人类投影，不是唯一机器 authority。推导优先级沿用现有框架：Human Decision > Human-confirmed IA/Page Intent > Journey > Role + Action + Page Interaction > Feature/Object > Safe Inference。Materially different interpretation 必须聚合为 `HUMAN_DECISION_REQUIRED`。

页面身份使用 `PAGE_SEMANTIC_KEY = application::page_ref`。Route 只是 location，禁止以 pathname 作为唯一 derivation key。同 pathname 跨 Portal/Admin 合法，但 page_ref、experience_ref、task、role variants、archetype 与 action projection 必须隔离。

Role Variant 是 canonical object。Machine ID 优先消费 Role Canonical ID；否则对 NFKC-normalized literal role 生成稳定安全的 hash-backed ID。`_ / role / variant / 1 / 2`、重复 ID、非 applicable role、非显式共享的 projection collision 全部 fail closed。Human View 继续展示 literal role label。

Machine Gate 独立交叉比对 Task、Role、Archetype、Action Placement、Editable Scope 与 Carrier，不允许 expected 值自证。结构冲突是 HARD FAIL；低置信度文案风格才可 WARN。Semantic invalid baseline 不得进入 HG-Q2 ACCEPT，也不得成为 Full Prototype Runtime Consumption 输入。

Legacy candidate.17 的历史 PASS evidence 不删除。若迁移后发现 `PAGE_EXPERIENCE_ROLE_PROJECTION_DEFECT`，追加 remediation/supersession evidence，reopen HG-Q2 revision、invalidate Full Prototype，不重开 HG-Q1，四类 Product/Navigation/Route/Field Semantic Delta 均保持 0。
