/**
 * 按「开课计划20260915V3」Word 版式生成排课各菜单 V0 需求（docx + md）。
 * 版式要点（严格对齐样式基线）：
 * - A4 横向；表：小五(sz=18)、水平垂直居中；表头底色 #D9E2F3
 * - 标题 16pt 加粗；一级节 14pt；二级节 12pt；正文 10.5pt
 * - 字体：中文宋体 / 西文 Times New Roman
 * - 用样式基线包替换 document.xml，禁止 pandoc
 *
 * 运行：node scripts/generate-schedule-menu-prds.mjs
 */
import fs from 'fs';
import os from 'os';
import path from 'path';
import zlib from 'zlib';
import { fileURLToPath } from 'url';
import { execFileSync } from 'child_process';
import { MENUS } from './schedule-prd-menus.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const OUT_ROOT = path.join(ROOT, '参考文档', '3、排课管理');
const STYLE_BASE = path.join(ROOT, '参考文档', '0、模板', '开课计划20260915V3-样式基线.docx');
const VER = '20261208V0';
const DATE = '2026-12-08';

const DOC_NS = `xmlns:wpc="http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas" xmlns:mo="http://schemas.microsoft.com/office/mac/office/2008/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:mv="urn:schemas-microsoft-com:mac:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:wp14="http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:w10="urn:schemas-microsoft-com:office:word" xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup" xmlns:wpi="http://schemas.microsoft.com/office/word/2010/wordprocessingInk" xmlns:wne="http://schemas.microsoft.com/office/word/2006/wordml" xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" mc:Ignorable="w14 wp14"`;

const SECT = `<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/><w:pgMar w:top="850" w:right="1020" w:bottom="850" w:left="1020" w:header="720" w:footer="720" w:gutter="0"/><w:cols w:space="720"/><w:docGrid w:linePitch="360"/></w:sectPr>`;

function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function rPr(sz, bold = false) {
  return `<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/>${bold ? '<w:b/>' : '<w:b w:val="0"/>'}<w:sz w:val="${sz}"/><w:szCs w:val="${sz}"/></w:rPr>`;
}

/** 正文段落；size 半磅：32=16pt 标题，28=14pt 一级，24=12pt 二级，21=10.5pt 正文，18=9pt 表 */
function p(text, { size = 21, bold = false } = {}) {
  const lines = String(text ?? '').split('\n');
  return lines.map(line =>
    `<w:p><w:r>${rPr(size, bold)}<w:t xml:space="preserve">${esc(line)}</w:t></w:r></w:p>`
  ).join('');
}

function title(text) { return p(text, { size: 32, bold: true }); }
function h1(text) { return p(text, { size: 28, bold: true }); }
function h2(text) { return p(text, { size: 24, bold: true }); }
function body(text) { return p(text, { size: 21, bold: false }); }
function meta(text) { return p(text, { size: 18, bold: false }); }

function cell(text, { header = false, width = 1200 } = {}) {
  const shd = header
    ? '<w:shd w:fill="D9E2F3" w:val="clear" w:color="auto"/>'
    : '';
  return `<w:tc><w:tcPr><w:tcW w:type="dxa" w:w="${width}"/><w:vAlign w:val="center"/>${shd}</w:tcPr><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r>${rPr(18, header)}<w:t xml:space="preserve">${esc(text)}</w:t></w:r></w:p></w:tc>`;
}

function table(headers, rows) {
  const cols = Math.max(headers.length, ...(rows.map(r => r.length)), 1);
  const total = 14798; // 约横向可排宽
  const w = Math.floor(total / cols);
  const grid = `<w:tblGrid>${Array.from({ length: cols }, () => `<w:gridCol w:w="${w}"/>`).join('')}</w:tblGrid>`;
  const borders = `<w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/></w:tblBorders>`;
  const hdr = `<w:tr>${headers.map(h => cell(h, { header: true, width: w })).join('')}</w:tr>`;
  const bodyRows = rows.map(r => {
    const padded = [...r];
    while (padded.length < cols) padded.push('');
    return `<w:tr>${padded.slice(0, cols).map(c => cell(c, { width: w })).join('')}</w:tr>`;
  }).join('');
  return `<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:type="auto" w:w="0"/><w:tblLook w:firstColumn="1" w:firstRow="1" w:lastColumn="0" w:lastRow="0" w:noHBand="0" w:noVBand="1" w:val="04A0"/>${borders}</w:tblPr>${grid}${hdr}${bodyRows}</w:tbl>${p('', { size: 18 })}`;
}

