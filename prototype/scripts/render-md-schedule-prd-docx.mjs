/**
 * 将排课菜单 PRD 的 md 正文按「开课计划20260915V3」样式基线渲成 docx。
 * 禁止 pandoc：复用样式基线包，仅替换 word/document.xml。
 *
 * 用法：
 *   node scripts/render-md-schedule-prd-docx.mjs <mdPath> [docxPath]
 *
 * 版式：A4 横向；标题 16pt / 一级 14pt / 二级 12pt / 正文 10.5pt；
 * 表头 #D9E2F3；短列（ID/类型等）小五居中；长文列（规则内容/说明/备注/处理逻辑等）左对齐；
 * 单元格支持 `<br>` 分点换行；中文宋体 / 西文 Times New Roman。
 */
import fs from 'fs';
import os from 'os';
import path from 'path';
import zlib from 'zlib';
import { fileURLToPath } from 'url';
import { execFileSync } from 'child_process';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const STYLE_BASE = path.join(ROOT, '参考文档', '0、模板', '开课计划20260915V3-样式基线.docx');

const DOC_NS = `xmlns:wpc="http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas" xmlns:mo="http://schemas.openxmlformats.org/office/mac/office/2008/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:mv="urn:schemas-microsoft-com:mac:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:wp14="http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:w10="urn:schemas-microsoft-com:office:word" xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup" xmlns:wpi="http://schemas.microsoft.com/office/word/2010/wordprocessingInk" xmlns:wne="http://schemas.microsoft.com/office/word/2006/wordml" xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" mc:Ignorable="w14 wp14"`;
const SECT = `<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/><w:pgMar w:top="850" w:right="1020" w:bottom="850" w:left="1020" w:header="720" w:footer="720" w:gutter="0"/><w:cols w:space="720"/><w:docGrid w:linePitch="360"/></w:sectPr>`;

