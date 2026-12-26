# 可迁移最小文件包

把本仓库 **`ly-` 骨架观感**带到其他项目：侧栏、顶栏四项、浮层白卡、简洁分段页签（**禁止梯形 Tab**）、换肤、列表/表单等页面类型。不携带业务 Mock 数据。

规格对照：[`DESIGN.md`](DESIGN.md)。页面类型与 markup 以 **第 10 节**为准。

---

## 1. Core（必拷）

从本仓库拷贝：

| 路径 | 作用 |
|------|------|
| `DESIGN.md` | 验收规格，防改偏 |
| `MIGRATE.md`（至少第 10 节） | 页面类型与 markup |

## 2. 不要拷 / 不要引用

- 业务 Mock、接口封装、真实路由
- 外部 PRD / 操作手册 / 仅作过程记录的草稿

## 3. 建议目录

```
your-project/
├── css/
│   └── ly.css
├── js/
│   └── ly.js
├── assets/                ← 按需
├── pages/                 ← 业务页
├── DESIGN.md
└── MIGRATE.md             ← 可只保留 §10
```

路径注意：HTML 中样式 / 脚本指向实际相对路径。

## 4. 最小接入步骤

1. 拷贝 §1 Core 到新项目并修正相对路径  
2. 按第 10 节改标题、列、字段与文案；**不改**基础组件类名与视觉钉死项  
3. 对照 [`DESIGN.md`](DESIGN.md) 与 §10.5 验收  

## 5. 换肤与顶栏（摘要）

- 主题 id **仅** `azure`（默认，去掉属性）/ `teal` / `violet` / `amber` / `rose`；只改主色变量  
- 顶栏右侧四项顺序钉死：**换肤 → 通知 → 角色 → 个人信息**（见 `DESIGN.md` §6.1）  
- 细则见第 10 节

---

## 10. Figma 页面骨架

本节是后台页骨架的唯一 markup 来源。类名一律用 `ly-` 前缀；生成页面只读本节，不另起一套类名。

生成页面时读这一节，按类型套壳；业务文案用占位或用户给定文案。

### 10.0 硬性规则：基础组件优先；参考只取内容

与 [`DESIGN.md`](DESIGN.md) §0.5 / §3.4 一致，生成 / 改骨架时必须遵守：

1. **基础组件优先（钉死）**：本节已有的基础组件（`.ly-btn`、`.ly-field-*`、`.ly-search`、`.ly-tag`、`.ly-tree`、`.ly-steps`、`.ly-th-*`、`.ly-card-tabs` / `.ly-home-tabs` 等）**优先使用**。资料或参考图中的控件若与本基础组件冲突，**必须使用本基础组件的样式与结构**。基础样式已有的，**不可自创**另一套组件或外观。
2. **禁止梯形 Tab**：页签只用 `.ly-card-tabs` / `.ly-card-tabs-segment` / `.ly-home-tabs`（浅底轨道 + 白底选中、高 `32`）。参考图 / Figma 即使画成梯形、斜边或 SVG 外形 Tab，也**一律改成**本规范样式；勿使用梯形 / SVG 外形 Tab，勿叠压斜切、勿固定宽长下划线。
3. **字号、颜色、间距、圆角、高度**等基础视觉值，**严格按本套规定**（`DESIGN.md` + 本节已钉死尺寸）。不得自创，不得用参考图上的测得值覆盖。**图表字号同样遵循** `DESIGN.md` §12.2 / §12.3：轴刻度、图例、数据标签 `12`，轴标题与 tooltip `14`，图表标题 `16`，图内强调数值 `20`；禁止图表库默认字号或 `10` / `11` / `13`。Stat / KPI 数值仍用组件钉死值。
4. **用户提供资料、参考图、截图、Figma 或其它设计文件时**：只使用其中的**内容**（页面类型、模块与字段、列与树、文案意图、交互意图）；**组件选型与字号 / 颜色 / 间距 / 圆角 / 高度等一律采用本套基础组件与 DESIGN（及本节钉死项）**。
5. 参考稿与规范冲突时（如稿面按钮高 40、输入像 28、间距非 16/24、梯形 Tab、或控件形态不同）：**以本基础组件与规范为准**，内容仍按参考组装。
6. **顶栏右侧四项固定（新系统必有，不可改形态）**：`.ly-topbar-actions` 必须含且顺序为 **换肤 → 通知 → 角色 → 个人信息**（`.ly-theme` / `.ly-topbar-notice` / `.ly-topbar-role` / `.ly-topbar-user`）。气泡为白透明度纵向渐变 `65% → 90%`（`linear-gradient(180deg, rgba(255,255,255,0.65), rgba(255,255,255,0.9))`）+ 描边 `1px solid #fff` + 软影；面包屑同此底。换肤 36 圆 + 调色盘、通知 36 圆 + 铃铛（未读红点）、角色高 32 主色字且**右侧实心下拉三角**、用户高 36（头像 28 主色底白字 + 姓名，**不放下拉三角**）。禁止省略、调序、改成文字 chip 或自创样式。细则 `DESIGN.md` §6.1。换肤主题 id 仅 `teal` / `violet` / `amber` / `rose`（默认 `azure` 不写属性），只改主色变量；禁止自创主题 id。

**骨架默认与换肤主色（`ly-`）**

| id | primary | bg | soft | rgb |
|----|---------|-----|------|-----|
| `azure`（默认） | `#397EF0` | `#E6EDFF` | `#F0F5FF` | `57, 126, 240` |
| `teal` | `#0D9488` | `#E6F7F4` | `#F0FAF8` | `13, 148, 136` |
| `violet` | `#7C5CFC` | `#F0ECFF` | `#F7F5FF` | `124, 92, 252` |
| `amber` | `#D97706` | `#FFF7E8` | `#FFFBF0` | `217, 119, 6` |
| `rose` | `#E11D48` | `#FFE8EE` | `#FFF0F3` | `225, 29, 72` |

### 10.1 共用尺寸

**输入框与按钮默认高度严格 `32px`**（CSS 变量 `--ly-control-height`，对齐 `controlHeight`）。内容区以 **32 优先**：即便参考图或稿面写成 `40`/`28` 或其它值，标准 `.ly-btn`、单行输入、下拉、日期仍落 `32`。适用范围：`.ly-btn`（主/次/危险/禁用）、单行输入、下拉、日期、搜索输入与查询/重置、分页按钮、树节点行高、表单底栏按钮、上传文件按钮。生成骨架时不得写成 `28`/`40` 或裸写其它高度。

例外（不套 32）：顶栏换肤/通知圆钮 `36`、角色胶囊 `32`、用户胶囊 `36`（头像 `28`）、面包屑胶囊 `36`、侧栏单个菜单 `.ly-nav-item` `40`、步骤条 / 分类标题 `40`、表头 `40`、Radio/Checkbox 点选 `16`（多选框另见下：圆角 `4`、未选描边主题色 15%）、**多行 `.ly-field-textarea` 编辑区 `192`**、**富文本 `.ly-rich textarea` 编辑区 `175`（占位「请输入」）**、富文本工具条图标钮、圆形返回 `.ly-back` `28`、登录页输入与主按钮、卡片筛选胶囊内高 `28`。二者高度勿混用。

**多选框 Checkbox（钉死）**：`16×16`；圆角 `4px`；未选 / 半选描边 `rgba(var(--color-brand-rgb), 0.15)`（主题色 15%）；选中主色底 + 白对勾；半选白底 + 居中主色小方块。表勾选列、表单 `.ly-field-check`、卡片勾选、登录「记住密码」同规。