function parseUiTable(mdRows) {
  // lines like `| P01 | — | ... |`
  return String(mdRows || '')
    .split('\n')
    .map(l => l.trim())
    .filter(l => l.startsWith('|'))
    .map(l => l.replace(/^\||\|$/g, '').split('|').map(c => c.trim()));
}

function buildDocXml(m) {
  const docName = `厦大马来分校本科教务系统产品需求文档 — ${m.name}`;
  const menuPath = `排课管理 → ${m.group} → ${m.name}`;
  let x = '';
  x += title(docName);
  x += meta(`文档版本：${VER}　　模板：PRD V3.1　　纸张：A4 横向　　表格：小五·水平垂直居中`);
  x += meta(`条款口径：已明确 / 未确认（不得把 AI 发挥标成已明确）`);
  x += meta(`真源：现行原型 #sidebar-nav-schedule + tip/alert + 本会话已拍板 Human 决定`);
  x += meta(`修订记录：${DATE} 创建 V0（供检查；定稿后升 V1）`);

  x += h1('0. 文档信息');
  x += table(
    ['项目', '内容'],
    [
      ['需求文档名称', docName],
      ['菜单路径', menuPath],
      ['英文名称', m.en],
      ['文档版本', VER],
      ['创建/发布日期', `${DATE}（V0 待审）`]
    ]
  );

  x += h1('1. 文档概述');
  x += h2('1.1 文档目的');
  x += body('明确本菜单界面树、字段矩阵、功能与业务规则，供产品、研发、测试与 AI 编码统一依据。');
  x += h2('1.2 填写口径');
  x += body('「（已明确）」：原型可见文案/tip/alert，或本轮 Human 已拍板。');
  x += body('「（未确认）」：未讨论或占位。');
  x += body('原型已注释/隐藏的入口标明「原型已隐藏」，禁止当生效能力实现。');
  x += body('排时间与排教室为两个独立产品面：改一侧时禁止顺手改另一侧交互/菜单。');
  x += h2('1.3 建设背景');
  x += body(m.goal);

  x += h1('2. 菜单与功能范围');
  x += h2('2.1 菜单路径');
  x += table(
    ['层级', '中文名称', '英文名称', '说明'],
    [
      ['一级', '排课管理', 'Schedule Management', '侧栏 #sidebar-nav-schedule'],
      ['分组', m.group, '—', ''],
      ['二级菜单', m.name, m.en, '本需求文档对应范围']
    ]
  );
  x += h2('2.2 建设目标');
  x += body(m.goal);
  x += h2('2.3 非目标');
  x += body(m.nonGoals);
  x += h2('2.4 角色与权限');
  x += table(
    ['角色', '可见范围', '可操作能力', '权限口径'],
    [['—', '—', '—', m.roles]]
  );

  x += h1('3. 界面结构与所属关系');
  x += h2('3.1 界面结构树');
  x += body(m.uiTree);
  x += h2('3.2 界面关系总表');
  x += table(
    ['界面ID', '父级ID', '名称', '类型', '入口/打开方式', '支持模式', '原型对应'],
    parseUiTable(m.uiTable)
  );

  x += h1('4. 界面详细需求');
  x += body('以现行原型布局与查询标准为准：上查询（首行最多 4 条件+按钮组）、下列表；超过 4 条件进展开区。' + (m.notes || ''));

  x += h1('5. 字段信息与状态矩阵');
  x += h2('5.1 列表区字段');
  if (m.listFields?.length) {
    x += table(
      ['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '列表展示', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'],
      m.listFields
    );
  } else {
    x += body('无独立列表字段（本菜单以说明/图形为主）。');
  }
  x += h2('5.2 查询区字段');
  if (m.queryFields?.length) {
    x += table(
      ['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '查询区状态', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'],
      m.queryFields
    );
  } else {
    x += body('无独立查询区字段。');
  }
  x += h2('5.3 工作台字段（如有）');
  x += body('无独立工作台则本页列表+详情/弹窗完成任务。');
  x += h2('5.4 表单 / 向导 / 详情字段');
  if (m.formFields?.length) {
    x += table(
      ['字段ID', '所属界面ID', '字段名称', '英文名称', '类型', '新增', '编辑', '查看', '必填', '默认值', '校验规则', '数据来源/取值', '代码集', '备注'],
      m.formFields
    );
  } else {
    x += body('无独立表单字段表，或见界面详细需求。');
  }

  x += h1('6. 功能与交互清单');
  x += table(
    ['功能ID', '所属界面ID', '功能名称', '操作类型', '触发方式', '前置条件', '处理逻辑', '成功结果', '异常处理', '关联规则'],
    m.funcs || []
  );

  x += h1('7. 业务规则');
  x += table(
    ['规则ID', '规则名称', '适用范围', '规则内容'],
    (m.rules || []).map(r => [r[0], r[1], r[2], r[3]])
  );

  x += h1('8. 数据流转与关联');
  x += h2('8.1 前置数据');
  x += table(['数据/对象', '来源', '说明'], [['—', '—', m.pre]]);
  x += h2('8.2 本菜单产生数据');
  x += body(m.produce);
  x += h2('8.3 下游影响');
  x += body(m.down);

  x += h1('9. 业务流程');
  x += body(m.flow);

  x += h1('10. 界面与原型对照');
  x += table(['界面ID', '原型'], [['主页面', m.page]]);

  x += h1('11. 未确认事项');
  x += table(['编号', '事项', '影响范围'], [['OPEN-01', m.open || '见正文标注的未确认项', '本菜单']]);

  x += h1('12. 全局已拍板（全菜单通用，禁止写反）');
  x += body('未在本 V0 单列完整状态机的，禁止自造；下列条款优先级高于过时原型 tip。');
  x += table(
    ['编号', '已拍板条款', '口径'],
    [
      ['G01', '无时间→教室提交', '排完时间即可去排教室；不存在提交至排课表教室'],
      ['G02', '无发布课表', '师生查看由查看课表时间窗口控制'],
      ['G03', '无退回排时间', '教室侧不做退回排时间'],
      ['G04', '窗隔绝', '排课起止与排教室起止可互相同重合；二者禁止与调课开放/可选日期/师生查看窗重合；必填，未配置=不开放'],
      ['G05', '模块闸', '排课时间设置 ↔ 调课管理同开同关；关时间设置强开排课权限时调课必须关；同开靠时间窗隔绝而非模块互斥'],
      ['G06', '代申请', '管理端代申请进入调课申请审批；申请人为系统'],
      ['G07', '批量调课', '仅批量调课程/批量调教室；管理员免审批直接写回；不含批量调时间'],
      ['G08', '密度/学生冲突', '密度纯查询；学生冲突不可忽略继续'],
      ['G09', '共授软冲突', '仅绑共同授课码未绑联动组：教师冲突仍提示，可继续排入'],
      ['G10', '公假日', '校历对接人事后下发本菜单；本菜单不直连人事；生效后按日扫描；可手工补录'],
      ['G11', '隐藏模块', '本期 PRD 不含已隐藏侧栏能力'],
      ['G12', '教师课表检索', '按姓名或工号即可'],
      ['G13', '节次维护权限', '增删改不对学校开放；引用中删除强拦'],
      ['G14', '教室主数据', '改名同步；删除则清空回待排'],
      ['G15', '命名', '教师侧正式中文「调课申请」、英文 Class Adjustment']
    ]
  );

  x += h1('13. 逻辑实体（无物理表名）');
  x += table(
    ['逻辑实体', '说明', '关键键/唯一性（逻辑）'],
    [['（按菜单）', 'V0 以页面对象为准', '待 V1 与模型对齐时补全']]
  );

  x += h1('14. 后端实现约束');
  x += body('规格真源：可见 UI + 本文「已明确」+ 第 12 章全局已拍板；过时 tip（如模块可并存不联动）不得覆盖会话拍板。');
  x += body('不做 OpenAPI 全文于本 V0。');
  x += body('隐藏侧栏入口（自动排教室、学期安排导出、场地区间独立菜单、联合排课演示版、批量调时间等）禁止当生效能力。');

  x += h2('附录');
  x += body('对照模板：开课计划20260915V3（Word 版式基线）。旧整包草稿仅供参考，以本 V0+原型与第 12 章为准。');

  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document ${DOC_NS}><w:body>${x}${SECT}</w:body></w:document>`;
}

function buildMarkdown(m) {
  // 干净 md：无 ** 残留，供对照；定稿以 docx 为准
  const docName = `厦大马来分校本科教务系统产品需求文档 — ${m.name}`;
  return `# ${docName}

文档版本：${VER}　模板：PRD V3.1　纸张：A4 横向　表格：小五·水平垂直居中

条款口径：已明确 / 未确认（不得把 AI 发挥标成已明确）
真源：现行原型 + tip/alert + 已拍板 Human 决定
修订记录：${DATE} 创建 V0

（正文结构与 Word 版一致：第 0～14 章。请以同目录 .docx 为审阅主文件。）

- 菜单路径：排课管理 → ${m.group} → ${m.name}
- 英文：${m.en}
- 原型：\`${m.page}\`
- 建设目标：${m.goal}
- 非目标：${m.nonGoals}
`;
}

