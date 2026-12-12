/**
 * 按现行 index.html 可见表头/标签/按钮，为排课各菜单生成完整 V0 sync md，
 * 再用样式基线重渲 docx。不跑会清空整包的 generate-schedule-menu-prds.mjs。
 *
 * 薄菜单：原型内容少则正文短，但可见项写全。
 *
 * 用法：node scripts/sync-all-schedule-menu-prds-from-prototype.mjs [--skip-time-setting] [--render]
 */
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { execFileSync } from 'child_process';
import { MENUS } from './schedule-prd-menus.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const HTML = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const OUT_ROOT = path.join(ROOT, '参考文档', '3、排课管理');
const RENDER = path.join(__dirname, 'render-md-schedule-prd-docx.mjs');
const VER = '20261212V1';
const SKIP_TIME = process.argv.includes('--skip-time-setting');
const DO_RENDER = process.argv.includes('--render');

/** @type {{id:string, page:string, detailPage?:string, extraPages?:string[]}[]} */
const PAGE_MAP = [
  { id: 'workflow', page: 'page-schedule-workflow' },
  { id: 'module-setting', page: 'page-schedule-module-setting' },
  { id: 'period', page: 'page-schedule-period' },
  { id: 'time-setting', page: 'page-schedule-time-setting' },
  { id: 'rule-setting', page: 'page-schedule-rule-setting' },
  { id: 'schedule-time', page: 'page-schedule-time', detailPage: 'page-schedule-time-detail' },
  { id: 'schedule-teacher', page: 'page-schedule-teacher', detailPage: 'page-schedule-time-detail' },
  { id: 'schedule-course', page: 'page-schedule-course', detailPage: 'page-schedule-time-detail' },
  { id: 'joint', page: 'page-schedule-joint', extraPages: ['page-schedule-joint-demo'] },
  { id: 'time-conflict', page: 'page-schedule-time-conflict' },
  { id: 'room-week', page: 'page-schedule-room-week', detailPage: 'page-schedule-room-detail' },
  { id: 'room-category', page: 'page-schedule-room-category', detailPage: 'page-schedule-room-detail' },
  { id: 'room-conflict', page: 'page-schedule-room-conflict' },
  { id: 'timetable-query', page: 'page-schedule-timetable-query' },
  { id: 'density-query', page: 'page-schedule-density-query' },
  { id: 'room-open', page: 'page-adjustment-room-open' },
  { id: 'reason-type', page: 'page-adjustment-reason-type' },
  { id: 'adj-teacher', page: 'page-adjustment-teacher' },
  { id: 'adj-approval', page: 'page-adjustment-approval' },
  { id: 'adj-admin', page: 'page-adjustment-admin' },
  { id: 'adj-record', page: 'page-adjustment-record' },
  { id: 'holiday', page: 'page-adjustment-holiday' },
  { id: 'batch', page: 'page-adjustment-batch' }
];

function slicePage(pageId) {
  // 取该 page section 开标签到其配对的第一层 </section>（避免吞进后续页面/弹窗）
  const openRe = new RegExp(`<section\\b[^>]*\\bid="${pageId}"[^>]*>`, 'i');
  const m = openRe.exec(HTML);
  if (!m) return '';
  const start = m.index;
  let i = start + m[0].length;
  let depth = 1;
  const tagRe = /<\/?section\b[^>]*>/gi;
  tagRe.lastIndex = i;
  let t;
  while ((t = tagRe.exec(HTML))) {
    if (/^<\/section/i.test(t[0])) depth -= 1;
    else depth += 1;
    if (depth === 0) {
      let chunk = HTML.slice(start, t.index + t[0].length);
      // 去掉 HTML 注释，避免吃到已弃用表头/按钮
      chunk = chunk.replace(/<!--[\s\S]*?-->/g, '');
      return chunk;
    }
  }
  return HTML.slice(start, start + 8000).replace(/<!--[\s\S]*?-->/g, '');
}

function stripTags(s) {
  return String(s || '')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&')
    .replace(/\s+/g, ' ')
    .trim();
}

function uniq(arr) {
  return [...new Set(arr.filter(Boolean))];
}