| 区域 | 值 | 来源 |
|------|----|------|
| 画布 | `1920×1080` / `1440×900` **只作设计参照**。页面宽随浏览器：`.ly-main` `flex: 1; min-width: 0`，内容区 `width: 100%`。壳 `min-height: 100vh`。侧栏 `.ly-sidebar` `position: sticky; top: 0; height: 100vh`（或 `100dvh`）、`align-self: flex-start`，不跟页面拉高、不随内容滚走；菜单超出只滚 `.ly-nav`。顶栏 `.ly-topbar` `position: sticky; top: 24px`，层叠高于页头与内容卡，面包屑与右侧四项留在视口顶部，不新做顶栏实心底。**内容区背景随内容高度**：`.ly-body` 与页面渐变 `height: auto`，不把白卡或背景拉成固定视口高；内容长于视口时，滚的是主栏里的页头和内容，侧栏与顶栏留在视口。禁止把页面、表格、卡片网格锁成 `1920` / `1592` / `1080` | `1920*1080布局`、`1440*900布局` |
| 输入/按钮默认高 | **`32` 严格优先**（`--ly-control-height`） | 全局（按钮 / 输入 / 下拉 / 日期 / 搜索 / 分页 / 树行）；参考图/稿面其它高度不覆盖 |
| 顶栏 | 高 `40`；主栏顶距 `24`；右侧换肤/通知 `36`、角色 `32`、用户 `36`（见 §6.1） | 各后台页 |
| 侧栏展开 | 宽 `240`；背景**透明**（渐变透出，不铺实白）。品牌区 logo / 系统名（标题字号 `18`）/ 学校名（副标题 `12`）**竖排**，三项在侧栏内**水平居中**（展开态不得改成横排，也不得左对齐）。导航按分类包进 `.ly-nav-group`（浅色底 `rgba(255,255,255,0.25)`、圆角 `16`、内边距 `6 6 8`），标题 `.ly-nav-group-label` `12px` / `#999`。单个菜单 `.ly-nav-item` 高 **`40`**。仅有下级才渲染 `.ly-nav-arrow`；无下级不带展开/收起图标，默认不带下钻图标 | `Navigation/LeftnavBar` |
| 侧栏收起 | 最左侧内容区总宽 **`64`**；导航图标区宽 **`40`**（在 64 内水平居中）；logo **`48×48`**（隐藏系统名与副标题） | `1920*1080-3布局` |
| 导航选中 | `.ly-nav-item.is-current` 背景圆角 **`8px`**（非胶囊） | 侧栏菜单 |
| 右栏内容区 | `.ly-main`：顶 **`24`**、左距导航 **`16`**、右距画布 **`24`**、底 **`24`**；栏间 `gap` **`16`**；顶栏面包屑与用户栏、页头卡、内容卡同宽左右对齐 | 各后台页 |
| 面包屑 | 在顶栏内、高 `36`、字号 `14`；与用户栏共同撑满 `.ly-main` 内容宽。白底纵向渐变透明度 `65% → 90%`，描边 `1px solid #fff`（与换肤、信息一栏同，见 DESIGN §6.1） | 顶栏内 |
| 内容左缘 | 不写死坐标。展开时为侧栏 `240` + 间距 `16` 之后的剩余宽；带树时标题通栏，右栏 `flex: 1` | 标题、工具条、表格 |
| 页面标题 | 全局 `.ly-page-head` 为**独立白卡片**（与内容卡分开）。标题一行 `24/32`，辅助说明单独一行 `14/22`，内边距约 `20×24`，与内容卡间距 `16`。下钻页标题行前有圆形返回 `.ly-back` `28×28` | 表单页 / 列表页 |
| 搜索 | `.ly-search`：范围单选「全部」（触发 `.ly-search-filter` 高 `32`、描边 `1px solid rgba(51,51,51,0.1)`；气泡 `.ly-search-scope-pop`，同时只选一项）+ 输入（高 `32`、主题色内阴影）+ 查询 + 重置 + 「高级搜索」文字链（气泡详筛） | 工具条右侧 / catalog 筛选条 |
| 表头 | 高 `40`，文字字重 **`400`（不加粗）**。按列属性挂图标：可排序 `.ly-th-sort`，可筛选 `.ly-th-filter` + `.ly-th-pop`；图标为标准 SVG（见下），禁止字符代替。无排序/筛选的列用 `<span class="ly-th">` | 列表 / 带树列表 |
| 无树列表 | 表宽 **`100%`**（随内容卡，不写 `1592`），高度随行数（不锁 `728`）；工具条高 `32`（主 / 次 / 禁用次 / 危险，间距 `8`）；分页与表同宽 | 列表页 `3:11165` |
| 单元格 | 状态标签 `.ly-tag` 高 `22`、背景宽随文案、列内左对齐，色系按状态（见下）；开关 `28×16`；文件名 `#397EF0`；操作列见下 | 列表页表格 |
| 带树 | 标题通栏；树卡片宽 `260`，**高度随主栏剩余视口**（不锁 `872`），树内超出时自身滚动；与右栏间距 `24`；工具条只在右栏；分页左统计、右翻页 | 带树列表页 `3:11952` |
| 表单 | 圆形返回 `28`；标题 `24/32`；内容卡内边距 `24`、**白卡背景高度随当前步字段**（`height: auto`，不拉满视口；超出则页面滚动，禁止裁切）。**一次只显示当前步**：步骤条箭头固定向右；点步骤或底栏「上一步 / 下一步」切换对应 `.ly-step-panel`，其余步 `hidden`。骨架各步面板都要写上，字段类型仍覆盖两段分类、输入、下拉、单日、日期区间、多行、单选、多选、上传图片、上传文件、富文本、底栏四按钮。步骤条高 `40`、宽 `100%`；分类标题高 `40`；双列 `1fr 1fr`、行距 `16`、列间距 `clamp(24,5%,80)`、字段高 `78`；必填 `*` 红色；输入/下拉/日期高钉死 `32`、宽 `100%`；底栏四按钮高 `32`、间距 `8` | 下钻表单页带步骤条 `3:12351` |
| 卡片列表 | 网格宽 **`100%`**、间距 `16`（卡片与卡内标题、描述 `margin: 0`），列用 `minmax(0, 1fr)`，不写死 `1592`。桌面参照：`brief` 四列、最小高 `108`；`action` 四列、最小高 `212`；`cover` 七列、最小高 `251`；`summary` 四列、最小高 `180`；`catalog` 五列、最小高 `104`。窄屏按 DESIGN §11 减列 | 卡片列表页 `13:13584` / `13:14218` / `13:15730` / `13:14826` / `13:15156` |
| 抽屉 | 宽 `503`、贴右全高；头 `48`；底 `64`；内容单列宽 `440` | 抽屉表单 `3:11371` |
| 弹窗 | `728×637` | `Feedback/Modal` |
| 登录页 | 全屏背景图；左上 logo + 校名 + 系统名；左中愿景文案；右卡约 `420×520`；输入与主按钮宽约 `320`、高 `48` | 登录页帧 |

布局变体：`layout-1` 顶栏下直接内容（y=`80` = 顶距 24 + 顶栏 40 + gap 16）；`layout-2` 先标题带再内容（页头同 y=`80`；列表 / 树 / 表单 / 卡片列表）；`layout-3` 侧栏收起。

### 10.2 页面类型

| 类型 | 帧 | 内容区 |
|------|----|--------|
| `login` | 登录页 | 无后台壳 |
| `home` | 主页 / 工作台 | 12 栏栅格；首行 4 枚浅色渐变小卡（能加渐变就加渐变，tone 见 `DESIGN.md` §7）；模块间距 `24`；形式不固定 |
| `list` | 列表页 | 标题带 + 工具条 + 通栏表（含状态 / 开关 / 文件 / 操作）+ 分页 |
| `card-list` | 卡片列表页 | 同一壳，按 `data-scene` 选卡：`brief` 名称说明、`action` 带操作、`cover` 封面、`summary` 摘要、`catalog` 筛选目录 |
| `tree-list` | 带树列表页 | 标题通栏 + 左树卡片 `260` + 右栏工具条 / 表 / 分页 |
| `form` | 下钻表单页带步骤条 | 返回标题 + 向右箭头步骤条 + **仅当前步**表单 + 底栏四按钮。点步骤或上一步/下一步切换，不一次展开全部步骤 |
| `form-steps` | 同上 | 不另写。默认表单已含步骤条 |
| `drawer` | 抽屉表单 | 叠在列表上。壳共用；`detail` 放少量详情，`edit` 放少量配置或编辑 |
| `modal` | 弹窗表单 | 叠在列表上，居中弹窗 |

### 10.3 HTML 骨架（类名必须对齐）

后台页先放壳。`data-layout` 取 `layout-1` / `layout-2` / `layout-3`，`data-page` 取上表类型。下面只示意侧栏和顶栏，列表内容用后面的整页，不要把空的 `.ly-body` 当列表。

```html
<div class="ly-app" data-layout="layout-2">
  <aside class="ly-sidebar" id="ly-sidebar">
    <div class="ly-brand"><!-- 展开 logo 66×66；收起 48×48 --></div>
    <nav class="ly-nav">
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item is-current"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
        <button type="button" class="ly-nav-item is-branch"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span><span class="ly-nav-arrow" aria-hidden="true"></span></button>
      </div>
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
      </div>
    </nav>
    <button type="button" class="ly-collapse" id="ly-collapse">收起</button>
  </aside>
  <div class="ly-main">
    <header class="ly-topbar">
      <div class="ly-breadcrumb">首页 / <strong>当前页</strong></div>
            <div class="ly-topbar-actions">
        <div class="ly-theme">
          <button type="button" class="ly-theme-trigger" aria-label="换肤" title="换肤" aria-expanded="false" aria-haspopup="listbox"><span class="ly-theme-icon" aria-hidden="true"></span></button>
          <div class="ly-theme-pop" role="listbox" aria-label="选择主题颜色" hidden>
            <button type="button" class="ly-theme-swatch" data-theme-set="azure" role="option" aria-label="azure" title="azure"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="teal" role="option" aria-label="teal" title="teal"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="violet" role="option" aria-label="violet" title="violet"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="amber" role="option" aria-label="amber" title="amber"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="rose" role="option" aria-label="rose" title="rose"></button>
          </div>
        </div>
        <button type="button" class="ly-topbar-notice has-unread" aria-label="通知" title="通知"><span class="ly-topbar-notice-icon" aria-hidden="true"></span><span class="ly-topbar-notice-dot" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-role" aria-label="角色 任课教师" aria-haspopup="true" aria-expanded="false">任课教师<span class="ly-topbar-role-caret" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-user" aria-label="个人信息 张建校"><span class="ly-avatar" aria-hidden="true">张</span><span class="ly-topbar-user-name">张建校</span></button>
      </div>
    </header>
    <!-- 有标题时：.ly-page-head 独立白卡插在此处，再接 .ly-body -->
    <div class="ly-body" id="ly-body"></div>
  </div>
</div>
```

页面标题是全局组件 `.ly-page-head`，做成**独立圆角白卡片**，与下方 `.ly-body` 内容卡分开，中间露出页面渐变背景。标题一行，辅助说明单独一行，两行不要并排。结构顺序：顶栏面包屑 → 页头卡 → 内容卡（工具条 → 内容 → 分页）。列表、带树、以及要标题的卡片列表都用这一版。下钻页（表单）在标题行前加返回，返回不写路由。

```html
<header class="ly-page-head">
  <h1>一级页面标题名称</h1>
  <p>辅助标题说明文字…</p>
</header>
<div class="ly-body">
  <!-- 工具条 / 表格 / 表单等，不含页头 -->
</div>
```

下钻页：

```html
<header class="ly-page-head">
  <div class="ly-page-title">
    <button type="button" class="ly-back" aria-label="返回"></button>
    <h1>页面标题名称</h1>
  </div>
  <p>辅助标题说明文字…</p>
</header>
```

页头卡：白底、圆角 `16`、内边距 `20×24`、轻阴影；与内容卡间距 `16`。标题 `24px` / 行高 `32` / `700`。辅助说明 `14px` / 行高 `22`，与标题间距约 `6`。返回为圆形 `.ly-back` `28×28`（浅灰描边 + 左向细箭头），只出现在标题行。

全局单元格。无树列表和带树列表都只用这些类，不要另写状态、开关、文件或操作。

| 类 | 规格 |
|----|------|
| `.ly-tag` | 状态标签。高 `22`，圆角 `4`，左右内边距 `8`。**背景宽随文案长短**（`width: fit-content`），禁止固定宽 `40`、禁止拉满单元格。列表状态列内左对齐，长短不一也左对齐。**按状态选色系**（须加修饰类）：进行中 `.ly-tag-processing` 主题蓝底 `#E6EDFF` / 字 `#397EF0`；完成/通过 `.ly-tag-success`（默认同此）绿底 `#F0FFF6` / 字 `#23D688`；错误/不通过 `.ly-tag-error` 红底 `#FFECE8` / 字 `#F53F3F`；告警/提醒 `.ly-tag-warning` 橙底 `#FFF7E8` / 字 `#FF7D00`；禁用/未开始/暂停 `.ly-tag-muted` 灰底 `#F2F3F5` / 字 `#86909C`。勿混用色系 |
| `.ly-switch` | 开关。`DataEntry/Switch`，Size=小，`28×16`。开态加 `is-on`。帧的表头写成「年龄」，骨架列名用「开关」 |
| `.ly-file` | 文件。`16px` 图标 + 文件名，字色 `#397EF0`。帧的表头写成「图表」 |
| `.ly-ops` / `.ly-handle` | 操作列。表头「操作」与操作按钮**左对齐**；列宽随该列**最多操作按钮数**收缩（`width: 1%` + nowrap，勿写死 156）；最后一列为操作列时单元格 `padding-right: 16`（距表右缘 16）。字色 `#397EF0`，分隔符 `\|` |
| `.ly-th` / `.ly-th-sort` / `.ly-th-filter` | 表头交互。**表头文字字重 `400`，禁止加粗。** 按**指标属性**决定：可排序列用 `button.ly-th.ly-th-sort` + 排序 SVG `.ly-th-ico-sort`（`data-sort`：`none` → `asc` → `desc` → `none`，同时仅一列生效）；可筛选列用 `button.ly-th.ly-th-filter` + 筛选 SVG `.ly-th-ico-filter`，同格内 `.ly-th-pop` 气泡单选筛选项（选非「全部」加 `is-filtered`）；无排序/筛选列用 `<span class="ly-th">`。勾选列、操作列不加图标。图标 `12×12`、`fill="currentColor"`，禁止用 `⇅` `↑` `↓` `▽` 或 CSS `::after` 字符代替 |
| `.ly-thumb` | 图片。`40×40`，底 `#D9D9D9` |
| `.ly-spark` | 迷你图。`30×11`，不另起样式 |

