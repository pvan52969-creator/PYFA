# Design

## Context

See proposal.md — Why。Human 确认范围 = **选项 2：全部菜单按原型完整回写，不遗漏**。「薄」= 原型内容少时文档可短，≠ 允许少记。

现行：仅「排课时间设置」有较深 sync md；其余 22 个 md 为提纲，docx 为 `generate-schedule-menu-prds.mjs` + `schedule-prd-menus.mjs` 摘要。docx 版式基线：`开课计划20260915V3-样式基线.docx`；单菜单重渲：`scripts/render-md-schedule-prd-docx.mjs`。

## Goals / Non-Goals

**Goals:**

- 23 个菜单均达到：命名跟原型、查询/列表/表单/按钮写全、md 可 diff、docx 基线版式。
- 先修排课时间设置已点名问题，再按分组补齐其余菜单。
- 同一验收标准；允许分批提交，但最终不得遗漏菜单。

**Non-Goals:**

- 不升 V1；不重开产品待议；不写 V0 修订记录。
- 不改排时间/排教室独立性交互与冲突算法。
- 不整包运行 `generate-schedule-menu-prds.mjs`（会 rm 输出目录）。
- 不把代码内部标识强行中文化。

## Decisions

1. **回写工作流（每菜单）**  
   打开原型 `#page-*` → 摘 Tab/查询/表头/工具栏/弹窗 label → 写/扩 md（结构对齐排课时间设置 sync 体例：0～7 及必要附录）→ `render-md-schedule-prd-docx.mjs` 出 docx → 抽字抽查。  
   备选：只改 docx — 否决，失去 md 对照。  
   备选：改 MENUS 数据再整包生成 — 否决，冲掉已 sync 与版式外正文。

2. **「薄」的判定**  
   仅当原型确实无列表/无表单时，可写「本页无独立列表/表单」并写明可见内容（如流程图）。若原型有表，必须列表字段全记。

3. **分批顺序（实现时）**  
   ① 排课时间设置（已反馈）→ ② 01 基础设置其余 → ③ 02 排课表时间 → ④ 04 排课表教室 → ⑤ 05 课表查询 → ⑥ 06 调课管理 → ⑦ 00 操作流程图。每批同一完整度门禁。

4. **生成器数据**  
   `schedule-prd-menus.mjs` 仅作历史字段线索，真源永远是现行原型 DOM；发现生成器简称可注释说明，但不依赖它作为交付正文。

5. **排时间/排教室详情**  
   列表页 PRD 写清「进入详情」入口；详情页若无独立侧栏菜单，在对应列表菜单 PRD 中用专节描述详情能力，避免漏记，且遵守时间/教室两侧独立（改一侧描述不串改另一侧）。

## Risks / Trade-offs

- [Risk] 23 菜单工作量大、易疲劳漏列 → Mitigation：tasks 按菜单勾选；每菜单验收对照原型表头截图式核对。  
- [Risk] 详情页能力散落 → Mitigation：在母列表菜单设「详情页」专节。  
- [Risk] Word 占用导致 docx 异常 → Mitigation：重渲前避开 `.~*` 锁文件。  
- [Trade-off] md 变长 vs 审阅清晰 → 接受变长；薄菜单仍保持短。

## Migration Plan

1. 更新本 change 规划（已完成）。  
2. Apply：按 tasks 分批回写 md + 基线 docx。  
3. 全库检索禁止代称；抽查 docx 版式。  
4. 回滚：按菜单目录 git 还原。

## Open Questions

（无。范围已由 Human 确认为全部补齐。）
