/**
 * 确认 11=C：全量落地
 * - 强化 V4 字段矩阵（控件类型精度、中英分列、词表）
 * - 新建「排课表时间详情 / 排课表教室详情」成册（唯一维护源）
 * - 列表菜单附录 D 内嵌成册全文副本
 * - 跳过手写标杆「排课时间设置」
 * - 可选 --render 出 docx
 *
 * 用法：node scripts/implement-schedule-prd-c-flagship.mjs [--render] [--only=id]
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
const DO_RENDER = process.argv.includes('--render');
const ONLY = (process.argv.find(a => a.startsWith('--only=')) || '').slice(7);

const PAGE_MAP = [
  { id: 'workflow', page: 'page-schedule-workflow' },
  { id: 'module-setting', page: 'page-schedule-module-setting' },
  { id: 'period', page: 'page-schedule-period', modals: ['modal-schedule-period'] },
  { id: 'time-setting', page: 'page-schedule-time-setting' },
  { id: 'rule-setting', page: 'page-schedule-rule-setting' },
  { id: 'schedule-time', page: 'page-schedule-time', detailBooklet: 'time' },
  { id: 'schedule-teacher', page: 'page-schedule-teacher', detailBooklet: 'time' },
  { id: 'schedule-course', page: 'page-schedule-course', detailBooklet: 'time' },
  { id: 'joint', page: 'page-schedule-joint', modals: ['modal-schedule-joint-mode'], detailBooklet: 'time' },
  { id: 'time-conflict', page: 'page-schedule-time-conflict' },
  { id: 'room-week', page: 'page-schedule-room-week', detailBooklet: 'room' },
  { id: 'room-category', page: 'page-schedule-room-category', detailBooklet: 'room' },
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

const EN = {
  学年学期: 'Academic Session',
  排课状态: 'Schedule Status',
  排教室状态: 'Room Arrange Status',
  学院: 'School / College',
  专业: 'Programme',
  入学批次: 'Intake',
  上课批次: 'Class Batch',
  星期: 'Day',
  周次: 'Week',
  开放星期: 'Day',
  开放周次: 'Week',
  排课周次: 'Scheduling Weeks',
  起始周次: 'Week From',
  截止周次: 'Week To',
  // 禁止 Weeks/Weekday：确认统一 周次=Week、星期=Day
  Weeks: 'Week',
  Weekday: 'Day',
  Weekdays: 'Day',
  'Venue Type': 'Venue Type',
  'Classroom Type': 'Classroom Type',
  Block: 'Block',
  'Venue Name': 'Venue Name',
  查询: 'Query',
  重置: 'Reset',
  新增: 'Add',
  修改: 'Edit',
  删除: 'Delete',
  保存: 'Save',
  取消: 'Cancel',
  关闭: 'Close',
  导出: 'Export',
  操作: 'Action',
  序号: 'No.',
  备注: 'Remark',
  教师工号: 'Staff ID',
  教师姓名: 'Lecturer',
  课号: 'Course Code',
  'Course Code': 'Course Code',
  一键导入时间: 'One-click Import Time',
  一键导入场地: 'One-click Import Venue',
  撤销排课: 'Undo Schedule',
  批量撤场地: 'Batch Clear Venue',
  返回: 'Back',
  全选: 'Select All',
  已排完: 'Done',
  未排完: 'Pending',
  未排: 'Unassigned',
  待定: 'On Hold',
  锁定: 'Locked',
  节次类型: 'Period Grain',
  大节次: 'Large Period',
  小节次: 'Small Period',
  场地偏好: 'Venue Preference',
  共同授课课号: 'Shared Teaching Code',
  教师冲突: 'Teacher Conflict',
  学生冲突: 'Student Conflict',
  禁排时段: 'Forbidden Slot',
  售罄: 'Sold Out',
  超排: 'Overbooked',
  预重修冲突: 'Retake Conflict',
  先修冲突: 'Prerequisite Conflict'
};

function enGuess(zh) {
  if (EN[zh]) return EN[zh];
  if (/^[A-Za-z0-9 /&()._-]+$/.test(zh)) return zh;
  return zh;
}

function remarkFor(name) {
  if (name === '学院') {
    return '（已明确）界面短名「学院」；语义主维=开课学院/学院归属，非教师所属部门';
  }
  if (name === '专业') {
    return '（已明确）界面短名「专业」；语义主维=开课专业/Programme，非教师所属专业';
  }
  if (name === '学年学期') return '（已明确）全站统一「学年学期」，英文 Academic Session（确认5）';
  if (name === '排课状态') return '（已明确）筛选项与列表列统一「排课状态」，不用「是否已排完」（确认10）';
  if (name === '星期') return '（已明确）中文「星期」，英文名 Day（确认9）';
  if (name === '周次') return '（已明确）中文「周次」，英文名 Week；「排课周次」保留原名（确认9）';
  if (name === 'Venue Type') return '（已明确）一级场地类型；≠ Classroom Type（确认8）';
  if (name === 'Classroom Type') return '（已明确）二级教室类型，细于 Venue Type（确认8）';
  if (name === 'Block') return '（已明确）楼栋英文 Block（确认8）';
  return '（已明确）';
}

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
      return HTML.slice(start, t.index + t[0].length);
    }
  }
  return HTML.slice(start, start + 20000);
}

function stripComments(html) {
  return String(html || '').replace(/<!--[\s\S]*?-->/g, '');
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
  const seen = new Set();
  const out = [];
  for (const x of arr) {
    if (!x || seen.has(x)) continue;
    seen.add(x);
    out.push(x);
  }
  return out;
}

/** 推断控件类型（确认4=A）；只看本 label 到下一 label 之间，避免串到后续多选 */
function inferControlType(chunkAfterLabel) {
  const nextLabel = chunkAfterLabel.search(/<label\b/i);
  const s = chunkAfterLabel.slice(0, nextLabel >= 0 ? Math.min(nextLabel, 600) : 600);
  // 优先识别「标签包裹控件」：<label><input type=checkbox> 文案</label> 已在外层处理
  if (/clo-multiselect|multiselect/i.test(s)) return '多选下拉';
  if (/<select\b/i.test(s)) return '下拉框';
  if (/type="number"/i.test(s)) return '数字框';
  if (/type="date"|datetime|date-from|adj-pick-btn/i.test(s)) return '日期/日期时间';
  if (/type="checkbox"/i.test(s)) return '复选框';
  if (/type="radio"|role="radiogroup"/i.test(s)) return '单选框';
  if (/<textarea\b/i.test(s)) return '多行文本';
  if (/<input\b/i.test(s)) return '文本框';
  return '控件';
}

