# UI 设计规范（Design Spec）

> 事实源：[`MIGRATE.md`](MIGRATE.md) 第 10 节。  
> 冲突时以本文钉死项为准。

---

## 0. 使用说明

### 0.1 适用范围

| 场景 | 怎么用 |
|------|--------|
| 本仓库骨架 / 预览 | 以本文 + `MIGRATE.md` §10 为准实现与验收 |
| 用 Skill 生成后台页 | 布局与组件跟 `MIGRATE.md` §10；**基础组件优先**（§0.5）；字号/颜色/间距/圆角/高度严格按本文与 §10；用户资料/参考图只取内容 |
| 迁到其它后台项目 | 见 `MIGRATE.md` §1；视觉值不得擅自改写本文已钉死项 |

### 0.2 Token 原则

1. **视觉唯一来源**：Token / 钉死数值是设计系统的唯一视觉来源；业务页不得擅自改主色、圆角、阴影、间距阶梯。
2. **禁止裸值**：实现应引用 CSS 变量（如 `--ly-control-height`、主色变量），不直接写裸 Hex / rgba / px / box-shadow。
3. **冲突裁决**：参考图 / 外部稿与本文冲突时，**一律以本文 + `MIGRATE.md` §10 为准**。
4. **语义色须配文案**：预警 / 成功 / 危险等不得只靠颜色表达。

### 0.3 推荐阅读顺序

1. §1 视觉定位 → §2 布局 → §3 颜色  
2. 做页面时看 §5–§9 组件；做表单/表格控件时再看 §13 控件尺寸  
3. 动效 / 响应式见 §10–§11  

### 0.4 骨架主色与壳尺寸（与 MIGRATE §10 对齐）

以下与 [`MIGRATE.md`](MIGRATE.md) §10.0 / §10.1 **同一套钉死值**：

| 项 | 钉死值 |
|----|--------|
| 默认主色 `azure` | `#397EF0`（浅底 `#E6EDFF`，soft `#F0F5FF`，rgb `57, 126, 240`） |
| 侧栏 | 展开宽 `240` / 收起总宽 `64`（图标区宽 `40`，收起 logo `48×48`）；品牌竖排且水平居中；选中圆角 `8px` |
| 顶栏 | 高 `40`；右侧换肤 → 通知 → 角色 → 个人信息（§6.1） |
| 主栏 `.ly-main` | 顶 `24`、左 `16`、右 `24`、底 `24`；栏间 `gap` `16` |
| 内容区控件高 | 输入与按钮默认 **`32`**（`--ly-control-height`） |
| 页签 | 简洁分段（禁止梯形 Tab） |

### 0.5 硬性规则：基础组件优先；参考图只取内容

**钉死原则：基础组件优先使用。** 生成 / 改页面时，凡本套已有基础组件（按钮、输入、下拉、日期、搜索、标签、树、步骤条、表头筛选等，见 `MIGRATE.md` §10），**必须优先复用**其类名与样式；资料或参考图中的控件若与本基础组件冲突，**一律采用本基础组件样式**。基础样式已有的，**不可自创**另一套外观或结构。

**视觉值**（字号、颜色、间距、圆角、高度等）同样严格按本套规定（本文 + `MIGRATE.md` §10）。不得凭感觉改，不得从外部稿「量一下」覆盖。

| 来源 | 取什么 | 不取什么 |
|------|--------|----------|
| **本文 `DESIGN.md`**（及骨架钉死的 `MIGRATE.md` §10） | 基础组件选型与类名；字号 / 行高、颜色 Token、间距阶梯、圆角、控件高度、阴影、状态色等**全部视觉值** | — |
| **用户提供的资料、参考图、截图、Figma/设计文件** | 仅 **内容**：页面类型、模块组成、字段与列、文案意图、信息结构、交互意图 | **不得**另起组件或采用参考里的字号、颜色、间距、圆角、高度、阴影等视觉数值；即使用户稿与规范不一致，仍以本套基础组件与规定为准 |

执行要点：

1. **有基础组件就用基础组件**：例如输入用 `.ly-field-input`、下拉用 `.ly-field-select` + 白气泡、按钮用 `.ly-btn`、页签用 `.ly-card-tabs` / `.ly-home-tabs` 简洁分段；规范已覆盖的控件禁止再画一套自定义框/弹层/步骤条/梯形 Tab。
2. 资料 / 参考图与基础组件**冲突**（形态不同、高度 28/40、颜色不同、**参考图为梯形 Tab** 等）→ **以本基础组件为准**，只按参考组装内容与结构；梯形 / 斜边 / SVG 外形 Tab **一律改成**规范分段页签。
3. 生成或改页面时：结构 / 文案内容可对齐参考；**组件与视觉一律落规范**（如内容区输入与按钮高 `32`、主色与标签色系、圆角 `4/8` 等）。
4. 业务文案用占位或用户明确给出的文案；不把参考图上的偶然装饰尺寸当成规范。
5. **换肤**只允许规定主题 id（§3.4），只改主色 Token；不得借参考图新增肤色或改组件固定样式。

---

## 1. 视觉定位

| 关键词 | 说明 |
|--------|------|
| 轻盈 | 蓝白青绿低饱和渐变背景、大量留白 |
| 浮层卡片 | 纯白卡片 + 柔扩散阴影，弱边框或无硬边 |
| 可信赖 | 品牌蓝主色、清晰层级 |
| 现代化 | 大圆角（内容区 16–24px）、清晰导航层级 |
| 友好 | pastel 状态标签、轻拟物图标块 |

## 2. 布局骨架