无树列表（`list`）整页套用。没有树的列表用这一套，不要再拼一版表。

```html
<div class="ly-app" data-layout="layout-2" data-page="list">
  <aside class="ly-sidebar" id="ly-sidebar">
    <div class="ly-brand"><!-- 展开 logo 66×66；收起 48×48 --></div>
    <nav class="ly-nav">
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item is-current"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
        <button type="button" class="ly-nav-item is-branch"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span><span class="ly-nav-arrow" aria-hidden="true"></span></button>
      </div>
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
      </div>
    </nav>
    <button type="button" class="ly-collapse" id="ly-collapse">收起</button>
  </aside>
  <div class="ly-main">
    <header class="ly-topbar">
      <div class="ly-breadcrumb">当前位置：<strong>一级页面</strong></div>
            <div class="ly-topbar-actions">
        <div class="ly-theme">
          <button type="button" class="ly-theme-trigger" aria-label="换肤" title="换肤" aria-expanded="false" aria-haspopup="listbox"><span class="ly-theme-icon" aria-hidden="true"></span></button>
          <div class="ly-theme-pop" role="listbox" aria-label="选择主题颜色" hidden>
            <button type="button" class="ly-theme-swatch" data-theme-set="azure" role="option" aria-label="azure" title="azure"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="teal" role="option" aria-label="teal" title="teal"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="violet" role="option" aria-label="violet" title="violet"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="amber" role="option" aria-label="amber" title="amber"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="rose" role="option" aria-label="rose" title="rose"></button>
          </div>
        </div>
        <button type="button" class="ly-topbar-notice has-unread" aria-label="通知" title="通知"><span class="ly-topbar-notice-icon" aria-hidden="true"></span><span class="ly-topbar-notice-dot" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-role" aria-label="角色 任课教师" aria-haspopup="true" aria-expanded="false">任课教师<span class="ly-topbar-role-caret" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-user" aria-label="个人信息 张建校"><span class="ly-avatar" aria-hidden="true">张</span><span class="ly-topbar-user-name">张建校</span></button>
      </div>
    </header>
    <header class="ly-page-head">
      <h1>一级页面标题名称</h1>
      <p>辅助标题说明文字…</p>
    </header>
    <div class="ly-body">
      <div class="ly-toolbar">
        <div class="ly-toolbar-start">
          <button type="button" class="ly-btn ly-btn-primary">主按钮</button>
          <button type="button" class="ly-btn">次按钮</button>
          <button type="button" class="ly-btn" disabled>次按钮</button>
          <button type="button" class="ly-btn ly-btn-danger">危险按钮</button>
        </div>
        <div class="ly-search">
          <div class="ly-search-scope">
            <button type="button" class="ly-search-filter" aria-expanded="false" aria-haspopup="listbox">
              <span class="ly-search-filter-label">全部</span>
            </button>
            <div class="ly-search-scope-pop" role="listbox" hidden>
              <button type="button" class="ly-search-scope-opt is-current" role="option">全部</button>
              <button type="button" class="ly-search-scope-opt" role="option">名称</button>
              <button type="button" class="ly-search-scope-opt" role="option">姓名</button>
            </div>
          </div>
          <label class="ly-search-field">
            <input type="search" placeholder="请输入" />
            <span class="ly-search-ico" aria-hidden="true"></span>
          </label>
          <button type="button" class="ly-btn ly-btn-primary ly-search-submit">查询</button>
          <button type="button" class="ly-btn ly-search-reset">重置</button>
          <div class="ly-search-advanced">
            <button type="button" class="ly-search-advanced-trigger">高级搜索</button>
            <div class="ly-search-pop" hidden>
              <div class="ly-search-pop-grid">
                <label class="ly-field ly-field-select is-optional"><span>条件一</span><select><option>请选择</option></select></label>
                <label class="ly-field ly-field-select is-optional"><span>条件二</span><select><option>请选择</option></select></label>
                <label class="ly-field ly-field-input is-optional"><span>条件三</span><input placeholder="请输入" /></label>
                <label class="ly-field ly-field-input is-optional"><span>条件四</span><input placeholder="请输入" /></label>
              </div>
              <div class="ly-search-pop-ft">
                <button type="button" class="ly-btn ly-search-pop-close">取消</button>
                <button type="button" class="ly-btn ly-btn-primary ly-search-pop-close">确定</button>
              </div>
            </div>
          </div>
        </div>
      </div>
      <div class="ly-table">
        <!-- DataDisplay/Table：宽 100% 随内容卡，表头 40，行高 60；可排序/筛选列挂图标 -->
        <table>
          <thead>
            <tr>
              <th class="ly-col-check"></th>
              <th><span class="ly-th">序号</span></th>
              <th>
                <button type="button" class="ly-th ly-th-sort" data-sort="none" aria-label="按名称排序">
                  名称<svg class="ly-th-ico ly-th-ico-sort" viewBox="0 0 12 12" width="12" height="12" fill="currentColor" aria-hidden="true"><path class="ly-th-sort-up" d="M6 1.75 8.6 4.6H3.4L6 1.75z"/><path class="ly-th-sort-down" d="M6 10.25 3.4 7.4h5.2L6 10.25z"/></svg>
                </button>
              </th>
              <th><span class="ly-th">图片</span></th>
              <th>
                <button type="button" class="ly-th ly-th-sort" data-sort="none" aria-label="按姓名排序">
                  姓名<svg class="ly-th-ico ly-th-ico-sort" viewBox="0 0 12 12" width="12" height="12" fill="currentColor" aria-hidden="true"><path class="ly-th-sort-up" d="M6 1.75 8.6 4.6H3.4L6 1.75z"/><path class="ly-th-sort-down" d="M6 10.25 3.4 7.4h5.2L6 10.25z"/></svg>
                </button>
              </th>
              <th><span class="ly-th">证件号</span></th>
              <th>
                <button type="button" class="ly-th ly-th-filter" aria-expanded="false" aria-label="按性别筛选">
                  性别<svg class="ly-th-ico ly-th-ico-filter" viewBox="0 0 12 12" width="12" height="12" fill="currentColor" aria-hidden="true"><path d="M1.4 2h9.2L7.3 6.05v3.15L4.7 10.4V6.05L1.4 2z"/></svg>
                </button>
                <div class="ly-th-pop" hidden>
                  <button type="button" class="ly-th-pop-opt is-current">全部</button>
                  <button type="button" class="ly-th-pop-opt">女</button>
                  <button type="button" class="ly-th-pop-opt">男</button>
                </div>
              </th>
              <th>
                <button type="button" class="ly-th ly-th-filter" aria-expanded="false" aria-label="按状态筛选">
                  状态<svg class="ly-th-ico ly-th-ico-filter" viewBox="0 0 12 12" width="12" height="12" fill="currentColor" aria-hidden="true"><path d="M1.4 2h9.2L7.3 6.05v3.15L4.7 10.4V6.05L1.4 2z"/></svg>
                </button>
                <div class="ly-th-pop" hidden>
                  <button type="button" class="ly-th-pop-opt is-current">全部</button>
                  <button type="button" class="ly-th-pop-opt">标签</button>
                </div>
              </th>
              <th><span class="ly-th">开关</span></th>
              <th><span class="ly-th">文件</span></th>
              <th class="ly-spark-col"></th>
              <th class="ly-ops">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td class="ly-col-check"><input type="checkbox" /></td>
              <td>1</td>
              <td>名称</td>
              <td><span class="ly-thumb"></span></td>
              <td>姓名</td>
              <td>证件号</td>
              <td>女</td>
              <td><span class="ly-tag ly-tag-success">已完成</span></td>
              <td><button type="button" class="ly-switch" aria-pressed="false"></button></td>
              <td><a class="ly-file" href="#">文件.pdf</a></td>
              <td><span class="ly-spark"></span></td>
              <td class="ly-ops">
                <div class="ly-handle">
                  <button type="button">编辑</button>
                  <span class="ly-handle-sep">|</span>
                  <button type="button">删除</button>
                  <span class="ly-handle-sep">|</span>
                  <button type="button">查看</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="ly-pager">
        <span class="ly-pager-summary">当前 1–15 条 总数 14 条</span>
        <div class="ly-pager-controls"><!-- 分页器 + 条数 + 跳页 --></div>
      </div>
    </div>
  </div>
</div>
```

无树列表尺寸：页头为独立白卡（标题 `24/32`、说明 `14/22`、内边距 `20×24`），与内容卡间距 `16`。工具条在内容卡内，左按钮组 + 右侧 `.ly-search`（范围单选「全部」气泡，触发条描边 `1px solid rgba(51,51,51,0.1)` + 输入高 `32` 主题色内阴影 + 查询 + 重置 + 「高级搜索」文字链气泡）。表宽 `100%`（随内容卡，不写死 `1592`），与工具条间距 `16`。表头文字字重 `400`（不加粗）。可排序列用上下三角 SVG，可筛选列用漏斗 SVG；无序时两三角同为 `#86909C`，升序上三角主色、降序下三角主色，另一三角 `#C9CDD4`；筛选未激活 `#86909C`，`is-filtered` 为主色。勾选列宽 `51`，序号列宽 `60`，名称列宽 `199`。分页与表同宽，高 `32`，左统计、右翻页。

带树列表（`tree-list`）整页套用。列表页只要有树，就用这一套，不要在普通 `list` 上再加一列树。标题带在分栏外面，通栏；工具条、表、分页只在右栏。

