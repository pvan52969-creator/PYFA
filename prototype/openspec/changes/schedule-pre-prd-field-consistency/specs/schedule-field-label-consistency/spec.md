# Spec Delta

## Purpose

保证排课侧栏在出 PRD 前，列表表头、筛选栏与增改弹窗对同一业务字段使用一致的名称与合适的控件类型，避免把演示多选当成生产检索形态。

## ADDED Requirements

### Requirement: Period type label matches list and filter

课表节次维护增改弹窗与页面说明中，表示早班/晚班分类的字段 MUST 使用「节次类型」，与列表表头及筛选栏一致。该字段 MUST 继续以枚举选择呈现（早班授课 / 晚班授课 / 空），不得改成自由文本。

#### Scenario: Open period create modal

- **WHEN** 用户在课表节次维护打开新增或修改弹窗
- **THEN** 对应字段标签显示为「节次类型」而非「节次备注」

#### Scenario: Filter still uses period type

- **WHEN** 用户在课表节次维护筛选栏查看该字段
- **THEN** 标签仍为「节次类型」，且选项语义与弹窗枚举一致

### Requirement: Density identity filters are text search

课表密度查询（学生 / 教师 Tab）中，用于按人定位的身份字段（学生学号、学生姓名、教师工号、教师姓名）MUST 使用文本输入做包含/精确检索，不得以全量人员名单多选下拉作为唯一形态。学期、周次、专业、批次、性别、学院等维度筛选可继续使用多选。

#### Scenario: Student density identity fields

- **WHEN** 用户打开课表密度查询 · 学生课表密度并展开筛选
- **THEN** 「学生学号」「学生姓名」为文本输入框，占位提示输入检索

#### Scenario: Teacher density identity fields

- **WHEN** 用户打开课表密度查询 · 教师课表密度
- **THEN** 「教师工号」「教师姓名」为文本输入框，占位提示输入检索

#### Scenario: Align with adjustment density drawer

- **WHEN** 用户对比调课申请内的学生课表密度抽屉 `#modal-adjustment-density`
- **THEN** 抽屉内学号/姓名/工号/姓名同样为文本输入；密度查询页身份检索形态与之对齐

### Requirement: Teacher arrange staff-id label matches list

按教师排列表筛选项中表示工号的字段 MUST 使用「教师工号」，与列表表头「教师工号」一致。

#### Scenario: Teacher list filter label

- **WHEN** 用户查看按教师排查询区工号筛选项
- **THEN** 标签为「教师工号」而非「教工号」