后台壳钉死尺寸以 §0.4 / `MIGRATE.md` §10 为准（侧栏展开 `240`、顶栏 `40`、主栏 padding 等）。**主栏宽高都随浏览器**：宽度占满侧栏以外的剩余空间，页头、内容卡、表格、表单、卡片网格均为该宽度的 `100%`，禁止锁成 `1920` / `1592`。壳至少 `min-height: 100vh`。**侧栏高度跟窗口**：`.ly-sidebar` 为 `position: sticky; top: 0; height: 100vh`（或 `100dvh`）、`align-self: flex-start`，不跟页面内容拉高，不随内容滚走。品牌区在上、折叠钮在下；中间 `.ly-nav` 占剩余高度，菜单超出时只在导航区内部滚动。**顶栏浮在视口顶部**：`.ly-topbar` 为 `position: sticky; top: 24px`（与主栏顶距一致），层叠高于页头和内容卡；滚动时面包屑与右侧四项留在视口顶部这条带上，不新做顶栏实心底。**内容区背景随内容高度**：`.ly-body` 与页面渐变背景用 `height: auto`，短则到内容底，长则跟着内容变高，禁止把白卡或背景拉成固定 `100vh`。内容高出视口时，滚的是主栏里的页头和内容，侧栏与顶栏留在视口；禁止锁成 `1080` 或用 `overflow: hidden` 裁切。下图为内容区浮层卡片气质示意：

```
┌────────240px────────┬────────────────────────────┐
│ Brand / Nav         │ Topbar 40（面包屑 + 右侧四项）│
│                     ├────────────────────────────┤
│                     │ Main pad 24×16×24×24       │
│                     │ ┌─ page-head / body 卡 ─┐  │
│                     │ │  模块内容 / 表格/表单  │  │
│                     │ └───────────────────────┘  │
└─────────────────────┴────────────────────────────┘
```

| 项 | 值 |
|----|----|
| Sidebar（骨架） | 展开 `240px` / 收起总宽 `64px`（图标区宽 `40px`，收起 logo `48×48`）；`sticky`、`top: 0`、高 `100vh`（或 `100dvh`），不随内容滚走；品牌区竖排，logo / 系统名 / 学校名水平居中；导航选中圆角 `8px`。菜单超出时只滚 `.ly-nav` |
| Topbar（骨架） | 高 `40px`；`sticky`、`top: 24px`，高于页头与内容卡；右侧换肤 → 通知 → 角色 → 用户（§6.1） |
| Main（骨架） | 顶 `24`、左 `16`、右 `24`、底 `24`；栏间 `gap` `16`；宽 `flex: 1`，随视口伸缩。内容卡 `.ly-body` 背景高随内容（`height: auto`），不拉满视口 |
| 圆角阶梯 | `4 / 6 / 8 / 12 / 16 / 20 / 24 / 999` |
| 控件圆角 | 常用 `8px`；小控件 / Checkbox `4px` |
| 面包屑 / 角色 / 用户 | 胶囊圆角 `999` |

### 2.0 带标题与辅助说明的内容页架构

列表、带树、带步骤表单等「有页面标题」的界面，**页头与内容分两张白卡**（中间露出页面渐变背景），结构固定如下（骨架类名见 `MIGRATE.md`）：

```
顶栏
  └ 面包屑胶囊 + 右侧操作
页头卡 .ly-page-head（独立白底圆角卡）
  ├ 标题一行（下钻页标题行前可加返回）
  └ 辅助说明单独一行（勿与标题并排）
内容卡 .ly-body / .page-card
  ├ 工具条（左按钮组 + 右搜索，若有）
  ├ 主内容（表格 / 树+表 / 表单 / 卡片网格）
  └ 分页（若有）
```

| 项 | 值 |
|----|----|
| 页头卡 | 白底、圆角 `16`、内边距 `20×24`、轻阴影；与内容卡间距 `16` |
| 标题 | `24px` / 行高 `32` / `700`；占位「一级页面标题名称」 |
| 返回 | 下钻页标题行前：圆形 `28×28`、浅灰描边、内左向细箭头（`.ly-back`） |
| 辅助说明 | `14px` / 行高 `22` / 次级灰；与标题间距约 `6`；占位「辅助标题说明文字…」 |
| 面包屑 | 只在顶栏，不进页头、不进内容卡 |

列宽、表头行高、抽屉弹窗等钉死尺寸仍以 `MIGRATE.md` §10 为准。

骨架壳（`MIGRATE.md` §10）：侧栏展开时品牌区 logo / 系统名 / 学校名（副标题）竖排，三项在侧栏内水平居中；导航选中背景圆角 `8px`；右栏 `.ly-main` 顶距 `24`、左距导航 `16`、右距画布 `24`、底 `24`，栏间 `gap` `16`；顶栏面包屑与用户栏与下方内容同宽对齐。

内容区（骨架 `.ly-body` / 抽屉主体）：**输入框与按钮默认高度严格 `32px`**（`--ly-control-height`），以 32 优先，不以稿面其它高度覆盖；下拉、日期、搜索、分页等同规，见 §13.1。状态标签 `.ly-tag` 按语义色系：进行中蓝、完成绿、错误红、告警橙、禁用/未开始灰。左树 `.ly-tree`：有下级用主色文件夹 + 灰 caret（点 caret 只切展开），末级用灰文件（选中变主色）；点行单选并展开全部下级，见 `MIGRATE.md` §10。

表单页：内容卡内边距 `24`；步骤条为向右箭头段（尖角固定向右，含最后一步，不随状态翻转）。**一次只显示当前步**的分类标题与字段，点步骤或底栏上一步/下一步切换，其余步不展开。步骤条与当前步内容垂直间距 `16`；双列行距 `16`、列间距相对栅格 `clamp(24px, 5%, 80px)`；单行字段高 `78`（标签 `14/22` + 间距 `8` + 控件 `32`）；必填星号 `.ly-req` 为危险色。多行 `.ly-field-textarea`：**编辑区高 `192`**、右下 `0/200`。富文本 `.ly-field-rich` / `.ly-rich`：通栏描边圆角壳；顶栏浅底工具条；**内层编辑区高 `175`、占位「请输入」**（勿与多行 `192` 混用）。详见 `MIGRATE.md` §10。