```html
<div class="ly-app" data-layout="layout-2" data-page="tree-list">
  <aside class="ly-sidebar" id="ly-sidebar">
    <div class="ly-brand"><!-- 展开 logo 66×66；收起 48×48 --></div>
    <nav class="ly-nav">
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item is-current"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
        <button type="button" class="ly-nav-item is-branch"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span><span class="ly-nav-arrow" aria-hidden="true"></span></button>
      </div>
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
      </div>
    </nav>
    <button type="button" class="ly-collapse" id="ly-collapse">收起</button>
  </aside>
  <div class="ly-main">
    <header class="ly-topbar">
      <div class="ly-breadcrumb">当前位置：一级页面 / <strong>二级页面</strong></div>
            <div class="ly-topbar-actions">
        <div class="ly-theme">
          <button type="button" class="ly-theme-trigger" aria-label="换肤" title="换肤" aria-expanded="false" aria-haspopup="listbox"><span class="ly-theme-icon" aria-hidden="true"></span></button>
          <div class="ly-theme-pop" role="listbox" aria-label="选择主题颜色" hidden>
            <button type="button" class="ly-theme-swatch" data-theme-set="azure" role="option" aria-label="azure" title="azure"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="teal" role="option" aria-label="teal" title="teal"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="violet" role="option" aria-label="violet" title="violet"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="amber" role="option" aria-label="amber" title="amber"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="rose" role="option" aria-label="rose" title="rose"></button>
          </div>
        </div>
        <button type="button" class="ly-topbar-notice has-unread" aria-label="通知" title="通知"><span class="ly-topbar-notice-icon" aria-hidden="true"></span><span class="ly-topbar-notice-dot" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-role" aria-label="角色 任课教师" aria-haspopup="true" aria-expanded="false">任课教师<span class="ly-topbar-role-caret" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-user" aria-label="个人信息 张建校"><span class="ly-avatar" aria-hidden="true">张</span><span class="ly-topbar-user-name">张建校</span></button>
      </div>
    </header>
    <header class="ly-page-head">
      <h1>二级页面标题名称</h1>
      <p>辅助标题说明文字…</p>
    </header>
    <div class="ly-body">
      <div class="ly-split">
        <aside class="ly-tree">
          <label class="ly-tree-search">
            <input type="search" placeholder="请输入搜索" />
            <span class="ly-tree-search-ico" aria-hidden="true"></span>
          </label>
          <nav class="ly-tree-nav" role="tree">
            <div class="ly-tree-node is-branch is-open">
              <button type="button" class="ly-tree-item">
                <i class="ly-tree-caret" data-tree-toggle aria-hidden="true"></i>
                <i class="ly-tree-ico ly-tree-ico-folder" aria-hidden="true"></i>
                <span class="ly-tree-label">一级节点</span>
                <i class="ly-tree-more" role="presentation" aria-hidden="true"></i>
              </button>
              <div class="ly-tree-children">
                <button type="button" class="ly-tree-item is-leaf is-current">
                  <i class="ly-tree-spacer" aria-hidden="true"></i>
                  <i class="ly-tree-ico ly-tree-ico-file" aria-hidden="true"></i>
                  <span class="ly-tree-label">末级节点</span>
                </button>
              </div>
            </div>
          </nav>
        </aside>
        <div class="ly-split-main">
          <div class="ly-toolbar">
            <div class="ly-toolbar-start">
              <button type="button" class="ly-btn ly-btn-primary">主按钮</button>
              <button type="button" class="ly-btn">次按钮</button>
              <button type="button" class="ly-btn">次按钮</button>
              <button type="button" class="ly-btn ly-btn-danger">危险按钮</button>
            </div>
            <div class="ly-search"><!-- 同列表：范围单选气泡 + 主题色内阴影输入 + 查询/重置 + 高级搜索文字链 --></div>
          </div>
          <div class="ly-table">
            <!-- DataDisplay/Table：表头 40，行高 60。操作列用全局 .ly-handle -->
            <table>
              <thead>
                <tr>
                  <th>列</th>
                  <th class="ly-ops">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>占位</td>
                  <td class="ly-ops">
                    <div class="ly-handle">
                      <button type="button">编辑</button>
                      <span class="ly-handle-sep">|</span>
                      <button type="button">删除</button>
                      <span class="ly-handle-sep">|</span>
                      <button type="button">查看</button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="ly-pager">
            <span class="ly-pager-summary">当前 1–15 条 总数 14 条</span>
            <div class="ly-pager-controls"><!-- 分页器 + 条数 + 跳页 --></div>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>
```

带树尺寸：页头通栏独立白卡（标题 `24/32`、说明 `14/22`），与内容卡间距 `16`。内容卡内树宽 `260`，高度随主栏剩余视口（不锁 `872`），超出在树内滚动。树内缩左 `16`、顶 `12`。树顶搜索高 `32`、占位「请输入搜索」。行高 `32`，下级缩进 `16`。树与右栏间距 `24`，右栏 `flex: 1; min-width: 0`（宽随剩余内容区，不写死 `1332`）。工具条高 `32`，按钮间距 `8`。工具条下 `16` 为表。分页高 `32`，左统计、右翻页。

**树图标（固定，勿另造一套）**

| 元素 | 类 | 尺寸 | 色 / 态 |
|------|----|------|---------|
| 展开三角 | `.ly-tree-caret`（可加 `data-tree-toggle`） | `14` | `#86909C`；收起朝右，父节点 `is-open` 时旋转 `90°` 朝下 |
| 末级占位 | `.ly-tree-spacer` | `14` | 透明，与 caret 对齐 |
| 文件夹 | `.ly-tree-ico.ly-tree-ico-folder` | `16` | 主色 `#397EF0`（有下级节点必用） |
| 文件 | `.ly-tree-ico.ly-tree-ico-file` | `16` | `#86909C`；节点 `is-current` 时改主色（末级必用） |
| 更多 | `.ly-tree-more`（`<i>`，勿再套 `button` 以免嵌套按钮） | `16` | `#86909C` 竖三点；可选，骨架不弹菜单 |
| 树内搜索 | `.ly-tree-search-ico` | `14` | `#86909C` 放大镜，在输入右侧 |

节点行结构：`[ caret | spacer ] + [ folder | file ] + .ly-tree-label + [ more? ]`。有下级禁止用文件图标；末级禁止用文件夹图标与 caret。

**树交互（骨架）**：点 **caret** → 仅切换该 `.ly-tree-node` 的 `is-open`，**不**改选中；点 **节点行**（非 caret / more）→ 整树单选 `is-current`（浅主色底 + 主色字），并**自动展开该节点下全部下级**（本节点及子孙 `.ly-tree-node` 均加 `is-open`）；点 **more** → 不改选中、不弹层；树顶搜索仅 UI、不筛数据。选中态：`is-current` 底 `#F0F5FF`、字主色；文件夹保持主色，文件由灰变主色。

表单字段是全局样式。要表单页时默认用下面整页，不要再拼一版字段。必填不加类，标签前用红色 `.ly-req` 写 `*`；非必填加 `is-optional`。带步骤时步骤条用全局 `.ly-steps`，箭头尖角固定向右。**同时只显示当前步** `.ly-step-panel`，其余步 `hidden`。点 `.ly-step`，或点底栏 `.ly-step-prev` / `.ly-step-next`，切到对应步的表单；不发请求。只有明确不要步骤时，去掉 `.ly-steps` 与步骤面板，底栏去掉「上一步」，主按钮改为「提交」。

| 类 | 规格 |
|----|------|
| `.ly-page-head` | 全局页头，独立白卡片。标题一行 `24/32`，辅助说明单独一行 `14/22`。下钻页在标题行前加 `.ly-back` |
| `.ly-search` | 全局搜索。结构：`.ly-search-scope`（`.ly-search-filter` 触发高 `32`、**描边** `1px solid rgba(51,51,51,0.1)` + `.ly-search-scope-pop` 气泡，**范围单选**同时只一项，选项用 `.ly-search-scope-opt` / `is-current`；气泡不加这道描边）→ `.ly-search-field` 输入（高 `32`、占位「请输入」、**主题色内阴影** `inset 0 2px 6px rgba(57,126,240,.22)`，右端放大镜）→ 查询主钮 → 重置次钮 → 「高级搜索」文字链（非方括号）；`.ly-search-pop` 放详细条件（默认 `hidden`）。窄处可加 `is-compact` |
| `.ly-tree` | 左树卡片。顶搜索 `.ly-tree-search`（高 `32`、占位「请输入搜索」）。**结构**：有下级用 `.ly-tree-node.is-branch` > `.ly-tree-item`（caret + 文件夹）+ `.ly-tree-children`；末级用 `.ly-tree-item.is-leaf`（spacer + 文件）。行高 `32`，下级缩进 `16`。**图标**见下表；**交互**见 §10.4 |
| `.ly-back` | 下钻页标题行前的返回。圆框 `28×28`、浅灰描边、内左向细箭头，不写路由。列表页不加 |
| `.ly-steps` / `.ly-step` | 箭头步骤条，**尖角固定向右**（含最后一步；不随当前步、完成态翻转）。首步左缘平直，其余步左侧凹口承接上一步。每步含 `.ly-step-index` 与 `.ly-step-label`。当前 `is-current`，已完成 `is-done`。点步骤只显示同序号 `.ly-step-panel` |
| `.ly-step-panel` | 某一步的表单。与 `.ly-step` 按顺序一一对应。仅当前步可见，其余写 `hidden`。面板内仍是分类标题 + `.ly-form-grid` |
| `.ly-section-title` | 分类标题。高 `40`，浅底 + 左侧主色竖条 `3px` 通高（`::before`），标题与竖条间距 `8`，可选次级描述 |
| `.ly-req` | 必填星号。颜色 `#F53F3F`，写在标签文案前 |
| `.ly-btn` | 内容区标准按钮。高度**严格**钉死 `--ly-control-height` = `32px`（主/次/危险/禁用同高；不以稿面 40 覆盖）。**禁用统一写 HTML `disabled` 属性**，样式用 `:disabled`；勿再加 `.is-disabled` |
| `.ly-field-input` | 单行输入。高度**严格**钉死 `32px`，占位「请输入」 |
| `.ly-field-select` | 下拉。触发条高**严格** `32px`，右端箭头，占位「请选择」。选项用白色悬浮气泡 `.ly-select-pop`（圆角 8、白底、轻阴影），项高 32；勿用系统原生 select 弹层。骨架可写 `<select>`，由脚本增强为气泡 |
| `.ly-field-date` | 日期。高度**严格**钉死 `32px`，单日右端日历图标，占位「选择日期」。区间加 `ly-field-date-range`，占位「开始日期 → 结束日期」 |
| `.ly-field-textarea` | 通栏多行（非富文本）。**编辑区高 `192`**，右下计数 `0/200`；占位可用业务文案。勿与 `.ly-field-rich` 混淆 |
| `.ly-field-radio` | 单选。选项横向排列、超出换行；标题与选项间距 `16`；选项换行间距 `12`、列距 `24`；圆点 `16` |
| `.ly-field-check` | 多选。选项横向排列、超出换行；标题与选项间距 `16`；选项换行间距 `12`、列距 `24`。方框钉死 **`16×16`**，圆角 **`4`**，未选/半选描边 **主题色 15%**（`rgba(var(--color-brand-rgb), 0.15)`），选中主色底白勾，半选内嵌主色小方块。表勾选列 `.ly-col-check`、卡片勾选同规 |
| `.ly-field-photo` | 上传图片。框 `104×104`，浅主色底 + 居中「+」与「上传照片」，框下一行说明 |
| `.ly-field-upload` | 上传文件。内容宽描边小按钮「上传文件」（勿拉满列宽）+ 扩展名说明 |
| `.ly-field-rich` | 通栏富文本（非普通多行）。外壳 `.ly-rich`：顶栏 `.ly-rich-bar`（浅底 `#F7F8FA`、分组 `.ly-rich-group` + 竖隔 `.ly-rich-sep`，含撤销/重做、清除/填充、字号 `17px`、B/I/U/S、字色/高亮、对齐/行距/列表/缩进、表格/引用/分割线/代码/表情，右端全屏）；**内层编辑区（`.ly-rich textarea`）高钉死 `175`、占位「请输入」**。勿写成多行 `192`。骨架不接真实编辑能力 |