const NOISE_LABEL = /^(全部|是|否|大节次|小节次|冲突类型|课程\s*×|教师\s*×|教室\s*×|显示全部场地|显示项|课卡内容)$/i;

function stripElementById(html, id) {
  const openRe = new RegExp(`<div\\b[^>]*\\bid="${id}"[^>]*>`, 'i');
  const m = openRe.exec(html);
  if (!m) return html;
  let depth = 1;
  const tagRe = /<\/?div\b[^>]*>/gi;
  tagRe.lastIndex = m.index + m[0].length;
  let t;
  while ((t = tagRe.exec(html))) {
    if (/^<\/div/i.test(t[0])) depth -= 1;
    else depth += 1;
    if (depth === 0) {
      return html.slice(0, m.index) + html.slice(t.index + t[0].length);
    }
  }
  return html;
}

function extractFields(html, { phase } = {}) {
  let h = stripComments(html);
  if (phase === 'time') {
    // 去掉明确仅教室侧的块（保留共用）
    h = h.replace(/\sdata-sch-phase-tab="room"[^>]*>[\s\S]*?(?=<(?:div|button|aside|section)\b)/gi, '>');
    // 教室课表筛选面板在时间详情 DOM 内但默认 hidden，属教室产品面
    h = stripElementById(h, 'schedule-detail-room-filter-panel');
  } else if (phase === 'room') {
    h = h.replace(/\sdata-sch-phase-tab="time"[^>]*>[\s\S]*?(?=<(?:div|button|aside|section)\b)/gi, '>');
  }
  const labels = [];
  const labelRe = /<label\b([^>]*)>([\s\S]*?)<\/label>/gi;
  let m;
  while ((m = labelRe.exec(h))) {
    const attrs = m[1] || '';
    const rawInner = m[2] || '';
    // 视图开关：label 内嵌 checkbox，文案在文本节点
    const name = stripTags(rawInner).replace(/\s*[：:]\s*$/, '');
    if (!name || name.length > 80 || NOISE_LABEL.test(name)) continue;
    if (phase === 'time' && /节次类型|一键导入场地|批量撤场地|未排$|待定$|锁定$|教室筛选|有效座位数|桌椅类型|教室设备|教室软件|显示全部场地|学生\s*×/.test(name)) continue;
    if (phase === 'room' && /一键导入时间|预重修|先修冲突/.test(name)) continue;
    let typ;
    if (/type="checkbox"/i.test(rawInner) || /type="checkbox"/i.test(attrs)) typ = '复选框';
    else if (/type="radio"/i.test(rawInner)) typ = '单选框';
    else typ = inferControlType(h.slice(m.index + m[0].length));
    labels.push({ name, typ });
  }
  // span 作 label 的特例（节次类型旁等）— 仅教室成册
  if (phase === 'room' || !phase) {
    for (const sm of h.matchAll(/<span\b[^>]*class="[^"]*schedule-room-period-grain-label[^"]*"[^>]*>([\s\S]*?)<\/span>/gi)) {
      const name = stripTags(sm[1]);
      if (name) labels.unshift({ name, typ: '单选组' });
    }
  }
  const ths = uniq([...h.matchAll(/<th\b[^>]*>([\s\S]*?)<\/th>/gi)].map(x => stripTags(x[1])))
    .filter(t => t && t !== '↕' && t.length < 120);
  let btns = uniq([...h.matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/gi)].map(x => stripTags(x[1])))
    .filter(t => t && !['×', '▾', '+', '−', '!', '←', '→'].includes(t) && t.length < 40);
  if (phase === 'time') btns = btns.filter(t => !/一键导入场地|批量撤场地/.test(t));
  if (phase === 'room') btns = btns.filter(t => !/一键导入时间/.test(t));
  const h1 = stripTags((h.match(/<h1\b[^>]*>([\s\S]*?)<\/h1>/i) || [])[1] || '');
  const tabs = uniq([...h.matchAll(/<button\b[^>]*class="[^"]*\btab\b[^"]*"[^>]*>([\s\S]*?)<\/button>/gi)].map(x => stripTags(x[1])));
  // 去重 label 保序
  const seenL = new Set();
  const labelsU = [];
  for (const l of labels) {
    if (seenL.has(l.name)) continue;
    seenL.add(l.name);
    labelsU.push(l);
  }
  return { h1, labels: labelsU, ths, btns, tabs };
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