主页 / 工作台（`home`）无整页白壳、无页头卡：按 12 栏栅格铺在页面背景上；模块间距统一 `24`；首行用浅色渐变小卡（对齐 KPI tone；能加渐变就加渐变，见 §7）。模块组合**形式不固定**；骨架见 `MIGRATE.md`。

### 2.1 间距

4px 阶梯：`--space-2…8` = `8 / 12 / 16 / 20 / 24 / 28 / 32`。

| Token | 值 | 用途 |
|-------|----|------|
| `--pad-page` | `24×28` | `.page-card` 内边距 |
| `--pad-panel` | `18×20` | `.panel` 内边距 |
| `--gap-block` | `16` | 同级模块垂直间距（KPI / 栅格 / 工具条 / `.block-gap`） |
| `--gap-title` | `20` | 页标题 → 下方第一块 |
| 门户顶栏 / Header / Content 水平 | `24` | `.portal-top` 与后台对齐 |
| 弹层 | `20×22` | `.modal` / `.portal-popup-card` |

侧栏 Brand / Nav item 仍用 §5 钉死的 `20×16×18`、`10×12`，不套块间距。

### 2.2 间距补充（公司 Token 映射）

在未单独钉死的场景，可按下列别名扩展（数值不与上表冲突）：

| 别名 | 值 | 用途 |
|------|----|------|
| `sizeXXS` / `marginXXS` | `4px` | 极小间距 |
| `sizeXS` | `8px` | 紧凑间距（= `--space-2`） |
| `sizeSM` | `12px` | 小间距 |
| `size` | `16px` | 标准间距（= `--gap-block`） |
| `sizeMD` | `20px` | 中等间距 |
| `sizeLG` | `24px` | 大间距 |
| `sizeXL` | `32px` | 超大间距 |
| `sizeXXL` | `48px` | 最大间距（本文布局未钉死处可用） |
| `paddingContentHorizontal` | `16px` / 大屏 `24px` | 内容水平内边距参考 |
| `paddingContentVertical` | `12px` / 大屏 `16px` / 小屏 `8px` | 内容垂直内边距参考 |

## 3. 颜色与 Token

### 3.1 Brand

| Token | Value | 用途 |
|-------|-------|------|
| brand-50 / brand-bg | `#E6EDFF` | 主色浅底（按钮次底、标签进行中底等） |
| brand-soft | `#F0F5FF` | 更浅主色底 |
| brand-500 / primary | `#397EF0` | **默认主色**（对齐 MIGRATE `azure`） |
| brand-600 | `#2B6CD9` | 强调文字 / 链接（主色加深） |
| brand-rgb | `57, 126, 240` | `rgba(var(--color-brand-rgb), …)` |
| brand-gradient | `135deg` 主色提亮 → `#397EF0` → brand-600 | 主按钮等；实现可用 `color-mix` / CSS 变量 |
| brand-gradient-soft | 半透明主色渐变 | 轻强调底 |

### 3.2 中性与表面

| Token | Value | 用途 |
|-------|-------|------|
| text-1/2/3 | `#333` / `#666` / `#999` | 文字层级 |
| bg-app | `165deg #d6e8ff → #e8eefc → #eef4ff → #dff5ea` | 全局背景 |
| bg-card | `#fff` | 卡片 |
| bg-muted | `#F5F7FA` | 表头、次级底 |
| bg-section | `#E6EDFF` / `#F0F5FF` | 分区浅底（对齐 brand-bg / soft） |
| border | `rgba(57,126,240,0.08)` | 弱边 |
| border-strong | `rgba(51,51,51,0.1)` | 控件描边 |
| divider | `#f0f2f5` | 分隔 |

### 3.3 语义色

| 语义 | 色 / 底 |
|------|---------|
| success | `#4caf50` / `#e8f7ea` |
| warning | `#faad14` / `#fff8e6` |
| danger | `#f04438` / `#ffeceb` |
| orange | `#ff9800` / `#fff3e0` |
| purple | `#7c5cfc` / `#f0ecff` |

预警色必须配文字，不只靠颜色。

### 3.4 换肤（固定样式，禁止自创）

换肤**只切换已规定的主题 id**，只改主色相关 Token；**组件形态、字号、间距、圆角、高度、语义色（成功/警告/危险等）一律不变**。不得根据参考图发明主题色或改组件尺寸。

| 项 | 规定 |
|----|------|
| 挂载 | `html[data-theme="<id>"]`；默认主题 `azure` **去掉**属性（勿写 `data-theme="azure"`） |
| 允许的 id | **仅** `azure`（默认）/ `teal` / `violet` / `amber` / `rose`。禁止其它 id |
| 可变 | brand 阶梯、主色浅底 / soft、`bg-app` 主色倾向、主色弱边 `border`、`shadow-active`、主按钮渐变等**主色衍生** |
| 不可变 | 字号、间距、圆角、控件高度、布局尺寸、阴影形态（可换主色透明度）、语义色 success/warning/danger/orange、中性字色阶梯、组件结构与交互 |

**默认与各肤主色（与 MIGRATE §10.0 完全一致）**

