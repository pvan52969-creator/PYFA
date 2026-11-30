# Spec Delta

## Purpose

Defines Pending Replacement（待补课）列表上补课申请 Status 展示、默认显隐与再次 Apply 的生命周期规则，使文案与教师端申请单状态一致，并禁止误用 Pending。

## ADDED Requirements

### Requirement: Pending list MUST NOT show Pending status label

Pending Replacement 列表的 Status 列 MUST NOT 显示文案 `Pending`。尚未发起补课、或最新补课单为已撤销时，Status MUST 显示为 `—`（或等价空态），表示课堂仍待申请补回。

#### Scenario: Open cancel class without makeup

- **WHEN** 某已通过停课课堂没有任何关联补课申请
- **THEN** 该行出现在待申请列表，且 Status 为 `—`（不得为 Pending）

#### Scenario: Makeup cancelled returns to open label

- **WHEN** 该课堂最新关联补课申请状态为 Cancelled（教师撤销）
- **THEN** Status 显示为 `—`，且该行可再次出现在待申请列表

### Requirement: Submitted makeup shows In Progress and hides from default pending list

教师提交补课后，关联 Status MUST 与 New Application 一致显示 `In Progress`；默认待申请列表 MUST 暂时不展示该课堂。

#### Scenario: Submit makeup application

- **WHEN** 教师对某待补课堂提交补课申请且申请处于 In Progress（pending/reviewing）
- **THEN** 默认 Pending Replacement 列表不再显示该课堂；若按 Status=In Progress 筛选则可查出，且 Status 文案为 `In Progress`

### Requirement: Update Required temporarily hides from pending list

补课申请为 Update Required（退回修改）时，该课堂 MUST 从默认待申请列表短暂消失；教师 MUST 在申请列表侧处理，不得在 Pending 列表直接 Apply 同一占用态课堂。

#### Scenario: Makeup returned for update

- **WHEN** 关联补课申请状态为 Update Required
- **THEN** 默认待申请列表隐藏该课堂，且 Apply 勾选该课堂 MUST 被拦截

### Requirement: Approved permanently removes class from pending list

仅当存在关联补课申请为 Approved 时，该课堂 MUST 从待申请列表永久消除（表示已补回）。

#### Scenario: Makeup approved

- **WHEN** 关联补课申请状态为 Approved
- **THEN** 默认待申请列表不显示该课堂；即使教师无法再对该课堂发起新的补课占用

### Requirement: Rejected and Cancelled allow re-Apply

不通过（Rejected）与撤销（Cancelled）后，该课堂 MUST 重新出现在默认待申请列表，并允许再次 Apply。

#### Scenario: Makeup rejected then re-apply

- **WHEN** 最新关联补课申请为 Rejected，且不存在 In Progress / Approved / Update Required 占用
- **THEN** 该行出现在待申请列表，Status 展示 Rejected（或产品统一的不通过英译文案），且教师可再次 Apply

#### Scenario: Makeup cancelled then re-apply

- **WHEN** 教师撤销补课申请后无其它占用态补课单
- **THEN** 该行出现在待申请列表，Status 为 `—`，且教师可再次 Apply

### Requirement: Status filter options align with lifecycle labels

Pending Replacement 的 Status 筛选项 MUST 与上述展示文案对齐，MUST NOT 提供名为 Pending 的选项；可申请空态可用「可申请」等标签对应内部 open 语义。

#### Scenario: Filter by In Progress

- **WHEN** 用户选择 Status = In Progress 并查询
- **THEN** 列表仅包含关联补课为 In Progress 的课堂行

### Requirement: Pending list is term-scoped submitted cancels only

Pending Replacement 列表 MUST 仅包含已提交且已通过的停课课堂，且 MUST 严格限定为当前 Academic Session 下拉所选学期；停课单缺少学期或学期与所选不一致时 MUST NOT 出现在列表中。

#### Scenario: Filter by selected Academic Session

- **WHEN** Academic Session 选为某一学期（例如 `2026/02`）并展示/查询列表
- **THEN** 列表中每一行对应停课单的学期均等于该选中值，且不得出现其它学期或无学期的停课课堂

#### Scenario: Cancel without term excluded

- **WHEN** 某已通过停课单未写入学期字段
- **THEN** 该单下课堂不出现在 Pending Replacement 列表中