function padFd(n) {
  return `FD${String(n).padStart(3, '0')}`;
}
function padF(n) {
  return `F${String(n).padStart(3, '0')}`;
}

function normalizeMenuQueryList(menu) {
  // 同步确认项到 MENUS 线索（不改源文件，生成时覆盖展示名）
  const mapName = (n) => {
    if (n === '学期') return '学年学期';
    if (n === '是否已排完') return '排课状态';
    if (n === '场地类型') return 'Venue Type';
    if (n === '教室类型') return 'Classroom Type';
    if (n === '楼栋') return 'Block';
    if (n === 'Day') return '星期';
    if (n === 'Week') return '周次';
    return n;
  };
  return {
    query: (menu.queryFields || []).map(r => {
      const copy = [...r];
      copy[2] = mapName(copy[2]);
      if (copy[2] === '学年学期') copy[3] = 'Academic Session';
      if (copy[2] === '排课状态') copy[3] = 'Schedule Status';
      return copy;
    }),
    list: (menu.listFields || []).map(r => {
      const copy = [...r];
      copy[2] = mapName(String(copy[2]).split('/')[0]) === copy[2] ? mapName(copy[2]) : copy[2];
      return copy;
    })
  };
}

function buildListChapter(menu, main, modals) {
  let fd = 1;
  let f = 1;
  const qIface = 'P01-F（查询区）';
  const lIface = 'P01-L（列表）';
  const { query: qClue, list: lClue } = normalizeMenuQueryList(menu);

  const qSource = main.labels.length
    ? main.labels
    : qClue.map(r => ({ name: r[2], typ: r[4] || '控件' }));
  const lSource = main.ths.length ? main.ths : lClue.map(r => r[2]);

  const qRows = qSource.map(item => {
    const name = typeof item === 'string' ? item : item.name;
    const typ = typeof item === 'string' ? '控件' : (item.typ || '控件');
    const id = padFd(fd++);
    return [id, qIface, name, enGuess(name), typ, '可编辑', '否', '—', '—', '原型选项/输入', '否', remarkFor(name)];
  });
  const lRows = lSource.map(name => {
    const id = padFd(fd++);
    const isOp = name === '操作' || name === 'Action';
    return [id, lIface, name, enGuess(name), isOp ? '操作列' : '只读文本', isOp ? '操作' : '只读', '否', '—', '—', '业务数据', '否', remarkFor(name)];
  });
  const btnNames = main.btns.length ? main.btns : (menu.funcs || []).map(x => x[2]);
  const fRows = (btnNames.length ? btnNames : ['进入本菜单']).map(name => {
    const id = padF(f++);
    const area = /查询|重置/.test(name) ? qIface : lIface;
    return [id, area, name, '按钮', '点击', '—', `执行「${name}」`, '界面更新', '—', '规则001'];
  });

  const forms = menu.formFields || [];
  const formRows = forms.map(row => {
    const id = padFd(fd++);
    const name = mapFormName(row[2] || '字段');
    return [id, 'P01-M01（表单）', name, row[3] || enGuess(name), row[4] || '文本', '可编辑', '可编辑', '只读', '否', '—', '—', remarkFor(name)];
  });

  let modalSec = '';
  for (const mid of modals || []) {
    const mx = extractFields(sliceById('div', mid));
    if (!mx.labels.length && !mx.btns.length) continue;
    const mRows = mx.labels.map(({ name, typ }) => {
      const id = padFd(fd++);
      return [id, mid, name, enGuess(name), typ, '可编辑', '可编辑', '只读', '否', '—', '—', remarkFor(name)];
    });
    modalSec += `
#### 弹窗/抽屉 \`${mid}\` 字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '新增', '编辑', '查看', '必填', '默认值', '校验规则', '备注'], mRows.length ? mRows : [['—', mid, '（动态或无独立 label）', '—', '—', '—', '—', '—', '—', '—', '—', '对照原型']])}
`;
  }

  const tabNote = main.tabs.length >= 2
    ? `> 本页含一级 Tab：${main.tabs.map(t => `**${t}**`).join(' / ')}。下列为页面静态可见字段矩阵；动态表头以实现时浏览器为准补全。\n\n`
    : '';

  return `${tabNote}### 4.1 页面 P01

| 项目 | 内容 |
| --- | --- |
| 界面类型 | 页面 |
| 原型对应 | \`#${menu.page}\` |
| 界面说明 | ${menu.goal} |

#### 查询区 — 查询字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '查询区状态', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], qRows)}

#### 列表 — 列表字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '列表展示', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], lRows)}

#### 功能 — 功能表

${mdTable(['功能ID', '所属界面ID', '功能名称', '操作类型', '触发方式', '前置条件', '处理逻辑', '成功结果', '异常处理', '关联规则'], fRows)}

${forms.length ? `#### 表单字段表\n\n${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '新增', '编辑', '查看', '必填', '默认值', '校验规则', '备注'], formRows)}\n` : ''}
${modalSec}
`;
}

function mapFormName(n) {
  if (n === '学期') return '学年学期';
  if (n === '场地类型') return 'Venue Type';
  if (n === '教室类型') return 'Classroom Type';
  if (n === '楼栋') return 'Block';
  if (n === 'Day') return '星期';
  if (n === 'Week') return '周次';
  return n;
}

function buildBookletMd({ phase, title, pageId, goal, rules, entryMenus }) {
  const html = sliceById('section', 'page-schedule-time-detail');
  const data = extractFields(html, { phase });
  let fd = 1;
  let f = 1;
  const qIface = 'P01-F（左侧筛选）';
  const lIface = 'P01-L（课表/列表）';
  const qRows = data.labels.map(({ name, typ }) => {
    const id = padFd(fd++);
    return [id, qIface, name, enGuess(name), typ, '可编辑', '否', '—', '—', '原型', '否', remarkFor(name)];
  });
  const lRows = (data.ths.length ? data.ths : ['课表格（动态）']).map(name => {
    const id = padFd(fd++);
    return [id, lIface, name, enGuess(name), '只读/交互格', '只读', '否', '—', '—', '详情数据', '否', remarkFor(name)];
  });
  // 过滤掉明显另一侧按钮
  const btnFilter = (name) => {
    if (phase === 'time' && /一键导入场地|批量撤场地|未排|待定|锁定/.test(name)) return false;
    if (phase === 'room' && /一键导入时间|撤销排课/.test(name) && name === '撤销排课') return true; // 教室侧可能隐藏
    if (phase === 'room' && /一键导入时间/.test(name)) return false;
    return true;
  };
  const fRows = data.btns.filter(btnFilter).slice(0, 40).map(name => {
    const id = padF(f++);
    return [id, 'P01', name, '按钮', '点击', '—', `详情「${name}」`, '界面更新', '—', '规则001'];
  });
  const ruleRows = (rules || []).map(r => [r[0], r[1], r[2] || 'P01', `${r[3] || ''}（已明确）`]);
  if (!ruleRows.length) ruleRows.push(['规则001', '以原型为准', 'P01', '可见交互与字段以现行原型为准（已明确）']);

  const phaseNote = phase === 'time'
    ? '本文档仅描述 **排课表时间详情**（`scheduleDetailPhase === \'time\'`，`#page-schedule-time-detail`）。禁止把教室侧锁定/待定/撤回、教室专用右键菜单写入本成册。'
    : '本文档仅描述 **排课表教室详情**（`scheduleDetailPhase === \'room\'`，`#page-schedule-room-detail`，由时间详情 clone 后补丁）。禁止把时间侧右键菜单/场地设置/提交逻辑串改写入本成册。静态 HTML 教室页为空壳，字段以 clone 源中 `data-sch-phase-tab="room"` 与共用控件 + 教室脚本补丁为准。';

  return `<!-- 成册真源；确认3=C。列表菜单附录仅内嵌副本，勿在附录手改 -->
# 厦大马来分校本科教务系统产品需求文档 — ${title}

文档版本：${VER}　模板：PRD V4.0　纸张：A4 横向　表格：小五·水平垂直居中

真源：现行原型 \`#${pageId}\`（教室侧为空壳时以时间详情 clone + 教室补丁为准）  
审阅：同目录 **.docx** 为主；审阅通过前仍标 **V0**（不写修订记录正文）

---

## 0. 文档信息

| 项目 | 中文 | English |
| --- | --- | --- |
| 需求文档名称 | 厦大马来分校本科教务系统产品需求文档 — ${title} | — |
| 菜单路径 | 排课管理 → ${phase === 'time' ? '排课表时间' : '排课表教室'} → ${title}（成册） | — |
| 英文名称 | — | ${phase === 'time' ? 'Schedule Time Detail' : 'Schedule Room Detail'} |
| 原型页面 | \`#${pageId}\` | — |

## 1. 文档概述

### 1.1 文档目的

按 V4.0 字段矩阵描述${title}的筛选、课表交互、功能与业务规则；作为列表入口菜单附录内嵌的**唯一正文源**（确认3=C）。

### 1.2 填写口径

| 标签 | 含义 |
| --- | --- |
| （已明确）Confirmed | 原型可见或已拍板 |
| （未确认）TBD | 不得当交付基线 |

### 1.3 建设背景

${goal}

${phaseNote}

### 1.4 入口菜单（只读引用）

${entryMenus.map(n => `- ${n}`).join('\n')}

## 2. 菜单与功能范围

### 2.1 建设目标

${goal}

### 2.3 非目标

不替代各列表汇总页；不串改另一侧（时间↔教室）产品面。

### 2.4 角色与权限

| 角色 | 可见范围 | 可操作能力 | 权限口径 |
| --- | --- | --- | --- |
| 教务排课员 | 本详情 | 筛选、落点、导入、撤销等以原型可见为准 | （已明确） |

## 3. 界面地图

### 3.2 界面关系总表

| 界面ID | 父级ID | 名称 | 类型 | 入口/打开方式 | 支持模式 | 原型对应 |
| --- | --- | --- | --- | --- | --- | --- |
| P01 | — | ${title} | 页面 | 列表「排课/排教室」等 | 编辑 | #${pageId} |
| P01-F | P01 | 左侧课程筛选 | 区块 | 默认 | 查询 | 侧栏 |
| P01-TT | P01 | 课表主区 | 区块 | 默认 | 编辑 | 课表格 |

### 3.3 跳转与返回

| 从 | 触发控件 | 到 | 携带参数 | 返回动作 | 返回后刷新 |
| --- | --- | --- | --- | --- | --- |
| 列表菜单 | 排课/排教室 | P01 | 作用域主键 | 返回列表 | 是 |
| P01 | 返回 | 来源列表 | — | 关闭详情 | 是 |

## 4. 界面详细需求

### 4.1 页面 P01（${title}）

| 项目 | 内容 |
| --- | --- |
| 界面类型 | 页面 |
| 原型对应 | \`#${pageId}\` |
| 界面说明 | 左侧课程 Tab/筛选 + 右侧课表；面包屑含作用域切换。 |

#### 查询/筛选 — 字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '查询区状态', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], qRows)}

#### 课表/列表区 — 字段表

${mdTable(['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '列表展示', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'], lRows)}

#### 功能 — 功能表

${mdTable(['功能ID', '所属界面ID', '功能名称', '操作类型', '触发方式', '前置条件', '处理逻辑', '成功结果', '异常处理', '关联规则'], fRows)}

> 右键菜单、冲突弹窗、选择教室抽屉等以原型现行可见项为准；时间/教室两侧菜单集合独立（见工作区规则 schedule-time-room-independence）。

## 5. 业务规则

${mdTable(['规则ID', '规则名称', '适用范围', '规则内容'], ruleRows)}

## 6. 状态枚举与转移

| 字段 | 展示名ZH/EN | 枚举值 | 说明 |
| --- | --- | --- | --- |
| 左侧课程 Tab | 全部/未排完/已排完 或 未排/待定/锁定 | 见原型 Tab | 时间侧与教室侧 Tab 不同，不得混用 |

## 附录 B：检查清单

- [x] 成册为详情唯一正文源（确认3=C）
- [x] 中英分列；Venue Type / Classroom Type / Block / 星期·周次 / 学年学期 / 排课状态已对齐确认项
- [x] 控件类型尽量具体（确认4=A）
- [x] 时间/教室产品面独立
- [x] V0 不写修订记录正文
`;
}