| id | primary（主色） | bg（浅底） | soft | rgb |
|----|-----------------|------------|------|-----|
| `azure`（默认） | `#397EF0` | `#E6EDFF` | `#F0F5FF` | `57, 126, 240` |
| `teal` | `#0D9488` | `#E6F7F4` | `#F0FAF8` | `13, 148, 136` |
| `violet` | `#7C5CFC` | `#F0ECFF` | `#F7F5FF` | `124, 92, 252` |
| `amber` | `#D97706` | `#FFF7E8` | `#FFFBF0` | `217, 119, 6` |
| `rose` | `#E11D48` | `#FFE8EE` | `#FFF0F3` | `225, 29, 72` |

语义标签色系不随肤变（进行中随主色，完成/错误/告警/灰固定）。实现须通过 CSS 变量引用主色（`--color-brand-primary` / `--color-brand-rgb` 等），换肤只覆盖变量；禁止在组件里写死仅某一肤的 Hex。持久化可用 `localStorage.ui-theme`（见 `MIGRATE.md` §5）。

**顶栏入口（钉死）**：见 §6.1。后台壳必须提供换肤 → 通知 → 角色 → 个人信息四项；换肤默认收起为图标，点击弹出五色。不得省略、调序或改形态。

### 3.5 文字色补充（细粒度）

本文主文案用 `text-1/2/3`。需要更细层级时可用：

| Token | Value | 用途 |
|-------|-------|------|
| colorText / colorTextHeading | `#333`（对齐 text-1） | 主文字、标题 |
| colorTextSecondary / colorTextLabel | `#666`（对齐 text-2） | 次级、表单标签 |
| colorTextTertiary / colorTextDescription | `#999`（对齐 text-3） | 辅助、描述 |
| colorTextQuaternary / colorTextDisabled / colorTextPlaceholder | `rgba(0,0,0,0.25)` | 最弱 / 禁用 / 占位 |
| colorTextLightSolid | `#FFFFFF` | 深色底 / 主按钮上的字 |

### 3.6 填充 / 边框 / 控件态补充

| Token | Value | 用途 |
|-------|-------|------|
| colorFill | `rgba(0,0,0,0.15)` | 较强填充 |
| colorFillSecondary | `rgba(0,0,0,0.06)` | 二级填充、表格 hover |
| colorFillTertiary | `rgba(0,0,0,0.04)` | 默认弱填充、Segmented 底 |
| colorFillQuaternary | `rgba(57,126,240,0.05)` | 最弱填充、斑马纹（主色按 brand-rgb） |
| colorFillAlter | `#FAFAFA` | 替代底、表头参考 |
| colorBgMask | `rgba(0,0,0,0.45)` | 普通弹窗 / 抽屉遮罩（AI 抽屉仍用 §9） |
| colorBgSpotlight | `rgba(0,0,0,0.85)` | Tooltip 背景 |
| colorBgContainerDisabled | `rgba(0,0,0,0.04)` | 禁用容器底 |
| controlItemBgHover | `rgba(0,0,0,0.04)` | 列表 / 菜单 / 表格行 hover |
| controlItemBgActive | `#EAF2FF` | 选中背景 |
| controlItemBgActiveHover | `#D6E6FF` | 选中项 hover |
| colorBgTextHover | `rgba(0,0,0,0.06)` | 文本按钮 hover |
| colorBgTextActive | `rgba(0,0,0,0.15)` | 文本按钮 active |

### 3.7 状态标签补充

在 §3.3 语义色之上，标签可用「底 + 字 + 边」三件套（色值优先对齐本文语义）：

| 状态 | Background | Text | Border |
|------|------------|------|--------|
| success | `#e8f7ea` | `#4caf50` | `#B7EB8F` |
| warning | `#fff8e6` | `#faad14` | `#FFE58F` |
| error / danger | `#ffeceb` | `#f04438` | `#FFCCC7` |
| info | `#E6EDFF` | `#397EF0` | `#BBD4FF` |
| default | `#FAFAFA` | `#333` | `#D9D9D9` |

### 3.8 预设色板补充

图表、插画、多系列区分时可选用（**不替代** brand / 语义主色）。图表字号不跟色板走，一律按 §12.3。

| 名 | 值 | 名 | 值 |
|----|----|----|----|
| blue | `#397EF0`（对齐 primary） | green | `#4caf50`（对齐 success） |
| red | `#f04438`（对齐 danger） | gold | `#faad14` |
| orange | `#ff9800` | yellow | `#FADB14` |
| cyan | `#13C2C2` | purple | `#7c5cfc` |
| volcano | `#FA541C` | magenta | `#EB2F96` |
| geekblue | `#2F54EB` | lime | `#A0D911` |

## 4. 阴影与毛玻璃

| Token | 值 | 用途 |
|-------|-----|------|
| shadow-sm | `0 2px 8px rgba(149,157,165,0.08)` | 轻浮层 |
| shadow-md | `0 4px 16px rgba(149,157,165,0.1)` | panel hover 等 |
| shadow-lg | `0 8px 28px rgba(149,157,165,0.14)` | 较大浮层 |
| shadow-card | `0 4px 12px rgba(0,0,0,0.05)` | 面板 / KPI 默认 |
| shadow-float | `0 8px 24px rgba(149,157,165,0.12)` | page-card / 卡片 hover |
| shadow-active | `0 6px 16px rgba(57,126,240,0.32)` | 激活导航胶囊 |
| glass-blur | `blur(16px)` | Header 滚动态等 |
| glass-border | `1px solid rgba(255,255,255,0.72)` | 毛玻璃描边 |

说明：侧栏默认**不做**毛玻璃；Header 仅滚动后启用毛玻璃。

### 4.1 弹层阴影补充

普通 Modal / Dropdown 若需更「Ant 系」多层影，可在不覆盖上表场景时使用：