function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/** 去掉 md 强调/行内代码，docx 正文禁止残留 ** */
function cleanInline(s) {
  return String(s ?? '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\\_/g, '_')
    .trim();
}

/**
 * 清洗表格单元格：保留 `<br>` / 换行为分点行；逐行去 markdown 强调。
 * 示例：`1) A；<br>2) B。<br>（已明确）` → 三行左对齐段落
 */
function cleanCell(s) {
  return String(s ?? '')
    .replace(/<br\s*\/?>/gi, '\n')
    .split('\n')
    .map(line => cleanInline(line))
    .join('\n')
    .replace(/^\n+|\n+$/g, '');
}

/**
 * 长文列表头：规则内容/说明/备注/处理逻辑等 → 左对齐（表头本身仍居中）。
 * 短列（规则ID/类型/必填等）保持居中。
 */
function isLongContentHeader(header) {
  const h = String(header || '').replace(/\s/g, '');
  if (!h) return false;
  // 明确短列：含 ID、是否类、代码集、展示态等，不因「说明」子串误伤时优先排除纯短头
  if (/^(字段ID|功能ID|规则ID|界面ID|所属界面ID|类型|操作类型|列表展示|查询区状态|新增|编辑|查看|必填|代码集|触发方式|关联规则|英文名称)$/i.test(h)) {
    return false;
  }
  return /(规则内容|处理逻辑|校验规则|数据来源|取值|前置条件|成功结果|异常处理|备注|说明|界面说明|验收|预期|描述|原因|口径|内容|规则名称|适用范围|功能名称|字段名称|默认值)/.test(h);
}

function rPr(sz, bold = false) {
  return `<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/>${bold ? '<w:b/>' : '<w:b w:val="0"/>'}<w:sz w:val="${sz}"/><w:szCs w:val="${sz}"/></w:rPr>`;
}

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

/**
 * 表格单元格。
 * @param {string} text 可含 `\n` 分点（由 `<br>` 转入）
 * @param {{header?: boolean, width?: number, align?: 'left'|'center'}} opts
 *   align=left：长文列左对齐；header 一律居中
 */
function cell(text, { header = false, width = 1200, align = 'center' } = {}) {
  const shd = header
    ? '<w:shd w:fill="D9E2F3" w:val="clear" w:color="auto"/>'
    : '';
  const jc = header || align !== 'left' ? 'center' : 'left';
  const raw = String(text ?? '');
  const lines = raw.includes('\n')
    ? raw.split('\n')
    : [raw];
  // 多分点时每行一个段落；空单元格仍出一空段，避免 Word 吃掉格
  const paras = (lines.length ? lines : ['']).map(line =>
    `<w:p><w:pPr><w:jc w:val="${jc}"/></w:pPr><w:r>${rPr(18, header)}<w:t xml:space="preserve">${esc(line)}</w:t></w:r></w:p>`
  ).join('');
  return `<w:tc><w:tcPr><w:tcW w:type="dxa" w:w="${width}"/><w:vAlign w:val="center"/>${shd}</w:tcPr>${paras}</w:tc>`;
}

function table(headers, rows) {
  const cols = Math.max(headers.length, ...(rows.map(r => r.length)), 1);
  const total = 14798;
  const w = Math.floor(total / cols);
  // 按表头判定各列默认对齐：长文列左、其余居中
  const colAlign = headers.map(h => (isLongContentHeader(h) ? 'left' : 'center'));
  while (colAlign.length < cols) colAlign.push('center');
  const grid = `<w:tblGrid>${Array.from({ length: cols }, () => `<w:gridCol w:w="${w}"/>`).join('')}</w:tblGrid>`;
  const borders = `<w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/></w:tblBorders>`;
  const hdr = `<w:tr>${headers.map((h, i) => cell(h, { header: true, width: w, align: colAlign[i] })).join('')}</w:tr>`;
  const bodyRows = rows.map(r => {
    const padded = [...r];
    while (padded.length < cols) padded.push('');
    return `<w:tr>${padded.slice(0, cols).map((c, i) => {
      const text = String(c ?? '');
      // 已显式分点、或正文偏长 → 左对齐，避免长文居中难读
      const align = (colAlign[i] === 'left' || text.includes('\n') || text.length > 36)
        ? 'left'
        : 'center';
      return cell(c, { width: w, align });
    }).join('')}</w:tr>`;
  }).join('');
  return `<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:type="auto" w:w="0"/><w:tblLook w:firstColumn="1" w:firstRow="1" w:lastColumn="0" w:lastRow="0" w:noHBand="0" w:noVBand="1" w:val="04A0"/>${borders}</w:tblPr>${grid}${hdr}${bodyRows}</w:tbl>${p('', { size: 18 })}`;
}

function parseTableRow(line) {
  return line.replace(/^\||\|$/g, '').split('|').map(c => cleanCell(c));
}

function isSepRow(cells) {
  return cells.every(c => /^:?-{3,}:?$/.test(String(c).replace(/\s/g, '')) || c === '');
}

/** 将 md 正文转为 document.xml body 片段（不含 sectPr） */
function mdToBodyXml(md) {
  const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
  let x = '';
  let i = 0;
  let sawTitle = false;
  let inFence = false;
  const fenceBuf = [];

  const flushFence = () => {
    if (!fenceBuf.length) return;
    // 界面树等代码块：按行写入正文，保留缩进语义（去围栏语言标记）
    for (const ln of fenceBuf) x += body(ln);
    fenceBuf.length = 0;
  };

  while (i < lines.length) {
    const raw = lines[i];
    const line = raw ?? '';

    if (line.startsWith('```')) {
      if (inFence) {
        flushFence();
        inFence = false;
      } else {
        inFence = true;
      }
      i += 1;
      continue;
    }
    if (inFence) {
      fenceBuf.push(line);
      i += 1;
      continue;
    }

    // 空行 / 水平线 / HTML 注释跳过（注释仅留 md 给作者看，不进 Word）
    if (!line.trim() || /^---+$/.test(line.trim()) || /^\s*<!--[\s\S]*-->\s*$/.test(line)) {
      i += 1;
      continue;
    }

    // 表格：连续 | 行
    if (line.trim().startsWith('|')) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        rows.push(parseTableRow(lines[i].trim()));
        i += 1;
      }
      if (!rows.length) continue;
      const headers = rows[0];
      const data = rows.slice(1).filter(r => !isSepRow(r));
      x += table(headers, data);
      continue;
    }

    // 标题
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) {
      const level = h[1].length;
      const text = cleanInline(h[2]);
      if (level === 1 && !sawTitle) {
        x += title(text);
        sawTitle = true;
      } else if (level === 2) {
        x += h1(text);
      } else {
        // ### / #### 一律二级节（模板只有两级节标题）
        x += h2(text);
      }
      i += 1;
      continue;
    }

    // 元信息行（文档版本 / 填写口径 / 真源 / 审阅 / 说明）→ 小字
    if (/^(文档版本|填写口径|真源|审阅|说明)[：:]/.test(line.trim())) {
      x += meta(cleanInline(line.trim()));
      i += 1;
      continue;
    }

    // 列表项 / 引用 / 普通正文
    let text = line.trim();
    if (text.startsWith('> ')) text = text.slice(2);
    if (/^[-*]\s+/.test(text)) text = text.replace(/^[-*]\s+/, '· ');
    x += body(cleanInline(text));
    i += 1;
  }

  if (inFence) flushFence();
  return x;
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

function writeDocx(documentXml, outPath, titleText) {
  if (!fs.existsSync(STYLE_BASE)) throw new Error(`缺少样式基线：${STYLE_BASE}`);
  const staging = fs.mkdtempSync(path.join(os.tmpdir(), 'sch-md-prd-'));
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

function main() {
  const mdPath = path.resolve(process.argv[2] || '');
  if (!mdPath || !fs.existsSync(mdPath)) {
    console.error('用法: node scripts/render-md-schedule-prd-docx.mjs <mdPath> [docxPath]');
    process.exit(1);
  }
  const docxPath = path.resolve(process.argv[3] || mdPath.replace(/\.md$/i, '.docx'));
  const md = fs.readFileSync(mdPath, 'utf8');
  const titleMatch = md.match(/^#\s+(.+)$/m);
  const titleText = cleanInline(titleMatch?.[1] || path.basename(mdPath, '.md'));
  const bodyXml = mdToBodyXml(md);
  if (/\*\*[^*]+\*\*/.test(bodyXml)) {
    throw new Error('docx 正文仍残留 markdown 加粗标记，请检查 cleanInline');
  }
  const documentXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document ${DOC_NS}><w:body>${bodyXml}${SECT}</w:body></w:document>`;
  writeDocx(documentXml, docxPath, titleText);
  const st = fs.statSync(docxPath);
  console.log('OK', path.relative(ROOT, docxPath), `${st.size} bytes`);
}

main();
