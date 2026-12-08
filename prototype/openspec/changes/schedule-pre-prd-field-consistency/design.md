# Design

## Context

See proposal.md — Why。原型侧主要落点：

- 节次：`#modal-schedule-period` 仍标「节次备注」，列表/`#schedule-period-filter-type` 已是「节次类型」；内部字段名可继续用 `remark`。
- 密度：`buildScheduleStudentDensityFilterHtml` / `buildScheduleTeacherDensityFilterHtml` 对身份维统一 `buildScheduleDensityMsHtml`；调课密度抽屉已是 `<input type="text">`。
- 按教师排：`#schedule-teacher-filter-id` 标签为「教工号」。

## Goals / Non-Goals

**Goals:**

- 最小改动纠正上述文案与控件类型，并 bump 密度 filter `densityReady` key 使 DOM 重建。
- 身份文本检索：空值不过滤；非空按现有 filter 函数改为对字符串包含或等值匹配（与抽屉同级体验即可）。

**Non-Goals:**

- 不统一全站 Day/Week 中英（课表轴英文已是产品惯例，PRD 中声明即可）。
- 不改「场地类型 / Venue Type / 教室类型」三词映射（另开产品命名专题，避免拖住 PRD）。
- 不改隐藏侧栏模块（自动排教室、学期安排导出等）的去留。
- 不实现完整 PRD/SRS 正文（由 AIPE 文档交付另做）。

## Decisions

1. **密度身份改文本，保留 Course Code / 课程班 / 课程组等多选**  
   - 理由：身份适合模糊检索；课号/班名在演示宇宙有限且常多选过滤。  
   - 备选：全部改文本 → 放弃多选组合能力，范围过大。

2. **节次只改正文标签，不改存储 key `remark`**  
   - 理由：避免无意义数据迁移；PRD 写「节次类型（存储字段可仍称 remark）」即可。

3. **设计文档保留，虽改动面小**  
   - 理由：密度 filter HTML + filter 读取路径跨学生/教师两套函数，需约定 readyKey 与取值切换。

## Risks / Trade-offs

- [Risk] 仅改 HTML 未改 `getSchedule*DensityFilters` / `filter*Students` 仍读 MS selected → Mitigation：同学号姓名路径改为读 input.value，并注释弃用 MS 取值。  
- [Risk] 旧 readyKey 缓存导致用户看不到新控件 → Mitigation：`studentReadyKey` / `teacherReadyKey` 升到新版本串。  
- [Trade-off] 文本检索在演示数据上弱于点选名单 → 可接受；生产可再加 typeahead，本变更不做。

## Migration Plan

纯前端原型：刷新页面即可；无持久化迁移。回滚即恢复标签与 MS HTML。

## Open Questions

无（「场地类型 vs Venue Type」命名专题刻意排除）。