| Token | 用途 |
|-------|------|
| boxShadow / boxShadowSecondary | 一级/二级重浮层（弹窗） |
| boxShadowTertiary | 轻量浮层、卡片 |

page-card / panel / KPI **仍用**上表 `shadow-*`。

## 5. 导航（Sidebar）

壳宽与选中态以 `MIGRATE.md` §10.1 为准。

| 区域 | 规格 |
|------|------|
| 展开 / 收起 | 展开宽 **`240`** / 收起总宽 **`64`** |
| 视口高度（钉死） | `.ly-sidebar`：`position: sticky; top: 0; height: 100vh`（或 `100dvh`），`align-self: flex-start`。高度跟窗口走，不跟页面拉高、不随内容滚走。品牌在上、折叠钮在下；`.ly-nav` 占剩余高，菜单超出只在导航区内滚动 |
| 收起图标区 | 导航图标区域宽 **`40`**（高同菜单 `40`），在 `64` 侧栏内水平居中；图标图形仍约 `20×20` |
| 侧栏底 | **透明**，叠在页面渐变上，不铺实白 |
| Brand 区 | logo → 系统名 `18` → 学校名（副标题）`12` **竖排**，三项在 `.ly-brand` 内**水平居中**（`align-items: center; text-align: center`）；展开 logo **`66×66`**；收起只留 logo，尺寸 **`48×48`**，同样水平居中 |
| 分类块（钉死） | `.ly-nav-group`：浅色底 `rgba(255,255,255,0.25)`、圆角 `16px`、内边距 `6px 6px 8px`。菜单必须按分类包进该块，禁止把条目直接铺在透明侧栏上 |
| 分类标题 | `.ly-nav-group-label`：`12px` / `#999`；收起时与文案、徽章一并隐藏 |
| 折叠 Brand | 仅保留 logo；隐藏文案、nav 标签、徽章、分组标题 |
| Nav item | 高 **`40px`**（不套内容区 `32`）；默认次级字色；Hover 浅主色底。文案包在 `.ly-nav-label` |
| 展开 / 收起 | 仅**有下级**的菜单渲染 `.ly-nav-arrow`。没有下一级时不放该图标 |
| 下钻图标 | **默认不出现**。无下级的菜单不要另加向右的下钻箭头 |
| Active（钉死） | `.ly-nav-item.is-current` 背景圆角 **`8px`**（**非胶囊**），主色底 / 白字 |
| Icon | 约 `20×20`；SVG stroke 约 `1.8` |
| Label | `14px` / weight `500` |
| Footer 折叠钮 | 底部收起入口；收起态仅图标 |

## 6. Header 与顶栏控件

| 项 | 规格 |
|----|------|
| 顶栏高（钉死） | **`40`**（`--topbar-h`） |
| 滚动（钉死） | `.ly-topbar`：`position: sticky; top: 24px`，`z-index` 高于页头与内容卡。面包屑与右侧四项留在视口顶部，页头和内容从下面滚过。不新做顶栏实心底 |
| 面包屑 | 高 `36`、字号 `14`；在顶栏内与右侧操作同宽对齐。白底为纵向渐变透明度 `65% → 90%`，描边 `1px solid #fff`（与换肤、信息一栏同，见 §6.1） |
| 壳垂直节奏（钉死） | `.ly-main` 顶距 **`24`**、左 **`16`**、右 **`24`**、底 **`24`**；栏间 **`gap` `16`**。`layout-1` 内容起点 y=`80`（24+40+16） |

### 6.1 顶栏右侧四项（钉死，新系统必有，不可改形态）

后台壳 `.ly-topbar-actions` **必须**含且仅按此顺序：

| 顺序 | 组件 | 类名 | 规格（不可改） |
|------|------|------|----------------|
| 1 | 换肤 | `.ly-theme` + `.ly-theme-trigger` | **36×36** 圆钮；主色调色盘图标；软影 `0 2px 10px rgba(brand-rgb,0.12)`；**默认收起**，点击弹出 `.ly-theme-pop` 五色选色 |
| 2 | 通知 | `.ly-topbar-notice` | **36×36** 圆钮；主色铃铛图标；有未读时加 `.has-unread`，红点 **8×8**（`top:6 / right:7`）+ 白边 `2px`，色 `#F53F3F` |
| 3 | 角色 | `.ly-topbar-role` | 高 **32**、胶囊 `999`；主色字 `14/22`、字重 500；文案为当前角色名；**右侧实心下拉三角** `.ly-topbar-role-caret` |
| 4 | 个人信息 | `.ly-topbar-user` | 高 **36**、胶囊；padding `4 12 4 4`；头像 **28×28** 主色底白字姓氏；姓名 `14` 深色字重 500。**不放下拉三角**，不写 `.ly-topbar-user-caret` |

项间距 `12`。**面包屑、换肤圆钮、信息一栏（角色、个人信息）白底**改为纵向渐变透明度 `65% → 90%`：`linear-gradient(180deg, rgba(255,255,255,0.65), rgba(255,255,255,0.9))`，描边 `1px solid #fff`。通知圆钮用同一套底和描边。软影仍同一套。勿改成方角 / 灰底 / 实白 / 文字按钮。禁止省略任一项，禁止调换顺序，禁止用旧类 `.ly-topbar-chip` 替代。下拉三角只在角色上，用户名去掉。

## 7. 卡片体系

