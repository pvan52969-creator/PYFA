# Spec Delta

## Purpose

Defines the simplified bulk classroom swap drawer: pick a source room first, constrain by date/time range, review matching sessions, then assign one target room for the selected hits.

## ADDED Requirements

### Requirement: Room-first section order
批量调教室抽屉 MUST 按「教室信息 → 命中课堂 → 目标教室 → 调课原因」分区展示，且源教室控件位于时间范围与节次筛选之前。

#### Scenario: Open drawer shows room before range
- **WHEN** 用户打开批量调教室抽屉
- **THEN** 首屏可见「源教室」选择入口，且分区标题至少包含教室信息、命中课堂、目标教室、调课原因（或等价中文栏目名）

### Requirement: Source room gates the rest
系统 MUST 在未选择源教室时，不要求用户先完成源节次多选；时间范围与命中列表处于锁定或不可用态，并提示先选源教室。

#### Scenario: No source room yet
- **WHEN** 源教室为空
- **THEN** 命中课堂表不展示可提交明细（可为空态文案），且不能把目标教室写入任何命中行

#### Scenario: Source room selected
- **WHEN** 用户选定源教室并补齐有效时间范围
- **THEN** 系统列出该教室在范围内的课堂命中（自动刷新或提供单一明确刷新动作），默认勾选全部可见命中

### Requirement: Period filter defaults to all
源节次默认 MUST 为「范围内全部节次」。多选节次网格若保留，MUST 默认收起，仅在用户展开「筛选节次」（或等价）后出现。

#### Scenario: Default range includes all periods
- **WHEN** 用户只选了源教室与起止日期、未展开节次筛选
- **THEN** 命中集合包含该教室该日期范围内全部已排节次，不等同于「必须先勾若干节次才生成」

### Requirement: Simplified hit table
命中课堂表 MUST 展示足以核对换教室的列：课号、课程班、课程组、教师、日期、节次、原教室、冲突（若有）。MUST NOT 在首要列中要求「调整后教师」作为本场景必填信息。

#### Scenario: Hit row reflects source venue
- **WHEN** 命中列表已生成
- **THEN** 每行原教室等于所选源教室（或与源教室匹配的规范化名称），并可选勾选是否纳入本次提交

### Requirement: Single target venue for selected hits
用户选定目标教室后，系统 MUST 将目标教室统一应用到当前勾选的命中行；提交前 MUST 校验至少一行勾选且目标教室非空且不等于源教室。

#### Scenario: Apply target venue
- **WHEN** 用户选择目标教室且已有勾选命中
- **THEN** 勾选行的目标场地显示为该目标教室

#### Scenario: Same room rejected
- **WHEN** 目标教室与源教室相同
- **THEN** 系统阻止提交并提示需选择不同教室

### Requirement: Quiet chrome for room swap
批量调教室首屏 MUST NOT 并列展示「调教师」「导出冲突信息」作为主操作。生成/清空类按钮若保留，不得超过一个主刷新动作加必要的次要清空；冲突信息以行内或提交时提示为主。

#### Scenario: Toolbar is lean
- **WHEN** 用户查看命中课堂工具区
- **THEN** 看不到「调教师」主按钮；主要动作围绕刷新/核对命中与选择目标教室

### Requirement: Chinese field labels
批量调教室面向操作者的字段标签 MUST 使用中文（如源教室、时间范围、目标教室），MUST NOT 以 Source Date / Source Venue / Target Venue 作为唯一可见标签。

#### Scenario: Labels readable in Chinese
- **WHEN** 用户打开批量调教室抽屉
- **THEN** 源教室、时间范围、目标教室等关键标签以中文呈现
