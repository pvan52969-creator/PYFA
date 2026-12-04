# Record Action Visibility & Applicability Integrity（candidate.23）

candidate.22 冻结 Action Target Scope、Trigger Context、Placement 与 UI Region；candidate.23 在其后计算“当前用户对当前记录可见的操作集合”，不改变 Product Action、Effect、Execution Path、Field Authority、Navigation 或 Route。

`CANONICAL_RECORD_ACTION_UNION` 仅表示页面可能支持的 Record Actions。每个 `SINGLE_RECORD` action 必须显式绑定 Role、Permission、Allowed From State、Record Variant、Data Scope、Precondition 与 Record Context；null 不具有 everyone/all/inherit 语义。`result_state` 不得充当 pre-state，free-text state rule、Page Role union、namespace/label-only variant authority 均 fail closed。

`RECORD_ACTION_VISIBILITY_EVALUATOR` 输入 `AIPE_RECORD_ACTION_CONTEXT_V1`、per-action applicability rules 与 canonical union，输出稳定排序的 `visible_action_refs / disabled_action_refs / hidden_action_refs / decision_evidence`。缺 context 返回 `NOT_APPLICABLE / RECORD_CONTEXT_INCOMPLETE`，不得默认 visible。无 Human-confirmed disabled UX 时不适用 action 默认为 hidden。

Renderer 只消费 `RESOLVED_VISIBLE_RECORD_ACTION_SET`，不得直接渲染 flat canonical union。Full Prototype runtime 未来由 `MG-FULL-PROTOTYPE-RECORD-ACTION-VISIBILITY-CONSUMPTION` 对比 expected set 与真实 DOM，不允许 expected 自证 actual。

Machine chain 位于 `MG-HG-Q2-ACTION-PLACEMENT-SEMANTIC-INTEGRITY` 之后：Context → Applicability → Allowed-from-state → Variant → Role/Permission → Data Scope → Visibility Projection → Visible Set → Renderer Binding → `MG-HG-Q2-RECORD-ACTION-VISIBILITY-INTEGRITY` → existing Page Semantic Context。

Stage A 对真实项目严格只读，只检测 readiness。authority 不足时分类 `PRODUCT_ACTION_APPLICABILITY_SEMANTIC_GAP / STATE_VISIBILITY_AUTHORITY_GAP / HUMAN_DECISION_REQUIRED`，不得按 Action ID 或 label 发明业务规则。