| 类型 | 圆角 | 内边距 / 边 | Hover | 用途 |
|------|------|-------------|-------|------|
| `.page-card` | 24 | `24×28`；白边 `rgba(255,255,255,0.9)` + `shadow-float` | — | 主内容壳 |
| `.page-card.is-dashboard` | 0 | 去壳；padding `4 0 8` | — | 仪表盘铺开 |
| `.panel` | 16 | `18×20`；弱蓝边 + `shadow-card` | 仅 `shadow-md`（**不上浮**） | 通用面板 |
| `.panel.report-card` | **12** | 同 panel 边/影 | 上浮 `2px` + `shadow-float` | 报告列表卡 |
| `.stat-card` | 16 | `16×18`；底用下方 pastel 渐变 | 上浮 `2px` + float | 仪表盘统计 |
| `.kpi-card` | 16 | `14×16`；默认 6 列 `gap 12`；底用下方 pastel 渐变 | 上浮 `2px` + float | 指标行 |
| `.metric-card` | 12 | `14×16` | — | 带图指标 |
| `.app-tile` | 16 | 浅蓝半透明底；影 `2 4 6 rgba(0,3,154,0.06)` | 上浮 `2px` + `shadow-md` | 常用入口 |
| `.warn-level-card` | 12 | `min-height 200`；顶条黄/橙/红 `3px` | — | 预警等级配置 |
| `.ai-banner` | 20 | 白边 `3px`；渐变 `#aed7ff→#c9d3ff`；`min-height 160` | — | 首页 AI 条 |

**能加渐变就加渐变。** `.stat-card`、`.kpi-card`、工作台首行 `.ly-home-kpi` 一律用下表 pastel 渐变（浅色到白）。色在 orange / cyan / green / blue 里按语义选，同一排尽量错开。未规定 tone 的卡片（`.page-card`、`.panel` 等）不另造渐变。

**上下间距只走网格 `gap`。** `.ly-card`、`.stat-card`、`.kpi-card`、`.ly-home-kpi`、`.panel` 自身 `margin: 0`。卡内 `h2`、`p` 外边距也是 `0`，标题和描述的默认底边距不得露到卡外。卡片列表间距 `16`，KPI 行 `12`，工作台模块 `24`。禁止再给部分卡片加 `margin-bottom`。

**KPI / Stat tone（pastel 渐变）**

| Tone | 底 | 强调色 |
|------|----|--------|
| orange | `#fff5ed → #fff` | `#ea580c` |
| cyan | `#ecfeff → #fff` | `#0891b2` |
| green | `#f0fdf4 → #fff` | `#16a34a` |
| blue | `#eff6ff → #fff` | `#2563eb` |

Stat 图标块：`44×44`、圆角 `12`；数值约 `24px / 700`（KPI 值 `22px`）。

报告 meta 网格：默认 3 列；内块 `bg-muted`、圆角 `10`、padding `10×12`。

## 8. Tab / 按钮 / 表格 / 搜索

1. **Tab（钉死·规范样式）**：**不使用梯形 / 斜边 / SVG 外形 Tab**。一律用简洁分段页签：浅底轨道 `#F2F5FB` + 选中白底主色字、高 `32`、圆角 `6`、轻阴影（骨架 `.ly-card-tabs` / `.ly-card-tabs-segment` / `.ly-home-tabs`）。参考图或旧稿即使是梯形 Tab，也**必须改成**本样式；勿用固定宽长下划线、勿叠压斜切。禁止引用梯形 / SVG 外形 Tab 资源；新建与验收一律用规范分段页签。
2. **主按钮**：`brand-gradient` + 影 `0 4px 14px rgba(57,126,240,0.32)`；Hover 提亮 + 上浮 `1px`。次按钮：白底 + `brand-300` 描边。**禁用态统一写 HTML `disabled` 属性**（含 `.ly-btn` / `.ly-rich-btn`），样式用 `:disabled`；勿另写 `.is-disabled`。
3. **表格**：`.table-wrap` + `table.data`（`width: 100%`）；单元格水平 padding `12`；浅灰表头、**表头文字字重 `400`（不加粗）**、细分隔线、轻圆角容器；行 hover 浅底；偶数行可微差。操作列（通用表）：表头 `th.ops`、单元格 `td.ops`；`width: 1%` + `white-space: nowrap`，按内容收缩；右内边距与其它列同为 `12`。骨架列表（`ly-`）：末列操作用 `th.ly-ops` / `td.ly-ops` + `.ly-handle`，表头「操作」与操作按钮左对齐，列宽随该列最多操作按钮数，距表右缘 `16`（`padding-right: 16`）。表头按指标属性挂交互：可排序 `.ly-th-sort`（无序 / 升 / 降），可筛选 `.ly-th-filter` + `.ly-th-pop` 气泡；排序与筛选图标用标准 SVG（`12×12`、`fill="currentColor"`），禁止字符 `⇅` / `↑` / `↓` / `▽`。状态列 `.ly-tag` 高 `22`、背景宽随文案、单元格内左对齐（长短不一也左对齐）。细则见 `MIGRATE.md` §10。
4. **搜索栏（骨架 `.ly-search`）**：输入框前为**范围单选**（默认「全部」，气泡 `.ly-search-scope-pop` 展示选项，同时只选一项）。范围触发 `.ly-search-filter` 高 `32`，**描边** `1px solid rgba(51,51,51,0.1)`（`border-strong`）。输入高 `32`、占位「请输入」、**主题色内阴影**；其后查询主钮、重置次钮、「高级搜索」文字链（气泡详筛）。勿把范围做成多选，勿用原生 select 代替范围气泡。气泡本身不加这道控件描边。
5. **表单下拉（骨架 `.ly-field-select`）**：触发条高 `32`；选项层为**白色悬浮气泡** `.ly-select-pop`（白底、圆角 `8`、轻阴影），勿用系统原生 select 弹层。

## 9. AI 抽屉