```html
<div class="ly-app" data-layout="layout-2" data-page="form">
  <aside class="ly-sidebar" id="ly-sidebar">
    <div class="ly-brand">
      <span class="ly-brand-logo"><!-- 展开 66×66；收起 48×48；与下方文案水平居中 --></span>
      <strong>系统名称</strong>
      <small>学校名称</small>
    </div>
    <nav class="ly-nav">
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item is-current"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
        <button type="button" class="ly-nav-item is-branch"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span><span class="ly-nav-arrow" aria-hidden="true"></span></button>
      </div>
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
      </div>
    </nav>
    <button type="button" class="ly-collapse" id="ly-collapse" aria-label="收起"></button>
  </aside>
  <div class="ly-main">
    <header class="ly-topbar">
      <div class="ly-breadcrumb"><span class="ly-breadcrumb-icon"></span>当前位置：一级页面 / <strong>二级页面</strong></div>
            <div class="ly-topbar-actions">
        <div class="ly-theme">
          <button type="button" class="ly-theme-trigger" aria-label="换肤" title="换肤" aria-expanded="false" aria-haspopup="listbox"><span class="ly-theme-icon" aria-hidden="true"></span></button>
          <div class="ly-theme-pop" role="listbox" aria-label="选择主题颜色" hidden>
            <button type="button" class="ly-theme-swatch" data-theme-set="azure" role="option" aria-label="azure" title="azure"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="teal" role="option" aria-label="teal" title="teal"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="violet" role="option" aria-label="violet" title="violet"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="amber" role="option" aria-label="amber" title="amber"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="rose" role="option" aria-label="rose" title="rose"></button>
          </div>
        </div>
        <button type="button" class="ly-topbar-notice has-unread" aria-label="通知" title="通知"><span class="ly-topbar-notice-icon" aria-hidden="true"></span><span class="ly-topbar-notice-dot" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-role" aria-label="角色 任课教师" aria-haspopup="true" aria-expanded="false">任课教师<span class="ly-topbar-role-caret" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-user" aria-label="个人信息 张建校"><span class="ly-avatar" aria-hidden="true">张</span><span class="ly-topbar-user-name">张建校</span></button>
      </div>
    </header>
    <header class="ly-page-head">
      <div class="ly-page-title">
        <button type="button" class="ly-back" aria-label="返回"></button>
        <h1>新增/编辑表单页名称</h1>
      </div>
      <p>辅助标题说明文字…</p>
    </header>
    <div class="ly-body">
      <div class="ly-steps">
        <button type="button" class="ly-step is-done">
          <span class="ly-step-index" aria-hidden="true">✓</span>
          <span class="ly-step-label">流程名称</span>
        </button>
        <button type="button" class="ly-step is-current">
          <span class="ly-step-index" aria-hidden="true">2</span>
          <span class="ly-step-label">流程名称</span>
        </button>
        <button type="button" class="ly-step">
          <span class="ly-step-index" aria-hidden="true">3</span>
          <span class="ly-step-label">流程名称</span>
        </button>
        <button type="button" class="ly-step">
          <span class="ly-step-index" aria-hidden="true">4</span>
          <span class="ly-step-label">流程名称</span>
        </button>
        <button type="button" class="ly-step">
          <span class="ly-step-index" aria-hidden="true">5</span>
          <span class="ly-step-label">流程名称</span>
        </button>
      </div>
      <div class="ly-step-panels">
        <div class="ly-step-panel" hidden>
          <div class="ly-section-title">分类标题<span>简短描述</span></div>
          <div class="ly-form-grid">
            <label class="ly-field ly-field-input"><span><i class="ly-req" aria-hidden="true">*</i>必填</span><input placeholder="请输入" /></label>
            <label class="ly-field ly-field-input"><span><i class="ly-req" aria-hidden="true">*</i>必填</span><input placeholder="请输入" /></label>
            <label class="ly-field ly-field-select"><span><i class="ly-req" aria-hidden="true">*</i>必填</span><select><option value="">请选择</option><option>选项一</option><option>选项二</option></select></label>
            <label class="ly-field ly-field-select"><span><i class="ly-req" aria-hidden="true">*</i>必填</span><select><option value="">请选择</option><option>选项一</option><option>选项二</option></select></label>
            <label class="ly-field ly-field-date"><span><i class="ly-req" aria-hidden="true">*</i>必填</span><input type="text" placeholder="选择日期" /></label>
            <label class="ly-field ly-field-date ly-field-date-range">
              <span><i class="ly-req" aria-hidden="true">*</i>必填</span>
              <input type="text" placeholder="开始日期" />
              <span class="ly-date-sep">→</span>
              <input type="text" placeholder="结束日期" />
            </label>
            <label class="ly-field ly-field-textarea ly-field-span is-optional">
              <span>非必填</span>
              <textarea placeholder="这是一段描述"></textarea>
              <small class="ly-count">0/200</small>
            </label>
          </div>
        </div>
        <div class="ly-step-panel">
          <div class="ly-section-title">分类标题<span>简短描述</span></div>
          <div class="ly-form-grid">
            <fieldset class="ly-field ly-field-radio">
              <legend><i class="ly-req" aria-hidden="true">*</i>必填</legend>
              <label><input type="radio" name="demo" checked />选中项</label>
              <label><input type="radio" name="demo" />未选中项</label>
              <label><input type="radio" name="demo" />未选中项</label>
              <label><input type="radio" name="demo" />未选中项</label>
              <label><input type="radio" name="demo" />未选中项</label>
            </fieldset>
            <fieldset class="ly-field ly-field-check">
              <legend><i class="ly-req" aria-hidden="true">*</i>必填</legend>
              <label><input type="checkbox" checked />选中项</label>
              <label><input type="checkbox" />未选中项</label>
              <label><input type="checkbox" />未选中项</label>
              <label><input type="checkbox" />未选中项</label>
              <label><input type="checkbox" />未选中项</label>
            </fieldset>
            <label class="ly-field ly-field-photo is-optional">
              <span>非必填</span>
              <span class="ly-photo">上传照片</span>
              <small>仅支持上传jpg、png格式的图片5张，图片大小不超过100MB</small>
            </label>
            <label class="ly-field ly-field-upload is-optional">
              <span>非必填</span>
              <button type="button" class="ly-btn">上传文件</button>
              <small>支持扩展名：.rar .zip .doc .docx .pdf .jpg...</small>
            </label>
            <label class="ly-field ly-field-rich ly-field-span is-optional">
              <span>非必填</span>
              <div class="ly-rich">
                <div class="ly-rich-bar" role="toolbar" aria-label="富文本工具条">
                  <div class="ly-rich-group">
                    <button type="button" class="ly-rich-btn" disabled aria-label="撤销"><i class="ly-rich-ico ly-rich-ico-undo"></i></button>
                    <button type="button" class="ly-rich-btn" disabled aria-label="重做"><i class="ly-rich-ico ly-rich-ico-redo"></i></button>
                  </div>
                  <i class="ly-rich-sep" aria-hidden="true"></i>
                  <div class="ly-rich-group">
                    <button type="button" class="ly-rich-btn" aria-label="清除格式"><i class="ly-rich-ico ly-rich-ico-eraser"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="填充色"><i class="ly-rich-ico ly-rich-ico-paint"></i></button>
                    <span class="ly-rich-size" aria-label="字号">17px</span>
                    <button type="button" class="ly-rich-btn" aria-label="加粗">B</button>
                    <button type="button" class="ly-rich-btn" aria-label="斜体" style="font-style:italic">I</button>
                    <button type="button" class="ly-rich-btn" aria-label="下划线" style="text-decoration:underline">U</button>
                    <button type="button" class="ly-rich-btn" aria-label="删除线" style="text-decoration:line-through">S</button>
                    <button type="button" class="ly-rich-btn" aria-label="文字颜色"><span class="ly-rich-color">A</span></button>
                    <button type="button" class="ly-rich-btn" aria-label="高亮"><span class="ly-rich-hl">ab</span></button>
                  </div>
                  <i class="ly-rich-sep" aria-hidden="true"></i>
                  <div class="ly-rich-group">
                    <button type="button" class="ly-rich-btn" aria-label="左对齐"><i class="ly-rich-ico ly-rich-ico-align"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="居中"><i class="ly-rich-ico ly-rich-ico-align-center"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="右对齐"><i class="ly-rich-ico ly-rich-ico-align-right"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="两端对齐"><i class="ly-rich-ico ly-rich-ico-align-justify"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="行距"><i class="ly-rich-ico ly-rich-ico-line"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="无序列表"><i class="ly-rich-ico ly-rich-ico-ul"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="有序列表"><i class="ly-rich-ico ly-rich-ico-ol"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="减少缩进"><i class="ly-rich-ico ly-rich-ico-indent-less"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="增加缩进"><i class="ly-rich-ico ly-rich-ico-indent-more"></i></button>
                  </div>
                  <i class="ly-rich-sep" aria-hidden="true"></i>
                  <div class="ly-rich-group">
                    <button type="button" class="ly-rich-btn" aria-label="表格"><i class="ly-rich-ico ly-rich-ico-table"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="引用"><i class="ly-rich-ico ly-rich-ico-quote"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="分割线"><i class="ly-rich-ico ly-rich-ico-hr"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="代码"><i class="ly-rich-ico ly-rich-ico-code"></i></button>
                    <button type="button" class="ly-rich-btn" aria-label="表情"><i class="ly-rich-ico ly-rich-ico-emoji"></i></button>
                  </div>
                  <button type="button" class="ly-rich-btn is-end" aria-label="全屏"><i class="ly-rich-ico ly-rich-ico-expand"></i></button>
                </div>
                <textarea placeholder="请输入"></textarea>
              </div>
            </label>
          </div>
        </div>
        <div class="ly-step-panel" hidden>
          <div class="ly-section-title">分类标题<span>简短描述</span></div>
          <div class="ly-form-grid">
            <label class="ly-field ly-field-input is-optional"><span>非必填</span><input placeholder="请输入" /></label>
          </div>
        </div>
        <div class="ly-step-panel" hidden>
          <div class="ly-section-title">分类标题<span>简短描述</span></div>
          <div class="ly-form-grid">
            <label class="ly-field ly-field-input is-optional"><span>非必填</span><input placeholder="请输入" /></label>
          </div>
        </div>
        <div class="ly-step-panel" hidden>
          <div class="ly-section-title">分类标题<span>简短描述</span></div>
          <div class="ly-form-grid">
            <label class="ly-field ly-field-input is-optional"><span>非必填</span><input placeholder="请输入" /></label>
          </div>
        </div>
      </div>
      <div class="ly-form-footer">
        <button type="button" class="ly-btn ly-step-prev">上一步</button>
        <button type="button" class="ly-btn">取消</button>
        <button type="button" class="ly-btn">暂存</button>
        <button type="button" class="ly-btn ly-btn-primary ly-step-next">下一步</button>
      </div>
    </div>
  </div>
</div>
```

