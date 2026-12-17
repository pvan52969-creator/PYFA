# 排课管理 · 菜单需求文档索引（V1）

> 生成日期：2026-12-12 · 版本戳：20261212V1  
> 结构：分组/菜单/菜单20261212V1/菜单20261212V1.{docx,md}  
> Word 版式基线：开课计划20260915V3（A4 横向 · 小五居中表 · 蓝表头）  
> 审阅请以 **docx** 为准；md 仅为对照提纲。  
> **约定**：改 md 正文后须同回合执行 `node scripts/render-md-schedule-prd-docx.mjs <md>` 重渲 docx，不得只更新 md。

| 编号 | 分组 | 菜单 | 英文 | 原型 page | 版本文件夹 |
| --- | --- | --- | --- | --- | --- |
| 00.01 | 操作流程图 | 操作流程图 | Schedule Workflow | `page-schedule-workflow` | 操作流程图20261212V1 |
| 01.01 | 排课基础设置 | 排课模块设置 | Schedule Module Setting | `page-schedule-module-setting` | 排课模块设置20261212V1 |
| 01.02 | 排课基础设置 | 课表节次维护 | Period Maintenance | `page-schedule-period` | 课表节次维护20261212V1 |
| 01.03 | 排课基础设置 | 排课时间设置 | Schedule Time Setting | `page-schedule-time-setting` | 排课时间设置20261212V1 |
| 01.04 | 排课基础设置 | 排课规则设置 | Schedule Rule Setting | `page-schedule-rule-setting` | 排课规则设置20261212V1 |
| 02.01 | 排课表时间 | 按入学批次排 | Schedule by Intake Batch | `page-schedule-time` | 按入学批次排20261212V1 |
| 02.02 | 排课表时间 | 按教师排 | Schedule by Teacher | `page-schedule-teacher` | 按教师排20261212V1 |
| 02.03 | 排课表时间 | 按课程排 | Schedule by Course | `page-schedule-course` | 按课程排20261212V1 |
| 02.04 | 排课表时间 | 联合排课 | Joint Scheduling | `page-schedule-joint` | 联合排课20261212V1 |
| 02.05 | 排课表时间 | 课表冲突查询 | Time Conflict Query | `page-schedule-time-conflict` | 课表冲突查询20261212V1 |
| 03.01 | 排课表教室 | 按时间排 | Schedule Room by Day | `page-schedule-room-week` | 按时间排20261212V1 |
| 03.02 | 排课表教室 | 按场地类型排 | Schedule Room by Venue Type | `page-schedule-room-category` | 按场地类型排20261212V1 |
| 03.03 | 排课表教室 | 场地冲突查询 | Room Conflict Query | `page-schedule-room-conflict` | 场地冲突查询20261212V1 |
| 04.01 | 课表查询 | 课表查询 | Timetable Query | `page-schedule-timetable-query` | 课表查询20261212V1 |
| 04.02 | 课表查询 | 课表密度查询 | Timetable Density Query | `page-schedule-density-query` | 课表密度查询20261212V1 |
| 05.01 | 调课管理 | 教室开放时间设置 | Room Open Hours | `page-adjustment-room-open` | 教室开放时间设置20261212V1 |
| 05.02 | 调课管理 | 调课原因类型 | Adjustment Reason Type | `page-adjustment-reason-type` | 调课原因类型20261212V1 |
| 05.03 | 调课管理 | 调课申请 | Class Adjustment | `page-adjustment-teacher` | 调课申请20261212V1 |
| 05.04 | 调课管理 | 调课申请审批 | Adjustment Approval | `page-adjustment-approval` | 调课申请审批20261212V1 |
| 05.05 | 调课管理 | 调课申请管理 | Adjustment Admin | `page-adjustment-admin` | 调课申请管理20261212V1 |
| 05.06 | 调课管理 | 调课申请记录 | Adjustment Records | `page-adjustment-record` | 调课申请记录20261212V1 |
| 05.07 | 调课管理 | 公假日停课 | Holiday Suspension | `page-adjustment-holiday` | 公假日停课20261217V2（现行；V1 见同目录 公假日停课20261212V1） |
| 05.08 | 调课管理 | 批量调课管理 | Batch Adjustment | `page-adjustment-batch` | 批量调课管理20261212V1 |

## 全局约定

| 文档 | 说明 |
| --- | --- |
| `00_全局约定/列表汇总与排课状态口径.md` | 排课表时间/教室列表「课程数·小组数·已排完·未排完·排课状态/排教室状态」唯一口径；各菜单 PRD 引用，不另写第二套 |
| `00_全局约定/配置联动与约束口径.md` | 互斥/唯一/配置→消费联动/区间衔接/派生展示类规则索引；细则在各菜单 第5章 与字段表 |
| `00_全局约定/冲突与约束总表.md` | 落点冲突硬拦/确认后继续/提示可继续/豁免统一口径；时间·教室·调课引用，不另写第二套 |
| （口径）界面中英并存 | UI 表头/页签可英文；PRD 字段名称中文 + 英文名称对照；见 `配置联动与约束口径.md` §3.0 |

## 联合排课 · 开发对照（易混点）

> **目的**：避免把「联合排课」做成第二套排课详情、误恢复演示版、或与开课「合班」/三个独立列表搞混。  
> **正文 PRD**：`02_排课表时间/04_联合排课/联合排课20261212V1/`  
> **课表怎么排**：以 `02_排课表时间/00_排课表时间详情/` 为准（联合 PRD 附录 D 仅为副本）。

### 1. 它是什么 / 不是什么