| 项 | 规格 |
|----|------|
| 位置 | 右上/下边距 `12`；宽 `min(560px, 100vw-24px)` |
| 壳 | 圆角 `20`；渐变 `#b8d9ff → #c9d4ff → #ddd0ff`；影 `0 20px 50px rgba(99,102,241,0.22)` |
| 遮罩 | `rgba(15,23,42,0.28)` + `blur(2px)` |
| 入场 | `translateX(24px)` + fade，`0.28s` |
| ≤860 | 贴右边全高；圆角 `16 0 0 16` |

普通业务抽屉 / 弹窗：遮罩用 `colorBgMask`（§3.6），壳贴右或居中，上下拉满/按尺寸居中；骨架尺寸见 `MIGRATE.md`（抽屉宽约 `503`、弹窗约 `728×637`）。

## 10. 动效

| 场景 | 规格 |
|------|------|
| 通用时长 / 缓动 | `--dur: 0.22s`；`--ease: cubic-bezier(0.22, 1, 0.36, 1)` |
| page-card 进入 | 无；换页/切 Tab 原地替换，避免上浮与闪透明 |
| 可交互卡片 Hover | 上浮 `2px` + 阴影加深（panel 除外） |
| 主按钮 Hover | 提亮 + 上浮 `1px` |

### 10.1 动效 / 层级补充

| Token | Value | 用途 |
|-------|-------|------|
| motionDurationFast | `0.1s` | 小元素快速交互 |
| motionDurationMid | `0.2s` | 普通组件（接近 `--dur`） |
| motionDurationSlow | `0.3s` | 大元素、页面级（AI 抽屉入场可对齐） |
| motionEaseInOut | `cubic-bezier(0.645, 0.045, 0.355, 1)` | 标准进出 |
| motionEaseOut | `cubic-bezier(0.215, 0.61, 0.355, 1)` | 标准退出 |
| motionEaseOutCirc | `cubic-bezier(0.08, 0.82, 0.17, 1)` | 圆形退出 |
| zIndexBase | `0` | 基础 |
| zIndexPopupBase | `1000` | Dropdown / Tooltip / Popover / Modal / Drawer 基线 |
| opacityLoading | `0.65` | 加载态 |
| sizePopupArrow | `16px` | 弹出层箭头 |

本文已写死的过渡（如 `--dur` / AI 抽屉 `0.28s`）优先于上表。

## 11. 响应式

预览与骨架以桌面为主，**内容区宽度跟着浏览器走，内容区背景高度跟着内容走**。宽度：`.ly-main` `flex: 1; min-width: 0`。壳 `.ly-app` 为 `min-height: 100vh`（或 `100dvh`），高度可随内容增高。侧栏 `.ly-sidebar` `sticky`、`top: 0`、高 `100vh`（或 `100dvh`），不随内容滚走；菜单超出只滚 `.ly-nav`。顶栏 `.ly-topbar` `sticky`、`top: 24px`，留在视口顶部。`.ly-body` 与页面渐变背景 `height: auto`，背景底边对齐内容底边，禁止把内容卡背景拉成固定视口高。内容长于视口时，滚的是主栏里的页头和内容，侧栏与顶栏留在视口。禁止把页面锁成 `1080`，也禁止在壳上 `overflow: hidden` 裁掉超出部分。视口越过 `--bp-nav`（1200）时侧栏与展开态双向同步：≤1200 自动收为总宽 **64px**（图标区 `40`，logo `48×48`），>1200 自动展开为 **240px**；底栏折叠钮仍可手动切换。

| 断点 | 行为 |
|------|------|
| ≤1200 | 侧栏自动收为总宽 64（图标区 40，logo 48×48）；`.grid-4` / `.app-grid` → 2 列；`.dash-layout` / `.portrait-layout` → 单列；`.kpi-row` → 3 列；`.form-grid` / `.ly-form-grid` → 1 列；`.ly-card-grid` 四列及以上场景 → 2 列；`.score-row` → 2 列 |
| ≤960 | `.warn-kpi-grid` → 2 列；`.warn-level-grid` → 1 列 |
| ≤900 | 大纲对照 KPI → 2 列；图表区高度可收紧（约 `360px`） |
| ≤860 | `.content` / `.ly-main` 水平 padding → `16px`；`.ly-body` padding → `16px`；`.grid-2` / `.grid-3` → 1 列；`.kpi-row` → 2 列；`.report-meta-grid` → 2 列；`.ly-form-grid` / `.ly-card-grid` → 1 列；AI 抽屉贴边 |

### 11.1 完整断点表补充

业务若需 Ant 系完整栅格断点，可追加（**不替代**上表行为）：

| Token | Value | Range |
|-------|-------|-------|
| screenXS | `480px` | 480 – 575 |
| screenSM | `576px` | 576 – 767 |
| screenMD | `768px` | 768 – 991 |
| screenLG | `992px` | 992 – 1199 |
| screenXL | `1200px` | 1200 – 1599（对齐 `--bp-nav`） |
| screenXXL | `1600px` | 1600 – 1919 |
| screenXXXL | `1920px` | 1920+ |

## 12. 字体（补充）

### 12.1 字体族

| Token | Value |
|-------|-------|
| fontFamily | `-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, 'Noto Sans', 'PingFang SC', 'Microsoft YaHei', sans-serif` |
| fontFamilyCode | `'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, Courier, monospace` |

### 12.2 字号 / 行高 / 字重