表单尺寸：侧栏为标志、系统名称和副标题，菜单项高 `40`，为图标 + 文案；仅有下级才带展开/收起箭头，无下级与默认态都不带下钻图标。收起是底部图标。顶栏在内容卡之上：面包屑胶囊「当前位置：一级页面 / 二级页面」，右侧依次为换肤、通知、角色、用户。页头为独立白卡（圆形返回 `28×28`，标题 `24/32`，说明 `14/22`），其下 `.ly-body` 为内容白卡。步骤条为向右箭头段（尖角固定向右，含最后一步，不随状态翻转），高 `40`、宽随内容区 `100%`，等宽横排；每步含 `.ly-step-index` 圆点与 `.ly-step-label`。`is-current` 主色底白字，`is-done` 浅主色底深字并对勾，未到达极浅底淡字。默认第一步 `is-done`、第二步 `is-current`。分类标题高 `40`，浅底 + 左主色竖条 `3px` 通高。内容卡内边距 `24`。步骤条下距分类标题 `16`，分类标题下距字段 `16`。`.ly-form-grid` 双列 `repeat(2, minmax(0, 1fr))`，行距 `16`、列间距 `clamp(24px, 5%, 80px)`（相对栅格，勿用 `vw`），控件宽 `100%` 随栅格伸缩，勿再写死 `740`。单行字段高 `78`，标签 `14/22`、与控件间距 `8`；输入框 / 下拉 / 日期高度钉死 `32px`（勿用 `28`；CSS 变量 `--ly-control-height`，等同 `controlHeight`）。必填 `*` 为危险色 `#F53F3F`（`.ly-req`）。日期含单日和区间。多行 `.ly-field-textarea` 编辑区高 `192`、右下 `0/200`；富文本 `.ly-field-rich` 编辑区高 `175`、占位「请输入」。单选/多选选项横向排列、超出换行；标题与选项上下间距 `16`（大于普通字段的 `8`）；多选方框 `16×16`、圆角 `4`、未选描边主题色 15%。图片框 `104×104`、浅主色底居中「+」与「上传照片」。上传文件为内容宽小按钮，勿拉满列。富文本为 `.ly-rich` 通栏：工具条浅底分组图标（默认字号示意 `17px`）；**编辑区高 `175`、占位「请输入」**（≠ 多行字段的 `192`）。底栏高 `32`、居中，按钮为上一步、取消、暂存、下一步。**一次只显示当前步**：默认第一步 `is-done`、第二步 `is-current`，只展开第二步面板；点步骤或「上一步 / 下一步」切到对应 `.ly-step-panel`，其余 `hidden`。第一步时「上一步」`disabled`，最后一步时「下一步」`disabled`。各步面板都要留在骨架里（含两段分类、输入、下拉、单日、区间、多行、单选、多选、上传图片、上传文件、完整富文本工具条），禁止只留步骤条或删掉未显示的步骤。`.ly-body` 背景高度随当前步内容（`height: auto`），不把白卡拉成视口高。壳 `min-height: 100vh`，当前步更高时页面滚动看全；禁止 `overflow: hidden` 把富文本和底栏裁出视口。内容卡与栅格宽为 `.ly-main` 的 `100%`，随浏览器变宽变窄。

卡片列表（`card-list`）整页套用。条目是卡片时用这一套，不要改成表格 `list`。先看内容形态再选 `data-scene`，一页只用一种卡。`brief`、`action`、`catalog` 带分页；`cover`、`summary` 不带。文案用占位，不抄帧里的奖项名、校名、人名、链接。

1 名称加两行元数据（`brief`，默认）。顶部页签用 `.ly-card-tabs-segment`（浅底轨道 + 白底选中，约三枚等宽）。卡四列：左圆图标 `60`，右标题 + 两行「标签：值」，右上可选状态角标（`.ly-card-badge.ly-tag` + 状态色系类）。底部分页。

```html
<div class="ly-app" data-layout="layout-2" data-page="card-list" data-scene="brief">
  <aside class="ly-sidebar" id="ly-sidebar">
    <div class="ly-brand"><!-- 展开 logo 66×66；收起 48×48 --></div>
    <nav class="ly-nav">
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item is-current"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
        <button type="button" class="ly-nav-item is-branch"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span><span class="ly-nav-arrow" aria-hidden="true"></span></button>
      </div>
      <div class="ly-nav-group">
        <div class="ly-nav-group-label">分类名称</div>
        <button type="button" class="ly-nav-item"><span class="ly-nav-icon"></span><span class="ly-nav-label">一级菜单</span></button>
      </div>
    </nav>
    <button type="button" class="ly-collapse" id="ly-collapse">收起</button>
  </aside>
  <div class="ly-main">
    <header class="ly-topbar">
      <div class="ly-breadcrumb">当前位置：一级页面 / <strong>二级页面</strong></div>
            <div class="ly-topbar-actions">
        <div class="ly-theme">
          <button type="button" class="ly-theme-trigger" aria-label="换肤" title="换肤" aria-expanded="false" aria-haspopup="listbox"><span class="ly-theme-icon" aria-hidden="true"></span></button>
          <div class="ly-theme-pop" role="listbox" aria-label="选择主题颜色" hidden>
            <button type="button" class="ly-theme-swatch" data-theme-set="azure" role="option" aria-label="azure" title="azure"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="teal" role="option" aria-label="teal" title="teal"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="violet" role="option" aria-label="violet" title="violet"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="amber" role="option" aria-label="amber" title="amber"></button>
            <button type="button" class="ly-theme-swatch" data-theme-set="rose" role="option" aria-label="rose" title="rose"></button>
          </div>
        </div>
        <button type="button" class="ly-topbar-notice has-unread" aria-label="通知" title="通知"><span class="ly-topbar-notice-icon" aria-hidden="true"></span><span class="ly-topbar-notice-dot" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-role" aria-label="角色 任课教师" aria-haspopup="true" aria-expanded="false">任课教师<span class="ly-topbar-role-caret" aria-hidden="true"></span></button>
        <button type="button" class="ly-topbar-user" aria-label="个人信息 张建校"><span class="ly-avatar" aria-hidden="true">张</span><span class="ly-topbar-user-name">张建校</span></button>
      </div>
    </header>
    <div class="ly-body">
      <nav class="ly-card-tabs ly-card-tabs-segment">
        <button type="button" class="ly-card-tab is-current">分类</button>
        <button type="button" class="ly-card-tab">分类</button>
        <button type="button" class="ly-card-tab">分类</button>
      </nav>
      <div class="ly-card-grid">
        <article class="ly-card">
          <span class="ly-card-icon"></span>
          <div class="ly-card-main">
            <h2>标题</h2>
            <p><span>标签：</span>值</p>
            <p><span>标签：</span>值</p>
          </div>
          <span class="ly-card-badge ly-tag ly-tag-success">已完成</span>
        </article>
        <article class="ly-card">
          <span class="ly-card-icon"></span>
          <div class="ly-card-main">
            <h2>标题</h2>
            <p><span>标签：</span>值</p>
            <p><span>标签：</span>值</p>
          </div>
        </article>
      </div>
      <div class="ly-pager">
        <span class="ly-pager-summary">当前 1–15 条 总数 14 条</span>
        <div class="ly-pager-controls"><!-- 分页器 + 条数 + 跳页 --></div>
      </div>
    </div>
  </div>
</div>
```

2 条目要操作（`action`）。顶部五枚 `.ly-card-tabs` 简洁分段页签（浅底轨道 + 白底选中）。卡四列：头行为小图标 `24` + 标题 + 类型角标 + 状态角标；中部三行「标签 + 值」（链接行可带复制图标）；底栏三等分操作（图标 `14` + 文案）。仍带分页。

```html
<nav class="ly-card-tabs">
  <button type="button" class="ly-card-tab is-current">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
</nav>
<div class="ly-card-grid">
  <article class="ly-card">
    <header class="ly-card-hd">
      <span class="ly-card-icon"></span>
      <h2>标题</h2>
      <span class="ly-card-badge">类型</span>
      <span class="ly-card-badge ly-tag ly-tag-processing">进行中</span>
    </header>
    <dl class="ly-card-meta">
      <div><dt>标签</dt><dd>值</dd></div>
      <div><dt>标签</dt><dd>值</dd></div>
      <div><dt>标签</dt><dd><a href="#">链接</a><button type="button" class="ly-card-copy" aria-label="复制"></button></dd></div>
    </dl>
    <footer class="ly-card-foot">
      <button type="button"><span class="ly-card-act-icon"></span>操作</button>
      <button type="button"><span class="ly-card-act-icon"></span>操作</button>
      <button type="button"><span class="ly-card-act-icon"></span>操作</button>
    </footer>
  </article>
</div>
```

3 封面为主（`cover`）。顶部五枚简洁分段页签，其下工具条：主 / 次 / 禁用次 / 危险，间距 `8`，右侧搜索宽 `400`、高 `32`。卡七列：封面水印区、标题、底部时间。无分页。悬停或选中时才出现勾选与「查看」「导出」，默认不铺在每张卡上。

```html
<nav class="ly-card-tabs">
  <button type="button" class="ly-card-tab is-current">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
</nav>
<div class="ly-toolbar">
  <div class="ly-toolbar-start">
    <button type="button" class="ly-btn ly-btn-primary">主按钮</button>
    <button type="button" class="ly-btn">次按钮</button>
    <button type="button" class="ly-btn" disabled>次按钮</button>
    <button type="button" class="ly-btn ly-btn-danger">危险按钮</button>
  </div>
  <div class="ly-search is-compact"><!-- 同全局搜索；封面页可用 is-compact --></div>
</div>
<div class="ly-card-grid">
  <article class="ly-card">
    <div class="ly-card-cover">
      <span class="ly-card-mark"></span>
      <h2>标题</h2>
      <time>时间</time>
    </div>
  </article>
  <article class="ly-card is-hover">
    <div class="ly-card-cover">
      <label class="ly-card-check"><input type="checkbox" /></label>
      <span class="ly-card-mark"></span>
      <h2>标题</h2>
      <time>时间</time>
      <div class="ly-card-hover">
        <button type="button" class="ly-btn ly-btn-primary">查看</button>
        <button type="button" class="ly-btn ly-btn-primary">导出</button>
      </div>
    </div>
  </article>
</div>
```

