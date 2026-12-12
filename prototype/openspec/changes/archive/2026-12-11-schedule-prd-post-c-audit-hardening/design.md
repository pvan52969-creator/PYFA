# Design

## Context

See proposal.md — Why。当前交付：`implement-schedule-prd-c-flagship.mjs` 对静态 section 抽取强、对空宿主/脚本注入弱；时间/教室成册已分册但右键仅备注。标杆仍是手写 `排课时间设置20261209V0`。约束：时间/教室产品面独立；V0 不写修订记录；docx 用基线脚本重渲。

## Goals / Non-Goals

**Goals:**

- 动态面（密度、联合）PRD 达到「可按运行时 label 验收」
- 成册右键分侧可验收；附录 D 可再同步
- 词表缺口（密度「学期」）原型+PRD 同轮对齐
- 可重复门禁，防止生成器再次压薄

**Non-Goals:**

- 不重写全部 23 菜单为手写标杆级篇幅
- 不改落点/冲突算法与教室派场业务逻辑
- 不出 Formal Gate / 不 canonicalize
- 不把开课计划抽屉「场地类型选择」强改英文（非本轮排课侧栏范围，除非同文件顺手混淆）

## Decisions

1. **动态页手写优先，不硬扩静态抽取**  
   密度筛选 HTML 在 `buildScheduleStudentDensityFilterHtml` / `buildScheduleTeacherDensityFilterHtml`；联合页壳空。从脚本字符串摘 label 写入 PRD，比假跑浏览器稳。  
   *备选：* Playwright 打开页再抽 — 成本高，本轮不做。

2. **成册右键：读两个独立 menu DOM 的可见 item 文案入 F 表**  
   时间用 `#schedule-grid-context-menu`，教室用 `#schedule-room-grid-context-menu`；注释掉的项不写。成册更新后重跑 flagship 脚本仅刷新「带 detailBooklet 的列表附录」，或提供 `--sync-appendix-only`。  
   *备选：* 列表正文再展开详情 — 违背确认 3=C。

3. **词表：先改密度 JS/HTML 模板中的「学期」→「学年学期」，再改 PRD**  
   与确认 5 一致；冲突 option「场地类型冲突」改为「Venue Type 冲突」或「场地类型冲突（Venue Type）」二选一，推荐可见「Venue Type 冲突」与筛选项列一致。

4. **门禁脚本**  
   新增只读检查：静态页 label/th ⊆ PRD 字段名；白名单动态页（density、joint）要求「手写标记」或 FD 数/分 Tab 阈值下限；成册须含右键关键词。不阻断本地开发默认流程，作为 apply 验收步骤。

## Risks / Trade-offs

- [脚本字符串与运行时不一致] → 摘录后打开页面目视一次；门禁不替代走读  
- [附录体积再胀] → 仍接受确认 3=C；同步脚本单一入口  
- [生成器覆盖手写密度] → tasks 写明密度/联合/成册为手写保护区，flagship 增加 skip 列表  

## Migration Plan

1. 改密度「学年学期」文案 → 2. 手写密度/联合 PRD → 3. 成册右键 → 4. 同步附录 → 5. 门禁抽查 → 6. 重渲 docx  
回滚：git 还原受影响 md/docx 与密度文案；不涉及数据迁移。

## Open Questions

- （已决）Human 2026-12-11：**B** — 保留「场地类型冲突」中文；学校暂未给英文名；PRD 备注说明口径即可。
