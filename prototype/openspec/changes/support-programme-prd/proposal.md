# Proposal

## Why

Support 已从「学院」粒度切到「专业」粒度，并在原型中落地（多选专业、排除本开课单位下专业、Support 历史由勾选推导等），但历史需求文档仍散落写「Support 学院」，开课安排现行 PRD 几乎未收录 Support 管理。需要单独一份跨菜单专章 + 变更说明，把学院→专业的业务口径钉成可交付真源。

## What Changes

- **新增**跨菜单能力文档《Support 专业》专章（PRD 模板 V3.1），不绑定单一侧栏二级菜单。
- **新增**简版 V3 变更说明：对照历史「Support 学院」散落口径 → 本专章「Support 专业」全链路。
- **交付位置（用户指定）**：桌面 `Support专业20261218V1/`（本轮不写入 `参考文档/` 正式链；正式归档另议）。
- **非目标**：不升版各菜单 PRD；不改原型/代码；不编造未在原型 tip/可见 UI 中出现的规则。

## Capabilities

### New Capabilities

- `support-programme`: Support 以专业为对象的跨菜单行为（课号默认、教学班申请/管理、历史推导、排除规则、下游共享与安排教师可见性）

### Modified Capabilities

- （无）项目 `openspec/specs/` 当前为空；本变更为文档专章与能力规格首建，不修改既有 main specs。

## Impact

- 文档：桌面 `Support专业20261218V1/*.md`（及可选 docx）
- OpenSpec：`openspec/changes/support-programme-prd/`
- 原型/代码：本轮不改；以现行 `index.html` / `app.js` 可见行为为已明确真源
- 下游菜单 PRD（特殊课程设置 / 开课计划 / 开课安排）：仅引用与回链，本轮不升版