4 标题加摘要（`summary`）。顶部五枚简洁分段页签。卡四列：头行为图标 `32` + 标题 + 右上角标；中部摘要约两行；底左头像叠放 `24`，底右时间。无分页。

```html
<nav class="ly-card-tabs">
  <button type="button" class="ly-card-tab is-current">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
  <button type="button" class="ly-card-tab">分类</button>
</nav>
<div class="ly-card-grid">
  <article class="ly-card">
    <header class="ly-card-hd">
      <span class="ly-card-icon"></span>
      <h2>标题</h2>
      <span class="ly-card-badge">角标</span>
    </header>
    <p class="ly-card-desc">摘要两行</p>
    <footer class="ly-card-foot">
      <div class="ly-card-avatars"><span></span><span></span><span></span></div>
      <time>时间</time>
    </footer>
  </article>
</div>
```

5 筛选加搜索（`catalog`）。不用顶部分类大页签。左侧筛选胶囊条，当前项带对勾 `is-current`；右侧用全局 `.ly-search`（可加 `is-compact`）。卡五列：左图标 `60×60`，右标题 + 描述两行。底部分页。

```html
<div class="ly-card-bar">
  <div class="ly-card-filters">
    <button type="button" class="ly-card-filter is-current"><span class="ly-card-filter-check"></span>筛选项</button>
    <button type="button" class="ly-card-filter">筛选项</button>
    <button type="button" class="ly-card-filter">筛选项</button>
    <button type="button" class="ly-card-filter">筛选项</button>
  </div>
  <div class="ly-search is-compact"><!-- 同全局搜索 --></div>
</div>
<div class="ly-card-grid">
  <article class="ly-card">
    <span class="ly-card-icon"></span>
    <div class="ly-card-main">
      <h2>标题</h2>
      <p>描述两行</p>
    </div>
  </article>
</div>
<div class="ly-pager">
  <span class="ly-pager-summary">当前 1–15 条 总数 14 条</span>
  <div class="ly-pager-controls"><!-- 分页器 + 条数 + 跳页 --></div>
</div>
```

卡片尺寸：网格宽 `100%`、间距 `16`（只此一处上下间距），列用 `minmax(0, 1fr)`，不写死 `1592` / `386`。`.ly-card` 自身 `margin: 0`；卡内 `h2`、`p` 外边距 `0`，禁止标题或描述的默认底边距把部分卡片撑开。`brief` 桌面四列、最小高 `108`，圆图标 `60`，页签 `.ly-card-tabs-segment` 约三枚等宽。`action` / `cover` / `summary` 顶部 `.ly-card-tabs` 五枚；页签统一为浅底 `#F2F5FB` 轨道 + 白底选中、高 `32`、圆角 `6`，当前项主色字 + 轻阴影（勿用长下划线或梯形 Tab）。`cover` 桌面七列、最小高 `251`，封面区随卡宽、高约 `203`，工具条右侧用 `.ly-search.is-compact`。`summary` 桌面四列、最小高 `180`，图标 `32`，头像 `24`。`catalog` 桌面五列、最小高 `104`，图标 `60×60`；筛选条高 `40`、宽随左栏，胶囊高 `28`；右侧同全局 `.ly-search`。窄屏列数见 DESIGN §11。

主页 / 工作台（`home`）用 `layout-1`：无页头卡；`.ly-body` 透明。按**12 栏栅格**布局，模块间距统一 `24`，模块与统计卡自身 `margin: 0`，上下间距只走栅格 `gap`。首行通栏 4 枚浅色渐变小卡（`.ly-home-kpis` / `.ly-home-kpi.is-a~d`；能加渐变就加渐变，底用 `DESIGN.md` §7 pastel tone）。统计卡 `.stat-card`、指标卡 `.kpi-card` 同规。其下主栏 `span 8`、侧栏 `span 4`。下列模块仅为示意，**形式不固定**。

```html
<div class="ly-home">
  <div class="ly-home-kpis"><!-- 首行 4 枚浅色渐变小卡 --></div>
  <div class="ly-home-main">
    <section class="ly-home-banner"><!-- 横幅提醒 --></section>
    <section class="ly-home-panel"><!-- 页签 + 待办列表；条目上下 padding 16、间距阶梯 4/12 --></section>
    <section class="ly-home-panel"><!-- 入口网格 --></section>
  </div>
  <div class="ly-home-side">
    <section class="ly-home-promo"><!-- 运营位：只放文案 --></section>
    <section class="ly-home-panel"><!-- 通知公告 --></section>
  </div>
</div>
```

常用零件：`.ly-home-kpis`、`.ly-home-kpi`、`.ly-home-banner`、`.ly-home-panel`、`.ly-home-tabs` / `.ly-home-tab`、`.ly-home-list`、`.ly-home-apps` / `.ly-home-app`、`.ly-home-promo`、`.ly-home-notice`。文案一律占位。

抽屉叠在列表上，默认隐藏。`.ly-mask` 黑色半透明遮罩铺满页面根（与 `.ly-app` 同级的全屏容器）。抽屉壳宽 `503`、贴右、`top/bottom: 0` 上下拉满。`data-variant` 默认 `Default`。只有明确要抽屉内切换时才用 `DrawerTab`（头下标签高 `40`），要抽屉内步骤时才用 `DrawerStep`（头下步骤高 `56`）。

少量只读详情用 `data-scene="detail"`：主体换成 `.ly-detail-row`，底栏只留「关闭」。少量配置或编辑用 `data-scene="edit"`（帧本身是这种）：单列字段宽 `440`，非必填，底栏为取消 + 确定。字段多到要整页步骤条时改用 `form`，不要把整页表单塞进抽屉。

编辑（默认）：

```html
<div class="ly-mask" id="ly-mask" hidden></div>
<aside class="ly-drawer" id="ly-drawer" hidden data-variant="Default" data-scene="edit">
  <header class="ly-drawer-hd">
    <h2>标题</h2>
    <button type="button" class="ly-drawer-close" aria-label="关闭"></button>
  </header>
  <div class="ly-drawer-body">
    <label class="ly-field ly-field-select is-optional"><span>非必填</span><select><option>请选择</option></select></label>
    <label class="ly-field ly-field-select is-optional"><span>非必填</span><select><option>请选择</option></select></label>
    <label class="ly-field ly-field-select is-optional"><span>非必填</span><select><option>请选择</option></select></label>
    <fieldset class="ly-field ly-field-radio is-optional">
      <legend>非必填</legend>
      <label><input type="radio" name="drawer-demo" checked />选中项</label>
      <label><input type="radio" name="drawer-demo" />未选中项</label>
    </fieldset>
    <label class="ly-field ly-field-upload is-optional">
      <span>非必填</span>
      <button type="button" class="ly-btn">上传文件</button>
      <small>支持扩展名</small>
    </label>
    <label class="ly-field ly-field-textarea is-optional">
      <span>非必填</span>
      <textarea placeholder="这是一段描述"></textarea>
      <small class="ly-count">0/200</small>
    </label>
  </div>
  <footer class="ly-drawer-ft">
    <button type="button" class="ly-btn ly-drawer-dismiss">取消</button>
    <button type="button" class="ly-btn ly-btn-primary">确定</button>
  </footer>
</aside>
```

详情（替换主体和底栏）：

```html
<aside class="ly-drawer" hidden data-variant="Default" data-scene="detail">
  <header class="ly-drawer-hd">
    <h2>标题</h2>
    <button type="button" class="ly-drawer-close" aria-label="关闭"></button>
  </header>
  <div class="ly-drawer-body">
    <div class="ly-detail-row"><span>标签</span><strong>值</strong></div>
    <div class="ly-detail-row"><span>标签</span><strong>值</strong></div>
  </div>
  <footer class="ly-drawer-ft">
    <button type="button" class="ly-btn ly-drawer-dismiss">关闭</button>
  </footer>
</aside>
<div class="ly-modal" id="ly-modal" hidden role="dialog">
  <!-- Feedback/Modal -->
</div>
```

抽屉尺寸：头高 `48`，标题距左 `24`、高 `24`，关闭图标 `12×12`。主体内边距 `24`，单列宽 `440`。多行 `.ly-field-textarea` 编辑区高钉死 `192`（与整页表单同规），带 `0/200`。抽屉内不放富文本时勿套用 `175`。底栏高 `64`，按钮 `60×32`、间距 `8`，靠右，上 `16`、右 `16`。详情底栏没有「确定」。

登录页单独成页，不用 `.ly-app`。全屏背景图，左上 logo（可换成项目品牌图）+ 分隔线 + 系统名，右侧登录卡，底栏地址。无左侧愿景大字。

```html
<div class="ly-login">
  <header class="ly-login-brand">
    <img class="ly-login-logo" src="assets/logo-lianyi.png" alt="校名" />
    <i class="ly-login-brand-sep" aria-hidden="true"></i>
    <p class="ly-login-system">系统名称</p>
  </header>
  <form class="ly-login-card">
    <button type="button" class="ly-login-qr" aria-label="二维码登录"></button>
    <h2>欢迎使用</h2>
    <label class="ly-login-field">
      <span class="ly-login-ico ly-login-ico-user"></span>
      <input name="username" placeholder="请输入用户名" />
    </label>
    <label class="ly-login-field">
      <span class="ly-login-ico ly-login-ico-lock"></span>
      <input name="password" type="password" placeholder="请输入密码" />
    </label>
    <div class="ly-login-captcha">
      <label class="ly-login-field">
        <span class="ly-login-ico ly-login-ico-lock"></span>
        <input name="captcha" placeholder="请输入验证码" />
      </label>
      <div class="ly-login-captcha-img">验证码</div>
    </div>
    <button type="submit" class="ly-btn ly-btn-primary">登录</button>
    <div class="ly-login-meta">
      <label><input type="checkbox" name="remember" />记住密码</label>
      <a href="#">忘记密码</a>
    </div>
    <div class="ly-login-browsers">
      <span>建议使用浏览器：</span>
      <i></i><i></i><i></i><i></i><i></i>
    </div>
  </form>
  <footer class="ly-login-foot">地址</footer>
</div>
```

登录尺寸：画布全屏。登录卡靠右垂直居中，宽约 `400`，圆角 `8`。输入与登录按钮高 `44`。验证码图在输入右侧。卡片右上角为三角折角二维码入口。不发登录请求。

### 10.4 交互最小脚本