function extract(pageHtml) {
  const labels = uniq([...pageHtml.matchAll(/<label\b[^>]*>([\s\S]*?)<\/label>/gi)].map(m => stripTags(m[1])))
    .filter(t => t.length && t.length < 80);
  const ths = uniq([...pageHtml.matchAll(/<th\b[^>]*>([\s\S]*?)<\/th>/gi)].map(m => stripTags(m[1])))
    .filter(t => t && t !== '↕' && t.length < 120);
  // 去掉注释掉的表头残留：简单过滤含「已去掉」「弃用」的不在此层处理；HTML 注释内 th 仍可能被吃到——用粗过滤
  const thsLive = ths.filter(t => !/^(排课开始|排课结束|排教室开始|排教室结束|教师使用开放时间|学生查看开放时间)$/.test(t));
  const btns = uniq([...pageHtml.matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/gi)].map(m => stripTags(m[1])))
    .filter(t => t && !['×', '▾', '+', '−', '!'].includes(t) && t.length < 40);
  const h1 = stripTags((pageHtml.match(/<h1\b[^>]*>([\s\S]*?)<\/h1>/i) || [])[1] || '');
  const tabs = uniq([...pageHtml.matchAll(/<button\b[^>]*class="[^"]*\btab\b[^"]*"[^>]*>([\s\S]*?)<\/button>/gi)].map(m => stripTags(m[1])));
  return { h1, labels, ths: thsLive, btns, tabs };
}

function mdTable(headers, rows) {
  if (!rows.length) return '_（原型本区无独立项）_\n';
  const lines = [
    `| ${headers.join(' | ')} |`,
    `| ${headers.map(() => '------').join(' | ')} |`,
    ...rows.map(r => `| ${r.map(c => String(c ?? '').replace(/\|/g, '\\|')).join(' | ')} |`)
  ];
  return lines.join('\n') + '\n';
}