function bookletPaths(phase) {
  if (phase === 'time') {
    const dir = path.join(OUT_ROOT, '02_排课表时间', '00_排课表时间详情', `排课表时间详情${VER}`);
    return { dir, md: path.join(dir, `排课表时间详情${VER}.md`), title: '排课表时间详情' };
  }
  const dir = path.join(OUT_ROOT, '04_排课表教室', '00_排课表教室详情', `排课表教室详情${VER}`);
  return { dir, md: path.join(dir, `排课表教室详情${VER}.md`), title: '排课表教室详情' };
}

function appendixEmbed(bookletMd, phase) {
  const title = phase === 'time' ? '排课表时间详情' : '排课表教室详情';
  const src = phase === 'time'
    ? `参考文档/3、排课管理/02_排课表时间/00_排课表时间详情/排课表时间详情${VER}/排课表时间详情${VER}.md`
    : `参考文档/3、排课管理/04_排课表教室/00_排课表教室详情/排课表教室详情${VER}/排课表教室详情${VER}.md`;
  // 内嵌从「## 0.」起，去掉成册文首注释
  const body = bookletMd.replace(/^<!--[\s\S]*?-->\s*/, '');
  return `

---

## 附录 D · ${title}（内嵌副本）

> **真源**：\`${src}\`  
> 本附录仅嵌入便于单独审阅列表 docx；改详情只改真源，再运行 \`implement-schedule-prd-c-flagship.mjs\` 同步各列表附录。  
> 确认 3 = C。

${body}
`;
}