| 说法 | 结论 | 开发注意 |
| --- | --- | --- |
| 联合排课 | **正式交付菜单**（索引 02.04） | 侧栏「排课管理 → 排课表时间 → 联合排课」；`data-page="schedule-joint"` |
| 联合排课（演示版本） | **已移除，禁止恢复** | 原 `schedule-joint-demo` / `#page-schedule-joint-demo` / `joint-demo-data.js` 仅备查；不得当生效入口或再挂侧栏 |
| 按入学批次排 / 按教师排 / 按课程排 | **三个独立列表菜单**（02.01～02.03） | 各自有汇总列表 → 再进时间详情；**不是**联合排课的子页 |
| 排课表时间详情 | **共享工作台能力说明**（非侧栏菜单） | 联合工作台交互/冲突/一键导入时间与此对齐；`scheduleDetailPhase === 'time'` |
| 排课表教室详情 | **另一产品面** | 联合以**时间侧**为主；勿把教室锁定/待定/撤回、`#schedule-room-grid-context-menu` 写进联合或时间详情 |
| 开课管理「合班 / 分班 / 合分班」 | **开课计划业务**，不是排课菜单 | 勿与「联合排课」混名；联合是多对象协同**排时间**入口 |

### 2. 原型锚点（只认这些）

| 角色 | 原型 ID / 符号 | 说明 |
| --- | --- | --- |
| 侧栏入口 | `nav` → `data-page="schedule-joint"`，`launchScheduleJointTab` | **每次**点击先弹模式窗，不直接进空壳页 |
| 模式弹窗 | `#modal-schedule-joint-mode` | 必选：学年学期 + 对象类型三选一（入学批次 / 教师 / 课程） |
| 弹窗学期 | `#schedule-joint-mode-term` | 默认优先《排课时间设置》「是否默认查询学期=是」；与页内学期同步（联合 PRD 规则007） |
| 工作台壳 | `#page-schedule-joint` | 初始多为空壳；由脚本从 `#page-schedule-time-detail` **克隆后补丁**填入 |
| 对象类型确认 | `confirmScheduleJointModeChoice('batch'\|'teacher'\|'course')` | 写入类型后再打开工作台；进入后仅可选该类型下对象（规则005） |
| 演示版（禁用） | 已注释的 `schedule-joint-demo` / `#page-schedule-joint-demo` | 见 index 注释；不得重新启用 |

### 3. 与三个列表菜单的关系（怎么选型）

| 场景 | 用哪个入口 |
| --- | --- |
| 只按学院/专业/入学批次汇总查、再进详情排 | **按入学批次排**（`page-schedule-time`） |
| 只按教师维度汇总查、再进详情排 | **按教师排** |
| 只按课程维度汇总查、再进详情排 | **按课程排** |
| 同一学期下要在「批次 / 教师 / 课程」间切换对象类型、协同多对象排时间 | **联合排课**（先弹窗选类型，进联合工作台） |
| 公共选修等无固定批次 | 按入学批次排副文案提示：请用按教师 / 按课程 / **联合排课** |

**禁止**：把三个列表页做成联合的 Tab 壳却不经过 `#modal-schedule-joint-mode`；或反过来在联合里再造一套与时间详情不一致的课表交互。

### 4. 工作台实现约束（clone / 补丁）

1. **克隆源**：时间详情 `#page-schedule-time-detail`（`scheduleDetailPhase === 'time'`），**不是**教室详情。  
2. **补丁**：联合页可去掉预重修等入口；以脚本补丁为准，**不要**为迁就联合去改时间模板「顺便」带进教室 clone。  
3. **时间 / 教室独立**：遵守仓库规则 `schedule-time-room-independence`——联合需求只动联合/时间侧路径时，禁止改教室侧菜单与交互。  
4. **完成口径**：左侧全部/未排完/已排完 = 时间详情同一套（学时单元是否排满），见 `00_全局约定/列表汇总与排课状态口径.md`。  
5. **冲突 / 一键导入时间**：同时间详情 + `00_全局约定/冲突与约束总表.md`；一键导入场地属教室详情口径，联合以时间侧为主。

### 5. 文档怎么改才不会偏

| 要改的内容 | 改哪里 | 不要只改 |
| --- | --- | --- |
| 模式弹窗字段、对象类型、入口学期默认 | `04_联合排课/…/联合排课20261212V1.md` | 三个列表 PRD 的入口表（可交叉引用） |
| 课表格交互、右键、冲突、一键导入时间 | `00_排课表时间详情/…` 正式说明 | 联合附录 D 副本（改副本会对不齐） |
| 列表汇总状态口径 | `00_全局约定/列表汇总与排课状态口径.md` | 各菜单各自发明第二套 |
| 演示版是否还在 | 本 README「本轮不生成」+ 联合 PRD 规则001 | 重新加侧栏演示入口 |

### 6. 验收自检（开发 / 联调）

- [ ] 侧栏只有「联合排课」，**没有**「联合排课（演示版本）」  
- [ ] 点联合排课 → 必出 `#modal-schedule-joint-mode` → 选学期 + 类型后才进 `#page-schedule-joint`  
- [ ] 工作台课表行为与时间详情一致（非另一套；非教室侧）  
- [ ] 取消/关弹窗不进入工作台  
- [ ] 未把开课「合班」文案/流程接到本菜单  

## 本轮不生成

- 侧栏已隐藏/移除：场地区间控制、**联合排课（演示版本）**、排课表教室·按课程排、自动排课表教室组、学期安排导出  
  - 注意：**正式「联合排课」在交付范围内**（上表 02.04）；仅演示版移除  
- 本期不做：自动排课规则、自动排课（本期不交付）

## 重新生成

```bash
node scripts/generate-schedule-menu-prds.mjs
```