function buildMd(menu, extractMain, extractDetail, extractExtras) {
  const docName = `厦大马来分校本科教务系统产品需求文档 — ${menu.name}`;
  const thRows = extractMain.ths.map((t, i) => [`C${String(i + 1).padStart(3, '0')}`, t, '列表展示', '只读/可编以原型为准']);
  const qRows = extractMain.labels.map((t, i) => [`Q${String(i + 1).padStart(3, '0')}`, t, '查询/表单控件', '以原型为准']);
  const btnRows = extractMain.btns.map((t, i) => [`B${String(i + 1).padStart(3, '0')}`, t, '功能按钮']);
  const funcRows = (menu.funcs || []).map(f => [f[0], f[1], f[2], f[3] || '', f[6] || '', f[7] || '']);
  const ruleRows = (menu.rules || []).map(r => [r[0], r[1], r[2], r[3]]);

  let detailSec = '';
  if (extractDetail && (extractDetail.ths.length || extractDetail.labels.length || extractDetail.btns.length)) {
    detailSec = `
### 5.5 详情页可见能力（\`${menu.detailPage || ''}\`）

> 本菜单列表进入的详情；排时间/排教室详情为独立产品面，本文只描述与本入口相关的可见能力，不串改另一侧。

**详情工具栏/按钮**

${mdTable(['序号', '按钮'], extractDetail.btns.map((t, i) => [i + 1, t]))}

**详情筛选/设置标签**

${mdTable(['序号', '标签'], extractDetail.labels.map((t, i) => [i + 1, t]))}

**详情表头（若有）**

${mdTable(['序号', '列名'], extractDetail.ths.map((t, i) => [i + 1, t]))}
`;
  }

  let extraSec = '';
  if (extractExtras?.length) {
    extraSec = extractExtras.map((ex, idx) => `
### 5.${6 + idx} 关联页 \`${ex.page}\` 可见摘录

${mdTable(['类型', '文案'], [
  ...ex.data.tabs.map(t => ['Tab', t]),
  ...ex.data.btns.slice(0, 20).map(t => ['按钮', t]),
  ...ex.data.labels.slice(0, 20).map(t => ['标签', t]),
  ...ex.data.ths.slice(0, 20).map(t => ['表头', t])
])}
`).join('\n');
  }

  const tabLine = extractMain.tabs.length
    ? extractMain.tabs.map(t => `- Tab / 分段：${t}`).join('\n')
    : '- （本页无 Tab 分段或以单页为主）';

  return `# ${docName}

文档版本：${VER}-sync　模板：PRD V3.1　纸张：A4 横向　表格：小五·水平垂直居中

填写口径：不区分已确认/未确认；仅私自补充项标（待商榷）/（仅占位）
真源：现行原型 \`#${menu.page}\` 可见文案 + tip/alert；命名禁止自造简写
审阅：以同目录 **.docx** 为主；本 md 为可 diff 对照正文
说明：审阅通过前仍标 **V0**。原型内容少则文档可短，但可见字段/按钮不得漏记。

---

## 0. 文档信息

| 项目 | 内容 |
|------|------|
| 需求文档名称 | ${docName} |
| 菜单路径 | 排课管理 → ${menu.group} → ${menu.name} |
| 英文名称 | ${menu.en} |
| 文档版本 | ${VER}-sync |
| 原型 | \`#${menu.page}\` |

---

## 1. 文档概述

### 1.1 文档目的

说明本菜单界面树、字段矩阵、功能与业务规则，供产品、研发、测试与 AI 编码统一依据。

### 1.2 填写口径

- 正文不区分「已确认 / 未确认」。
- 界面名称、表头、按钮以原型可见完整文案为准，禁止自造简写。
- 排时间与排教室为两个独立产品面：改一侧时禁止顺手改另一侧。

### 1.3 建设背景

${menu.goal}

---

## 2. 菜单与功能范围

### 2.1 菜单路径

| 层级 | 中文名称 | 英文名称 | 说明 |
|------|----------|----------|------|
| 一级 | 排课管理 | Schedule Management | 侧栏 |
| 分组 | ${menu.group} | — | — |
| 二级菜单 | ${menu.name} | ${menu.en} | 本需求文档对应范围 |

### 2.2 建设目标

${menu.goal}

### 2.3 非目标

${menu.nonGoals}

### 2.4 角色与权限

| 角色 | 可见范围 | 可操作能力 | 权限口径 |
|------|----------|------------|----------|
| — | 本菜单 | 以原型可见操作为准 | ${menu.roles || '—'} |

---

## 3. 界面结构与所属关系

### 3.1 界面结构树

\`\`\`text
${menu.uiTree || `P01 ${menu.name}【页面】 ${menu.page}`}
\`\`\`

${tabLine}

### 3.2 界面关系总表

${mdTable(
  ['界面ID', '父级', '名称', '类型', '入口', '原型对应'],
  [
    ['P01', '—', menu.name, '页面', '侧栏', `#${menu.page}`],
    ...(menu.detailPage ? [['详情', 'P01', '详情页', '页面', '列表操作进入', `#${menu.detailPage}`]] : [])
  ]
)}

---

## 4. 界面详细需求（布局标准）

以现行原型布局与查询标准为准：上查询（首行最多 4 条件 + 右侧查询/重置；条件>4 时展开）、下列表；日期/周次起止等一组控件占 1 格。

页面标题（原型 h1）：${extractMain.h1 || menu.name}

---

## 5. 字段信息与状态矩阵

### 5.1 列表区表头（摘自原型 \`<th>\`）

${mdTable(['字段ID', '字段名称', '区域', '说明'], thRows.length ? thRows : [['—', '（本页无数据表头或表头由脚本动态生成）', '列表', '以运行时表头为准，实现时对照页面']])}

### 5.2 查询区 / 表单标签（摘自原型 \`<label>\`）

${mdTable(['字段ID', '字段名称', '区域', '说明'], qRows.length ? qRows : [['—', '（本页无独立 label 或条件在其它控件）', '查询', '—']])}

### 5.3 功能按钮（摘自原型 \`<button>\` 可见文案）

${mdTable(['按钮ID', '按钮文案', '类型'], btnRows.length ? btnRows : [['—', '（无明显按钮文案或为图标钮）', '—']])}

