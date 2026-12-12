/**
 * 只读门禁：排课 PRD 对照原型覆盖抽查（post-c-audit）。
 * 用法：node scripts/gate-schedule-prd-prototype-coverage.mjs
 * 退出码：0 通过；1 失败
 */
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const HTML = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const DOC = path.join(ROOT, '参考文档', '3、排课管理');
const VER = '20261212V1';
const fails = [];

function sliceSection(id) {
  const openRe = new RegExp(`<section\\b[^>]*\\bid="${id}"[^>]*>`, 'i');
  const m = openRe.exec(HTML);
  if (!m) return '';
  let depth = 1;
  const tagRe = /<\/?section\b[^>]*>/gi;
  tagRe.lastIndex = m.index + m[0].length;
  let t;
  while ((t = tagRe.exec(HTML))) {
    if (/^<\/section/i.test(t[0])) depth -= 1;
    else depth += 1;
    if (depth === 0) return HTML.slice(m.index, t.index + t[0].length);
  }
  return '';
}

function stripComments(h) {
  return String(h || '').replace(/<!--[\s\S]*?-->/g, '');
}

function extractLabelsThs(html) {
  const h = stripComments(html);
  const strip = s => s.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  const labs = [...h.matchAll(/<label\b[^>]*>([\s\S]*?)<\/label>/gi)].map(m => strip(m[1]))
    .filter(t => t && t.length < 80 && !['全部', '是', '否', '大节次', '小节次'].includes(t));
  const ths = [...h.matchAll(/<th\b[^>]*>([\s\S]*?)<\/th>/gi)].map(m => strip(m[1]))
    .filter(t => t && t !== '↕' && t.length < 120);
  return { labs: [...new Set(labs)], ths: [...new Set(ths)] };
}

function prdNames(mdPath) {
  const t = fs.readFileSync(mdPath, 'utf8').split('## 附录 D')[0];
  const names = new Set();
  for (const line of t.split('\n')) {
    if (!line.startsWith('| FD')) continue;
    const parts = line.split('|').map(p => p.trim());
    if (parts.length >= 5) names.add(parts[3]);
  }
  return { names, text: fs.readFileSync(mdPath, 'utf8') };
}

const STATIC = [
  ['page-schedule-time', path.join(DOC, '02_排课表时间', '01_按入学批次排', `按入学批次排${VER}`, `按入学批次排${VER}.md`)],
  ['page-schedule-teacher', path.join(DOC, '02_排课表时间', '02_按教师排', `按教师排${VER}`, `按教师排${VER}.md`)],
  ['page-adjustment-room-open', path.join(DOC, '05_调课管理', '01_教室开放时间设置', `教室开放时间设置${VER}`, `教室开放时间设置${VER}.md`)]
];

let staticHit = 0;
let staticTot = 0;
for (const [sid, md] of STATIC) {
  const { labs, ths } = extractLabelsThs(sliceSection(sid));
  const { names } = prdNames(md);
  for (const x of [...labs, ...ths]) {
    staticTot += 1;
    if (names.has(x)) staticHit += 1;
    else fails.push(`STATIC miss ${sid}: ${x}`);
  }
}
const cov = staticTot ? staticHit / staticTot : 0;
if (cov < 0.95) fails.push(`STATIC coverage ${cov.toFixed(2)} < 0.95`);

const density = fs.readFileSync(path.join(DOC, '04_课表查询', '02_课表密度查询', `课表密度查询${VER}`, `课表密度查询${VER}.md`), 'utf8');
for (const k of ['HANDWRITTEN_DENSITY', '学生课表密度', '教师课表密度', '学年学期', '学生学号', '教师工号']) {
  if (!density.includes(k)) fails.push(`DENSITY missing ${k}`);
}
if (/学期\/周次\/专业/.test(density)) fails.push('DENSITY still has merged alias');

const joint = fs.readFileSync(path.join(DOC, '02_排课表时间', '04_联合排课', `联合排课${VER}`, `联合排课${VER}.md`), 'utf8');
for (const k of ['HANDWRITTEN_JOINT', 'modal-schedule-joint-mode', '按入学批次', '附录 D', 'P01-CTX-TIME']) {
  if (!joint.includes(k)) fails.push(`JOINT missing ${k}`);
}

const timeBk = fs.readFileSync(path.join(DOC, '02_排课表时间', '00_排课表时间详情', `排课表时间详情${VER}`, `排课表时间详情${VER}.md`), 'utf8');
const roomBk = fs.readFileSync(path.join(DOC, '03_排课表教室', '00_排课表教室详情', `排课表教室详情${VER}`, `排课表教室详情${VER}.md`), 'utf8');
for (const k of ['查看冲突', '设置场地类型', '撤销全部课程', 'P01-CTX-TIME']) {
  if (!timeBk.includes(k)) fails.push(`TIME booklet missing ${k}`);
}
if (/P01-CTX-TIME[\s\S]*锁定/.test(timeBk) && timeBk.includes('| F031 |')) {
  /* ignore */
}
if (timeBk.includes('data-sch-ctx="roomLock"') || /P01-CTX-TIME \| 锁定/.test(timeBk)) {
  fails.push('TIME booklet must not list room lock as time ctx');
}
for (const k of ['P01-CTX-ROOM', '锁定', '撤回']) {
  if (!roomBk.includes(k)) fails.push(`ROOM booklet missing ${k}`);
}
// 仅当教室右键功能表行误写入「设置场地类型」才失败（说明文字可提及禁止项）
if (/\| F03\d \| P01-CTX-ROOM \| 设置场地类型 \|/.test(roomBk)) {
  fails.push('ROOM booklet ctx must not include setVenueType as F row');
}

// 词表：密度脚本
const app = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8');
if (/buildScheduleStudentDensityFilterHtml[\s\S]{0,200}<label>学期<\/label>/.test(app)) {
  fails.push('density JS still has 学期 label');
}
// Human B：保留「场地类型冲突」中文 option
if (!HTML.includes('场地类型冲突')) fails.push('expected 场地类型冲突 option kept (Human B)');

console.log(JSON.stringify({
  staticCoverage: Number(cov.toFixed(3)),
  staticHit,
  staticTot,
  failCount: fails.length,
  fails: fails.slice(0, 30)
}, null, 2));
process.exit(fails.length ? 1 : 0);
