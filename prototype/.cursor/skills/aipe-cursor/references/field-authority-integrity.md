# Page Field Authority & Responsibility Integrity（candidate.20）

## Authority chain

`Business Field Model → Field Source Authority → Maintenance Responsibility → Visibility Authority → Write Authority → Page Field Usage → Page Projection` 是 HG-Q2 的强制字段权威链。Business Field Model 继续拥有字段名称、业务含义、类型和 Business Object binding；candidate.20 只增加 authority、responsibility、usage 与 consistency layers，Field Semantic Delta 必须为 0。

Source System 与 Experience Application 是不同维度。学校主数据、数据中台、OA 或第三方系统可以是 Source System；`application_ref` 只能引用 `AIPE_APPLICATION_TOPOLOGY_V1` 中的 canonical Experience Application。后端持久化或数据库存储不是业务维护责任。

无显式 Write Authority 时字段默认只读。Write Authority 必须同时匹配 Field、Application、Role、State 与 Page；`UPSTREAM_MASTER_DATA`、`SYSTEM_GENERATED`、`DERIVED` 和 `AGGREGATED` 默认禁止页面直接编辑，只有具有来源证据的 explicit override authority 才能例外。

Query/Filter 输入不修改业务字段，因此不要求 Field Write Authority。List/Card/Summary/Status/Context 默认只读。Form 或 Carrier editable group 必须通过 Write Authority；Reviewer 读取 Applicant Evidence 不得被解释为 Reviewer 可覆盖 Evidence。

## Reuse and grouping

`AIPE_CROSS_SURFACE_DATA_RESPONSIBILITY_V1` 继续作为 Business Object 级 producer/maintainer/reviewer evidence，candidate.20 从中恢复字段级候选，不创建第二套对象责任模型。candidate.17 的 Query/Result/List/Detail/Form projections 与 candidate.16 Carrier field groups 是 Page Field Usage 的唯一投影输入，不维护平行字段列表。

同源、同责任字段可使用 `AIPE_FIELD_AUTHORITY_GROUP_V1` 聚合，但每个 Field 必须可追踪到 group；单 Field exception 必须携带独立 authority refs。无法唯一推导时按 Business Object 或 Field Domain 聚合为 Human Decision，禁止按字段名或 Application 名称猜测。

## Machine gates

- `MG-FIELD-SOURCE-AUTHORITY-COMPLETENESS`
- `MG-FIELD-MAINTENANCE-RESPONSIBILITY-INTEGRITY`
- `MG-FIELD-WRITE-AUTHORITY-INTEGRITY`
- `MG-PAGE-FIELD-USAGE-INTEGRITY`
- `MG-PAGE-FIELD-COMPLETENESS`
- `MG-PAGE-FIELD-READONLY-INTEGRITY`
- `MG-CROSS-APPLICATION-FIELD-WRITE-CONFLICT`
- `MG-FIELD-CONSISTENCY-INTEGRITY`
- `MG-HG-Q2-FIELD-AUTHORITY-AND-USAGE-INTEGRITY`

最后一个 gate 聚合前八项，缺失或任一非 PASS 均 fail closed。字段 authority unresolved 时 HG-Q2 不得 ACCEPT；Accepted HG-Q2 后字段 Source、Owner、Visibility、Write 或 Page Usage hash 变化会 invalidate downstream prototype，但只有 Product/Field semantics 变化才回到 HG-Q1。

## Applicability

Field Source/Maintenance 是 Product/Field-scoped，即使没有 UI 仍可适用。Page Field Usage 是 Application/Page-scoped；无 UI Page 时必须显式 `NOT_APPLICABLE`，不得 empty PASS。不存在实际 usage 的 Application×Role cell 不生成虚假 HIDDEN entry。

## candidate.21 downstream dependency

Field Write Authority 是 Task/Action Executability 的上游权威，不能因 Task=EDIT 或 Action label=维护而回填。合法 Write Authority 还必须能经 Page Form、Carrier 或 Action Path 触达；否则 `MG-FIELD-WRITE-AUTHORITY-REACHABILITY` 失败。State/Relationship mutation 不要求伪造普通 editable field。