function crc32(buf) {
  let c = ~0;
  for (let i = 0; i < buf.length; i++) {
    c ^= buf[i];
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
  }
  return ~c >>> 0;
}
function u16(n) { const b = Buffer.alloc(2); b.writeUInt16LE(n, 0); return b; }
function u32(n) { const b = Buffer.alloc(4); b.writeUInt32LE(n >>> 0, 0); return b; }

function writeZip(fileMap, outPath) {
  const parts = [];
  const central = [];
  let offset = 0;
  for (const [name, content] of Object.entries(fileMap)) {
    const nameBuf = Buffer.from(name, 'utf8');
    const data = Buffer.isBuffer(content) ? content : Buffer.from(content, 'utf8');
    const compressed = zlib.deflateRawSync(data);
    const crc = crc32(data);
    const local = Buffer.concat([
      u32(0x04034b50), u16(20), u16(0), u16(8), u16(0), u16(0),
      u32(crc), u32(compressed.length), u32(data.length),
      u16(nameBuf.length), u16(0), nameBuf, compressed
    ]);
    parts.push(local);
    central.push(Buffer.concat([
      u32(0x02014b50), u16(20), u16(20), u16(0), u16(8), u16(0), u16(0),
      u32(crc), u32(compressed.length), u32(data.length),
      u16(nameBuf.length), u16(0), u16(0), u16(0), u16(0),
      u32(0), u32(offset), nameBuf
    ]));
    offset += local.length;
  }
  const centralBuf = Buffer.concat(central);
  const end = Buffer.concat([
    u32(0x06054b50), u16(0), u16(0), u16(central.length), u16(central.length),
    u32(centralBuf.length), u32(offset), u16(0)
  ]);
  fs.writeFileSync(outPath, Buffer.concat([...parts, centralBuf, end]));
}

