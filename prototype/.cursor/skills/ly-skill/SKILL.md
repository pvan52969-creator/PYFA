---
name: ly-skill
description: >-
  Design and markup contract for ly- admin UI skeletons (新版后台规范v2.0).
  Enforces DESIGN.md tokens (azure #397EF0, sidebar 240, topbar 40, control
  height 32) and MIGRATE.md section 10 page types and class names. Use when
  generating or restyling admin pages, reviewing ly- HTML/CSS, migrating
  preview shells, or when the user mentions ly-skill, /ly-skill, 新版后台规范,
  新版后台规范v2.0, 设计规范, DESIGN, MIGRATE, ly- 骨架, 页面骨架, 基础组件优先,
  or WorkBuddy/Cursor skill for this design system. Alias of ly-api-contract.
---

# ly- UI 契约（DESIGN + MIGRATE）

生成或改后台页时，本 skill 定义**不可违反的视觉与类名契约**。详细 markup 读 [`MIGRATE.md`](MIGRATE.md) **第 10 节**；视觉 Token 读 [`DESIGN.md`](DESIGN.md)。可点样例在 [`preview/`](preview/)。

页面脚手架优先配合 [figma-page-skeleton](../figma-page-skeleton/SKILL.md)；分步表单步骤条配合 [form-steps](../form-steps/SKILL.md)。

## 硬性规则

1. **基础组件优先**：已有 `.ly-btn`、`.ly-field-*`、`.ly-search`、`.ly-tag`、`.ly-tree`、`.ly-steps`、`.ly-card-tabs` / `.ly-home-tabs` 等必须复用；禁止自创另一套。
2. **参考图只取内容**：页面类型、模块、字段/列、文案与交互意图可跟资料；字号/颜色/间距/圆角/高度一律跟 DESIGN + MIGRATE §10。图表字号同此：轴刻度 / 图例 / 数据标签 `12`，轴标题与 tooltip `14`，图表标题 `16`，图内强调数值 `20`（`DESIGN.md` §12.3）。
3. **禁止梯形 Tab**：只用规范分段页签。
4. **壳钉死（与 MIGRATE 对齐）**：
   - 默认主色 `azure`：`#397EF0` / 浅底 `#E6EDFF` / soft `#F0F5FF`
   - 侧栏展开 `240` / 收起总宽 `64`（导航图标区宽 `40`，收起 logo `48×48`），侧栏透明；品牌区 logo、系统名、学校名竖排并在侧栏内水平居中；导航分类 `.ly-nav-group` 浅色底 `rgba(255,255,255,0.25)`、圆角 `16`；单个菜单高 `40`；无下级不带展开/收起图标，默认不带下钻图标
   - 顶栏高 `40`；主栏宽随浏览器（`flex: 1`），内容区 `100%`，不锁 `1920` / `1592`
   - 壳至少 `min-height: 100vh`；内容区背景（`.ly-body` 与页面渐变）高度随内容，不拉成固定视口高；内容更长时滚的是主栏里的页头和内容，侧栏与顶栏留在视口（侧栏 `sticky` / `top: 0` / 高 `100vh`，菜单超出只滚 `.ly-nav`；顶栏 `sticky` / `top: 24px`），不锁 `1080`、不裁切
   - 内容区输入与按钮高 **`32`**（`--ly-control-height`）
   - 顶栏右侧顺序：**换肤 → 通知 → 角色 → 个人信息**。面包屑、换肤、角色与个人信息的白底为透明度 `65% → 90%` 纵向渐变，描边 `1px solid #fff`（通知圆钮同底）。用户名不放下拉；角色右侧实心下拉三角
   - 表单页步骤条箭头向右；一次只显示当前步，点步骤或上一步/下一步切换。当前步在主栏内可滚完，禁止视口裁切
5. **换肤**仅 `azure`（默认去属性）/ `teal` / `violet` / `amber` / `rose`；只改主色变量。
6. **能加渐变就加渐变**：`.stat-card`、`.kpi-card`、工作台首行 `.ly-home-kpi` 用 `DESIGN.md` §7 pastel 渐变（浅色到白）。未规定 tone 的卡片不另造渐变。

## 何时读哪份文件

| 需求 | 读 |
|------|-----|
| 选页面类型、HTML 类名、尺寸表 | `MIGRATE.md` §10 |
| 色板、换肤、间距、组件气质验收 | `DESIGN.md` |
| 对照实现 | `preview/pages/*.html` + `preview/css/ly.css` |
| 迁到其它项目拷什么 | `MIGRATE.md` §1–4 |

## 输出要求

- 声明页面类型与布局变体（如 `list` + `layout-2`）
- 只用 `ly-` 类名，不另起一套
- 交互保持骨架级（不写真实路由/提交），行为以 `preview/js/ly.js` 与 §10 为准
