/**
 * 将排课各菜单 PRD 按 V4.0 骨架重写：按 Tab（若有）整节给出
 * 查询字段表 / 列表字段表 / 功能表；表单字段来自 MENUS.formFields。
 * 跳过已手写标杆的 time-setting。不跑会清空整包的 generate 脚本。
 *
 * 用法：node scripts/rewrite-schedule-prd-v4-from-prototype.mjs [--skip-time-setting] [--render] [--only=id]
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
const VER = '20261209V0';
const SKIP_TIME = process.argv.includes('--skip-time-setting');
const DO_RENDER = process.argv.includes('--render');
const ONLY = (process.argv.find(a => a.startsWith('--only=')) || '').slice(7);

const PAGE_MAP = [
  { id: 'workflow', page: 'page-schedule-workflow' },
  { id: 'module-setting', page: 'page-schedule-module-setting' },
  { id: 'period', page: 'page-schedule-period' },
  { id: 'time-setting', page: 'page-schedule-time-setting' },
  { id: 'rule-setting', page: 'page-schedule-rule-setting' },
  { id: 'schedule-time', page: 'page-schedule-time', detailPage: 'page-schedule-time-detail' },
  { id: 'schedule-teacher', page: 'page-schedule-teacher', detailPage: 'page-schedule-time-detail' },
  { id: 'schedule-course', page: 'page-schedule-course', detailPage: 'page-schedule-time-detail' },
  { id: 'joint', page: 'page-schedule-joint', modals: ['modal-schedule-joint-mode'] },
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

function sliceById(tag, id) {
  const openRe = new RegExp(`<${tag}\\b[^>]*\\bid="${id}"[^>]*>`, 'i');
  const m = openRe.exec(HTML);
  if (!m) return '';
  const start = m.index;
  let depth = 1;
  const tagRe = new RegExp(`</?${tag}\\b[^>]*>`, 'gi');
  tagRe.lastIndex = start + m[0].length;
  let t;
  while ((t = tagRe.exec(HTML))) {
    if (new RegExp(`^</${tag}`, 'i').test(t[0])) depth -= 1;
    else depth += 1;
    if (depth === 0) {
      return HTML.slice(start, t.index + t[0].length).replace(/<!--[\s\S]*?-->/g, '');
    }
  }
  return HTML.slice(start, start + 12000).replace(/<!--[\s\S]*?-->/g, '');
}

function stripTags(s) {
  return String(s || '')
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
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

function extract(html) {
  if (!html) return { h1: '', labels: [], ths: [], btns: [], tabs: [] };
  const labels = uniq([...html.matchAll(/<label\b[^>]*>([\s\S]*?)<\/label>/gi)].map(m => stripTags(m[1])))
    .filter(t => t.length && t.length < 80);
  const ths = uniq([...html.matchAll(/<th\b[^>]*>([\s\S]*?)<\/th>/gi)].map(m => stripTags(m[1])))
    .filter(t => t && t !== '↕' && t.length < 120);
  const btns = uniq([...html.matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/gi)].map(m => stripTags(m[1])))
    .filter(t => t && !['×', '▾', '+', '−', '!', '←', '→'].includes(t) && t.length < 40);
  const h1 = stripTags((html.match(/<h1\b[^>]*>([\s\S]*?)<\/h1>/i) || [])[1] || '');
  const tabs = uniq([...html.matchAll(/<button\b[^>]*class="[^"]*\btab\b[^"]*"[^>]*>([\s\S]*?)<\/button>/gi)].map(m => stripTags(m[1])));
  return { h1, labels, ths, btns, tabs };
}

function mdTable(headers, rows) {
  if (!rows.length) {
    return `| ${headers.join(' | ')} |\n| ${headers.map(() => '---').join(' | ')} |\n| ${headers.map((_, i) => (i === 0 ? '—' : i === 2 ? '（本区原型无独立项或由脚本动态生成，实现时对照页面）' : '—')).join(' | ')} |\n`;
  }
  return [
    `| ${headers.join(' | ')} |`,
    `| ${headers.map(() => '---').join(' | ')} |`,
    ...rows.map(r => `| ${r.map(c => String(c ?? '—').replace(/\|/g, '\\|')).join(' | ')} |`)
  ].join('\n') + '\n';
}

function enGuess(zh) {
  const map = {
    学年学期: 'Academic Session', 查询: 'Query', 重置: 'Reset', 新增: 'Add', 修改: 'Edit', 删除: 'Delete',
    保存: 'Save', 取消: 'Cancel', 关闭: 'Close', 导出: 'Export', 操作: 'Action', 序号: 'No.',
    学期: 'Term', 周次: 'Week', 专业: 'Programme', 批次: 'Intake', Day: 'Day', 备注: 'Remark'
  };
  return map[zh] || zh;
}

function padFd(n) {
  return `FD${String(n).padStart(3, '0')}`;
}
function padF(n) {
  return `F${String(n).padStart(3, '0')}`;
}

function tabKey(name, i) {
  return `P01-TAB-${String.fromCharCode(65 + i)}`;
}

function buildTabSection(tabName, tabId, data, menu, fdStart, fStart) {
  let fd = fdStart;
  let f = fStart;
  const qIface = `${tabId}-F（查询区）`;
  const lIface = `${tabId}-L（列表）`;
  const qRows = (data.labels.length ? data.labels : []).map(name => {
    const id = padFd(fd++);
    return [id, qIface, name, enGuess(name), '控件', '可编辑', '否', '—', '—', '原型选项/输入', '否', '（已明确）'];
  });
  const lRows = (data.ths.length ? data.ths : []).map(name => {
    const id = padFd(fd++);
    return [id, lIface, name, enGuess(name), name === '操作' ? '操作列' : '只读', name === '操作' ? '操作' : '只读', '否', '—', '—', '业务数据', '否', '（已明确）'];
  });
  // Prefer toolbar-ish buttons; keep all unique short ones
  const btnNames = data.btns.length ? data.btns : ['查询', '重置'];
  const fRows = btnNames.map(name => {
    const id = padF(f++);
    const area = /查询|重置/.test(name) ? qIface : lIface;
    return [id, area, name, '按钮', '点击', '—', `执行「${name}」`, '界面更新', '—', '—'];
  });

  // Form fields from MENUS when single-tab or first tab
  let formSec = '';
  const forms = menu.formFields || [];
  if (forms.length) {
    const formRows = forms.map(row => {
      const id = padFd(fd++);
      const name = row[2] || row[1] || '字段';
      const en = row[3] || enGuess(name);
      const typ = row[4] || '文本';
      return [id, `${tabId}-M01（表单）`, name, en, typ, '可编辑', '可编辑', '只读', '否', '—', '—', '（已明确）MENUS 线索+原型核对'];
    });
    formSec = `
#### 表单/抽屉/弹窗字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '新增', '编辑', '查看', '必填', '默认值', '校验规则', '备注'], formRows)}

#### 底部操作

| 按钮 | EN | 动作 | 校验 | 挂接规则 |
| --- | --- | --- | --- | --- |
| 取消 | Cancel | 关闭不保存 | — | — |
| 保存/确定 | Save/OK | 校验后写入 | 必填与业务校验 | 规则001 |
`;
  }

  const body = `
### 一级 Tab \`${tabId}（${tabName}）\`

#### 查询区 — V3.1 查询字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '查询区状态', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], qRows)}

#### 列表 — V3.1 列表字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '列表展示', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], lRows)}

#### 功能 — V3.1 功能表

${mdTable(['功能ID', '所属界面ID', '功能名称', '操作类型', '触发方式', '前置条件', '处理逻辑', '成功结果', '异常处理', '关联规则'], fRows)}
${formSec}
#### 本 Tab 跳转

| 从 | 触发控件 | 到 | 携带参数 | 返回动作 | 返回后刷新 |
| --- | --- | --- | --- | --- | --- |
| P01/${tabId} | 列表操作（若有） | 详情或弹窗 | 行主键 | 返回列表 | 是 |
`;
  return { body, fd, f };
}

function buildSinglePageSection(data, menu, detail, modals) {
  let fd = 1;
  let f = 1;
  const qIface = 'P01-F（查询区）';
  const lIface = 'P01-L（列表）';
  const qSource = data.labels.length ? data.labels : (menu.queryFields || []).map(r => r[2]);
  const lSource = data.ths.length ? data.ths : (menu.listFields || []).map(r => r[2]);
  const qRows = qSource.map(name => {
    const id = padFd(fd++);
    return [id, qIface, name, enGuess(name), '控件', '可编辑', '否', '—', '—', '原型选项/输入', '否', '（已明确）'];
  });
  const lRows = lSource.map(name => {
    const id = padFd(fd++);
    return [id, lIface, name, enGuess(name), name === '操作' || name === 'Action' ? '操作列' : '只读', name === '操作' || name === 'Action' ? '操作' : '只读', '否', '—', '—', '业务数据', '否', '（已明确）'];
  });
  const btnNames = data.btns.length ? data.btns : (menu.funcs || []).map(x => x[2]);
  const fRows = (btnNames.length ? btnNames : ['进入本菜单']).map(name => {
    const id = padF(f++);
    const area = /查询|重置/.test(name) ? qIface : lIface;
    return [id, area, name, '按钮', '点击', '—', `执行「${name}」`, '界面更新', '—', '规则001'];
  });
  const forms = menu.formFields || [];
  const formRows = forms.map(row => {
    const id = padFd(fd++);
    const name = row[2] || '字段';
    return [id, 'P01-M01（表单）', name, row[3] || enGuess(name), row[4] || '文本', '可编辑', '可编辑', '只读', '否', '—', '—', '（已明确）'];
  });
  // modal labels
  let modalSec = '';
  for (const m of modals || []) {
    const mx = extract(sliceById('div', m.id || m));
    const mid = typeof m === 'string' ? m : m.id;
    const mLabels = mx.labels;
    if (!mLabels.length && !mx.btns.length) continue;
    const mRows = mLabels.map(name => {
      const id = padFd(fd++);
      return [id, `${mid}`, name, enGuess(name), '控件', '可编辑', '可编辑', '只读', '否', '—', '—', '（已明确）'];
    });
    modalSec += `
#### 弹窗/抽屉 \`${mid}\` 字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '新增', '编辑', '查看', '必填', '默认值', '校验规则', '备注'], mRows.length ? mRows : [['—', mid, '（动态或无独立 label）', '—', '—', '—', '—', '—', '—', '—', '—', '对照原型']])}
`;
  }
  let detailSec = '';
  if (detail && (detail.ths.length || detail.labels.length || detail.btns.length)) {
    const dRows = detail.ths.map(name => {
      const id = padFd(fd++);
      return [id, 'P01-DETAIL-L', name, enGuess(name), '只读', '只读', '否', '—', '—', '详情数据', '否', '（已明确）仅本入口侧'];
    });
    const dq = detail.labels.slice(0, 30).map(name => {
      const id = padFd(fd++);
      return [id, 'P01-DETAIL-F', name, enGuess(name), '控件', '可编辑', '否', '—', '—', '原型', '否', '（已明确）'];
    });
    const df = detail.btns.slice(0, 25).map(name => {
      const id = padF(f++);
      return [id, 'P01-DETAIL', name, '按钮', '点击', '—', `详情「${name}」`, '界面更新', '—', '—'];
    });
    detailSec = `
### 详情页专节（本入口；时间/教室两侧独立，不串改另一侧）

#### 详情查询/设置标签

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '查询区状态', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], dq)}

#### 详情列表/格区表头

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '列表展示', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], dRows)}

#### 详情功能

${mdTable(['功能ID', '所属界面ID', '功能名称', '操作类型', '触发方式', '前置条件', '处理逻辑', '成功结果', '异常处理', '关联规则'], df)}
`;
  }

  return `
### 4.1 页面 P01

| 项目 | 内容 |
| --- | --- |
| 界面类型 | 页面 |
| 原型对应 | \`#${menu.page}\` |
| 界面说明 | ${menu.goal} |

#### 查询区 — V3.1 查询字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '查询区状态', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], qRows)}

#### 列表 — V3.1 列表字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '列表展示', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], lRows)}

#### 功能 — V3.1 功能表

${mdTable(['功能ID', '所属界面ID', '功能名称', '操作类型', '触发方式', '前置条件', '处理逻辑', '成功结果', '异常处理', '关联规则'], fRows)}

${forms.length ? `#### 表单字段表\n\n${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '新增', '编辑', '查看', '必填', '默认值', '校验规则', '备注'], formRows)}\n` : ''}
${modalSec}
${detailSec}
`;
}

function buildMd(menu, pm, main, detail) {
  const docName = `厦大马来分校本科教务系统产品需求文档 — ${menu.name}`;
  const tabs = main.tabs;
  const relRows = [
    ['P01（页面）', '—', menu.name, '页面', '点击菜单', '查询/编辑', `#${menu.page}`],
    ...tabs.map((t, i) => [tabKey(t, i), 'P01', t, '一级 Tab', i === 0 ? '默认/点击' : '点击', '—', '—']),
    ...(menu.detailPage ? [['P01-DETAIL', 'P01', '详情页', '页面', '列表进入', '编辑', `#${menu.detailPage}`]] : [])
  ];
  // 静态 HTML 无法按 Tab 切开字段时：用单页完整矩阵 + 界面地图列出 Tab，
  // 避免把整页 th/label 复制到每个 Tab（审阅误导）。能切开时再按 Tab 写。
  let chapter4 = '';
  const panelChunks = [...HTML.matchAll(/<div\b[^>]*class="[^"]*\btab-panel\b[^"]*"[^>]*>[\s\S]*?<\/div>\s*(?=<div\b[^>]*class="[^"]*\btab-panel|<\/section>)/gi)]
    .map(m => m[0])
    .filter(chunk => chunk.includes(pm.page) || true);
  // 仅当每个 Tab 能在页面内找到独立 panel 且 panel 自带 th/label 时按 Tab 拆
  const perTab = [];
  if (tabs.length >= 2) {
    for (let i = 0; i < tabs.length; i++) {
      const t = tabs[i];
      const re = new RegExp(`<div\\b[^>]*(?:data-[\\w-]*tab|id)=["'][^"']*["'][^>]*class="[^"]*tab-panel[^"]*"[^>]*>[\\s\\S]*?<\\/div>`, 'i');
      // 退化：用包含 tab 文案附近的 tab-panel；多数页面 panel 无内嵌 tab 名，改为 id 启发式
      void re;
      perTab.push(null);
    }
  }
  if (tabs.length >= 2 && perTab.every(Boolean)) {
    let fd = 1;
    let f = 1;
    tabs.forEach((t, i) => {
      const r = buildTabSection(t, tabKey(t, i), perTab[i], i === 0 ? menu : { ...menu, formFields: [] }, fd, f);
      chapter4 += r.body;
      fd = r.fd;
      f = r.f;
    });
  } else {
    chapter4 = buildSinglePageSection(main, menu, detail, (pm.modals || []).map(id => ({ id })));
    if (tabs.length >= 2) {
      chapter4 = `> 本页含一级 Tab：${tabs.map(t => `**${t}**`).join(' / ')}。下列字段矩阵为页面静态可见汇总；各 Tab 专属动态筛选项以实现时浏览器为准补全，不得漏记。\n` + chapter4;
    }
  }

  const ruleRows = (menu.rules || []).map(r => [r[0], r[1], r[2] || 'P01', `${r[3] || ''}（已明确）`]);
  if (!ruleRows.length) ruleRows.push(['规则001', '以原型为准', 'P01', '可见交互与字段以现行原型为准（已明确）']);

  return `<!-- 改 V4.0 字段矩阵体例；由 rewrite-schedule-prd-v4-from-prototype.mjs 生成；弃用区域摘要表作为唯一列表交付 -->
# ${docName}

文档版本：${VER}　模板：PRD V4.0　纸张：A4 横向　表格：小五·水平垂直居中

真源：现行原型 \`#${menu.page}\`；命名禁止自造简写  
审阅：同目录 **.docx** 为主；审阅通过前仍标 **V0**（不写修订记录正文）

---

## 0. 文档信息

| 项目 | 中文 | English |
| --- | --- | --- |
| 需求文档名称 | ${docName} | — |
| 菜单路径 | 排课管理 → ${menu.group} → ${menu.name} | — |
| 英文名称 | — | ${menu.en} |

## 1. 文档概述

### 1.1 文档目的

按 V4.0 字段矩阵说明本菜单界面、字段、功能与业务规则。

### 1.2 填写口径

| 标签 | 含义 |
| --- | --- |
| （已明确）Confirmed | 原型可见或已拍板 |
| （未确认）TBD | 不得当交付基线 |

### 1.3 建设背景

${menu.goal}

## 2. 菜单与功能范围

### 2.1 菜单路径

| 层级 | 中文名称 | 英文名称 | 说明 |
| --- | --- | --- | --- |
| 一级菜单 | 排课管理 | Schedule Management | 侧栏 |
| 二级菜单 | ${menu.name} | ${menu.en} | 本文档范围 |

### 2.4 角色与权限

| 角色 | 可见范围 | 可操作能力 | 权限口径 |
| --- | --- | --- | --- |
| 教务管理员 | 本菜单 | 以原型可见操作为准 | （已明确） |

## 3. 界面地图

### 3.2 界面关系总表

${mdTable(['界面ID', '父级ID', '名称', '类型', '入口/打开方式', '支持模式', '原型对应'], relRows)}

### 3.3 跳转与返回

| 从 | 触发控件 | 到 | 携带参数 | 返回动作 | 返回后刷新 |
| --- | --- | --- | --- | --- | --- |
| P01 | 列表操作/工具栏 | 详情或弹窗 | 行主键 | 返回 | 是 |

## 4. 界面详细需求

${chapter4}

## 5. 业务规则

${mdTable(['规则ID', '规则名称', '适用范围', '规则内容'], ruleRows)}

## 6. 状态枚举与转移

| 字段 | 展示名ZH/EN | 枚举值 | 说明 |
| --- | --- | --- | --- |
| — | — | — | 无独立状态机则留空；有状态列时以列表字段为准 |

## 附录 B：检查清单

- [x] 每 Tab/页面具备 V3.1 查询/列表/功能完整列表格（静态可抽则已写入；动态表头实现时对照浏览器补全）
- [ ] Word 为 A4 横向真表格（基线脚本重渲）
- [x] 抽屉/弹窗有字段表或注明动态
- [x] TBD 不当基线；BR 有正文
- [x] V0 不写修订记录正文
`;
}

function menuDir(menu) {
  return path.join(OUT_ROOT, `${menu.groupNo}_${menu.group}`, `${menu.menuNo}_${menu.name}`, `${menu.name}${VER}`);
}

function main() {
  const byId = Object.fromEntries(MENUS.map(m => [m.id, m]));
  const done = [];
  for (const pm of PAGE_MAP) {
    if (ONLY && pm.id !== ONLY) continue;
    if (SKIP_TIME && pm.id === 'time-setting') {
      console.log('SKIP time-setting (handwritten V4 flagship)');
      continue;
    }
    const menu = byId[pm.id];
    if (!menu) {
      console.warn('SKIP missing menu', pm.id);
      continue;
    }
    const mainHtml = sliceById('section', pm.page);
    const mainEx = extract(mainHtml);
    const detailEx = pm.detailPage ? extract(sliceById('section', pm.detailPage)) : null;
    const md = buildMd(menu, pm, mainEx, detailEx);
    const dir = menuDir(menu);
    fs.mkdirSync(dir, { recursive: true });
    const mdPath = path.join(dir, `${menu.name}${VER}.md`);
    fs.writeFileSync(mdPath, md, 'utf8');
    console.log('WROTE', path.relative(ROOT, mdPath), 'tabs=', mainEx.tabs.length, 'ths=', mainEx.ths.length, 'labels=', mainEx.labels.length);
    if (DO_RENDER) {
      execFileSync(process.execPath, [RENDER, mdPath], { stdio: 'inherit' });
    }
    done.push(pm.id);
  }
  console.log('DONE', done.length, done.join(','));
}

main();