只覆盖壳行为。断点与 Figma 两套画布一致：`1920` 用展开侧栏，`1440` 仍可展开；收起对应 `layout-3`（导航宽 52）。**树**：点 `.ly-tree-caret` / `[data-tree-toggle]` 只切换父 `.ly-tree-node.is-open`（不改选中）；点 `.ly-tree-item` 整树单选 `is-current`，并展开该节点下全部下级（本节点及子孙加 `is-open`）；点 `.ly-tree-more` 忽略。开关只切换 `is-on`。**步骤**：点 `.ly-step` 或底栏 `.ly-step-prev` / `.ly-step-next` 后，当前步为 `is-current`，之前的步为 `is-done`，只显示同序号 `.ly-step-panel`，不发请求。第一步「上一步」、最后一步「下一步」为 `disabled`。卡片页签和筛选胶囊也只切换 `is-current`。搜索：`.ly-search-filter` 切换范围气泡 `.ly-search-scope-pop`（单选选项更新标签，点外部关闭）；`.ly-search-advanced-trigger` 切换 `.ly-search-pop`，取消/确定/点外部关闭；均不发查询请求。表头：`.ly-th-sort` 在 `none`/`asc`/`desc` 间循环（同行仅一列生效）；`.ly-th-filter` 切换同格 `.ly-th-pop`，选项单选，不发请求。表单下拉：`.ly-field-select` 触发条打开白色悬浮气泡 `.ly-select-pop`，选项单选后关闭，点外部关闭。返回按钮不写路由，表单不发提交请求。抽屉的关闭、取消、遮罩只关层，确定也不提交。卡片上的操作按钮不提交。

```js
const sidebar = document.getElementById("ly-sidebar");
document.getElementById("ly-collapse")?.addEventListener("click", () => {
  sidebar?.classList.toggle("is-collapsed");
});

function openLayer(id) {
  document.getElementById("ly-mask")?.removeAttribute("hidden");
  document.getElementById(id)?.removeAttribute("hidden");
}
function closeLayers() {
  document.getElementById("ly-mask")?.setAttribute("hidden", "");
  document.getElementById("ly-drawer")?.setAttribute("hidden", "");
  document.getElementById("ly-modal")?.setAttribute("hidden", "");
}
document.getElementById("ly-mask")?.addEventListener("click", closeLayers);
document.querySelectorAll(".ly-drawer-close, .ly-drawer-dismiss").forEach((btn) => {
  btn.addEventListener("click", closeLayers);
});

document.querySelectorAll(".ly-steps").forEach((steps) => {
  const body = steps.parentElement;
  const all = [...steps.querySelectorAll(".ly-step")];
  const panels = [...(body?.querySelectorAll(".ly-step-panel") || [])];
  const prev = body?.querySelector(".ly-step-prev");
  const next = body?.querySelector(".ly-step-next");
  function showStep(index) {
    const i = Math.max(0, Math.min(index, all.length - 1));
    all.forEach((s, n) => {
      s.classList.toggle("is-current", n === i);
      s.classList.toggle("is-done", n < i);
      const mark = s.querySelector(".ly-step-index");
      if (mark) mark.textContent = n < i ? "✓" : String(n + 1);
    });
    panels.forEach((p, n) => {
      if (n === i) p.removeAttribute("hidden");
      else p.setAttribute("hidden", "");
    });
    if (prev) prev.disabled = i === 0;
    if (next) next.disabled = i === all.length - 1;
  }
  const start = Math.max(0, all.findIndex((s) => s.classList.contains("is-current")));
  showStep(start);
  steps.addEventListener("click", (e) => {
    const step = e.target.closest(".ly-step");
    if (!step) return;
    showStep(all.indexOf(step));
  });
  prev?.addEventListener("click", () => {
    const i = all.findIndex((s) => s.classList.contains("is-current"));
    showStep(i - 1);
  });
  next?.addEventListener("click", () => {
    const i = all.findIndex((s) => s.classList.contains("is-current"));
    showStep(i + 1);
  });
});

document.querySelectorAll(".ly-tree").forEach((tree) => {
  tree.addEventListener("click", (e) => {
    if (e.target.closest(".ly-tree-more")) {
      e.preventDefault();
      return;
    }
    const caret = e.target.closest("[data-tree-toggle], .ly-tree-caret");
    if (caret) {
      const node = caret.closest(".ly-tree-node");
      if (node) {
        e.preventDefault();
        node.classList.toggle("is-open");
      }
      return;
    }
    const item = e.target.closest(".ly-tree-item");
    if (!item || !tree.contains(item)) return;
    tree.querySelectorAll(".ly-tree-item").forEach((n) => n.classList.remove("is-current"));
    item.classList.add("is-current");
    const node = item.closest(".ly-tree-node");
    if (node && tree.contains(node) && node.querySelector(":scope > .ly-tree-item") === item) {
      node.classList.add("is-open");
      node.querySelectorAll(".ly-tree-node").forEach((n) => n.classList.add("is-open"));
    }
  });
});

document.querySelectorAll(".ly-card-tabs, .ly-card-filters").forEach((bar) => {
  bar.addEventListener("click", (e) => {
    const item = e.target.closest(".ly-card-tab, .ly-card-filter");
    if (!item) return;
    bar.querySelectorAll(".ly-card-tab, .ly-card-filter").forEach((n) => n.classList.remove("is-current"));
    item.classList.add("is-current");
  });
});

document.querySelectorAll(".ly-switch").forEach((sw) => {
  sw.addEventListener("click", () => {
    const on = sw.classList.toggle("is-on");
    sw.setAttribute("aria-pressed", on ? "true" : "false");
  });
});
```

### 10.5 验收

| 检查项 | 预期 |
|--------|------|
| 视觉来源 | 字号/颜色/间距/圆角/高度等严格按 `DESIGN.md` + §10；用户参考图/设计文件只取内容，不取视觉测值（§10.0） |
| 顶栏四项 | 必有且不可改：换肤(36圆)→通知(36圆+红点)→角色(32胶囊主色字+下拉三角)→个人信息(36胶囊+头像28+姓名，无下拉三角)；面包屑、换肤与信息一栏白底为透明度 65%→90% 纵向渐变 + 白描边 `1px`，通知圆钮同底；见 DESIGN §6.1 / §10.0 |
| 换肤 | 顶栏图标收起、点击选色；仅 azure/teal/violet/amber/rose；只改主色 Token（§10.0 / DESIGN §3.4） |
| 壳 | 顶栏 40；主栏顶距 24、左 16 / 右 24 / 底 24、栏间 gap 16，**宽随浏览器、内容区背景高随内容**（宽 `flex: 1`、内容 `100%`，不锁 1920/1592；壳 `min-height: 100vh`，`.ly-body` 与渐变背景 `height: auto`，不锁 1080、不裁切；侧栏 `sticky`、`top: 0`、高 `100vh`（或 `100dvh`），不随内容滚走，菜单超出只滚 `.ly-nav`；顶栏 `sticky`、`top: 24px`，留在视口顶部；滚的是主栏里的页头和内容）；右侧四项必有（换肤→通知→角色→用户）；侧栏展开 240、透明底（品牌竖排且水平居中：logo→系统名→学校名）、收起总宽 64（图标区 40，logo 48×48 水平居中）；导航分类 `.ly-nav-group` 浅色底 `rgba(255,255,255,0.25)`、圆角 16；单个菜单高 40；无下级不带展开/收起图标，默认不带下钻图标；选中圆角 8；面包屑与用户栏同宽对齐。页头 `.ly-page-head` 独立白卡：标题一行 `24/32`、辅助说明单独一行 `14/22`，与内容卡间距 16。下钻页标题行前有返回 |
| 主页 / 工作台 | `layout-1`；12 栏栅格、模块间距 24（模块 `margin: 0`，间距只走 gap）；首行 4 枚浅色渐变小卡（能加渐变就加渐变，`DESIGN.md` §7 tone）；`.stat-card` / `.kpi-card` 同规；主 8 / 侧 4；待办条目遵循 16 上下距；模块示意可增减；文案占位 |
| 列表 | 无树。页头独立白卡；工具条含主 / 次 / 禁用次 / 危险；右侧 `.ly-search`（范围单选气泡「全部」，触发条描边 `1px` 控件色 + 主题色内阴影输入 + 查询 + 重置 + 「高级搜索」文字链气泡）；表宽 100% 随内容卡；表头文字不加粗（字重 400），按列属性挂 `.ly-th-sort` / `.ly-th-filter` 标准 SVG；状态 `.ly-tag` 高 22、背景宽随文案、列内左对齐，按状态色系（processing 蓝 / success 绿 / error 红 / warning 橙 / muted 灰）；开关 `.ly-switch` 28×16；文件 `.ly-file` 字 `#397EF0`；末列操作 `.ly-ops` 表头与按钮左对齐、列宽随最多操作项、距右 16；输入与按钮高严格 32；分页高 32，左统计、右翻页 |
| 带树 | 页头通栏独立白卡；树卡片宽 260（顶搜索 + 树）；有下级 = caret + 文件夹主色，末级 = spacer + 文件灰（选中变主色）；点 caret 只切展开、点行选中并展开全部下级；与右栏间距 24；工具条只在右栏；表不伸进树；分页左统计、右翻页，高 32 |
| 表单 | 一次只显示当前步。步骤条五步，箭头固定向右。点步骤或上一步/下一步切换对应面板，其余 `hidden`；第一步上一步、最后一步下一步为 disabled。内容卡背景随当前步高度，不拉满视口；更高时页面滚动，不裁切。壳为标志 + 名称 + 副标题，顶栏面包屑「当前位置：一级页面 / 二级页面」，右侧换肤、通知、角色、用户；页头独立白卡（圆形返回 28、标题 24/32、说明 14/22），内容在下方圆角白卡内，卡宽 100%。分类标题高 40；双列 `1fr` 自适应；输入/下拉/日期高 32（勿用 28）、宽 100%、字段行高 78；各步合起来含输入、下拉、单日、日期区间、带 0/200 的多行、单选、多选、上传图片、上传文件、带完整工具条（撤销重做、样式、对齐列表、插入、全屏）的富文本；底栏为上一步、取消、暂存、下一步 |
| 卡片列表 | 同一壳 `card-list`，一页一种卡。网格宽 100%、间距 16（卡片 `margin: 0`，卡内标题与描述外边距 0）。列数随视口。页签为简洁分段（浅底轨道 + 白底选中）。`brief` 桌面四列、最小高 108、圆图标与两行元数据、可选绿角标，有分页。`action` 五页签、桌面四列、最小高 212、双角标与底栏三操作，有分页。`cover` 五页签加工具条、桌面七列、最小高 251，悬停才出查看/导出，无分页。`summary` 五页签、桌面四列、最小高 180、摘要与头像时间，无分页。`catalog` 筛选胶囊加搜索、桌面五列、最小高 104，有分页。页签和筛选只切换 `is-current` |
| 抽屉 | 宽 503 贴右全高；头 48；内容宽 440；底 64。详情只有「关闭」，没有确定。编辑底栏为取消和确定，确定不提交。默认变体 Default |
| 弹窗 | `728×637`，遮罩铺满页面根 |
| 登录 | 全屏背景图；左上 logo + 系统名；右卡宽约 `400`；输入与登录高 `44`；含记住密码、忘记密码、浏览器建议；无左侧愿景大字 |
| 类名 | 只用本节 `ly-` 类，不另起一套类名 |
