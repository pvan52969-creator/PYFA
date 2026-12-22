# Design

## Context

See proposal.md — Why. Prototype already implements Support Programmes (`index.html` Support 管理、`app.js` `expandSupportCodesToProgrammeCodes` / `getSupportProgrammeCodesExcludedByOfferingUnit` / special-course BR004-equivalent hints). Menu PRDs only partially document it; arrangement V5 has no Support body text. This change is **documentation-only**: a cross-menu PRD专章 + V3 change note delivered to the Desktop per user instruction.

## Goals / Non-Goals

**Goals:**

- Produce first-edition Support 专业 PRD (V3.1 structure: 界面/字段/功能/规则 ID) covering the end-to-end touchpoints grounded in prototype.
- Produce简版 V3 变更说明 contrasting historical Support 学院 scattered docs → Support 专业专章.
- Keep OpenSpec capability `support-programme` aligned with that专章.

**Non-Goals:**

- No prototype/code edits.
- No submenu PRD version bumps under `参考文档/2、开课管理/...`.
- No inventing school policy, APIs, or physical table names.
- No mandatory copy into `参考文档/00_规范与变更说明/` this round (Desktop delivery only; archive path optional later).

## Decisions

1. **Document type = cross-menu专章, not a fake sidebar menu**  
   - Rationale: Support spans 特殊课程设置 / 开课计划 / 开课安排; versioning norm’s secondary-menu folders don’t fit.  
   - Alternative: only patch 开课安排 PRD — rejected for方案 A (user chose cross-menu专章).

2. **Delivery root = Desktop `Support专业20261218V1/`**  
   - Rationale: user explicit「生成到桌面」.  
   - Alternative: write under `参考文档/.../00_规范与变更说明/Support专业/` — deferred; can copy later without overwriting if archived.

3. **ID scheme = SP- prefix for专章-local objects**  
   - Rationale: avoid colliding with menu-local P01/FD IDs;专章 references menu IDs (e.g. 特殊课程设置 FD027 / BR004) as回链.  
   - Alternative: reuse only menu IDs — insufficient for arrangement Support manage missing from V5.

4. **真源优先级**  
   - 已明确：现行原型可见文案 + tip/alert + 已写入正式链菜单 PRD 的已明确条款.  
   - 未确认：选修/特殊开课是否完全同权、历史学院码落库迁移是否一次性、开课安排 V5 升版时机等.

5. **变更说明「上一版」**  
   - No prior Support专章 → 上一有效口径 = 开课0807 等散落「Support 学院」描述 + 20260821 调整说明中的未统一项；本版 = 首份专章 V1.

## Risks / Trade-offs

- [开课安排正式 PRD 仍缺 Support] → 专章先行补齐；菜单升版留待方案 B / 另 change.  
- [字段名 `supportUnits` 仍像学院] → 专章写清「存专业码；英文字段名历史兼容」；不强制本轮改代码字段名.  
- [桌面副本与仓库正式链分叉] → 变更说明与 OpenSpec tasks 标明交付路径；入库需另一步 copy + 不覆盖.

## Migration Plan

1. Write Desktop folder `Support专业20261218V1/` (md; docx optional if tooling available).  
2. Keep OpenSpec change artifacts as planning真源 in repo.  
3. Optional later: copy into `参考文档/2、开课管理/00_规范与变更说明/Support专业/` without overwriting any existing same-name files.

## Open Questions

- 是否在后续把专章迁入 `参考文档/00_规范与变更说明/`（不影响本轮桌面交付）.  
- 开课安排菜单 PRD 是否另开升版补 Support 管理（方案 B）— 本轮不做.