function buildListMd(menu, pm, main, bookletMd) {
  const docName = `厦大马来分校本科教务系统产品需求文档 — ${menu.name}`;
  const relRows = [
    ['P01', '—', menu.name, '页面', '点击菜单', '查询/编辑', `#${menu.page}`]
  ];
  if (pm.detailBooklet === 'time') {
    relRows.push(['P01-DETAIL', 'P01', '排课表时间详情', '页面（成册）', '列表进入', '编辑', '#page-schedule-time-detail']);
  }
  if (pm.detailBooklet === 'room') {
    relRows.push(['P01-DETAIL', 'P01', '排课表教室详情', '页面（成册）', '列表进入', '编辑', '#page-schedule-room-detail']);
  }
  const ruleRows = (menu.rules || []).map(r => [r[0], r[1], r[2] || 'P01', `${r[3] || ''}（已明确）`]);
  if (!ruleRows.length) ruleRows.push(['规则001', '以原型为准', 'P01', '可见交互与字段以现行原型为准（已明确）']);

  let detailJump = '';
  if (pm.detailBooklet) {
    const t = pm.detailBooklet === 'time' ? '排课表时间详情' : '排课表教室详情';
    detailJump = `
### 4.2 详情入口说明

本菜单列表进入 **${t}**。详情字段/功能/BR 的唯一正文见成册；本文件 **附录 D** 内嵌全文副本（确认3=C）。列表文档正文不重复展开详情矩阵，避免双源漂移。
`;
  }

  const chapter4 = buildListChapter(menu, main, pm.modals || []);
  let md = `<!-- 改 V4.0；implement-schedule-prd-c-flagship.mjs；确认11=C。排课时间设置除外 -->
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

按 V4.0 字段矩阵说明本菜单列表界面、字段、功能与业务规则。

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

### 2.3 非目标

${menu.nonGoals || '以原型非目标为准。'}

### 2.4 角色与权限

| 角色 | 可见范围 | 可操作能力 | 权限口径 |
| --- | --- | --- | --- |
| ${menu.roles || '教务管理员'} | 本菜单 | 以原型可见操作为准 | （已明确） |

## 3. 界面地图

### 3.2 界面关系总表

${mdTable(['界面ID', '父级ID', '名称', '类型', '入口/打开方式', '支持模式', '原型对应'], relRows)}

### 3.3 跳转与返回

| 从 | 触发控件 | 到 | 携带参数 | 返回动作 | 返回后刷新 |
| --- | --- | --- | --- | --- | --- |
| P01 | 列表操作/工具栏 | 详情或弹窗 | 行主键 | 返回 | 是 |

## 4. 界面详细需求

${chapter4}
${detailJump}

## 5. 业务规则

${mdTable(['规则ID', '规则名称', '适用范围', '规则内容'], ruleRows)}

## 6. 状态枚举与转移

| 字段 | 展示名ZH/EN | 枚举值 | 说明 |
| --- | --- | --- | --- |
| 排课状态 | 排课状态 / Schedule Status | 已排完、未排完等 | 以列表与筛选项为准（确认10） |

## 附录 B：检查清单

- [x] 列表具备查询/列表/功能完整表格
- [x] 详情成册附录内嵌（若本菜单有详情入口）
- [x] 中英分列与词表对齐确认项
- [x] V0 不写修订记录正文
`;

  if (pm.detailBooklet && bookletMd) {
    md += appendixEmbed(bookletMd, pm.detailBooklet);
  }
  return md;
}