function walkFiles(dir, base = dir, acc = {}) {
  for (const name of fs.readdirSync(dir)) {
    const full = path.join(dir, name);
    const rel = path.relative(base, full).split(path.sep).join('/');
    if (fs.statSync(full).isDirectory()) walkFiles(full, base, acc);
    else acc[rel] = fs.readFileSync(full);
  }
  return acc;
}

/** 复用开课计划样式基线包，仅替换 document.xml */
function writeDocx(documentXml, outPath, titleText) {
  if (!fs.existsSync(STYLE_BASE)) throw new Error(`缺少样式基线：${STYLE_BASE}`);
  const staging = fs.mkdtempSync(path.join(os.tmpdir(), 'sch-menu-prd-'));
  const baseZip = path.join(staging, 'base.docx');
  const extractDir = path.join(staging, 'pkg');
  fs.copyFileSync(STYLE_BASE, baseZip);
  fs.mkdirSync(extractDir, { recursive: true });
  execFileSync('unzip', ['-q', '-o', baseZip, '-d', extractDir]);
  fs.writeFileSync(path.join(extractDir, 'word', 'document.xml'), documentXml, 'utf8');
  const corePath = path.join(extractDir, 'docProps', 'core.xml');
  if (fs.existsSync(corePath)) {
    let core = fs.readFileSync(corePath, 'utf8');
    core = core.replace(/<dc:title>[\s\S]*?<\/dc:title>/, `<dc:title>${esc(titleText)}</dc:title>`);
    fs.writeFileSync(corePath, core, 'utf8');
  }
  writeZip(walkFiles(extractDir), outPath);
  fs.rmSync(staging, { recursive: true, force: true });
}