| Token | Value | 用途 |
|-------|-------|------|
| fontSizeSM | `12px` | 小字、辅助、标签、Brand 副标题 |
| fontSize | `14px` | 正文、表格、表单、按钮、Nav label |
| fontSizeLG | `16px` | 区块标题、弹窗标题 |
| fontSizeXL | `20px` | 页面标题、关键数值（KPI 等仍按组件钉死值） |
| fontSizeHeading5 | `16px` | h5 |
| fontSizeHeading4 | `20px` | h4 |
| fontSizeHeading3 | `24px` | h3（Stat 数值等可更高） |
| fontSizeHeading2 | `30px` | h2 |
| fontSizeHeading1 | `38px` | h1 |
| fontSizeIcon | `12px` | 操作图标字号 |
| lineHeight | `1.5714` | 14px 正文 |
| lineHeightSM | `1.6667` | 12px 小字 |
| lineHeightLG | `1.5` | 16px |
| fontWeightRegular | `400` | 正文 |
| fontWeightStrong | `600` | 标题、选中、强调（Nav label 可用 `500`） |

侧栏 Brand 标题 `18px`、面包屑 `14px`、徽章 `12px` 等**组件钉死值**优先于上表。

### 12.3 图表字号（钉死）

图表内文字**遵循 §12.2 字号阶梯**，不另起一套，不用图表库默认字号，也不从参考图量出 `10` / `11` / `13` 等阶梯外的值。字色用 `text-1/2/3`，字重正文 `400`、强调 `600`。

| 图表文字 | 字号 | 对齐 |
|----------|------|------|
| 轴刻度、轴标签、图例、数据标签 | `12px` | `fontSizeSM` |
| 轴标题、tooltip 正文 | `14px` | `fontSize` |
| 图表标题 | `16px` | `fontSizeLG` |
| 图内强调数值 | `20px` | `fontSizeXL` |

统计卡 / KPI 上的数值仍用组件钉死值（Stat 约 `24px / 700`，KPI `22px`），不改成上表。色板见 §3.8，不因图表改主色。

## 13. 控件尺寸与圆角边框（补充）

### 13.1 控件高度

| Token | Value | 用途 |
|-------|-------|------|
| controlHeightXS | `16px` | 超小控件 |
| controlHeightSM | `24px` | 小按钮、小输入 |
| controlHeight | `32px` | **内容区默认钉死值**（骨架 `--ly-control-height`） |
| controlHeightLG | `40px` | 大按钮、大输入；内容区标准控件勿用 |
| controlInteractiveSize | `16px` | Checkbox、Radio |
| controlPaddingHorizontal | `12px` | 标准控件水平内边距 |
| controlPaddingHorizontalSM | `8px` | 小控件水平内边距 |
| controlOutline | `rgba(57,126,240,0.12)` | 主色聚焦外轮廓（按 brand-rgb） |
| controlOutlineWidth | `2px` | 聚焦外轮廓宽度 |
| colorErrorOutline | `rgba(255,38,5,0.06)` | 错误聚焦外轮廓 |
| colorWarningOutline | `rgba(255,215,5,0.1)` | 警告聚焦外轮廓 |

**多选框 Checkbox（钉死）**：尺寸 **`16×16`**（= `controlInteractiveSize`）；圆角 **`4px`**（`borderRadiusSM` / `--radius-sm`）；**未选 / 半选描边**为**主题色 15% 透明** `rgba(var(--color-brand-rgb), 0.15)`，白底；**选中**主色实心底 + 白对勾；**半选**（indeterminate）白底 + 同色描边 + 居中主色小方块。骨架见 `.ly-field-check` / 表勾选列 / 卡片勾选；换肤时描边与选中色随主色 Token 变。勿改尺寸或自创描边灰。

**输入框与按钮默认高度 = `controlHeight`（32px），严格优先**：`.ly-body`、抽屉主体内的 `.ly-btn`、单行输入、下拉、日期、搜索、分页、树节点行高、表单/抽屉底栏按钮，一律 `32px`。实现须引用 `--ly-control-height` / `controlHeight`；即便设计稿写 `40`/`28`，内容区标准输入/按钮仍落 `32`，不得裸写其它高度。

例外：顶栏换肤/通知 `36`、角色 `32`、用户 `36`（头像 `28`）、侧栏单个菜单 `.ly-nav-item` `40`、步骤条/分类标题 `40`、表头 `40`、Radio/Checkbox 点选尺寸 `16`、多行编辑区 `192` / 富文本编辑区 `175`、富文本工具条图标钮、圆形返回 `.ly-back` `28×28`、登录页控件。细则见 `MIGRATE.md` §10.1。

**状态标签色系（`.ly-tag`）**：按状态选修饰类，勿混色——进行中 `.ly-tag-processing`（主题蓝 `#397EF0` / 底 `#E6EDFF`）；完成/通过 `.ly-tag-success`（绿 `#23D688` / 底 `#F0FFF6`）；错误/不通过 `.ly-tag-error`（红 `#F53F3F` / 底 `#FFECE8`）；告警/提醒 `.ly-tag-warning`（橙 `#FF7D00` / 底 `#FFF7E8`）；禁用/未开始/暂停 `.ly-tag-muted`（灰 `#86909C` / 底 `#F2F3F5`）。高 `22`，左右内边距 `8`，圆角 `4`。**背景宽随文案长短**，列表状态列内左对齐，长短不一也左对齐。禁止固定宽 `40`、禁止拉满单元格。

### 13.2 圆角 / 边框补充

在 §2 圆角阶梯之外：

| Token | Value | 用途 |
|-------|-------|------|
| borderRadiusXS | `2px` | 极小圆角、Segmented 内部 |
| borderRadiusSM | `4px` | Tag、小控件（若与 `--radius` 阶梯并存，小控件优先 4–8） |
| borderRadius | `8px` | 基础控件（对齐 `--radius-sm`） |
| borderRadiusLG | `20px` | 大卡片 / 弹层（page-card 仍为 `24`） |
| lineWidth | `1px` | 基础边框 |
| lineWidthBold | `2px` | 强调边框 |
| lineWidthFocus | `3px` | 聚焦边框 |
| lineType | `solid` | 边框样式 |