### 5.4 生成器字段线索（仅供对照，真源仍是原型）

**列表字段（历史 MENUS）**

${mdTable(['字段ID', '界面', '名称', '英文', '类型', '列表态'], (menu.listFields || []).map(r => r.slice(0, 6)))}

**查询字段（历史 MENUS）**

${mdTable(['字段ID', '界面', '名称', '英文', '类型', '状态'], (menu.queryFields || []).map(r => r.slice(0, 6)))}

**表单字段（历史 MENUS）**

${mdTable(['字段ID', '界面', '名称', '英文', '类型'], (menu.formFields || []).map(r => r.slice(0, 5)))}
${detailSec}${extraSec}
---

## 6. 功能与交互清单

${mdTable(['功能ID', '界面', '功能名称', '操作类型', '处理逻辑', '成功结果'], funcRows.length ? funcRows : [['F001', 'P01', '进入本菜单', '导航', '打开页面', '可见']])}

---

## 7. 业务规则

${mdTable(['规则ID', '规则名称', '作用对象', '规则内容'], ruleRows.length ? ruleRows : [['规则001', '以原型为准', 'P01', '可见交互以现行原型 tip/alert 与页面行为为准']])}

---

## 8～10. 数据流转 / 流程 / 原型对照

- 前置：${menu.pre || '—'}
- 产出：${menu.produce || '—'}
- 下游：${menu.down || '—'}
- 主路径：${menu.flow || '进入菜单 → 按查询/列表/表单完成任务'}
- 开放问题：${menu.open || '无'}

---

## 11. 待商榷

仅当条文为撰写私自补充时标（待商榷）。本 sync 稿字段名以原型可见文案为准。

---

## 附录 · 原型摘录校验

本文件由 \`scripts/sync-all-schedule-menu-prds-from-prototype.mjs\` 根据 \`index.html\` 可见节点生成；若表头由 JS 动态写入导致静态 HTML 缺列，实现/审阅时以浏览器实际表头补全，不得省略。
`;
}

function menuDir(menu) {
  return path.join(OUT_ROOT, `${menu.groupNo}_${menu.group}`, `${menu.menuNo}_${menu.name}`, `${menu.name}${VER}`);
}

function main() {
  const byId = Object.fromEntries(MENUS.map(m => [m.id, m]));
  const done = [];
  for (const pm of PAGE_MAP) {
    const menu = byId[pm.id];
    if (!menu) {
      console.warn('SKIP missing menu', pm.id);
      continue;
    }
    if (SKIP_TIME && pm.id === 'time-setting') {
      console.log('SKIP time-setting (manual sync kept)');
      continue;
    }
    // 排课时间设置已人工深度 sync：默认也跳过，除非未传 --skip-time-setting 且强制
    if (pm.id === 'time-setting' && SKIP_TIME) continue;
    if (pm.id === 'time-setting') {
      // 仍跳过，避免覆盖人工稿；用 --force-time-setting 才覆盖
      if (!process.argv.includes('--force-time-setting')) {
        console.log('SKIP time-setting (keep manual md)');
        done.push(menu.name);
        continue;
      }
    }

    const mainHtml = slicePage(pm.page);
    const mainEx = extract(mainHtml);
    const detailEx = pm.detailPage ? extract(slicePage(pm.detailPage)) : null;
    const extras = (pm.extraPages || []).map(p => ({ page: p, data: extract(slicePage(p)) }));
    const md = buildMd({ ...menu, page: pm.page, detailPage: pm.detailPage }, mainEx, detailEx, extras);
    const dir = menuDir(menu);
    fs.mkdirSync(dir, { recursive: true });
    const mdPath = path.join(dir, `${menu.name}${VER}.md`);
    fs.writeFileSync(mdPath, md, 'utf8');
    console.log('MD', path.relative(ROOT, mdPath), `ths=${mainEx.ths.length} labels=${mainEx.labels.length} btns=${mainEx.btns.length}`);
    if (DO_RENDER) {
      execFileSync(process.execPath, [RENDER, mdPath], { stdio: 'inherit' });
    }
    done.push(menu.name);
  }
  console.log('DONE menus', done.length);
}

main();