function menuDir(menu) {
  return path.join(OUT_ROOT, `${menu.groupNo}_${menu.group}`, `${menu.menuNo}_${menu.name}`, `${menu.name}${VER}`);
}

function writeAndMaybeRender(mdPath, md) {
  fs.mkdirSync(path.dirname(mdPath), { recursive: true });
  fs.writeFileSync(mdPath, md, 'utf8');
  console.log('WROTE', path.relative(ROOT, mdPath), 'bytes=', Buffer.byteLength(md, 'utf8'));
  if (DO_RENDER) {
    execFileSync(process.execPath, [RENDER, mdPath], { stdio: 'inherit' });
  }
}

function main() {
  const byId = Object.fromEntries(MENUS.map(m => [m.id, m]));
  const timeMenu = byId['schedule-time'];
  const roomMenu = byId['room-week'];

  const timeBooklet = buildBookletMd({
    phase: 'time',
    title: '排课表时间详情',
    pageId: 'page-schedule-time-detail',
    goal: '在已选作用域下为课程安排星期/节次/周次；处理冲突与一键导入时间等。',
    rules: timeMenu?.rules || [],
    entryMenus: ['按入学批次排', '按教师排', '按课程排', '联合排课（工作台对齐时间详情）']
  });
  const roomBooklet = buildBookletMd({
    phase: 'room',
    title: '排课表教室详情',
    pageId: 'page-schedule-room-detail',
    goal: '在已排时间基础上派教室；支持未排/待定/锁定、一键导入场地、批量撤场地等教室侧能力。',
    rules: roomMenu?.rules || [],
    entryMenus: ['按时间排', '按场地类型排']
  });

  if (!ONLY || ONLY === 'time-detail-booklet') {
    const p = bookletPaths('time');
    writeAndMaybeRender(p.md, timeBooklet);
  }
  if (!ONLY || ONLY === 'room-detail-booklet') {
    const p = bookletPaths('room');
    writeAndMaybeRender(p.md, roomBooklet);
  }

  const done = [];
  for (const pm of PAGE_MAP) {
    if (ONLY && pm.id !== ONLY) continue;
    // HANDWRITTEN_SKIP：标杆/手写保护区，禁止生成器覆盖
    if (pm.id === 'time-setting' || pm.id === 'density-query' || pm.id === 'joint') {
      console.log('SKIP handwritten', pm.id);
      continue;
    }
    const menu = byId[pm.id];
    if (!menu) {
      console.warn('SKIP missing menu', pm.id);
      continue;
    }
    const mainHtml = sliceById('section', pm.page);
    const mainEx = extractFields(mainHtml);
    const bookletMd = pm.detailBooklet === 'time' ? timeBooklet : pm.detailBooklet === 'room' ? roomBooklet : null;
    const md = buildListMd(menu, pm, mainEx, bookletMd);
    const mdPath = path.join(menuDir(menu), `${menu.name}${VER}.md`);
    writeAndMaybeRender(mdPath, md);
    done.push(pm.id);
  }
  console.log('DONE menus', done.length, done.join(','));
}

main();