/** 生成前硬校验：禁止把已拍板条款写反或残留低级错误文案 */
function assertHumanDecisions(menus) {
  const forbid = [
    [/开放调课权限时强制禁用/, '写反：开放调课不会强制禁用时间设置+排课权限'],
    [/以现行原型 tip 为准/, '不得用过时 tip 覆盖会话拍板'],
    [/学生冲突按产品口径 C/, 'C 是密度问答标签，禁止写进冲突查询规则'],
    [/是否进入与教师相同审批链以配置为准/, '代申请进审批已明确，禁止再标未确认'],
    [/代申请是否必须进审批/, '代申请进审批已明确'],
    [/(?<!禁止|不)直接对接人事|(?:可经人事|直连人事)/, '公假日菜单不直连人事'],
    [/\*\*[^*]+\*\*/, '需求正文禁止残留 markdown 加粗标记'],
    [/name":"教师端调课"|'教师端调课'/, '正式中文名为「调课申请」'],
    [/Tab 批量调时间/, '本期仅批量调课程/批量调教室']
  ];
  const must = [
    { id: 'module-setting', re: /同开同关/, msg: '排课模块设置须含同开同关' },
    { id: 'module-setting', re: /强开排课/, msg: '排课模块设置须含强开排课关调课' },
    { id: 'time-setting', re: /允许重合|彼此允许重合/, msg: '排课时间设置须写清排课与排教室可重合' },
    { id: 'adj-admin', re: /进入.*审批|进审批/, msg: '调课申请管理须写代申请进审批' },
    { id: 'holiday', re: /禁止直接对接人事|不直接对接人事/, msg: '公假日须写不直连人事' },
    { id: 'batch', re: /批量调课程/, msg: '批量调课须点名批量调课程' },
    { id: 'adj-teacher', re: /^调课申请$/, field: 'name', msg: '教师侧菜单中文名须为调课申请' }
  ];
  const blobOf = (m) => JSON.stringify(m);
  for (const m of menus) {
    const blob = blobOf(m);
    for (const [re, why] of forbid) {
      if (re.test(blob)) throw new Error(`[${m.id}/${m.name}] 违规文案「${re}」：${why}`);
    }
  }
  for (const rule of must) {
    const m = menus.find(x => x.id === rule.id);
    if (!m) throw new Error(`缺少菜单 ${rule.id}`);
    const target = rule.field ? String(m[rule.field] || '') : blobOf(m);
    if (!rule.re.test(target)) throw new Error(`[${rule.id}] 缺少必写条款：${rule.msg}`);
  }
}

function main() {
  assertHumanDecisions(MENUS);
  fs.mkdirSync(OUT_ROOT, { recursive: true });
  const indexRows = [];
  for (const m of MENUS) {
    const groupDir = path.join(OUT_ROOT, `${m.groupNo}_${m.group}`);
    const menuDir = path.join(groupDir, `${m.menuNo}_${m.name}`);
    const verDir = path.join(menuDir, `${m.name}${VER}`);
    fs.mkdirSync(verDir, { recursive: true });
    const base = `${m.name}${VER}`;
    const mdPath = path.join(verDir, `${base}.md`);
    const docxPath = path.join(verDir, `${base}.docx`);
    const titleText = `厦大马来分校本科教务系统产品需求文档 — ${m.name}`;
    fs.writeFileSync(mdPath, buildMarkdown(m), 'utf8');
    writeDocx(buildDocXml(m), docxPath, titleText);
    indexRows.push(`| ${m.groupNo}.${m.menuNo} | ${m.group} | ${m.name} | ${m.en} | \`${m.page}\` | ${base} |`);
    console.log('OK', path.relative(OUT_ROOT, verDir));
  }
  const indexMd = `# 排课管理 · 菜单需求文档索引（V0）

> 生成日期：${DATE} · 版本戳：${VER}
> 结构：分组/菜单/菜单${VER}/菜单${VER}.{docx,md}
> Word 版式基线：开课计划20260915V3（A4 横向 · 小五居中表 · 蓝表头）
> 审阅请以 **docx** 为准；md 仅为对照提纲。

| 编号 | 分组 | 菜单 | 英文 | 原型 page | 版本文件夹 |
|------|------|------|------|-----------|------------|
${indexRows.join('\n')}

## 本轮不生成（侧栏已隐藏/移除）

- 场地区间控制、联合排课（演示版本）、排课表教室·按课程排、自动排课表教室组、学期安排导出

## 重新生成

\`\`\`bash
node scripts/generate-schedule-menu-prds.mjs
\`\`\`
`;
  fs.writeFileSync(path.join(OUT_ROOT, 'README-V0索引.md'), indexMd, 'utf8');
  console.log('Menus:', MENUS.length);
}

main();
